---
name: amo-animation-engine-optimizer
description: Audit and speed up an animation or video render pipeline (Remotion, Three.js or other browser capture, Canvas, Blender, FFmpeg, Python frame scripts) with measured before/after numbers and pixel-by-pixel proof that the image did not change. Use when the user wants faster renders, lower render time per frame or episode, fewer AI tokens spent reviewing renders, or a shareable report of render gains.
---

# AMO · the animation engine optimizer

AMO turns "it feels faster" into numbers anyone can check. The loop is always the same:
**measure → lock the reference → change one thing → measure again → prove the pixels → record → report.**

Reply in the user's language (Portuguese and English are both first-class; the report
switches between EN and PT). Keep the tools' output in English so logs stay comparable.

All commands below use `amo` as shorthand for `python <this skill folder>/scripts/amo.py`
(use `python3` where `python` is Python 2 or missing). The only requirements are Python 3.8+
and ffmpeg/ffprobe in PATH. AMO writes everything to `.amo/` inside the user's project;
suggest adding `.amo/` to `.gitignore`.

## Ground rules (do not skip)

1. **Measure before touching anything.** No baseline, no optimization.
2. **One change per cycle.** Two changes at once make the numbers impossible to attribute.
3. **The pixels are the contract.** A change that alters the image is either reverted or
   recorded as an *intended change*, with the user's agreement, before it is kept.
4. **Tell the truth about small gains.** If the gain is under ~5% or inside the run-to-run
   noise, say so plainly ("this engine is already in good shape here"). Do not invent
   gains, do not round up, do not extrapolate to other machines.
5. **Declare the machine.** Every number belongs to a CPU/GPU. A gain on an integrated GPU
   is not a promise for a dedicated one, and the reverse.
6. **Ask before slow or risky steps**: full-length renders that take long, installing
   packages, changing the user's render scripts, deleting outputs. Prefer a short
   representative clip (e.g. 10–30 s of the real project) for the loop, then confirm on
   the full episode at the end.
7. **Never edit the user's files without showing the diff** and keeping the original path
   working (behind a flag or in a branch) until the proof passes.

## The cycle

### 1. Detect
```
amo detect
```
Reads the project and the machine into `.amo/machine.json`: engine signals, CPU, RAM,
GPU(s), ffmpeg build and its hardware encoders. Then open the adapter(s) it lists:
`adapters/remotion.md`, `adapters/threejs-browser.md`, `adapters/canvas.md`,
`adapters/blender.md`, `adapters/ffmpeg.md`. If detection is wrong, ask the user and pass
`--gpu "<name>"` to declare the GPU by hand.

Also find the render command the user really runs (package.json scripts, a .bat/.sh, a
Python entry point) and the output it produces. Confirm both with the user.

### 2. Baseline
```
amo bench --label baseline --output out.mp4 --runs 3 -- <render command>
```
- `--output` lets AMO count frames (video file, or a quoted glob like `'frames/*.png'`);
  otherwise pass `--frames N`.
- Use `--runs 3` (median is kept) when gains may be small; `--warmup 1` for engines with a
  bundler or shader cache (Remotion, Vite, Blender's first frame).
- **Optional but valuable:** instrument the engine to print `AMO_FRAME <ms>` once per frame
  and `AMO_STAGE <name> <ms>` per stage (setup, draw, capture, encode…). AMO then reports
  mean/P95 per frame and where the time goes. Make sure the marks cover the *same span*
  in every variant, or the per-frame numbers are not comparable; the wall-clock ms/frame
  is always the headline number.

Show the user the baseline: ms/frame, total time, slowest stage.

### 3. Lock the reference
```
amo ref --label baseline --source out.mp4
```
Hashes every decoded frame and keeps sample PNGs. Before optimizing, **check determinism**:
render the baseline a second time and run `amo compare baseline <second render>`.
If it is not IDENTICAL, the engine already has hidden state (time-based animation,
unseeded randomness, assets loading late, state leaking between frames). Fixing that comes
first: it is usually required for chunked/parallel rendering and for any proof.
If the engine is non-deterministic by design (e.g. GPU path tracing), use a PSNR threshold
(`--threshold 40`) and say so in the report.

**Comparing across encoders:** pixel identity is checked on *decoded* frames. If a change
touches the encoder (preset, CRF, hardware encoder) the decoded pixels will differ even if
the render is the same. To prove the render itself, compare a lossless export (PNG
sequence, or `-c:v ffv1` / `-qp 0`) of both variants; judge encoder changes separately
with PSNR and file size, as an intended change.

### 4. Plan
From the adapter checklist and the stage breakdown, list candidate optimizations ordered
by expected gain vs. risk, cheapest proof first. Present the top 3–5 to the user with:
what changes, why it should help *on this machine*, whether it can change pixels.
Typical high-value items across engines:
- capture: screenshots → direct pixel read / shared memory → raw frames piped to ffmpeg;
- frames as pure functions of the frame number (enables chunks, caching and proofs);
- cache what does not change between frames (backgrounds, text layout, geometry, assets);
- parallel chunks of frames when one process leaves CPU/GPU idle, then join without
  re-encoding;
- re-render only changed chunks (hash inputs per chunk);
- encode once; avoid PNG encode/decode round trips between steps;
- replace "look at 60 screenshots" reviews with `amo compare` (big AI-token saving).

### 5. Apply one change and measure
Implement the change behind a flag when possible, then:
```
amo bench --label <short-name> --output out.mp4 --runs 3 -- <render command>
amo ref --label <short-name> --source out.mp4
amo compare baseline <short-name>
```
`compare` verdicts: **IDENTICAL**, **VISUALLY EQUAL** (all frames ≥ threshold dB),
**CHANGED** (writes diff PNGs of the worst frames to `.amo/compare/`), **MISMATCH**
(frame count or resolution differ). It exits non-zero on CHANGED/MISMATCH unless
`--allow-change` is given, so it can gate CI.

### 6. Decide and record
```
amo log --title "<what changed>" --run <short-name> --compare baseline__<short-name> --status kept|reverted|intended-change --note "<why>"
```
- Slower, or within noise → revert and log as `reverted` (negative results are part of
  the report and build trust).
- Faster and IDENTICAL/VISUALLY EQUAL → keep.
- Faster but CHANGED → show the diff images; keep only if the user accepts it as an
  intended change, then lock a new reference for later steps.

Repeat 5–6. Stop when the remaining ideas are low-gain or the user is happy. Re-measure
the final state on the full-length project once.

### 7. Report
```
amo report --title "<project>" --episode-frames <frames of a typical episode> --repo <repo url>
```
Writes `.amo/report.html`: headline gain, ms/frame, episode time, P95, identical frames,
the recipe (every step, including reverted ones), time per stage, pixel proof and the
machine. It is bilingual (EN/PT toggle, `?lang=pt`). Open it, check the numbers against
the run files, then hand it to the user. Suggest they screenshot or screen-record it to
post; the headline wording already avoids overclaiming.

## Communicating results

- Lead with the measured number and the machine: "209.7 → 108.0 ms/frame (−48%) on an
  AMD Radeon 760M integrated GPU, 94/94 frames identical".
- Separate measured facts from estimates (e.g. AI-token savings are estimates unless
  logged).
- When the gain is small: "AMO found little to optimize here — the engine was already
  efficient on this machine." That is a valid, useful outcome.
- Never promise the same gain to other people or machines.

## Files

- `scripts/amo.py` – the CLI (detect, bench, ref, compare, log, report). Stdlib + ffmpeg.
- `adapters/*.md` – engine-specific bottlenecks, fixes and proof notes.
- `report/template.html` – the report; `amo report` injects the data.
- `examples/tiny-engine/` – a 100-line engine with a slow and a fast mode to try the loop.
- `docs/pt-BR/GUIA.md` – the method explained in Portuguese for humans.
