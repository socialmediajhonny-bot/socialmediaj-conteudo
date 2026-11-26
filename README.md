# socialmediaj-conteudo

Artes do Instagram [@socialmediaj](https://www.instagram.com/socialmediaj/) geradas em código, sempre na mesma identidade visual.

## Como funciona

1. Cada post tem um arquivo de textos em `conteudo/` (`AAAA-MM-DD-tema.yml`), com a legenda e as telas.
2. O gerador transforma esse arquivo em artes prontas:

   ```
   python gerador/gerar.py conteudo/2026-12-02-barbearia.yml
   ```

3. O resultado fica em `saida/<slug>/`: um PNG por tela (1080 × 1350), `carrossel.pdf` para importar no Canva e `previa.png` com todas as telas.

## Identidade visual (paleta JL)

| Uso | Cor |
| --- | --- |
| Fundo escuro | `#0F1E33` (azul-marinho) |
| Fundo claro | `#F2F3F5` |
| Destaque em fundo claro | `#2F6BEA` |
| Destaque em fundo escuro | `#8DB2FF` |
| Texto secundário | `#4A5565` e `#B9C1CC` (prata) |

Títulos em Lora; textos em Inter. Pouca caixa-alta, nada de cores sobrando.

## Tipos de tela

- `capa`: sobretítulo, título, subtítulo e numeral grande de fundo (opcional).
- `erro`: número, ícone (`catalogo`, `agenda`, `local`), título e texto.
- `correcao`: texto com destaque marcado entre `*asteriscos*`.
- `chamada`: título, texto e a palavra-chave dentro de uma caixa de comentário.

## Dependências

```
pip install -r requirements.txt
```

O gerador usa o Google Chrome instalado em `/usr/bin/google-chrome` e as fontes Lora e Inter instaladas no sistema.

## Regra de privacidade

Este repositório é público. Diagnósticos de negócios reais e qualquer dado de prospect **não** entram aqui.
