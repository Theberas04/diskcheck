"""Genereert branding/app.ico voor DiskCheck."""
import pathlib

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pillow", "-q"])
    from PIL import Image, ImageDraw, ImageFont

OUT = pathlib.Path(__file__).parent / "app.ico"

SIZES = [16, 24, 32, 48, 64, 128, 256]

def make_frame(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Ronde achtergrond – donkerblauw
    margin = max(1, size // 10)
    d.ellipse([margin, margin, size - margin, size - margin], fill="#1A237E")
    # Wit schijf-icoon (gestileerde ring + kruis)
    cx, cy, r = size // 2, size // 2, int(size * 0.3)
    ring = max(1, size // 14)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline="white", width=ring)
    d.ellipse([cx - ring, cy - ring, cx + ring, cy + ring], fill="white")
    return img

frames = [make_frame(s) for s in SIZES]
frames[0].save(OUT, format="ICO", sizes=[(s, s) for s in SIZES],
               append_images=frames[1:])
print(f"Icon opgeslagen: {OUT}")
