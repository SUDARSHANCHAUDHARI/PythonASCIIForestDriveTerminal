# PythonASCIIForestDriveTerminal

**Web version:** https://forestdrive.three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-lightgrey)

> A car driving a winding dirt road through a dense forest, seen from above in coloured ASCII letters, right in your terminal. At night its headlights light the way and fireflies blink among the trees; by day birds fly over.

PythonASCIIForestDriveTerminal is the terminal version of the ASCII forest drive. A small car with a white roof, red tail lights and yellow headlights follows a dirt road that winds on forever through clumps of tree canopy, past meadows, fallen logs and plank bridges over streams. Night is the default: a very dark forest, two headlight cones, a red glow behind the car and blinking fireflies. It is a single Python file with no dependencies, for anyone who wants a quiet night drive in a terminal window.

## Screenshots

![PythonASCIIForestDriveTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonASCIIForestDriveTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonASCIIForestDriveTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonASCIIForestDriveTerminal screenshot 4](screenshots/screenshot-4.jpg)

## Overview

`forest_drive.py` runs the same seeded simulation as the three.js twin, [ThreeJSASCIIForestDrive](https://github.com/SUDARSHANCHAUDHARI/ThreeJSASCIIForestDrive), ported line for line, so the road, the trees, the car's path and the animals come out the same in both. It paints the forest with the same maths as the page's shaders, one character per terminal cell, in 24-bit colour. The view scrolls with the car, so the parts of the forest that never move are worked out once per cell, kept in tiles along each world row and reused while they stay in view; each frame only mixes night and day and adds the headlights, the car, the fireflies, the birds and the glow.

## Features

- An endless drive: the road is generated from seeded noise as you go, and the view follows the car.
- The car steers along the road's curve, its heading following the tangent smoothly, and never leaves the dirt.
- **Night** (the default): a very dark forest with moonlight patches, two headlight cones lighting the road and the tree crowns, a red tail-light glow and 40 blinking fireflies.
- **Day**: sunlit greens, canopy shadows on the road with dapples of light, and birds that perch in the trees and take off now and then.
- **Auto**: an 80-second cycle through night, dawn, day and dusk. The headlights switch on at dusk and off at dawn.
- Clearings with flowers, fallen logs and a stream crossing with a plank bridge every 360 metres.
- **Honk**: click the forest. The high beams flash, and the fireflies (at night) or birds (by day) near the click scatter.
- Speed from 0 to 120 km/h in steps of 10 with the `+` / `-` keys.
- A status line such as `forest drive · night · 42 km/h · 1.37 km driven · fireflies 38 lit · headlights on`.
- Follows the terminal size and starts the drive again on resize, down to a 40 × 16 minimum.
- A snapshot mode (`--at`) that prints one plain-text frame and exits, with the size settable through `COLUMNS` and `LINES`.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonASCIIForestDriveTerminal.git
cd PythonASCIIForestDriveTerminal
python3 forest_drive.py
```

The drive fills the terminal and follows it when you resize the window. Shrink the terminal font (`Cmd -`) for a more detailed forest. Quit with `Q`, `Esc` or `Ctrl-C`; the terminal is restored on the way out.

## Keys

- Mouse click: honk (flash the high beams and scatter the fireflies or birds near the click)
- `D` night / day / auto
- `+` / `-` faster or slower, in steps of 10 km/h
- `Space` pause and resume
- `R` restart the drive
- `Q` or `Esc` quit

## Options

- `--time {night,day,auto}`: the starting time (default `night`).
- `--speed KMH`: the starting speed, 0 to 120 km/h (default 40).
- `--at T` prints one plain-text frame (no colour codes) at `T` seconds and exits. Handy for a quick look or a test:

  ```sh
  python3 forest_drive.py --at 20
  python3 forest_drive.py --time day --speed 80 --at 20
  ```

- The frame size follows the terminal. Set `COLUMNS` and `LINES` to pick a size, for example `COLUMNS=100 LINES=34 python3 forest_drive.py --at 20`. The smallest size is 40 × 16.

## Requirements

- Python 3, standard library only. Nothing to install.
- A terminal with truecolor (24-bit) support, such as iTerm2, Kitty, WezTerm or Windows Terminal.
- The keys and the mouse need a POSIX terminal (macOS or Linux). Elsewhere the drive runs without controls.

## How It Works

- **Simulation.** `make_sim` and `step_sim` are a line-for-line port of the three.js page's simulation: the same mulberry32 generator, integer hash and value noise, the same constants and the same order of steps, so the same seed gives the same drive in both. The road's centre line is `road_x(y)`, two octaves of value noise with 30 m and 6 m amplitude. The car (7 × 3.6 m) eases toward the target speed and turns toward the road's tangent with a pull back to the centre line, which holds it within 2.7 m of the centre of the 9 m road.
- **Static tiles.** The view is 60 m tall; a terminal cell is treated as twice as tall as it is wide. For each world cell, `World.cell` works out once the ground (forest floor, meadow, log, stream, bridge or road with ruts), or the tree crown above it (one tree per 7 m cell, three kinds, lit on the sun side), plus its day colour with canopy shadows and dapples and its night colour with moonlight. Cells are kept in tiles of 32 along a world row and pruned once they scroll out of view.
- **Each frame.** `render()` mixes night and day by the light level, warms the colours at dawn and dusk, adds the two headlight cones (30 m long, only inside their bounding box), stamps the car under any overhanging canopy, the fireflies and birds above it, and the soft glow of the tail lights and fireflies. Each cell's letter is picked by its brightest channel from ` .,:-~=+*vxo%#&W@`. At 120 × 40 a frame takes a few milliseconds once the tiles are filled.
- **Time.** In auto, an 80-second cycle runs night 0 to 20 s, dawn 20 to 30 s, day 30 to 60 s, dusk 60 to 70 s and night again. The headlights are on while the light level is below 0.55.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, one character per terminal cell, chosen by brightness from ` .,:-~=+*vxo%#&W@`
- **Input**: `termios` and `tty` for cbreak-mode keys and SGR mouse reports, both optional — without them (Windows) the drive runs without controls
- **Maths**: hash, value noise, road, forest and lighting ported from the three.js twin's simulation and shaders
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
