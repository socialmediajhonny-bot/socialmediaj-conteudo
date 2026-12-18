"""Gerador de Reels de tela do @socialmediaj (série Perfil na Mesa).

Lê um YAML de conteudo/ com "formato: reel" e gera, em saida/<slug>/:
  - reel.mp4: 1080 x 1920, 30 fps, H.264 com a narração em AAC;
  - capa.png: capa do Reel (o título fica dentro do recorte 3:4 da grade);
  - previa.png: folha de contato com um quadro a cada 1,5 s;
  - legenda.txt: a legenda do post.

A cena é montada em HTML, com a mesma identidade dos carrosséis, e cada quadro sai do
Chrome headless: render(t) posiciona a câmera sobre a captura do perfil, o foco que
escurece o resto, os círculos à caneta, as notas à mão e as legendas.

Os tempos saem da própria narração: o script acha as pausas do áudio e encaixa cada fala
nelas. Sem o áudio (--sem-audio), estima os tempos pelo tamanho de cada fala; num Reel sem
narração (o áudio em alta entra no app), "ini" e "fim" em cada fala marcam o tempo de cada legenda.

Opcionais no YAML:
  - imagem_depois + troca: a mesma tela já consertada (mesmo tamanho da imagem); em "troca.t" ela
    entra por uma cortina da esquerda para a direita, com a etiqueta Antes / Depois no cartão;
  - chamada.botao: no fim, um cartão com um botão no lugar do comentário com a palavra-chave.
    "seguir" mostra o @ do perfil e o botão Seguir, que vira "Seguindo" em chamada.seguindo_em.
    Também aceita {texto, feito, nome, descricao, emoji} para outro botão (ex.: Enviar -> Enviado).

Uso:
    python gerador/reel.py conteudo/2026-12-04-perfil-na-mesa-0.yml
    python gerador/reel.py conteudo/<arquivo>.yml --quadros 0,3.5,9   # só alguns quadros, em PNG
    python gerador/reel.py conteudo/<arquivo>.yml --sem-audio
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import pathlib
import re
import subprocess
import sys

import yaml
from PIL import Image
from playwright.async_api import async_playwright

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from gerar import ACCENT, ACCENT_ON_NAVY, CHROME, FONTE_MAO, NAVY, RED, SILVER, ruido  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
LARG, ALT, FPS = 1080, 1920, 30
CARTAO = {"x": 60, "y": 410, "w": 960, "h": 960}

CORES = {"azul": ACCENT_ON_NAVY, "vermelho": RED, "branco": "#FFFFFF"}


# ---------------------------------------------------------------- tempos

def silencios(audio: pathlib.Path, ruido_db: float = -34, minimo: float = 0.09):
    saida = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(audio), "-af",
         f"silencedetect=noise={ruido_db}dB:d={minimo}", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", saida).groups()
    duracao = int(h) * 3600 + int(m) * 60 + float(s)
    ini = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", saida)]
    fim = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", saida)]
    if len(fim) < len(ini):
        fim.append(duracao)
    return [(max(0.0, a), b) for a, b in zip(ini, fim)], duracao


def silabas(texto: str) -> int:
    """Conta aproximada de sílabas em português (grupos de vogais; vogais fortes juntas viram hiato)."""
    n = 0
    for w in re.findall(r"[a-zà-ü]+", texto.lower()):
        if w == "reel":
            n += 1
            continue
        c = 0
        for g in re.findall(r"[aeiouáéíóúâêôãõàü]+", w):
            c += 1 + sum(1 for a, b in zip(g, g[1:]) if a in "aeoáéóâêô" and b in "aeoáéóâêô")
        n += max(1, c)
    return n


def encaixar(falas: list[dict], audio: pathlib.Path | None) -> tuple[dict, float, list]:
    """Devolve {id: (ini, fim)} de cada fala, a duração da narração e os trechos com voz.

    O áudio é cortado nas pausas; cada fala ocupa uma sequência de trechos com voz. Uma
    programação dinâmica escolhe os cortes pelo número de sílabas de cada fala, punindo
    pausa longa no meio de uma fala e pausa curta depois de ponto final.
    Falas com "ini"/"fim" no YAML ficam com esses tempos (correção manual).
    """
    n = len(falas)
    sn = [silabas(f["texto"]) for f in falas]
    if audio is None:
        t, tempos, voz = 0.15, {}, []
        for f, s in zip(falas, sn):
            d = s / 6.4
            tempos[f["id"]] = (t, t + d)
            voz.append((t, t + d))
            t += d + {",": 0.14, ":": 0.24, ";": 0.24}.get(f["texto"].strip()[-1:], 0.45)
        duracao = t
    else:
        sil, duracao = silencios(audio)
        voz, t = [], 0.0
        for a, b in sil:
            if a - t > 0.04:
                voz.append((t, a))
            t = b
        if duracao - t > 0.04:
            voz.append((t, duracao))
        J = len(voz)
        pausa = [voz[j + 1][0] - voz[j][1] for j in range(J - 1)] + [9.9]
        taxa = sum(sn) / sum(b - a for a, b in voz)
        INF = float("inf")
        dp = [[INF] * (J + 1) for _ in range(n + 1)]
        bk = [[-1] * (J + 1) for _ in range(n + 1)]
        dp[0][0] = 0.0
        for i in range(1, n + 1):
            pont = falas[i - 1]["texto"].strip()[-1:]
            esp = sn[i - 1] / taxa
            for j in range(i, J + 1):
                for k in range(i - 1, j):
                    if dp[i - 1][k] == INF:
                        continue
                    vd = sum(voz[x][1] - voz[x][0] for x in range(k, j))
                    c = ((vd - esp) / (0.18 + 0.2 * esp)) ** 2
                    c += sum(max(0.0, pausa[x] - 0.18) * 6 for x in range(k, j - 1))
                    if i < n:
                        if pont in ".?!":
                            c += max(0.0, 0.35 - pausa[j - 1]) * 10
                        elif pont in ":;":
                            c += max(0.0, 0.18 - pausa[j - 1]) * 8
                    c += dp[i - 1][k]
                    if c < dp[i][j]:
                        dp[i][j], bk[i][j] = c, k
        tempos, j = {}, J
        for i in range(n, 0, -1):
            k = bk[i][j]
            tempos[falas[i - 1]["id"]] = (voz[k][0], voz[j - 1][1])
            j = k
    for f in falas:                       # correções manuais
        a, b = tempos[f["id"]]
        tempos[f["id"]] = (float(f.get("ini", a)), float(f.get("fim", b)))
    if audio is None:                     # sem áudio, a "voz" segue os tempos finais, já corrigidos
        voz = sorted(tempos[f["id"]] for f in falas)
        duracao = max(b for _, b in voz)
    return tempos, duracao, voz


def ao_longo(a: float, b: float, voz: list, frac: float) -> float:
    """Tempo em que se chega a 'frac' da fala [a, b], contando só os trechos com voz."""
    trechos = [(max(a, x), min(b, y)) for x, y in voz if y > a and x < b] or [(a, b)]
    total = sum(y - x for x, y in trechos)
    alvo, acc = frac * total, 0.0
    for x, y in trechos:
        if acc + (y - x) >= alvo:
            return x + (alvo - acc)
        acc += y - x
    return b


def resolver(ref, tempos: dict) -> float:
    if isinstance(ref, (int, float)):
        return float(ref)
    m = re.fullmatch(r"\s*(s\d+)(\.fim)?\s*([+-]\s*[\d.]+)?\s*", str(ref))
    if not m:
        raise ValueError(f"tempo inválido: {ref}")
    ini, fim = tempos[m.group(1)]
    base = fim if m.group(2) else ini
    return base + (float(m.group(3).replace(" ", "")) if m.group(3) else 0.0)


# ---------------------------------------------------------------- texto

def marcar(texto: str) -> str:
    t = html.escape(texto)
    t = re.sub(r"\{(\d)\}\s*", r'<span class="num">\1</span>', t)
    return re.sub(r"\[([^\]]+)\]", r'<mark>\1</mark>', t)


# ---------------------------------------------------------------- caneta

def _rng(s):
    def r():
        nonlocal s
        s = (s + 0x6D2B79F5) & 0xFFFFFFFF
        t = s
        t = ((t ^ (t >> 15)) * (1 | t)) & 0xFFFFFFFF
        t = (t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF) ^ t) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296
    return r


def _suave(p):
    d = f"M{p[0][0]:.1f},{p[0][1]:.1f}"
    for i in range(len(p) - 1):
        a, b, c = p[i - 1] if i else p[i], p[i], p[i + 1]
        e = p[i + 2] if i + 2 < len(p) else c
        d += (f" C{b[0] + (c[0] - a[0]) / 6:.1f},{b[1] + (c[1] - a[1]) / 6:.1f}"
              f" {c[0] - (e[0] - b[0]) / 6:.1f},{c[1] - (e[1] - b[1]) / 6:.1f} {c[0]:.1f},{c[1]:.1f}")
    return d


def elipse(cx, cy, rx, ry, seed):
    """Mesma elipse "à caneta" do gerador de carrosséis: volta e um pouco, ponta para dentro."""
    import math
    r = _rng(seed)
    f1, f2 = r() * 6.28, r() * 6.28
    ini, voltas, n, p = -math.pi / 2 - 0.9 + r() * 0.4, 1.1, 70, []
    kx, ky = min(0.06, 4 / max(rx, 1)), min(0.06, 4 / max(ry, 1))
    for i in range(n + 1):
        f = i / n
        t = ini + voltas * 2 * math.pi * f
        q = max(0.0, (f - 0.88) / 0.12)
        p.append((cx + rx * (1 + 0.02 * math.sin(2 * t + f1)) * (1 - kx * q) * math.cos(t),
                  cy + ry * (1 + 0.03 * math.sin(3 * t + f2)) * (1 - ky * q) * math.sin(t)))
    return _suave(p)


# ---------------------------------------------------------------- página

CSS = """
@font-face { font-family:'Caveat'; src:url(%%CAVEAT%%) format('truetype'); font-weight:400 700; }
* { margin:0; padding:0; box-sizing:border-box; }
html, body { width:1080px; height:1920px; background:%%NAVY%%; overflow:hidden; }
body { font-family:'Inter','Noto Color Emoji',sans-serif; -webkit-font-smoothing:antialiased; color:#fff; }
#palco { position:relative; width:1080px; height:1920px; overflow:hidden;
  background:radial-gradient(120% 70% at 50% 0%, #17304F 0%, %%NAVY%% 55%, #0A1626 100%); }
#palco::after { content:''; position:absolute; inset:0; background:url(%%GRAO%%); opacity:.9; pointer-events:none; }
mark { background:%%ACCENT%%; color:#fff; padding:0 .14em; border-radius:.14em; -webkit-box-decoration-break:clone; }

#topo { position:absolute; left:60px; right:60px; top:214px; z-index:5; }
.selo-linha { display:flex; align-items:center; gap:18px; }
.selo { display:inline-flex; align-items:center; gap:10px; font:800 25px/1 'Inter'; letter-spacing:.09em;
  text-transform:uppercase; color:#fff; background:%%ACCENT%%; padding:11px 16px 10px; border-radius:10px; }
.arroba { font:600 26px/1 'Inter'; color:%%SILVER%%; }
#titulos { position:relative; height:96px; margin-top:26px; }
.titulo { position:absolute; left:0; top:0; white-space:nowrap; font-family:'Inter Display'; font-weight:900;
  font-size:80px; line-height:1; letter-spacing:-.04em; opacity:0; }
.titulo .num { display:inline-grid; place-items:center; width:84px; height:84px; margin-right:22px; border-radius:50%;
  background:%%RED%%; color:#fff; font-size:56px; letter-spacing:0; vertical-align:-6px; }

#cartao { position:absolute; left:%%CX%%px; top:%%CY%%px; width:%%CW%%px; height:%%CH%%px; border-radius:34px; overflow:hidden;
  background:#0C1014; box-shadow:0 40px 90px rgba(0,0,0,.55), 0 0 0 2px rgba(255,255,255,.10); z-index:3; }
#cam { position:absolute; left:0; top:0; transform-origin:0 0; will-change:transform; }
#cam img { display:block; }
#cam svg { position:absolute; left:0; top:0; overflow:visible; }
#notas { position:absolute; inset:0; pointer-events:none; }
#aviso { position:absolute; right:24px; top:24px; z-index:6; font:800 22px/1 'Inter'; letter-spacing:.09em;
  text-transform:uppercase; color:#0B1A2C; background:#FFD84D; padding:11px 15px 10px; border-radius:999px;
  box-shadow:0 6px 18px rgba(0,0,0,.35); }
#rotulo { position:absolute; left:24px; top:24px; z-index:6; font:800 22px/1 'Inter'; letter-spacing:.09em;
  text-transform:uppercase; color:#fff; padding:11px 15px 10px; border-radius:999px; opacity:0;
  box-shadow:0 6px 18px rgba(0,0,0,.35); }
#rotulo.antes { background:%%RED%%; }
#rotulo.depois { background:%%ACCENT%%; }
#img-depois { position:absolute; left:0; top:0; }
#cortina { position:absolute; top:0; width:10px; margin-left:-5px; background:#fff; opacity:0;
  box-shadow:0 0 0 2px rgba(15,30,51,.25), 0 0 26px rgba(0,0,0,.35); }
.nota { position:absolute; white-space:nowrap; font:700 58px/1 'Caveat'; color:#fff; opacity:0;
  background:rgba(8,14,24,.86); padding:8px 20px 12px; border-radius:16px; box-shadow:0 10px 30px rgba(0,0,0,.45); }
.nota.vermelho { color:#FFB3B4; }

#muda { position:absolute; left:70px; right:70px; top:250px; padding:46px 46px 40px; border-radius:30px; opacity:0;
  background:rgba(15,30,51,.93); box-shadow:0 30px 80px rgba(0,0,0,.5), 0 0 0 2px rgba(141,178,255,.25); }
#muda .item { display:flex; align-items:center; gap:26px; font:700 46px/1.15 'Inter'; letter-spacing:-.01em; opacity:0; }
#muda .item + .item { margin-top:34px; }
#muda .ok { flex:none; width:64px; height:64px; border-radius:50%; background:%%ACCENT%%; display:grid; place-items:center; }
#muda .ok svg { width:36px; height:36px; }

#legenda { position:absolute; left:60px; width:880px; top:1410px; height:190px; display:flex; align-items:center;
  justify-content:center; text-align:center; z-index:6; font-family:'Inter Display'; font-weight:900; font-size:68px;
  line-height:1.08; letter-spacing:-.03em; text-shadow:0 4px 22px rgba(0,0,0,.45); }
#legenda span { display:inline-block; transform-origin:50% 60%; }

#chamada { position:absolute; inset:0; z-index:8; opacity:0; padding:214px 60px 0;
  background:radial-gradient(120% 70% at 50% 0%, #17304F 0%, %%NAVY%% 55%, #0A1626 100%); }
#chamada::after { content:''; position:absolute; inset:0; background:url(%%GRAO%%); opacity:.9; pointer-events:none; }
#chamada h2 { margin-top:380px; font-family:'Inter Display'; font-weight:900; font-size:112px; line-height:.97;
  letter-spacing:-.045em; opacity:0; }
.comentario { margin-top:70px; display:flex; align-items:center; gap:22px; background:#fff; color:#0B0F16;
  border-radius:26px; padding:26px 30px; box-shadow:0 30px 80px rgba(0,0,0,.45); opacity:0; width:900px; }
.comentario .av { width:72px; height:72px; border-radius:50%; flex:none; background:linear-gradient(135deg,#8DB2FF,#2F6BEA); }
.comentario .campo { flex:1; padding-left:18px; font:500 34px/1 'Inter'; color:#737B86; }
.comentario .kw { font:800 46px/1 'Inter'; color:%%ACCENT%%; letter-spacing:.02em; }
.comentario .pub { font:700 32px/1 'Inter'; color:#0095F6; }
#chamada svg { position:absolute; left:0; top:0; overflow:visible; pointer-events:none; }
.comentario.seguir { gap:24px; padding:24px 26px; }
.comentario.seguir .av { width:96px; height:96px; background-size:cover; background-position:center; }
.comentario.seguir .campo { padding-left:0; display:flex; flex-direction:column; gap:10px; }
.comentario.seguir .campo b { font:800 38px/1 'Inter'; color:#0B0F16; }
.comentario.seguir .campo small { font:500 29px/1.15 'Inter'; color:#737B86; }
.btn-seguir { flex:none; width:236px; text-align:center; font:700 34px/1 'Inter'; color:#fff; background:#0095F6;
  padding:24px 0; border-radius:18px; }
.btn-seguir.on { background:#EFEFEF; color:#0B0F16; }
#chamada .comentario.seguir ~ .apoio { font:700 56px/1.2 'Inter'; color:#fff; }
#chamada .apoio { margin-top:48px; font:500 44px/1.3 'Inter'; color:%%SILVER%%; opacity:0; max-width:900px; }

/* capa */
body.capa #legenda, body.capa #titulos { display:none; }
#capa-titulo { display:none; }
body.capa #capa-titulo { display:block; margin-top:28px; font-family:'Inter Display'; font-weight:900; font-size:104px;
  line-height:.96; letter-spacing:-.045em; }
body.capa #topo { top:284px; }
body.capa #cartao { top:%%CAPA_Y%%px; height:%%CAPA_H%%px; }
"""

JS = r"""
const D = window.DADOS;
const ease = (t) => t < .5 ? 4*t*t*t : 1 - Math.pow(-2*t + 2, 3) / 2;
const sai = (t) => 1 - Math.pow(1 - t, 3);
const lerp = (a, b, p) => a + (b - a) * p;
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const C = D.cartao;
function chave(lista, t) {
  if (t <= lista[0].t) return lista[0];
  for (let i = 0; i < lista.length - 1; i++) {
    const a = lista[i], b = lista[i + 1];
    if (t < b.t) {
      const p = ease((t - a.t) / Math.max(b.t - a.t, 1e-6)), o = {};
      for (const k in a) if (typeof a[k] === 'number') o[k] = lerp(a[k], b[k], p);
      if (a.caixa) o.caixa = a.caixa.map((v, i) => lerp(v, b.caixa[i], p));
      return o;
    }
  }
  return lista[lista.length - 1];
}
let camAtual = null, legAtual = -1;
const $ = (s) => document.querySelector(s);
const cam = $('#cam'), furo = $('#furo'), veu = $('#veu');
const imgD = $('#img-depois'), cortina = $('#cortina'), rotulo = $('#rotulo');
const tracos = [...document.querySelectorAll('#tinta path')];
tracos.forEach((p) => { p._L = p.getTotalLength(); p.style.strokeDasharray = p._L; });
const notas = [...document.querySelectorAll('.nota')];
const titulos = [...document.querySelectorAll('.titulo')];
const leg = $('#legenda');
const itens = [...document.querySelectorAll('#muda .item')];

window.render = (t) => {
  // câmera
  const k = chave(D.camera, t);
  const s = D.base * k.z, tx = C.w / 2 - k.x * s, ty = C.h / 2 - k.y * s;
  cam.style.transform = `translate(${tx}px, ${ty}px) scale(${s})`;
  const tela = (x, y) => [tx + x * s, ty + y * s];
  // desfoque da cena "o que muda"
  const m = D.muda;
  const bl = m ? clamp((t - m.de + 0.25) / 0.5) * (1 - clamp((t - m.ate) / 0.3)) : 0;
  cam.style.filter = bl > 0.001 ? `blur(${(7 * bl).toFixed(2)}px) brightness(${(1 - 0.55 * bl).toFixed(3)})` : 'none';
  // antes e depois: a tela consertada entra por uma cortina
  const tr = D.troca;
  if (tr) {
    const p = clamp((t - tr.t) / tr.dur), e = ease(p);
    imgD.style.clipPath = `inset(0 ${((1 - e) * 100).toFixed(3)}% 0 0)`;
    cortina.style.left = (e * D.iw).toFixed(1) + 'px';
    cortina.style.width = (10 / s).toFixed(2) + 'px';
    cortina.style.marginLeft = (-5 / s).toFixed(2) + 'px';
    cortina.style.opacity = (p > 0 && p < 1) ? 1 : 0;
    if (tr.rotulo_de !== null) {
      const vis = clamp((t - tr.rotulo_de) / 0.2) * (1 - clamp((t - tr.rotulo_ate) / 0.2));
      const dep = t >= tr.t + tr.dur * 0.5;
      rotulo.style.opacity = vis.toFixed(3);
      if (rotulo._dep !== dep) { rotulo._dep = dep; rotulo.textContent = dep ? tr.depois : tr.antes; rotulo.className = dep ? 'depois' : 'antes'; }
    }
  }
  // foco
  const f = chave(D.foco, t), [x0, y0, x1, y1] = f.caixa, r = 22 / s;
  furo.setAttribute('x', x0); furo.setAttribute('y', y0);
  furo.setAttribute('width', Math.max(1, x1 - x0)); furo.setAttribute('height', Math.max(1, y1 - y0));
  furo.setAttribute('rx', r); furo.setAttribute('ry', r);
  veu.setAttribute('opacity', f.a.toFixed(3));
  // círculos
  tracos.forEach((p, i) => {
    const d = D.tracos[i], pr = clamp((t - d.t) / d.dur), some = clamp((t - d.some) / 0.25);
    p.style.strokeDashoffset = (p._L * (1 - sai(pr))).toFixed(1);
    p.style.strokeWidth = (d.esp / s).toFixed(2);
    p.style.opacity = t < d.t ? 0 : (1 - some).toFixed(3);
  });
  // notas
  notas.forEach((el, i) => {
    const d = D.notas[i], pr = clamp((t - d.t) / 0.22), some = clamp((t - d.some) / 0.2);
    const [sx, sy] = tela(d.pos[0], d.pos[1]);
    const dx = d.alinha === 'centro' ? -50 : d.alinha === 'dir' ? -100 : 0;
    el.style.left = sx + 'px'; el.style.top = sy + 'px';
    el.style.transform = `translate(${dx}%, -50%) rotate(${d.gira}deg) scale(${(0.8 + 0.2 * sai(pr)).toFixed(3)})`;
    el.style.opacity = t < d.t ? 0 : (sai(pr) * (1 - some)).toFixed(3);
  });
  // títulos
  titulos.forEach((el, i) => {
    const d = D.titulos[i];
    const ent = d.de <= 0.01 ? 1 : clamp((t - d.de) / 0.22), sa = clamp((t - d.ate + 0.12) / 0.16);
    el.style.opacity = (ent * (1 - sa)).toFixed(3);
    el.style.transform = `translateY(${(18 * (1 - sai(ent))).toFixed(1)}px)`;
  });
  // legendas
  let idx = -1;
  for (let i = 0; i < D.legendas.length; i++) if (t >= D.legendas[i].t0 && t < D.legendas[i].t1) idx = i;
  if (idx !== legAtual) { leg.innerHTML = idx >= 0 ? `<span>${D.legendas[idx].html}</span>` : ''; legAtual = idx; }
  if (idx >= 0) {
    const pr = clamp((t - D.legendas[idx].t0) / 0.12);
    leg.firstChild.style.transform = `scale(${(0.9 + 0.1 * sai(pr)).toFixed(3)})`;
    leg.firstChild.style.opacity = (0.35 + 0.65 * sai(pr)).toFixed(3);
  }
  // cartão "o que muda"
  if (m) {
    const op = clamp((t - m.de) / 0.3) * (1 - clamp((t - m.ate) / 0.25));
    $('#muda').style.opacity = op.toFixed(3);
    $('#muda').style.transform = `translateY(${(30 * (1 - sai(clamp((t - m.de) / 0.35)))).toFixed(1)}px)`;
    itens.forEach((el, i) => {
      const pr = clamp((t - m.itens[i].t + 0.05) / 0.25);
      el.style.opacity = sai(pr).toFixed(3);
      el.style.transform = `translateX(${(-40 * (1 - sai(pr))).toFixed(1)}px)`;
    });
  }
  // chamada
  const ch = D.chamada;
  if (ch) {
    $('#chamada').style.opacity = clamp((t - ch.de + 0.1) / 0.3).toFixed(3);
    const h2 = clamp((t - ch.de) / 0.3), kw = clamp((t - ch.palavra_em + 0.05) / 0.25), ap = clamp((t - ch.apoio_em) / 0.3);
    $('#chamada h2').style.opacity = sai(h2).toFixed(3);
    $('#chamada h2').style.transform = `translateY(${(26 * (1 - sai(h2))).toFixed(1)}px)`;
    $('.comentario').style.opacity = sai(kw).toFixed(3);
    $('.comentario').style.transform = `scale(${(0.86 + 0.14 * sai(kw)).toFixed(3)})`;
    $('#chamada .apoio').style.opacity = sai(ap).toFixed(3);
    const bs = $('.btn-seguir');
    if (bs && ch.seguindo_em !== null) {
      const on = t >= ch.seguindo_em;
      if (bs._txt === undefined) bs._txt = bs.textContent;
      if (bs._on !== on) { bs._on = on; bs.textContent = on ? bs.dataset.feito : bs._txt; bs.classList.toggle('on', on); }
    }
  }
};

// círculo à caneta na palavra-chave da chamada (mesma elipse dos carrosséis)
(() => {
  const kw = document.querySelector('.comentario .kw, .comentario .btn-seguir'), ch = document.querySelector('#chamada');
  if (!kw || !ch) return;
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
  const R = ch.getBoundingClientRect(), b = kw.getBoundingClientRect();
  const NS = 'http://www.w3.org/2000/svg', sv = document.createElementNS(NS, 'svg');
  sv.setAttribute('width', 1080); sv.setAttribute('height', 1920);
  const p = document.createElementNS(NS, 'path');
  p.setAttribute('d', elipse(b.left - R.left + b.width/2, b.top - R.top + b.height/2, b.width/2 + 34, b.height/2 + 26, 29));
  p.setAttribute('fill', 'none'); p.setAttribute('stroke', '#2F6BEA'); p.setAttribute('stroke-width', 7);
  p.setAttribute('stroke-linecap', 'round');
  sv.appendChild(p); ch.appendChild(sv);
  const L = p.getTotalLength(); p.style.strokeDasharray = L; p.style.strokeDashoffset = L;
  const orig = window.render;
  window.render = (t) => { orig(t); const c = D.chamada; if (!c) return;
    const pr = clamp((t - c.palavra_em - 0.3) / 0.5); p.style.strokeDashoffset = (L * (1 - sai(pr))).toFixed(1); };
})();
"""

CHECK = ('<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" '
         'stroke-linejoin="round"><path d="M5 12.5l4.2 4.2L19 7"/></svg>')


def montar(dados: dict, tempos: dict, total: float, imagem: pathlib.Path, voz: list) -> tuple[str, dict]:
    T = lambda r: resolver(r, tempos)  # noqa: E731
    img = Image.open(imagem)
    iw, ih = img.size
    base = CARTAO["w"] / iw
    # câmera e foco
    camera = [{"t": T(c["t"]), "x": c["x"], "y": c["y"], "z": c["z"]} for c in dados["camera"]]
    foco = [{"t": T(f["t"]), "caixa": f["caixa"], "a": f["a"]} for f in dados["foco"]]
    # marcas
    caminhos, tracos, notas = [], [], []
    seed = 11
    for mk in dados.get("marcas", []):
        if mk["tipo"] == "circulo":
            x0, y0, x1, y1 = mk["alvo"]
            pad = mk.get("pad", 12)
            d = elipse((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 + pad, (y1 - y0) / 2 + pad * 0.9, seed)
            seed += 7
            cor = CORES[mk.get("cor", "vermelho")]
            caminhos.append(f'<path d="{d}" fill="none" stroke="{cor}" stroke-linecap="round" stroke-linejoin="round"/>')
            tracos.append({"t": T(mk["t"]), "dur": mk.get("dur", 0.5), "some": T(mk["some"]), "esp": mk.get("esp", 7)})
        elif mk["tipo"] == "nota":
            notas.append({"texto": mk["texto"], "pos": mk["pos"], "alinha": mk.get("alinha", "esq"),
                          "t": T(mk["t"]), "some": T(mk["some"]), "gira": mk.get("gira", -3)})
    # legendas: cada pedaço ganha um trecho da fala, pelo tamanho do texto
    legendas = []
    for f in dados["falas"]:
        pedacos = f.get("legenda") or []
        if not pedacos:
            continue
        a, b = tempos[f["id"]]
        pesos = [max(1, silabas(re.sub(r"[\[\]]", "", p))) for p in pedacos]
        acc = 0
        for p, w in zip(pedacos, pesos):
            t0 = ao_longo(a, b, voz, acc / sum(pesos))
            acc += w
            t1 = ao_longo(a, b, voz, acc / sum(pesos))
            legendas.append({"t0": t0 - 0.06, "t1": t1, "html": marcar(p)})
    for i in range(len(legendas) - 1):          # sem buracos curtos entre pedaços
        if legendas[i + 1]["t0"] - legendas[i]["t1"] < 0.45:
            legendas[i]["t1"] = legendas[i + 1]["t0"]
    if legendas:
        legendas[-1]["t1"] += 0.25
    titulos = [{"de": T(x["de"]), "ate": T(x["ate"]), "html": marcar(x["texto"])} for x in dados.get("titulos", [])]
    muda = None
    if dados.get("muda"):
        mu = dados["muda"]
        muda = {"de": T(mu["de"]), "ate": T(mu["ate"]), "itens": [{"t": T(i["t"])} for i in mu["itens"]]}
    chamada = None
    if dados.get("chamada"):
        c = dados["chamada"]
        chamada = {"de": T(c["de"]), "palavra_em": T(c["palavra_em"]), "apoio_em": T(c["apoio_em"]),
                   "seguindo_em": T(c["seguindo_em"]) if c.get("seguindo_em") is not None else None}
    depois, troca = None, None
    if dados.get("imagem_depois"):
        depois = RAIZ / dados["imagem_depois"]
        if Image.open(depois).size != (iw, ih):
            raise ValueError("imagem_depois precisa ter o mesmo tamanho da imagem")
        tr = dados["troca"]
        troca = {"t": T(tr["t"]), "dur": float(tr.get("dur", 0.9)),
                 "rotulo_de": T(tr["rotulo_de"]) if tr.get("rotulo_de") is not None else None,
                 "rotulo_ate": T(tr["rotulo_ate"]) if tr.get("rotulo_ate") is not None else None,
                 "antes": tr.get("antes", "Antes"), "depois": tr.get("depois", "Depois")}
    js_dados = {"cartao": CARTAO, "base": base, "iw": iw, "camera": camera, "foco": foco, "tracos": tracos,
                "notas": notas, "legendas": legendas, "titulos": titulos, "muda": muda, "chamada": chamada,
                "troca": troca}

    uri_img = "data:image/png;base64," + base64.b64encode(imagem.read_bytes()).decode()
    caveat = "data:font/ttf;base64," + base64.b64encode(FONTE_MAO.read_bytes()).decode()
    capa_y, capa_h = 640, 1040
    css = (CSS.replace("%%CAVEAT%%", caveat).replace("%%GRAO%%", ruido(False))
           .replace("%%NAVY%%", NAVY).replace("%%ACCENT%%", ACCENT).replace("%%ACCENT_ON_NAVY%%", ACCENT_ON_NAVY)
           .replace("%%SILVER%%", SILVER).replace("%%RED%%", RED)
           .replace("%%CX%%", str(CARTAO["x"])).replace("%%CY%%", str(CARTAO["y"]))
           .replace("%%CW%%", str(CARTAO["w"])).replace("%%CH%%", str(CARTAO["h"]))
           .replace("%%CAPA_Y%%", str(capa_y)).replace("%%CAPA_H%%", str(capa_h)))
    titulos_html = "".join(f'<div class="titulo">{t["html"]}</div>' for t in titulos)
    notas_html = "".join(f'<div class="nota">{html.escape(n["texto"])}</div>' for n in notas)
    muda_html = ""
    if dados.get("muda"):
        muda_html = '<div id="muda">' + "".join(
            f'<div class="item"><span class="ok">{CHECK}</span><span>{html.escape(i["texto"])}</span></div>'
            for i in dados["muda"]["itens"]) + "</div>"
    # Selo fixo no canto do cartão (ex.: "perfil fictício"), visível o tempo todo.
    aviso_html = f'<div id="aviso">{html.escape(dados["aviso"])}</div>' if dados.get("aviso") else ""
    chamada_html = ""
    if dados.get("chamada"):
        c = dados["chamada"]
        if c.get("botao"):
            bt = c["botao"]
            if bt == "seguir":
                bt = {"texto": "Seguir", "feito": "Seguindo", "nome": dados["arroba"].lstrip("@"),
                      "descricao": c.get("descricao", "")}
            av, emoji = "", ""
            if c.get("avatar"):
                uri_av = "data:image/png;base64," + base64.b64encode((RAIZ / c["avatar"]).read_bytes()).decode()
                av = f' style="background-image:url({uri_av})"'
            elif bt.get("emoji"):
                av = ' style="background:#F3EAD7;display:grid;place-items:center;font-size:50px"'
                emoji = html.escape(bt["emoji"])
            caixa = ('<div class="comentario seguir">'
                     f'<span class="av"{av}>{emoji}</span><span class="campo">'
                     f'<b>{html.escape(bt["nome"])}</b><small>{html.escape(bt.get("descricao", ""))}</small>'
                     f'</span><span class="btn-seguir" data-feito="{html.escape(bt.get("feito", bt["texto"]))}">'
                     f'{html.escape(bt["texto"])}</span></div>')
        else:
            caixa = ('<div class="comentario"><span class="av"></span><span class="campo">'
                     f'<span class="kw">{html.escape(c["palavra"])}</span></span><span class="pub">Publicar</span></div>')
        chamada_html = (
            '<div id="chamada"><div class="selo-linha">'
            f'<span class="selo">{html.escape(dados["selo"])}</span><span class="arroba">{html.escape(dados["arroba"])}</span></div>'
            f'<h2>{marcar(c["titulo"])}</h2>' + caixa +
            f'<div class="apoio">{html.escape(c["apoio"])}</div></div>')
    depois_html, rotulo_html = "", ""
    if depois:
        uri_dep = "data:image/png;base64," + base64.b64encode(depois.read_bytes()).decode()
        depois_html = (f'<img id="img-depois" src="{uri_dep}" width="{iw}" height="{ih}" style="clip-path:inset(0 100% 0 0)">'
                       f'<div id="cortina" style="height:{ih}px"></div>')
        rotulo_html = '<div id="rotulo" class="antes"></div>' if troca["rotulo_de"] is not None else ""
    corpo = f"""
<div id="palco">
  <div id="topo">
    <div class="selo-linha"><span class="selo">{html.escape(dados["selo"])}</span>
      <span class="arroba">{html.escape(dados["arroba"])}</span></div>
    <div id="titulos">{titulos_html}</div>
    <div id="capa-titulo">{marcar(dados.get("capa", "Coloquei o meu perfil [na mesa]"))}</div>
  </div>
  <div id="cartao">
    <div id="cam" style="width:{iw}px;height:{ih}px">
      <img src="{uri_img}" width="{iw}" height="{ih}">
      {depois_html}
      <svg width="{iw}" height="{ih}" viewBox="0 0 {iw} {ih}">
        <defs><mask id="mascara" maskUnits="userSpaceOnUse" x="-3000" y="-3000" width="{iw + 6000}" height="{ih + 6000}">
          <rect x="-3000" y="-3000" width="{iw + 6000}" height="{ih + 6000}" fill="white"/>
          <rect id="furo" fill="black"/></mask></defs>
        <rect id="veu" x="-3000" y="-3000" width="{iw + 6000}" height="{ih + 6000}" fill="#03060B" mask="url(#mascara)" opacity="0"/>
      </svg>
      <svg id="tinta" width="{iw}" height="{ih}" viewBox="0 0 {iw} {ih}">{''.join(caminhos)}</svg>
    </div>
    <div id="notas">{notas_html}</div>
    {aviso_html}
    {rotulo_html}
    {muda_html}
  </div>
  <div id="legenda"></div>
  {chamada_html}
</div>"""
    doc = ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
           f"<style>{css}</style></head><body>{corpo}"
           f"<script>window.DADOS = {json.dumps(js_dados)};</script><script>{JS}</script></body></html>")
    return doc, js_dados


# ---------------------------------------------------------------- render

async def renderizar(doc: str, total: float, destino: pathlib.Path, audio: pathlib.Path | None,
                     quadros: list[float] | None, capa_t: float):
    async with async_playwright() as p:
        nav = await p.chromium.launch(executable_path=CHROME)
        pag = await nav.new_page(viewport={"width": LARG, "height": ALT}, device_scale_factor=1)
        html_tmp = destino / "_reel.html"
        html_tmp.write_text(doc, encoding="utf-8")
        await pag.goto(html_tmp.as_uri(), wait_until="load")
        await pag.evaluate("document.fonts.ready")
        await pag.wait_for_timeout(300)
        if quadros:
            for t in quadros:
                await pag.evaluate("t => render(t)", t)
                await pag.screenshot(path=str(destino / f"quadro_{t:05.2f}.png"))
            await nav.close()
            return
        # capa
        await pag.evaluate("t => { document.body.classList.add('capa'); render(t); }", capa_t)
        await pag.screenshot(path=str(destino / "capa.png"))
        await pag.evaluate("() => document.body.classList.remove('capa')")
        # vídeo
        n = int(round(total * FPS))
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS),
               "-c:v", "mjpeg", "-i", "-"]
        if audio:
            cmd += ["-i", str(audio), "-filter_complex",
                    "[1:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad[a]", "-map", "0:v", "-map", "[a]",
                    "-c:a", "aac", "-b:a", "192k", "-shortest"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(destino / "reel.mp4")]
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        folha = []
        for i in range(n):
            t = i / FPS
            await pag.evaluate("t => render(t)", t)
            buf = await pag.screenshot(type="jpeg", quality=94)
            ff.stdin.write(buf)
            if i % int(FPS * 1.5) == 0:
                folha.append((t, buf))
        ff.stdin.close()
        ff.wait()
        await nav.close()
    # folha de contato
    import io
    from PIL import ImageDraw, ImageFont
    cols, w = 6, 270
    h = int(w * ALT / LARG)
    linhas = (len(folha) + cols - 1) // cols
    folha_img = Image.new("RGB", (cols * (w + 8) + 8, linhas * (h + 8) + 8), (255, 255, 255))
    fonte = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
    for k, (t, buf) in enumerate(folha):
        im = Image.open(io.BytesIO(buf)).convert("RGB").resize((w, h), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 70, 26), fill=(0, 0, 0))
        d.text((6, 3), f"{t:.1f}s", fill=(255, 255, 0), font=fonte)
        folha_img.paste(im, (8 + (k % cols) * (w + 8), 8 + (k // cols) * (h + 8)))
    folha_img.save(destino / "previa.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arquivo")
    ap.add_argument("--sem-audio", action="store_true")
    ap.add_argument("--quadros", help="tempos separados por vírgula: gera só esses quadros, em PNG")
    a = ap.parse_args()
    arq = pathlib.Path(a.arquivo)
    dados = yaml.safe_load(arq.read_text(encoding="utf-8"))
    destino = RAIZ / "saida" / dados["slug"]
    destino.mkdir(parents=True, exist_ok=True)
    audio = RAIZ / dados["audio"] if dados.get("audio") and not a.sem_audio else None
    if audio and not audio.exists():
        print(f"áudio não encontrado ({audio}); usando tempos estimados")
        audio = None
    tempos, duracao, voz = encaixar(dados["falas"], audio)
    total = tempos[dados["falas"][-1]["id"]][1] + dados.get("segura_no_fim", 2.0)
    total = max(total, duracao + 0.3)
    for f in dados["falas"]:
        a0, b0 = tempos[f["id"]]
        print(f"  {f['id']:>4}  {a0:6.2f} – {b0:6.2f}  {f['texto']}")
    print(f"  duração do Reel: {total:.2f} s")
    doc, _ = montar(dados, tempos, total, RAIZ / dados["imagem"], voz)
    quadros = [float(x) for x in a.quadros.split(",")] if a.quadros else None
    capa_t = resolver(dados.get("capa_em", "s3+1.2"), tempos)
    asyncio.run(renderizar(doc, total, destino, audio, quadros, capa_t))
    (destino / "legenda.txt").write_text(dados.get("legenda", "") + "\n", encoding="utf-8")
    print(f"ok: {destino}")


if __name__ == "__main__":
    main()
