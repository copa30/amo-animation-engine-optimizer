# Adapter · Blender

Signals: `.blend` files, Python scripts importing `bpy`, `blender -b` in scripts.

## Measure

Render headless from the command line so AMO can time it:
```
amo bench --label baseline --output 'render/frame_*.png' -- blender -b scene.blend -o //render/frame_#### -F PNG -s 1 -e 120 -a
```
Use a representative range (e.g. 60–120 frames), not the whole film, during the loop.
Blender prints per-frame times ("Time: 00:01.23"); a small `--python-expr` handler on
`render_pre` / `render_post` can print `AMO_FRAME <ms>` instead.

## Bottlenecks, in the order to try

1. **Device.** Cycles on CPU when a GPU is available is the most common loss.
   Preferences → System → Cycles Render Devices (OptiX/CUDA for NVIDIA, HIP for AMD,
   Metal for Apple, oneAPI for Intel), and the scene's Device = GPU Compute. From the
   command line: `-- --cycles-device OPTIX` (or `CUDA`, `HIP`, `METAL`, `ONEAPI`, `CPU`).
   Check it worked in the log.
2. **Samples + denoising.** Lower max samples, turn on adaptive sampling (noise
   threshold), and denoise (OpenImageDenoise, or OptiX on NVIDIA). Changes pixels by
   design → intended change, judged with PSNR and by eye.
3. **Light paths.** Reduce max bounces (especially transparency/volume), disable caustics
   if unused, clamp indirect.
4. **Persistent data** (Render Properties → Performance): keeps scene data between
   frames for animations; often a large win when scene sync dominates.
5. **Simplify** (texture size limit, subdivision level, child particles) for drafts.
6. **Engine choice.** EEVEE is far faster than Cycles for stylized looks; switching is an
   intended change.
7. **Output.** Render PNG/EXR sequences and encode once with ffmpeg rather than writing
   video directly from Blender (safer to resume, easier to chunk).
8. **Resumable/incremental renders.** Render Output → uncheck Overwrite and check
   Placeholders: re-runs skip finished frames, and several instances can share a range.
9. **Parallel instances.** On one GPU a second instance rarely helps; on CPU-only or
   EEVEE scenes that under-use the machine, 2 instances on split frame ranges can.
   Measure.

## Determinism and proof

- Cycles noise depends on the seed; with "Animated seed" the noise changes every frame by
  design. Keep seed settings identical between variants.
- GPU path tracing is not always bit-identical across runs: render the baseline twice and
  use the PSNR of that pair as the noise floor for `--threshold`.
- Compare PNG sequences: `amo compare 'render_a/*.png' 'render_b/*.png' --threshold 40`.
