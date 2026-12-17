# socialmediaj-conteudo

Artes do Instagram [@socialmediaj](https://www.instagram.com/socialmediaj/) geradas em código, sempre na mesma identidade visual.

## Como funciona

1. Cada post tem um arquivo de textos em `conteudo/` (`AAAA-MM-DD-tema.yml`), com a legenda e as telas.
2. As fotos do post (geradas no ChatGPT) ficam em `imagens/<slug>/`, em JPG. Se uma foto faltar, o gerador desenha o quadro no lugar.
3. O gerador transforma esse arquivo em artes prontas:

   ```
   python gerador/gerar.py conteudo/2026-12-02-barbearia.yml
   ```

4. O resultado fica em `saida/<slug>/`: um PNG por tela (1080 × 1350), `carrossel.pdf` para importar no Canva e `previa.png` com todas as telas. Se a capa tiver uma alternativa, ela sai em `01-opcao-b.png`.

## Identidade visual (paleta JL)

| Uso | Cor |
| --- | --- |
| Fundo escuro | `#0F1E33` (azul-marinho) |
| Fundo claro | `#F2F3F5` |
| Destaque | `#2F6BEA` (caixa azul com texto branco) |
| Destaque em fundo escuro | `#8DB2FF` |
| Erro (marcas à caneta, carimbo) | `#FF4D4F` |
| Texto secundário | `#4A5565` e `#B9C1CC` (prata) |

- Títulos em Inter Display Black, grandes, com a palavra-chave marcada entre `[colchetes]` no YAML.
- Textos em Inter; Lora itálico só em detalhes (subtítulo da capa).
- Anotações "à mão" em Caveat (`fontes/`, licença OFL): círculos, setas e notas.
- Erro em fundo escuro com marcas vermelhas; "Faça assim" em fundo claro com marcas azuis.
- Toda tela de app é fictícia (@suabarbearia) e leva a etiqueta "exemplo fictício".

## Tipos de tela

- `capa`: `rotulo`, `titulo`, `subtitulo` e `estilo`:
  - `celular`: perfil desenhado num celular, com os erros circulados;
  - `foto`: foto de fundo (`foto: nome-do-arquivo`, sem `.jpg`);
  - `foto_celular`: os dois.

  Com `alternativa`, o gerador faz uma segunda versão da capa para comparar. Na capa com foto:
  - `foto_posicao: {largura, x, y}` enquadra a foto;
  - `baloes` põe balões de conversa (`lado: ele` ou `eu`, `texto`, `hora`);
  - `baloes_topo` define a altura dos balões.

  Na capa `celular`:
  - `celular: {left, top, escala}` muda o lugar e o tamanho do celular;
  - `circulos` escolhe o que ganha círculo vermelho (`bio-l1`, `bio-capa`, `linha1`);
  - `notas` troca as notas à mão (`texto` com `\n`, `alvo`, `left`, `top`, e opcionais `de`, `ate`, `rot`, `cor`).
- `erro` e `correcao`: `n`, `titulo`, `texto` e `exemplo`, que é a tela de app desenhada:
  - `grade_catalogo`, `grade_variada`;
  - `direct_sem_resposta`, `bio_com_link`;
  - `busca_maps`, `ficha_google`.
- `recurso` (série Modelo Pronto): `n`, `fundo` (`claro` ou `escuro`), `titulo`, `texto`, `onde` (linha "Onde fica") e `exemplo`.
  `etiqueta` troca o texto do selo ("Recurso 1" vira, por exemplo, "Linha 1" ou "Antes e depois"). Exemplos:
  - `etiquetas_whatsapp`, `respostas_rapidas`, `catalogo_servicos`;
  - `mensagem_ausencia`, `link_curto`;
  - bio em 3 linhas (21/12): `bio_passo` (com `linha`, `lado` e `nota`, e `nota_pos` opcional),
    `bio_antes_depois`, `bio_molde` e `bios_exemplos`.
- `chamada`: `rotulo`, `titulo`, `texto`, `palavra` (vai na caixa de comentário) e `ganhos` (lista com check).

No YAML, `imagens: <pasta>` usa as fotos de outra pasta de `imagens/` (por exemplo, o banco de fotos de barbearia de 02/12).

## Reels de tela (Perfil na Mesa)

```
python gerador/reel.py conteudo/2026-12-04-perfil-na-mesa-0.yml
```

O YAML de Reel (`formato: reel`) aponta para uma captura do perfil analisado (`imagem`, PNG recortado da página do Instagram) e para a narração (`audio`, WAV da voz de IA). A partir daí:

- `falas`: a narração em trechos, na ordem. `legenda` quebra cada trecho nos pedaços que aparecem na tela, com `[destaque]`.
- `titulos`: o título do topo de cada cena (`{1}` vira o número do erro num selo vermelho).
- `camera`: onde o quadro olha na captura (`x`, `y`) e o zoom (`z`), com transição suave entre os pontos.
- `foco`: área acesa enquanto o resto escurece (`caixa`, `a`).
- `marcas`: círculos à caneta (`alvo`) e notas à mão (`pos`), cada um com hora para entrar e sair.
- `muda`: cartão com os itens que entram junto com a fala. `chamada`: tela final com a palavra-chave.

Os tempos (`s4`, `s4.fim`, `s4+0.3`) vêm do próprio áudio: o gerador acha as pausas e encaixa cada fala pela contagem de sílabas. Se o encaixe errar uma fala, `ini` e `fim` no YAML corrigem à mão.

Sai em `saida/<slug>/`: `reel.mp4` (1080 × 1920, 30 fps, com a narração normalizada em −16 LUFS), `capa.png` (título dentro do recorte 3:4 da grade), `previa.png` (um quadro a cada 1,5 s) e `legenda.txt`. Com `--quadros 0,5,9.5` gera só esses quadros em PNG, para conferir.

## Reels de texto

```
python gerador/reel_texto.py conteudo/2026-11-30-apresentacao.yml
```

Frases em sequência sobre fotos e cartões, com a mesma narração de IA e as mesmas legendas sincronizadas dos Reels de tela. As cenas (`cenas` no YAML) podem ser `foto_texto`, `cartao`, `galeria`, `whatsapp`, `lista` e `chamada`; o cabeçalho do arquivo `gerador/reel_texto.py` descreve cada uma. Além dos tempos de sempre, `s5:ótica` marca quando a palavra "ótica" começa dentro da fala s5. As fotos ficam em `imagens/<slug>/` (`pasta_fotos`).

## Dependências

```
pip install -r requirements.txt
```

O gerador usa o Google Chrome instalado em `/usr/bin/google-chrome`, as fontes Inter, Inter Display, Lora e Noto Color Emoji instaladas no sistema e a Caveat da pasta `fontes/`.

## Regra de privacidade

Este repositório é público. Diagnósticos de negócios reais e qualquer dado de prospect **não** entram aqui.

Nos Reels, a captura de perfil só entra em `imagens/` depois de borrar o que identifica cliente (post em collab, destaque "Clientes"). As capturas cruas ficam fora do repositório.
