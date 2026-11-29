#!/usr/bin/env python3
"""AMO - the animation engine optimizer.

Measure a video/animation render pipeline, lock a visual reference,
prove that an optimization kept the pixels, and build a shareable report.

Only the Python standard library and ffmpeg/ffprobe are required.

  python amo.py detect                       # engine + machine -> .amo/machine.json
  python amo.py bench --label baseline --output out.mp4 -- npm run render
  python amo.py ref --label baseline --source out.mp4
  python amo.py compare baseline candidate
  python amo.py log --title "JPEG frames" --run candidate --compare baseline__candidate --status kept
  python amo.py report

Run `python amo.py <command> -h` for details.
"""
import argparse, datetime, glob, hashlib, json, math, os, platform, re, shutil
import statistics, subprocess, sys, time

VERSION = "0.1.0"
AMO_DIR = ".amo"
FRAME_RE = re.compile(r"AMO_FRAME\s+(\d+(?:\.\d+)?)")
STAGE_RE = re.compile(r"AMO_STAGE\s+([A-Za-z0-9_.:\-]+)\s+(\d+(?:\.\d+)?)")


# ---------------------------------------------------------------- helpers
def die(msg, code=2):
    print("amo: " + msg, file=sys.stderr)
    sys.exit(code)


def amo_path(*parts):
    p = os.path.join(AMO_DIR, *parts)
    os.makedirs(os.path.dirname(p) if os.path.splitext(p)[1] else p, exist_ok=True)
    return p


def save_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    return path


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def run(cmd, timeout=60):
    """Run a short helper command; return stdout ('' on any failure)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           shell=isinstance(cmd, str))
        return (r.stdout or "") + ("" if r.returncode == 0 else "")
    except (OSError, subprocess.SubprocessError):
        return ""


def need_ffmpeg():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die(tool + " not found in PATH. Install ffmpeg first (https://ffmpeg.org).")


def pct(a, b):
    return None if not a else (b - a) / a * 100.0


def percentile(values, q):
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return v[lo] if lo == hi else v[lo] + (v[hi] - v[lo]) * (k - lo)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def safe_label(s):
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", s or ""):
        die("labels may only use letters, digits, '_', '.', '-': %r" % s)
    return s


def is_glob(s):
    return any(c in s for c in "*?[")


def ffmpeg_input(source):
    """ffmpeg input args for a video file or an image-sequence glob."""
    if is_glob(source):
        # `-pattern_type glob` is not available in Windows builds of ffmpeg, so feed the
        # sorted file list through the concat demuxer (one image = one frame).
        files = sorted(glob.glob(source))
        if not files:
            die("no files match " + source)
        os.makedirs(AMO_DIR, exist_ok=True)
        key = hashlib.sha1(source.encode("utf-8")).hexdigest()[:10]
        lst = os.path.join(AMO_DIR, "_list_%s.txt" % key)
        with open(lst, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n")
            for p in files:
                f.write("file '%s'\nduration 0.0333333\n" % os.path.abspath(p).replace("\\", "/").replace("'", "'\\''"))
        return ["-f", "concat", "-safe", "0", "-i", lst]
    if not os.path.exists(source):
        die("not found: " + source)
    return ["-i", source]


_PASS = None
def passthrough():
    """Output args that keep every input frame (no drop/dup), across ffmpeg versions."""
    global _PASS
    if _PASS is None:
        h = run(["ffmpeg", "-hide_banner", "-h", "long"], timeout=30)
        _PASS = ["-fps_mode", "passthrough"] if "fps_mode" in h else ["-vsync", "0"]
    return _PASS


# ---------------------------------------------------------------- detect
ENGINE_DEPS = [
    ("remotion", ["remotion", "@remotion/cli", "@remotion/renderer"]),
    ("motion-canvas", ["@motion-canvas/core", "@revideo/core", "@revideo/renderer"]),
    ("threejs", ["three", "@react-three/fiber", "babylonjs", "@babylonjs/core", "pixi.js", "p5"]),
    ("browser-capture", ["puppeteer", "puppeteer-core", "playwright", "playwright-core",
                         "@playwright/test", "timecut", "timesnap"]),
    ("canvas", ["canvas", "@napi-rs/canvas", "skia-canvas", "node-canvas-webgl", "gl"]),
    ("ffmpeg", ["fluent-ffmpeg", "ffmpeg-static", "@ffmpeg/ffmpeg", "ffmpeg-concat", "editly"]),
]
ADAPTER_FOR = {"remotion": "remotion", "motion-canvas": "threejs-browser",
               "threejs": "threejs-browser", "browser-capture": "threejs-browser",
               "canvas": "canvas", "ffmpeg": "ffmpeg", "blender": "blender",
               "python-frames": "canvas", "manim": "ffmpeg"}
SKIP_DIRS = {"node_modules", ".git", AMO_DIR, "dist", "build", "out", ".next", "venv",
             ".venv", "__pycache__", "renders", "output"}
CODE_EXT = (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".py", ".sh", ".bat", ".ps1")


def scan_project(root):
    found, evidence = {}, []

    def hit(engine, why):
        found[engine] = found.get(engine, 0) + 1
        if len(evidence) < 40:
            evidence.append("%s: %s" % (engine, why))

    files = []
    for d, dirs, fs in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".")]
        for f in fs:
            files.append(os.path.join(d, f))
        if len(files) > 20000:
            break
    for p in files:
        name = os.path.basename(p)
        if name == "package.json":
            pkg = load_json(p, {}) or {}
            deps = {}
            for k in ("dependencies", "devDependencies", "peerDependencies"):
                deps.update(pkg.get(k) or {})
            for engine, names in ENGINE_DEPS:
                for n in names:
                    if n in deps:
                        hit(engine, "%s depends on %s" % (os.path.relpath(p, root), n))
        elif name.endswith(".blend"):
            hit("blender", os.path.relpath(p, root))
        elif name.endswith(CODE_EXT):
            try:
                if os.path.getsize(p) > 2_000_000:
                    continue
                with open(p, encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
            except OSError:
                continue
            rel = os.path.relpath(p, root)
            if re.search(r"^\s*import bpy|^\s*from bpy", txt, re.M):
                hit("blender", rel + " imports bpy")
            if re.search(r"^\s*(from manim|import manim)", txt, re.M):
                hit("manim", rel + " uses manim")
            if re.search(r"\bffmpeg\b", txt):
                hit("ffmpeg", rel + " calls ffmpeg")
            if re.search(r"\.screenshot\(|captureScreenshot|HeadlessExperimental\.beginFrame|toDataURL\(|toBuffer\(", txt):
                hit("browser-capture", rel + " captures frames")
            if name.endswith(".py") and re.search(r"from PIL|import PIL|import cv2|import moderngl|import pygame", txt):
                hit("python-frames", rel + " draws frames in Python")
    order = sorted(found.items(), key=lambda kv: -kv[1])
    primary = order[0][0] if order else None
    # Remotion and Blender are strong signals even with fewer hits.
    for strong in ("remotion", "blender", "motion-canvas"):
        if strong in found:
            primary = strong
            break
    adapters = []
    for e, _ in order:
        a = ADAPTER_FOR.get(e)
        if a and a not in adapters:
            adapters.append(a)
    if "ffmpeg" not in adapters and order:
        adapters.append("ffmpeg")  # almost every pipeline ends in an encoder
    return {"primary": primary, "signals": dict(order), "adapters": adapters, "evidence": evidence}


def first_line(s):
    s = (s or "").strip().splitlines()
    return s[0].strip() if s else ""


def detect_gpus():
    gpus = []
    sysname = platform.system()
    out = run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"])
    for line in out.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if parts and parts[0]:
            gpus.append({"name": parts[0], "vram": parts[1] if len(parts) > 1 else None,
                         "driver": parts[2] if len(parts) > 2 else None, "kind": "dedicated"})
    if sysname == "Windows":
        out = run(["powershell", "-NoProfile", "-Command",
                   "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"])
        for n in out.strip().splitlines():
            n = n.strip()
            if n and not any(g["name"] == n for g in gpus):
                gpus.append({"name": n})
    elif sysname == "Darwin":
        out = run(["system_profiler", "SPDisplaysDataType"])
        for m in re.finditer(r"Chipset Model:\s*(.+)", out):
            gpus.append({"name": m.group(1).strip()})
    else:
        out = run("lspci 2>/dev/null | grep -Ei 'vga|3d|display'")
        for line in out.strip().splitlines():
            n = line.split(":", 2)[-1].strip()
            if n and not any(g["name"] in n for g in gpus):
                gpus.append({"name": n})
    for g in gpus:
        if "kind" not in g:
            low = g["name"].lower()
            integrated = any(k in low for k in ["intel", "uhd", "iris", "vega", "radeon(tm) graphics",
                                                 "760m", "780m", "680m", "apple m", "llvmpipe",
                                                 "swiftshader", "microsoft basic", "virtio", "vmware"])
            dedicated = any(k in low for k in ["geforce", "rtx", "gtx", "quadro", "radeon rx", "arc a"])
            g["kind"] = "dedicated" if dedicated else ("integrated" if integrated else "unknown")
    return gpus


def detect_cpu():
    sysname = platform.system()
    name = ""
    if sysname == "Linux":
        try:
            with open("/proc/cpuinfo") as f:
                m = re.search(r"model name\s*:\s*(.+)", f.read())
                name = m.group(1).strip() if m else ""
        except OSError:
            pass
    elif sysname == "Darwin":
        name = first_line(run(["sysctl", "-n", "machdep.cpu.brand_string"]))
    elif sysname == "Windows":
        name = first_line(run(["powershell", "-NoProfile", "-Command",
                               "(Get-CimInstance Win32_Processor).Name"]))
    return {"name": name or platform.processor() or platform.machine(), "threads": os.cpu_count()}


def detect_ram_gb():
    try:
        if hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
            return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (ValueError, OSError):
        pass
    if platform.system() == "Windows":
        out = first_line(run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"]))
        if out.isdigit():
            return round(int(out) / 2**30, 1)
    return None


def detect_tools():
    t = {}
    if shutil.which("ffmpeg"):
        t["ffmpeg"] = first_line(run(["ffmpeg", "-hide_banner", "-version"]))
        enc = run(["ffmpeg", "-hide_banner", "-encoders"], timeout=30)
        hw = sorted(set(re.findall(r"\b(\w+_(?:nvenc|amf|qsv|videotoolbox|vaapi|mf|v4l2m2m))\b", enc)))
        t["hw_encoders_built_in"] = hw
    for tool, args in [("node", ["--version"]), ("blender", ["--version"]), ("python", ["--version"])]:
        exe = shutil.which(tool) or (sys.executable if tool == "python" else None)
        if exe:
            t[tool] = first_line(run([exe] + args))
    for chrome in ["google-chrome", "chromium", "chromium-browser", "chrome"]:
        if shutil.which(chrome):
            t["chrome"] = chrome
            break
    return t


def cmd_detect(a):
    root = os.path.abspath(a.project)
    proj = scan_project(root)
    machine = {
        "amo_version": VERSION, "detected_at": now(),
        "os": "%s %s" % (platform.system(), platform.release()),
        "cpu": detect_cpu(), "ram_gb": detect_ram_gb(),
        "gpus": detect_gpus(), "tools": detect_tools(),
    }
    if a.gpu:
        machine["gpus"] = [{"name": a.gpu, "kind": "declared"}] + machine["gpus"]
    data = {"project": os.path.basename(root), "engine": proj, "machine": machine}
    path = save_json(os.path.join(AMO_DIR, "machine.json"), data)
    if a.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    print("AMO detect  ->  " + path)
    print("  engine   : %s" % (proj["primary"] or "not detected (tell AMO what you use)"))
    print("  adapters : %s" % ", ".join("adapters/%s.md" % x for x in proj["adapters"]) if proj["adapters"] else "  adapters : -")
    for e in proj["evidence"][:8]:
        print("     - " + e)
    print("  os       : " + machine["os"])
    print("  cpu      : %s (%s threads)" % (machine["cpu"]["name"], machine["cpu"]["threads"]))
    print("  ram      : %s GB" % machine["ram_gb"])
    for g in machine["gpus"] or [{"name": "not detected", "kind": "-"}]:
        print("  gpu      : %s [%s]" % (g["name"], g.get("kind")))
    tl = machine["tools"]
    print("  ffmpeg   : %s" % (tl.get("ffmpeg") or "NOT FOUND"))
    if tl.get("hw_encoders_built_in"):
        print("  hw enc.  : %s  (built in; may still need a matching GPU/driver)" % ", ".join(tl["hw_encoders_built_in"]))


# ---------------------------------------------------------------- bench
def probe_frames(path):
    if not path:
        return None, None
    if is_glob(path):
        n = len(glob.glob(path))
        return (n or None), None
    if not os.path.exists(path):
        return None, None
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
               "-show_entries", "stream=nb_read_packets,r_frame_rate,width,height,codec_name",
               "-of", "json", path], timeout=300)
    try:
        s = json.loads(out)["streams"][0]
        num, den = s.get("r_frame_rate", "0/1").split("/")
        fps = float(num) / float(den) if float(den) else None
        return int(s["nb_read_packets"]), {"fps": fps, "width": s.get("width"),
                                           "height": s.get("height"), "codec": s.get("codec_name")}
    except (ValueError, KeyError, IndexError, ZeroDivisionError):
        return None, None


def run_render(cmd, shell, log_path):
    frames_ms, stages = [], {}
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd if not shell else " ".join(cmd), shell=shell,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors="replace", bufsize=1)
    with open(log_path, "w", encoding="utf-8") as log:
        for line in proc.stdout:
            log.write(line)
            m = FRAME_RE.search(line)
            if m:
                frames_ms.append(float(m.group(1)))
            for sm in STAGE_RE.finditer(line):
                stages[sm.group(1)] = stages.get(sm.group(1), 0.0) + float(sm.group(2))
    code = proc.wait()
    return time.perf_counter() - t0, code, frames_ms, stages


def cmd_bench(a):
    label = safe_label(a.label)
    if not a.command:
        die("give the render command after --   e.g.  amo.py bench --label baseline --output out.mp4 -- npm run render")
    cmd = a.command[1:] if a.command[0] == "--" else a.command
    runs_dir = os.path.join(AMO_DIR, "runs")
    os.makedirs(runs_dir, exist_ok=True)
    walls, per_run_frames, all_frames, stage_runs, codes = [], [], [], [], []
    total = a.warmup + a.runs
    for i in range(total):
        warm = i < a.warmup
        tag = "warmup" if warm else "run %d/%d" % (i - a.warmup + 1, a.runs)
        print("AMO bench [%s] %s: %s" % (label, tag, " ".join(cmd)), flush=True)
        log_path = os.path.join(runs_dir, "%s.%d.log" % (label, i))
        wall, code, fms, stages = run_render(cmd, a.shell, log_path)
        print("   -> %.2f s, exit %d%s" % (wall, code, "" if not fms else ", %d AMO_FRAME marks" % len(fms)), flush=True)
        if code != 0:
            die("render command failed (exit %d). Log: %s" % (code, log_path), code=1)
        if warm:
            continue
        walls.append(wall)
        codes.append(code)
        per_run_frames.append(len(fms))
        all_frames.extend(fms)
        stage_runs.append(stages)
    frames, video = probe_frames(a.output)
    if a.frames:
        frames = a.frames
    if not frames and all_frames:
        frames = per_run_frames[0]
    wall_med = statistics.median(walls)
    res = {
        "label": label, "created_at": now(), "amo_version": VERSION,
        "command": cmd, "runs": a.runs, "warmup": a.warmup,
        "wall_s": {"median": wall_med, "min": min(walls), "max": max(walls), "all": walls},
        "frames": frames, "output": a.output, "video": video, "note": a.note,
    }
    if frames:
        res["ms_per_frame_wall"] = wall_med * 1000.0 / frames
        if video and video.get("fps"):
            res["video_seconds"] = frames / video["fps"]
            res["realtime_factor"] = wall_med / res["video_seconds"]
    if all_frames:
        res["frame_ms"] = {"mean": statistics.fmean(all_frames), "p50": percentile(all_frames, .5),
                           "p95": percentile(all_frames, .95), "max": max(all_frames),
                           "samples": len(all_frames)}
    if any(stage_runs):
        keys = sorted({k for s in stage_runs for k in s})
        res["stages_ms"] = {k: statistics.median([s.get(k, 0.0) for s in stage_runs]) for k in keys}
    machine = load_json(os.path.join(AMO_DIR, "machine.json"))
    if machine:
        res["machine"] = machine.get("machine")
    path = save_json(os.path.join(runs_dir, label + ".json"), res)
    print("\nAMO bench [%s] -> %s" % (label, path))
    print("  wall      : %.2f s median of %d run(s) (min %.2f, max %.2f)" % (wall_med, a.runs, min(walls), max(walls)))
    if frames:
        print("  frames    : %d   ->  %.1f ms/frame (wall clock)" % (frames, res["ms_per_frame_wall"]))
    else:
        print("  frames    : unknown. Pass --output <video|'frames/*.png'> or --frames N to get ms/frame.")
    if "frame_ms" in res:
        f = res["frame_ms"]
        print("  per frame : mean %.1f ms, P95 %.1f ms, max %.1f ms (%d marks)" % (f["mean"], f["p95"], f["max"], f["samples"]))
    if "stages_ms" in res:
        tot = sum(res["stages_ms"].values()) or 1
        for k, v in sorted(res["stages_ms"].items(), key=lambda kv: -kv[1]):
            print("  stage     : %-18s %9.0f ms  %5.1f%%" % (k, v, v / tot * 100))
    base = load_json(os.path.join(runs_dir, (a.vs or "baseline") + ".json"))
    if base and base.get("label") != label and base.get("ms_per_frame_wall") and res.get("ms_per_frame_wall"):
        d = pct(base["ms_per_frame_wall"], res["ms_per_frame_wall"])
        print("  vs %-7s: %+.1f%% ms/frame (%.1f -> %.1f)" % (base["label"], d, base["ms_per_frame_wall"], res["ms_per_frame_wall"]))
        noise = (max(walls) - min(walls)) / wall_med * 100 if len(walls) > 1 else None
        if noise is not None and abs(d) < noise:
            print("  note      : the change is inside this run's own spread (%.1f%%). Treat it as noise." % noise)


# ---------------------------------------------------------------- ref / compare
def framemd5(source, extra_vf=None):
    """Per-frame MD5 of decoded rgb24 pixels. Returns a list of hex digests."""
    need_ffmpeg()
    vf = ["-vf", extra_vf] if extra_vf else []
    cmd = ["ffmpeg", "-v", "error", "-nostdin"] + ffmpeg_input(source) + ["-map", "0:v:0"] + vf + \
          passthrough() + ["-pix_fmt", "rgb24", "-f", "framemd5", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        die("ffmpeg could not decode %s:\n%s" % (source, r.stderr.strip()[-800:]), code=1)
    out = []
    for line in r.stdout.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 6:
            out.append(parts[5])
    return out


def video_dims(source):
    if is_glob(source):
        source = sorted(glob.glob(source))[0]
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=width,height", "-of", "csv=p=0", source])
    try:
        w, h = out.strip().split(",")[:2]
        return int(w), int(h)
    except ValueError:
        return None, None


def cmd_ref(a):
    label = safe_label(a.label)
    need_ffmpeg()
    d = os.path.join(AMO_DIR, "ref", label)
    os.makedirs(d, exist_ok=True)
    print("AMO ref [%s]: hashing every frame of %s ..." % (label, a.source), flush=True)
    hashes = framemd5(a.source)
    if not hashes:
        die("no frames decoded from " + a.source, code=1)
    n = len(hashes)
    k = max(1, min(a.samples, n))
    idx = sorted({round(i * (n - 1) / max(k - 1, 1)) for i in range(k)})
    sel = "+".join("eq(n\\,%d)" % i for i in idx)
    for old in glob.glob(os.path.join(d, "frame_*.png")):
        os.remove(old)
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin"] + ffmpeg_input(a.source) +
                   ["-vf", "select='%s'" % sel] + passthrough() + [
                    os.path.join(d, "tmp_%05d.png")], check=False)
    for j, src in enumerate(sorted(glob.glob(os.path.join(d, "tmp_*.png")))):
        if j < len(idx):
            os.replace(src, os.path.join(d, "frame_%06d.png" % idx[j]))
    w, h = video_dims(a.source)
    manifest = {"label": label, "source": a.source, "created_at": now(), "frames": n,
                "width": w, "height": h, "frame_md5": hashes, "samples": idx,
                "video_sha256": sha256_file(a.source) if not is_glob(a.source) else None}
    save_json(os.path.join(d, "manifest.json"), manifest)
    print("  %d frames hashed, %d sample PNGs in %s" % (n, len(idx), d))
    print("  lock: this reference is what every candidate must match.")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve(x):
    """A label with a saved reference, or a path / glob."""
    m = os.path.join(AMO_DIR, "ref", x, "manifest.json")
    if re.fullmatch(r"[A-Za-z0-9_.\-]+", x) and os.path.exists(m):
        mf = load_json(m)
        return x, mf["source"], mf
    if is_glob(x) or os.path.exists(x):
        if is_glob(x):
            base = os.path.basename(os.path.dirname(x)) or "frames"
        else:
            base = os.path.splitext(os.path.basename(x.rstrip("/\\")))[0]
        return re.sub(r"[^A-Za-z0-9_.\-]", "_", base) or "input", x, None
    die("%r is neither a saved reference label nor a file. Run `amo.py ref --label %s --source <video>` first." % (x, x))


def psnr_per_frame(src_a, src_b, idx_list):
    """PSNR (dB) of selected frames. Returns {index: psnr}."""
    if not idx_list:
        return {}
    stats = os.path.join(AMO_DIR, "compare", "_psnr.log")
    os.makedirs(os.path.dirname(stats), exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-nostdin"] + ffmpeg_input(src_a) + ffmpeg_input(src_b) + \
          ["-lavfi", "[0:v]format=rgb24[a];[1:v]format=rgb24[b];[a][b]psnr=stats_file=%s" % stats.replace("\\", "/").replace(":", "\\:"),
           ] + passthrough() + ["-f", "null", "-"]
    subprocess.run(cmd, capture_output=True, text=True)
    res = {}
    try:
        with open(stats) as f:
            for line in f:
                m = re.search(r"n:(\d+).*?psnr_avg:(\S+)", line)
                if m:
                    i = int(m.group(1)) - 1
                    v = m.group(2)
                    res[i] = float("inf") if v == "inf" else float(v)
    except OSError:
        pass
    os.remove(stats) if os.path.exists(stats) else None
    want = set(idx_list)
    return {i: v for i, v in res.items() if i in want}


def diff_png(src_a, src_b, i, out_path, gain=8):
    sel = "select='eq(n\\,%d)'" % i
    flt = ("[0:v]%s,format=rgb24[a];[1:v]%s,format=rgb24[b];"
           "[a][b]blend=all_mode=difference,lutrgb=r='clip(val*%d,0,255)':g='clip(val*%d,0,255)':b='clip(val*%d,0,255)'"
           % (sel, sel, gain, gain, gain))
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y"] + ffmpeg_input(src_a) + ffmpeg_input(src_b) +
                   ["-filter_complex", flt, "-frames:v", "1", out_path], capture_output=True)
    return os.path.exists(out_path)


def cmd_compare(a):
    need_ffmpeg()
    la, sa, ma = resolve(a.a)
    lb, sb, mb = resolve(a.b)
    print("AMO compare: %s  vs  %s" % (la, lb), flush=True)
    ha = ma["frame_md5"] if ma else framemd5(sa)
    hb = mb["frame_md5"] if mb else framemd5(sb)
    wa, hta = (ma["width"], ma["height"]) if ma else video_dims(sa)
    wb, htb = (mb["width"], mb["height"]) if mb else video_dims(sb)
    n = min(len(ha), len(hb))
    same = [i for i in range(n) if ha[i] == hb[i]]
    diff = [i for i in range(n) if ha[i] != hb[i]]
    res = {"a": la, "b": lb, "source_a": sa, "source_b": sb, "created_at": now(),
           "frames_a": len(ha), "frames_b": len(hb), "compared": n,
           "identical": len(same), "different": len(diff), "size_a": [wa, hta], "size_b": [wb, htb],
           "threshold_db": a.threshold}
    problems = []
    if len(ha) != len(hb):
        problems.append("frame count differs (%d vs %d)" % (len(ha), len(hb)))
    if (wa, hta) != (wb, htb):
        problems.append("resolution differs (%sx%s vs %sx%s)" % (wa, hta, wb, htb))
    worst = []
    if diff and (wa, hta) == (wb, htb):
        print("  %d frame(s) differ; measuring PSNR ..." % len(diff), flush=True)
        ps = psnr_per_frame(sa, sb, diff)
        vals = [v for v in ps.values() if v != float("inf")]
        res["psnr_db"] = {"min": min(vals) if vals else None, "mean": statistics.fmean(vals) if vals else None}
        below = [i for i, v in ps.items() if v < a.threshold]
        res["below_threshold"] = len(below)
        worst = sorted(ps.items(), key=lambda kv: kv[1])[: a.diff_images]
        res["worst"] = [{"frame": i, "psnr_db": v} for i, v in worst]
        res["different_frames"] = diff[:500]
    if problems:
        verdict = "mismatch"
    elif not diff:
        verdict = "identical"
    elif res.get("below_threshold", 1) == 0:
        verdict = "visually-equal"
    else:
        verdict = "changed"
    res["verdict"] = verdict
    res["problems"] = problems
    name = "%s__%s" % (la, lb)
    out_dir = os.path.join(AMO_DIR, "compare")
    os.makedirs(out_dir, exist_ok=True)
    imgs = []
    for i, _ in worst:
        p = os.path.join(out_dir, "%s_diff_%06d.png" % (name, i))
        if diff_png(sa, sb, i, p):
            imgs.append(p)
    res["diff_images"] = imgs
    path = save_json(os.path.join(out_dir, name + ".json"), res)
    print("  frames identical : %d / %d" % (len(same), n))
    if "psnr_db" in res and res["psnr_db"]["min"] is not None:
        print("  worst PSNR       : %.2f dB (threshold %.1f dB, %d frame(s) below)" % (res["psnr_db"]["min"], a.threshold, res["below_threshold"]))
    for p in problems:
        print("  PROBLEM          : " + p)
    msg = {"identical": "IDENTICAL - every compared frame has the same pixels.",
           "visually-equal": "VISUALLY EQUAL - pixels differ slightly, all frames above %.0f dB." % a.threshold,
           "changed": "CHANGED - some frames differ visibly. Check %s, or record it as an intended change." % out_dir,
           "mismatch": "MISMATCH - the two renders are not comparable as-is."}[verdict]
    print("  verdict          : " + msg)
    if imgs:
        print("  diff images      : " + ", ".join(imgs))
    print("  saved            : " + path)
    if a.strict and verdict != "identical":
        sys.exit(1)
    if verdict in ("changed", "mismatch") and not a.allow_change:
        sys.exit(1)


# ---------------------------------------------------------------- journal / report
def cmd_log(a):
    path = os.path.join(AMO_DIR, "journal.json")
    j = load_json(path, []) or []
    j.append({"at": now(), "title": a.title, "run": a.run, "compare": a.compare,
              "status": a.status, "note": a.note, "tokens_estimate": a.tokens})
    save_json(path, j)
    print("AMO log: step %d recorded (%s, %s) -> %s" % (len(j), a.title, a.status, path))


def collect():
    runs = {}
    for p in glob.glob(os.path.join(AMO_DIR, "runs", "*.json")):
        r = load_json(p)
        if r and r.get("label"):
            runs[r["label"]] = r
    comps = {}
    for p in glob.glob(os.path.join(AMO_DIR, "compare", "*.json")):
        c = load_json(p)
        if c and "verdict" in c:
            comps[os.path.splitext(os.path.basename(p))[0]] = c
    return {"machine": load_json(os.path.join(AMO_DIR, "machine.json")),
            "runs": runs, "compares": comps,
            "journal": load_json(os.path.join(AMO_DIR, "journal.json"), []) or []}


def cmd_report(a):
    data = collect()
    if not data["runs"]:
        die("no runs yet. Run `amo.py bench --label baseline ...` first.")
    here = os.path.dirname(os.path.abspath(__file__))
    tpl_path = a.template or os.path.join(here, "..", "report", "template.html")
    if not os.path.exists(tpl_path):
        die("report template not found: " + tpl_path)
    with open(tpl_path, encoding="utf-8") as f:
        tpl = f.read()
    data.update({"title": a.title, "author": a.author, "baseline": a.baseline, "best": a.best,
                 "lang": a.lang, "episode_frames": a.episode_frames, "generated_at": now(),
                 "amo_version": VERSION, "repo": a.repo})
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = tpl.replace("/*__AMO_DATA__*/null", blob)
    out = a.out or os.path.join(AMO_DIR, "report.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("AMO report -> %s  (open it in a browser; screenshot or screen-record it to post)" % out)


# ---------------------------------------------------------------- cli
def main(argv=None):
    p = argparse.ArgumentParser(prog="amo", description="AMO - the animation engine optimizer v" + VERSION)
    p.add_argument("--dir", default=".amo", help="workspace folder (default .amo)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("detect", help="detect the animation engine and the machine")
    s.add_argument("--project", default=".", help="project folder (default: current)")
    s.add_argument("--gpu", help="declare the GPU by hand if detection is wrong")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_detect)

    s = sub.add_parser("bench", help="time a render command (wall clock + optional AMO_FRAME/AMO_STAGE marks)")
    s.add_argument("--label", required=True, help="name of this run, e.g. baseline, jpeg-frames")
    s.add_argument("--output", help="video file or quoted glob of frames produced by the command (to count frames)")
    s.add_argument("--frames", type=int, help="number of frames, if --output cannot tell")
    s.add_argument("--runs", type=int, default=1, help="measured runs (median is kept). Use 3 for small gains.")
    s.add_argument("--warmup", type=int, default=0, help="unmeasured runs first (caches, bundlers)")
    s.add_argument("--vs", help="label to compare with at the end (default: baseline)")
    s.add_argument("--shell", action="store_true", help="run the command through the shell")
    s.add_argument("--note", help="free text kept in the run file")
    s.add_argument("command", nargs=argparse.REMAINDER, help="-- <render command>")
    s.set_defaults(fn=cmd_bench)

    s = sub.add_parser("ref", help="lock a reference: hash every frame and keep sample PNGs")
    s.add_argument("--label", required=True)
    s.add_argument("--source", required=True, help="video file or quoted glob of frames")
    s.add_argument("--samples", type=int, default=12, help="sample frames kept as PNG (default 12)")
    s.set_defaults(fn=cmd_ref)

    s = sub.add_parser("compare", help="compare two renders frame by frame")
    s.add_argument("a", help="reference label or file")
    s.add_argument("b", help="candidate label or file")
    s.add_argument("--threshold", type=float, default=50.0, help="PSNR dB that counts as visually equal (default 50)")
    s.add_argument("--diff-images", type=int, default=3, help="diff PNGs for the worst frames (default 3)")
    s.add_argument("--strict", action="store_true", help="exit 1 unless pixel-identical")
    s.add_argument("--allow-change", action="store_true", help="exit 0 even if frames changed (intended change)")
    s.set_defaults(fn=cmd_compare)

    s = sub.add_parser("log", help="record an optimization step in the journal")
    s.add_argument("--title", required=True)
    s.add_argument("--run", help="bench label of this step")
    s.add_argument("--compare", help="compare name, e.g. baseline__candidate")
    s.add_argument("--status", choices=["kept", "reverted", "intended-change", "pending"], default="kept")
    s.add_argument("--note")
    s.add_argument("--tokens", type=int, help="optional estimate of AI tokens per change cycle")
    s.set_defaults(fn=cmd_log)

    s = sub.add_parser("report", help="build the shareable HTML report")
    s.add_argument("--title", default="")
    s.add_argument("--author", default="")
    s.add_argument("--baseline", default="baseline")
    s.add_argument("--best", help="label to show as 'after' (default: fastest run)")
    s.add_argument("--lang", choices=["auto", "en", "pt"], default="auto")
    s.add_argument("--episode-frames", type=int, help="project time for an episode of N frames")
    s.add_argument("--repo", default="https://github.com/copa30/amo-animation-engine-optimizer")
    s.add_argument("--template")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_report)

    a = p.parse_args(argv)
    global AMO_DIR
    AMO_DIR = a.dir
    a.fn(a)


if __name__ == "__main__":
    main()
