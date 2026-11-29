# Adapter · Canvas and frame-by-frame scripts

Covers node-canvas (`canvas`), `@napi-rs/canvas`, `skia-canvas`, browser 2D canvas, and
Python scripts that draw frames with Pillow, OpenCV, Cairo, NumPy, pygame or moderngl.

## Measure

Print `AMO_FRAME <ms>` per frame (draw + export) and `AMO_STAGE draw|export|encode <ms>`
totals. `examples/tiny-engine/render.py` shows the pattern.

## Bottlenecks, in the order to try

1. **Image encode per frame.** Writing PNG (or JPEG) for every frame and decoding it again
   in ffmpeg is often the biggest cost. Export raw pixels and pipe them:
   - node-canvas: `canvas.toBuffer('raw')` → BGRA on little-endian →
     `ffmpeg -f rawvideo -pix_fmt bgra -s WxH -r FPS -i -`.
   - any 2D context: `ctx.getImageData(0,0,W,H).data` → RGBA (`-pix_fmt rgba`).
   - Pillow: `img.tobytes()` (mode RGB → `rgb24`, RGBA → `rgba`); NumPy: `arr.tobytes()`.
   Check your library's docs for its raw format and channel order.
2. **Redrawing static layers.** Draw backgrounds, frames, logos and static text once
   to an offscreen canvas / cached image and composite it each frame.
3. **Objects re-created per frame.** Gradients, patterns, `Path2D`, fonts, text
   measurements, parsed SVGs: create once, reuse.
4. **Expensive effects.** `shadowBlur`, `filter`, large alpha blends. Pre-render glows
   and shadows to images when they do not animate.
5. **Python loops over pixels.** Vectorize with NumPy, or draw with Pillow/Cairo primitives;
   per-pixel Python loops are 10–100× slower.
6. **Parallel frame ranges.** `worker_threads` (Node) or `multiprocessing.Pool` (Python)
   over chunks of frames when frames are pure functions of their index. Encode each
   chunk, then concat with `-c copy` (see `ffmpeg.md`).
7. **Disk.** Write intermediates to a local SSD or RAM disk, never to a synced cloud
   folder (OneDrive/Dropbox/Drive sync slows every write).

## Determinism and proof

- Frame content from the frame index only; seed every RNG
  (`random.seed(n)`, a seeded PRNG in JS).
- Font rendering and antialiasing are stable on the same machine and library version;
  upgrading the canvas library can change pixels by a few values → compare with PSNR.
- `amo compare` on decoded frames: same encoder settings in both variants, or compare
  lossless outputs.
