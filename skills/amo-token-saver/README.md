# amo-token-saver

**A Claude Code skill that makes Claude spend far fewer tokens when it creates, edits and reviews videos made with code.**

[Português](README.pt-BR.md) · [Download the .skill file](../../downloads/amo-token-saver.skill) · [Back to AMO](../../README.md)

<img src="../../docs/media/token-saver-en.jpg" alt="Reviewing one reel by image: was 21,528 tokens, now 1,476" width="360">

Most of the waste comes from looking. Every full screenshot costs tokens, so Claude spends a lot just to answer
"does the video still look right?". This skill answers most of that in plain text, and packs the frames that do need
eyes into one small sheet.

## What was measured (Dec 22, 2026)

| | without | with |
|---|---:|---:|
| Looking at 8 frames of a 45 s reel | 21,528 tokens | **1,476 (−93%)** |
| Looking at 45 frames of a 90 s video, one every 2 s | 121,095 tokens, about US$ 0.48 | **5,904, about US$ 0.02** |
| 100 visual defects planted at random in 5 copies of a reel | | **100 found**, 5 false alarms, about 9 s per check |
| Log of a real 30 s Remotion render | 1,054 lines | **2 lines** (the full log stays in a file) |

Read these numbers with care:
- Image tokens are calculated with [Anthropic's formula](https://platform.claude.com/docs/en/build-with-claude/vision), for
  1080x1920 frames on Opus 5.6 and Sonnet 5.6. Dollars use the Opus 5.6 input price of US$ 4 per million tokens.
- They cover **image review only, not the whole session**. Writing code costs the same as before.
- Frames on a sheet are smaller. That is fine for layout; to judge small text the skill crops that area instead.
- Loading the skill costs about 2,000 tokens, so a single tiny edit may not pay for it.

Your case will differ. Measure it: `usage --save before`, then `usage --vs before` after a similar task.

## Where it helps

- **Engines:** Remotion, Three.js, Canvas, FFmpeg, Blender, Manim, or anything that ends in a video file.
- **Tasks:** changing captions, colours or timing, adding scenes, rendering again, checking before you post.
- **Not for:** editing by hand in CapCut or Premiere, prompt-to-video tools, or deciding whether it looks good. That is still you.

## Install

Needs Python 3.8+ and ffmpeg in PATH. No pip packages.

**macOS / Linux**
```bash
git clone --depth 1 https://github.com/copa30/amo-animation-engine-optimizer amo
mkdir -p ~/.claude/skills && cp -r amo/skills/amo-token-saver ~/.claude/skills/
```

**Windows (PowerShell)**
```powershell
git clone --depth 1 https://github.com/copa30/amo-animation-engine-optimizer amo
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse -Force amo\skills\amo-token-saver "$HOME\.claude\skills\"
```

Then open Claude Code in your video project and work as usual. The skill loads by itself on video tasks, or ask:
*"Use amo-token-saver to change this caption and check the video."*

## The commands Claude uses

| Command | What it answers |
|---|---|
| `run -- <render command>` | Did it render? If not, what was the error? |
| `check out.mp4` | Size, fps, length, black or frozen parts, silence, clipping |
| `lock out.mp4` | Keeps the approved version as the reference |
| `diff out.mp4 --expect 8-10` | Did only seconds 8 to 10 change? If not, when and where? |
| `sheet out.mp4 --scenes` | One small image instead of many screenshots |
| `usage --vs before` | Real tokens from your Claude Code session, before and after |

The script runs on your computer and sends nothing anywhere. It creates a `.amo/tokens/` folder in your project, ignored by git;
`lock` keeps a full copy of the approved video there, and you can delete the folder at any time.

**Windows:** if `python` opens the Microsoft Store, use `py` instead, for example
`py "$HOME\.claude\skills\amo-token-saver\scripts\amo_tokens.py" check out.mp4`.

## Status

First version. Tested on Linux with Remotion and with Python + FFmpeg renders. On Windows, `check`, `lock`, `diff` and `sheet`
were tested on a finished 63 s video, and `run` and `usage` on a real session. **Not yet tested on macOS.** The other engines are listed because the skill reads the finished video, not because each one was tested. Found a
problem? [Open an issue](https://github.com/copa30/amo-animation-engine-optimizer/issues).

MIT © André Simões Copati · [@andre_copati](https://x.com/andre_copati). Independent project, not affiliated with Anthropic.
