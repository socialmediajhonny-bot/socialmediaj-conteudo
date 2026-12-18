"""Renderiza uma tela fictícia em HTML (perfil, conversa etc.) para PNG e imprime as caixas dos
elementos com id, para usar como coordenadas no YAML do Reel de tela.

Uso: python gerador/mock.py imagens/<slug>/perfil.html   ->  imagens/<slug>/perfil.png
     python gerador/mock.py imagens/<slug>/perfil.html depois   ->  imagens/<slug>/perfil-depois.png
     (o segundo argumento vira uma classe no <body>, para gerar a mesma tela em outro estado)
"""
import asyncio
import json
import pathlib
import sys

from playwright.async_api import async_playwright

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from reel import CHROME  # noqa: E402


async def main(arquivo: str, classe: str | None = None):
    fonte = pathlib.Path(arquivo).resolve()
    destino = fonte.with_name(f"{fonte.stem}-{classe}.png") if classe else fonte.with_suffix(".png")
    async with async_playwright() as p:
        nav = await p.chromium.launch(executable_path=CHROME)
        pag = await nav.new_page(viewport={"width": 1080, "height": 1920})
        await pag.goto(fonte.as_uri())
        await pag.wait_for_load_state("networkidle")
        if classe:
            await pag.evaluate("c => document.body.classList.add(c)", classe)
        await pag.evaluate("document.fonts.ready")
        w, h = await pag.evaluate("[document.body.scrollWidth, document.body.scrollHeight]")
        await pag.set_viewport_size({"width": w, "height": h})
        await pag.screenshot(path=str(destino), full_page=False)
        caixas = await pag.evaluate("""() => Object.fromEntries([...document.querySelectorAll('[id]')].map(e => {
            const r = e.getBoundingClientRect();
            return [e.id, [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]];
        }))""")
        await nav.close()
    print(destino, f"{w}x{h}")
    print(json.dumps(caixas))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
