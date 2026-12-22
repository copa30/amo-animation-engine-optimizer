---
name: amo-token-saver
description: Cuts the tokens Claude Opus 5.6 and Sonnet 5.6 spend making videos with code (Remotion, Three.js or browser capture, Canvas, FFmpeg, Blender, Manim, Python frames) by replacing full-size screenshots, render logs and whole-file reads with short text checks and one small contact sheet. Use it whenever a task creates, edits, renders or reviews a video, reel, short, episode or animation through code, even if tokens are not mentioned, and when the user asks to spend fewer tokens or credits, says a video session is burning through the limit, or wants real token use before and after. Também em português - criar vídeo por código, renderizar, revisar cena, corrigir legenda, economizar tokens, gastar menos limite.
license: MIT
---

# AMO token saver

In code-made video, most waste comes from looking: a 1080p frame costs about 2,691 tokens on
Opus 5.6 and Sonnet 5.6, and everything opened is re-read on each later request. So let the
script answer "is it still right?" in text, and open an image only for what needs eyes.

Reply in the user's language. Below, `amt` means `<python> "<this skill folder>/scripts/amo_tokens.py"`, where `<python>` is
`py` on Windows (plain `python` there often opens the Microsoft Store instead of running) and `python3` on macOS and Linux.
It needs Python 3.8+ and ffmpeg. Run it from the project root; it writes to `.amo/tokens/`, which git ignores by itself.
`lock` keeps a full copy of the video there. Use the commands as given; there is no need to read the script.

## The loop

1. **Read little.** Search for the scene, component or key, then read only those lines. Never open
   bundles, `node_modules`, base64, generated files or full logs.
2. **Edit little.** Patch the lines that change. Do not rewrite a file for a small change or repeat
   code in the reply. If scenes are hardcoded in one big file and more episodes are coming, suggest
   moving scene data to JSON once, so later edits are a few lines.
3. **Render little.** Test with one still or the range that changed, then do one full render at the end.
   `amt run -- <render command>` keeps the log in a file and prints only the result or the error.
4. **Check in text.**
   - `amt check out.mp4 --size 1080x1920 --fps 30 --dur 45` finds a wrong size, length or fps, black or
     frozen spans, silence and clipping.
   - `amt diff out.mp4 --expect 8-10` tells whether only the planned seconds changed, and in which box.
5. **Look once, small.** Use one sheet instead of separate screenshots:
   - new scenes: `amt sheet out.mp4 --scenes` or `--range 12-18 --count 6`
   - after an edit: `amt sheet out.mp4 --changed --before` (reference and new, cropped to the change)
   - text, faces, fine detail: `amt sheet out.mp4 --at 9 --crop x,y,w,h`
6. **Approve, then lock.** When the user accepts a render, or it passed steps 4 and 5, run
   `amt lock out.mp4`. That is the reference for the next `diff`.

Send the user the video itself. They judge the look better from it than from your description.

## What needs eyes

Numbers prove that something changed or not. They cannot say it looks good. Open a sheet for:
the first render of any new scene, layout or style; text that was added or got longer (overflow,
safe area); an UNEXPECTED range in `diff`; a visual bug the user reports. Skip images for timing,
audio, refactors, speed work and re-renders where `diff` shows only planned changes.
Never call a new scene approved from `check` alone.

If a sheet is not enough, go up one step: crop, then one full frame. Do not start at the top.

## Reading `diff`

- `strength` is 0-255. With the same encoder settings, ranges above 10 are real changes.
- If preset, CRF or encoder changed, use `--limit 30`, since compression alone can reach about 25.
- Compare like with like: a half-scale draft needs its own reference (`amt lock draft.mp4 --name draft`,
  then `--ref draft`).
- If two renders of unchanged code differ, the engine is not deterministic (clock time, unseeded
  random, late assets). Fix that first, or `diff` will keep reporting noise.

## Opus 5.6 and Sonnet 5.6

| Work | Model and effort |
|---|---|
| Caption, colour, timing, asset swap, re-render, export | Sonnet 5.6, low |
| New scene inside an existing engine | Sonnet 5.6, medium |
| New engine or visual style, non-determinism, a bug Sonnet missed twice | Opus 5.6, medium; high only if medium fails |

You cannot switch the model yourself. If the session is clearly on the wrong row, say so in one line
and go on. Tell the user to pick the model when a session starts, because each model has its own cache
and switching re-reads the whole history. Effort can change midway on these two models at no such cost
(Claude subscription or API key).

- **On Sonnet 5.6:** change only what was asked. At low effort it checks its own work less, so do not
  skip `check` and `diff --expect`; they are the safety net that makes low effort usable.
- **On Opus 5.6:** it tends to read more than needed. Stop reading once you can name the lines to edit.
  Leave "make it prettier" passes for one round at the end, not every iteration.

For prices, sources or a cost question, read `references/models-5-6.md`.

## Session habits

- One stage per session (script, scenes, narration, final render). At the end of a stage write
  `.amo/tokens/NEXT.md`, at most 15 lines: what is done, file paths, reference name, next step.
  Then suggest `/clear`; the next session reads that file instead of the old conversation.
- Batch the user's fixes into one edit and one render.
- Do not poll a long render. Start it in the background once and wait for it to end.
- Rules for one video format belong in a file read only for that format, not in CLAUDE.md, which loads
  in every session.

## Proving the saving

`amt usage --save before` reads the real token counts from the current Claude Code session log (or from `--session FILE.jsonl`). After a
similar task with this skill, `amt usage --vs before` shows the difference, and the largest tool results
show what to fix next. Compare similar tasks only. Sheet and log figures printed by the other commands are
estimates; call them that. Never promise a percentage.

If a check fails or a render is wrong, correctness wins: spend the tokens it takes.
