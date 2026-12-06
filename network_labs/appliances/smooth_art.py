"""Antialiased device tiles, icons and rounded boxes. Tk draws a canvas's lines, ovals and polygons on Linux without
antialiasing: a tile's rounded corners, its icon's strokes, its state dot and a card's corners come out with stepped
edges, which show as soon as one looks closely. studio_art draws on a Recorder instead, which keeps each shape; this
module turns the shapes into an RGBA picture (each pixel takes its share of each shape, from its signed distance to the
shape's edge), in pure Python, once per drawing, colours and size, and the canvas shows the picture.

Supported: create_line (round caps, arrow heads, smooth splines), create_oval, create_arc (its outline), create_polygon
(fill, outline) and rounded rectangles; anything else (a dash, a stipple, text) leaves the drawing to the canvas."""
import base64
import collections
import itertools
import math
import struct
import tkinter as tk
import zlib

# Tk's smooth rounded rectangle (studio_art.rounded, soft_widgets.rounded_box) makes each corner a parabola from r/2 along
# one side to r/2 along the other; the circle through the parabola's middle, tangent to both sides, has this share of r
# for its radius and stays within a hundredth of r of the parabola: the same corner, drawn smooth.
TK_CORNER = 1 / (8 * (1 - math.sqrt(.5)))
LARGE = 40000  # pixels: a larger box is drawn in pieces (its corners as pictures, the rest as rectangles)
_RGB = {}
_PNG = collections.OrderedDict()  # the pictures already made, the latest last
_KEEP = 600
_PIECES = itertools.count(1)


class Unsupported(Exception):
    """A shape this module does not draw (the caller then draws it on the canvas)."""


def rgb(widget, colour, role='surface'):
    """COLOUR (a Tk colour name or #rrggbb) as three shares of 1, or None for no colour. Under design.install, every colour
    a canvas item is given goes through design.tone (the studio's code sets colours for a dark window), and a picture's
    the same way: ROLE 'surface' for a shape's fill, 'line' for an outline or a line, as for the item it stands for."""
    if not colour:
        return None
    if getattr(tk.Misc, '_studio_options', None) is not None:
        from .design import tone
        colour = tone(colour, role)
    if colour not in _RGB:
        _RGB[colour] = tuple(value / 65535 for value in widget.winfo_rgb(colour))
    return _RGB[colour]


class Recorder:
    """Stands for a Tk canvas: keeps the shapes studio_art draws, in its units, with their colours as RGB."""

    def __init__(self, canvas):
        self.canvas, self.shapes = canvas, []

    def cget(self, option):
        return self.canvas.cget(option)

    def add(self, kind, geometry, fill, outline, width, tags):
        colour = rgb(self.canvas, outline, 'line')
        self.shapes.append((kind, tuple(geometry), rgb(self.canvas, fill), colour, float(width) if colour else 0.,
                            tuple(tags)))

    def rounded_rect(self, x1, y1, x2, y2, r, fill='', outline='', width=1, tags=(), **options):
        """studio_art.rounded's rectangle, corners as Tk draws them (TK_CORNER)."""
        _plain(options, 'joinstyle')
        self.add('rect', (x1, y1, x2, y2, max(0., min(r, (x2 - x1) / 2, (y2 - y1) / 2)) * TK_CORNER), fill, outline, width,
                 tags)

    def create_oval(self, x1, y1, x2, y2, fill='', outline='black', width=1, tags=(), **options):
        _plain(options)
        self.add('oval', (x1, y1, x2, y2), fill, outline, width, tags)

    def create_polygon(self, *points, fill='black', outline='', width=1, tags=(), smooth=False, **options):
        _plain(options, 'joinstyle')
        if smooth:
            raise Unsupported('smooth polygon')
        self.add('polygon', _flat(points), fill, outline, width, tags)

    def create_line(self, *points, fill='black', width=1, tags=(), arrow='none', arrowshape=(8, 10, 3), smooth=False,
                    splinesteps=12, capstyle='butt', **options):
        _plain(options, 'joinstyle')
        if capstyle != 'round':
            raise Unsupported(f'{capstyle} caps')
        points, width = _flat(points), float(width)
        if smooth and len(points) > 4:
            points = _spline(points, int(splinesteps))
        heads = []
        for end in {'first': ('first',), 'last': ('last',), 'both': ('first', 'last')}.get(arrow, ()):
            head, points = _arrow_head(points, end, width, arrowshape)
            heads.append((end, head))
        self.add('line', points, '', fill, width, tags)
        for end, head in heads:  # (render moves a head with its end of the line)
            self.add('polygon', head, fill, '', 0, tuple(tags) + ('smooth-head:' + end,))

    def create_arc(self, x1, y1, x2, y2, start=0., extent=90., style='pieslice', outline='black', width=1, tags=(),
                   **options):
        """An arc's outline (style « arc »), as a line along it."""
        _plain(options)
        if style != 'arc':
            raise Unsupported(f'{style} arc')
        cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
        steps = max(8, math.ceil(abs(float(extent)) / 6))
        angles = [math.radians(float(start) + float(extent) * step / steps) for step in range(steps + 1)]
        self.add('line', [c for a in angles for c in (cx + rx * math.cos(a), cy - ry * math.sin(a))], '', outline, width, tags)

    def create_text(self, *args, **options):
        raise Unsupported('text')


def _plain(options, *allowed):
    """Options a shape may carry that change nothing here; any other (a dash, a stipple…) is not drawn here."""
    extra = set(options) - set(allowed)
    if extra:
        raise Unsupported(', '.join(sorted(extra)))


def _flat(points):
    flat = []
    for value in points:
        if isinstance(value, (tuple, list)):
            flat.extend(value)
        else:
            flat.append(value)
    return [float(value) for value in flat]


def _spline(points, steps):
    """Tk's smooth line: parabolic arcs from the start, through the middles of the segments, to the end."""
    pairs = list(zip(points[::2], points[1::2]))
    result = [pairs[0]]
    for i in range(1, len(pairs) - 1):
        start = pairs[0] if i == 1 else ((pairs[i - 1][0] + pairs[i][0]) / 2, (pairs[i - 1][1] + pairs[i][1]) / 2)
        end = pairs[-1] if i == len(pairs) - 2 else ((pairs[i][0] + pairs[i + 1][0]) / 2, (pairs[i][1] + pairs[i + 1][1]) / 2)
        for step in range(1, steps + 1):
            t = step / steps
            result.append(tuple((1 - t) ** 2 * a + 2 * t * (1 - t) * c + t * t * b for a, c, b in zip(start, pairs[i], end)))
    return [value for pair in result for value in pair]


def _arrow_head(points, end, width, shape):
    """Tk's arrow head at END of a line (ConfigureArrows in tkCanvLine.c): its polygon, and the line drawn back to meet it."""
    a, b, c = shape[0] + .001, shape[1] + .001, shape[2] + width / 2 + .001
    tip, near = (points[-2:], points[-4:-2]) if end == 'last' else (points[:2], points[2:4])
    dx, dy = tip[0] - near[0], tip[1] - near[1]
    length = math.hypot(dx, dy)
    cos, sin = (dx / length, dy / length) if length else (0., 0.)
    height = (width / 2) / c
    backup = height * b + a * (1 - height) / 2
    neck = (tip[0] - a * cos, tip[1] - a * sin)
    first = (tip[0] - b * cos + c * sin, tip[1] - b * sin - c * cos)
    second = (tip[0] - b * cos - c * sin, tip[1] - b * sin + c * cos)
    head = (*tip, *first, *(first[i] * height + neck[i] * (1 - height) for i in (0, 1)),
            *(second[i] * height + neck[i] * (1 - height) for i in (0, 1)), *second)
    moved = [tip[0] - backup * cos, tip[1] - backup * sin]
    return head, (points[:-2] + moved if end == 'last' else moved + points[2:])


# ---- the pictures ----

def _distance(kind, geometry):
    """The signed distance from a point to the shape's edge, as a function of the point: negative inside (a line has no
    inside: its distance is to the nearest of its segments)."""
    if kind == 'rect':
        x1, y1, x2, y2, r = geometry
        cx, cy, hx, hy = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2 - r, (y2 - y1) / 2 - r

        def rect(px, py):
            qx, qy = abs(px - cx) - hx, abs(py - cy) - hy
            return math.hypot(max(qx, 0.), max(qy, 0.)) + min(max(qx, qy), 0.) - r
        return rect
    if kind == 'oval':
        x1, y1, x2, y2 = geometry
        rx, ry = (x2 - x1) / 2, (y2 - y1) / 2
        cx, cy, small = x1 + rx, y1 + ry, min(rx, ry)
        if small <= 0:
            return lambda px, py: 1e9
        return lambda px, py: (math.hypot((px - cx) / rx, (py - cy) / ry) - 1) * small
    pairs = list(zip(geometry[::2], geometry[1::2]))
    ends = pairs[1:] if kind == 'line' else pairs[1:] + pairs[:1]
    segments = [(x1, y1, x2 - x1, y2 - y1, (x2 - x1) ** 2 + (y2 - y1) ** 2) for (x1, y1), (x2, y2) in zip(pairs, ends)] or \
        [(pairs[0][0], pairs[0][1], 0., 0., 0.)]

    def edge(px, py):
        best = 1e18
        for x1, y1, dx, dy, length in segments:
            t = 0. if length == 0 else ((px - x1) * dx + (py - y1) * dy) / length
            t = 0. if t < 0 else 1. if t > 1 else t
            ex, ey = px - x1 - t * dx, py - y1 - t * dy
            best = min(best, ex * ex + ey * ey)
        return math.sqrt(best)
    if kind == 'line':
        return edge

    def polygon(px, py):
        inside = False
        for x1, y1, dx, dy, length in segments:
            if (y1 > py) != (y1 + dy > py) and px < x1 + (py - y1) * dx / dy:
                inside = not inside
        return -edge(px, py) if inside else edge(px, py)
    return polygon


def _reach(kind, geometry, py, limit):
    """For a rectangle or an oval: how far from its middle, along the row at PY, its signed distance stays at most LIMIT
    (None: nowhere on the row). Beyond the reach of its outline's outer edge a pixel takes nothing from the shape; within
    the reach of the fill's inner edge, the whole of the fill."""
    if kind == 'rect':
        x1, y1, x2, y2, r = geometry
        qy, room = abs(py - (y1 + y2) / 2) - ((y2 - y1) / 2 - r), limit + r
        if qy > room:
            return None
        reach = (x2 - x1) / 2 - r + (room if qy <= 0 else math.sqrt(room * room - qy * qy))
    else:
        x1, y1, x2, y2 = geometry
        rx, ry = (x2 - x1) / 2, (y2 - y1) / 2
        if min(rx, ry) <= 0:
            return None
        k = 1 + limit / min(rx, ry)
        left = k * k - ((py - y1 - ry) / ry) ** 2 if k >= 0 else -1
        if left < 0:
            return None
        reach = rx * math.sqrt(left)
    return reach if reach >= 0 else None


def _snap(value, stroke):
    """A pixel coordinate moved (half a pixel at most) so that a STROKE-wide line along it covers whole pixels."""
    return math.floor(value) + .5 if int(stroke) % 2 else float(round(value))


def _hinted(kind, geometry, stroke):
    """GEOMETRY (in pixels) with its straight strokes on whole pixels, as a font's hinting does: a level or upright segment
    of a line or an outline moves (half a pixel at most) so that its stroke covers whole pixels rather than halves of two;
    a rectangle's or an oval's sides likewise. Returns the geometry and the moves of a line's first and last points."""
    if kind in ('rect', 'oval'):
        return tuple(_snap(value, stroke) for value in geometry[:4]) + tuple(geometry[4:]), None
    xs, ys = list(geometry[::2]), list(geometry[1::2])
    count = len(xs)
    level, upright = set(), set()
    for i in range(count - 1 if kind == 'line' else count):
        j = (i + 1) % count
        if abs(ys[i] - ys[j]) < 1e-6:
            level |= {i, j}
        if abs(xs[i] - xs[j]) < 1e-6:
            upright |= {i, j}
    xs2 = [_snap(x, stroke) if i in upright else x for i, x in enumerate(xs)]
    ys2 = [_snap(y, stroke) if i in level else y for i, y in enumerate(ys)]
    moves = {'first': (xs2[0] - xs[0], ys2[0] - ys[0]), 'last': (xs2[-1] - xs[-1], ys2[-1] - ys[-1])}
    return tuple(value for pair in zip(xs2, ys2) for value in pair), moves


def _bounds(shape):
    """The shape's box in its units, with its outline."""
    kind, geometry, fill, outline, width, tags = shape
    coordinates = geometry[:4] if kind == 'rect' else geometry
    xs, ys, margin = coordinates[::2], coordinates[1::2], width / 2
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


def _png(width, height, rows):
    """An RGBA PNG of ROWS (each a filter byte and WIDTH pixels)."""
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', width, height, 8, 6, 0, 0, 0)) + \
        chunk(b'IDAT', zlib.compress(b''.join(rows), 6)) + chunk(b'IEND', b'')


def _remember(key, found):
    _PNG[key] = found
    while len(_PNG) > _KEEP:
        _PNG.popitem(last=False)
    return found


def _known(key):
    found = _PNG.get(key)
    if found is not None:
        _PNG.move_to_end(key)
    return found


class _Pixels(dict):
    """A premultiplied pixel (r, g, b, a in shares of 1) -> its four PNG bytes, each worked out once: most pixels are the
    clear background or a shape's fill."""

    def __missing__(self, pixel):
        r, g, b, a = pixel
        found = self[pixel] = bytes(4) if a <= .002 else bytes((min(255, round(255 * r / a)), min(255, round(255 * g / a)),
                                                                min(255, round(255 * b / a)), min(255, round(255 * a))))
        return found


def render(shapes, scale=1.):
    """The SHAPES (from a Recorder) at SCALE pixels per unit, as (PNG data, width, height, x, y), where (x, y) is the
    pixel of the picture where the drawing's (0, 0) falls, on a pixel's corner: an edge on a whole unit stays sharp.

    Each shape goes over the ones before it. A pixel takes its share of a shape from the distance between its centre and
    the shape's edge (half a pixel either side); an outline is centred on the edge as Tk draws it, a whole number of pixels
    wide as Tk rounds it."""
    key = ('shapes', tuple(shapes), round(scale, 4))
    found = _known(key)
    if found is not None:
        return found
    boxes = [_bounds(shape) for shape in shapes]
    # Two pixels of room each side: a soft edge, a stroke rounded up to a whole pixel, a hinted side.
    left, top = math.floor(min(b[0] for b in boxes) * scale) - 2, math.floor(min(b[1] for b in boxes) * scale) - 2
    width = max(1, math.ceil(max(b[2] for b in boxes) * scale) + 2 - left)
    height = max(1, math.ceil(max(b[3] for b in boxes) * scale) + 2 - top)
    red, green, blue, alpha = ([0.] * (width * height) for _ in range(4))  # premultiplied by alpha
    moves = {}  # the latest line's ends, as hinting moved them
    for (kind, geometry, fill, outline, stroke, tags), box in zip(shapes, boxes):
        line = kind == 'line'
        if outline is None and (fill is None or line):
            continue  # nothing to draw
        if kind == 'rect':
            x1, y1, x2, y2, r = geometry
            geometry = ((x1 * scale - left), (y1 * scale - top), (x2 * scale - left), (y2 * scale - top), r * scale)
        else:
            geometry = tuple(value * scale - (left if i % 2 == 0 else top) for i, value in enumerate(geometry))
        # A whole number of pixels, at least one, as Tk draws its lines: an icon keeps the weight it has on the canvas.
        stroke = max(1., round(stroke * scale)) if stroke > 0 and outline is not None else 0.
        if stroke:
            geometry, ends = _hinted(kind, geometry, stroke)
            if line:
                moves = ends
        head = next((tag.split(':')[1] for tag in tags if tag.startswith('smooth-head:')), None)
        if head in moves:  # an arrow head goes where its end of the line went
            dx, dy = moves[head]
            geometry = tuple(value + (dx if i % 2 == 0 else dy) for i, value in enumerate(geometry))
        distance = _distance(kind, geometry)
        half = stroke / 2 if outline is not None else 0.
        middle = (geometry[0] + geometry[2]) / 2 if kind in ('rect', 'oval') else None
        x0, x1 = max(0, math.floor(box[0] * scale) - left - 2), min(width, math.ceil(box[2] * scale) - left + 2)
        for y in range(max(0, math.floor(box[1] * scale) - top - 2), min(height, math.ceil(box[3] * scale) - top + 2)):
            py, row = y + .5, y * width
            start, stop, deep = x0, x1, (0, 0)
            if middle is not None:  # a rectangle or an oval: only the pixels its edge passes through are worked out
                outer = _reach(kind, geometry, py, half + .5)
                if outer is None:
                    continue
                start, stop = max(x0, math.ceil(middle - outer - .5)), min(x1, math.floor(middle + outer - .5) + 1)
                inner = _reach(kind, geometry, py, -half - .5)
                if inner is not None:
                    deep = (max(start, math.ceil(middle - inner - .5)), min(stop, math.floor(middle + inner - .5) + 1))
                    if fill is not None and deep[0] < deep[1]:  # wholly the fill: no edge reaches these pixels
                        a, b = row + deep[0], row + deep[1]
                        red[a:b], green[a:b], blue[a:b] = ([value] * (b - a) for value in fill)
                        alpha[a:b] = [1.] * (b - a)
            for x in range(start, stop):
                if deep[0] <= x < deep[1]:
                    continue
                d = distance(x + .5, py)
                if line:  # the stroke along the line, no more covering than it is wide
                    cover, colour = .5 + half - d, outline
                    if cover > stroke:
                        cover = stroke
                else:
                    cover = .5 + half - d  # the shape with its outline
                    inside = .5 - half - d  # the fill within the outline
                    inside = 0. if inside < 0 else 1. if inside > 1 else inside
                    if cover > 1:
                        cover = 1.
                    if outline is None:
                        colour = fill
                    elif fill is None:
                        cover, colour = cover - inside, outline
                    elif cover > 0:  # the fill and the outline in their shares of the pixel, without a seam between them
                        colour = tuple((f * inside + e * (cover - inside)) / cover for f, e in zip(fill, outline))
                if cover <= 0:
                    continue
                if cover > 1:
                    cover = 1.
                i, keep = row + x, 1 - cover
                red[i] = colour[0] * cover + red[i] * keep
                green[i] = colour[1] * cover + green[i] * keep
                blue[i] = colour[2] * cover + blue[i] * keep
                alpha[i] = cover + alpha[i] * keep
    rows, known = [], _Pixels()
    for y in range(height):
        part = slice(y * width, (y + 1) * width)
        rows.append(b'\0' + b''.join(map(known.__getitem__, zip(red[part], green[part], blue[part], alpha[part]))))
    return _remember(key, (_png(width, height, rows), width, height, -left, -top))


def _box_rows(width, height, radius, fill, edge, stroke):
    """The rows of a rounded rectangle filling WIDTH x HEIGHT pixels, corners of RADIUS: its outline (EDGE, STROKE wide)
    runs just inside its edge, so a one-pixel outline on whole pixels stays one sharp pixel wide. The corners are worked
    out pixel by pixel; the rows and columns between them repeat."""
    cx, cy, hx, hy = width / 2, height / 2, width / 2 - radius, height / 2 - radius

    def pixel(x, y):
        qx, qy = abs(x + .5 - cx) - hx, abs(y + .5 - cy) - hy
        d = math.hypot(max(qx, 0.), max(qy, 0.)) + min(max(qx, qy), 0.) - radius
        whole = max(0., min(1., .5 - d))
        inside = max(0., min(1., .5 - d - stroke)) if edge is not None else whole
        if fill is None:
            share, colour = whole - inside, edge
        else:
            share, colour = whole, fill
            if whole > 0 and edge is not None:
                colour = tuple((f * inside + e * (whole - inside)) / whole for f, e in zip(fill, edge))
        if share <= .002:
            return bytes(4)
        return bytes((round(255 * colour[0]), round(255 * colour[1]), round(255 * colour[2]), round(255 * share)))
    reach = min(math.ceil(radius + stroke + 1), (width + 1) // 2, (height + 1) // 2)

    def row(y):  # the right half mirrors the left
        n = min(reach, width // 2)
        left = [pixel(x, y) for x in range(n)]
        return b''.join([b'\0', *left, pixel(width // 2, y) * (width - 2 * n), *left[::-1]])
    top = [row(y) for y in range(min(reach, height // 2))]  # the bottom rows mirror these
    return top + [row(height // 2)] * (height - 2 * len(top)) + top[::-1]


def box_picture(width, height, radius, fill, edge, stroke):
    """A rounded rectangle as (PNG data, width, height) — see _box_rows."""
    key = ('box', width, height, round(radius, 3), fill, edge, round(stroke, 3))
    found = _known(key)
    if found is None:
        found = _remember(key, (_png(width, height, _box_rows(width, height, radius, fill, edge, stroke)), width, height))
    return found


# ---- on the canvas ----

def photo(canvas, png):
    """PNG as a Tk image for CANVAS, made once and kept while the canvas may show it (the images none of its items shows
    any more go when many have piled up)."""
    images = canvas.__dict__.setdefault('_smooth_images', {})
    image = images.get(png)
    if image is None:
        if len(images) >= canvas.__dict__.get('_smooth_prune', 256):
            shown = {str(canvas.itemcget(item, 'image')) for item in canvas.find_all() if canvas.type(item) == 'image'}
            for key in [key for key, value in images.items() if str(value) not in shown]:
                del images[key]
            canvas._smooth_prune = max(256, 2 * len(images))
        image = images[png] = tk.PhotoImage(master=canvas, data=base64.b64encode(png), format='png')
    return image


def place(canvas, shapes, x, y, scale=1., tags=()):
    """The SHAPES (drawn around (0, 0) on a Recorder) as one picture on CANVAS around (x, y). SCALE: the zoom the canvas
    applies to what is drawn (canvas.scale moves a picture but does not resize it, so the picture is made at that size).
    Returns the item."""
    png, width, height, ox, oy = render(shapes, scale)
    return canvas.create_image((round(x * scale) - ox) / scale, (round(y * scale) - oy) / scale, image=photo(canvas, png),
                               anchor='nw', tags=tags)


def box(canvas, x1, y1, x2, y2, r, fill='', outline='', width=1, tags=(), scale=1., **options):
    """A rounded rectangle on CANVAS from (x1, y1) to (x2, y2), drawn smooth: the corners Tk's smooth polygon of radius R
    would have (TK_CORNER), the outline WIDTH pixels wide whatever the SCALE (the zoom the canvas applies afterwards).
    Returns the item, or for a large box, drawn in pieces, their tag; None for what it does not draw (a dash, no colour
    at all), which the caller draws as before."""
    if options or not (fill or outline):
        return None
    left, top, right, bottom = (round(value * scale) for value in (x1, y1, x2, y2))
    w, h = right - left, bottom - top
    if w < 1 or h < 1:
        return None
    radius = max(0., min(r * scale * TK_CORNER, w / 2, h / 2))
    face, edge = rgb(canvas, fill), rgb(canvas, outline, 'line')
    stroke = min(float(width), w / 2, h / 2) if edge else 0.
    tags = tuple([tags] if isinstance(tags, str) else tags)
    if w * h <= LARGE:
        png, _, _ = box_picture(w, h, radius, face, edge, stroke)
        item = canvas.create_image(left / scale, top / scale, image=photo(canvas, png), anchor='nw', tags=tags)
        boxes = canvas.__dict__.setdefault('_smooth_boxes', {})
        if len(boxes) >= canvas.__dict__.get('_smooth_boxes_prune', 512):  # forget the boxes deleted since
            for known in [known for known in boxes if not canvas.type(known)]:
                del boxes[known]
            canvas._smooth_boxes_prune = max(512, 2 * len(boxes))
        boxes[item] = (w, h, radius, stroke)
        return item
    # In pieces: the four corners as pictures, the rest as rectangles on whole pixels.
    tag = f'smooth-box-{next(_PIECES)}'
    tags += (tag,)
    stroke = max(1, round(stroke)) if edge else 0
    k = min(math.ceil(radius + stroke + 1), w // 2, h // 2)
    key = ('corners', k, round(radius, 3), face, edge, stroke)
    corners = _known(key)
    if corners is None:
        rows = _box_rows(2 * k, 2 * k, radius, face, edge, stroke)
        corners = _remember(key, [_png(k, k, [b'\0' + rows[row0 + y][1 + 4 * col0:1 + 4 * (col0 + k)] for y in range(k)])
                                  for row0, col0 in ((0, 0), (0, k), (k, 0), (k, k))])
    images = [photo(canvas, png) for png in corners]  # all four made before any goes on the canvas
    for image, (row0, col0) in zip(images, ((0, 0), (0, k), (k, 0), (k, k))):
        canvas.create_image((left + (w - k if col0 else 0)) / scale, (top + (h - k if row0 else 0)) / scale, image=image,
                            anchor='nw', tags=tags)
    if fill:  # the middle as two rectangles, the outline's straight sides as lines (an outline's colour, as Tk takes it)
        for a, b, c, d in ((left + k, top, right - k, bottom), (left, top + k, right, bottom - k)):
            if a < c and b < d:
                canvas.create_rectangle(a / scale, b / scale, c / scale, d / scale, fill=fill, outline='', width=0, tags=tags)
    if edge:
        middle = stroke / 2
        for a, b, c, d in ((left + k, top + middle, right - k, top + middle), (left + k, bottom - middle, right - k, bottom - middle),
                           (left + middle, top + k, left + middle, bottom - k), (right - middle, top + k, right - middle, bottom - k)):
            if a < c or b < d:
                canvas.create_line(a / scale, b / scale, c / scale, d / scale, fill=outline, width=stroke, capstyle='butt',
                                   tags=tags)
    return tag


def recolour(canvas, tag, fill='', outline=''):
    """The rounded boxes under TAG in new colours: a box's picture made again, a polygon (a box drawn as before)
    reconfigured."""
    boxes = canvas.__dict__.get('_smooth_boxes', {})
    for item in canvas.find_withtag(tag):
        if item in boxes:
            w, h, radius, stroke = boxes[item]
            edge = rgb(canvas, outline, 'line')
            png, _, _ = box_picture(w, h, radius, rgb(canvas, fill), edge, stroke if edge else 0.)
            canvas.itemconfigure(item, image=photo(canvas, png))
        elif canvas.type(item) == 'polygon':
            canvas.itemconfigure(item, fill=fill, outline=outline)
