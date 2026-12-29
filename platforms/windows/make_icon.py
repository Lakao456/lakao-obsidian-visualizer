#!/usr/bin/env python3
"""Draws the app icon and writes it as a Windows .ico (16, 32, 48 and 256 px). Standard library only.

    python make_icon.py build/visualizer.ico
"""
import math
import struct
import sys
import zlib

# A small graph on a dark rounded square: (x, y, radius, colour) in a 0..1 box, and the links between the dots.
DOTS = [(0.50, 0.46, 0.105, (181, 146, 255)), (0.24, 0.30, 0.060, (91, 157, 255)), (0.77, 0.27, 0.070, (53, 208, 186)),
        (0.27, 0.74, 0.072, (255, 179, 71)), (0.74, 0.73, 0.058, (255, 120, 150)), (0.50, 0.17, 0.036, (140, 150, 180))]
LINKS = [(0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (1, 3), (2, 4)]
BG = (10, 12, 22)


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def over(dst, col, a):
    return tuple(dst[i] + (col[i] - dst[i]) * a for i in range(3))


def draw(size):
    """RGBA rows, top to bottom."""
    aa = 1.2 / size                       # edge softness, in box units
    corner = 0.22
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            u, v = (x + 0.5) / size, (y + 0.5) / size
            # rounded square
            qx, qy = max(abs(u - 0.5) - (0.5 - corner), 0.0), max(abs(v - 0.5) - (0.5 - corner), 0.0)
            alpha = max(0.0, min(1.0, (corner - math.hypot(qx, qy)) / aa + 0.5))
            col = BG
            for a, b in LINKS:
                d = seg_dist(u, v, DOTS[a][0], DOTS[a][1], DOTS[b][0], DOTS[b][1])
                w = max(0.012, 0.9 / size)
                col = over(col, (120, 110, 190), 0.75 * max(0.0, min(1.0, (w - d) / aa + 0.5)))
            for cx, cy, r, c in DOTS:
                d = math.hypot(u - cx, v - cy)
                r = max(r, 1.3 / size)
                col = over(col, c, 0.22 * max(0.0, 1.0 - d / (r * 2.2)))          # glow
                col = over(col, c, max(0.0, min(1.0, (r - d) / aa + 0.5)))
            row += bytes((int(col[0] + 0.5), int(col[1] + 0.5), int(col[2] + 0.5), int(alpha * 255 + 0.5)))
        rows.append(bytes(row))
    return rows


def png(rows, size):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def dib(rows, size):
    """32-bit bitmap the way .ico wants it: header with doubled height, BGRA rows bottom-up, then an empty mask."""
    head = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pix = b"".join(bytes(b for i in range(0, len(r), 4) for b in (r[i + 2], r[i + 1], r[i], r[i + 3])) for r in reversed(rows))
    mask = bytes(((size + 31) // 32) * 4) * size
    return head + pix + mask


def ico(sizes=(16, 32, 48, 256)):
    images = []
    for s in sizes:
        rows = draw(s)
        images.append((s, png(rows, s) if s >= 256 else dib(rows, s)))
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for s, data in images:
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(d for _, d in images)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "visualizer.ico"
    with open(target, "wb") as fh:
        fh.write(ico())
    print("Icon written: " + target)
