"""Generate the PNG icons from a simple heart shape using only the standard library.

Run from the repository root:  python pwa/tools/make_icons.py
"""

import struct
import zlib
from pathlib import Path

GREEN = (15, 107, 92)
WHITE = (255, 255, 255)


def inside_heart(x: float, y: float) -> bool:
    # Implicit heart curve on coordinates scaled to roughly [-1.3, 1.3].
    return (x * x + y * y - 1) ** 3 - x * x * y ** 3 <= 0


def render(size: int, heart_scale: float, rounded: bool) -> bytes:
    rows = []
    radius = size * 0.19
    for py in range(size):
        row = bytearray([0])  # filter type 0
        for px in range(size):
            r, g, b, a = GREEN[0], GREEN[1], GREEN[2], 255
            if rounded:
                cx = min(max(px, radius), size - radius)
                cy = min(max(py, radius), size - radius)
                if (px - cx) ** 2 + (py - cy) ** 2 > radius ** 2:
                    r = g = b = a = 0
            if a:
                x = (px / size - 0.5) * 2 / heart_scale * 1.25
                y = -((py / size - 0.5) * 2 / heart_scale * 1.25) + 0.1
                if inside_heart(x, y):
                    r, g, b = WHITE
            row += bytes((r, g, b, a))
        rows.append(bytes(row))
    return b"".join(rows)


def write_png(path: Path, size: int, heart_scale: float, rounded: bool) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    raw = render(size, heart_scale, rounded)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    )


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "icons"
    out.mkdir(exist_ok=True)
    write_png(out / "icon-192.png", 192, 0.8, rounded=True)
    write_png(out / "icon-512.png", 512, 0.8, rounded=True)
    # Maskable: full-bleed background and the heart kept inside the central safe zone.
    write_png(out / "icon-maskable-512.png", 512, 0.55, rounded=False)
    print("icons written to", out)
