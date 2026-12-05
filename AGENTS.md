# PythonASCIIForestDriveTerminal Repository Instructions

## Scope

PythonASCIIForestDriveTerminal is a single Python 3 script, `forest_drive.py`, that draws a top-down forest drive in the terminal with 24-bit ANSI colour. It uses the standard library only and has no build step. Do not add third-party packages, a framework, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only. `termios` and `tty` are optional: without them (non-POSIX) the drive plays without keyboard or mouse controls.
- The simulation (from `TAU` down to `emit`) is a line-for-line port of the `SIM-START` ... `SIM-END` block in the three.js page (`ThreeJSASCIIForestDrive/index.html`): same constants, same mulberry32 `Rng`, same `hash2` and `vnoise`, same step order and the same order of random draws, so the same seed gives the same road, forest, car path and animals in both. Keep the two in step.
- World units are metres; x runs across and y forward. The view is `WORLD_H` = 60 m tall and as wide as the terminal's shape allows; a terminal cell counts as twice as tall as it is wide. The car sits 32% up the view.
- The road centre line is `road_x(y)`: seeded value noise, 9 m wide (`ROAD_W`). The car (7 × 3.6 m) follows the road tangent with a pull back to the centre line and stays on the road at every speed from 0 to 120 km/h.
- Time: `night` (default), `day`, or `auto`, an 80 s cycle (`CYCLE`) with dawn at 20-30 s and dusk at 60-70 s. Headlights are on while the light level is below `HEADLIGHT_DARK` = 0.55.
- A left click is `honk`: the high beams flash for 0.6 s, and the fireflies (night) or birds (day) within `SCARE_RADIUS` = 22 m scatter.
- Rendering ports the page's two forest shaders. Everything that never moves (ground, road, bridge, stream, logs, canopy, canopy shadows, moonlight) is computed once per world cell and cached in `World` tiles of `TILE` = 32 cells along a world row; the cache is pruned as the view scrolls on. Each frame mixes night and day, adds the headlight cones (only inside the cone's bounding box), stamps the car (hidden under overhanging canopy), the fireflies and birds, and adds the soft glow.
- The glyph comes from the brightest channel over the 17-glyph ramp ` .,:-~=+*vxo%#&W@`, the same rule as the ASCII koi pond.
- `--at T` runs the drive from 0 to T seconds in 1/30 s steps and prints one plain-text frame (no escape codes) plus the status line, sized to the terminal (`COLUMNS` and `LINES` win), and exits 0. `--time` and `--speed` set the start.
- The live view needs at least 40 × 16; below that it shows "Make the terminal at least 40x16." instead of drawing. A resize starts the drive again at the new size.
- On every exit (`Q`, `Esc`, Ctrl+C or an error) the terminal is restored: input mode, mouse reporting off, cursor shown, alternate screen left.
- Change the look only when the project owner asks, one part at a time.

## Verification

Byte-compile the script and print snapshots before committing:

```sh
python3 -m py_compile forest_drive.py
COLUMNS=100 LINES=34 python3 forest_drive.py --at 20                 # exit 0: 33 rows of 100 characters, then "forest drive · night · 40 km/h · 0.22 km driven · fireflies N lit · headlights on ..."
COLUMNS=100 LINES=34 python3 forest_drive.py --time day --at 20      # exit 0: the sunlit forest, "... birds N flying · headlights off ..."
COLUMNS=30 LINES=10 python3 forest_drive.py --at 1                   # exit 0: "Make the terminal at least 40x16."
```

`py_compile` writes `__pycache__/`, which Git ignores. If the simulation changes, make the same change in the three.js page and compare the two: build `make_sim(1.5, 1, mode, 60)` here and `makeSim(1.5, 1, mode, 60)` there for `night`, `day` and `auto`, step both at 1/30 s with honks 15 m ahead of the car and a speed change on the way, and compare `road_x`, `tree_at`, `log_at`, the car state, every firefly and bird, the emitted points and the status text: the numbers must agree to about 1e-12 and the strings exactly.

A frame must render well under 100 ms at 120 × 40. The live view, colours, keys and mouse only show in a real terminal, so ask the owner to run `python3 forest_drive.py` and confirm. Do not use screenshots or recordings unless the project owner explicitly authorizes that exact action in the current request.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-05. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.
