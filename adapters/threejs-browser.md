# Adapter · Three.js and other browser-captured engines

Covers Three.js, Babylon, PixiJS, p5, Motion Canvas / Revideo and any engine that draws in a
browser page and is captured with Puppeteer, Playwright, timecut or a custom CDP script.
This is the path where AMO's reference numbers come from (Motor Scientific Cinematic 3D:
209.7 → 108.0 ms/frame on an AMD Radeon 760M integrated GPU, 94/94 frames identical).

## Measure

Print marks from the capture script (Node side):
```js
const t0 = performance.now();
await renderFrame(i);           // tell the page to draw frame i
const t1 = performance.now();
const buf = await capture();    // get the pixels
const t2 = performance.now();
await writeToEncoder(buf);
const t3 = performance.now();
console.log(`AMO_FRAME ${(t3 - t0).toFixed(2)}`);
// accumulate and at the end:
console.log(`AMO_STAGE draw ${draw}`); console.log(`AMO_STAGE capture ${cap}`); console.log(`AMO_STAGE encode ${enc}`);
```
Then `amo bench --label baseline --output out.mp4 -- node render.js`.

## Bottlenecks, in the order to try

1. **Check the GPU is really used.** In headless Chrome log
   `renderer.getContext().getParameter(debugInfo.UNMASKED_RENDERER_WEBGL)` (via
   `WEBGL_debug_renderer_info`). "SwiftShader" or "llvmpipe" = software rendering.
   Try `--use-angle=d3d11` (Windows), `--use-angle=metal` (macOS),
   `--use-angle=vulkan` or `--use-gl=egl` (Linux), plus `--ignore-gpu-blocklist`,
   `--enable-gpu-rasterization`. Re-measure; this alone can dominate everything else.
2. **Capture path.** From slowest to fastest, typically:
   `page.screenshot()` (compositor + PNG encode) → `canvas.toDataURL()` / `toBlob()`
   (needs `preserveDrawingBuffer: true`, still PNG/JPEG encode) →
   `gl.readPixels` / `renderer.readRenderTargetPixels` into a raw RGBA buffer sent to Node
   and piped to `ffmpeg -f rawvideo -pix_fmt rgba` →
   CDP `HeadlessExperimental.beginFrame` (frame-controlled capture in chrome-headless-shell) →
   WebCodecs `VideoEncoder` inside the page. Move one step at a time and prove pixels.
   Watch the flip: `readPixels` returns rows bottom-up (`-vf vflip` or flip in JS).
3. **Transfer cost.** Base64 over CDP is slow for big frames. Prefer binary
   transfer (exposeFunction with ArrayBuffer, a local WebSocket, or encoding in-page).
4. **Clock.** Drive time from the frame index (`t = frame / fps`), never from
   `requestAnimationFrame` timestamps, `performance.now()` or `Date.now()`. Disable any
   real-time loop during capture; render exactly once per captured frame.
5. **State that leaks between frames.** Camera smoothing (`lerp` toward a target),
   particle integrators, physics, `Math.random()`: they make frame N depend on frames
   0…N-1. Make them pure functions of N (closed-form or seeded re-simulation from a
   checkpoint). This is what unlocks parallel chunks and incremental re-renders.
6. **Draw calls and overdraw.** Read `renderer.info.render.calls` / `triangles`.
   InstancedMesh for repeated objects, merge static geometry, fewer lights with shadows,
   smaller shadow maps, `shadowMap.autoUpdate = false` when static, frustum culling on.
7. **Supersampling and pixel ratio.** Fix `setPixelRatio` explicitly; supersampling 1.5×
   costs ~2.25× pixels. Keep it only where the look needs it.
8. **Shader/material churn.** Changing `toneMapping`, fog or defines forces recompiles
   (`material.needsUpdate`). Set them once before frame 0.
9. **Parallel chunks.** With pure frames, run K pages or browsers on frame ranges, encode
   each chunk, join with concat `-c copy`. On an integrated GPU one process may already
   saturate it: measure K = 1, 2, 3.
10. **Re-render only what changed.** Hash each chunk's inputs (scene params, assets, code
    version); skip chunks whose hash and output already exist.

## Determinism and proof

- Wait for `document.fonts.ready`, texture/model loaders and shader compilation
  (`renderer.compile(scene, camera)`) before frame 0.
- Seed every RNG. Avoid `Math.random()` in the render path.
- Proof test that catches hidden state: render frames in **shuffled order** and compare
  with the in-order render. Anything not IDENTICAL depends on history.
- GPU drivers can differ by 1 LSB across runs on some setups; if a second identical
  render is not bit-identical, use `--threshold 50` and report it.

## Usually not worth it

Rewriting to WebGPU before fixing capture and clock; micro-tuning shaders while the
capture path is still screenshots.
