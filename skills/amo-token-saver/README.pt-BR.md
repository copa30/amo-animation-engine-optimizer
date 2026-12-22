# amo-token-saver

**Uma skill do Claude Code que faz o Claude gastar bem menos tokens ao criar, editar e revisar vídeos feitos por código.**

[English](README.md) · [Baixar o arquivo .skill](../../downloads/amo-token-saver.skill) · [Voltar ao AMO](../../README.pt-BR.md)

<img src="../../docs/media/token-saver-pt.jpg" alt="Revisar um reel por imagem: de 21.528 por 1.476 tokens" width="360">

O maior desperdício está em olhar. Cada print inteiro custa tokens, então o Claude gasta muito só para responder
"o vídeo continua certo?". Esta skill responde quase tudo isso em texto e junta os quadros que precisam mesmo de
olho numa folha pequena.

## O que foi medido (22/12/2026)

| | sem a skill | com a skill |
|---|---:|---:|
| Olhar 8 quadros de um reel de 45 s | 21.528 tokens | **1.476 (−93%)** |
| Olhar 45 quadros de um vídeo de 90 s, um a cada 2 s | 121.095 tokens, uns US$ 0,48 | **5.904, uns US$ 0,02** |
| 100 defeitos visuais plantados ao acaso em 5 cópias de um reel | | **100 achados**, 5 alarmes falsos, uns 9 s por análise |
| Log de um render real de 30 s no Remotion | 1.054 linhas | **2 linhas** (o log inteiro fica num arquivo) |

Leia esses números com cuidado:
- Os tokens de imagem são calculados pela [fórmula da Anthropic](https://platform.claude.com/docs/en/build-with-claude/vision), para
  quadros de 1080x1920 no Opus 5.6 e no Sonnet 5.6. Os dólares usam o preço de entrada do Opus 5.6, US$ 4 por milhão de tokens.
- Eles valem **só para a revisão por imagem, não para a sessão inteira**. Escrever código custa o mesmo de antes.
- Os quadros ficam menores na folha. Para layout, tudo bem; para julgar texto pequeno, a skill recorta só aquela área.
- Carregar a skill custa cerca de 2.000 tokens, então num único ajuste minúsculo ela pode não compensar.

O seu caso será diferente. Meça: `usage --save antes` e, depois de uma tarefa parecida, `usage --vs antes`.

## Onde ajuda

- **Motores:** Remotion, Three.js, Canvas, FFmpeg, Blender, Manim ou qualquer um que termine num arquivo de vídeo.
- **Tarefas:** trocar legenda, cor ou tempo, criar cenas, renderizar de novo, conferir antes de postar.
- **Não serve para:** edição na mão no CapCut ou no Premiere, vídeo gerado por prompt, nem para dizer se ficou bonito. Isso ainda é com você.

## Instalar

Precisa de Python 3.8+ e ffmpeg no PATH. Nenhum pacote do pip.

**Windows (PowerShell)**
```powershell
git clone --depth 1 https://github.com/copa30/amo-animation-engine-optimizer amo
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse -Force amo\skills\amo-token-saver "$HOME\.claude\skills\"
```

**macOS / Linux**
```bash
git clone --depth 1 https://github.com/copa30/amo-animation-engine-optimizer amo
mkdir -p ~/.claude/skills && cp -r amo/skills/amo-token-saver ~/.claude/skills/
```

Depois abra o Claude Code no seu projeto de vídeo e trabalhe normalmente. A skill entra sozinha em tarefas de vídeo, ou peça:
*"Use a amo-token-saver para trocar esta legenda e conferir o vídeo."*

## Os comandos que o Claude usa

| Comando | O que responde |
|---|---|
| `run -- <comando de render>` | Renderizou? Se não, qual foi o erro? |
| `check out.mp4` | Tamanho, fps, duração, trechos pretos ou congelados, silêncio, áudio estourado |
| `lock out.mp4` | Guarda a versão aprovada como referência |
| `diff out.mp4 --expect 8-10` | Só mudou dos 8 aos 10 segundos? Se não, quando e onde? |
| `sheet out.mp4 --scenes` | Uma imagem pequena no lugar de vários prints |
| `usage --vs antes` | Tokens reais da sua sessão do Claude Code, antes e depois |

O script roda no seu computador e não envia nada para lugar nenhum. Ele cria a pasta `.amo/tokens/` no seu projeto, ignorada pelo git;
o `lock` guarda nela uma cópia inteira do vídeo aprovado, e você pode apagar a pasta quando quiser.

**Windows:** se `python` abrir a Microsoft Store, use `py`, por exemplo
`py "$HOME\.claude\skills\amo-token-saver\scripts\amo_tokens.py" check out.mp4`.

## Situação

Primeira versão. Testada em Linux, com renders em Remotion e em Python + FFmpeg. No Windows, `check`, `lock`, `diff` e `sheet`
foram testados num vídeo pronto de 63 s, e `run` e `usage`, numa sessão real. **Ainda não testada em macOS.** Os outros motores estão na lista porque a skill lê o vídeo pronto, não porque cada um foi testado. Achou um problema?
[Abra uma issue](https://github.com/copa30/amo-animation-engine-optimizer/issues).

MIT © André Simões Copati · [@andre_copati](https://x.com/andre_copati). Projeto independente, sem vínculo com a Anthropic.
