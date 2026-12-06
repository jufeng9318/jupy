"""
Generate the icon file of the strategy manager app.

Run with:
    python examples/strategy_manager/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw


ICON_PATH: Path = Path(__file__).parent.parent.parent.joinpath(
    "vnpy", "trader", "ui", "ico", "strategy.ico"
)

SIZE: int = 256


def draw_icon() -> Image.Image:
    """
    Draw a simple chart with a strategy line.
    """
    image: Image.Image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw: ImageDraw.ImageDraw = ImageDraw.Draw(image)

    margin: int = 20
    draw.rounded_rectangle(
        [margin, margin, SIZE - margin, SIZE - margin],
        radius=36,
        fill=(30, 34, 42, 255)
    )

    # Grid lines
    for i in range(1, 4):
        y: int = margin + (SIZE - 2 * margin) * i // 4
        draw.line([margin + 12, y, SIZE - margin - 12, y], fill=(62, 70, 84, 255), width=4)

    # Bar chart
    bar_width: int = 26
    gap: int = 16
    base_y: int = SIZE - margin - 34
    heights: list[int] = [46, 78, 58, 104, 86, 130]

    start_x: int = margin + 30

    for i, height in enumerate(heights):
        x0: int = start_x + i * (bar_width + gap)
        draw.rounded_rectangle(
            [x0, base_y - height, x0 + bar_width, base_y],
            radius=6,
            fill=(15, 220, 120, 255)
        )

    # Strategy line overlay
    points: list[tuple[int, int]] = []
    for i, height in enumerate(heights):
        x0: int = start_x + i * (bar_width + gap) + bar_width // 2
        points.append((x0, base_y - height - 26))

    draw.line(points, fill=(255, 176, 46, 255), width=10, joint="curve")

    for point in points:
        radius: int = 8
        draw.ellipse(
            [point[0] - radius, point[1] - radius, point[0] + radius, point[1] + radius],
            fill=(255, 214, 120, 255),
            outline=(30, 34, 42, 255),
            width=3
        )

    return image


def main() -> None:
    """
    Save the icon.
    """
    image: Image.Image = draw_icon()

    ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
    image.save(ICON_PATH, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    print(f"图标已保存: {ICON_PATH}")


if __name__ == "__main__":
    main()
