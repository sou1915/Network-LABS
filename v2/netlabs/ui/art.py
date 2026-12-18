"""The workbench's pictures: small isometric appliances, lit from the top left, with a flat
shadow under each. The router, switch and PC are those of the Studio (fusion/studio/
devices.js), shape for shape; the server (Ubuntu's with a shell's prompt on its side), the
firewall (the switch's box, a brick wall on top), the Internet cloud and the logo follow
them.
Each is drawn in a box of 110 x 90 units (the logo: 40 x 40), see icons.py."""

from __future__ import annotations

import math

from .icons import (Gradient, Picture, arc, dashes, ellipse, rotate, rounded, stroke,
                    transform)

TOP = ('#a4c9ff', '#5689ff', '#455ef2')
FRONT = ('#527cff', '#293ec4', '#22238e')
STEEL = ('#a6ccff', '#657fab', '#414c80')
SWITCH_TOP = ('#75ece2', '#1caaa9', '#117882')
SWITCH_FRONT = ('#309fa8', '#106e83', '#11465c')
FIRE_TOP = ('#ffb19c', '#ff6f5b', '#e8423d')
FIRE_FRONT = ('#e0534b', '#b42a32', '#7c1828')
PC_BODY = ('#b3b7ff', '#8577f4', '#4c46bb')
SCREEN = ('#302c78', '#16183f', '#171834')
SHADOW = '#091329'
WHITE = '#ffffff'
LIGHT = '#7effda'


def _router() -> list:
    body = [(10, 30)] + arc(55, 54, 45, 21, 180, 0) + [(100, 30)]
    top = ellipse(55, 30, 45, 21)
    arm = [(-6, -4), (19, -4), (19, -11), (34, 0), (19, 11), (19, 4), (-6, 4)]
    arrows = [transform(rotate(rotate(arm, turn), 45), 1, 0, 0, 0.47, 55, 30)
              for turn in (0, 180, 90, -90)]
    return [
        (ellipse(55, 71, 39, 13), (SHADOW, 0.4)),
        (body, Gradient(FRONT)),
        (stroke(body, 1, closed=True), '#687dff'),
        (stroke(arc(55, 49, 44, 21, 180, 0), 2), '#17258b'),
        (top, Gradient(TOP)),
        (stroke(top, 1.5, closed=True), '#bedfff'),
        (arrows, WHITE),
        ([ellipse(x, y, 1.8, 1.8, 12) for x, y in ((28, 55), (35, 58), (42, 60))], LIGHT),
        (stroke([(72, 58), (86, 54)], 2), '#b9e2ff'),
    ]


def _switch() -> list:
    body = [(4, 33), (45, 16), (106, 38), (106, 56), (65, 74), (4, 51)]
    top = [(4, 33), (45, 14), (106, 38), (65, 56)]
    arm = [(-23, -11), (9, -11), (9, -18), (23, -8), (9, 2), (9, -5), (-23, -5)]
    arrows = [transform(rotate(arm, turn), 0.85, 0.32, -0.72, 0.35, 54, 35) for turn in (0, 180)]
    front = (1, 0.37, 0, 1, 9, 39)
    ports = [transform(rounded(i * 6.5, 0, i * 6.5 + 5, 7, 0.8), *front) for i in range(8)]
    lights = [(transform([(i * 6.5, 8), (i * 6.5 + 3, 8), (i * 6.5 + 3, 9.7), (i * 6.5, 9.7)],
                         *front), LIGHT if i % 3 else '#ffe688') for i in range(8)]
    return [
        ([(4, 49), (44, 30), (106, 55), (65, 79)], ('#081631', 0.3)),
        (body, Gradient(SWITCH_FRONT)),
        (stroke(body, 1, closed=True), '#53cfc9'),
        ([(65, 55), (106, 38), (106, 56), (65, 74)], '#135467'),
        (top, Gradient(SWITCH_TOP)),
        (stroke(top, 1, closed=True), '#9effee'),
        (arrows, WHITE),
        (ports, '#0d3046'),
        *lights,
        (stroke([(73, 59), (98, 48)], 2) + stroke([(73, 63), (98, 52)], 2), '#0b344e'),
    ]


def _firewall() -> list:
    body = [(4, 33), (45, 16), (106, 38), (106, 58), (65, 76), (4, 53)]
    top = [(4, 33), (45, 14), (106, 38), (65, 56)]
    face = (0.61, 0.23, 0.41, -0.19, 4, 33)  # the top face in its own units, 100 x 100
    bricks = []
    for row in range(4):
        shift = 0 if row % 2 == 0 else -16.5
        for column in range(4):
            left = max(shift + column * 33, 0) + 2.5
            right = min(shift + (column + 1) * 33, 100) - 2.5
            if right - left > 6:
                bricks.append(transform(rounded(left, row * 25 + 3, right, row * 25 + 22, 1.5),
                                        *face))
    front = (1, 0.37, 0, 1, 9, 41)
    ports = [transform(rounded(i * 6.5, 0, i * 6.5 + 5, 7, 0.8), *front) for i in range(8)]
    lights = [transform([(i * 6.5, 8), (i * 6.5 + 3, 8), (i * 6.5 + 3, 9.7), (i * 6.5, 9.7)],
                        *front) for i in range(8)]
    return [
        ([(4, 51), (44, 32), (106, 57), (65, 81)], ('#081631', 0.3)),
        (body, Gradient(FIRE_FRONT)),
        (stroke(body, 1, closed=True), '#ff8a78'),
        ([(65, 56), (106, 38), (106, 58), (65, 76)], '#6e1524'),
        (top, '#7a1a26'),
        (bricks, Gradient(FIRE_TOP, box=(4, 14, 106, 56))),
        (stroke(top, 1, closed=True), '#ffc2b4'),
        (ports, '#3a0d18'),
        (lights, LIGHT),
        (stroke([(73, 61), (98, 50)], 2) + stroke([(73, 65), (98, 54)], 2), '#4a0f1c'),
    ]


def _pc() -> list:
    screen = (1, 0.32, 0, 1, 16, 2)
    frame = transform(rounded(0, 0, 71, 51, 5), *screen)
    base = [(29, 66), (57, 54), (76, 62), (47, 75)]
    keyboard = [(10, 63), (21, 59), (63, 74), (51, 80)]
    keys = dashes((17, 63), (53, 76), 3, 1) + dashes((20, 61), (56, 74), 3, 1)
    return [
        ([(15, 68), (61, 48), (99, 65), (51, 86)], ('#070e26', 0.25)),
        (base, Gradient(PC_BODY)),
        (stroke(base, 1, closed=True), '#b8c5ff'),
        ([(45, 46), (45, 65), (53, 69), (60, 65), (60, 46)], '#807ee2'),
        (frame, Gradient(PC_BODY)),
        (stroke(frame, 1.5, closed=True), '#d2dcff'),
        (transform(rounded(4, 4, 67, 44, 3), *screen), Gradient(SCREEN)),
        (stroke(transform([(12, 14), (18, 19), (12, 24)], *screen), 2.7)
         + stroke(transform([(22, 24), (32, 24)], *screen), 2.7), '#92fff1'),
        (stroke(transform([(11, 33), (31, 33)], *screen), 2)
         + stroke(transform([(34, 33), (44, 33)], *screen), 2), '#777dfa'),
        (transform(ellipse(62, 47, 1, 1, 10), *screen), '#70fff3'),
        (keyboard, '#a4a8ff'),
        (stroke(keyboard, 1, closed=True), '#c4caff'),
        ([line for dash in keys for line in stroke(dash, 1.4)], '#5654be'),
    ]


def _server() -> list:
    top = [(30, 18), (58, 8), (82, 18), (54, 28)]
    left = [(30, 18), (54, 28), (54, 84), (30, 74)]
    right = [(54, 28), (82, 18), (82, 74), (54, 84)]
    face = (1, 10 / 24, 0, 1, 30, 18)  # the left face's own units
    bays = [transform(rounded(4, 12 + row * 9, 19, 17 + row * 9, 1), *face) for row in range(4)]
    lights = [transform(ellipse(21.5, 14.5 + row * 9, 1.2, 1.2, 10), *face) for row in range(4)]
    return [
        ([(22, 76), (56, 62), (96, 76), (62, 90)], ('#081631', 0.3)),
        (left, Gradient(STEEL)),
        (stroke(left, 1, closed=True), '#9fb6e6'),
        (right, '#38436f'),
        (top, Gradient(('#d7e4ff', '#9db4ec', '#7186c6'))),
        (stroke(top, 1, closed=True), '#e3ebff'),
        (bays, '#1c2946'),
        (lights, LIGHT),
        (transform(ellipse(12, 50, 2, 2, 12), *face), '#ffe688'),
        (stroke([(62, 40), (76, 34)], 2) + stroke([(62, 46), (76, 40)], 2), '#262f57'),
    ]


def _linux_server() -> list:
    """The server, with a shell's prompt (>_) on its right side."""
    side = (1, -10 / 28, 0, 1, 54, 28)  # the right face's own units
    prompt = stroke(transform([(7, 30), (12, 34), (7, 38)], *side), 2.2) + stroke(
        transform([(14, 39), (21, 39)], *side), 2.2)
    return _server() + [(prompt, '#92fff1')]


def _cloud() -> list:
    puffs = [ellipse(36, 44, 20, 18), ellipse(58, 34, 25, 24), ellipse(80, 46, 18, 16),
             rounded(14, 42, 98, 66, 12)]
    below = [transform(puff, 1, 0, 0, 1, 0, 8) for puff in puffs]
    return [
        (ellipse(56, 78, 40, 9), (SHADOW, 0.3)),
        (below, Gradient(FRONT, box=(14, 18, 98, 74))),
        (puffs, Gradient(TOP, box=(14, 10, 98, 66))),
        (stroke(arc(58, 34, 25, 24, 195, 290, 16), 1.5), '#d6e8ff'),
        (stroke(arc(36, 44, 20, 18, 185, 260, 12), 1.5), '#d6e8ff'),
    ]


def _logo() -> list:
    return [
        ([(2, 15), (19, 25), (19, 39), (2, 29)], '#867bff'),
        ([(38, 15), (21, 25), (21, 39), (38, 29)], '#4ea4ff'),
        ([(2, 11), (20, 1), (38, 11), (20, 21)], '#55ecc8'),
        ([(12, 11), (20, 6.5), (28, 11), (20, 15.5)], '#0c1221'),
    ]


def _moon() -> list:
    """The theme button in the light theme: a crescent, two circles apart."""
    phi, d, r1, r2 = -45, 5, 7.5, 6  # where the cut-out circle sits, its distance, the radii
    cx, cy = 10 + d * math.cos(math.radians(phi)), 10 + d * math.sin(math.radians(phi))
    alpha = math.degrees(math.acos((d * d + r1 * r1 - r2 * r2) / (2 * d * r1)))
    beta = math.degrees(math.acos((d * d + r2 * r2 - r1 * r1) / (2 * d * r2)))
    outside = arc(10, 10, r1, r1, phi + alpha, phi + 360 - alpha, 40)
    inside = arc(cx, cy, r2, r2, phi + 180 + beta, phi + 180 - beta, 24)
    return [(outside + inside, '#566780')]


def _sun() -> list:
    """The theme button in the dark theme: a disc and eight rays."""
    rays = []
    for step in range(8):
        angle = math.radians(step * 45)
        cos, sin = math.cos(angle), math.sin(angle)
        rays += stroke([(10 + 6.4 * cos, 10 + 6.4 * sin), (10 + 8.6 * cos, 10 + 8.6 * sin)], 1.7)
    return [(ellipse(10, 10, 4.2, 4.2), '#f5c242'), (rays, '#f5c242')]


PICTURES = {
    'router': Picture((110, 90), _router()),
    'switch': Picture((110, 90), _switch()),
    'pc': Picture((110, 90), _pc()),
    'server': Picture((110, 90), _server()),
    'ubuntu-server': Picture((110, 90), _linux_server()),
    'firewall': Picture((110, 90), _firewall()),
    'internet': Picture((110, 90), _cloud()),
    'logo': Picture((40, 40), _logo()),
    'moon': Picture((20, 20), _moon()),
    'sun': Picture((20, 20), _sun()),
}


def picture_of(model) -> str:
    """The picture a device model is drawn with."""
    return model.id if model.kind == 'pc' else model.kind
