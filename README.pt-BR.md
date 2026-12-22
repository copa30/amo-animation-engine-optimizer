# AMO · o otimizador de motores de animação

**Descubra quão rápido seu motor de animação realmente é, deixe-o mais rápido onde der, e prove que a imagem não mudou.**

[English](README.md)

O AMO é um método aberto + uma pequena ferramenta de linha de comando + uma skill do Claude para
quem renderiza muito vídeo a partir de código: Remotion, Three.js ou qualquer motor capturado em
navegador, Canvas, Blender, pipelines de FFmpeg e scripts Python que geram quadros. Ele nasceu da
otimização de um motor real, o *Motor Scientific Cinematic 3D* (Three.js + ffmpeg, feito com Claude Code):

| medido numa GPU integrada AMD Radeon 760M | antes | depois |
|---|---:|---:|
| tempo por quadro | 209,7 ms | **108,0 ms (−48%)** |
| episódio de 9 min (16.526 quadros) | 42,7 min | **27,2 min (−36%)** |
| pior caso (P95) por quadro | 278,2 ms | **124,1 ms (−55%)** |
| quadros de referência idênticos | 89/94 | **94/94** |

![A cena "depois": navio porta-contêineres ao pôr do sol, renderizado com Three.js + ffmpeg](docs/media/render-lab-after.jpg)

| antes (v1) × depois | |
|---|---|
| ![Comparação antes e depois](docs/media/render-lab-before-after.jpg) | **O visual "depois":** ondas de oceano Gerstner, reflexo do céu e brilho do sol na água, espuma de proa e rastro, casco modelado com contêineres texturizados e tone mapping ACES. Tudo em Three.js, renderizado quadro a quadro e codificado com ffmpeg.<br><br>▶ [Ver o vídeo de 23 s](docs/media/render-lab-en-720p.mp4) · 🧪 [Abrir o Render Lab interativo](https://claude.ai/artifact/9QPYW1KfE9NE9h8VYT6hTL) |

Esses são os números de *um* motor em *uma* máquina. O AMO não promete isso para você.
Ele mede **o seu** motor na **sua** máquina, otimiza onde houver espaço e diz com clareza quando não há.

## Novo: amo-token-saver

Uma segunda skill, menor, neste mesmo repositório. Ela reduz os tokens que o Claude gasta **olhando** vídeos feitos por código:
os mesmos 8 quadros de um reel caíram de 21.528 para **1.476 tokens (−93%)**, e ela achou 100 de 100 defeitos plantados num teste,
com 5 alarmes falsos. Esses números valem só para a revisão por imagem, não para a sessão inteira.

→ [O que faz, como foi medida e como instalar](skills/amo-token-saver/README.pt-BR.md) · [Baixar o arquivo .skill](downloads/amo-token-saver.skill)

## Como funciona

```
medir → travar a referência → mudar uma coisa → medir de novo → provar os pixels → registrar → relatório
```

1. `amo detect` — identifica o motor e a máquina (CPU, GPU, ffmpeg, codificadores por hardware).
2. `amo bench` — cronometra o seu comando de render real (mediana de N execuções, ms/quadro, P95, tempo por etapa).
3. `amo ref` — gera o hash de cada quadro decodificado do render aprovado.
4. `amo compare` — prova quadro a quadro: IDÊNTICO, VISUALMENTE IGUAL (PSNR), MUDOU (com imagens de diferença) ou INCOMPATÍVEL.
5. `amo log` — guarda a receita: cada etapa, mantida ou revertida.
6. `amo report` — relatório HTML bilíngue (EN/PT) com os seus números reais e a sua GPU, pronto para print e postagem.

O conhecimento de cada motor fica em [`adapters/`](adapters) (em inglês): o que costuma custar tempo no
[Remotion](adapters/remotion.md), em [Three.js / captura por navegador](adapters/threejs-browser.md),
em [Canvas e quadros em Python](adapters/canvas.md), no [Blender](adapters/blender.md) e no
[FFmpeg](adapters/ffmpeg.md), como corrigir e como provar a correção.
O método explicado em português está em [`docs/pt-BR/GUIA.md`](docs/pt-BR/GUIA.md).

## Usar com o Claude (recomendado)

O AMO é uma [skill do Claude](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview):
o repositório inteiro é a pasta da skill (`SKILL.md` na raiz).

**Claude Code**
```bash
# para todos os seus projetos
git clone https://github.com/copa30/amo-animation-engine-optimizer ~/.claude/skills/amo-animation-engine-optimizer
# ou só para um projeto
git clone https://github.com/copa30/amo-animation-engine-optimizer .claude/skills/amo-animation-engine-optimizer
```
Depois, na pasta do seu motor, peça: *"Use o AMO para medir e otimizar o meu render."*

**App do Claude**: compacte esta pasta em zip e adicione como skill personalizada (veja a documentação de skills da Anthropic).

O Claude identifica o motor, pergunta o comando de render, mede a linha de base, propõe otimizações
uma por vez, prova cada uma e monta o relatório. Ele pergunta antes de renders longos ou de mexer nos seus arquivos.
Ele responde em português se você escrever em português.

## Usar sem o Claude

Requisitos: Python 3.8+ e ffmpeg/ffprobe no PATH. Nenhum pacote pip.

```bash
python scripts/amo.py detect
python scripts/amo.py bench --label baseline --runs 3 --output out.mp4 -- npm run render
python scripts/amo.py ref --label baseline --source out.mp4
# ...mude uma coisa...
python scripts/amo.py bench --label jpeg-frames --runs 3 --output out.mp4 -- npm run render
python scripts/amo.py ref --label jpeg-frames --source out.mp4
python scripts/amo.py compare baseline jpeg-frames
python scripts/amo.py log --title "Quadros em JPEG" --run jpeg-frames --compare baseline__jpeg-frames --status kept
python scripts/amo.py report --title "Motor do meu canal" --episode-frames 16200 --lang pt
```

Teste o ciclo inteiro em cerca de um minuto com o exemplo incluído:
```bash
cd examples/tiny-engine && bash run-demo.sh      # Windows: run-demo.bat
```

### Números melhores com duas linhas de log

Se o seu motor imprimir estas linhas, o AMO também mostra o P95 por quadro e para onde vai o tempo:
```
AMO_FRAME 12.4          # uma vez por quadro, em milissegundos
AMO_STAGE encode 8210   # por etapa, em milissegundos (somados)
```

## Princípios

- **Medir primeiro, uma mudança por vez.**
- **Os pixels são o contrato.** Mudanças que alteram a imagem são revertidas ou registradas como intencionais.
- **Resultado honesto.** Ganho abaixo de ~5% ou dentro do ruído é reportado como "já estava bem otimizado".
- **Todo número tem máquina.** O relatório sempre mostra CPU e GPU.

## Próximos passos

- Documentação e relatório em chinês simplificado (zh-CN) — contribuições são bem-vindas.
- Mais adaptadores (Manim, Motion Canvas em detalhe, After Effects / aerender, scripts do DaVinci).
- Exportar o relatório como imagem/vídeo para postar.

## Quer que alguém faça por você?

Auditoria de otimização para canais e estúdios (medir, otimizar, relatório) — contato: https://x.com/andre_copati.

## Licença

[MIT](LICENSE) © André Simões Copati
