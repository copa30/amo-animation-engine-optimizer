# Adapter · FFmpeg (encoding, assembly and pure-ffmpeg pipelines)

Almost every pipeline ends here, and many "dark channel" tools (image slideshows,
Ken Burns, subtitles over stock footage, Manim/Python outputs) are mostly ffmpeg.

## Measure

- `ffmpeg -benchmark ...` prints utime/rtime at the end; `-progress pipe:1` gives speed.
- In `amo bench`, time the whole script; add `AMO_STAGE encode <ms>` around each ffmpeg call
  to see which step dominates.

## Bottlenecks, in the order to try

1. **Encoding more than once.** Each intermediate re-encode costs time *and* quality.
   Keep intermediates lossless (`-c:v ffv1`, `-qp 0`, PNG) or stream-copy (`-c copy`), and
   encode the delivery file once at the end.
2. **Many passes instead of one graph.** Overlays, scaling, text and fades applied in
   separate ffmpeg runs → combine in one `-filter_complex`.
3. **Image input decode.** Thousands of PNGs cost decode time; raw frames piped on stdin
   (`-f rawvideo -pix_fmt rgb24 -s WxH -r FPS -i -`) avoid both the PNG encode upstream and
   the decode here.
4. **x264 preset.** `-preset medium` → `faster` / `veryfast` is much faster; keep quality
   with the same `-crf` and check size. Changes encoded pixels → intended change, judge
   with PSNR.
5. **Hardware encoders** (`h264_nvenc`, `hevc_nvenc`, `h264_amf`, `h264_qsv`,
   `h264_videotoolbox`, `h264_vaapi`). Check `amo detect` for what your ffmpeg build has,
   then test that it actually opens on your GPU. Big speed-ups, lower quality per bitrate,
   different pixels → intended change.
6. **Chunks.** Encode chunks in parallel only if the encoder leaves cores idle, then join
   without re-encoding:
   `printf "file '%s'\n" chunk_*.mp4 > list.txt && ffmpeg -f concat -safe 0 -i list.txt -c copy out.mp4`
   Chunks must share codec parameters and start on a keyframe.
7. **Threads.** x264 already uses all cores; some filters are single-threaded
   (`-filter_threads`, `-filter_complex_threads` can help).
8. **Scaling.** Scale once, at the right stage; avoid upscaling then downscaling.

## Proof

Encoder changes always change decoded pixels. Prove the *content* by comparing lossless
versions, and judge the encoder change with `amo compare a.mp4 b.mp4 --threshold 40`
plus file size and a visual check of the diff images.
