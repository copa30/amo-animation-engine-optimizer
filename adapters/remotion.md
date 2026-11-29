# Adapter · Remotion

Signals: `remotion` / `@remotion/cli` / `@remotion/renderer` in package.json, `remotion.config.ts`,
`npx remotion render` in scripts.

Flags change between Remotion versions. Run `npx remotion --version` first and check
`npx remotion render --help` before using any flag below.

## Measure

```
amo bench --label baseline --warmup 1 --runs 3 --output out/video.mp4 -- npx remotion render <CompositionId> out/video.mp4
```
- Use a short `--frames` range of the real composition for the loop (e.g. `--frames=0-299`),
  then confirm on the full composition.
- `--log=verbose` lists the slowest frames. The first frames of each tab are slower
  (warm-up), so look at the whole distribution.
- `npx remotion benchmark` compares settings (notably `--concurrency`) on the user's
  machine. Use it to pick concurrency instead of guessing.

## Bottlenecks, in the order to try

1. **Concurrency.** Too low leaves cores idle; too high thrashes memory and the GPU.
   Benchmark a few values (`--concurrency=1,2,4,50%`) and keep the fastest.
2. **Frame image format.** `--image-format=jpeg` is faster than PNG but cannot keep
   transparency and is lossy → it changes pixels (intended change; judge with PSNR,
   e.g. `--threshold 40`, and `--jpeg-quality`). Recent versions may use shared-memory
   capture, where this flag is ignored.
3. **Encoder.** `--x264-preset` (default `medium`) trades speed for file size;
   `--hardware-acceleration=if-possible` uses a hardware encoder where available
   (recent v4 only; cannot be combined with `--crf`). Both change the encoded pixels:
   prove the render with a PNG sequence (`--sequence`) and judge the encoder separately.
4. **Video inside the composition.** Prefer the video component Remotion currently
   recommends for rendering (check the docs for your version); older `<OffthreadVideo>` /
   HTML5 video paths are slower. Tune `--offthreadvideo-cache-size-in-bytes` /
   `--offthreadvideo-video-threads` only if you still use them.
5. **GPU in headless Chrome.** WebGL (Three.js, Skia), 2D canvas and heavy CSS
   (`filter: blur()`, `box-shadow`, `drop-shadow`, big gradients) are slow on software
   rendering. Try `--gl=angle` (or `vulkan` / `angle-egl` on Linux) and, on Linux,
   `--chrome-mode=chrome-for-testing` for GPU drivers. Verify with a quick test
   composition that prints the WebGL renderer string; "SwiftShader" means CPU.
6. **Expensive JS per frame.** Wrap heavy computation in `useMemo` / `useCallback`, move
   static work out of the component body, precompute data once, cache fetched data
   (`delayRender` waiting on network every frame is a classic slowdown).
7. **Pre-rendered effects.** Replace blur/shadow/glow that do not animate with images.
8. **Resolution.** `--scale` for drafts; keep the final at full size.
9. **Chunks and re-renders.** Split long videos into compositions or frame ranges,
   render in parallel only if the machine has headroom, and re-render only the ranges
   whose inputs changed. Join with the ffmpeg concat demuxer and `-c copy`
   (see `ffmpeg.md`).

## Determinism and proof

- Animation must come from `useCurrentFrame()` / `interpolate()`, never from
  `Date.now()`, `performance.now()` or CSS animations/transitions.
- Use Remotion's seeded `random(seed)` instead of `Math.random()`.
- Wait for fonts and images (`delayRender` / `continueRender`, or the font loaders)
  before frames are captured, or the first frames will differ between runs.
- For pixel proof, render the same range as a PNG sequence in both variants:
  `npx remotion render <Id> out/seq --sequence --frames=0-299 --image-format=png`
  then `amo compare 'out/seq_a/*.png' 'out/seq_b/*.png'`.

## Usually not worth it

Micro-optimizing React renders that are not in the per-frame hot path; changing codec to
VP8/VP9 for speed (they encode slowly).
