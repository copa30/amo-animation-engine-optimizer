#!/usr/bin/env python3
"""AMO token saver: answer "is the video right?" with a few lines of text instead of images and logs.

  run    -- <command>          run a render; the full log goes to a file, only the essentials are printed
  check  VIDEO                 size, fps, duration, black/frozen/silent spans, loudness (no image needed)
  lock   VIDEO [--name N]      keep a copy as the reference
  diff   VIDEO [--expect 3-5]  when and where the picture changed compared to the reference
  sheet  VIDEO [...]           one contact sheet that fits a token budget
  cost   IMAGE...              image tokens of files you are about to open
  usage                        real tokens of a Claude Code session, read from its local log

Python 3.8+ standard library and ffmpeg/ffprobe only. Files go to .amo/tokens/ in the current folder.
"""
import argparse, base64, datetime, glob, hashlib, json, math, os, re, shutil, struct, subprocess, sys, tempfile, time

ROOT = os.path.join(".amo", "tokens")
# Image cost on the 5.6 models: 28x28 px patches, long edge <= 2576 px, at most 4784 tokens.
# https://platform.claude.com/docs/en/build-with-claude/vision
PATCH, MAX_EDGE, MAX_TOKENS = 28, 2576, 4784
# USD per million tokens (input, 5m write, 1h write, cache read, output), checked 2026-12-22.
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {}
for _names, _p in (("fable-5-2 mythos-5-2", (8, 10, 16, .20, 40)), ("fable-5-1 mythos-5-1", (10, 12.5, 20, .25, 50)),
                   ("fable-5 mythos-5", (10, 12.5, 20, 1, 50)), ("opus-5-6 opus-5-5", (4, 5, 8, .20, 20)),
                   ("opus-5 opus-4-8 opus-4-7 opus-4-6 opus-4-5", (5, 6.25, 10, .50, 25)),
                   ("sonnet-5-6 sonnet-5-5", (2, 2.5, 4, .10, 10)), ("sonnet-5", (2, 2.5, 4, .20, 10)),
                   ("sonnet-4-6 sonnet-4-5", (3, 3.75, 6, .30, 15)), ("haiku-5-5", (.10, .125, .20, .01, .50)),
                   ("haiku-4-5", (1, 1.25, 2, .10, 5))):
    PRICES.update(("claude-" + _n, _p) for _n in _names.split())


def price(model, v):
    """US$ for one request, or None when the model is not in the table (checked 2026-12-22)."""
    name = re.sub(r"(-\d{8})?(\[\w+\])?$", "", model)
    p = PRICES.get(name)
    if not p:
        return None
    if name == "claude-haiku-5-5" and sum(v[:4]) > 100000:  # long prompts cost 5x on this model
        p = [x * 5 for x in p]
    return sum(x * y for x, y in zip(v, p)) / 1e6


# ------------------------------------------------------------------ helpers
def die(msg, code=2):
    print("amo-tokens: " + msg, file=sys.stderr)
    sys.exit(code)


def out_path(*parts):
    p = os.path.join(ROOT, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    ign = os.path.join(ROOT, ".gitignore")             # reference videos and logs must not reach a commit
    if not os.path.exists(ign):
        with open(ign, "w", encoding="utf-8") as f:
            f.write("*\n")
    return p


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def name_ok(s):
    if not re.fullmatch(r"[A-Za-z0-9_\-][A-Za-z0-9_.\-]*", s):
        die("names may only use letters, digits, '_', '.', '-': %r" % s)
    return s


def image_tokens(w, h):
    """Tokens of one image after the API's own downscaling."""
    s = min(1.0, MAX_EDGE / max(w, h))
    w2, h2 = w * s, h * s
    t = math.ceil(w2 / PATCH) * math.ceil(h2 / PATCH)
    return min(t, MAX_TOKENS)


def text_tokens(chars):
    return int(round(chars / 3.0))   # rough: the current tokenizer is near 3 characters per token


def n_(x):
    return format(int(round(x)), ",")


def probe(path):
    if not os.path.isfile(path):
        die("not found: " + path)
    for t in ("ffmpeg", "ffprobe"):
        if not shutil.which(t):
            die(t + " not found in PATH (https://ffmpeg.org)")
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,width,height,avg_frame_rate,nb_frames,pix_fmt:format=duration,size",
                        "-of", "json", path], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
        v = [s for s in d["streams"] if s.get("codec_type") == "video"][0]
        a, b = (v.get("avg_frame_rate") or "0/1").split("/")
        fps = float(a) / float(b)
        dur = float(d["format"]["duration"])
    except (ValueError, KeyError, IndexError, ZeroDivisionError):
        die("not a readable video: %s %s" % (path, r.stderr.strip()[-300:]), 1)
    if fps <= 0:
        die("could not read the frame rate of " + path, 1)
    n = int(v["nb_frames"]) if str(v.get("nb_frames", "")).isdigit() else 0
    return {"w": v["width"], "h": v["height"], "fps": fps, "dur": dur, "frames": n or int(round(dur * fps)),
            "vcodec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"), "size": int(d["format"].get("size", 0)),
            "audio": next((s.get("codec_name") for s in d["streams"] if s.get("codec_type") == "audio"), None)}


_PASS = None
def passthrough():
    global _PASS
    if _PASS is None:
        h = subprocess.run(["ffmpeg", "-hide_banner", "-h", "long"], capture_output=True, text=True, errors="replace").stdout
        _PASS = ["-fps_mode", "passthrough"] if "fps_mode" in h else ["-vsync", "0"]
    return _PASS


def parse_ranges(text):
    out = []
    for part in (text or "").split(","):
        if not part.strip():
            continue
        m = re.fullmatch(r"\s*([\d.]+)\s*-\s*([\d.]+)\s*", part)
        if not m or float(m.group(2)) < float(m.group(1)):
            die("ranges look like 12-15.5,30-31 (seconds): %r" % part)
        out.append((float(m.group(1)), float(m.group(2))))
    return out


# ------------------------------------------------------------------ run
ERR = re.compile(r"error|exception|traceback|failed|cannot |can't |not found|undefined|enoent|fatal|panic|invalid", re.I)
NOT_ERR = re.compile(r"\b(0|no) (errors?|failed)\b|error[- ]?rate", re.I)


def cmd_run(a):
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        die("usage: run -- <render command>")
    exe = shutil.which(cmd[0])          # finds npx.cmd / npm.cmd on Windows
    if not exe:
        die("command not found: " + cmd[0])
    log = out_path("logs", time.strftime("%Y%m%d-%H%M%S") + ".log")
    t0 = time.time()
    with open(log, "wb") as f:
        code = subprocess.call([exe] + cmd[1:], stdout=f, stderr=subprocess.STDOUT)
    raw = open(log, "rb").read().decode("utf-8", "replace")
    lines = [re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", x).rstrip() for x in re.split(r"[\r\n]+", raw)]
    lines = [x for x in lines if x.strip() and not re.match(r"\s+(lib(av|sw|post)\w+\s+\d|configuration:)", x)]
    show, seen = [], set()

    def add(x):
        key = re.sub(r"\d+", "#", x)
        if key not in seen:
            seen.add(key)
            show.append("  " + x[:220])
    if code:
        for x in [x for x in lines if ERR.search(x) and not NOT_ERR.search(x)][:8]:
            add(x)
        for x in lines[-a.tail:]:
            add(x)
    else:
        for x in lines[-2:]:
            add(x)
    print("%s exit=%d %.1fs log=%s (%s lines, ~%s tokens kept out)" % (
        "OK" if not code else "FAILED", code, time.time() - t0, log, n_(len(lines)),
        n_(max(0, text_tokens(len(raw) - sum(map(len, show)))))))
    if show:
        print("\n".join(show))
    sys.exit(min(code, 255) if code > 0 else (1 if code else 0))


# ------------------------------------------------------------------ check
def cmd_check(a):
    p = probe(a.video)
    bad = []
    print("%s: %dx%d %.3gfps %.2fs %d frames %s/%s audio=%s %.1fMB" % (
        os.path.basename(a.video), p["w"], p["h"], p["fps"], p["dur"], p["frames"], p["vcodec"], p["pix_fmt"],
        p["audio"] or "none", p["size"] / 1e6))
    if a.size and a.size.lower() != "%dx%d" % (p["w"], p["h"]):
        bad.append("size is %dx%d, expected %s" % (p["w"], p["h"], a.size))
    if a.fps and abs(a.fps - p["fps"]) > 0.01:
        bad.append("fps is %.3f, expected %g" % (p["fps"], a.fps))
    if a.dur and abs(a.dur - p["dur"]) > a.dur_tol:
        bad.append("duration is %.2fs, expected %g" % (p["dur"], a.dur))
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", a.video, "-map", "0:v:0",
           "-vf", "scale=320:-2,blackdetect=d=0.2:pix_th=0.06,freezedetect=n=-60dB:d=%g" % a.freeze]
    if p["audio"]:
        cmd += ["-map", "0:a:0", "-af", "silencedetect=n=-50dB:d=%g,ebur128=peak=true:framelog=verbose" % a.silence]
    r = subprocess.run(cmd + ["-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    e = r.stderr
    if r.returncode:
        bad.append("decode error: " + e.strip().splitlines()[-1][:200])

    def spans(label, starts, ends, is_bad):
        ends = ends + [p["dur"]] * (len(starts) - len(ends))
        if starts:
            s = ", ".join("%.2f-%.2f" % (max(0, x), y) for x, y in list(zip(starts, ends))[:8])
            more = " (+%d more)" % (len(starts) - 8) if len(starts) > 8 else ""
            (bad.append if is_bad else notes.append)("%s: %ss%s" % (label, s, more))
    f = lambda rx: [float(x) for x in re.findall(rx, e)]
    notes = []
    spans("black", f(r"black_start:([\d.]+)"), f(r"black_end:([\d.]+)"), True)
    spans("frozen picture", f(r"freeze_start: ([\d.]+)"), f(r"freeze_end: ([\d.]+)"), False)
    if p["audio"]:
        spans("silence", f(r"silence_start: (-?[\d.]+)"), f(r"silence_end: ([\d.]+)"), False)
        i, pk = re.findall(r"I:\s+(-?[\d.]+|-inf|nan) LUFS", e), re.findall(r"Peak:\s+(-?[\d.]+|-inf|nan) dBFS", e)
        if i:
            print("loudness: %s LUFS, peak %s dBFS" % (i[-1], pk[-1] if pk else "?"))
        if pk and pk[-1] not in ("-inf", "nan") and float(pk[-1]) > -0.1:
            bad.append("audio peak at %s dBFS (clipping risk)" % pk[-1])
    for x in bad:
        print("PROBLEM " + x)
    for x in notes:
        print("note    " + x)
    print("verdict: " + ("%d problem(s)" % len(bad) if bad else "OK (technical checks only; text, layout and look are not judged)"))
    sys.exit(1 if bad else 0)


# ------------------------------------------------------------------ lock / diff
def ref_file(name):
    c = glob.glob(os.path.join(glob.escape(os.path.join(ROOT, "ref")), glob.escape(name) + ".*"))
    return c[0] if c else None


def cmd_lock(a):
    p = probe(a.video)
    name = name_ok(a.name)
    old = ref_file(name)
    if old:
        os.remove(old)
    dst = out_path("ref", name + (os.path.splitext(a.video)[1] or ".mp4"))
    shutil.copyfile(a.video, dst)
    print("locked %s as '%s' (%.2fs, %d frames)" % (a.video, name, p["dur"], p["frames"]))


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.digest()


def audio_md5(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0", "-f", "md5", "-"],
                       capture_output=True, text=True, errors="replace")
    return r.stdout.strip()


def block_diff(a, b, w, h, skip_a=0, skip_b=0, limit=10):
    """Compare frame by frame at 1/8 size. Averaging 8x8 blocks removes encoder noise but keeps small
    local changes. Returns (count, {frame: (x0, y0, x1, y1, max)}) in full-size pixels."""
    bw, bh = max(2, w // 8), max(2, h // 8)
    f = "trim=start_frame=%d,settb=1/30,setpts=N,scale=%d:%d:flags=area,format=gbrp"
    flt = "[0:v:0]" + f % (skip_a, bw, bh) + "[a];[1:v:0]" + f % (skip_b, bw, bh) + \
          "[b];[a][b]blend=all_mode=difference:shortest=1,format=rgb24"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", a, "-i", b, "-filter_complex", flt] +
                         passthrough() + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    size, row, changed, n = bw * bh * 3, bw * 3, {}, 0
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        m = max(buf)
        if m > limit:
            rows = [y for y in range(bh) if max(buf[y * row:(y + 1) * row]) > limit]
            band = buf[rows[0] * row:(rows[-1] + 1) * row]
            cols = [x for x in range(bw) if max(max(band[x * 3 + c::row]) for c in (0, 1, 2)) > limit]
            sx, sy = w / bw, h / bh
            changed[n] = (int(cols[0] * sx), int(rows[0] * sy), min(w, math.ceil((cols[-1] + 1) * sx)),
                          min(h, math.ceil((rows[-1] + 1) * sy)), m)
        n += 1
    p.stdout.close()
    if p.wait() or not n:
        die("ffmpeg could not compare the videos", 1)
    return n, changed


def to_ranges(changed, fps, gap=0.5):
    out = []
    for i in sorted(changed):
        x0, y0, x1, y1, m = changed[i]
        if out and i - out[-1]["last"] <= gap * fps:
            r = out[-1]
            b = r["box"]
            r.update(last=i, box=[min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)], max=max(r["max"], m))
        else:
            out.append({"first": i, "last": i, "box": [x0, y0, x1, y1], "max": m})
    for r in out:
        r["t0"], r["t1"] = r["first"] / fps, (r["last"] + 1) / fps
    return out


def cmd_diff(a):
    ref = ref_file(name_ok(a.ref))
    if not ref:
        die("no reference '%s'. Lock a good render first: lock VIDEO --name %s" % (a.ref, a.ref))
    pa, pb = probe(ref), probe(a.video)
    expect = parse_ranges(a.expect)
    if (pa["w"], pa["h"]) != (pb["w"], pb["h"]) or abs(pa["fps"] - pb["fps"]) > 0.01:
        print("MISMATCH reference is %dx%d %.3gfps, this is %dx%d %.3gfps. Render at the same settings to compare." % (
            pa["w"], pa["h"], pa["fps"], pb["w"], pb["h"], pb["fps"]))
        sys.exit(1)
    fps, shift, ranges = pb["fps"], 0, []
    if file_sha(ref) == file_sha(a.video):
        print("IDENTICAL file")
    else:
        n, ch = block_diff(ref, a.video, pa["w"], pa["h"], limit=a.limit)
        shift = pb["frames"] - pa["frames"]
        if shift:
            first = min(ch) if ch else n
            sa, sb = max(0, -shift), max(0, shift)
            nt, tail = block_diff(ref, a.video, pa["w"], pa["h"], sa, sb, a.limit)
            # frame k of the tail pass is frame k + sb of the new video
            last = (max(tail) + sb) if tail else first + abs(shift) - 1
            last = min(max(last, first + max(shift, 1) - 1), pb["frames"] - 1)
            first = min(first, last)
            ranges = [{"first": first, "last": last, "box": [0, 0, pa["w"], pa["h"]], "max": 255,
                       "t0": first / fps, "t1": (last + 1) / fps}]
            same_tail = pb["frames"] - 1 - last
            print("LENGTH %+.2fs (%d -> %d frames). %s" % (shift / fps, pa["frames"], pb["frames"],
                  "Everything after %.2fs matches the reference, only moved." % ((last + 1) / fps) if same_tail > 0
                  else "The change reaches the end of the video."))
        else:
            ranges = to_ranges(ch, fps)
        if ranges:
            tot = sum(r["last"] - r["first"] + 1 for r in ranges)
            print("CHANGED %d range(s), %.2fs of %.2fs" % (len(ranges), tot / fps, pb["dur"]))
        else:
            print("NO VISIBLE CHANGE in %d frames (every 8 px block within %d/255)" % (n, a.limit))
    if pa["audio"] or pb["audio"]:
        print("audio: " + ("same" if audio_md5(ref) == audio_md5(a.video) else "changed"))
    bad = []
    for k, r in enumerate(ranges):
        ok = any(r["t0"] >= e0 - a.slack and r["t1"] <= e1 + a.slack for e0, e1 in expect)
        r["expected"] = ok
        if expect and not ok:
            bad.append(r)
        if k < a.max:
            b = r["box"]
            full = (b[2] - b[0]) * (b[3] - b[1]) > .8 * pb["w"] * pb["h"]
            print("  %.2f-%.2fs %s strength %d%s" % (r["t0"], r["t1"], "whole frame" if full else "box x%d-%d y%d-%d" % (b[0], b[2], b[1], b[3]), r["max"],
                  "" if not expect else "  expected" if ok else "  UNEXPECTED"))
    if len(ranges) > a.max:
        print("  ... %d more" % (len(ranges) - a.max))
    for e0, e1 in expect:
        if not any(r["t1"] > e0 and r["t0"] < e1 for r in ranges):
            print("  %g-%gs expected to change, but it did not" % (e0, e1))
            bad.append(None)
    save_json(out_path("last_diff.json"), {"ref": ref, "video": os.path.abspath(a.video), "ranges": ranges, "shift": shift})
    if expect:
        print("verdict: " + ("NOT as planned" if bad else "only the planned ranges changed"))
    sys.exit(1 if bad else 0)


# ------------------------------------------------------------------ sheet / cost
def layout(n, w, h, budget):
    """Columns and cell size that give the biggest cells inside the token budget."""
    best = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        cw = min(w, MAX_EDGE // cols)
        while cw >= 40:
            ch = max(2, int(round(cw * h / w / 2)) * 2)
            if rows * ch <= MAX_EDGE and image_tokens(cols * cw, rows * ch) <= budget:
                break
            cw -= 2
        cw -= cw % 2
        if cw >= 40 and (best is None or cw > best[2]):
            best = (cols, rows, cw, ch)
    if not best:
        die("%d frames do not fit %d tokens; use fewer frames or a bigger --budget" % (n, budget))
    return best


def scene_times(path, dur):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", path, "-map", "0:v:0", "-vf",
                        "scale=160:-2,select='gt(scene,0.12)',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    cuts = [0.0] + [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)] + [dur]
    return [(x + y) / 2 for x, y in zip(cuts, cuts[1:]) if y - x > 0.15]


def cmd_sheet(a):
    p = probe(a.video)
    crop = None
    if a.crop:
        m = re.fullmatch(r"(\d+),(\d+),(\d+),(\d+)", a.crop)
        if not m:
            die("--crop is x,y,width,height in pixels")
        x, y, w, h = map(int, m.groups())
        x, y = min(x, p["w"] - 2), min(y, p["h"] - 2)
        crop = (x, y, max(2, min(w, p["w"] - x)), max(2, min(h, p["h"] - y)))
    items, extra = [], 0                               # (video, time, crop, tag)
    if a.changed:
        d = load_json(os.path.join(ROOT, "last_diff.json"))
        if not d or not d["ranges"]:
            die("no changed range on record; run diff first")
        if os.path.abspath(a.video) != d["video"]:
            die("the last diff was about %s" % d["video"])
        rs = d["ranges"][: a.max]
        extra = len(d["ranges"]) - len(rs)
        for r in rs:
            t, (x0, y0, x1, y1) = (r["t0"] + r["t1"]) / 2, r["box"]
            c = crop
            if not c and (x1 - x0) * (y1 - y0) < .6 * p["w"] * p["h"]:   # margin so the change has context
                mx, my = max(40, (x1 - x0) // 6), max(40, (y1 - y0) // 6)
                x0, y0, x1, y1 = max(0, x0 - mx), max(0, y0 - my), min(p["w"], x1 + mx), min(p["h"], y1 + my)
                c = (x0, y0, x1 - x0, y1 - y0)
            if a.before:
                items.append((d["ref"], t, c, "before"))
            items.append((a.video, t, c, "after" if a.before else ""))
    else:
        if a.at:
            try:
                ts = [float(x) for x in a.at.split(",")]
            except ValueError:
                die("--at takes seconds: 1.5,8,20")
        elif a.scenes:
            ts = scene_times(a.video, p["dur"])
            if len(ts) < 2:
                print("no hard cuts found; using evenly spaced frames")
        if not a.at and not (a.scenes and len(ts) > 1):
            k = a.count
            lo, hi = parse_ranges(a.range)[0] if a.range else (0, p["dur"])
            ts = [lo + (hi - lo) * (i + .5) / k for i in range(k)]
        if len(ts) > a.max:
            extra = len(ts) - a.max
            ts = [ts[int((i + .5) * len(ts) / a.max)] for i in range(a.max)]
        items = [(a.video, t, crop, "") for t in ts]
    cw0 = max((c[2] if c else p["w"]) for _, _, c, _ in items)
    ch0 = max((c[3] if c else p["h"]) for _, _, c, _ in items)
    cols, rows, cw, ch = layout(len(items), cw0, ch0, a.budget)
    out = a.out or out_path("sheets", "%s_%s.jpg" % (os.path.splitext(os.path.basename(a.video))[0], "%d" % (time.time() * 1000 % 1e8)))
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    where = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (v, t, c, tag) in enumerate(items):
            idx = min(max(0, int(t * p["fps"] + 1e-6)), p["frames"] - 1)
            vf = ("crop=%d:%d:%d:%d," % (c[2], c[3], c[0], c[1]) if c else "") + \
                 "scale=%d:%d:force_original_aspect_ratio=decrease:flags=lanczos,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=0x303030,setsar=1" % (cw, ch, cw, ch)
            png = os.path.join(tmp, "%03d.png" % i)
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", "%.4f" % max(0, (idx - .5) / p["fps"]), "-i", v,
                            "-frames:v", "1", "-vf", vf, png], check=False)
            if not os.path.exists(png):
                die("could not read the frame at %.2fs" % t, 1)
            where.append("%d,%d=%.2fs%s" % (i // cols + 1, i % cols + 1, idx / p["fps"], " " + tag if tag else ""))
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-framerate", "1", "-i", os.path.join(tmp, "%03d.png"),
                            "-vf", "tile=%dx%d:color=0x303030" % (cols, rows), "-frames:v", "1", "-q:v", "2", out],
                           capture_output=True, text=True, errors="replace")
        if r.returncode:
            die("could not build the sheet: " + r.stderr[-300:], 1)
    tok = image_tokens(cols * cw, rows * ch)
    full = len(items) * image_tokens(p["w"], p["h"])
    print("sheet: %s %dx%d ~%s tokens (the same %d frame(s) at full size: ~%s)" % (out, cols * cw, rows * ch, n_(tok), len(items), n_(full)))
    print("row,col: " + "  ".join(where))
    if extra:
        print("%d more left out (--max)" % extra)
    if cw < .33 * cw0:
        print("cells are at %d%% scale: fine for layout, too small to judge small text (use --at T --crop x,y,w,h)" % round(100 * cw / cw0))


def image_size(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            k = data[i + 1]
            if 0xC0 <= k <= 0xCF and k not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            if k == 0xFF or 0xD0 <= k <= 0xD9 or k == 1:
                i += 1 if k == 0xFF else 2
                continue
            i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return None


def cmd_cost(a):
    tot = 0
    files = [f for g in a.images for f in (sorted(glob.glob(g)) or [g])]
    for f in files:
        try:
            with open(f, "rb") as fh:
                s = image_size(fh.read())
        except OSError:
            die("not found: " + f)
        if not s:
            print("%s: unknown format" % f)
            continue
        t = image_tokens(*s)
        tot += t
        if len(files) <= 10:
            print("%s: %dx%d ~%s tokens" % (f, s[0], s[1], n_(t)))
    print("total: %d image(s) ~%s tokens" % (len(files), n_(tot)))


# ------------------------------------------------------------------ usage
FIELDS = ("input", "write5m", "write1h", "read", "output")


def find_session():
    """Log of the current session, and how it was found. Never guesses from another folder."""
    base = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "projects")
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")     # set by Claude Code for the commands it runs
    if sid:
        hit = glob.glob(os.path.join(glob.escape(base), "*", glob.escape(sid) + ".jsonl"))
        if hit:
            return max(hit, key=os.path.getmtime), "current session"
        die("no log for the current session (%s) under %s; pass --session FILE.jsonl" % (sid, base))
    here = os.path.join(base, re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
    logs = glob.glob(os.path.join(glob.escape(here), "*.jsonl"))
    if not logs:
        die("no Claude Code log for this exact folder under %s; pass --session FILE.jsonl" % base)
    return max(logs, key=os.path.getmtime), "latest session of this folder"


def read_session(path, since):
    files = [path] + glob.glob(os.path.join(glob.escape(os.path.splitext(path)[0]), "**", "*.jsonl"), recursive=True)
    msgs, tools, results = {}, {}, {}
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                    m = d.get("message") or {}
                except (ValueError, AttributeError):
                    continue
                if since and d.get("timestamp") and d["timestamp"] < since:
                    continue
                c = m.get("content") if isinstance(m, dict) else None
                u = m.get("usage") if isinstance(m, dict) else None
                if u and str(m.get("model", "")).startswith("claude"):
                    cc = u.get("cache_creation") or {}
                    w1 = cc.get("ephemeral_1h_input_tokens") or 0
                    v = (u.get("input_tokens") or 0, max(0, (u.get("cache_creation_input_tokens") or 0) - w1), w1,
                         u.get("cache_read_input_tokens") or 0, u.get("output_tokens") or 0)
                    # one response is logged once per content block: keep the largest value, count it once
                    old = msgs.get(m.get("id"))
                    msgs[m.get("id")] = (m["model"], tuple(map(max, old[1], v)) if old else v)
                for b in c if isinstance(c, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        i = b.get("input") or {}
                        what = str(i.get("command") or i.get("file_path") or i.get("pattern") or "")
                        tools[b.get("id")] = (b.get("name"), " ".join(what.split())[:70])
                    elif b.get("type") == "tool_result":
                        chars, imgs = 0, []
                        cont = b.get("content")
                        for x in cont if isinstance(cont, list) else [{"type": "text", "text": cont or ""}]:
                            if x.get("type") == "text":
                                chars += len(x.get("text") or "")
                            elif x.get("type") == "image":
                                try:
                                    s = image_size(base64.b64decode((x.get("source") or {}).get("data") or ""))
                                except ValueError:
                                    s = None
                                imgs.append(image_tokens(*s) if s else 0)
                        results[b.get("tool_use_id")] = (chars, imgs)
    return msgs, tools, results


def cmd_usage(a):
    if a.session:
        path, how = a.session, "given with --session"
        if not os.path.isfile(path):
            die("not found: " + path)
    else:
        path, how = find_session()
    since = None
    if a.since:
        m = re.fullmatch(r"(\d+)(m|h)", a.since)
        if not m:
            die("--since looks like 90m or 2h")
        dt = datetime.timedelta(minutes=int(m.group(1)) * (60 if m.group(2) == "h" else 1))
        since = (datetime.datetime.now(datetime.timezone.utc) - dt).strftime("%Y-%m-%dT%H:%M:%S")
    msgs, tools, results = read_session(path, since)
    if not msgs:
        die("no usage found in " + path, 1)
    by, usd, unknown = {}, 0.0, set()
    for model, v in msgs.values():
        by.setdefault(model, []).append(v)
        c = price(model, v)
        if c is None:
            unknown.add(model)
        else:
            usd += c
    tot = [sum(v[i] for _, v in msgs.values()) for i in range(5)]
    imgs = [t for _, im in results.values() for t in im]
    res = {"requests": len(msgs), **dict(zip(FIELDS, tot)), "images": len(imgs), "image_tokens": sum(imgs),
           "usd_api_equivalent": round(usd, 4), "unpriced": sorted(unknown),
           "session": os.path.splitext(os.path.basename(path))[0]}
    print("session %s (%s): %d requests, models: %s" % (os.path.basename(path)[:8], how, len(msgs), ", ".join(sorted(by))))
    print("input %s | cache write %s | cache read %s | output %s" % (n_(tot[0]), n_(tot[1] + tot[2]), n_(tot[3]), n_(tot[4])))
    print("images opened: %d, ~%s tokens on entry" % (len(imgs), n_(sum(imgs))))
    if len(unknown) == len(by):
        print("API-price equivalent: unknown (no price here for %s)" % ", ".join(sorted(unknown)))
    else:
        print("API-price equivalent: US$ %.2f%s" % (
            usd, " (INCOMPLETE: no price here for %s)" % ", ".join(sorted(unknown)) if unknown else ""))
    top = sorted(((text_tokens(c) + sum(im), k) for k, (c, im) in results.items()), reverse=True)[: a.top]
    if top:
        print("largest tool results (~tokens):")
        for t, k in top:
            print("  %8s  %s %s" % ((n_(t),) + tools.get(k, ("?", ""))))
    if a.save:
        save_json(out_path("usage", name_ok(a.save) + ".json"), res)
        print("saved as '%s'" % a.save)
    if a.vs:
        o = load_json(os.path.join(ROOT, "usage", name_ok(a.vs) + ".json"))
        if not o:
            die("nothing saved as '%s'" % a.vs)
        print("against '%s':" % a.vs)
        for k in ("requests", "write5m", "write1h", "read", "output", "image_tokens", "usd_api_equivalent"):
            if o[k] or res[k]:
                pc = " (%+.0f%%)" % ((res[k] - o[k]) / o[k] * 100) if o[k] else ""
                fm = (lambda x: "%.2f" % x) if k.startswith("usd") else n_
                print("  %-18s %s -> %s%s" % (k, fm(o[k]), fm(res[k]), pc))
        if o.get("unpriced") or unknown:
            print("  the US$ line is incomplete; compare the tokens instead")


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(prog="amo_tokens", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="c", required=True)
    s = sp.add_parser("run"); s.add_argument("--tail", type=int, default=8); s.add_argument("cmd", nargs=argparse.REMAINDER); s.set_defaults(f=cmd_run)
    s = sp.add_parser("check"); s.add_argument("video"); s.add_argument("--size", help="1080x1920"); s.add_argument("--fps", type=float)
    s.add_argument("--dur", type=float); s.add_argument("--dur-tol", type=float, default=0.5)
    s.add_argument("--freeze", type=float, default=2.0, help="report a picture frozen this long (s)")
    s.add_argument("--silence", type=float, default=1.0); s.set_defaults(f=cmd_check)
    s = sp.add_parser("lock"); s.add_argument("video"); s.add_argument("--name", default="ok"); s.set_defaults(f=cmd_lock)
    s = sp.add_parser("diff"); s.add_argument("video"); s.add_argument("--ref", default="ok")
    s.add_argument("--expect", help="planned changes in seconds: 12-15.5,30-31"); s.add_argument("--slack", type=float, default=0.15)
    s.add_argument("--limit", type=int, default=10, help="block difference (0-255) that counts as a change")
    s.add_argument("--max", type=int, default=10); s.set_defaults(f=cmd_diff)
    s = sp.add_parser("sheet"); s.add_argument("video"); s.add_argument("--at", help="seconds: 1.5,8,20")
    s.add_argument("--range", help="12-15.5"); s.add_argument("--scenes", action="store_true"); s.add_argument("--changed", action="store_true")
    s.add_argument("--before", action="store_true", help="with --changed: reference beside the new frame")
    s.add_argument("--count", type=int, default=6); s.add_argument("--crop", help="x,y,width,height"); s.add_argument("--max", type=int, default=12)
    s.add_argument("--budget", type=int, default=1500); s.add_argument("--out"); s.set_defaults(f=cmd_sheet)
    s = sp.add_parser("cost"); s.add_argument("images", nargs="+"); s.set_defaults(f=cmd_cost)
    s = sp.add_parser("usage"); s.add_argument("--session"); s.add_argument("--since", help="90m, 2h"); s.add_argument("--top", type=int, default=5)
    s.add_argument("--save"); s.add_argument("--vs"); s.set_defaults(f=cmd_usage)
    a = ap.parse_args()
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    a.f(a)


if __name__ == "__main__":
    main()
