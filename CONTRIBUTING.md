# Contributing · Contribuindo

Thanks for helping! / Obrigado por ajudar!

## Most wanted / Mais procurado

1. **Real results.** Run AMO on your engine and open an issue with the report numbers, your
   engine, and your GPU — including small or negative results. They make the adapters honest.
   / **Resultados reais**, inclusive ganhos pequenos ou negativos.
2. **Adapters.** New engines or better checklists in `adapters/`. Every item should say how
   to measure it and whether it can change pixels.
3. **Translations.** Simplified Chinese (zh-CN) for README, guide and report strings
   (`report/template.html`, object `I`).

## Rules / Regras

- Keep `scripts/amo.py` dependency-free (Python stdlib + ffmpeg).
- An adapter claim needs a measurement or a source. No "always N× faster".
- Run the demo before a PR: `cd examples/tiny-engine && bash run-demo.sh` must end with IDENTICAL.
- English first in code and adapters; README/guide changes in both EN and PT when possible.
