"""Gerador de artes do @socialmediaj.

Lê um arquivo YAML de conteudo/ e gera, em saida/<slug>/:
  - um PNG por tela (1080 x 1350, padrão de carrossel do Instagram);
  - carrossel.pdf, com uma página por tela, para importar no Canva;
  - previa.png, uma grade com todas as telas.

Identidade (paleta JL): azul-marinho, branco, cinza, prata e um azul de destaque.
Títulos em Lora, textos em Inter.

Uso:
    python gerador/gerar.py conteudo/2026-12-02-barbearia.yml
"""
from __future__ import annotations

import asyncio
import base64
import html
import io
import pathlib
import re
import sys

import yaml
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

RAIZ = pathlib.Path(__file__).resolve().parent.parent
CHROME = "/usr/bin/google-chrome"
LORA = "/usr/share/fonts/truetype/google-fonts/Lora-Variable.ttf"

LARGURA, ALTURA = 1080, 1350

NAVY = "#0F1E33"
LIGHT = "#F2F3F5"
ACCENT = "#2F6BEA"
ACCENT_ON_NAVY = "#8DB2FF"
SILVER = "#B9C1CC"
MUTED = "#4A5565"

TRACO = 'fill="none" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"'
ICONES = {
    "catalogo": f'<svg viewBox="0 0 120 120" {TRACO} stroke="{NAVY}"><rect x="14" y="14" width="40" height="40" rx="6"/><rect x="66" y="14" width="40" height="40" rx="6"/><rect x="14" y="66" width="40" height="40" rx="6"/><rect x="66" y="66" width="40" height="40" rx="6"/></svg>',
    "agenda": f'<svg viewBox="0 0 120 120" {TRACO} stroke="{NAVY}"><rect x="14" y="22" width="92" height="84" rx="10"/><line x1="14" y1="46" x2="106" y2="46"/><line x1="38" y1="12" x2="38" y2="30"/><line x1="82" y1="12" x2="82" y2="30"/><line x1="46" y1="62" x2="74" y2="90"/><line x1="74" y1="62" x2="46" y2="90"/></svg>',
    "local": f'<svg viewBox="0 0 120 120" {TRACO} stroke="{NAVY}"><path d="M60 110 C60 110 22 70 22 46 a38 38 0 0 1 76 0 c0 24 -38 64 -38 64z"/><path d="M50 38 a10 10 0 1 1 14 9 c-3 2 -4 4 -4 8"/><circle cx="60" cy="66" r="1.5" fill="{NAVY}"/></svg>',
    "check": f'<svg viewBox="0 0 120 120" {TRACO} stroke="{ACCENT_ON_NAVY}"><circle cx="60" cy="60" r="46"/><path d="M38 61 l15 15 l30 -32"/></svg>',
}

CSS = f"""
@page {{ size: {LARGURA}px {ALTURA}px; margin: 0; }}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
html, body {{ width: {LARGURA}px; }}
body {{ font-family: 'Inter', sans-serif; -webkit-font-smoothing: antialiased; }}
.slide {{ position: relative; width: {LARGURA}px; height: {ALTURA}px; overflow: hidden; break-after: page; }}
.navy {{ background: {NAVY}; color: #fff; }}
.light {{ background: {LIGHT}; color: {NAVY}; }}
.eyebrow {{ font-size: 30px; font-weight: 500; }}
.navy .eyebrow {{ color: {ACCENT_ON_NAVY}; }}
.light .eyebrow {{ color: {ACCENT}; }}
em {{ font-style: normal; }}
.navy em {{ color: {ACCENT_ON_NAVY}; }}
.light em {{ color: {ACCENT}; }}
.rule {{ position: absolute; left: 96px; right: 96px; bottom: 150px; height: 2px; }}
.navy .rule {{ background: #2C3A4F; }}
.light .rule {{ background: #DADDE2; }}
.footer {{ position: absolute; left: 96px; right: 96px; bottom: 92px; display: flex;
          justify-content: space-between; font-size: 26px; font-weight: 500; }}
.navy .footer {{ color: {SILVER}; }}
.light .footer {{ color: {MUTED}; }}

.cover-big {{ position: absolute; right: -40px; bottom: 175px; height: 660px; }}
.cover-wrap {{ position: absolute; left: 96px; right: 96px; top: 150px; }}
.cover-wrap h1 {{ font-family: 'Lora', serif; font-weight: 600; font-size: 100px; line-height: 1.06;
                 letter-spacing: -0.01em; margin-top: 44px; max-width: 880px; }}
.cover-wrap .sub {{ font-size: 40px; color: {SILVER}; margin-top: 44px; }}

.err-num {{ position: absolute; left: 88px; top: 96px; font-family: 'Lora', serif; font-weight: 700;
           font-size: 300px; line-height: 1; color: {ACCENT}; }}
.err-icon {{ position: absolute; right: 96px; top: 150px; width: 150px; height: 150px; }}
.err-wrap {{ position: absolute; left: 96px; right: 96px; top: 430px; bottom: 170px;
             display: flex; flex-direction: column; justify-content: center; }}
.err-wrap h2 {{ font-family: 'Lora', serif; font-weight: 600; font-size: 92px; line-height: 1.06;
               letter-spacing: -0.01em; margin-top: 28px; }}
.err-wrap p {{ font-size: 46px; line-height: 1.42; color: {MUTED}; margin-top: 48px; max-width: 880px; }}

.fix-wrap {{ position: absolute; left: 96px; right: 96px; top: 110px; bottom: 170px;
             display: flex; flex-direction: column; justify-content: center; }}
.fix-icon {{ width: 130px; height: 130px; margin-bottom: 56px; }}
.fix-wrap h2 {{ font-family: 'Lora', serif; font-weight: 500; font-size: 82px; line-height: 1.16; margin-top: 36px; }}

.cta-wrap {{ position: absolute; left: 96px; right: 96px; top: 110px; bottom: 170px;
             display: flex; flex-direction: column; justify-content: center; }}
.cta-wrap h2 {{ font-family: 'Lora', serif; font-weight: 600; font-size: 100px; line-height: 1.06; margin-top: 40px; }}
.cta-wrap p {{ font-size: 42px; line-height: 1.42; color: {SILVER}; margin-top: 44px; max-width: 860px; }}
.comment {{ margin-top: 80px; display: flex; align-items: center; gap: 28px; background: #fff; color: {NAVY};
           border-radius: 999px; padding: 26px 36px; width: 820px; }}
.comment .avatar {{ width: 64px; height: 64px; border-radius: 50%; background: {SILVER}; flex: none; }}
.comment .kw {{ font-size: 44px; font-weight: 700; letter-spacing: 0.02em; color: {ACCENT}; flex: 1; }}
.comment .send {{ font-size: 32px; font-weight: 600; color: {ACCENT}; }}
"""

CURTAS = re.compile(r"(?<![\w&])(\w{1,2}) (?=\S)")


def tipografia(texto: str, titulo: bool = False) -> str:
    """Escapa o texto, troca *trecho* por destaque e evita palavra sozinha na linha."""
    t = html.escape(str(texto).strip())
    t = re.sub(r"\*(.+?)\*", r"<em>\1</em>", t)
    if titulo:
        # palavra final curta não fica sozinha na última linha
        partes = t.rsplit(" ", 1)
        ultima = re.sub(r"<[^>]+>", "", partes[-1])
        if len(partes) == 2 and len(ultima) <= 8 and len(t.split(" ")) >= 3:
            t = partes[0] + " " + partes[1]
    # artigos e preposições de até 2 letras grudam na palavra seguinte
    t = CURTAS.sub(lambda m: m.group(1) + " ", t)
    return t


def numero_contornado(numero: str) -> str:
    """Desenha o numeral grande da capa como imagem (vira imagem também no PDF do Canva)."""
    fonte = ImageFont.truetype(LORA, 900)
    try:
        fonte.set_variation_by_name("Bold")
    except Exception:
        pass
    esq, topo, dir_, base = fonte.getbbox(numero, stroke_width=4)
    img = Image.new("RGBA", (dir_ - esq + 20, base - topo + 20), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((10 - esq, 10 - topo), numero, font=fonte, fill=(0, 0, 0, 0),
                             stroke_width=4, stroke_fill=(141, 178, 255, 70))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def rodape(i: int, total: int, esquerda: str = "@socialmediaj", direita: str | None = None) -> str:
    direita = direita or f"{i}/{total}"
    return f'<div class="rule"></div><div class="footer"><span>{esquerda}</span><span>{direita}</span></div>'


def tela(i: int, total: int, s: dict) -> str:
    tipo = s["tipo"]
    if tipo == "capa":
        fundo = ""
        if s.get("numero_fundo"):
            fundo = f'<img class="cover-big" src="{numero_contornado(str(s["numero_fundo"]))}">'
        return (f'<div class="slide navy">{fundo}<div class="cover-wrap">'
                f'<div class="eyebrow">{tipografia(s["sobretitulo"])}</div>'
                f'<h1>{tipografia(s["titulo"], True)}</h1>'
                f'<div class="sub">{tipografia(s.get("subtitulo", ""))}</div></div>'
                f'{rodape(i, total, direita="Arraste para o lado →")}</div>')
    if tipo == "erro":
        return (f'<div class="slide light"><div class="err-num">{s["n"]}</div>'
                f'<div class="err-icon">{ICONES[s["icone"]]}</div>'
                f'<div class="err-wrap"><div class="eyebrow">Erro {s["n"]}</div>'
                f'<h2>{tipografia(s["titulo"], True)}</h2><p>{tipografia(s["texto"])}</p></div>'
                f'{rodape(i, total)}</div>')
    if tipo == "correcao":
        return (f'<div class="slide navy"><div class="fix-wrap"><div class="fix-icon">{ICONES["check"]}</div>'
                f'<div class="eyebrow">Como corrigir o erro {s["n"]}</div>'
                f'<h2>{tipografia(s["texto"], True)}</h2></div>{rodape(i, total)}</div>')
    if tipo == "chamada":
        return (f'<div class="slide navy"><div class="cta-wrap">'
                f'<div class="eyebrow">{tipografia(s["sobretitulo"])}</div>'
                f'<h2>{tipografia(s["titulo"], True)}</h2><p>{tipografia(s["texto"])}</p>'
                f'<div class="comment"><span class="avatar"></span>'
                f'<span class="kw">{html.escape(s["palavra"])}</span><span class="send">Publicar</span></div></div>'
                f'{rodape(i, total, direita="Método MOVE")}</div>')
    raise ValueError(f"tipo de tela desconhecido: {tipo}")


def documento(corpo: str) -> str:
    return ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
            f"<style>{CSS}</style></head><body>{corpo}</body></html>")


async def gerar(arquivo: pathlib.Path) -> pathlib.Path:
    dados = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    telas = dados["telas"]
    total = len(telas)
    destino = RAIZ / "saida" / dados["slug"]
    destino.mkdir(parents=True, exist_ok=True)
    blocos = [tela(i, total, s) for i, s in enumerate(telas, start=1)]

    async with async_playwright() as p:
        navegador = await p.chromium.launch(executable_path=CHROME)
        pagina = await navegador.new_page(viewport={"width": LARGURA, "height": ALTURA}, device_scale_factor=1)
        pngs = []
        for i, bloco in enumerate(blocos, start=1):
            await pagina.set_content(documento(bloco), wait_until="load")
            await pagina.evaluate("document.fonts.ready")
            caminho = destino / f"{i:02d}.png"
            await pagina.screenshot(path=str(caminho))
            pngs.append(caminho)
        await pagina.set_content(documento("".join(blocos)), wait_until="load")
        await pagina.evaluate("document.fonts.ready")
        await pagina.pdf(path=str(destino / "carrossel.pdf"), width=f"{LARGURA}px", height=f"{ALTURA}px",
                         print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        await navegador.close()

    lw, la, vao, colunas = 360, 450, 24, 4
    linhas = -(-total // colunas)
    grade = Image.new("RGB", (colunas * lw + (colunas + 1) * vao, linhas * la + (linhas + 1) * vao), "#D9DDE3")
    for idx, caminho in enumerate(pngs):
        im = Image.open(caminho).convert("RGB").resize((lw, la), Image.LANCZOS)
        r, c = divmod(idx, colunas)
        grade.paste(im, (vao + c * (lw + vao), vao + r * (la + vao)))
    grade.save(destino / "previa.png", optimize=True)
    return destino


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("uso: python gerador/gerar.py conteudo/<arquivo>.yml")
    for nome in sys.argv[1:]:
        pasta = asyncio.run(gerar(pathlib.Path(nome)))
        print(f"ok: {pasta.relative_to(RAIZ)}")
