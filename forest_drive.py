#!/usr/bin/env python3
"""ASCII forest drive for the terminal (truecolor, no dependencies).

Run:       python3 forest_drive.py [--time night|day|auto] [--speed KMH]
Snapshot:  python3 forest_drive.py --at 20 [same options]   (one plain-text frame)

Keys:  D night / day / auto · + / - speed · Space pause · R restart · Q/Esc quit
Mouse: click to honk: the high beams flash and the fireflies (night) or birds (day) near the click scatter.
Tip:   shrink the terminal font (Cmd -) for more detail; the view scales to fit.

The simulation is a line-for-line port of the SIM-START ... SIM-END block in the three.js page
(ThreeJSASCIIForestDrive/index.html). Keep the two in step. World units are metres: x runs across,
y runs forward along the drive.
"""
import argparse
import math
import os
import re
import select
import shutil
import sys
import time

try:
    import termios
    import tty
except ImportError:  # non-POSIX: run without keyboard or mouse controls
    termios = tty = None

# ---------- simulation (port of the page's SIM block) ----------
TAU = math.tau
MODES = ["night", "day", "auto"]
WORLD_H = 60                     # the view is 60 m tall; its width follows the terminal
ROAD_W, CAR_L, CAR_W = 9, 7, 3.6
ROAD_AMP, ROAD_FREQ = (30, 6), (0.012, 0.036)
SPEED_MAX, SPEED_STEP, DEFAULT_SPEED = 120, 10, 40   # km/h
STEER, CTE_GAIN = 8, 2           # heading follows the tangent; the cross-track term pulls back to the centre
CAM_LEAD = 0.32                  # the car sits 32% up from the bottom of the view
CYCLE = 80                       # auto: night 0-20 s, dawn 20-30, day 30-60, dusk 60-70, night 70-80
HEADLIGHT_DARK = 0.55            # headlights are on while the light level is below this
HL_RANGE, HL_SPREAD, LAMP_OFF, FLASH_TIME = 30, 0.42, 1.15, 0.6
TREE_CELL, LOG_CELL, STREAM_EVERY, STREAM_W, CLEARING = 7, 30, 360, 2.2, 0.78
FIREFLIES, BIRDS, BIRD_SPEED, BIRD_FLEE = 40, 8, 14, 24
SCARE_RADIUS, SCARE_TIME = 22, 1.6
M32 = 0xFFFFFFFF


def imul(a, b):
    return (a * b) & M32


class Rng:
    """mulberry32, bit for bit the same as the page's rng()."""

    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        t = self.a
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self()


def hash2(x, y):
    h = (imul(x & M32, 374761393) + imul(y & M32, 668265263)) & M32
    h = imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & M32) / 4294967296


def vnoise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u, v = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a, b, c, d = hash2(xi, yi), hash2(xi + 1, yi), hash2(xi, yi + 1), hash2(xi + 1, yi + 1)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def ss(a, b, x):
    t = clamp((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def wrap_angle(d):
    return (d + math.pi) % TAU - math.pi


# ---- the world: road, stream crossings, clearings, trees and fallen logs, all from the seed
def road_x(y, seed):
    return (ROAD_AMP[0] * (2 * vnoise(y * ROAD_FREQ[0], seed * 7.3) - 1) +
            ROAD_AMP[1] * (2 * vnoise(y * ROAD_FREQ[1] + 50, seed * 3.1 + 11) - 1))


def road_angle(y, seed):
    """Tangent heading of the road at y."""
    return math.atan2(1, road_x(y + 0.5, seed) - road_x(y - 0.5, seed))


def stream_dist(x, y, seed):
    """Signed distance (along y) to the nearest stream crossing."""
    k = math.floor(y / STREAM_EVERY + 0.5)
    return y - (k * STREAM_EVERY + 120 + 9 * math.sin(x * 0.06 + k * 1.3 + seed) + 5 * math.sin(x * 0.023 + k))


def clearing(x, y, seed):
    """> 0 inside a clearing."""
    return vnoise(x * 0.018 + seed * 1.7, y * 0.018) - CLEARING


def tree_at(ci, cj, seed):
    """The tree of cell (ci, cj): (x, y, radius, kind), or None for a gap, a clearing, the road or the stream."""
    s = seed * 131
    if hash2(ci + s, cj) < 0.1:
        return None
    x, y = (ci + 0.15 + 0.7 * hash2(ci, cj + s)) * TREE_CELL, (cj + 0.15 + 0.7 * hash2(ci + 7 + s, cj + 3)) * TREE_CELL
    if clearing(x, y, seed) > 0 or abs(x - road_x(y, seed)) < ROAD_W / 2 + 0.8 or abs(stream_dist(x, y, seed)) < STREAM_W + 1:
        return None
    return (x, y, 3 + 1.8 * hash2(ci + 3 * s, cj - 5), hash2(ci - 9, cj + 2 * s))


def log_at(ci, cj, seed):
    """A fallen log in cell (ci, cj): (x, y, angle, half length), or None."""
    if hash2(ci - 4 * seed, cj + 17) < 0.85:
        return None
    x, y = (ci + 0.25 + 0.5 * hash2(ci, cj - 31)) * LOG_CELL, (cj + 0.25 + 0.5 * hash2(ci + 5, cj - 2)) * LOG_CELL
    if abs(x - road_x(y, seed)) < ROAD_W / 2 + 6:
        return None
    return (x, y, hash2(ci + 1, cj + 1) * math.pi, 3 + 1.5 * hash2(ci - 1, cj))


# ---- the drive
class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def make_sim(aspect, seed=1, mode="night", speed=DEFAULT_SPEED):
    sim = Obj(seed=seed, mode=mode, Wu=WORLD_H * aspect, Hu=WORLD_H, t=0.0, r=Rng(seed * 977 + 13),
              target=clamp(speed, 0, SPEED_MAX), car=None, camX=0.0, camY=0.0, light=0.0, hl=0.0, flash=0.0,
              flies=[], birds=[], honks=0)
    sim.car = Obj(x=road_x(0, seed), y=0.0, h=road_angle(0, seed), v=sim.target / 3.6, s=0.0)
    sim.light = light_target(sim)
    sim.hl = 1.0 if headlights_on(sim) else 0.0
    sim.camX = sim.car.x
    sim.camY = sim.car.y - WORLD_H * CAM_LEAD
    for i in range(FIREFLIES):
        sim.flies.append(spawn_fly(sim, i, sim.camY - 5, sim.camY + sim.Hu + 5))
    for i in range(BIRDS):
        sim.birds.append(spawn_bird(sim, i, sim.camY, sim.camY + sim.Hu + 30))
    return sim


def spawn_fly(sim, i, y0, y1):
    r = sim.r
    x, y = sim.camX + r.uniform(-sim.Wu / 2, sim.Wu / 2), r.uniform(y0, y1)
    ph = r() * TAU
    seed = r() * 100
    return Obj(i=i, x=x, y=y, vx=0.0, vy=0.0, ph=ph, seed=seed, period=r.uniform(1.8, 3.6), glow=0.0, scared=0.0)


def spawn_bird(sim, i, y0, y1):
    r = sim.r
    x, y = sim.camX + r.uniform(-sim.Wu / 2, sim.Wu / 2), r.uniform(y0, y1)
    h = r() * TAU
    timer = r.uniform(3, 14)
    return Obj(i=i, x=x, y=y, h=h, vx=0.0, vy=0.0, mode="perch", timer=timer, flap=r() * TAU, scared=0.0)


def light_target(sim):
    """0 is night, 1 is full day."""
    if sim.mode == "night":
        return 0.0
    if sim.mode == "day":
        return 1.0
    c = sim.t % CYCLE
    return ss(20, 30, c) * (1 - ss(60, 70, c))


def time_name(sim):
    if sim.mode != "auto":
        return sim.mode
    c = sim.t % CYCLE
    return "night" if c < 20 else "dawn" if c < 30 else "day" if c < 60 else "dusk" if c < 70 else "night"


def headlights_on(sim):
    return sim.light < HEADLIGHT_DARK


def set_mode(sim, mode):
    if mode in MODES:
        sim.mode = mode


def set_speed(sim, kmh):
    sim.target = clamp(kmh, 0, SPEED_MAX)


def step_car(sim, dt):
    c, seed = sim.car, sim.seed
    c.v += (sim.target / 3.6 - c.v) * min(1, dt * 0.8)
    # Steer toward the tangent a little ahead, plus a pull back to the centre line (+ when the centre is to the right).
    off = (road_x(c.y, seed) - c.x) * math.sin(road_angle(c.y, seed))
    want = road_angle(c.y + 0.15 * c.v, seed) - math.atan(CTE_GAIN * off / (c.v + 2))
    c.h += wrap_angle(want - c.h) * min(1, dt * STEER)
    c.x += math.cos(c.h) * c.v * dt
    c.y += math.sin(c.h) * c.v * dt
    c.s += c.v * dt
    # The camera keeps the car 32% up the view and eases sideways toward the road ahead, never losing the car.
    sim.camY = c.y - WORLD_H * CAM_LEAD
    sim.camX += (road_x(c.y + WORLD_H * 0.2, seed) - sim.camX) * min(1, dt * 2)
    sim.camX = clamp(sim.camX, c.x - (sim.Wu / 2 - 6), c.x + (sim.Wu / 2 - 6))


def step_fly(f, sim, dt):
    f.scared = max(0.0, f.scared - dt)
    wh = f.ph + 2.0 * math.sin(sim.t * 0.2 + f.seed) + math.sin(sim.t * 0.7 + f.seed * 2)
    k = min(1, dt * (0.6 if f.scared > 0 else 1.2))
    f.vx += (math.cos(wh) * 2 - f.vx) * k
    f.vy += (math.sin(wh) * 2 - f.vy) * k
    f.x += f.vx * dt
    f.y += f.vy * dt
    pulse = max(0.0, math.sin(TAU * sim.t / f.period + f.ph))
    f.glow = 1.0 if f.scared > 0 else pulse * pulse * pulse


def step_bird(b, sim, dt):
    b.scared = max(0.0, b.scared - dt)
    if b.mode == "perch":
        b.timer -= dt
        if b.timer <= 0:
            b.mode, b.vx, b.vy = "fly", math.cos(b.h) * BIRD_SPEED, math.sin(b.h) * BIRD_SPEED
        return
    b.flap += (20 if b.scared > 0 else 11) * dt
    b.h += 0.25 * math.sin(sim.t * 0.7 + b.i * 1.9) * dt
    k = min(1, dt * (0.3 if b.scared > 0 else 2))
    b.vx += (math.cos(b.h) * BIRD_SPEED - b.vx) * k
    b.vy += (math.sin(b.h) * BIRD_SPEED - b.vy) * k
    b.x += b.vx * dt
    b.y += b.vy * dt
    if b.scared > 0:
        b.h = math.atan2(b.vy, b.vx)


def step_sim(sim, dt):
    sim.t += dt
    sim.light += (light_target(sim) - sim.light) * min(1, dt * 1.2)
    sim.hl += ((1.0 if headlights_on(sim) else 0.0) - sim.hl) * min(1, dt * 6)
    sim.flash = max(0.0, sim.flash - dt)
    step_car(sim, dt)
    top = sim.camY + sim.Hu
    for k in range(len(sim.flies)):
        f = sim.flies[k]
        step_fly(f, sim, dt)
        # Left behind or drifted off the side: it comes back somewhere ahead.
        if f.y < sim.camY - 8 or f.y > top + 30 or abs(f.x - sim.camX) > sim.Wu / 2 + 12:
            sim.flies[k] = spawn_fly(sim, f.i, top, top + 15)
    for k in range(len(sim.birds)):
        b = sim.birds[k]
        step_bird(b, sim, dt)
        if b.mode == "fly":
            gone = math.hypot(b.x - sim.camX, b.y - (sim.camY + sim.Hu / 2)) > max(sim.Wu, sim.Hu) / 2 + 25
        else:
            gone = b.y < sim.camY - 10
        if gone:
            sim.birds[k] = spawn_bird(sim, b.i, top + 5, top + 40)


def beam(sim):
    """(level, range) of the headlights; brighter and longer while the high beams flash."""
    f = 1 if sim.flash > 0 else 0
    return sim.hl + 0.8 * f, HL_RANGE * (1 + 0.6 * f)


def headlight_at(sim, x, y):
    """Headlight intensity at (x, y): two cones from the front lamps."""
    c = sim.car
    level, rng_ = beam(sim)
    if level < 0.01:
        return 0.0
    ca, sa, dx, dy = math.cos(c.h), math.sin(c.h), x - c.x, y - c.y
    f, s = dx * ca + dy * sa - CAR_L / 2, dy * ca - dx * sa
    if f <= 0 or f >= rng_:
        return 0.0
    w, q = 0.5 + f * HL_SPREAD, 1 - f / rng_
    total = 0.0
    for side in (-1, 1):
        e = abs(s - side * (LAMP_OFF + f * 0.06)) / w
        if e < 1:
            total += 1 - e * e
    return level * q * q * min(1, f / 1.5) * min(1.2, total)


def honk(sim, x, y):
    """A click at (x, y) honks: the high beams flash, and the fireflies (night) or birds (day) near it scatter."""
    sim.flash = FLASH_TIME
    sim.honks += 1
    n = 0
    if sim.light < 0.5:
        for f in sim.flies:
            dx, dy = f.x - x, f.y - y
            d = math.hypot(dx, dy) or 0.01
            if d > SCARE_RADIUS:
                continue
            imp = 14 * (1 - d / SCARE_RADIUS) + 6
            f.vx += dx / d * imp
            f.vy += dy / d * imp
            f.scared = SCARE_TIME
            n += 1
        return "honk: %d fireflies scattered" % n
    for b in sim.birds:
        dx, dy = b.x - x, b.y - y
        d = math.hypot(dx, dy) or 0.01
        if d > SCARE_RADIUS:
            continue
        b.mode, b.scared, b.h = "fly", SCARE_TIME, math.atan2(dy, dx)
        b.vx, b.vy = dx / d * BIRD_FLEE, dy / d * BIRD_FLEE
        n += 1
    return "honk: %d birds flew off" % n


def lit_count(sim):
    return sum(1 for f in sim.flies if f.glow > 0.3) if sim.light < 0.5 else 0


def flying_count(sim):
    return sum(1 for b in sim.birds if b.mode == "fly")


def status_text(sim):
    kmh = math.floor(sim.car.v * 3.6 + 0.5)
    name = "%s (auto)" % time_name(sim) if sim.mode == "auto" else sim.mode
    life = "fireflies %d lit" % lit_count(sim) if sim.light < 0.5 else "birds %d flying" % flying_count(sim)
    return "forest drive · %s · %d km/h · %.2f km driven · %s · headlights %s" % (
        name, kmh, sim.car.s / 1000, life, "on" if headlights_on(sim) else "off")


# ---- drawing as points: push(x, y, rgb, size, layer); 0 under the canopy (the car), 1 above it (fireflies, birds),
# 2 soft additive glow. Sizes are in metres.
CAR_BODY, CAR_ROOF, CAR_GLASS = (0.16, 0.5, 0.86), (0.9, 0.92, 0.95), (0.2, 0.3, 0.42)
HEADLAMP, TAILLAMP = (1.0, 0.86, 0.25), (1.0, 0.08, 0.04)


def emit(sim, push):
    c = sim.car
    ca, sa, amb = math.cos(c.h), math.sin(c.h), 0.3 + 0.7 * sim.light
    on = sim.hl + (1 if sim.flash > 0 else 0)

    def at(lx, ly):
        return c.x + lx * ca - ly * sa, c.y + lx * sa + ly * ca

    hl, hw = CAR_L / 2, CAR_W / 2
    lx = -hl + 0.15
    while lx < hl:
        ly = -hw + 0.15
        while ly < hw:
            ex, ey = max(0, abs(lx) - (hl - 0.6)), max(0, abs(ly) - (hw - 0.6))
            if ex * ex + ey * ey <= 0.36:                                    # rounded corners
                side = abs(ly)
                inner = side < hw - 0.45
                k = amb
                if lx > hl - 0.45 and hw - 1.15 < side < hw - 0.2:
                    col, k = HEADLAMP, 0.35 + 0.65 * min(1, on)
                elif lx < -hl + 0.4 and hw - 1.05 < side < hw - 0.2:
                    col, k = TAILLAMP, 0.55 + 0.45 * (1 - sim.light)
                elif inner and 0.6 < lx < 1.7:
                    col = CAR_GLASS
                elif inner and -2.5 < lx < -1.8:
                    col = CAR_GLASS
                elif inner and -1.8 <= lx <= 0.6:
                    col = CAR_ROOF
                else:
                    col, k = CAR_BODY, amb * (0.75 if side > hw - 0.3 else 1)
                x, y = at(lx, ly)
                push(x, y, (col[0] * k, col[1] * k, col[2] * k), 0.45, 0)
            ly += 0.35
        lx += 0.35
    dark = 1 - sim.light
    for side in (-1, 1):
        tx, ty = at(-hl - 0.6, side * (hw - 0.6))
        push(tx, ty, (0.55 * (0.3 + 0.7 * dark), 0.03, 0.02), 5, 2)
        if on > 0.05:
            fx, fy = at(hl + 0.4, side * (hw - 0.6))
            push(fx, fy, (0.5 * min(1, on), 0.42 * min(1, on), 0.15 * min(1, on)), 3, 2)
    if dark > 0.03:
        for f in sim.flies:
            g = f.glow * dark
            push(f.x, f.y, (0.5 * 0.22 * g, 0.85 * 0.22 * g, 0.15 * 0.22 * g), 4.5 * (0.5 + f.glow), 2)
        for f in sim.flies:
            k = (0.2 + 0.8 * f.glow) * dark
            push(f.x, f.y, (0.85 * k, 1.0 * k, 0.3 * k), 0.8, 1)
    if sim.light > 0.03:
        k = sim.light
        for b in sim.birds:
            if b.mode == "perch":
                push(b.x, b.y, (0.95 * k, 0.93 * k, 0.86 * k), 0.7, 1)
                continue
            bc, bs, opened = math.cos(b.h), math.sin(b.h), 0.35 + 0.65 * abs(math.cos(b.flap))
            l = -0.6
            while l <= 0.61:
                push(b.x + l * bc, b.y + l * bs, (0.95 * k, 0.93 * k, 0.86 * k), 0.55, 1)
                l += 0.4
            for side in (-1, 1):
                l = 0.4
                while l <= 2.3:
                    lx, ly, tip = -0.3 * l, side * l * opened, 0.45 if l > 1.8 else 1
                    push(b.x + lx * bc - ly * bs, b.y + lx * bs + ly * bc,
                         (0.95 * k * tip, 0.93 * k * tip, 0.86 * k * tip), 0.5, 1)
                    l += 0.45

# ---------- terminal rendering (ports the page's ground and canopy shaders; static cells are cached) ----------
RAMP = " .,:-~=+*vxo%#&W@"
BG = (4, 6, 14)
SEED = 1
FPS = 24
TILE = 32                         # cached cells per world-row tile
MIN_W, MIN_H = 40, 16
NIGHT, SUN, HL_WARM = (0.55, 0.7, 1.2), (1.05, 1.0, 0.92), (1.0, 0.9, 0.6)
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1000l\x1b[?1006l"   # SGR click reports
MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESC_PREFIX_RE = re.compile(r"\x1b[\[O](<[\d;]*)?")


def moon(x, y):
    """Moonlight patches."""
    return ss(0.55, 0.75, vnoise(x * 0.045 + 30, y * 0.045))


def mix3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


class World:
    """The forest on a world lattice of terminal cells. Everything that never moves (ground, road, stream, logs,
    canopy, shadows, moonlight) is worked out once per cell and kept in tiles of TILE cells along a world row;
    each frame only mixes night and day and adds the headlights and the moving things."""

    def __init__(self, W, rows, seed):
        self.W, self.rows, self.seed = W, rows, seed
        self.ru = WORLD_H / rows                 # metres per row
        self.cu = self.ru / 2                    # a terminal cell is about twice as tall as it is wide
        self.tiles, self.trees, self.logs = {}, {}, {}

    def tree(self, ci, cj):
        key = (ci, cj)
        if key not in self.trees:
            self.trees[key] = tree_at(ci, cj, self.seed)
        return self.trees[key]

    def log(self, ci, cj):
        key = (ci, cj)
        if key not in self.logs:
            self.logs[key] = log_at(ci, cj, self.seed)
        return self.logs[key]

    def canopy(self, x, y):
        """The top-most canopy over (x, y): its height (0 at the rim, 1 at the crown; 0 is open sky) and its tree."""
        ci, cj = math.floor(x / TREE_CELL), math.floor(y / TREE_CELL)
        best, tree = 0.0, None
        for j in (-1, 0, 1):
            for i in (-1, 0, 1):
                t = self.tree(ci + i, cj + j)
                if t is None:
                    continue
                dx, dy = x - t[0], y - t[1]
                h = 1 - math.hypot(dx, dy) / (t[2] * (1 + 0.14 * math.sin(math.atan2(dy, dx) * 5 + t[3] * 40)))
                if h > best:
                    best, tree = h, t
        return best, tree

    def cell(self, x, y, rx):
        """(day, night, albedo, warm gain, albedo gain, under canopy) for the cell centred on (x, y); rx = road_x(y)."""
        h, t = self.canopy(x, y)
        if h > 0:
            dx, dy = (x - t[0]) / t[2], (y - t[1]) / t[2]
            lit = clamp((dx * -0.6 + dy * 0.8) * 0.8 + 0.2 + 0.4 * h, 0.0, 1.0)
            tex = 0.6 * vnoise(x * 1.6 + t[3] * 40, y * 1.6) + 0.4 * vnoise(x * 3.7, y * 3.7 + 20)
            tone = clamp(0.15 + 0.55 * lit + 0.6 * (tex - 0.5), 0.0, 1.0)
            if t[3] > 0.85:
                lo, hi = (0.08, 0.18, 0.05), (0.45, 0.6, 0.16)       # pale young trees
            elif t[3] > 0.6:
                lo, hi = (0.02, 0.09, 0.06), (0.08, 0.3, 0.15)       # dark conifers
            else:
                lo, hi = (0.03, 0.12, 0.04), (0.2, 0.46, 0.12)       # broadleaf
            rim = 0.7 + 0.3 * ss(0.0, 0.25, h)
            alb = tuple(v * rim for v in mix3(lo, hi, tone))
            day = (alb[0] * SUN[0], alb[1] * SUN[1], alb[2] * SUN[2])
            if tex > 0.72 and lit > 0.5:                               # sun flecks
                day = (day[0] + 0.2, day[1] + 0.2, day[2] + 0.08)
            m = 0.1 + 0.5 * moon(x, y)
            return day, (alb[0] * m * NIGHT[0], alb[1] * m * NIGHT[1], alb[2] * m * NIGHT[2]), alb, 0.1, 0.8, True
        n, n2 = vnoise(x * 0.7, y * 0.7), vnoise(x * 2.3 + 9, y * 2.3)
        k = 0.8 + 0.4 * n2
        alb = ((0.06 + 0.07 * n) * k, (0.09 + 0.06 * n) * k, (0.035 + 0.025 * n) * k)       # forest floor
        cl = clearing(x, y, self.seed)
        if cl > -0.04:                                                                        # meadow
            g = 0.75 + 0.5 * n2
            gc = (0.2 * g, 0.36 * g, 0.1 * g)
            if hash2(math.floor(x * 1.5), math.floor(y * 1.5)) > 0.975:
                gc = (0.9, 0.82, 0.35)
            alb = mix3(alb, gc, ss(-0.04, 0.02, cl))
        lg = self.log(math.floor(x / LOG_CELL), math.floor(y / LOG_CELL))
        if lg:                                                                                # fallen log
            dx, dy = x - lg[0], y - lg[1]
            along, across = dx * math.cos(lg[2]) + dy * math.sin(lg[2]), dy * math.cos(lg[2]) - dx * math.sin(lg[2])
            if abs(along) < lg[3] and abs(across) < 0.6:
                if abs(along) > lg[3] - 0.25:
                    alb = (0.55, 0.42, 0.26)
                else:
                    b = 0.75 + 0.5 * vnoise(along * 3, across * 6)
                    alb = (0.3 * b, 0.2 * b, 0.11 * b)
        sd, sw = abs(stream_dist(x, y, self.seed)), STREAM_W + 0.8 * (n - 0.5)
        if sd < sw + 0.8:                                                                     # muddy bank
            alb = (0.16 * k, 0.13 * k, 0.07 * k)
        if sd < sw:                                                                           # stream
            alb = mix3((0.06, 0.18, 0.26), (0.14, 0.32, 0.4), n2)
        dx, edge = abs(x - rx), ROAD_W / 2 + 0.7 * (n - 0.5)
        if dx < edge:
            if sd < STREAM_W + 1.2:                                                           # plank bridge
                plank = math.floor(y * 1.25)
                b = 0.55 if y * 1.25 - plank < 0.15 else 0.9 + 0.2 * hash2(plank, 3)
                alb = (0.42 * b, 0.29 * b, 0.16 * b)
                if dx > edge - 0.4:
                    alb = (0.3, 0.2, 0.12)
            else:                                                                             # dirt road
                b = 0.82 + 0.3 * n2
                alb = (0.44 * b, 0.34 * b, 0.21 * b)
                if abs(dx - 1.6) < 0.35:                                                      # wheel ruts
                    alb = (alb[0] * 0.72, alb[1] * 0.72, alb[2] * 0.72)
                if dx < 0.35:                                                                 # grass on the crown
                    alb = mix3(alb, (0.24, 0.3, 0.12), 0.7)
                if edge - dx < 0.5:
                    alb = (alb[0] * 0.8, alb[1] * 0.8, alb[2] * 0.8)
        # Day: canopy shadows fall to the lower right, with dapples of sun through the leaves.
        sh, _ = self.canopy(x - 2.4, y + 1.8)
        cov = ss(0.0, 0.15, sh) * (1 - 0.8 * ss(0.62, 0.72, vnoise(x * 0.9, y * 0.9 + 5)))
        d = 1 - 0.55 * cov
        m = 0.1 + 0.55 * moon(x, y)
        return ((alb[0] * d * SUN[0], alb[1] * d * SUN[1], alb[2] * d * SUN[2]),
                (alb[0] * m * NIGHT[0], alb[1] * m * NIGHT[1], alb[2] * m * NIGHT[2]), alb, 0.18, 1.4, False)

    def row(self, j, i0):
        """Cached static cells of world row j, columns i0 .. i0 + W - 1."""
        out, ti0 = [], i0 // TILE
        for ti in range(ti0, (i0 + self.W - 1) // TILE + 1):
            tile = self.tiles.get((j, ti))
            if tile is None:
                y = (j + 0.5) * self.ru
                rx = road_x(y, self.seed)
                tile = [self.cell((i + 0.5) * self.cu, y, rx) for i in range(ti * TILE, ti * TILE + TILE)]
                self.tiles[(j, ti)] = tile
            out.extend(tile)
        off = i0 - ti0 * TILE
        return out[off:off + self.W]

    def prune(self, j0):
        """Drop what has scrolled out of the view, so a long drive does not grow the caches without end."""
        if len(self.tiles) > 4 * (self.rows + 8) * (self.W // TILE + 2):
            self.tiles = {k: v for k, v in self.tiles.items() if j0 - 4 <= k[0] <= j0 + self.rows + 4}
            self.trees.clear()
            self.logs.clear()


def render(sim, world):
    """Return (chars, colours) for the forest rows: ground or canopy, headlights, car, animals, glow."""
    W, rows, cu, ru = world.W, world.rows, world.cu, world.ru
    i0, j0 = math.floor((sim.camX - sim.Wu / 2) / cu), math.floor(sim.camY / ru)
    world.prune(j0)
    L = sim.light
    tw = 4 * L * (1 - L) * 0.8
    tint = (1 + 0.25 * tw, 1 - 0.15 * tw, 1 - 0.35 * tw)          # dawn and dusk warm the light
    t0, t1, t2 = tint
    static, col = [], []
    for r in range(rows):
        cells = world.row(j0 + rows - 1 - r, i0)
        static.append(cells)
        row = []
        for day, night, _, _, _, _ in cells:
            row.append([(night[0] + (day[0] - night[0]) * L) * t0, (night[1] + (day[1] - night[1]) * L) * t1,
                        (night[2] + (day[2] - night[2]) * L) * t2])
        col.append(row)

    def cell_of(x, y):
        return math.floor(x / cu) - i0, j0 + rows - 1 - math.floor(y / ru)

    level, reach = beam(sim)
    if level >= 0.01:                                             # headlights, only over the cone's bounding box
        c = sim.car
        ca, sa = math.cos(c.h), math.sin(c.h)
        fx, fy = c.x + ca * CAR_L / 2, c.y + sa * CAR_L / 2
        half = LAMP_OFF + reach * (0.06 + HL_SPREAD) + 0.5
        xs = (fx - sa * half, fx + sa * half, fx + ca * reach - sa * half, fx + ca * reach + sa * half)
        ys = (fy + ca * half, fy - ca * half, fy + sa * reach + ca * half, fy + sa * reach - ca * half)
        c0, r1 = cell_of(min(xs), min(ys))
        c1, r0 = cell_of(max(xs), max(ys))
        for r in range(max(0, r0), min(rows, r1 + 1)):
            y = (j0 + rows - 1 - r + 0.5) * ru
            srow, crow = static[r], col[r]
            for cc in range(max(0, c0), min(W, c1 + 1)):
                v = headlight_at(sim, (i0 + cc + 0.5) * cu, y)
                if v > 0:
                    _, _, alb, kw, ka, _ = srow[cc]
                    cell = crow[cc]
                    cell[0] += v * (HL_WARM[0] * kw + alb[0] * ka)
                    cell[1] += v * (HL_WARM[1] * kw + alb[1] * ka)
                    cell[2] += v * (HL_WARM[2] * kw + alb[2] * ka)

    layers = ([], [], [])
    emit(sim, lambda x, y, rgb, size, layer: layers[layer].append((x, y, rgb, size)))
    for x, y, rgb, _ in layers[0]:                                # the car, hidden under overhanging canopy
        cc, r = cell_of(x, y)
        if 0 <= cc < W and 0 <= r < rows and not static[r][cc][5]:
            col[r][cc] = list(rgb)
    for x, y, rgb, _ in layers[1]:
        cc, r = cell_of(x, y)
        if 0 <= cc < W and 0 <= r < rows:
            col[r][cc] = list(rgb)
    for x, y, rgb, size in layers[2]:                             # soft additive glow
        rad = size / 2
        ca0, rb = cell_of(x - rad, y - rad)
        ca1, ra = cell_of(x + rad, y + rad)
        for r in range(max(0, ra), min(rows, rb + 1)):
            cy = (j0 + rows - 1 - r + 0.5) * ru
            for cc in range(max(0, ca0), min(W, ca1 + 1)):
                d = math.hypot((i0 + cc + 0.5) * cu - x, cy - y) / rad
                if d < 1:
                    f = (1 - d) ** 2
                    cell = col[r][cc]
                    cell[0] += rgb[0] * f
                    cell[1] += rgb[1] * f
                    cell[2] += rgb[2] * f

    chars, colours = [], []
    n = len(RAMP)
    for row in col:
        crow, ccol = [], []
        for rr, gg, bb in row:
            lum = max(rr, gg, bb)
            idx = int(min(0.999, max(0.0, lum ** 0.75 * 1.1 if lum > 0 else 0.0)) * n)
            crow.append(RAMP[idx])
            k = (0.45 + 0.75 * lum) / max(lum, 1e-3)
            ccol.append((min(255, int(rr * k * 255)), min(255, int(gg * k * 255)), min(255, int(bb * k * 255))))
        chars.append(crow)
        colours.append(ccol)
    return chars, colours


def status(sim, paused, W, last_honk):
    line = " " + status_text(sim) + (" · paused" if paused else "") + (" · " + last_honk if last_honk else "")
    line += " · D +/- click Space R Q"
    return line[:W].ljust(W)


def to_ansi(ch, co, line):
    out = ["\x1b[H", "\x1b[48;2;%d;%d;%dm" % BG]
    last = None
    for crow, ccol in zip(ch, co):
        for s, rgb in zip(crow, ccol):
            if rgb != last:
                out.append("\x1b[38;2;%d;%d;%dm" % rgb)
                last = rgb
            out.append(s)
        out.append("\r\n")
    out.append("\x1b[38;2;125;130;153m" + line)
    return "".join(out)


_pending = ""   # unfinished escape sequence carried over to the next read


def read_keys(fd):
    """Return keys pressed since the last frame: names, plus ("mouse", b, x, y, down) for SGR mouse events."""
    global _pending
    fresh = ""
    while select.select([fd], [], [], 0)[0]:
        chunk = os.read(fd, 64)
        if not chunk:
            break
        fresh += chunk.decode(errors="ignore")
    data, _pending = _pending + fresh, ""
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b":
            if data[i + 1:i + 2] in ("[", "O") and data[i + 2:i + 3] in ("A", "B", "C", "D"):
                i += 3                                   # arrow keys do nothing here
                continue
            m = MOUSE_RE.match(data, i)
            if m:
                keys.append(("mouse", int(m[1]), int(m[2]), int(m[3]), m[4] == "M"))
                i = m.end()
                continue
            if fresh and ESC_PREFIX_RE.fullmatch(data, i):   # split mid-sequence: finish it next frame
                _pending = data[i:]
                break
            if data.startswith("\x1b[<", i):   # malformed mouse report: skip it, never treat it as Esc
                i += 3
                continue
            keys.append("esc")
        else:
            keys.append(data[i].lower())
        i += 1
    return keys


def parse_args(argv):
    ap = argparse.ArgumentParser(description="ASCII forest drive for the terminal.")
    ap.add_argument("--at", type=float, metavar="T", help="print one plain-text frame at T seconds and exit")
    ap.add_argument("--time", choices=MODES, default="night", help="night, day or auto (a cycle with dawn and dusk)")
    ap.add_argument("--speed", type=float, default=DEFAULT_SPEED, metavar="KMH",
                    help="target speed in km/h, 0 to %d (default %d)" % (SPEED_MAX, DEFAULT_SPEED))
    return ap.parse_args(argv)


def view_size():
    W, H = shutil.get_terminal_size((100, 40))
    return W, H - 1                      # the last row is the status line


def main():
    args = parse_args(sys.argv[1:])
    mode, speed = args.time, clamp(args.speed, 0, SPEED_MAX)

    def new_sim(W, rows):
        return make_sim(W / (rows * 2), SEED, mode, speed)   # a terminal cell is about twice as tall as it is wide

    if args.at is not None:
        W, rows = view_size()
        if W < MIN_W or rows < MIN_H - 1:
            print("Make the terminal at least %dx%d." % (MIN_W, MIN_H))
            return
        sim = new_sim(W, rows)
        while sim.t + 1e-9 < args.at:
            step_sim(sim, min(1 / 30, args.at - sim.t))
        ch, _ = render(sim, World(W, rows, SEED))
        print("\n".join("".join(r).rstrip() for r in ch))
        print(status(sim, False, W, "").rstrip())
        return

    out = sys.stdout
    fd = sys.stdin.fileno()
    old = None
    if termios and sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG + (MOUSE_ON if old else ""))
    sim, world, size, paused, last_honk = None, None, None, False, ""
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            dt, last = min(0.1, now - last), now
            W, rows = view_size()
            if (W, rows) != size:
                size = (W, rows)
                out.write("\x1b[2J")
                if W >= MIN_W and rows >= MIN_H - 1:
                    sim = new_sim(W, rows)
                    world = World(W, rows, SEED)
                    last = time.monotonic()        # building the view is not drive time
                else:
                    sim = world = None
            for k in read_keys(fd) if old else []:
                if isinstance(k, tuple):
                    _, b, x, y, down = k
                    if down and not b & 64 and not b & 3 and sim:   # left button press; wheel ignored
                        wx = sim.camX - sim.Wu / 2 + (x - 0.5) * world.cu
                        wy = sim.camY + (rows - (y - 0.5)) * world.ru
                        last_honk = honk(sim, wx, wy)
                    continue
                if k in ("q", "esc"):
                    return
                if not sim:
                    continue
                if k == " ":
                    paused = not paused
                elif k == "r":
                    sim, last_honk = new_sim(W, rows), ""
                elif k == "d":
                    mode = MODES[(MODES.index(mode) + 1) % len(MODES)]
                    set_mode(sim, mode)
                elif k in ("+", "=", "-", "_"):
                    speed = clamp(speed + (SPEED_STEP if k in ("+", "=") else -SPEED_STEP), 0, SPEED_MAX)
                    set_speed(sim, speed)
            if not sim:
                out.write("\x1b[H\x1b[38;2;255;255;255mMake the terminal at least %dx%d." % (MIN_W, MIN_H))
                out.flush()
                time.sleep(0.3)
                continue
            if not paused:
                step_sim(sim, dt)
            ch, co = render(sim, world)
            out.write(to_ansi(ch, co, status(sim, paused, W, last_honk)))
            out.flush()
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write((MOUSE_OFF if old else "") + "\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
