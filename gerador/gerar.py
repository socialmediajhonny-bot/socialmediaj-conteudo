"""Gerador de artes do @socialmediaj (v2).

Lê um arquivo YAML de conteudo/ e gera, em saida/<slug>/:
  - um PNG por tela (1080 x 1350, padrão de carrossel do Instagram);
  - carrossel.pdf, com uma página por tela, para importar no Canva;
  - previa.png, uma grade com todas as telas.

Identidade (paleta JL): azul-marinho, claro, azul de destaque e prata.
Títulos em Inter Display Black, apoio em Lora itálico, anotações "à mão" em Caveat.

Cada tela interna traz um "exemplo": uma tela de app desenhada em HTML (grade de posts,
Direct, bio, busca no Maps, ficha no Google). Tudo é fictício (@suabarbearia).
Elementos com data-circulo ganham um círculo feito à caneta; notas com data-seta ganham
uma seta até o alvo. Os dois são desenhados no navegador, depois que a página monta.

Uso:
    python gerador/gerar.py conteudo/2026-12-02-barbearia.yml
"""
from __future__ import annotations

import asyncio
import base64
import html
import io
import pathlib
import random
import re
import sys

import yaml
from PIL import Image
from playwright.async_api import async_playwright

RAIZ = pathlib.Path(__file__).resolve().parent.parent
CHROME = "/usr/bin/google-chrome"
FONTE_MAO = RAIZ / "fontes" / "Caveat-Variable.ttf"

LARGURA, ALTURA = 1080, 1350

NAVY = "#0F1E33"
LIGHT = "#F2F3F5"
ACCENT = "#2F6BEA"
ACCENT_ON_NAVY = "#8DB2FF"
SILVER = "#B9C1CC"
MUTED = "#4A5565"
RED = "#FF4D4F"

IMAGENS = RAIZ / "imagens"
PASTA_FOTOS: pathlib.Path | None = None
_FOTOS: dict[str, str] = {}


def foto(nome: str | None) -> str | None:
    """Foto imagens/<slug>/<nome>.jpg como data URI, ou None se não houver (o desenho entra no lugar)."""
    if not nome or PASTA_FOTOS is None:
        return None
    caminho = PASTA_FOTOS / f"{nome}.jpg"
    if not caminho.exists():
        return None
    if nome not in _FOTOS:
        _FOTOS[nome] = "data:image/jpeg;base64," + base64.b64encode(caminho.read_bytes()).decode()
    return _FOTOS[nome]


# ---------------------------------------------------------------- recursos

def ruido(claro: bool) -> str:
    """Textura de grão em PNG (data URI), para tirar a cara de fundo chapado."""
    rnd = random.Random(7)
    img = Image.new("RGBA", (180, 180))
    px = img.load()
    for y in range(180):
        for x in range(180):
            v = rnd.randint(0, 255)
            px[x, y] = (0, 0, 0, int(v * 0.045)) if claro else (255, 255, 255, int(v * 0.05))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def svg(paths: str, sw: float = 4) -> str:
    return (f'<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round">{paths}</svg>')


IC = {
    "tesoura": svg('<circle cx="19" cy="47" r="8"/><circle cx="45" cy="47" r="8"/><path d="M24 41 L46 9"/><path d="M40 41 L18 9"/>'),
    "maquina": svg('<rect x="21" y="18" width="22" height="38" rx="8"/><path d="M21 27 h22"/><path d="M23 10 v8 M28 10 v8 M32 10 v8 M36 10 v8 M41 10 v8"/>'),
    "pessoa": svg('<circle cx="32" cy="22" r="10"/><path d="M13 55 c2-11 9-17 19-17 s17 6 19 17"/>'),
    "cadeira": svg('<path d="M22 8 h20 v20 h-20z"/><path d="M15 28 h34 v9 h-34z"/><path d="M15 28 v-7 M49 28 v-7"/><path d="M32 37 v13"/><path d="M21 55 h22"/>'),
    "estrela": svg('<path d="M32 8 l7.2 14.6 16.1 2.3 -11.6 11.4 2.7 16 -14.4 -7.6 -14.4 7.6 2.7 -16 -11.6 -11.4 16.1 -2.3z"/>'),
    "agenda": svg('<rect x="10" y="14" width="44" height="40" rx="6"/><path d="M10 26 h44 M22 8 v10 M42 8 v10"/><path d="M22 39 l6 6 12 -12"/>'),
    "telefone": svg('<path d="M22 10 l7 1 4 11 -6 5 c3 7 8 12 15 15 l5 -6 11 4 1 7 c0 4-3 7-7 7 C31 54 10 33 10 18 c0-4 3-8 8-8z"/>'),
    "rota": svg('<path d="M32 5 L59 32 L32 59 L5 32 Z"/><path d="M24 40 v-9 h15 M33 24 l7 7 -7 7"/>'),
    "globo": svg('<circle cx="32" cy="32" r="23"/><path d="M9 32 h46 M32 9 c-9 8-9 38 0 46 M32 9 c9 8 9 38 0 46"/>'),
    "check": svg('<path d="M13 33 l12 12 l26 -27"/>', sw=7),
    "xis": svg('<path d="M18 18 L46 46 M46 18 L18 46"/>', sw=7),
    "voltar": svg('<path d="M38 12 L18 32 L38 52"/>', sw=5),
    "grade": svg('<rect x="10" y="10" width="44" height="44" rx="5"/><path d="M10 25 h44 M10 39 h44 M25 10 v44 M39 10 v44"/>'),
    "reels": svg('<rect x="10" y="10" width="44" height="44" rx="11"/><path d="M10 23 h44 M23 10 l7 13 M37 10 l7 13"/><path d="M28 31 v13 l11 -6.5z"/>'),
    "marcado": svg('<rect x="12" y="12" width="40" height="40" rx="7"/><circle cx="32" cy="28" r="7"/><path d="M20 50 c3-7 7-10 12-10 s9 3 12 10"/>'),
    "lupa": svg('<circle cx="28" cy="28" r="15"/><path d="M39 39 L54 54"/>', sw=5),
    "mais": svg('<circle cx="14" cy="32" r="3.5" fill="currentColor"/><circle cx="32" cy="32" r="3.5" fill="currentColor"/><circle cx="50" cy="32" r="3.5" fill="currentColor"/>'),
    "aviao": svg('<path d="M56 8 L8 28 L28 34 L34 56 Z M28 34 L56 8"/>'),
    "engrenagem": svg('<circle cx="32" cy="32" r="9"/><path d="M32 6 v9 M32 49 v9 M6 32 h9 M49 32 h9 M13.6 13.6 l6.4 6.4 M44 44 l6.4 6.4 M13.6 50.4 l6.4 -6.4 M44 20 l6.4 -6.4"/>'),
    "camera": svg('<rect x="8" y="18" width="48" height="34" rx="7"/><circle cx="32" cy="35" r="10"/><path d="M22 18 l4-7 h12 l4 7"/>', sw=5),
    "oculos": svg('<circle cx="19" cy="36" r="10"/><circle cx="45" cy="36" r="10"/><path d="M29 34 c2-2.5 4-2.5 6 0"/><path d="M9.5 32 L4 23 M54.5 32 L60 23"/>'),
    "loja": svg('<path d="M8 26 h48 l-5-14 h-38z"/><path d="M13 26 v26 h38 v-26"/><path d="M27 52 v-14 h10 v14"/>'),
    "receita": svg('<path d="M18 8 h20 l10 10 v38 h-30z"/><path d="M38 8 v10 h10"/><path d="M24 32 h16 M24 41 h16"/>'),
    "coracao": svg('<path d="M32 53 C15 42 9 33 9 24 a11.5 11.5 0 0 1 23 -4 a11.5 11.5 0 0 1 23 4 c0 9 -6 18 -23 29z"/>'),
    "balao": svg('<path d="M54 30 c0 12 -10 22 -23 22 c-4 0 -8 -1 -11 -3 l-10 3 3 -9 c-2 -4 -3 -8 -3 -13 c0 -12 10 -22 22 -22 s22 10 22 22z"/>'),
    "talher": svg('<path d="M16 8 v15 c0 5 3 8 7 8 s7 -3 7 -8 v-15 M23 8 v48"/><path d="M46 56 V8 c-7 4 -10 13 -10 22 c0 4 4 6 10 6"/>'),
}

TONS = {
    "quente": "radial-gradient(circle at 28% 22%, rgba(255,196,128,.42), rgba(255,196,128,0) 58%), linear-gradient(155deg, #4b3527 0%, #1c1410 100%)",
    "quente2": "radial-gradient(circle at 72% 30%, rgba(255,180,110,.36), rgba(255,180,110,0) 55%), linear-gradient(200deg, #3d2b20 0%, #17110d 100%)",
    "azul": f"radial-gradient(circle at 70% 20%, rgba(141,178,255,.6), rgba(141,178,255,0) 60%), linear-gradient(160deg, {ACCENT} 0%, #163a8c 100%)",
    "navy": f"radial-gradient(circle at 30% 20%, rgba(141,178,255,.25), rgba(141,178,255,0) 60%), linear-gradient(160deg, #1f375c 0%, {NAVY} 100%)",
    "dourado": "radial-gradient(circle at 30% 25%, rgba(255,230,160,.55), rgba(255,230,160,0) 60%), linear-gradient(160deg, #a77b3c 0%, #4a3318 100%)",
}

CURTAS = re.compile(r"(?<![\w&;])(\w{1,2}) (?=\S)")


def texto(t: str, titulo: bool = False) -> str:
    """Escapa o texto, transforma [trecho] em destaque e cola palavras curtas na seguinte.

    Em títulos, a última palavra curta vai junto com a anterior, para não ficar sozinha na linha.
    """
    s = html.escape(str(t).strip())
    s = re.sub(r"\[(.+?)\]", r"<mark>\1</mark>", s)
    if titulo:
        partes = s.split(" ")
        if len(partes) >= 3 and len(re.sub(r"<[^>]+>", "", partes[-1])) <= 6:
            s = " ".join(partes[:-2]) + " " + partes[-2] + "\u00a0" + partes[-1]
    return CURTAS.sub(lambda m: m.group(1) + "\u00a0", s)


# ---------------------------------------------------------------- peças de app (fictícias)

def bloco(icone: str, tom: str, rotulo: str | None = None, id_: str | None = None,
          circulo: str | None = None, miolo: str | None = None, imagem: str | None = None) -> str:
    ida = f' id="{id_}"' if id_ else ""
    cir = f' data-circulo="{circulo}" data-pad="10"' if circulo else ""
    rot = f'<span class="rot">{html.escape(rotulo)}</span>' if rotulo else ""
    url = foto(imagem)
    if url:
        return f'<div class="bloco com-foto"{ida}{cir} style="background:#1c1410 url({url}) center/cover">{rot}</div>'
    dentro = miolo if miolo is not None else IC[icone]
    return f'<div class="bloco"{ida}{cir} style="background:{TONS[tom]}">{dentro}{rot}</div>'


def bloco_antes_depois(antes: str | None = None, depois: str | None = None) -> str:
    ua, ud = foto(antes), foto(depois)
    if ua and ud:
        return (f'<div class="bloco ad com-foto"><div class="a" style="background:#1c1410 url({ua}) center/cover">'
                f'<span class="rot">antes</span></div><div class="d" style="background:#1c1410 url({ud}) center/cover">'
                '<span class="rot">depois</span></div></div>')
    return (f'<div class="bloco ad"><div class="a">{IC["pessoa"]}<span class="rot">antes</span></div>'
            f'<div class="d">{IC["pessoa"]}<span class="rot">depois</span></div></div>')


def avatar(classe: str = "avatar") -> str:
    return f'<div class="{classe}"><div>{IC["tesoura"]}</div></div>'


def status_bar() -> str:
    icones = ('<svg viewBox="0 0 72 16" height="15" fill="#0B0F16">'
              '<rect x="0" y="10" width="4" height="6" rx="1"/><rect x="6" y="7" width="4" height="9" rx="1"/>'
              '<rect x="12" y="4" width="4" height="12" rx="1"/><rect x="18" y="1" width="4" height="15" rx="1"/>'
              '<path d="M29 6 a13 13 0 0 1 18 0 l-2.2 2.3 a10 10 0 0 0 -13.6 0z M33 10 a7 7 0 0 1 10 0 l-5 5z"/>'
              '<rect x="51" y="2" width="17" height="12" rx="3" fill="none" stroke="#0B0F16" stroke-width="1.6"/>'
              '<rect x="53" y="4" width="11" height="8" rx="1.5"/><rect x="69" y="6" width="2.5" height="4" rx="1"/></svg>')
    return f'<div class="ig-status"><span>18:40</span>{icones}</div>'


def abas() -> str:
    return f'<div class="ig-tabs"><span class="on">{IC["grade"]}</span><span>{IC["reels"]}</span><span>{IC["marcado"]}</span></div>'


def cabecalho_perfil() -> str:
    return (f'<div class="ig-head">{avatar()}<div class="ig-stats">'
            '<div><b>128</b><span>publicações</span></div><div><b>312</b><span>seguidores</span></div>'
            '<div><b>180</b><span>seguindo</span></div></div></div>')


def celular(conteudo: str) -> str:
    return f'<div class="celular"><div class="tela">{conteudo}</div></div>'


def perfil_capa(circulos: tuple[str, ...] = ("bio-capa", "linha1"), folga: int = 0) -> str:
    """Perfil fictício da capa. circulos diz quais partes ganham círculo vermelho:
    bio-l1 (linha do serviço), bio-capa (linha "Agende pelo direct") e linha1 (primeira linha da grade).
    folga alarga os círculos das linhas da bio, em px."""
    def cir(id_: str, pad: int, pady: int) -> str:
        if id_ not in circulos:
            return ""
        if id_.startswith("bio"):
            pad, pady = pad + folga, pady + folga // 2
        return f' data-circulo="#FF4D4F" data-pad="{pad}" data-pady="{pady}"'

    cortes = [bloco("tesoura" if k % 2 == 0 else "maquina", "quente" if k % 3 else "quente2", imagem=f"cortes-{k + 1}")
              for k in range(9)]
    return ('<div class="ig">' + status_bar()
            + f'<div class="ig-nav"><span class="ic">{IC["voltar"]}</span><b>suabarbearia</b><span class="ic">{IC["mais"]}</span></div>'
            + cabecalho_perfil()
            + '<div class="ig-bio"><b>Sua Barbearia</b><span class="cat">Barbearia</span>'
            f'<span class="linha-alvo" id="bio-l1"{cir("bio-l1", 8, 0)}>✂️ Cortes masculinos</span>'
            f'<span class="linha-alvo" id="bio-capa"{cir("bio-capa", 8, 0)}>Agende pelo direct</span></div>'
            '<div class="ig-btns"><span class="azul">Seguir</span><span>Mensagem</span></div>'
            + abas()
            + f'<div class="ig-grid" id="linha1"{cir("linha1", 10, 4)}>{"".join(cortes[:3])}</div>'
            + f'<div class="ig-grid">{"".join(cortes[3:])}</div></div>')


def grade_catalogo(s: dict) -> str:
    rotulo = None if foto("cortes-1") else "corte"
    cortes = "".join(bloco("tesoura" if k % 2 == 0 else "maquina", "quente" if k % 3 else "quente2", rotulo,
                           imagem=f"cortes-{k + 1}") for k in range(9))
    return (f'<div class="solto" style="left:72px;top:20px"><div class="card" style="width:470px;zoom:1.42">'
            f'{abas()}<div class="ig-grid" id="g1">{cortes}</div></div></div>'
            '<div class="carimbo" style="left:170px;top:300px">Catálogo</div>'
            '<div class="nota vermelha" style="left:800px;top:70px;transform:rotate(-5deg)" '
            'data-seta="#g1" data-de="baixo" data-ate="dir">9 fotos<br>iguais.<br>E você?</div>')


def grade_variada(s: dict) -> str:
    azul = "#2F6BEA"
    tiles = [
        bloco("pessoa", "azul", "o barbeiro", id_="t-barbeiro", circulo=azul, imagem="barbearia-1"),
        bloco("tesoura", "quente", "corte", imagem="cortes-2"),
        bloco_antes_depois("barbearia-2", "cortes-5"),
        bloco("cadeira", "quente2", "o ambiente", id_="t-ambiente", circulo=azul, imagem="barbearia-3"),
        bloco("", "navy", "preço", miolo='<span class="preco">R$</span>'),
        bloco("maquina", "quente", "corte", imagem="cortes-3"),
        bloco("estrela", "dourado", "depoimento", imagem="barbearia-4"),
        bloco("tesoura", "quente2", "corte", imagem="cortes-7"),
        bloco("agenda", "azul", "agenda"),
    ]
    return (f'<div class="solto" style="left:350px;top:20px"><div class="card" style="width:470px;zoom:1.4">'
            f'{abas()}<div class="ig-grid">{"".join(tiles)}</div></div></div>'
            '<div class="nota azul" style="left:72px;top:96px;transform:rotate(-4deg)" '
            'data-seta="#t-barbeiro" data-de="baixo" data-ate="esq">1 em cada 3<br>mostra quem<br>atende</div>')


def direct_sem_resposta(s: dict) -> str:
    return ('<div class="solto" style="left:72px;top:20px"><div class="card dm" style="width:470px;zoom:1.6">'
            f'<div class="dm-topo"><span class="ic">{IC["voltar"]}</span>{avatar("mini")}'
            '<div class="dm-nome"><b>suabarbearia</b><small>Ativo há 2 dias</small></div></div>'
            '<div class="dm-corpo"><div class="dm-hora">Ontem, 10:12</div>'
            '<div class="bolha eu">Oi! Tem horário hoje às 18h?</div>'
            '<div class="bolha eu">Quanto tá o corte + barba?</div>'
            '<div class="dm-hora">Hoje, 09:03</div>'
            '<div class="bolha eu">Alguém? 😕</div>'
            '<div class="dm-visto" id="visto">Visto</div></div>'
            f'<div class="dm-campo"><span class="cam">{IC["camera"]}</span><span>Mensagem...</span></div></div></div>'
            '<div class="carimbo menor" style="left:96px;top:500px">Sem resposta</div>'
            '<div class="nota vermelha" style="left:640px;top:700px;transform:rotate(-4deg)" '
            'data-seta="#visto" data-de="cima" data-ate="baixo">foi pra barbearia<br>do lado</div>')


def bio_com_link(s: dict) -> str:
    azul = "#2F6BEA"
    return ('<div class="solto" style="left:300px;top:20px"><div class="card" style="width:470px;zoom:1.5">'
            f'<div class="perfil-mini">{avatar("avatar pequeno")}<div><b>suabarbearia</b><span>Sua Barbearia · Barbearia</span></div></div>'
            '<div class="ig-bio"><span>✂️ Corte, barba e sobrancelha</span><span>⏰ Seg a sáb · 9h às 20h</span>'
            f'<span class="link linha-alvo" id="link-bio" data-circulo="{azul}" data-pad="14" data-pady="3">🔗 seu-link-de-agendamento</span></div>'
            f'<div class="ig-btns"><span class="azul">Seguir</span><span>Mensagem</span>'
            f'<span class="agendar" id="btn-agendar" data-circulo="{azul}" data-pad="10">Agendar</span></div></div></div>'
            '<div class="solto" style="left:72px;top:392px"><div class="card dm auto" style="width:430px;zoom:1.38">'
            '<div class="dm-corpo"><span class="dm-etiqueta">Resposta automática</span>'
            '<div class="bolha ela" id="auto">Oi! 👋 Para agendar seu horário, é só tocar no link:</div>'
            '<div class="bolha ela link">seu-link-de-agendamento</div></div></div></div>'
            '<div class="nota azul" style="left:72px;top:30px;transform:rotate(-4deg)" '
            'data-seta="#link-bio" data-de="baixo" data-ate="esq">o cliente<br>agenda<br>sozinho</div>'
            '<div class="nota azul" style="left:730px;top:420px;transform:rotate(-4deg)" '
            'data-seta="#auto" data-de="esq" data-ate="dir">responde<br>até de<br>madrugada</div>')


MAPA = ('<svg viewBox="0 0 470 118" width="470" height="96" preserveAspectRatio="none">'
        '<rect width="470" height="118" fill="#E8EEF3"/>'
        '<rect x="18" y="12" width="96" height="44" rx="10" fill="#CDE8C9"/>'
        '<path d="M375 0 C395 40 428 60 470 66" stroke="#BFD8F5" stroke-width="16" fill="none"/>'
        '<path d="M0 82 C120 62 210 102 470 72" stroke="#fff" stroke-width="11" fill="none"/>'
        '<path d="M150 0 L188 118" stroke="#fff" stroke-width="8"/><path d="M330 0 L302 118" stroke="#fff" stroke-width="7"/>'
        '<g fill="#EA4335" stroke="#B31412" stroke-width="1.2">'
        '<path d="M96 66 c0-8 6-14 13-14 s13 6 13 14 c0 10-13 22-13 22 s-13-12-13-22z"/>'
        '<path d="M236 40 c0-8 6-14 13-14 s13 6 13 14 c0 10-13 22-13 22 s-13-12-13-22z"/>'
        '<path d="M372 76 c0-8 6-14 13-14 s13 6 13 14 c0 10-13 22-13 22 s-13-12-13-22z"/></g>'
        '<g fill="#fff"><circle cx="109" cy="66" r="4.5"/><circle cx="249" cy="40" r="4.5"/><circle cx="385" cy="76" r="4.5"/></g></svg>')


def busca_maps(s: dict) -> str:
    itens = [("Barbearia A", "4,8", "212", "450 m", "quente", "barbearia-9"),
             ("Barbearia B", "4,9", "301", "1,2 km", "quente2", "barbearia-8")]

    def miniatura(tom: str, imagem: str) -> str:
        url = foto(imagem)
        return f"#1c1410 url({url}) center/cover" if url else TONS[tom]

    linhas = "".join(
        f'<div class="res"><div class="foto" style="background:{miniatura(tom, img)}"></div><div>'
        f'<b>{nome}</b><div class="av-g">{nota} <span class="estrelas">★★★★★</span> ({qtd}) · {dist}</div>'
        '<div class="aberto">Aberto <span>· Fecha às 20:00</span></div></div></div>'
        for nome, nota, qtd, dist, tom, img in itens)
    return ('<div class="solto" style="left:72px;top:20px"><div class="card maps" style="width:470px;zoom:1.4">'
            f'<div class="busca"><span class="ic">{IC["lupa"]}</span>barbearia perto de mim</div>'
            f'<div class="mapa">{MAPA}</div>{linhas}'
            '<div class="res vazio" id="vazio"><div class="foto"></div><div><b>Sua Barbearia</b>'
            '<div class="av-g">não aparece na busca</div></div></div></div></div>'
            '<div class="nota vermelha" style="left:800px;top:300px;transform:rotate(-5deg)" '
            'data-seta="#vazio" data-de="baixo" data-ate="dir">cadê<br>você?</div>')


def foto_google(imagem: str, tom: str, icone: str) -> str:
    url = foto(imagem)
    if url:
        return f'<div style="background:#1c1410 url({url}) center/cover"></div>'
    return f'<div style="background:{TONS[tom]}">{IC[icone]}</div>'


def ficha_google(s: dict) -> str:
    azul = "#2F6BEA"
    botoes = (f'<div class="cheio" id="g-rotas" data-circulo="{azul}" data-pad="14"><i>{IC["rota"]}</i><span>Rotas</span></div>'
              f'<div><i>{IC["telefone"]}</i><span>Ligar</span></div>'
              f'<div><i>{IC["globo"]}</i><span>Site</span></div>'
              f'<div><i>{IC["agenda"]}</i><span>Agendar</span></div>')
    return ('<div class="solto" style="left:326px;top:20px"><div class="card post-topo" style="width:470px;zoom:1.45">'
            f'{avatar("mini")}<div><b>suabarbearia</b>'
            f'<span class="local linha-alvo" id="local" data-circulo="{azul}" data-pad="14" data-pady="3">Taguatinga Norte, Brasília</span></div>'
            f'<span class="ic">{IC["mais"]}</span></div></div>'
            '<div class="solto" style="left:326px;top:150px"><div class="card gmb" style="width:470px;zoom:1.45">'
            f'<div class="fotos">{foto_google("barbearia-7", "quente", "cadeira")}'
            f'{foto_google("barbearia-3", "quente2", "tesoura")}{foto_google("barbearia-1", "azul", "pessoa")}</div>'
            '<div class="gmb-info"><b>Sua Barbearia</b><div class="av-g">4,9 <span class="estrelas">★★★★★</span> (128)</div>'
            '<div class="cat">Barbearia em Taguatinga Norte</div><div class="aberto">Aberto <span>· Fecha às 20:00</span></div></div>'
            f'<div class="acoes">{botoes}</div></div></div>'
            '<div class="nota azul" style="left:72px;top:120px;transform:rotate(-4deg)" '
            'data-seta="#local" data-de="dir" data-ate="esq">agora<br>te acham</div>')


WA_ETIQUETAS = {
    "Agendado": ("#E8F1FE", "#1D5BD8"),
    "Novo cliente": ("#E7F7EE", "#0A7C52"),
    "Voltar em 15 dias": ("#FEF3C7", "#92400E"),
    "Pagou": ("#F3E8FF", "#7E22CE"),
}


def wa_av(letra: str, cor: str, classe: str = "wa-av") -> str:
    return f'<div class="{classe}" style="background:{cor}">{html.escape(letra)}</div>'


def wa_etiqueta(nome: str, id_: str | None = None, circulo: str | None = None) -> str:
    fundo, cor = WA_ETIQUETAS[nome]
    ida = f' id="{id_}"' if id_ else ""
    cir = f' data-circulo="{circulo}" data-pad="10" data-pady="6"' if circulo else ""
    return f'<span class="wa-etq"{ida}{cir} style="background:{fundo};color:{cor}">{html.escape(nome)}</span>'


def etiquetas_whatsapp(s: dict) -> str:
    azul = ACCENT if s.get("fundo", "claro") == "claro" else ACCENT_ON_NAVY
    conversas = [
        ("R", "#2563EB", "Rafael", "Fechado, sábado às 10h então 👍", "18:42", "Agendado", None),
        ("B", "#059669", "Bruno", "Quanto tá o corte + barba?", "18:15", "Novo cliente", "etq-novo"),
        ("D", "#D97706", "Diego", "Valeu, ficou top demais!", "ontem", "Voltar em 15 dias", None),
        ("M", "#7C3AED", "Marcos", "Mandei o Pix agora", "ontem", "Pagou", None),
    ]
    linhas = "".join(
        f'<div class="wa-conversa">{wa_av(l, c)}<div class="meio"><b>{n}</b><div class="msg">{html.escape(m)}</div>'
        f'{wa_etiqueta(e, id_, azul if id_ else None)}</div><span class="hora">{h}</span></div>'
        for l, c, n, m, h, e, id_ in conversas)
    return ('<div class="solto" style="left:72px;top:20px"><div class="card wa" style="width:470px;zoom:1.45">'
            '<div class="wa-cabeca"><b>Conversas</b></div>'
            '<div class="wa-filtros"><span class="on">Tudo</span><span>Novo cliente</span><span>Agendado</span><span>Pagou</span></div>'
            f'{linhas}</div></div>'
            '<div class="nota azul" style="left:800px;top:120px;transform:rotate(-5deg)" '
            'data-seta="#etq-novo" data-de="baixo" data-ate="dir">sabe quem<br>é quem sem<br>abrir a<br>conversa</div>')


def respostas_rapidas(s: dict) -> str:
    sugestoes = [("/preco", "Corte R$ 45 · Barba R$ 35 · Combo R$ 70"),
                 ("/endereco", "Taguatinga Norte · ver no mapa"),
                 ("/horario", "Seg a sáb, das 9h às 20h"),
                 ("/agendar", "Toque no link e escolha o horário")]
    lista = "".join(f'<div class="wa-sug"><b>{html.escape(a)}</b><span>{html.escape(b)}</span></div>' for a, b in sugestoes)
    return ('<div class="solto" style="left:326px;top:20px"><div class="card wa" style="width:470px;zoom:1.45">'
            f'<div class="wa-topo"><span class="ic">{IC["voltar"]}</span>{wa_av("B", "#059669")}<div><b>Bruno</b><small>online</small></div></div>'
            '<div class="wa-fundo"><div class="wa-bal ele">Quanto tá o corte + barba? E onde fica?<small>18:15</small></div></div>'
            f'<div class="wa-sugestoes" id="sugestoes">{lista}</div>'
            '<div class="wa-campo"><div class="caixa"><span class="barra" id="barra" data-circulo="#8DB2FF" data-pad="12" data-pady="8">/</span></div>'
            f'<span class="enviar">{IC["aviao"] if "aviao" in IC else ""}</span></div></div></div>'
            '<div class="nota azul" style="left:72px;top:120px;transform:rotate(-4deg)" '
            'data-seta="#sugestoes" data-de="baixo" data-ate="esq">digita /<br>e a resposta<br>vem pronta</div>')


def catalogo_servicos(s: dict) -> str:
    azul = ACCENT
    itens = [("cortes-2", "quente", "Corte", "Degradê, social ou na tesoura · 40 min", "R$ 45,00", None),
             ("barbearia-6", "quente2", "Barba na navalha", "Toalha quente e navalha · 30 min", "R$ 35,00", None),
             ("cortes-8", "quente", "Corte + barba", "O combo mais pedido · 1h10", "R$ 70,00", "preco-combo")]

    def item(img: str, tom: str, nome: str, desc: str, preco: str, id_: str | None) -> str:
        url = foto(img)
        fundo = f"#1c1410 url({url}) center/cover" if url else TONS[tom]
        alvo = f' id="{id_}" data-circulo="{azul}" data-pad="10" data-pady="6"' if id_ else ""
        return (f'<div class="wa-cat-item"><div class="foto" style="background:{fundo}"></div><div>'
                f'<b>{html.escape(nome)}</b><div class="desc">{html.escape(desc)}</div>'
                f'<div class="preco"><span{alvo}>{preco}</span></div></div></div>')

    return ('<div class="solto" style="left:72px;top:20px"><div class="card wa" style="width:470px;zoom:1.45">'
            f'<div class="wa-topo"><span class="ic">{IC["voltar"]}</span><div><b>Catálogo</b><small>Sua Barbearia</small></div></div>'
            + "".join(item(*x) for x in itens)
            + '</div></div>'
            '<div class="nota azul" style="left:800px;top:150px;transform:rotate(-5deg)" '
            'data-seta="#preco-combo" data-de="baixo" data-ate="dir">preço sem<br>precisar<br>perguntar</div>')


def mensagem_ausencia(s: dict) -> str:
    return ('<div class="solto" style="left:326px;top:20px"><div class="card wa" style="width:470px;zoom:1.45">'
            f'<div class="wa-topo"><span class="ic">{IC["voltar"]}</span>{avatar("mini")}<div><b>Sua Barbearia</b><small>Conta comercial</small></div></div>'
            '<div class="wa-fundo"><span class="wa-dia">Hoje</span>'
            '<div class="wa-bal eu">Amanhã cedo tem horário?<small>22:47 ✓✓</small></div>'
            '<div class="wa-bal ele" id="ausencia">Oi! 👋 Agora estamos fechados. Atendemos de segunda a sábado, das 9h às 20h. '
            'Para agendar, toque no link: <u>seu-link-de-agendamento</u>'
            '<small><span id="hora-auto" data-circulo="#8DB2FF" data-pad="10" data-pady="6">22:47</span></small></div></div>'
            '<div class="wa-campo"><div class="caixa vazio">Mensagem</div></div></div></div>'
            '<div class="nota azul" style="left:72px;top:150px;transform:rotate(-4deg)" '
            'data-seta="#ausencia" data-de="baixo" data-ate="esq">respondeu<br>na hora,<br>de porta<br>fechada</div>')


def link_curto(s: dict) -> str:
    azul = ACCENT
    return ('<div class="solto" style="left:72px;top:20px"><div class="card" style="width:470px;zoom:1.4">'
            f'<div class="perfil-mini">{avatar("avatar pequeno")}<div><b>suabarbearia</b><span>Sua Barbearia · Barbearia</span></div></div>'
            '<div class="ig-bio"><span>✂️ Corte, barba e sobrancelha</span><span>📍 Taguatinga Norte · Brasília-DF</span>'
            f'<span class="link linha-alvo" id="link-wa" data-circulo="{azul}" data-pad="18" data-pady="4">🔗 wa.me/message/X7K2BARB</span></div>'
            '<div class="ig-btns"><span class="azul">Seguir</span><span>Mensagem</span></div></div></div>'
            '<div class="solto" style="left:326px;top:420px"><div class="card wa" style="width:470px;zoom:1.4">'
            f'<div class="wa-topo"><span class="ic">{IC["voltar"]}</span>{avatar("mini")}<div><b>Sua Barbearia</b><small>Conta comercial</small></div></div>'
            '<div class="wa-campo"><div class="caixa"><span class="linha-alvo" id="msg-pronta" '
            f'data-circulo="{azul}" data-pad="10" data-pady="6">Oi! Vim pelo Instagram, quero agendar.</span></div>'
            f'<span class="enviar">{IC["aviao"] if "aviao" in IC else ""}</span></div></div></div>'
            '<div class="nota azul" style="left:780px;top:150px;transform:rotate(-5deg)" '
            'data-seta="#msg-pronta" data-de="baixo" data-ate="cima">1 toque e a<br>mensagem já<br>vem escrita</div>')


# ---------------------------------------------------------------- óticas (carrossel de 09/12)

def av_otica(classe: str = "avatar") -> str:
    return f'<div class="{classe} av-otica"><div>{IC["oculos"]}</div></div>'


ANUNCIOS = [("#111", "#fff", "COLEÇÃO", "VERÃO 27"), ("#E9E4DA", "#111", "NOVA", "LINHA SOL"),
            ("#C8102E", "#fff", "ATÉ", "30% OFF"), ("#0E2A47", "#fff", "LANÇAMENTO", "ACETATO"),
            ("#F2C200", "#111", "SÓ ESTE", "MÊS"), ("#111", "#F2C200", "BLACK", "WEEK"),
            ("#E9E4DA", "#111", "COLEÇÃO", "2027"), ("#C8102E", "#fff", "LEVE 2", "PAGUE 1"),
            ("#0E2A47", "#fff", "NOVA", "COLEÇÃO")]


def anuncio(fundo: str, cor: str, linha1: str, linha2: str) -> str:
    """Arte pronta de fornecedor, genérica (sem marca)."""
    return (f'<div class="bloco anuncio" style="background:{fundo};color:{cor}">'
            f'<small>{linha1}</small>{IC["oculos"]}<b>{linha2}</b></div>')


def post_card(img: str, legenda: str, comentarios: str = "") -> str:
    return (f'<div class="post-top">{av_otica("mini")}<b>suaotica</b><span class="ic">{IC["mais"]}</span></div>'
            f'{img}<div class="post-acoes">{IC["coracao"]}{IC["balao"]}{IC["aviao"]}</div>'
            f'<div class="post-leg">{legenda}</div>{comentarios}')


def grade_fornecedor(s: dict) -> str:
    tiles = "".join(anuncio(*a) for a in ANUNCIOS)
    return (f'<div class="solto" style="left:72px;top:20px"><div class="card" style="width:470px;zoom:1.42">'
            f'{abas()}<div class="ig-grid" id="g1">{tiles}</div></div></div>'
            '<div class="carimbo" style="left:140px;top:300px">Igual a todas</div>'
            '<div class="nota vermelha" style="left:790px;top:70px;transform:rotate(-5deg)" '
            'data-seta="#g1" data-de="baixo" data-ate="dir">qual ótica<br>é essa?</div>')


def grade_otica(s: dict) -> str:
    azul = "#2F6BEA"
    tiles = [
        bloco("pessoa", "azul", "o atendente", id_="t-atendente", circulo=azul, imagem="otica-ajuste"),
        bloco("oculos", "navy", "armação"),
        bloco("pessoa", "quente", "prova no rosto", imagem="otica-prova"),
        bloco("", "navy", "preço", miolo='<span class="preco">R$</span>'),
        bloco("loja", "quente2", "a sua loja", id_="t-loja", circulo=azul, imagem="otica-vitrine"),
        bloco("oculos", "azul", "lançamento"),
        bloco("estrela", "dourado", "depoimento"),
        bloco("oculos", "quente2", "armação"),
        bloco("agenda", "azul", "prazos"),
    ]
    return (f'<div class="solto" style="left:350px;top:20px"><div class="card" style="width:470px;zoom:1.4">'
            f'{abas()}<div class="ig-grid">{"".join(tiles)}</div></div></div>'
            '<div class="nota azul" style="left:72px;top:96px;transform:rotate(-4deg)" '
            'data-seta="#t-atendente" data-de="baixo" data-ate="esq">gente de<br>verdade,<br>na sua loja</div>')


def post_preco_direct(s: dict) -> str:
    img = ('<div class="post-img anuncio-grande" style="background:#111;color:#fff">'
           f'<small>CHEGOU</small>{IC["oculos"]}<b>COLEÇÃO NOVA</b></div>')
    leg = ('<b>suaotica</b> Chegou coleção nova! 😍 '
           '<span class="linha-alvo" id="cap-direct" data-circulo="#FF4D4F" data-pad="10" data-pady="2">Valores no direct</span>')
    com = ('<div class="ver-coment">Ver todos os 3 comentários</div><div class="coment">'
           '<div><b>ana.lu</b> quanto?</div><div><b>marcos_r</b> valor?? 🙏</div><div><b>bia.s</b> manda o preço</div></div>')
    return (f'<div class="solto" style="left:72px;top:10px"><div class="card post" style="width:470px;zoom:1.3">'
            f'{post_card(img, leg, com)}</div></div>'
            '<div class="carimbo menor" style="left:705px;top:150px">Sem preço</div>'
            '<div class="nota vermelha" style="left:715px;top:420px;transform:rotate(-4deg)" '
            'data-seta="#cap-direct" data-de="esq" data-ate="dir">e quem não<br>pergunta?</div>')


def post_preco(s: dict) -> str:
    azul = "#2F6BEA"
    img = ('<div class="post-img preco-arte baixa"><small>ARMAÇÃO + LENTES</small>'
           '<span class="apd">a partir de</span><b>R$ 199</b><span class="parc">em até 10x</span></div>')
    leg = ('<b>suaotica</b> Óculos completo, armação + lentes:<br>'
           f'<span class="linha-alvo" id="cap-preco" data-circulo="{azul}" data-pad="10" data-pady="2">a partir de R$ 199 em até 10x</span><br>'
           'Chama no WhatsApp 👇')
    return (f'<div class="solto" style="left:390px;top:0px"><div class="card post" style="width:470px;zoom:1.3">'
            f'{post_card(img, leg)}</div></div>'
            '<div class="nota azul" style="left:72px;top:150px;transform:rotate(-4deg)" '
            'data-seta="#cap-preco" data-de="baixo" data-ate="esq">o cliente já<br>chega sabendo</div>')


def comentarios_sem_resposta(s: dict) -> str:
    img = f'<div class="post-img curta" style="background:{TONS["navy"]}">{IC["oculos"]}</div>'
    leg = '<b>suaotica</b> Lentes antirreflexo com o melhor preço da região!'
    com = ('<div class="coment">'
           '<div id="com1"><b>carla.mendes</b> aceita receita de outro médico?<small>3 sem · Responder</small></div>'
           '<div><b>joao.p</b> fica pronto em quantos dias?<small>2 sem · Responder</small></div>'
           '<div><b>dri_souza</b> tem garantia na lente?<small>5 d · Responder</small></div></div>')
    return (f'<div class="solto" style="left:72px;top:0px"><div class="card post" style="width:470px;zoom:1.36">'
            f'{post_card(img, leg, com)}</div></div>'
            '<div class="carimbo menor" style="left:640px;top:470px;transform:rotate(-5deg)">Ninguém<br>respondeu</div>'
            '<div class="nota vermelha" style="left:730px;top:130px;transform:rotate(-4deg)" '
            'data-seta="#com1" data-de="baixo" data-ate="dir">perguntou<br>pra outra<br>ótica</div>')


def destaques_duvidas(s: dict) -> str:
    azul = "#2F6BEA"
    itens = [("Preços", '<span class="rs">R$</span>'), ("Prazos", IC["agenda"]), ("Garantia", IC["check"]),
             ("Receita", IC["receita"]), ("Como chegar", IC["rota"])]
    dqs = []
    for nome, ic in itens:
        attr = f' id="dq-prazos" data-circulo="{azul}" data-pad="8"' if nome == "Prazos" else ""
        dqs.append(f'<div class="dq"{attr}><i><em>{ic}</em></i>{nome}</div>')
    perfil = (f'<div class="perfil-mini">{av_otica("avatar pequeno")}<div><b>suaotica</b><span>Sua Ótica · Ótica</span></div></div>'
              f'<div class="dq-row">{"".join(dqs)}</div>')
    story = ('<div class="story"><div class="barra"></div><small>Prazos</small>'
             '<b>Lente pronta em até 7 dias úteis</b><small>Multifocal: até 10 dias</small></div>')
    return (f'<div class="solto" style="left:72px;top:20px"><div class="card" style="width:560px;zoom:1.4">{perfil}</div></div>'
            f'<div class="solto" style="left:740px;top:330px"><div class="story-card" style="width:200px;zoom:1.3">{story}</div></div>'
            '<div class="nota azul" style="left:110px;top:440px;transform:rotate(-4deg)" '
            'data-seta="#dq-prazos" data-de="cima" data-ate="baixo">a dúvida já<br>vem respondida</div>')


# ---------------------------------------------------------------- bio em 3 linhas (carrossel de 21/12)

def nota(n: dict) -> str:
    """Nota à mão descrita no YAML: texto (\\n quebra a linha), left e top; opcionais: alvo (seletor da seta),
    de e ate (lados da seta), rot (graus) e cor (vermelha ou azul)."""
    corpo = "<br>".join(html.escape(parte) for parte in str(n["texto"]).split("\n"))
    seta = ""
    if n.get("alvo"):
        seta = ' data-seta="{}" data-de="{}" data-ate="{}"'.format(n["alvo"], n.get("de", "esq"), n.get("ate", "dir"))
    estilo = "left:{}px;top:{}px;transform:rotate({}deg)".format(n["left"], n["top"], n.get("rot", -5))
    return f'<div class="nota {n.get("cor", "vermelha")}" style="{estilo}"{seta}>{corpo}</div>'


BIO_BARBEARIA = {
    "linhas": ["✂️ Corte e barba masculina com hora marcada",
               "📍 Taguatinga Norte · ⭐ 4,9 no Google",
               "👇 Agende seu horário pelo WhatsApp"],
    "link": "wa.me/message/X7K2BARB",
}


def perfil_mini(icone: str = "tesoura", handle: str = "suabarbearia", nome: str = "Sua Barbearia · Barbearia",
                cores: tuple[str, str] | None = None) -> str:
    fundo = f' style="background:radial-gradient(circle at 35% 30%, {cores[0]}, {cores[1]} 75%)"' if cores else ""
    return (f'<div class="perfil-mini"><div class="avatar pequeno"><div{fundo}>{IC[icone]}</div></div>'
            f'<div><b>{html.escape(handle)}</b><span>{html.escape(nome)}</span></div></div>')


def bio_passo(s: dict) -> str:
    """Perfil da barbearia com a bio montada até a linha s['linha']; a linha da vez ganha círculo
    e as seguintes aparecem como traços cinza, ainda por escrever."""
    linha = int(s.get("linha", 1))
    larguras = [86, 68, 74]
    partes = []
    for k, t in enumerate(BIO_BARBEARIA["linhas"], start=1):
        if k > linha:
            partes.append(f'<span class="esqueleto" style="width:{larguras[k - 1]}%"></span>')
            continue
        cir = f' data-circulo="{ACCENT}" data-pad="26" data-pady="10"' if k == linha else ""
        partes.append(f'<span class="linha-alvo" id="bl{k}"{cir}>{html.escape(t)}</span>')
    if linha >= 3:
        partes.append(f'<span class="link">🔗 {BIO_BARBEARIA["link"]}</span>')
    else:
        partes.append('<span class="esqueleto" style="width:44%"></span>')
    card = ('<div class="ig">'
            f'<div class="ig-nav"><span class="ic">{IC["voltar"]}</span><b>suabarbearia</b><span class="ic">{IC["mais"]}</span></div>'
            + cabecalho_perfil()
            + '<div class="ig-bio bio-passo"><b>Sua Barbearia</b><span class="cat">Barbearia</span>' + "".join(partes) + '</div>'
            + '<div class="ig-btns"><span class="azul">Seguir</span><span>Mensagem</span></div></div>')
    direita = s.get("lado", "dir") == "dir"
    pos = {"texto": s["nota"], "alvo": f"#bl{linha}", "cor": "azul", "left": 72 if direita else 775, "top": 150,
           "rot": -4, "de": "baixo", "ate": "esq" if direita else "dir"}
    pos.update(s.get("nota_pos", {}))
    return (f'<div class="solto" style="left:{336 if direita else 72}px;top:10px">'
            f'<div class="card" style="width:448px;zoom:1.5">{card}</div></div>{nota(pos)}')


def bio_antes_depois(s: dict) -> str:
    b = BIO_BARBEARIA
    antes = (perfil_mini() + '<div class="ig-bio pb"><span>✂️ Cortes masculinos</span>'
             '<span class="linha-alvo" id="ad-cta" data-circulo="#FF4D4F" data-pad="10" data-pady="2">Agende pelo direct</span></div>')
    depois = (perfil_mini() + '<div class="ig-bio pb"><span class="linha-alvo" id="ad-depois">'
              + html.escape(b["linhas"][0]) + '</span>'
              + "".join(f'<span>{html.escape(t)}</span>' for t in b["linhas"][1:])
              + f'<span class="link">🔗 {b["link"]}</span></div>')
    return (f'<div class="solto" style="left:72px;top:0px"><span class="pilula vermelha">Antes</span>'
            f'<div class="card" style="width:470px;zoom:1.3">{antes}</div></div>'
            f'<div class="solto" style="left:396px;top:300px"><span class="pilula azul">Depois</span>'
            f'<div class="card" style="width:470px;zoom:1.3">{depois}</div></div>'
            + nota({"texto": "sem endereço,\nsem link", "alvo": "#ad-cta", "cor": "vermelha", "left": 735, "top": 150,
                    "de": "esq", "ate": "dir"})
            + nota({"texto": "o cliente\nentende tudo", "alvo": "#ad-depois", "cor": "azul", "left": 72, "top": 470,
                    "rot": -4, "de": "dir", "ate": "esq"}))


def bio_molde(s: dict) -> str:
    def ph(t: str) -> str:
        return f'<em class="ph">{html.escape(t)}</em>'

    linhas = [("1", f'{ph("O que você faz")} para {ph("quem")}'),
              ("2", f'📍 {ph("Bairro")} · {ph("uma prova")}'),
              ("3", f'👇 {ph("O que fazer")} pelo WhatsApp')]
    corpo = "".join(f'<div class="molde-linha"><i>{n}</i><span>{t}</span></div>' for n, t in linhas)
    card = ('<div class="molde-topo"><b>Bio</b><span>até 150 caracteres</span></div>' + corpo
            + f'<div class="molde-link">🔗 Links: {ph("wa.me/55 + DDD + número")}</div>')
    return (f'<div class="solto" style="left:72px;top:10px"><div class="card molde" id="molde" style="width:470px;zoom:1.55">'
            f'{card}</div></div>'
            + nota({"texto": "salva e\ncopia depois", "alvo": "#molde", "cor": "azul", "left": 640, "top": 500,
                    "rot": -5, "de": "cima", "ate": "baixo"}))


BIOS_EXEMPLO = [
    ("oculos", ("#2f5287", "#0B1A2C"), "suaotica", "Sua Ótica · Ótica",
     ["👓 Óculos de grau e de sol com ajuste na hora", "📍 Águas Claras · 12 anos no bairro",
      "👇 Peça seu orçamento pelo WhatsApp"]),
    ("talher", ("#9a4a1c", "#2a1206"), "seurestaurante", "Seu Restaurante · Restaurante",
     ["🍲 Almoço caseiro e marmita para a semana", "📍 Guará II · 2 mil marmitas por mês",
      "👇 Faça seu pedido pelo WhatsApp"]),
    ("tesoura", ("#8a3468", "#2a0b1f"), "seusalao", "Seu Salão · Salão de beleza",
     ["💇‍♀️ Cabelo, unha e sobrancelha num lugar só", "📍 Sobradinho · ⭐ 4,9 no Google",
      "👇 Marque seu horário pelo WhatsApp"]),
]


def bios_exemplos(s: dict) -> str:
    posicoes = [(72, 0), (250, 205), (428, 410)]
    cartoes = []
    for k, ((icone, cores, handle, nome, linhas), (x, y)) in enumerate(zip(BIOS_EXEMPLO, posicoes)):
        bio = "".join(f'<span>{html.escape(t)}</span>' for t in linhas)
        ida = ' id="ex1"' if k == 0 else ""
        cartoes.append(f'<div class="solto" style="left:{x}px;top:{y}px"><div class="card"{ida} style="width:470px;zoom:1.2">'
                       f'{perfil_mini(icone, handle, nome, cores)}<div class="ig-bio pb">{bio}</div></div></div>')
    return ("".join(cartoes)
            + nota({"texto": "mesma ordem,\noutro negócio", "alvo": "#ex1", "cor": "azul", "left": 705, "top": -20,
                    "rot": -5, "de": "baixo", "ate": "dir"}))


EXEMPLOS = {
    "bio_passo": bio_passo,
    "bio_antes_depois": bio_antes_depois,
    "bio_molde": bio_molde,
    "bios_exemplos": bios_exemplos,
    "etiquetas_whatsapp": etiquetas_whatsapp,
    "respostas_rapidas": respostas_rapidas,
    "catalogo_servicos": catalogo_servicos,
    "mensagem_ausencia": mensagem_ausencia,
    "link_curto": link_curto,
    "grade_catalogo": grade_catalogo,
    "grade_variada": grade_variada,
    "direct_sem_resposta": direct_sem_resposta,
    "bio_com_link": bio_com_link,
    "busca_maps": busca_maps,
    "ficha_google": ficha_google,
    "grade_fornecedor": grade_fornecedor,
    "grade_otica": grade_otica,
    "post_preco_direct": post_preco_direct,
    "post_preco": post_preco,
    "comentarios_sem_resposta": comentarios_sem_resposta,
    "destaques_duvidas": destaques_duvidas,
}


# ---------------------------------------------------------------- telas

def rodape(i: int, total: int, ficticio: bool = False) -> str:
    seta = "" if i == total else ' <span class="seta">→</span>'
    meio = '<span class="fic">exemplo fictício</span>' if ficticio else "<span></span>"
    return f'<footer class="rodape"><span>@socialmediaj</span>{meio}<span>{i}/{total}{seta}</span></footer>'


def capa(i: int, total: int, s: dict) -> str:
    """Capa. estilo: celular (perfil desenhado com anotações), foto (foto de fundo) ou foto_celular (os dois)."""
    estilo = s.get("estilo", "celular")
    fundo = foto(s.get("foto")) if estilo.startswith("foto") else None
    partes = [f'<section class="slide escuro{" capa-foto" if fundo else ""}">']
    if fundo:
        estilo_foto = f"background-image:url({fundo})"
        pos = s.get("foto_posicao")
        if pos:
            with Image.open(PASTA_FOTOS / f"{s['foto']}.jpg") as im:
                proporcao = im.size[1] / im.size[0]
            largura = pos["largura"]
            estilo_foto += (f";left:{pos.get('x', 0)}px;top:{pos.get('y', 0)}px;width:{largura}px;"
                            f"height:{round(largura * proporcao)}px;background-size:100% 100%")
        partes.append(f'<div class="fundo-foto" style="{estilo_foto}"></div><div class="veu"></div>')
    else:
        partes.append('<div class="brilho"></div>')
    partes.append(f'<header class="topo"><span class="selo">{texto(s["rotulo"])}</span><span class="arroba">@socialmediaj</span></header>'
                  f'<div class="capa-texto"><h1>{texto(s["titulo"], True)}</h1><p>{texto(s["subtitulo"])}</p></div>')
    if s.get("baloes"):
        baloes = "".join(f'<div class="wa-bal {b["lado"]}">{texto(b["texto"])}<small>{html.escape(b["hora"])}</small></div>'
                         for b in s["baloes"])
        partes.append(f'<div class="baloes" style="top:{s.get("baloes_topo", 860)}px"><div class="baloes-zoom"><div class="wa-fundo transparente">{baloes}</div></div></div>')
    if estilo == "celular":
        if s.get("notas"):
            circulos = tuple(s.get("circulos", ["bio-capa", "linha1"]))
            notas = "".join(nota(n) for n in s["notas"])
        else:
            circulos = ("bio-capa", "linha1")
            notas = ('<div class="nota vermelha" style="left:668px;top:888px;transform:rotate(-5deg)" '
                     'data-seta="#bio-capa" data-de="esq" data-ate="dir">sem link,<br>sem endereço</div>'
                     '<div class="nota vermelha" style="left:730px;top:1060px;transform:rotate(-5deg)" '
                     'data-seta="#linha1" data-de="esq" data-ate="dir">tudo igual</div>')
        pos = s.get("celular")  # {left, top, escala}: muda o lugar e o tamanho do celular da capa
        estilo_cel = ""
        if pos:
            estilo_cel = (' style="left:{}px;top:{}px;transform:rotate(6deg) scale({})"'
                          .format(pos.get("left", 78), pos.get("top", 684), pos.get("escala", 1)))
        folga = 12 if s.get("notas") else 0
        partes.append(f'<div class="celular-capa"{estilo_cel}>{celular(perfil_capa(circulos, folga))}</div>{notas}')
    elif estilo == "foto_celular":
        partes.append(f'<div class="celular-capa pequeno">{celular(perfil_capa())}</div>')
    partes.append('<div class="desbota"></div><div class="arrasta">arrasta pro lado →</div></section>')
    return "".join(partes)


def interna(i: int, total: int, s: dict) -> str:
    claro = s["tipo"] == "correcao"
    if claro:
        tag = f'<span class="tag tag-ok">{IC["check"]}Faça assim</span>'
    else:
        tag = f'<span class="tag tag-erro">{IC["xis"]}Erro {s["n"]}</span>'
    return (f'<section class="slide {"claro" if claro else "escuro"}">'
            + ("" if claro else '<div class="brilho b2"></div>')
            + f'<div class="texto">{tag}<h2 class="titulo">{texto(s["titulo"], True)}</h2><p class="corpo">{texto(s["texto"])}</p></div>'
            + f'<div class="palco">{EXEMPLOS[s["exemplo"]](s)}</div>'
            + '<div class="desbota"></div>'
            + rodape(i, total, ficticio=True) + "</section>")


def recurso(i: int, total: int, s: dict) -> str:
    claro = s.get("fundo", "claro") == "claro"
    etiqueta = s.get("etiqueta") or "Recurso {}".format(s["n"])
    tag = f'<span class="tag tag-ok">{IC["check"]}{html.escape(etiqueta)}</span>'
    onde = (f'<p class="onde">{IC["engrenagem"]}<span>Onde fica: {texto(s["onde"])}</span></p>' if s.get("onde") else "")
    return (f'<section class="slide {"claro" if claro else "escuro"}">'
            + ("" if claro else '<div class="brilho b2"></div>')
            + f'<div class="texto">{tag}<h2 class="titulo">{texto(s["titulo"], True)}</h2><p class="corpo">{texto(s["texto"])}</p>{onde}</div>'
            + f'<div class="palco">{EXEMPLOS[s["exemplo"]](s)}</div>'
            + '<div class="desbota"></div>'
            + rodape(i, total, ficticio=True) + "</section>")


def chamada(i: int, total: int, s: dict) -> str:
    ganhos = "".join(f'<li><i>{IC["check"]}</i>{html.escape(g)}</li>' for g in s["ganhos"])
    return ('<section class="slide escuro"><div class="brilho"></div>'
            f'<header class="topo"><span class="selo">{texto(s["rotulo"])}</span><span class="arroba">@socialmediaj</span></header>'
            f'<div class="cta-texto"><h2>{texto(s["titulo"], True)}</h2><p>{texto(s["texto"])}</p></div>'
            '<div class="solto" style="left:72px;top:745px"><div class="card comentario" style="width:560px;zoom:1.66">'
            '<span class="mini-cinza"></span>'
            f'<b class="kw" id="kw" data-circulo="{ACCENT_ON_NAVY}" data-pad="18" data-pady="6">{html.escape(s["palavra"])}</b>'
            '<span class="pub">Publicar</span></div></div>'
            f'<ul class="ganhos">{ganhos}</ul>'
            + rodape(i, total) + "</section>")


def tela(i: int, total: int, s: dict) -> str:
    return {"capa": capa, "erro": interna, "correcao": interna, "recurso": recurso, "chamada": chamada}[s["tipo"]](i, total, s)


# ---------------------------------------------------------------- estilo

CSS = """
@font-face { font-family:'Caveat'; src:url(%%CAVEAT%%) format('truetype'); font-weight:400 700; }
@page { size:1080px 1350px; margin:0; }
* { margin:0; padding:0; box-sizing:border-box; }
html, body { width:1080px; }
body { font-family:'Inter','Noto Color Emoji',sans-serif; -webkit-font-smoothing:antialiased; }
.slide { position:relative; width:1080px; height:1350px; overflow:hidden; break-after:page; }
.slide::after { content:""; position:absolute; inset:0; background-image:url(%%GRAO_ESCURO%%); pointer-events:none; z-index:40; }
.claro::after { background-image:url(%%GRAO_CLARO%%); }
.escuro { background:#0F1E33; color:#fff; }
.claro { background:#F2F3F5; color:#0F1E33; }
.brilho { position:absolute; width:1100px; height:1100px; right:-430px; bottom:-420px; border-radius:50%;
  background:radial-gradient(circle, rgba(47,107,234,.45) 0%, rgba(47,107,234,0) 62%); }
.brilho.b2 { right:auto; bottom:auto; left:-560px; top:-600px; background:radial-gradient(circle, rgba(47,107,234,.32) 0%, rgba(47,107,234,0) 62%); }
mark { color:#fff; background:#2F6BEA; padding:0 .1em; margin:0 -.03em; border-radius:.1em;
  -webkit-box-decoration-break:clone; box-decoration-break:clone; }

.topo { position:absolute; top:70px; left:72px; right:72px; display:flex; justify-content:space-between; align-items:center; z-index:5; }
.selo { font:700 24px/1 'Inter'; letter-spacing:.09em; text-transform:uppercase; color:#8DB2FF;
  border:2px solid rgba(141,178,255,.45); padding:13px 22px; border-radius:999px; }
.arroba { font:600 26px/1 'Inter'; color:#B9C1CC; }

.capa-texto { position:absolute; top:150px; left:72px; width:950px; z-index:5; }
.capa-texto h1 { font-family:'Inter Display'; font-weight:900; font-size:112px; line-height:.95; letter-spacing:-.045em; }
.capa-texto p { margin-top:28px; font:italic 500 46px/1.2 'Lora'; color:#B9C1CC; }
.celular-capa { position:absolute; left:78px; top:684px; transform:rotate(6deg); transform-origin:50% 0; z-index:3; }
.celular-capa .celular { width:540px; height:1140px; }
.fundo-foto { position:absolute; left:0; top:-270px; width:1080px; height:1620px; background-size:cover; background-position:center; }
.veu { position:absolute; inset:0;
  background:linear-gradient(100deg, rgba(10,20,36,.86) 0%, rgba(10,20,36,.62) 38%, rgba(10,20,36,.12) 66%, rgba(10,20,36,0) 100%),
    linear-gradient(to bottom, rgba(10,20,36,.55) 0%, rgba(10,20,36,.15) 42%, rgba(10,20,36,0) 60%); }
.capa-foto .capa-texto p { max-width:500px; color:#D5DAE1; }
.capa-foto .desbota { height:170px; background:linear-gradient(to bottom, rgba(10,20,36,0) 0%, rgba(10,20,36,.75) 100%); }
.celular-capa.pequeno { left:30px; top:770px; transform:rotate(-6deg); }
.celular-capa.pequeno .celular { width:430px; height:920px; }
.arrasta { position:absolute; right:72px; bottom:64px; font:600 28px/1 'Inter'; color:#fff; background:rgba(15,30,51,.6);
  border:2px solid rgba(255,255,255,.4); padding:18px 30px; border-radius:999px; z-index:7; }

.texto { position:absolute; top:84px; left:72px; right:72px; z-index:5; }
.tag { display:inline-flex; align-items:center; gap:12px; font:800 26px/1 'Inter'; letter-spacing:.08em; text-transform:uppercase;
  padding:14px 24px 14px 18px; border-radius:999px; color:#fff; }
.tag svg { width:24px; height:24px; }
.tag-erro { background:#FF4D4F; }
.tag-ok { background:#2F6BEA; }
.titulo { margin-top:30px; font-family:'Inter Display'; font-weight:900; font-size:90px; line-height:.97; letter-spacing:-.04em; }
.corpo { margin-top:22px; font:500 35px/1.32 'Inter'; color:#B9C1CC; max-width:920px; }
.claro .corpo { color:#4A5565; }
.palco { position:absolute; left:0; right:0; top:560px; height:790px; z-index:4; }
.solto { position:absolute; }
.desbota { position:absolute; left:0; right:0; bottom:0; height:190px; z-index:6;
  background:linear-gradient(to bottom, rgba(15,30,51,0) 0%, rgba(15,30,51,.88) 55%, #0F1E33 100%); }
.claro .desbota { background:linear-gradient(to bottom, rgba(242,243,245,0) 0%, rgba(242,243,245,.88) 55%, #F2F3F5 100%); }
.rodape { position:absolute; left:72px; right:72px; bottom:46px; display:flex; justify-content:space-between; align-items:center;
  font:600 24px/1 'Inter'; color:#B9C1CC; z-index:8; }
.claro .rodape { color:#4A5565; }
.rodape .fic { font-weight:500; font-size:20px; opacity:.7; }
.rodape .seta { color:#8DB2FF; }
.claro .rodape .seta { color:#2F6BEA; }

.nota { position:absolute; font:700 54px/.98 'Caveat'; z-index:45; white-space:nowrap; transform-origin:0 0; }
.nota.vermelha { color:#FF4D4F; }
.nota.azul { color:#2F6BEA; }
.escuro .nota.azul { color:#8DB2FF; }
.carimbo { position:absolute; z-index:44; font:900 56px/1 'Inter Display'; letter-spacing:.01em; text-transform:uppercase;
  color:#FF4D4F; background:#fff; border:6px solid #FF4D4F; border-radius:18px; padding:12px 28px 14px;
  transform:rotate(-8deg); box-shadow:0 20px 44px rgba(0,0,0,.4); }
.onde { margin-top:18px; display:inline-flex; align-items:center; gap:10px; font:600 25px/1.25 'Inter'; color:#1D5BD8;
  background:rgba(47,107,234,.10); padding:10px 18px 10px 14px; border-radius:12px; }
.escuro .onde { color:#8DB2FF; background:rgba(141,178,255,.12); }
.onde svg { width:26px; height:26px; flex:none; }
.baloes { position:absolute; left:72px; top:860px; z-index:5; }
.baloes-zoom { zoom:1.55; width:380px; }
.wa-fundo.transparente { background:transparent; padding:0; gap:10px; }
.baloes .wa-bal { box-shadow:0 14px 30px rgba(0,0,0,.35); }
.wa { font-family:'Inter','Noto Color Emoji',sans-serif; color:#111B21; }
.wa-cabeca { padding:16px 18px 6px; font-size:22px; }
.wa-topo { display:flex; align-items:center; gap:12px; padding:14px 16px; border-bottom:1px solid #E9EDEF; }
.wa-topo .ic { width:22px; height:22px; }
.wa-topo b { display:block; font-size:17px; }
.wa-topo small { display:block; font-size:12.5px; color:#667781; }
.wa-av { width:44px; height:44px; border-radius:50%; flex:none; display:grid; place-items:center; color:#fff; font:700 17px/1 'Inter'; }
.wa-filtros { display:flex; gap:7px; padding:8px 14px 8px; }
.wa-filtros span { font-size:13px; font-weight:600; padding:6px 11px; border-radius:999px; background:#F0F2F5; color:#54656F; white-space:nowrap; }
.wa-filtros .on { background:#D9FDD3; color:#0A7C52; }
.wa-conversa { display:flex; gap:12px; align-items:center; padding:10px 16px; }
.wa-conversa + .wa-conversa { border-top:1px solid #F0F2F5; }
.wa-conversa .meio { flex:1; min-width:0; }
.wa-conversa b { font-size:16px; display:block; }
.wa-conversa .msg { font-size:14px; color:#667781; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.wa-conversa .hora { font-size:12px; color:#667781; align-self:flex-start; margin-top:3px; }
.wa-etq { display:inline-block; font-size:12px; font-weight:700; padding:3px 9px; border-radius:999px; margin-top:5px; }
.wa-fundo { background:#EFEAE2; padding:14px 14px 12px; display:flex; flex-direction:column; gap:7px; }
.wa-bal { max-width:84%; padding:8px 11px 5px; border-radius:10px; font-size:15.5px; line-height:1.35; color:#111B21;
  box-shadow:0 1px 1px rgba(0,0,0,.08); }
.wa-bal.ele { align-self:flex-start; background:#fff; border-top-left-radius:3px; }
.wa-bal.eu { align-self:flex-end; background:#D9FDD3; border-top-right-radius:3px; }
.wa-bal small { display:block; text-align:right; font-size:11px; color:#667781; margin-top:2px; }
.wa-bal u { color:#027EB5; }
.wa-dia { align-self:center; font-size:12px; color:#54656F; background:#fff; padding:4px 10px; border-radius:8px; }
.wa-campo { display:flex; align-items:center; gap:10px; padding:8px 10px; background:#F0F2F5; }
.wa-campo .caixa { flex:1; background:#fff; border-radius:22px; padding:10px 14px; font-size:15.5px; line-height:1.35; color:#111B21; }
.wa-campo .caixa.vazio { color:#8696A0; }
.wa-campo .barra { font-weight:700; color:#111B21; padding:0 4px; }
.wa-campo .enviar { width:44px; height:44px; border-radius:50%; background:#00A884; color:#fff; display:grid; place-items:center; flex:none; }
.wa-campo .enviar svg { width:50%; height:50%; }
.wa-sugestoes { background:#fff; border-top:1px solid #E9EDEF; }
.wa-sug { padding:10px 16px; display:flex; gap:10px; align-items:baseline; border-bottom:1px solid #F0F2F5; }
.wa-sug b { font-size:15px; color:#0A7C52; min-width:88px; }
.wa-sug span { font-size:14px; color:#3B4A54; }
.wa-cat-item { display:flex; gap:14px; align-items:center; padding:12px 16px; }
.wa-cat-item + .wa-cat-item { border-top:1px solid #F0F2F5; }
.wa-cat-item .foto { width:84px; height:84px; border-radius:10px; flex:none; }
.wa-cat-item b { font-size:16.5px; display:block; }
.wa-cat-item .desc { font-size:13.5px; color:#667781; margin-top:2px; }
.wa-cat-item .preco { font-size:15.5px; font-weight:700; margin-top:5px; }
.wa-cat-item .preco span { display:inline-block; }
.carimbo.menor { font-size:46px; padding:10px 24px 12px; border-width:5px; }
svg.anot { position:absolute; left:0; top:0; z-index:46; pointer-events:none; overflow:visible; }

.cta-texto { position:absolute; top:168px; left:72px; right:72px; z-index:5; }
.cta-texto h2 { font-family:'Inter Display'; font-weight:900; font-size:104px; line-height:.96; letter-spacing:-.045em; }
.cta-texto p { margin-top:28px; font:500 38px/1.32 'Inter'; color:#B9C1CC; max-width:880px; }
.ganhos { position:absolute; left:72px; top:1000px; list-style:none; display:flex; flex-direction:column; gap:24px; z-index:5; }
.ganhos li { display:flex; align-items:center; gap:20px; font:600 38px/1.2 'Inter'; color:#fff; }
.ganhos i { width:54px; height:54px; border-radius:50%; background:#2F6BEA; display:grid; place-items:center; color:#fff; flex:none; }
.ganhos i svg { width:56%; height:56%; }

/* celular e cartões */
.celular { width:500px; height:1060px; background:#06090F; border-radius:78px; padding:15px; position:relative;
  box-shadow:0 60px 120px rgba(0,0,0,.6), inset 0 0 0 2px #2A3242; }
.celular::before { content:""; position:absolute; top:30px; left:50%; width:118px; height:34px; margin-left:-59px;
  background:#06090F; border-radius:20px; z-index:3; }
.tela { width:100%; height:100%; background:#fff; border-radius:64px; overflow:hidden; }
.card { background:#fff; border-radius:26px; overflow:hidden; color:#0B0F16; position:relative;
  box-shadow:0 40px 90px rgba(0,0,0,.5); font-family:'Inter','Noto Color Emoji',sans-serif; }
.claro .card { box-shadow:0 30px 70px rgba(15,30,51,.2), 0 0 0 1px rgba(15,30,51,.06); }

.ig { font-family:'Inter','Noto Color Emoji',sans-serif; color:#0B0F16; background:#fff; }
.ig-status { height:58px; padding:0 40px 0 46px; display:flex; align-items:center; justify-content:space-between; font:600 19px/1 'Inter'; }
.ig-nav { height:52px; padding:0 22px; display:flex; align-items:center; gap:14px; font:700 21px/1 'Inter'; }
.ig-nav b { flex:1; }
.ic { display:block; width:26px; height:26px; flex:none; }
.ic svg { display:block; width:100%; height:100%; }
.ig-head { display:flex; align-items:center; gap:22px; padding:8px 22px 12px; }
.avatar { width:100px; height:100px; flex:none; border-radius:50%; padding:4px;
  background:conic-gradient(from 200deg, #FEDA75, #FA7E1E, #D62976, #962FBF, #4F5BD5, #FEDA75); }
.avatar > div, .mini { border-radius:50%; background:radial-gradient(circle at 35% 30%, #5a4030, #1c1410 75%); color:#F3D4A8; display:grid; place-items:center; }
.avatar > div { width:100%; height:100%; border:4px solid #fff; }
.avatar svg { width:46%; height:46%; }
.mini { width:44px; height:44px; flex:none; }
.mini > div { display:grid; place-items:center; width:100%; height:100%; }
.mini svg { width:52%; height:52%; }
.ig-stats { flex:1; display:flex; justify-content:space-between; text-align:center; padding-right:4px; }
.ig-stats b { display:block; font-size:20px; font-weight:700; }
.ig-stats span { font-size:14px; color:#262626; }
.ig-bio { padding:0 22px; display:flex; flex-direction:column; align-items:flex-start; gap:3px; font-size:16px; line-height:1.32; }
.ig-bio .cat { color:#737373; }
.ig-bio .link { color:#00376B; font-weight:600; }
.linha-alvo { display:inline-block; }
#bio-capa { margin-top:5px; }
.perfil-mini { display:flex; align-items:center; gap:14px; padding:18px 22px 12px; }
.perfil-mini b { display:block; font-size:17px; }
.perfil-mini span { font-size:14px; color:#737373; }
.avatar.pequeno { width:66px; height:66px; padding:3px; }
.avatar.pequeno > div { border-width:3px; }
.ig-btns { display:flex; gap:7px; padding:14px 22px 16px; }
.ig-btns span { flex:1; text-align:center; font:600 15px/1 'Inter'; padding:11px 0; border-radius:10px; background:#EFEFEF; color:#0B0F16; }
.ig-btns .azul { background:#0095F6; color:#fff; }
.ig-btns .agendar { background:#E8F1FE; color:#1D5BD8; }
.ig-tabs { display:flex; border-top:1px solid #DBDBDB; }
.ig-tabs span { flex:1; height:46px; display:grid; place-items:center; color:#A0A0A0; }
.ig-tabs .on { color:#0B0F16; box-shadow:inset 0 -2px 0 #0B0F16; }
.ig-tabs svg { width:24px; height:24px; }
.ig-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:3px; margin-bottom:3px; }
.bloco { aspect-ratio:1/1; position:relative; display:grid; place-items:center; overflow:hidden; color:rgba(255,255,255,.86); }
.bloco > svg { width:40%; height:40%; }
.bloco.com-foto:not(.ad)::after { content:""; position:absolute; inset:0; background:linear-gradient(to top, rgba(0,0,0,.38), rgba(0,0,0,0) 46%); }
.bloco .rot { z-index:2; position:absolute; left:50%; transform:translateX(-50%); white-space:nowrap; bottom:8px; font:600 12.5px/1 'Inter'; color:#fff; background:rgba(0,0,0,.42);
  padding:5px 9px; border-radius:999px; }
.bloco .preco { font:800 44px/1 'Inter'; color:#fff; letter-spacing:-.02em; }
.bloco.ad { display:grid; grid-template-columns:1fr 1fr; place-items:stretch; }
.bloco.ad > div { position:relative; display:grid; place-items:center; }
.bloco.ad .a { background:linear-gradient(160deg,#6a6f77,#2b2e33); }
.bloco.ad .d { background:radial-gradient(circle at 40% 25%, rgba(255,196,128,.45), rgba(255,196,128,0) 60%), linear-gradient(160deg,#4b3527,#1c1410); }
.bloco.ad svg { width:64%; height:64%; }
.bloco.ad .rot { bottom:6px; font-size:11px; padding:4px 7px; }
.bloco.ad::after { content:""; position:absolute; left:50%; top:0; bottom:0; width:2px; margin-left:-1px; background:#fff; }

.dm-topo { display:flex; align-items:center; gap:12px; padding:16px 18px; border-bottom:1px solid #EFEFEF; }
.dm-topo .ic { width:24px; height:24px; }
.dm-nome b { display:block; font-size:17px; }
.dm-nome small { font-size:13px; color:#737373; }
.dm-corpo { padding:12px 16px 10px; display:flex; flex-direction:column; gap:6px; }
.dm-hora { align-self:center; font-size:12px; color:#8E8E8E; margin:8px 0 2px; font-weight:600; }
.bolha { max-width:82%; padding:11px 15px; border-radius:22px; font-size:16.5px; line-height:1.32; }
.bolha.eu { align-self:flex-end; background:linear-gradient(135deg, #8C3BF5 0%, #3E7BFA 100%); color:#fff; }
.bolha.ela { align-self:flex-start; background:#EFEFEF; color:#0B0F16; }
.bolha.link { color:#00376B; font-weight:600; text-decoration:underline; }
.dm-visto { align-self:flex-end; font-size:12.5px; color:#8E8E8E; font-weight:600; margin-right:6px; }
.dm-campo { margin:6px 14px 14px; border:1px solid #DBDBDB; border-radius:999px; padding:8px 14px 8px 8px; display:flex; align-items:center;
  gap:10px; color:#8E8E8E; font-size:15px; }
.dm-campo .cam { width:32px; height:32px; border-radius:50%; background:#3797F0; color:#fff; display:grid; place-items:center; }
.dm-campo .cam svg { width:58%; height:58%; }
.dm.auto .dm-corpo { padding:16px; }
.dm-etiqueta { align-self:flex-start; font-size:12px; color:#1D5BD8; font-weight:700; background:#E8F1FE; padding:5px 10px;
  border-radius:999px; margin-bottom:4px; letter-spacing:.02em; }

.maps .busca { margin:14px; height:48px; border-radius:999px; background:#fff; box-shadow:0 2px 10px rgba(0,0,0,.16);
  display:flex; align-items:center; gap:10px; padding:0 16px; font-size:16px; }
.maps .busca .ic { width:22px; height:22px; color:#5f6368; }
.maps .mapa { height:96px; }
.res { display:flex; gap:12px; padding:11px 16px; border-top:1px solid #EEE; align-items:center; }
.res .foto { width:56px; height:56px; border-radius:10px; flex:none; }
.res b { display:block; font-size:16px; }
.av-g { font-size:13.5px; color:#3c4043; margin-top:2px; }
.estrelas { color:#F5B301; letter-spacing:1px; }
.aberto { font-size:13px; color:#188038; font-weight:600; margin-top:2px; }
.aberto span { color:#3c4043; font-weight:400; }
.res.vazio { margin:10px 14px 14px; border:2.5px dashed #FF4D4F; border-radius:14px; }
.res.vazio b { color:#9AA0A6; }
.res.vazio .av-g { color:#FF4D4F; font-weight:600; }
.res.vazio .foto { background:#F1F3F4; border:2px dashed #DADCE0; }

.post-topo { display:flex; align-items:center; gap:12px; padding:14px 16px; }
.post-topo b { display:block; font-size:16px; }
.post-topo .local { font-size:13.5px; }
.post-topo > .ic { margin-left:auto; width:22px; height:22px; }
.gmb .fotos { display:grid; grid-template-columns:2fr 1fr 1fr; gap:3px; height:100px; }
.gmb .fotos > div { display:grid; place-items:center; color:rgba(255,255,255,.86); }
.gmb .fotos svg { width:40px; height:40px; }
.gmb-info { padding:14px 18px 4px; }
.gmb-info b { font-size:22px; display:block; }
.gmb-info .cat { font-size:14px; color:#70757a; margin-top:2px; }
.gmb-info .av-g, .gmb-info .aberto { font-size:14px; }
.acoes { display:flex; justify-content:space-around; padding:12px 8px 16px; }
.acoes > div { display:flex; flex-direction:column; align-items:center; gap:6px; font-size:13px; color:#1a73e8; font-weight:600; }
.acoes i { width:44px; height:44px; border-radius:50%; border:1.5px solid #DADCE0; display:grid; place-items:center; color:#1a73e8; }
.acoes i svg { width:50%; height:50%; }
.acoes .cheio i { background:#1a73e8; color:#fff; border-color:#1a73e8; }

.comentario { display:flex; align-items:center; gap:14px; padding:12px 18px 12px 12px; border-radius:999px; }
.mini-cinza { width:40px; height:40px; border-radius:50%; background:linear-gradient(160deg,#cfd6df,#9aa5b4); flex:none; }
.comentario .kw { font:800 22px/1 'Inter'; color:#2F6BEA; letter-spacing:.02em; }
.comentario .pub { margin-left:auto; font:700 16px/1 'Inter'; color:#0095F6; }

/* óticas (09/12) */
.mini.av-otica, .avatar.av-otica > div { background:radial-gradient(circle at 35% 30%, #2f5287, #0B1A2C 75%); color:#CFE0FA; }
.bloco.anuncio { display:flex; flex-direction:column; align-items:center; justify-content:center; gap:5px; }
.bloco.anuncio small { font:800 10.5px/1 'Inter'; letter-spacing:.16em; opacity:.85; }
.bloco.anuncio b { font:900 18px/1 'Inter Display'; letter-spacing:.01em; }
.bloco.anuncio > svg { width:46%; height:30%; }
.post-top { display:flex; align-items:center; gap:10px; padding:12px 14px; font-size:15px; }
.post-top .ic { margin-left:auto; display:grid; place-items:center; }
.post-top .ic svg { width:24px; height:24px; }
.post-img { height:300px; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; color:#fff; }
.post-img.curta { height:160px; }
.post-img.baixa { height:250px; }
.card.comentario .kw { margin-left:16px; }
.post-img > svg { width:30%; height:30%; }
.post-img.anuncio-grande small { font:800 16px/1 'Inter'; letter-spacing:.22em; }
.post-img.anuncio-grande b { font:900 42px/1 'Inter Display'; letter-spacing:.01em; }
.post-acoes { display:flex; gap:16px; padding:11px 14px 4px; color:#0B0F16; }
.post-acoes svg { width:27px; height:27px; }
.post-leg { padding:4px 14px 10px; font-size:15.5px; line-height:1.36; }
.ver-coment { color:#8E8E8E; font-size:14px; padding:0 14px 8px; }
.coment { display:flex; flex-direction:column; gap:11px; padding:2px 14px 16px; }
.coment > div { font-size:15px; line-height:1.3; }
.coment small { display:block; color:#8E8E8E; font-size:12.5px; margin-top:3px; }
.preco-arte { gap:4px; background:radial-gradient(circle at 70% 20%, rgba(141,178,255,.35), rgba(141,178,255,0) 60%), linear-gradient(160deg,#1f375c,#0B1A2C); }
.preco-arte small { font:800 15px/1 'Inter'; letter-spacing:.18em; color:#BFD0EA; margin-bottom:10px; }
.preco-arte .apd { font:600 21px/1 'Inter'; }
.preco-arte b { font:900 78px/1 'Inter Display'; letter-spacing:-.03em; }
.preco-arte .parc { font:800 20px/1 'Inter'; background:#FFD84D; color:#0B1A2C; padding:8px 13px; border-radius:8px; margin-top:8px; }
.dq-row { display:flex; gap:16px; padding:6px 20px 20px; }
.dq { width:84px; text-align:center; font:500 12.5px/1.2 'Inter'; color:#0B0F16; }
.dq i { display:block; width:84px; height:84px; border-radius:50%; border:2.5px solid #DBDBDB; padding:5px; margin-bottom:7px; }
.dq i em { display:grid; place-items:center; width:100%; height:100%; border-radius:50%; font-style:normal;
  background:linear-gradient(160deg,#1f375c,#0B1A2C); color:#fff; }
.dq i em svg { width:52%; height:52%; }
.dq .rs { font:800 22px/1 'Inter'; }
.story { border-radius:18px; background:linear-gradient(170deg,#1f375c,#0B1A2C); color:#fff; padding:16px 16px 20px; height:300px;
  display:flex; flex-direction:column; gap:12px; box-shadow:0 18px 40px rgba(0,0,0,.35); }
.story .barra { height:3px; background:rgba(255,255,255,.45); border-radius:3px; margin-bottom:10px; }
.story small { font:600 13px/1.25 'Inter'; color:#BFD0EA; }
.story b { font:900 30px/1.05 'Inter Display'; letter-spacing:-.01em; }

/* bio em 3 linhas (21/12) */
.bio-passo { gap:5px; padding-bottom:6px; }
.bio-passo .esqueleto { display:block; height:13px; border-radius:7px; background:#E4E7EC; margin:4px 0 4px; }
.ig-bio.pb { padding-bottom:18px; }
.pilula { display:inline-block; margin:0 0 14px 4px; font:800 24px/1 'Inter'; letter-spacing:.1em; text-transform:uppercase;
  color:#fff; padding:12px 22px; border-radius:999px; }
.pilula.vermelha { background:#FF4D4F; }
.pilula.azul { background:#2F6BEA; }
.molde { padding:0 0 18px; }
.molde-topo { display:flex; justify-content:space-between; align-items:center; padding:16px 22px 12px; font-size:13.5px;
  color:#737373; border-bottom:1px solid #EFEFEF; margin-bottom:10px; }
.molde-topo b { color:#0B0F16; font-size:17px; }
.molde-linha { display:flex; align-items:center; gap:12px; padding:11px 22px; font-size:18px; line-height:1.5; }
.molde-linha i { width:28px; height:28px; border-radius:50%; background:#0F1E33; color:#fff; font:800 15px/28px 'Inter';
  text-align:center; flex:none; font-style:normal; }
.ph { font-style:normal; font-weight:700; color:#fff; background:#2F6BEA; padding:1px 7px 2px; border-radius:6px; white-space:nowrap; }
.molde-link { margin:10px 22px 0; padding-top:14px; border-top:1.5px dashed #DBDBDB; font-size:15.5px; color:#00376B; font-weight:600; }
"""

# Desenha círculos "à caneta" e setas depois que a página monta. Também confere se o texto
# de cada tela invade o palco do exemplo e devolve os avisos.
ANOTAR_JS = r"""
() => {
  const NS = 'http://www.w3.org/2000/svg';
  const rng = (s) => () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const suave = (p) => { let d = `M${p[0][0].toFixed(1)},${p[0][1].toFixed(1)}`;
    for (let i = 0; i < p.length - 1; i++) { const a = p[i-1] || p[i], b = p[i], c = p[i+1], e = p[i+2] || c;
      d += ` C${(b[0]+(c[0]-a[0])/6).toFixed(1)},${(b[1]+(c[1]-a[1])/6).toFixed(1)} ${(c[0]-(e[0]-b[0])/6).toFixed(1)},${(c[1]-(e[1]-b[1])/6).toFixed(1)} ${c[0].toFixed(1)},${c[1].toFixed(1)}`; }
    return d; };
  const elipse = (cx, cy, rx, ry, seed) => { const r = rng(seed); const f1 = r()*6.28, f2 = r()*6.28;
    const ini = -Math.PI/2 - 0.9 + r()*0.4, voltas = 1.1, n = 60, p = [];
    const kx = Math.min(0.06, 4/Math.max(rx, 1)), ky = Math.min(0.06, 4/Math.max(ry, 1));
    for (let i = 0; i <= n; i++) { const f = i/n, t = ini + voltas*2*Math.PI*f, q = Math.max(0, (f-0.88)/0.12);
      p.push([cx + rx*(1+0.02*Math.sin(2*t+f1))*(1 - kx*q)*Math.cos(t), cy + ry*(1+0.03*Math.sin(3*t+f2))*(1 - ky*q)*Math.sin(t)]); }
    return suave(p); };
  const seta = (x1, y1, x2, y2, curva) => { const mx = (x1+x2)/2, my = (y1+y2)/2, dx = x2-x1, dy = y2-y1;
    const cx = mx - dy*curva, cy = my + dx*curva; let tx = x2-cx, ty = y2-cy; const L = Math.hypot(tx, ty) || 1; tx /= L; ty /= L;
    const a = 26, g = 0.5, h = (s) => [x2 - a*(tx*Math.cos(s*g) - ty*Math.sin(s*g)), y2 - a*(ty*Math.cos(s*g) + tx*Math.sin(s*g))];
    const h1 = h(1), h2 = h(-1);
    return `M${x1.toFixed(1)},${y1.toFixed(1)} Q${cx.toFixed(1)},${cy.toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)} M${h1[0].toFixed(1)},${h1[1].toFixed(1)} L${x2.toFixed(1)},${y2.toFixed(1)} L${h2[0].toFixed(1)},${h2[1].toFixed(1)}`; };
  const avisos = [];
  document.querySelectorAll('.slide').forEach((sl, si) => {
    const R = sl.getBoundingClientRect();
    const caixa = (el) => { const b = el.getBoundingClientRect(); return {x: b.left - R.left, y: b.top - R.top, w: b.width, h: b.height}; };
    const ov = document.createElementNS(NS, 'svg'); ov.setAttribute('class', 'anot');
    ov.setAttribute('width', R.width); ov.setAttribute('height', R.height); ov.setAttribute('viewBox', `0 0 ${R.width} ${R.height}`);
    sl.appendChild(ov);
    const traco = (d, cor, esp) => { const p = document.createElementNS(NS, 'path'); p.setAttribute('d', d); p.setAttribute('fill', 'none');
      p.setAttribute('stroke', cor); p.setAttribute('stroke-width', esp); p.setAttribute('stroke-linecap', 'round');
      p.setAttribute('stroke-linejoin', 'round'); ov.appendChild(p); return p; };
    const tx0 = sl.querySelector('.texto'), pc0 = sl.querySelector('.palco');
    if (tx0 && pc0) { const b = tx0.getBoundingClientRect(); pc0.style.top = Math.round(b.bottom - R.top + 40) + 'px'; }
    let seed = 11 + si*17;
    const pads = new Map();
    sl.querySelectorAll('[data-circulo]').forEach((el) => {
      const b = caixa(el), pad = parseFloat(el.dataset.pad || '16'); pads.set(el, pad);
      const pady = el.dataset.pady !== undefined ? parseFloat(el.dataset.pady) : pad*0.9;
      const p = traco(elipse(b.x + b.w/2, b.y + b.h/2, b.w/2 + pad, b.h/2 + pady, seed++), el.dataset.circulo, 6);
      p.setAttribute('transform', `rotate(${(seed % 5) - 2} ${b.x + b.w/2} ${b.y + b.h/2})`);
    });
    sl.querySelectorAll('[data-seta]').forEach((el) => {
      const alvo = sl.querySelector(el.dataset.seta); if (!alvo) { avisos.push(`tela ${si+1}: alvo ${el.dataset.seta} não existe`); return; }
      const a = caixa(el), t = caixa(alvo), cor = getComputedStyle(el).color;
      const g = 12, pt = (pads.get(alvo) || 0) + 14;
      const pontoA = {esq: [a.x - g, a.y + a.h*0.55], dir: [a.x + a.w + g, a.y + a.h*0.55], baixo: [a.x + a.w*0.35, a.y + a.h + g], cima: [a.x + a.w/2, a.y - g]}[el.dataset.de || 'baixo'];
      const pontoT = {esq: [t.x - pt, t.y + t.h/2], dir: [t.x + t.w + pt, t.y + t.h/2], cima: [t.x + t.w/2, t.y - pt], baixo: [t.x + t.w/2, t.y + t.h + pt]}[el.dataset.ate || 'esq'];
      const sinal = (pontoT[0] < pontoA[0]) ? -1 : 1;
      traco(seta(pontoA[0], pontoA[1], pontoT[0], pontoT[1], 0.22 * sinal * (el.dataset.de === 'baixo' ? -1 : 1)), cor, 5);
    });
    sl.querySelectorAll('[data-circulo]').forEach((el) => { const b = caixa(el);
      if (b.y + b.h > R.height - 175) avisos.push(`tela ${si+1}: ${el.id || el.textContent.trim().slice(0, 20)} cai no degradê (${Math.round(b.y + b.h)})`); });
    sl.querySelectorAll('.nota, .carimbo').forEach((el) => { const b = caixa(el);
      if (b.x < 40 || b.x + b.w > R.width - 40) avisos.push(`tela ${si+1}: "${el.textContent.trim().slice(0, 20)}" encosta na borda`); });
  });
  return avisos;
}
"""


def documento(corpo: str) -> str:
    caveat = "data:font/ttf;base64," + base64.b64encode(FONTE_MAO.read_bytes()).decode()
    css = (CSS.replace("%%CAVEAT%%", caveat)
           .replace("%%GRAO_ESCURO%%", ruido(False))
           .replace("%%GRAO_CLARO%%", ruido(True)))
    return ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
            f"<style>{css}</style></head><body>{corpo}</body></html>")


async def gerar(arquivo: pathlib.Path) -> pathlib.Path:
    global PASTA_FOTOS
    dados = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    PASTA_FOTOS = IMAGENS / dados.get("imagens", dados["slug"])
    _FOTOS.clear()
    telas = dados["telas"]
    total = len(telas)
    destino = RAIZ / "saida" / dados["slug"]
    destino.mkdir(parents=True, exist_ok=True)
    blocos = [tela(i, total, s) for i, s in enumerate(telas, start=1)]

    async with async_playwright() as p:
        navegador = await p.chromium.launch(executable_path=CHROME)
        pagina = await navegador.new_page(viewport={"width": LARGURA, "height": ALTURA}, device_scale_factor=1)
        pngs = []
        for i, bloco_html in enumerate(blocos, start=1):
            await pagina.set_content(documento(bloco_html), wait_until="load")
            await pagina.evaluate("document.fonts.ready")
            for aviso in await pagina.evaluate(ANOTAR_JS):
                print(f"aviso: {aviso.replace('tela 1', f'tela {i}')}")
            caminho = destino / f"{i:02d}.png"
            await pagina.screenshot(path=str(caminho))
            pngs.append(caminho)
        alternativa = telas[0].get("alternativa")
        if alternativa:
            await pagina.set_content(documento(tela(1, total, {**telas[0], **alternativa})), wait_until="load")
            await pagina.evaluate("document.fonts.ready")
            await pagina.evaluate(ANOTAR_JS)
            await pagina.screenshot(path=str(destino / "01-opcao-b.png"))
        await pagina.set_content(documento("".join(blocos)), wait_until="load")
        await pagina.evaluate("document.fonts.ready")
        await pagina.evaluate(ANOTAR_JS)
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
