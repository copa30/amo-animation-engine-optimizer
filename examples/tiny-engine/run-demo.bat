@echo off
rem AMO demo: full loop on the tiny engine (about a minute). Needs Python and ffmpeg in PATH.
cd /d "%~dp0"
if exist .amo rmdir /s /q .amo
set AMO=python ..\..\scripts\amo.py
%AMO% detect || exit /b 1
%AMO% bench --label baseline --runs 2 --output slow.mp4 -- python render.py --mode slow --out slow.mp4 || exit /b 1
%AMO% ref --label baseline --source slow.mp4 || exit /b 1
%AMO% log --title "Baseline: one PPM file per frame, background redrawn every frame" --run baseline
%AMO% bench --label cache-and-pipe --runs 2 --output fast.mp4 -- python render.py --mode fast --out fast.mp4 || exit /b 1
%AMO% ref --label cache-and-pipe --source fast.mp4 || exit /b 1
%AMO% compare baseline cache-and-pipe || exit /b 1
%AMO% log --title "Cache static background + pipe raw frames into ffmpeg" --run cache-and-pipe --compare baseline__cache-and-pipe --status kept
%AMO% report --title "tiny-engine demo" --episode-frames 16200
echo Open examples\tiny-engine\.amo\report.html
