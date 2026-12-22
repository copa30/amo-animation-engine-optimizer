# Opus 5.6 and Sonnet 5.6: facts behind the advice

Checked on 2026-12-22. Prices and limits change; confirm at the links before quoting them later.

## Image tokens
`ceil(width/28) x ceil(height/28)`, long edge up to 2,576 px, at most 4,784 tokens per image.

| Frame | Tokens |
|---|---|
| 1080x1920 or 1920x1080 | 2,691 |
| 3840x2160 | 4,784 |
| 1080x1080 | 1,521 |
| 540x960 | 700 |
| default sheet, up to 12 frames | up to 1,500 in total |

Older notes that use "about 1,600 per image" come from models with a lower image limit.
Source: https://platform.claude.com/docs/en/build-with-claude/vision

## Price, USD per million tokens
| | Input | Cache write 5 min / 1 h | Cache read | Output |
|---|---|---|---|---|
| Opus 5.6 | 4 | 5 / 8 | 0.20 | 20 |
| Sonnet 5.6 | 2 | 2.50 / 4 | 0.10 | 10 |

Sonnet costs half per token. Output costs five times the input, so rewriting a file is dearer than reading it.
On a Claude subscription these are not a bill, only a way to compare.
Source: https://platform.claude.com/docs/en/about-claude/pricing

## Cache in Claude Code
- Switching model re-reads the whole conversation without cache.
- Changing effort keeps the cache on these two models with a subscription or API key.
- Main conversation cache lasts 1 hour on a subscription within plan usage, 5 minutes with an API key or
  usage credits. With 5 minutes, a longer render makes the next message re-read everything at full price.
- Too many images in one session makes Claude Code drop the oldest ones and rebuild the cache.
Source: https://code.claude.com/docs/en/prompt-caching

## Behaviour
- Both default to medium effort in the API. Raise it only where quality gains justify it.
- Sonnet 5.6 used around 10% more tokens than Sonnet 5.5 at default levels in Claude Code; low effort is
  Anthropic's suggestion when cost comes first. It can also make changes nobody asked for.
- Opus 5.6 can read more than the task needs. Asking for more polished visuals used about 15-40% more output.
Sources: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6
and https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-6

The model table in SKILL.md is AMO's own recommendation built on these facts, not an Anthropic rule.
