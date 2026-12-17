"""Pictures with smooth edges, drawn without an image library.

A picture is a list of shapes in its own box of units (its view), painted in order. A shape
is a region (one polygon, or several painted alike) and its paint: a colour, a colour with
an opacity, or a gradient. Each pixel is sampled 4 x 4 times and the samples are averaged,
so edges are soft at any size; the result is a PNG image, which Tk shows as it is. The
pictures themselves are in art.py.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple

SAMPLES = 4  # per pixel, in each direction
Point = tuple[float, float]


@dataclass(frozen=True)
class Gradient:
    """Colours spread evenly from the top left corner of a box toward (X2, Y2), in units
    of that box, as SVG's linearGradient does. The box is the shape's own, unless BOX
    (x0, y0, x1, y1) gives one that several shapes share."""
    stops: tuple[str, ...]
    x2: float = 0.85
    y2: float = 0.7
    box: tuple[float, float, float, float] | None = None


class Picture(NamedTuple):
    view: tuple[float, float]  # width and height of its box of units
    shapes: list


def ellipse(cx: float, cy: float, rx: float, ry: float, steps: int = 64) -> list[Point]:
    return arc(cx, cy, rx, ry, 0, 360, steps)[:-1]


def arc(cx: float, cy: float, rx: float, ry: float, start: float, end: float,
        steps: int = 32) -> list[Point]:
    """Points of an ellipse from angle START to END, in degrees (90 is the bottom)."""
    angles = [math.radians(start + (end - start) * step / steps) for step in range(steps + 1)]
    return [(cx + rx * math.cos(angle), cy + ry * math.sin(angle)) for angle in angles]


def rounded(x0: float, y0: float, x1: float, y1: float, r: float) -> list[Point]:
    """A rectangle with round corners of radius R."""
    corners = ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90),
               (x0 + r, y0 + r, 180))
    points = []
    for cx, cy, start in corners:
        points += arc(cx, cy, r, r, start, start + 90, 8)
    return points


def transform(points: list[Point], a: float, b: float, c: float, d: float, e: float = 0,
              f: float = 0) -> list[Point]:
    """POINTS moved by the matrix (a b c d e f), as SVG's matrix() moves them."""
    return [(a * x + c * y + e, b * x + d * y + f) for x, y in points]


def rotate(points: list[Point], degrees: float) -> list[Point]:
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return transform(points, cos, sin, -sin, cos)


def stroke(points: list[Point], width: float, closed: bool = False) -> list[list[Point]]:
    """A line of WIDTH along POINTS, with round joins and ends: a region of polygons."""
    pairs = list(zip(points, points[1:] + points[:1] if closed else points[1:]))
    half = width / 2
    region = [ellipse(x, y, half, half, 12) for x, y in points]
    for (x0, y0), (x1, y1) in pairs:
        length = math.hypot(x1 - x0, y1 - y0)
        if length:
            nx, ny = (y0 - y1) / length * half, (x1 - x0) / length * half
            region.append([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny),
                           (x0 - nx, y0 - ny)])
    return region


def dashes(start: Point, end: Point, on: float, off: float) -> list[list[Point]]:
    """The dashes of a dashed line from START to END, each as a pair of points."""
    (x0, y0), (x1, y1) = start, end
    length = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    found, at = [], 0.0
    while at < length:
        stop = min(at + on, length)
        found.append([(x0 + ux * at, y0 + uy * at), (x0 + ux * stop, y0 + uy * stop)])
        at = stop + off
    return found


@lru_cache(maxsize=None)
def png(name: str, width: int) -> bytes:
    """Picture NAME (art.py), WIDTH pixels wide, as a PNG file with transparency."""
    from .art import PICTURES
    return encode(render(PICTURES[name], width))


def height_of(picture: Picture, width: int) -> int:
    view_width, view_height = picture.view
    return max(1, round(width * view_height / view_width))


def render(picture: Picture, width: int) -> list[list[tuple[int, int, int, int]]]:
    """Rows of RGBA pixels: PICTURE drawn WIDTH pixels wide."""
    height = height_of(picture, width)
    scale = width * SAMPLES / picture.view[0]  # samples per unit
    grid = [[0] * (width * SAMPLES) for _ in range(height * SAMPLES)]
    paints = [None]
    for index, (region, paint) in enumerate(picture.shapes, 1):
        polygons = region if isinstance(region[0], list) else [region]
        paints.append(_paint(paint, polygons))
        for polygon in polygons:
            _fill(grid, [(x * scale, y * scale) for x, y in polygon], index)
    return _average(grid, paints, width, height, SAMPLES / scale)


def _paint(paint, polygons: list[list[Point]]):
    """PAINT made ready: (colour, opacity), or (gradient, opacity, box)."""
    if isinstance(paint, Gradient):
        points = [point for polygon in polygons for point in polygon]
        box = paint.box or (min(x for x, _ in points), min(y for _, y in points),
                            max(x for x, _ in points), max(y for _, y in points))
        return [_rgb(stop) for stop in paint.stops], 1.0, (paint, box)
    colour, opacity = (paint, 1.0) if isinstance(paint, str) else paint
    return _rgb(colour), opacity, None


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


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


def _colour(paint, x: float, y: float) -> tuple[int, int, int]:
    """PAINT's colour at the point (X, Y) of the picture's box."""
    colours, _, gradient = paint
    if gradient is None:
        return colours
    spec, (x0, y0, x1, y1) = gradient
    u = (x - x0) / ((x1 - x0) or 1)
    v = (y - y0) / ((y1 - y0) or 1)
    along = (u * spec.x2 + v * spec.y2) / (spec.x2 ** 2 + spec.y2 ** 2)
    along = min(1.0, max(0.0, along)) * (len(colours) - 1)
    low = min(int(along), len(colours) - 2)
    part = along - low
    return tuple(round(a + (b - a) * part) for a, b in zip(colours[low], colours[low + 1]))


def _average(grid, paints: list, width: int, height: int, unit: float) -> list[list[tuple]]:
    """Each pixel: the colours of its samples, weighted by their opacity. UNIT: the size of
    a pixel in the picture's units."""
    rows = []
    area = SAMPLES * SAMPLES
    for y in range(height):
        band = grid[y * SAMPLES:(y + 1) * SAMPLES]
        row = []
        for x in range(width):
            counts: dict[int, int] = {}
            for line in band:
                for index in line[x * SAMPLES:(x + 1) * SAMPLES]:
                    if index:
                        counts[index] = counts.get(index, 0) + 1
            red = green = blue = weight = 0.0
            for index, count in counts.items():
                paint = paints[index]
                r, g, b = _colour(paint, (x + 0.5) * unit, (y + 0.5) * unit)
                share = count * paint[1]
                red, green, blue = red + r * share, green + g * share, blue + b * share
                weight += share
            if weight:
                row.append((round(red / weight), round(green / weight), round(blue / weight),
                            round(255 * weight / area)))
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
