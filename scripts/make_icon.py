"""Generate the brand icons (custom_components/cycling_gear_advisor/brand/).

Draws a bicycle with a rain drop on a rounded square. Rendered at 4x and
downsampled for anti-aliasing. Run: ``uv run python scripts/make_icon.py``.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

BRAND = Path(__file__).resolve().parents[1] / "custom_components" / "cycling_gear_advisor" / "brand"
BACKGROUND = (25, 118, 210, 255)
FOREGROUND = (255, 255, 255, 255)
DROP = (128, 222, 234, 255)


def draw(size: int) -> Image.Image:
    """Icon of the given edge length."""
    scale = 4
    s = size * scale
    image = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill=BACKGROUND)

    def p(x: float, y: float) -> tuple[int, int]:
        return int(x * s), int(y * s)

    width = int(s * 0.045)
    radius = 0.17
    rear, front = (0.29, 0.66), (0.71, 0.66)
    for cx, cy in (rear, front):
        d.ellipse(
            (*p(cx - radius, cy - radius), *p(cx + radius, cy + radius)),
            outline=FOREGROUND,
            width=width,
        )
    crank = (0.47, 0.66)
    seat = (0.40, 0.42)
    head = (0.63, 0.40)
    frame = [rear, crank, head, front, head, (0.47 + 0.05, 0.42), seat, rear, seat, crank]
    d.line([p(*point) for point in frame], fill=FOREGROUND, width=width, joint="curve")
    d.line([p(0.34, 0.40), p(0.46, 0.40)], fill=FOREGROUND, width=width)  # saddle
    d.line([p(0.63, 0.40), p(0.60, 0.31), p(0.69, 0.30)], fill=FOREGROUND, width=width)  # bars
    # rain drop
    d.ellipse((*p(0.70, 0.17), *p(0.84, 0.31)), fill=DROP)
    d.polygon([p(0.705, 0.225), p(0.77, 0.09), p(0.835, 0.225)], fill=DROP)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    """Write icon.png (256 px) and icon@2x.png (512 px)."""
    BRAND.mkdir(parents=True, exist_ok=True)
    draw(256).save(BRAND / "icon.png", optimize=True)
    draw(512).save(BRAND / "icon@2x.png", optimize=True)


if __name__ == "__main__":
    main()
