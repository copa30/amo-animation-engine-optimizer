#!/usr/bin/env bash
# AMO demo: full loop on the tiny engine (about a minute). Needs python3 and ffmpeg.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
AMO="$PY ../../scripts/amo.py"
rm -rf .amo
$AMO detect
$AMO bench --label baseline --runs 2 --output slow.mp4 -- $PY render.py --mode slow --out slow.mp4
$AMO ref --label baseline --source slow.mp4
$AMO log --title "Baseline: one PPM file per frame, background redrawn every frame" --run baseline
$AMO bench --label cache-and-pipe --runs 2 --output fast.mp4 -- $PY render.py --mode fast --out fast.mp4
$AMO ref --label cache-and-pipe --source fast.mp4
$AMO compare baseline cache-and-pipe
$AMO log --title "Cache static background + pipe raw frames into ffmpeg" --run cache-and-pipe --compare baseline__cache-and-pipe --status kept
$AMO report --title "tiny-engine demo" --episode-frames 16200
echo "Open examples/tiny-engine/.amo/report.html"
