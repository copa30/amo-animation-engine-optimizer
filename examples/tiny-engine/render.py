#!/usr/bin/env python3
"""A tiny animation engine used to test AMO end to end (stdlib + ffmpeg only).

  python render.py --mode slow   # writes one PPM file per frame, redraws everything, encodes at the end
  python render.py --mode fast   # caches the static background, pipes raw frames into ffmpeg

Both modes draw exactly the same pixels, so `amo.py compare` should say IDENTICAL.
It prints AMO_FRAME <ms> (draw time of each frame) and AMO_STAGE <name> <ms> lines that `amo.py bench` reads.
"""
import argparse, math, os, shutil, subprocess, sys, time

W, H, FPS = 480, 270, 30


def background():
    """Sky gradient with a soft vignette, computed per pixel (deliberately expensive)."""
    out = bytearray(W * H * 3)
    cx, cy, rmax = W / 2, H / 2, math.hypot(W / 2, H / 2)
    o = 0
    for y in range(H):
        t = y / (H - 1)
        r0, g0, b0 = 255 * (1 - t) + 20 * t, 196 * (1 - t) + 40 * t, 110 * (1 - t) + 90 * t
        for x in range(W):
            v = 1.0 - 0.35 * (math.hypot(x - cx, y - cy) / rmax) ** 2
            out[o] = int(r0 * v); out[o + 1] = int(g0 * v); out[o + 2] = int(b0 * v)
            o += 3
    return out


def draw(frame_index, bg):
    """Pure function of the frame index (deterministic)."""
    img = bytearray(bg)
    t = frame_index / FPS
    cx = int(W / 2 + math.sin(t * 1.3) * 110)
    cy = int(H / 2 + math.cos(t * 0.9) * 50)
    r = 18
    for y in range(max(0, cy - r), min(H, cy + r)):
        dx = int(math.sqrt(max(0, r * r - (y - cy) ** 2)))
        x0, x1 = max(0, cx - dx), min(W, cx + dx)
        if x1 > x0:
            o = (y * W + x0) * 3
            img[o:o + (x1 - x0) * 3] = bytes((255, 214, 120)) * (x1 - x0)
    bar = int((frame_index % 60) / 59 * (W - 20))
    o = ((H - 12) * W + 10) * 3
    img[o:o + bar * 3] = bytes((60, 220, 200)) * bar
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["slow", "fast"], default="slow")
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--out", default="out.mp4")
    a = ap.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found")
    enc = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "1"]
    t_draw = t_io = 0.0
    if a.mode == "slow":
        tmp = "frames_tmp"
        os.makedirs(tmp, exist_ok=True)
        for i in range(a.frames):
            t0 = time.perf_counter()
            img = draw(i, background())           # redraws the static background every frame
            t1 = time.perf_counter()
            with open(os.path.join(tmp, "f_%05d.ppm" % i), "wb") as f:
                f.write(b"P6 %d %d 255\n" % (W, H))
                f.write(img)
            t2 = time.perf_counter()
            t_draw += t1 - t0
            t_io += t2 - t1
            print("AMO_FRAME %.3f" % ((t1 - t0) * 1000), flush=True)  # same span in both modes: drawing
        t0 = time.perf_counter()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i",
                        os.path.join(tmp, "f_%05d.ppm")] + enc + [a.out], check=True)
        t_enc = time.perf_counter() - t0
        shutil.rmtree(tmp)
    else:
        bg = background()                          # static layer computed once
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-"] + enc + [a.out],
                             stdin=subprocess.PIPE)
        t_enc = 0.0
        for i in range(a.frames):
            t0 = time.perf_counter()
            img = draw(i, bg)
            t1 = time.perf_counter()
            p.stdin.write(img)
            t2 = time.perf_counter()
            t_draw += t1 - t0
            t_io += t2 - t1
            print("AMO_FRAME %.3f" % ((t1 - t0) * 1000), flush=True)  # same span in both modes: drawing
        p.stdin.close()
        t0 = time.perf_counter()
        p.wait()
        t_enc = time.perf_counter() - t0
    print("AMO_STAGE draw %.1f" % (t_draw * 1000))
    print("AMO_STAGE write %.1f" % (t_io * 1000))
    print("AMO_STAGE encode %.1f" % (t_enc * 1000))


if __name__ == "__main__":
    main()
