# Guia do método AMO (português)

Este guia explica o método para pessoas. A skill (`SKILL.md`) contém as mesmas regras, escritas para o Claude seguir.

## A ideia em uma frase

Toda otimização vem com prova: um número medido antes e depois, na mesma máquina, e a confirmação
quadro a quadro de que a imagem continua igual (ou de que a mudança foi intencional).

## O ciclo

1. **Detectar** o motor e a máquina (`amo detect`). A GPU entra em todo relatório.
2. **Medir a linha de base** com o comando de render que você realmente usa (`amo bench --label baseline`).
   Use um trecho representativo de 10 a 30 segundos durante os testes e confirme no episódio inteiro no final.
3. **Travar a referência** (`amo ref`). Renderize a linha de base duas vezes e compare as duas.
   Se não der IDÊNTICO, o motor tem estado escondido: animação que depende do relógio, aleatoriedade sem
   semente, arquivo que carrega atrasado, ou um quadro que depende do anterior. Corrigir isso vem primeiro,
   porque é o que permite render em pedaços, cache e prova.
4. **Planejar** as otimizações pela ordem de ganho esperado, usando o adaptador do seu motor.
5. **Aplicar uma mudança por vez**, medir e comparar (`amo bench`, `amo ref`, `amo compare`).
6. **Decidir e registrar** (`amo log`): manter, reverter, ou aceitar como mudança intencional.
   Resultados negativos também entram no relatório.
7. **Gerar o relatório** (`amo report`).

## O que costuma dar mais ganho

- Trocar screenshot por leitura direta dos pixels, enviando os quadros crus para o ffmpeg.
- Fazer cada quadro depender só do seu número (tempo = quadro ÷ fps), sem relógio real.
- Guardar em cache o que não muda entre quadros (fundo, texto, geometria, assets).
- Renderizar em pedaços em paralelo quando a máquina tem folga, e juntar sem recodificar.
- Re-renderizar só os pedaços que mudaram.
- Codificar uma vez só, no final.
- Trocar a revisão visual de dezenas de imagens por `amo compare`, o que economiza muitos tokens de IA.

## Como ler o veredito do `compare`

- **IDÊNTICO**: os mesmos valores de pixel em todos os quadros comparados.
- **VISUALMENTE IGUAL**: pequenas diferenças, todos os quadros acima do limite de PSNR (padrão 50 dB).
- **MUDOU**: algum quadro abaixo do limite. O AMO salva imagens de diferença dos piores quadros.
- **INCOMPATÍVEL**: número de quadros ou resolução diferentes.

Mudanças de codificador (preset, CRF, codificador por hardware) sempre mudam os pixels decodificados.
Para provar o conteúdo, compare versões sem perda (sequência PNG) e avalie o codificador à parte.

## Honestidade

- Ganho abaixo de ~5% ou dentro da variação entre execuções: "já estava bem otimizado".
- Nunca prometa o mesmo ganho em outra máquina. GPU dedicada pode ganhar mais ou menos.
- Estimativas (como economia de tokens) aparecem como estimativas.
