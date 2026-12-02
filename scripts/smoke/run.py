"""Smoke test of the integration in an isolated Home Assistant container.

    mise run smoke                     # pinned Home Assistant image
    HA_IMAGE=ghcr.io/home-assistant/home-assistant:2026.12.0 mise run smoke

Starts a container with synthetic configuration (``configuration.yaml`` next to this
file: generic location, template weather entity) and the integration copied from the
working tree into an anonymous volume, then checks via REST and WebSocket APIs:

1. install: config flow, recommendations, departure-time change, options and
   gear-item forms, a new gear item without reload, brand icon, en/de translations,
   the example dashboard card rendered in strict mode;
2. restart: departure time persisted, recommendation available after startup;
3. remove: entry, entities and storage file removed; no errors in the log.

The container and its volume are always removed. Needs Docker; no network access
to weather services and no personal data are involved.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import aiohttp
import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
DOMAIN = "cycling_gear_advisor"
IMAGE = os.environ.get(
    "HA_IMAGE",
    "ghcr.io/home-assistant/home-assistant:2026.11.3"
    "@sha256:24e541ddae5818bf8eb27898b9ba00d0c344a655aa5097e9e9bd4b19356be847",
)
USER = {"name": "Smoke", "username": "smoke", "password": "smoke-test-only"}


class Smoke:
    """One container run with collected check results."""

    def __init__(self) -> None:
        self.container = f"cga-smoke-{os.getpid()}"
        self.base = ""
        self.results: list[tuple[str, bool, str]] = []
        self.session: aiohttp.ClientSession
        self.headers: dict[str, str] = {}

    # ------------------------------------------------------------ helpers

    def check(self, name: str, ok: Any, detail: Any = "") -> None:
        """Record and print one check."""
        self.results.append((name, bool(ok), str(detail)[:400]))
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" – {str(detail)[:400]}"))

    def docker(self, *args: str, check: bool = True) -> str:
        """Run a docker command."""
        result = subprocess.run(["docker", *args], capture_output=True, text=True, check=check)
        return result.stdout.strip()

    async def get(self, path: str) -> tuple[int, Any]:
        """GET with authentication."""
        async with self.session.get(self.base + path, headers=self.headers) as resp:
            if resp.content_type == "application/json":
                return resp.status, await resp.json()
            return resp.status, await resp.read()

    async def post(self, path: str, body: Any) -> tuple[int, Any]:
        """POST JSON with authentication."""
        async with self.session.post(self.base + path, headers=self.headers, json=body) as resp:
            if resp.content_type == "application/json":
                return resp.status, await resp.json()
            return resp.status, await resp.text()

    async def state(self, entity_id: str) -> dict[str, Any] | None:
        """Entity state or None."""
        status, data = await self.get(f"/api/states/{entity_id}")
        return data if status == 200 else None

    async def until(self, probe: Callable[[], Awaitable[Any]], timeout: float = 60) -> Any:
        """Poll ``probe`` until it returns a truthy value or the timeout passes."""
        deadline = time.monotonic() + timeout
        while True:
            value = await probe()
            if value or time.monotonic() > deadline:
                return value
            await asyncio.sleep(1)

    # ------------------------------------------------------------- setup

    def start(self) -> None:
        """Create the container, copy configuration and integration, start it."""
        self.docker(
            "create", "--name", self.container, "-p", "127.0.0.1::8123",
            "-e", "TZ=Europe/Berlin", "--mount", "type=volume,dst=/config", IMAGE,
        )  # fmt: skip
        self.docker("cp", str(HERE / "configuration.yaml"), f"{self.container}:/config/")
        self.docker(
            "cp",
            str(ROOT / "custom_components"),
            f"{self.container}:/config/custom_components",
        )
        self.docker("start", self.container)
        self.locate()

    def locate(self) -> None:
        """Read the random host port (it changes when the container restarts)."""
        port = self.docker("port", self.container, "8123/tcp").splitlines()[0].rsplit(":", 1)[1]
        self.base = f"http://127.0.0.1:{port}"

    def stop(self) -> None:
        """Remove the container and its anonymous volume."""
        self.docker("rm", "-f", "-v", self.container, check=False)

    async def wait_http(self) -> None:
        """Wait until the HTTP server answers."""
        for _ in range(240):
            try:
                async with self.session.get(f"{self.base}/api/onboarding") as resp:
                    if resp.status in (200, 401, 404):
                        return
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(1)
        raise SystemExit("Home Assistant did not start")

    async def login(self) -> None:
        """Onboard on first start, otherwise log in; store the access token."""
        client = f"{self.base}/"
        async with self.session.get(f"{self.base}/api/onboarding") as resp:
            onboarded = resp.status == 404 or any(
                step["step"] == "user" and step["done"] for step in await resp.json()
            )
        if not onboarded:
            async with self.session.post(
                f"{self.base}/api/onboarding/users",
                json={"client_id": client, "language": "en", **USER},
            ) as resp:
                code = (await resp.json())["auth_code"]
        else:
            async with self.session.post(
                f"{self.base}/auth/login_flow",
                json={
                    "client_id": client,
                    "handler": ["homeassistant", None],
                    "redirect_uri": client,
                },
            ) as resp:
                flow = await resp.json()  # fmt: skip
            async with self.session.post(
                f"{self.base}/auth/login_flow/{flow['flow_id']}",
                json={
                    "client_id": client,
                    "username": USER["username"],
                    "password": USER["password"],
                },
            ) as resp:
                code = (await resp.json())["result"]  # fmt: skip
        async with self.session.post(
            f"{self.base}/auth/token",
            data={"grant_type": "authorization_code", "code": code, "client_id": client},
        ) as resp:
            self.headers = {"Authorization": f"Bearer {(await resp.json())['access_token']}"}
        if not onboarded:
            for step in ("core_config", "analytics"):
                await self.post(f"/api/onboarding/{step}", {})
            await self.post(
                "/api/onboarding/integration", {"client_id": client, "redirect_uri": client}
            )

    async def websocket(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Send messages over the WebSocket API and return the first reply of each."""
        replies: list[dict[str, Any]] = []
        async with self.session.ws_connect(f"{self.base}/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": self.headers["Authorization"][7:]})
            await ws.receive_json()
            for index, message in enumerate(messages, start=1):
                await ws.send_json({"id": index, **message})
                while True:
                    reply = await ws.receive_json()
                    if reply.get("id") != index:
                        continue
                    if message["type"] == "render_template" and reply["type"] == "result":
                        if not reply.get("success"):
                            replies.append(reply)
                            break
                        continue  # wait for the rendered event
                    replies.append(reply)
                    break
        return replies

    # ------------------------------------------------------------- phases

    async def phase_install(self) -> str:
        """Config flow, entities, forms, translations, dashboard card."""

        async def weather_ready() -> dict[str, Any] | None:
            weather = await self.state("weather.smoke_weather")
            ready = weather and weather["state"] not in ("unknown", "unavailable")
            return weather if ready else None

        weather = await self.until(weather_ready)
        self.check(
            "weather entity with hourly forecast",
            weather and int(weather["attributes"].get("supported_features", 0)) & 2,
            weather,
        )
        _, flow = await self.post("/api/config/config_entries/flow", {"handler": DOMAIN})
        self.check("config flow starts", flow.get("step_id") == "user", flow)
        steps = [
            {"name": "Smoke", "weather_entity": "weather.smoke_weather"},
            {
                "outbound_time": "08:00:00",
                "return_time": "17:00:00",
                "ride_duration_min": 30,
                "commute_days": [str(day) for day in range(1, 8)],
            },
            {"profile": "commuter"},
        ]
        for data in steps:
            _, flow = await self.post(f"/api/config/config_entries/flow/{flow['flow_id']}", data)
        self.check("entry created", flow.get("type") == "create_entry", flow)
        entry_id = flow["result"]["entry_id"]

        for key in ("now", "outbound", "return"):
            entity = f"sensor.smoke_recommendation_{key}"

            async def evaluated(entity: str = entity) -> dict[str, Any] | None:
                sensor = await self.state(entity)
                ok = sensor and sensor["attributes"].get("status") in ("ok", "uncertain")
                return sensor if ok else None

            sensor = await self.until(evaluated, 30) or await self.state(entity)
            ok = sensor and sensor["attributes"].get("status") in ("ok", "uncertain")
            self.check(f"{key}: recommendation available", ok, sensor)
            if sensor:
                print(f"     {key}: {sensor['state']!r} carry={sensor['attributes'].get('carry')}")

        await self.post(
            "/api/services/time/set_value",
            {"entity_id": "time.smoke_outbound_departure", "time": "07:15:00"},
        )

        async def moved() -> bool:
            sensor = await self.state("sensor.smoke_recommendation_outbound")
            return bool(sensor and "T07:15:00" in sensor["attributes"]["window"]["start"])

        self.check("departure time change re-evaluates", await self.until(moved, 20))

        for step in ("ride", "rules", "export_document", "import_document"):
            _, menu = await self.post(
                "/api/config/config_entries/options/flow", {"handler": entry_id}
            )
            status, form = await self.post(
                f"/api/config/config_entries/options/flow/{menu['flow_id']}",
                {"next_step_id": step},
            )
            self.check(f"options form {step}", status == 200 and form.get("step_id") == step, form)

        status, sub = await self.post(
            "/api/config/config_entries/subentries/flow", {"handler": [entry_id, "gear_item"]}
        )
        self.check("gear-item form", status == 200 and sub.get("step_id") == "user", sub)
        _, sub = await self.post(
            f"/api/config/config_entries/subentries/flow/{sub['flow_id']}",
            {
                "name": "Rain cape",
                "region": "torso",
                "enabled": True,
                # Zone levels are sent as their labels (the frontend cannot translate
                # select options inside the zone list); stored data keeps the keys.
                "temperature": {"zones": [{"level": "Optional", "up_to": 5}]},
                "precipitation": {
                    "drizzle": "none",
                    "light": "recommended",
                    "moderate": "recommended",
                    "heavy": "recommended",
                    "wet_road": "none",
                },
                "alternative": {"warmth": 0},
            },
        )
        self.check("gear item created", sub.get("type") == "create_entry", sub)

        async def cape_used() -> bool:
            sensor = await self.state("sensor.smoke_recommendation_return")
            return bool(sensor and "rain_cape" in sensor["attributes"]["recommended"])

        self.check("new gear item used without reload", await self.until(cape_used, 30))

        status, icon = await self.get(f"/api/brands/integration/{DOMAIN}/icon.png")
        self.check("brand icon served", status == 200 and bytes(icon)[:4] == b"\x89PNG", status)

        messages = [
            {
                "type": "frontend/get_translations",
                "language": language,
                "category": category,
                "integration": [DOMAIN],
            }
            for language in ("en", "de")
            for category in (
                "config",
                "config_subentries",
                "options",
                "entity",
                "selector",
                "issues",
            )
        ]
        for message, reply in zip(messages, await self.websocket(messages), strict=True):
            resources = reply.get("result", {}).get("resources", {})
            count = sum(key.startswith(f"component.{DOMAIN}.") for key in resources)
            self.check(f"translations {message['language']} {message['category']}", count, reply)

        cards = yaml.safe_load((ROOT / "examples" / "dashboard-section.yaml").read_text())
        content = next(card["content"] for card in cards["cards"] if card["type"] == "markdown")
        # Select the advisor by its title, as documented for several advisors.
        content = content.replace("'cycling_gear_advisor'", "'Smoke'", 1)
        [reply] = await self.websocket(
            [{"type": "render_template", "template": content, "strict": True,
              "report_errors": True}]
        )  # fmt: skip
        html = reply.get("event", {}).get("result", "")
        self.check(
            "dashboard card renders in strict mode",
            "<h1>" in html
            and html.count("<summary><b>") == 2
            and "None" not in html
            and "not available" not in html,
            reply,
        )
        return entry_id

    async def phase_restart(self) -> None:
        """Persistence and evaluation after a restart."""
        departure = await self.until(lambda: self.state("time.smoke_outbound_departure"))
        self.check(
            "departure time persisted",
            departure and departure["state"] == "07:15:00",
            departure,
        )

        async def ready() -> bool:
            sensor = await self.state("sensor.smoke_recommendation_outbound")
            return bool(sensor and sensor["attributes"]["status"] in ("ok", "uncertain"))

        self.check("recommendation available after restart", await self.until(ready, 120))

    async def phase_remove(self, entry_id: str) -> None:
        """Removal leaves nothing behind."""
        async with self.session.delete(
            f"{self.base}/api/config/config_entries/entry/{entry_id}", headers=self.headers
        ) as resp:
            self.check("entry removed", resp.status == 200, resp.status)
        await asyncio.sleep(2)
        self.check("entities removed", await self.state("sensor.smoke_recommendation_now") is None)
        storage = self.docker("exec", self.container, "ls", "/config/.storage")
        self.check("storage file removed", DOMAIN not in storage, storage)
        logs = subprocess.run(
            ["docker", "logs", self.container], capture_output=True, text=True, check=False
        )
        problems = [
            line
            for line in (logs.stdout + logs.stderr).splitlines()
            if DOMAIN in line and ("ERROR" in line or "Traceback" in line)
        ]
        self.check("no errors of the integration in the log", not problems, problems[:5])

    async def run(self) -> int:
        """Run all phases; always remove the container."""
        print(f"Image: {IMAGE}")
        self.start()
        try:
            async with aiohttp.ClientSession() as self.session:
                await self.wait_http()
                await self.login()
                entry_id = await self.phase_install()
                self.docker("restart", self.container)
                self.locate()
                await self.wait_http()
                await self.login()
                await self.phase_restart()
                await self.phase_remove(entry_id)
        finally:
            self.stop()
        failed = [name for name, ok, _ in self.results if not ok]
        print(f"\n{len(self.results) - len(failed)}/{len(self.results)} checks passed")
        return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(Smoke().run()))
