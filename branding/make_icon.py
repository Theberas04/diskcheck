"""Genereert branding/app.ico in Werdens Media stijl (gradient + W-mark)."""
import pathlib, sys

try:
    from PIL import Image, ImageDraw
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pillow", "-q"])
    from PIL import Image, ImageDraw

OUT = pathlib.Path(__file__).parent / "app.ico"
SIZES = [16, 24, 32, 48, 64, 128, 256]


def lerp(a, b, t):
    return int(a + t * (b - a))


def gradient_color(t):
    """#5ff0e8 → #2ea3f2 → #1e73be"""
    stops = [
        (0.0,  0x5f, 0xf0, 0xe8),
        (0.5,  0x2e, 0xa3, 0xf2),
        (1.0,  0x1e, 0x73, 0xbe),
    ]
    if t <= 0.5:
        t2 = t / 0.5
        r1, g1, b1 = stops[0][1], stops[0][2], stops[0][3]
        r2, g2, b2 = stops[1][1], stops[1][2], stops[1][3]
    else:
        t2 = (t - 0.5) / 0.5
        r1, g1, b1 = stops[1][1], stops[1][2], stops[1][3]
        r2, g2, b2 = stops[2][1], stops[2][2], stops[2][3]
    return lerp(r1, r2, t2), lerp(g1, g2, t2), lerp(b1, b2, t2)


def make_frame(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # Gradient achtergrond (links-naar-rechts)
    for x in range(size):
        r, g, b = gradient_color(x / max(1, size - 1))
        for y in range(size):
            img.putpixel((x, y), (r, g, b, 255))

    # Ronde hoeken
    mask = Image.new("L", (size, size), 0)
    md   = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, size - 1, size - 1], radius=size // 5, fill=255)
    img.putalpha(mask)

    # Drie witte diagonale strepen (W-stijl)
    d    = ImageDraw.Draw(img)
    half = int(size * 0.30)
    cx   = size // 2
    cy   = size // 2
    bw   = max(2, size // 8)
    for offset in [-int(size * 0.17), 0, int(size * 0.17)]:
        x1 = cx - half + offset
        y1 = cy + half
        x2 = cx + half + offset
        y2 = cy - half
        d.line([(x1, y1), (x2, y2)], fill=(255, 255, 255, 255), width=bw)

    return img


frames = [make_frame(s) for s in SIZES]
frames[0].save(OUT, format="ICO", sizes=[(s, s) for s in SIZES],
               append_images=frames[1:])
print(f"Icon opgeslagen: {OUT}  ({OUT.stat().st_size} bytes)")
