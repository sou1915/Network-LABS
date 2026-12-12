"""Device pictures with smooth edges, drawn without an image library.

Each picture is a list of polygons in a 100 x 100 box, painted in order. A picture is
sampled 4 x 4 times per pixel and the samples are averaged, so edges are soft at any size;
the result is a PNG image, which Tk shows as it is.
"""

from __future__ import annotations

import math
import struct
import zlib
from functools import lru_cache

SAMPLES = 4  # per pixel, in each direction
Point = tuple[float, float]

ROUTER = '#1b5e9b'
SWITCH = '#2a77b5'
CASE = '#3c4a57'
SCREEN = '#cfe2f5'
SLOT = '#71808d'
LIGHT = '#43b05c'
WHITE = '#ffffff'
CLOUD = '#5f93c9'


def ellipse(cx: float, cy: float, rx: float, ry: float, steps: int = 64) -> list[Point]:
    angles = [2 * math.pi * step / steps for step in range(steps)]
    return [(cx + rx * math.cos(angle), cy + ry * math.sin(angle)) for angle in angles]


def rounded(x0: float, y0: float, x1: float, y1: float, r: float) -> list[Point]:
    """A rectangle with round corners of radius R."""
    corners = ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90),
               (x0 + r, y0 + r, 180))
    points = []
    for cx, cy, start in corners:
        for step in range(9):
            angle = math.radians(start + 90 * step / 8)
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def arrow(x0: float, y0: float, x1: float, y1: float, shaft: float = 9, head: float = 24,
          length: float = 17) -> list[Point]:
    """An arrow from (X0, Y0) to its tip (X1, Y1)."""
    size = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / size, (y1 - y0) / size
    nx, ny = -uy, ux
    bx, by = x1 - ux * length, y1 - uy * length  # where the head starts
    s, h = shaft / 2, head / 2
    return [(x0 + nx * s, y0 + ny * s), (bx + nx * s, by + ny * s), (bx + nx * h, by + ny * h),
            (x1, y1), (bx - nx * h, by - ny * h), (bx - nx * s, by - ny * s),
            (x0 - nx * s, y0 - ny * s)]


# Round for a router, flat for a switch and a cloud for the Internet, as on network diagrams.
PICTURES = {
    'router': [
        (ellipse(50, 50, 46, 46), ROUTER),
        (arrow(24, 24, 45, 45), WHITE),
        (arrow(76, 76, 55, 55), WHITE),
        (arrow(57, 43, 79, 21), WHITE),
        (arrow(43, 57, 21, 79), WHITE),
    ],
    'switch': [
        (rounded(4, 20, 96, 80, 12), SWITCH),
        (arrow(18, 39, 82, 39), WHITE),
        (arrow(82, 61, 18, 61), WHITE),
    ],
    'pc': [
        (rounded(6, 8, 94, 70, 7), CASE),
        (rounded(13, 15, 87, 63, 2), SCREEN),
        ([(42, 70), (58, 70), (62, 84), (38, 84)], CASE),
        (rounded(24, 83, 76, 92, 4), CASE),
    ],
    'server': [
        (rounded(26, 4, 74, 96, 7), CASE),
        (rounded(34, 15, 66, 22, 2), SLOT),
        (rounded(34, 28, 66, 35, 2), SLOT),
        (rounded(34, 41, 66, 48, 2), SLOT),
        (ellipse(50, 80, 5, 5, 24), LIGHT),
    ],
    'internet': [
        (rounded(6, 48, 94, 80, 16), CLOUD),
        (ellipse(31, 52, 19, 17), CLOUD),
        (ellipse(54, 42, 24, 23), CLOUD),
        (ellipse(76, 55, 16, 15), CLOUD),
    ],
}


def picture_of(model) -> str:
    """The picture a device model is drawn with."""
    return model.id if model.kind == 'pc' else model.kind


@lru_cache(maxsize=None)
def png(picture: str, size: int) -> bytes:
    """PICTURE drawn on SIZE x SIZE pixels, as a PNG file with transparency."""
    return encode(render(PICTURES[picture], size))


def render(shapes, size: int) -> list[list[tuple[int, int, int, int]]]:
    """Rows of RGBA pixels: SHAPES, (polygon, '#rrggbb') pairs, painted in order."""
    width = size * SAMPLES
    grid = [[0] * width for _ in range(width)]
    scale = width / 100
    colours = [(0, 0, 0)]
    for index, (polygon, colour) in enumerate(shapes, 1):
        colours.append(tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5)))
        _fill(grid, [(x * scale, y * scale) for x, y in polygon], index)
    return _average(grid, colours, size)


def _fill(grid: list[list[int]], points: list[Point], index: int) -> None:
    """Give the samples inside POINTS (even-odd rule) the colour INDEX."""
    width = len(grid[0])
    edges = list(zip(points, points[1:] + points[:1]))
    top = max(0, int(min(y for _, y in points)))
    bottom = min(len(grid), int(max(y for _, y in points)) + 1)
    for row in range(top, bottom):
        y = row + 0.5  # the sample sits in the middle of its cell
        crossings = sorted(x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                           for (x0, y0), (x1, y1) in edges if (y0 <= y) != (y1 <= y))
        for start, end in zip(crossings[::2], crossings[1::2]):
            first = max(0, math.ceil(start - 0.5))
            last = min(width, math.ceil(end - 0.5))
            if first < last:
                grid[row][first:last] = [index] * (last - first)


def _average(grid: list[list[int]], colours: list, size: int) -> list[list[tuple]]:
    rows = []
    area = SAMPLES * SAMPLES
    for y in range(size):
        band = grid[y * SAMPLES:(y + 1) * SAMPLES]
        row = []
        for x in range(size):
            red = green = blue = count = 0
            for line in band:
                for index in line[x * SAMPLES:(x + 1) * SAMPLES]:
                    if index:
                        r, g, b = colours[index]
                        red += r
                        green += g
                        blue += b
                        count += 1
            if count:
                row.append((red // count, green // count, blue // count,
                            round(255 * count / area)))
            else:
                row.append((0, 0, 0, 0))
        rows.append(row)
    return rows


def encode(rows: list[list[tuple[int, int, int, int]]]) -> bytes:
    """A PNG file (8-bit RGBA, not interlaced) for ROWS."""
    raw = b''.join(b'\x00' + bytes(value for pixel in row for value in pixel) for row in rows)
    header = struct.pack('>IIBBBBB', len(rows[0]), len(rows), 8, 6, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', header) + _chunk(b'IDAT', zlib.compress(raw))
            + _chunk(b'IEND', b''))


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', crc)
