from pathlib import Path
import hashlib
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


class MockCoverProvider:
    """Text-free procedural artwork. No remote assets, model or font dependencies."""

    def generate(self, directory: Path, *, prompt: str = "", theme: str = 'amber-night', redraw: bool = False) -> list[Path]:
        directory.mkdir(parents=True, exist_ok=True)
        paths = []
        palettes = [((17, 28, 31), (179, 112, 48)), ((39, 31, 29), (175, 151, 101)), ((25, 35, 40), (134, 162, 155))]
        if theme == 'blue-rain': palettes = [((12, 26, 45), (90, 151, 182)), ((18, 32, 47), (111, 147, 175)), ((24, 26, 42), (148, 158, 183))]
        elif theme == 'sepia-road': palettes = [((42, 28, 20), (213, 155, 97)), ((31, 25, 22), (176, 137, 96)), ((38, 32, 22), (196, 173, 110))]
        seed = int(hashlib.sha256(directory.name.encode()).hexdigest()[:8],16)
        for variant, (base, glow) in enumerate(palettes):
            rng = np.random.default_rng(seed + variant)
            yy, xx = np.mgrid[0:900, 0:900]
            light = np.exp(-((xx-580)**2 + (yy-390)**2) / 105000)
            pixels = np.zeros((900, 900, 3), dtype=np.float32)
            for c in range(3): pixels[:, :, c] = base[c] + (glow[c]-base[c]) * light
            pixels += rng.normal(0, 2.2, (900, 900, 1))
            im = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8), "RGB")
            d = ImageDraw.Draw(im)
            d.rectangle((0, 680, 900, 900), fill=(12, 18, 20))
            d.rectangle((570, 180, 590, 700), fill=(18, 20, 20))
            d.ellipse((526, 195, 634, 252), fill=(216, 162, 85))
            for _ in range(115):
                x, y = rng.integers(15, 890, 2)
                d.line((int(x), int(y), int(x-10), int(y+int(rng.integers(8, 50)))), fill=(83, 91, 89), width=1)
            d.rectangle((170, 0, 194, 900), fill=(12, 17, 18))
            d.rectangle((0, 548, 900, 566), fill=(12, 17, 18))
            d.ellipse((245, 727, 725, 1050), fill=(37, 32, 27))
            d.ellipse((310, 754, 660, 991), outline=(120, 93, 60), width=2)
            im = im.filter(ImageFilter.GaussianBlur(.35)).resize((3000, 3000), Image.Resampling.LANCZOS)
            path = directory / f"cover_{variant+1}.jpg"
            im.save(path, "JPEG", quality=94, subsampling=0)
            paths.append(path)
        return paths
