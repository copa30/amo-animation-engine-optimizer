# AMO · the animation engine optimizer

**Find out how fast your animation engine really is, make it faster where it can be, and prove the image did not change.**

[Português](README.pt-BR.md)

AMO is an open method + a small CLI + a Claude skill for anyone who renders a lot of video from
code: Remotion, Three.js or any browser-captured engine, Canvas, Blender, FFmpeg pipelines,
Python frame scripts. It was born from optimizing a real engine, *Motor Scientific Cinematic 3D*
(Three.js + ffmpeg, built with Claude Code):

| measured on an AMD Radeon 760M integrated GPU | before | after |
|---|---:|---:|
| time per frame | 209.7 ms | **108.0 ms (−48%)** |
| 9-min episode (16,526 frames) | 42.7 min | **27.2 min (−36%)** |
| worst case (P95) per frame | 278.2 ms | **124.1 ms (−55%)** |
| reference frames identical | 89/94 | **94/94** |

![The "after" scene: container ship at sunset, rendered with Three.js + ffmpeg](docs/media/render-lab-after.jpg)

| before (v1) × after | |
|---|---|
| ![Before and after wipe](docs/media/render-lab-before-after.jpg) | **The "after" look:** Gerstner ocean waves, sky reflection and sun glints on the water, bow foam and wake, a modelled hull with textured containers, ACES tone mapping. All in Three.js, rendered frame by frame and encoded with ffmpeg.<br><br>▶ [Watch the 23 s video](docs/media/render-lab-en-720p.mp4) · 🧪 [Try the interactive Render Lab](https://claude.ai/artifact/9QPYW1KfE9NE9h8VYT6hTL) |

Those are the numbers of *one* engine on *one* machine. AMO does not promise them to you.
It measures **your** engine on **your** machine, optimizes where there is room, and tells you
plainly when there isn't.

## New: amo-token-saver

A second, smaller skill in this repository. It cuts the tokens Claude spends **looking** at videos made with code:
the same 8 frames of a reel went from 21,528 to **1,476 tokens (−93%)**, and it found 100 of 100 defects planted in a test,
with 5 false alarms. These figures cover image review only, not the whole session.

→ [What it does, how it was measured and how to install it](skills/amo-token-saver/README.md) · [Download the .skill file](downloads/amo-token-saver.skill)

## How it works

```
measure → lock the reference → change one thing → measure again → prove the pixels → record → report
```

1. `amo detect` — finds the engine and the machine (CPU, GPU, ffmpeg, hardware encoders).
2. `amo bench` — times your real render command (median of N runs, ms/frame, P95, time per stage).
3. `amo ref` — hashes every decoded frame of the approved render.
4. `amo compare` — frame-by-frame proof: IDENTICAL, VISUALLY EQUAL (PSNR), CHANGED (with diff images) or MISMATCH.
5. `amo log` — keeps the recipe: every step, kept or reverted.
6. `amo report` — a bilingual (EN/PT) HTML report with your real numbers and your GPU, ready to screenshot and post.

The engine-specific knowledge lives in [`adapters/`](adapters): what usually costs time in
[Remotion](adapters/remotion.md), [Three.js / browser capture](adapters/threejs-browser.md),
[Canvas & Python frames](adapters/canvas.md), [Blender](adapters/blender.md) and
[FFmpeg](adapters/ffmpeg.md), how to fix it, and how to prove the fix.

## Use it with Claude (recommended)

AMO is a [Claude skill](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview):
the whole repository is the skill folder (`SKILL.md` at the root).

**Claude Code**
```bash
# for all your projects
git clone https://github.com/copa30/amo-animation-engine-optimizer ~/.claude/skills/amo-animation-engine-optimizer
# or only for one project
git clone https://github.com/copa30/amo-animation-engine-optimizer .claude/skills/amo-animation-engine-optimizer
```
Then, in your engine's folder, ask: *"Use AMO to measure and optimize my render."*

**Claude app**: zip this folder and add it as a custom skill (see Anthropic's skills docs).

Claude will detect your engine, ask for your render command, take a baseline, propose
optimizations one at a time, prove each one, and build the report. It asks before long
renders or edits to your files.

## Use it without Claude

Requirements: Python 3.8+ and ffmpeg/ffprobe in PATH. No pip packages.

```bash
python scripts/amo.py detect
python scripts/amo.py bench --label baseline --runs 3 --output out.mp4 -- npm run render
python scripts/amo.py ref --label baseline --source out.mp4
# ...change one thing...
python scripts/amo.py bench --label jpeg-frames --runs 3 --output out.mp4 -- npm run render
python scripts/amo.py ref --label jpeg-frames --source out.mp4
python scripts/amo.py compare baseline jpeg-frames
python scripts/amo.py log --title "JPEG frames" --run jpeg-frames --compare baseline__jpeg-frames --status kept
python scripts/amo.py report --title "My channel engine" --episode-frames 16200
```

Try the whole loop in about a minute with the bundled example:
```bash
cd examples/tiny-engine && bash run-demo.sh      # Windows: run-demo.bat
```

### Better numbers with two lines of logging

If your engine prints these lines, AMO also reports per-frame P95 and where the time goes:
```
AMO_FRAME 12.4          # once per frame, milliseconds
AMO_STAGE encode 8210   # per stage, milliseconds (summed)
```

## Principles

- **Measure first, one change at a time.**
- **The pixels are the contract.** Changes that alter the image are reverted or recorded as intended.
- **Honest results.** Under ~5% or inside the noise is reported as "already well optimized".
- **Every number has a machine.** The report always shows the CPU and GPU.

## Roadmap

- Simplified Chinese (zh-CN) docs and report — contributions welcome.
- More adapters (Manim, Motion Canvas specifics, After Effects / aerender, DaVinci scripts).
- Report export as image/video for posting.

## Need it done for you?

Optimization audits for channels and studios (measure, optimize, report) — contact: https://x.com/andre_copati.

## License

[MIT](LICENSE) © André Simões Copati
