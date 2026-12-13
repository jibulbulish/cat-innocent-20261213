#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""One Image: The Cat Is Innocent -- entry.

Writes ONE 1024x1024 PNG to /output/entry.png (falling back to ./entry.png
when /output is not writable, for local runs).

The joke, in one frame: a cat sits bolt upright, paws pressed neatly
together, halo glowing, huge pleading eyes rolled away from the scene --
far too innocent. A whole roll of toilet paper has unspooled into one
long white river that snakes across the floor, loops in front of the cat,
One clue, no caption: the paper trail solves it.

Pure standard library: a tiny scanline rasterizer (rects, ellipses,
polygons, thick lines, arcs) rendered at 2x and box-downsampled for smooth
edges, plus a hand-rolled PNG writer (zlib + struct). Deterministic: no
randomness, no clock, no fonts, no external assets.
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor


def C(hexs):
    return bytes((int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16)))


# Palette -- warm cream wall, deep teal floor, white paper pops on both.
INK = C("#22303a")
WALL_T = C("#fdf3dd")
WALL_B = C("#f7dfae")
FLOOR_T = C("#14666b")
FLOOR_B = C("#0b4449")
FLOOR_LINE = C("#0e5257")
SHADOW = C("#083a3f")
PAPER = C("#ffffff")
PAPER_SH = C("#d9e2e8")
PERF = C("#b9c6cf")
CORE = C("#c98d5a")
CORE_D = C("#9a6538")
CAT = C("#f59b3c")
CAT_D = C("#d97716")
CAT_L = C("#ffb45e")
CREAM = C("#fff6e3")
PINK = C("#ff9db0")
NOSE = C("#e85d75")
GOLD = C("#ffc21f")
GOLD_L = C("#ffe27a")
WHITE = C("#ffffff")


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def _row(self, y, x0, x1, col):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = col * n

    def rect(self, x, y, w, h, col):
        x, y, w, h = (round(v * SS) for v in (x, y, w, h))
        for yy in range(y, y + h):
            self._row(yy, x, x + w - 1, col)

    def vgrad(self, x, y, w, h, top, bot):
        x, y, w, h = (round(v * SS) for v in (x, y, w, h))
        for j in range(h):
            t = j / max(1, h - 1)
            col = bytes(round(top[k] + (bot[k] - top[k]) * t) for k in range(3))
            self._row(y + j, x, x + w - 1, col)

    def ellipse(self, cx, cy, rx, ry, col):
        cx, cy, rx, ry = (v * SS for v in (cx, cy, rx, ry))
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._row(yy, round(cx - dx), round(cx + dx), col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def rrect(self, x, y, w, h, r, col):
        x, y, w, h, r = (v * SS for v in (x, y, w, h, r))
        for yy in range(int(y), int(y + h)):
            dy = 0.0
            if yy < y + r:
                dy = (y + r) - yy
            elif yy > y + h - r:
                dy = yy - (y + h - r)
            inset = 0.0
            if dy > 0:
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            self._row(yy, round(x + inset), round(x + w - inset) - 1, col)

    def poly(self, pts, col):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yy < y1) or (y1 <= yy < y0):
                    xs.append(x0 + (yy - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._row(yy, round(xs[i]), round(xs[i + 1]), col)

    def line(self, x0, y0, x1, y1, width, col):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / 2))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, width / 2, col)

    def arc(self, cx, cy, r, a0, a1, width, col):
        steps = max(8, int(abs(a1 - a0) * r / 3))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.circle(cx + r * math.cos(a), cy + r * math.sin(a), width / 2, col)

    def path(self, pts, width, col):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            self.line(x0, y0, x1, y1, width, col)


def ribbon_points():
    """The unspooled paper: one smooth S-river from roll to cat."""
    pts = []
    # control spine, sampled with a sine wiggle for a lazy paper snake
    spine = [(268, 758), (366, 842), (466, 798), (556, 884),
             (648, 906)]
    for (x0, y0), (x1, y1) in zip(spine, spine[1:]):
        for i in range(14):
            t = i / 14
            # smoothstep easing keeps the joins round
            s = t * t * (3 - 2 * t)
            pts.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * s))
    pts.append(spine[-1])
    return pts


def draw():
    cv = Canvas(W * SS, H * SS)

    # --- room: cream wall, teal floor ---------------------------------
    cv.vgrad(0, 0, W, 648, WALL_T, WALL_B)
    cv.vgrad(0, 648, W, H - 648, FLOOR_T, FLOOR_B)
    cv.rect(0, 636, W, 14, C("#e8c98f"))          # baseboard
    for fy in (724, 812, 908):                    # floorboards
        cv.rect(0, fy, W, 5, FLOOR_LINE)
    # (wall left bare: the trail below is the only clue)

    pts = ribbon_points()

    # --- the paper river (drawn first; cat sits on its end) ------------
    cv.path([(x, y + 16) for x, y in pts], 118, SHADOW)
    cv.path(pts, 118, INK)
    cv.path(pts, 104, PAPER)
    # a shaded lower edge so the sheet reads as paper, not a road
    cv.path([(x, y + 34) for x, y in pts], 30, PAPER_SH)
    cv.path([(x, y + 16) for x, y in pts], 52, PAPER)
    # perforation lines across the sheet at intervals
    for k in range(10, len(pts) - 6, 15):
        x, y = pts[k]
        x2, y2 = pts[k + 4]
        dx, dy = x2 - x, y2 - y
        d = math.hypot(dx, dy) or 1
        nx, ny = -dy / d, dx / d
        for s in (-38, -19, 0, 19, 38):
            cv.line(x + nx * s, y + ny * s, x + nx * (s + 11), y + ny * (s + 11),
                    5, PERF)

    # --- the roll itself, left, nearly empty ---------------------------
    cv.ellipse(196, 856, 118, 26, SHADOW)
    cv.rrect(104, 588, 184, 258, 26, INK)
    cv.rrect(112, 596, 168, 242, 20, PAPER)
    cv.rect(112, 760, 168, 10, PAPER_SH)
    cv.rect(112, 700, 168, 7, PAPER_SH)
    # top face with the cardboard core showing -- the roll is spent
    cv.ellipse(196, 596, 92, 34, INK)
    cv.ellipse(196, 594, 84, 29, PAPER)
    cv.ellipse(196, 594, 40, 15, CORE)
    cv.ellipse(196, 594, 24, 9, CORE_D)

    # --- the cat: prim, upright, far too calm --------------------------
    cx = 688
    cv.ellipse(cx, 918, 238, 34, SHADOW)
    # tail curling round the right side, tip up like a question mark
    tail = [(cx + 150, 880), (cx + 228, 900), (cx + 270, 852),
            (cx + 264, 790)]
    cv.path(tail, 60, INK)
    cv.path(tail, 46, CAT)
    cv.circle(cx + 264, 784, 25, INK)
    cv.circle(cx + 264, 782, 20, CREAM)           # cream tail tip

    # body: a neat sitting loaf, wider at the base
    cv.ellipse(cx, 700, 196, 228, INK)
    cv.ellipse(cx, 696, 184, 216, CAT)
    cv.ellipse(cx - 96, 640, 62, 130, CAT_L)      # light on the left flank
    # haunches
    cv.ellipse(cx - 142, 850, 66, 74, INK)
    cv.ellipse(cx - 142, 846, 57, 66, CAT)
    cv.ellipse(cx + 142, 850, 66, 74, INK)
    cv.ellipse(cx + 142, 846, 57, 66, CAT)
    # cream chest bib
    cv.ellipse(cx, 660, 80, 132, CREAM)
    # the paper river loops IN FRONT of the cat's base -- it is sitting in
    # the middle of its own trail, not merely near it
    loop = [(392, 908), (540, 934), (688, 918), (836, 938), (948, 920)]
    cv.path([(x, y + 12) for x, y in loop], 82, SHADOW)
    cv.path(loop, 82, INK)
    cv.path(loop, 68, PAPER)
    cv.path([(x, y + 26) for x, y in loop], 24, PAPER_SH)
    cv.path([(x, y + 12) for x, y in loop], 40, PAPER)
    for (px, py) in [(512, 928), (806, 932)]:
        for s in (-30, -15, 0, 15, 30):
            cv.line(px, py + s, px + 4, py + s + 9, 5, PERF)
    # front legs pressed together, paws side by side -- on best behaviour
    cv.rrect(cx - 72, 728, 66, 160, 30, INK)
    cv.rrect(cx + 6, 728, 66, 160, 30, INK)
    cv.rrect(cx - 65, 734, 52, 148, 24, CAT)
    cv.rrect(cx + 13, 734, 52, 148, 24, CAT)
    cv.ellipse(cx - 38, 902, 48, 27, INK)
    cv.ellipse(cx + 38, 902, 48, 27, INK)
    cv.ellipse(cx - 38, 900, 41, 21, CREAM)
    cv.ellipse(cx + 38, 900, 41, 21, CREAM)
    cv.line(cx - 38, 886, cx - 38, 902, 5, INK)
    cv.line(cx + 38, 886, cx + 38, 902, 5, INK)

    # ears (behind head), both up and attentive -- nothing happened
    cv.poly([(cx - 150, 330), (cx - 168, 168), (cx - 34, 238)], INK)
    cv.poly([(cx + 150, 330), (cx + 168, 168), (cx + 34, 238)], INK)
    cv.poly([(cx - 140, 316), (cx - 154, 192), (cx - 50, 248)], CAT)
    cv.poly([(cx + 140, 316), (cx + 154, 192), (cx + 50, 248)], CAT)
    cv.poly([(cx - 128, 300), (cx - 138, 224), (cx - 74, 256)], PINK)
    cv.poly([(cx + 128, 300), (cx + 138, 224), (cx + 74, 256)], PINK)

    # head
    cv.ellipse(cx, 382, 176, 158, INK)
    cv.ellipse(cx, 378, 165, 148, CAT)
    cv.ellipse(cx - 84, 330, 56, 74, CAT_L)
    # forehead stripes
    for sx in (-52, 0, 52):
        cv.line(cx + sx, 248, cx + sx, 292, 15, CAT_D)
    # cream muzzle
    cv.ellipse(cx, 452, 96, 66, CREAM)

    # halo, glowing, earned honestly no doubt
    cv.ellipse(cx, 128, 118, 36, GOLD)
    cv.ellipse(cx, 126, 118, 36, GOLD_L)
    cv.ellipse(cx, 126, 88, 22, WALL_T)
    cv.ellipse(cx, 122, 88, 20, WALL_T)

    # face: huge pleading eyes rolled up and away from the evidence --
    # who, me? -- under raised brows, with a tiny smug smile and blush
    for s in (-1, 1):
        cv.arc(cx + s * 68, 338, 34, math.pi * 1.15, math.pi * 1.85, 9, INK)
        cv.ellipse(cx + s * 68, 394, 37, 44, INK)
        cv.ellipse(cx + s * 68, 392, 31, 38, WHITE)
        cv.circle(cx + s * 68 - 11, 378, 17, INK)
        cv.circle(cx + s * 68 - 17, 371, 6, WHITE)
    cv.circle(cx - 118, 448, 24, PINK)
    cv.circle(cx + 118, 448, 24, PINK)
    cv.poly([(cx - 17, 430), (cx + 17, 430), (cx, 450)], NOSE)
    cv.arc(cx - 20, 452, 20, math.pi * 0.15, math.pi * 0.85, 8, INK)
    cv.arc(cx + 20, 452, 20, math.pi * 0.15, math.pi * 0.85, 8, INK)
    # whiskers, immaculate
    for s in (-1, 1):
        cv.line(cx + s * 78, 440, cx + s * 168, 424, 6, INK)
        cv.line(cx + s * 78, 458, cx + s * 164, 466, 6, INK)

    return cv


def downsample(cv):
    """Box-downsample SSxSS -> W x H RGB rows."""
    rows = []
    src = cv.px
    sw = cv.w
    for y in range(H):
        row = bytearray(W * 3)
        base0 = (2 * y) * sw * 3
        base1 = (2 * y + 1) * sw * 3
        for x in range(W):
            i0 = base0 + 6 * x
            i1 = base1 + 6 * x
            o = 3 * x
            row[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            row[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            row[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
        rows.append(bytes(row))
    return rows


def write_png(path, rows):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    rows = downsample(draw())
    try:
        os.makedirs("/output", exist_ok=True)
        path = "/output/entry.png"
        size = write_png(path, rows)
    except OSError:
        path = "entry.png"
        size = write_png(path, rows)
    # Gate guard: PNG signature + 1 MiB cap (gate: <=1024x1024, <=1 MiB).
    assert 0 < size <= 1024 * 1024, f"PNG is {size} bytes, over 1 MiB gate"
    with open(path, "rb") as f:
        assert f.read(8) == b"\x89PNG\r\n\x1a\n", "not a PNG"
    print(f"wrote {path} {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
