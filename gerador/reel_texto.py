"""Gerador de Reels de texto do @socialmediaj (frases em sequência sobre fotos e cartões).

Lê um YAML de conteudo/ com "formato: reel_texto" e gera, em saida/<slug>/, os mesmos
arquivos do gerador de Reels de tela: reel.mp4, capa.png, previa.png e legenda.txt.

Tipos de cena (lista "cenas" no YAML, em ordem):
  - foto_texto: foto de fundo com zoom lento e frases grandes que entram com a voz;
  - cartao: cartão azul-marinho com título, apoio e um selo de local;
  - galeria: fotos em corte seco, cada uma com um rótulo, trocando junto com as palavras;
  - whatsapp: lista de conversas do WhatsApp Business chegando uma a uma (exemplo fictício);
  - lista: título e itens com letra (ex.: Método MOVE), cada item entra com a sua fala;
  - chamada: tela final com a palavra-chave na caixa de comentário e a lista de ganhos.

Tempos: "s4" (início da fala s4), "s4.fim", "s4+0.3" e "s5:ótica" (quando a palavra
"ótica" começa dentro da fala s5, pela contagem de sílabas).

Uso:
    python gerador/reel_texto.py conteudo/2026-11-30-apresentacao.yml [--quadros 0,5,9.5]
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import pathlib
import re
import sys
import unicodedata

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from gerar import ACCENT, ACCENT_ON_NAVY, FONTE_MAO, NAVY, RED, SILVER, ruido  # noqa: E402
from reel import CHECK, ao_longo, encaixar, marcar, renderizar, resolver, silabas  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()


def fabrica_tempo(falas: list[dict], tempos: dict, voz: list):
    textos = {f["id"]: f["texto"] for f in falas}

    def T(ref) -> float:
        m = re.fullmatch(r"\s*(s\d+):(.+?)\s*([+-]\s*[\d.]+)?\s*", str(ref))
        if not m:
            return resolver(ref, tempos)
        fid, palavra = m.group(1), _norm(m.group(2))
        palavras = re.findall(r"[\wÀ-ú-]+", textos[fid])
        total = sum(silabas(p) for p in palavras)
        antes = 0
        for p in palavras:
            if _norm(p) == palavra:
                break
            antes += silabas(p)
        else:
            raise ValueError(f"palavra '{palavra}' não está na fala {fid}")
        a, b = tempos[fid]
        t = ao_longo(a, b, voz, antes / total)
        return t + (float(m.group(3).replace(" ", "")) if m.group(3) else 0.0)
    return T


def uri(caminho: pathlib.Path) -> str:
    tipo = "png" if caminho.suffix.lower() == ".png" else "jpeg"
    return f"data:image/{tipo};base64," + base64.b64encode(caminho.read_bytes()).decode()


def achar_foto(pasta: pathlib.Path, nome: str) -> pathlib.Path:
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        c = pasta / f"{nome}{ext}"
        if c.exists():
            return c
    raise FileNotFoundError(f"foto '{nome}' não está em {pasta}")


def anim(t0: float, t1: float | None = None, tipo: str = "sobe", dur: float = 0.28) -> str:
    a = f' data-t0="{t0:.3f}" data-anim="{tipo}" data-dur="{dur}"'
    return a + (f' data-t1="{t1:.3f}"' if t1 is not None else "")


CSS = """
@font-face { font-family:'Caveat'; src:url(%%CAVEAT%%) format('truetype'); font-weight:400 700; }
* { margin:0; padding:0; box-sizing:border-box; }
html, body { width:1080px; height:1920px; background:%%NAVY%%; overflow:hidden; }
body { font-family:'Inter','Noto Color Emoji',sans-serif; -webkit-font-smoothing:antialiased; color:#fff; }
#palco { position:relative; width:1080px; height:1920px; overflow:hidden; background:%%NAVY%%; }
mark { background:%%ACCENT%%; color:#fff; padding:0 .14em; border-radius:.14em; -webkit-box-decoration-break:clone; }
.cena { position:absolute; inset:0; opacity:0; overflow:hidden; }
.fundo-navy { background:radial-gradient(120% 70% at 50% 0%, #17304F 0%, %%NAVY%% 55%, #0A1626 100%); }
.fundo-navy::after { content:''; position:absolute; inset:0; background:url(%%GRAO%%); opacity:.9; pointer-events:none; }
.foto { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; transform-origin:50% 42%; }
.veu-baixo::after { content:''; position:absolute; inset:0;
  background:linear-gradient(180deg, rgba(8,14,24,.55) 0%, rgba(8,14,24,.15) 30%, rgba(8,14,24,.35) 55%, rgba(8,14,24,.92) 100%); }
#selo { position:absolute; left:60px; top:214px; z-index:20; display:flex; align-items:center; gap:16px; }
.pilula { display:inline-flex; align-items:center; gap:10px; font:800 25px/1 'Inter'; letter-spacing:.09em;
  text-transform:uppercase; color:#fff; background:%%ACCENT%%; padding:11px 16px 10px; border-radius:10px; }

/* foto_texto */
.frases { position:absolute; left:60px; right:60px; top:330px; z-index:3; }
.frases.baixo { top:1010px; }
.frase { font-family:'Inter Display'; font-weight:900; font-size:108px; line-height:.98; letter-spacing:-.045em;
  text-shadow:0 6px 40px rgba(0,0,0,.55); opacity:0; }
.frase + .frase { margin-top:26px; }

/* cartao */
.cartao-txt { position:absolute; left:60px; right:60px; top:700px; z-index:3; }
.cartao-txt h2 { font-family:'Inter Display'; font-weight:900; font-size:132px; line-height:.95; letter-spacing:-.05em; opacity:0; }
.cartao-txt p { margin-top:30px; font:600 58px/1.15 'Inter'; color:%%SILVER%%; letter-spacing:-.01em; opacity:0; }
.local { margin-top:46px; display:inline-flex; align-items:center; gap:14px; font:700 40px/1 'Inter'; color:#fff;
  background:rgba(141,178,255,.14); border:2px solid rgba(141,178,255,.45); padding:16px 26px 16px 20px; border-radius:999px; opacity:0; }
.local svg { width:40px; height:40px; }

/* galeria */
.rotulo { position:absolute; left:60px; top:1190px; z-index:4; font:800 64px/1 'Inter Display'; letter-spacing:-.02em;
  background:#fff; color:%%NAVY%%; padding:20px 32px 22px; border-radius:20px; box-shadow:0 20px 60px rgba(0,0,0,.45); opacity:0; }

/* whatsapp */
.titulo-cena { position:absolute; left:60px; right:60px; top:310px; font-family:'Inter Display'; font-weight:900; font-size:86px;
  line-height:1.07; letter-spacing:-.045em; opacity:0; z-index:3; }
.wa { position:absolute; left:80px; right:80px; top:560px; border-radius:34px; overflow:hidden; background:#fff; color:#111B21;
  box-shadow:0 40px 90px rgba(0,0,0,.5); z-index:3; opacity:0; }
.wa-topo { background:#008069; color:#fff; padding:30px 34px 26px; font:700 40px/1 'Inter'; display:flex; align-items:center; gap:16px; }
.wa-topo small { font:600 24px/1 'Inter'; opacity:.85; margin-left:auto; letter-spacing:.02em; }
.wa-item { display:flex; align-items:center; gap:24px; padding:26px 32px; border-bottom:1px solid #E9EDEF; opacity:0; }
.wa-av { width:92px; height:92px; border-radius:50%; flex:none; display:grid; place-items:center; color:#fff; font:800 36px/1 'Inter'; }
.wa-meio { flex:1; min-width:0; }
.wa-nome { font:700 34px/1.1 'Inter'; color:#111B21; }
.wa-msg { margin-top:10px; font:500 31px/1.2 'Inter'; color:#54656F; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.wa-dir { text-align:right; flex:none; }
.wa-hora { font:600 24px/1 'Inter'; color:#1FA855; }
.wa-badge { margin:12px 0 0 auto; width:40px; height:40px; border-radius:50%; background:#25D366; color:#fff; font:800 23px/40px 'Inter'; text-align:center; }
.ficticio { position:absolute; left:80px; top:0; font:600 24px/1 'Inter'; color:%%SILVER%%; z-index:3; opacity:0; }

/* lista */
.itens { position:absolute; left:60px; right:60px; top:640px; z-index:3; }
.item { display:flex; align-items:center; gap:30px; opacity:0; }
.item + .item { margin-top:40px; }
.letra { flex:none; width:112px; height:112px; border-radius:24px; background:%%ACCENT%%; display:grid; place-items:center;
  font-family:'Inter Display'; font-weight:900; font-size:72px; letter-spacing:-.02em; color:#fff; }
.item span { font:600 48px/1.12 'Inter'; letter-spacing:-.015em; color:#E8ECF3; }
.item .ini { font-weight:800; color:%%ACCENT_ON_NAVY%%; }
/* lista grande (Reels sem narração, em que o texto é o conteúdo) */
.grande .itens { top:700px; }
.grande .item + .item { margin-top:70px; }
.grande .letra { width:136px; height:136px; font-size:68px; }
.grande .item span { font-size:64px; line-height:1.1; }

/* chamada */
.ch-titulo { position:absolute; left:60px; right:60px; top:420px; font-family:'Inter Display'; font-weight:900; font-size:108px;
  line-height:1.03; letter-spacing:-.045em; opacity:0; z-index:3; }
.comentario { position:absolute; left:60px; width:930px; top:800px; display:flex; align-items:center; gap:22px; background:#fff;
  color:#0B0F16; border-radius:26px; padding:26px 30px; box-shadow:0 30px 80px rgba(0,0,0,.45); opacity:0; z-index:3; }
.comentario .av { width:72px; height:72px; border-radius:50%; flex:none; background:linear-gradient(135deg,#8DB2FF,#2F6BEA); }
.comentario .campo { flex:1; padding-left:18px; }
.comentario .kw { font:800 46px/1 'Inter'; color:%%ACCENT%%; letter-spacing:.02em; }
.comentario .pub { font:700 32px/1 'Inter'; color:#0095F6; }
.ganhos { position:absolute; left:60px; right:60px; top:1010px; list-style:none; z-index:3; }
.ganhos li { display:flex; align-items:center; gap:24px; font:600 46px/1.2 'Inter'; color:#fff; opacity:0; }
.ganhos li + li { margin-top:30px; }
.ganhos .ok { flex:none; width:60px; height:60px; border-radius:50%; background:%%ACCENT%%; display:grid; place-items:center; }
.ganhos .ok svg { width:34px; height:34px; }

/* placar */
.pl-cards { position:absolute; left:60px; right:60px; top:440px; display:grid; grid-template-columns:1fr 1fr; gap:24px; z-index:3; }
.pl-card { position:relative; height:400px; border-radius:28px; overflow:hidden; box-shadow:0 30px 70px rgba(0,0,0,.45); opacity:0; }
.pl-card img { width:100%; height:100%; object-fit:cover; display:block; }
.pl-card::after { content:''; position:absolute; inset:0; background:linear-gradient(180deg, rgba(8,14,24,0) 50%, rgba(8,14,24,.88) 100%); }
.pl-nome { position:absolute; left:26px; bottom:24px; z-index:2; font:900 46px/1 'Inter Display'; letter-spacing:-.02em; }
.pl-tabela { position:absolute; left:60px; right:60px; top:868px; z-index:3; }
.pl-linha { position:relative; display:grid; grid-template-columns:1fr 1fr; column-gap:24px; padding-top:38px; }
.pl-linha + .pl-linha { margin-top:12px; border-top:2px solid rgba(255,255,255,.08); }
.pl-rot { position:absolute; left:0; right:0; top:8px; text-align:center; font:800 24px/1 'Inter'; letter-spacing:.14em;
  text-transform:uppercase; color:%%SILVER%%; opacity:0; }
.pl-cel { position:relative; height:70px; }
.pl-cel > span { position:absolute; inset:0; display:grid; place-items:center; font:900 62px/1 'Inter Display'; letter-spacing:-.03em; opacity:0; }
.pl-cel b { font-weight:900; }
.pl-q { color:%%ACCENT_ON_NAVY%%; }
.pl-bom { color:#4ADE80; }
.pl-ruim { color:#FF7A7A; }
.pl-fic { top:1372px; left:60px; }
body.capa .titulo-cena { top:350px; }
body.capa .pl-cards { top:470px; }
body.capa .pl-tabela { top:898px; }
body.capa .pl-fic { top:1396px; }

#legenda { position:absolute; left:60px; width:880px; top:1410px; height:190px; display:flex; align-items:center;
  justify-content:center; text-align:center; z-index:30; font-family:'Inter Display'; font-weight:900; font-size:68px;
  line-height:1.08; letter-spacing:-.03em; text-shadow:0 4px 22px rgba(0,0,0,.55); }
#legenda span { display:inline-block; transform-origin:50% 60%; }
svg.tinta { position:absolute; left:0; top:0; overflow:visible; pointer-events:none; z-index:5; }

body.capa #legenda { display:none; }
body.capa #selo { top:284px; }
body.capa .capa-mostra { opacity:1 !important; transform:none !important; }
"""

JS = r"""
const D = window.DADOS;
const sai = (t) => 1 - Math.pow(1 - t, 3);
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const anims = [...document.querySelectorAll('[data-t0]')].map((el) => ({
  el, t0: +el.dataset.t0, t1: el.dataset.t1 !== undefined ? +el.dataset.t1 : null,
  tipo: el.dataset.anim || 'sobe', dur: +(el.dataset.dur || 0.28) }));
const kbs = [...document.querySelectorAll('[data-kb]')].map((el) => { const [a, b, s0, s1] = el.dataset.kb.split(',').map(Number); return {el, a, b, s0, s1}; });
// círculo à caneta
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
const tintas = [];
document.querySelectorAll('[data-circulo]').forEach((el, i) => {
  const cena = el.closest('.cena'), R = cena.getBoundingClientRect(), b = el.getBoundingClientRect();
  const NS = 'http://www.w3.org/2000/svg', sv = document.createElementNS(NS, 'svg');
  sv.setAttribute('class', 'tinta'); sv.setAttribute('width', 1080); sv.setAttribute('height', 1920);
  const p = document.createElementNS(NS, 'path');
  p.setAttribute('d', elipse(b.left - R.left + b.width/2, b.top - R.top + b.height/2, b.width/2 + 34, b.height/2 + 26, 29 + i * 7));
  p.setAttribute('fill', 'none'); p.setAttribute('stroke', el.dataset.circulo); p.setAttribute('stroke-width', 7);
  p.setAttribute('stroke-linecap', 'round'); sv.appendChild(p); cena.appendChild(sv);
  const L = p.getTotalLength(); p.style.strokeDasharray = L; p.style.strokeDashoffset = L;
  tintas.push({p, L, t0: +el.dataset.circuloEm});
});
let legAtual = -1;
const leg = document.querySelector('#legenda');
window.render = (t) => {
  for (const a of anims) {
    const ent = clamp((t - a.t0) / a.dur), sa = a.t1 === null ? 0 : clamp((t - a.t1) / Math.min(a.dur, 0.2));
    const op = (t < a.t0 ? 0 : (a.tipo === 'corte' ? 1 : sai(ent))) * (1 - sa);
    a.el.style.opacity = op.toFixed(3);
    const k = 1 - sai(ent);
    a.el.style.transform = a.tipo === 'pop' ? `scale(${(0.86 + 0.14 * (1 - k)).toFixed(3)})`
      : a.tipo === 'direita' ? `translateX(${(70 * k).toFixed(1)}px)`
      : a.tipo === 'sobe' ? `translateY(${(34 * k).toFixed(1)}px)` : 'none';
  }
  for (const k of kbs) {
    const p = clamp((t - k.a) / Math.max(k.b - k.a, 0.01));
    k.el.style.transform = `scale(${(k.s0 + (k.s1 - k.s0) * p).toFixed(4)})`;
  }
  for (const c of tintas) {
    const pr = clamp((t - c.t0) / 0.5); c.p.style.strokeDashoffset = (c.L * (1 - sai(pr))).toFixed(1);
    c.p.style.opacity = t < c.t0 ? 0 : 1;
  }
  let idx = -1;
  for (let i = 0; i < D.legendas.length; i++) if (t >= D.legendas[i].t0 && t < D.legendas[i].t1) idx = i;
  if (idx !== legAtual) { leg.innerHTML = idx >= 0 ? `<span>${D.legendas[idx].html}</span>` : ''; legAtual = idx; }
  if (idx >= 0) {
    const pr = clamp((t - D.legendas[idx].t0) / 0.12);
    leg.firstChild.style.transform = `scale(${(0.9 + 0.1 * sai(pr)).toFixed(3)})`;
    leg.firstChild.style.opacity = (0.35 + 0.65 * sai(pr)).toFixed(3);
  }
};
"""

PINO = ('<svg viewBox="0 0 24 24" fill="none" stroke="#8DB2FF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.6"/></svg>')
CORES_AV = ["#E4572E", "#2F6BEA", "#17A398", "#B5179E", "#F4A259", "#5C6BC0"]


def montar(dados: dict, T, legendas: list, total: float) -> str:
    pasta = RAIZ / dados["pasta_fotos"]
    cenas = dados["cenas"]
    partes = []
    for i, c in enumerate(cenas):
        de = T(c.get("de", 0))
        ate = T(c["ate"]) if c.get("ate") is not None else total + 1
        primeira = i == 0
        cena_anim = anim(de, ate, "corte" if primeira else "fade", 0.14)
        tipo = c["tipo"]
        if tipo == "foto_texto":
            foto = uri(achar_foto(pasta, c["foto"]))
            frases = "".join(
                f'<div class="frase capa-mostra"{anim(T(f["t"]), None, "corte" if T(f["t"]) <= 0.01 else "sobe", 0.3)}>'
                f'{marcar(f["texto"])}</div>' for f in c["linhas"])
            partes.append(f'<div class="cena veu-baixo"{cena_anim}>'
                          f'<img class="foto" src="{foto}" data-kb="{de:.3f},{ate:.3f},1.0,1.08">'
                          f'<div class="frases{" baixo" if c.get("posicao") == "baixo" else ""}">{frases}</div></div>')
        elif tipo == "cartao":
            partes.append(
                f'<div class="cena fundo-navy"{cena_anim}><div class="cartao-txt">'
                f'<h2{anim(de + 0.05, None, "sobe", 0.3)}>{marcar(c["titulo"])}</h2>'
                f'<p{anim(T(c.get("apoio_em", c.get("de", 0))) + 0.15, None, "sobe", 0.3)}>{marcar(c["apoio"])}</p>'
                f'<div class="local"{anim(T(c.get("local_em", c.get("de", 0))) + 0.35, None, "pop", 0.3)}>{PINO}'
                f'{html.escape(c["local"])}</div></div></div>')
        elif tipo == "galeria":
            fotos = c["fotos"]
            blocos = []
            for j, f in enumerate(fotos):
                t0 = T(f["t"])
                t1 = T(fotos[j + 1]["t"]) if j + 1 < len(fotos) else None
                src = uri(achar_foto(pasta, f["foto"]))
                fim_kb = t1 if t1 is not None else ate
                blocos.append(f'<img class="foto"{anim(t0, None, "corte", 0.01)} src="{src}" '
                              f'data-kb="{t0:.3f},{fim_kb:.3f},1.04,1.12" style="z-index:{j + 1}">')
                if f.get("rotulo"):
                    tr = T(f.get("rotulo_em", f["t"]))
                    blocos.append(f'<div class="rotulo"{anim(tr, t1, "pop", 0.2)} style="z-index:{20 + j}">'
                                  f'{html.escape(f["rotulo"])}</div>')
            partes.append(f'<div class="cena veu-baixo"{cena_anim}>{"".join(blocos)}</div>')
        elif tipo == "whatsapp":
            itens = []
            for j, cv in enumerate(c["conversas"]):
                ini = "".join(p[0] for p in cv["nome"].split()[:2]).upper()
                itens.append(
                    f'<div class="wa-item"{anim(T(cv["t"]), None, "direita", 0.25)}>'
                    f'<span class="wa-av" style="background:{CORES_AV[j % len(CORES_AV)]}">{html.escape(ini)}</span>'
                    f'<div class="wa-meio"><div class="wa-nome">{html.escape(cv["nome"])}</div>'
                    f'<div class="wa-msg">{html.escape(cv["msg"])}</div></div>'
                    f'<div class="wa-dir"><div class="wa-hora">{html.escape(cv["hora"])}</div><div class="wa-badge">1</div></div></div>')
            altura = 560 + 108 + 145 * len(c["conversas"]) + 26
            partes.append(
                f'<div class="cena fundo-navy"{cena_anim}>'
                f'<div class="titulo-cena"{anim(de + 0.05, None, "sobe", 0.3)}>{marcar(c["titulo"])}</div>'
                f'<div class="wa"{anim(de + 0.1, None, "sobe", 0.3)}><div class="wa-topo">WhatsApp Business<small>CONVERSAS</small></div>'
                f'{"".join(itens)}</div>'
                f'<div class="ficticio" style="top:{altura}px"{anim(de + 0.4, None, "fade", 0.3)}>exemplo fictício</div></div>')
        elif tipo == "lista":
            def item_html(texto: str) -> str:
                # primeira palavra destacada (a que dá a letra) e sem palavra sozinha na última linha
                primeira, _, resto = texto.partition(" ")
                resto = html.escape(resto)
                if " " in resto:
                    a, _, b = resto.rpartition(" ")
                    resto = f"{a}\u00a0{b}"
                return f'<b class="ini">{html.escape(primeira)}</b> {resto}'
            itens = "".join(
                f'<div class="item"{anim(T(it["t"]), None, "direita", 0.28)}><span class="letra">{html.escape(it["letra"])}</span>'
                f'<span>{item_html(it["texto"])}</span></div>' for it in c["itens"])
            grande = " grande" if c.get("grande") else ""
            partes.append(
                f'<div class="cena fundo-navy{grande}"{cena_anim}>'
                f'<div class="titulo-cena"{anim(T(c.get("titulo_em", c.get("de", 0))), None, "sobe", 0.3)}>{marcar(c["titulo"])}</div>'
                f'<div class="itens">{itens}</div></div>')
        elif tipo == "chamada":
            ganhos = "".join(
                f'<li{anim(T(g["t"]), None, "sobe", 0.28)}><span class="ok">{CHECK}</span>{html.escape(g["texto"])}</li>'
                for g in c.get("ganhos", []))
            kw_em = T(c["palavra_em"])
            partes.append(
                f'<div class="cena fundo-navy"{cena_anim}>'
                f'<div class="ch-titulo"{anim(de + 0.05, None, "sobe", 0.3)}>{marcar(c["titulo"])}</div>'
                f'<div class="comentario"{anim(kw_em - 0.05, None, "pop", 0.25)}><span class="av"></span><span class="campo">'
                f'<span class="kw" data-circulo="{ACCENT}" data-circulo-em="{kw_em + 0.3:.3f}">{html.escape(c["palavra"])}</span>'
                f'</span><span class="pub">Publicar</span></div><ul class="ganhos">{ganhos}</ul></div>')
        elif tipo == "placar":
            # Comparação A x B: duas fotos e uma tabela cujos valores entram com a fala.
            # Linha com oculto_em mostra "???" até o valor entrar; destaque (a ou b) pinta o lado bom de verde.
            titulos = c.get("titulos") or [{"t": c.get("de", 0), "texto": c["titulo"]}]
            tit = "".join(
                f'<div class="titulo-cena"{anim(T(x["t"]), T(x["ate"]) if x.get("ate") is not None else None, "sobe", 0.3)}>'
                f'{marcar(x["texto"])}</div>' for x in titulos)
            cards = "".join(
                f'<div class="pl-card"{anim(T(l.get("t", 0)), None, "sobe", 0.3)}>'
                f'<img src="{uri(achar_foto(pasta, l["foto"]))}" style="object-position:{l.get("posicao", "50% 50%")}"><span class="pl-nome">{html.escape(l["nome"])}</span></div>'
                for l in c["lados"])
            linhas = []
            for ln in c["linhas"]:
                celulas = []
                for k in ("a", "b"):
                    t_val = T(ln[f"t_{k}"])
                    cls = "pl-val"
                    if ln.get("destaque"):
                        cls += " pl-bom" if ln["destaque"] == k else " pl-ruim"
                    texto_val = html.escape(str(ln[k]))
                    if ln.get("destaque") == k and ln.get("circulo_em") is not None:
                        texto_val = f'<b data-circulo="#4ADE80" data-circulo-em="{T(ln["circulo_em"]):.3f}">{texto_val}</b>'
                    oculto = ""
                    if ln.get("oculto_em") is not None:
                        t_q = T(ln["oculto_em"]) + (0.15 if k == "b" else 0)
                        oculto = f'<span class="pl-q"{anim(t_q, t_val - 0.05, "pop", 0.22)}>???</span>'
                    celulas.append(f'<div class="pl-cel">{oculto}<span class="{cls}"{anim(t_val, None, "pop", 0.25)}>{texto_val}</span></div>')
                t_rot = T(ln["t_a"]) if ln.get("oculto_em") is None else min(T(ln["t_a"]), T(ln["oculto_em"]))
                linhas.append(f'<div class="pl-linha"><div class="pl-rot"{anim(max(t_rot - 0.1, 0), None, "fade", 0.25)}>'
                              f'{html.escape(ln["rotulo"])}</div>{"".join(celulas)}</div>')
            partes.append(
                f'<div class="cena fundo-navy"{cena_anim}>{tit}'
                f'<div class="pl-cards">{cards}</div><div class="pl-tabela">{"".join(linhas)}</div>'
                f'<div class="ficticio pl-fic"{anim(de + 0.4, None, "fade", 0.3)}>{html.escape(c.get("aviso", "valores de exemplo"))}</div></div>')
        else:
            raise ValueError(f"tipo de cena desconhecido: {tipo}")
    caveat = "data:font/ttf;base64," + base64.b64encode(FONTE_MAO.read_bytes()).decode()
    css = (CSS.replace("%%CAVEAT%%", caveat).replace("%%GRAO%%", ruido(False)).replace("%%NAVY%%", NAVY)
           .replace("%%ACCENT%%", ACCENT).replace("%%ACCENT_ON_NAVY%%", ACCENT_ON_NAVY)
           .replace("%%SILVER%%", SILVER).replace("%%RED%%", RED))
    corpo = (f'<div id="palco">{"".join(partes)}'
             f'<div id="selo"><span class="pilula">{html.escape(dados["selo"])}</span></div>'
             '<div id="legenda"></div></div>')
    return ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
            f"<style>{css}</style></head><body>{corpo}"
            f"<script>window.DADOS = {json.dumps({'legendas': legendas})};</script><script>{JS}</script></body></html>")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arquivo")
    ap.add_argument("--sem-audio", action="store_true")
    ap.add_argument("--quadros")
    a = ap.parse_args()
    dados = yaml.safe_load(pathlib.Path(a.arquivo).read_text(encoding="utf-8"))
    destino = RAIZ / "saida" / dados["slug"]
    destino.mkdir(parents=True, exist_ok=True)
    audio = RAIZ / dados["audio"] if dados.get("audio") and not a.sem_audio else None
    if audio and not audio.exists():
        print(f"áudio não encontrado ({audio}); usando tempos estimados")
        audio = None
    falas = dados["falas"]
    tempos, duracao, voz = encaixar(falas, audio)
    total = max(tempos[falas[-1]["id"]][1] + dados.get("segura_no_fim", 2.0), duracao + 0.3)
    for f in falas:
        a0, b0 = tempos[f["id"]]
        print(f"  {f['id']:>4}  {a0:6.2f} – {b0:6.2f}  {f['texto']}")
    print(f"  duração do Reel: {total:.2f} s")
    T = fabrica_tempo(falas, tempos, voz)
    legendas = []
    for f in falas:
        pedacos = f.get("legenda") or []
        if not pedacos:
            continue
        a0, b0 = tempos[f["id"]]
        pesos = [max(1, silabas(re.sub(r"[\[\]]", "", p))) for p in pedacos]
        acc = 0
        for p, w in zip(pedacos, pesos):
            t0 = ao_longo(a0, b0, voz, acc / sum(pesos))
            acc += w
            legendas.append({"t0": t0 - 0.06, "t1": ao_longo(a0, b0, voz, acc / sum(pesos)), "html": marcar(p)})
    for i in range(len(legendas) - 1):
        if legendas[i + 1]["t0"] - legendas[i]["t1"] < 0.45:
            legendas[i]["t1"] = legendas[i + 1]["t0"]
    doc = montar(dados, T, legendas, total)
    quadros = [float(x) for x in a.quadros.split(",")] if a.quadros else None
    capa_t = T(dados.get("capa_em", 0.5))
    asyncio.run(renderizar(doc, total, destino, audio, quadros, capa_t))
    (destino / "_reel.html").unlink(missing_ok=True)
    (destino / "legenda.txt").write_text(dados.get("legenda", "") + "\n", encoding="utf-8")
    print(f"ok: {destino}")


if __name__ == "__main__":
    main()
