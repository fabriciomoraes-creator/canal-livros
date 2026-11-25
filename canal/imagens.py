"""Imagens das cenas.

Parte do livro: imagens cinematográficas por IA grátis (Cloudflare Workers AI / FLUX,
depois Pollinations), sempre com o PROMPT MESTRE + a FICHA FIXA de cada personagem
+ a SEED fixa do personagem, para manter a consistência.
Parte da história real: fotos reais livres do Wikimedia Commons (com crédito).
Se tudo falhar, a cena recebe um cartão escuro com o título (o vídeo nunca trava).
"""
from __future__ import annotations

import base64
import hashlib
import io
import time
import urllib.parse
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import fontes
from .util import config, gravar_json, ler_json, log, segredo

FONTE = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"


def _seed(t: str) -> int:
    return int(hashlib.sha1(t.encode()).hexdigest()[:8], 16) % 2_000_000_000


# ---------------------------------------------------------------- provedores de IA
def cloudflare(prompt: str, seed: int) -> bytes | None:
    """Cloudflare Workers AI (cota grátis diária; sem cartão nunca há cobrança).
    1º FLUX.2 klein (aceita seed e 16:9) ; se a cota/erro, FLUX.1 schnell (quadrado, sem seed)."""
    conta, token = segredo("CLOUDFLARE_ACCOUNT_ID"), segredo("CLOUDFLARE_API_TOKEN")
    if not (conta and token):
        return None
    base = f"https://api.cloudflare.com/client/v4/accounts/{conta}/ai/run/@cf/black-forest-labs/"
    h = {"Authorization": f"Bearer {token}"}
    for tentativa in range(2):
        r = requests.post(base + "flux-2-klein-4b", headers=h, timeout=180,
                          files={"prompt": (None, prompt[:2000]), "width": (None, "1344"),
                                 "height": (None, "768"), "seed": (None, str(seed))})
        if r.status_code == 200 and r.json().get("success"):
            return base64.b64decode(r.json()["result"]["image"])
        log(f"Cloudflare klein {r.status_code}: {r.text[:200]}")
        if r.status_code in (429, 500, 502, 503):
            time.sleep(10)
            continue
        break
    r = requests.post(base + "flux-1-schnell", headers=h, json={"prompt": prompt[:2000], "steps": 8}, timeout=120)
    if r.status_code == 200 and r.json().get("success"):
        return base64.b64decode(r.json()["result"]["image"])
    log(f"Cloudflare schnell {r.status_code}: {r.text[:200]}")
    return None


def pollinations(prompt: str, seed: int) -> bytes | None:
    chave = segredo("POLLINATIONS_KEY")
    q = urllib.parse.quote(prompt[:1500])
    if chave:
        url = f"https://gen.pollinations.ai/image/{q}"
        params = {"model": "flux", "width": 1344, "height": 768, "seed": seed, "nologo": "true"}
        h = {"Authorization": f"Bearer {chave}"}
    else:   # sem chave o Pollinations só dá um modelo fraco, com marca d'água e 1 imagem/45 s: não vale
        return None
    for _ in range(3):
        r = requests.get(url, params=params, headers=h, timeout=180)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            return r.content
        if r.status_code in (402, 429):
            time.sleep(46)
            continue
        log(f"Pollinations {r.status_code}: {r.text[:150]}")
        break
    return None


PROVEDORES = {"cloudflare": cloudflare, "pollinations": pollinations}


# ---------------------------------------------------------------- montagem do prompt
def montar_prompt(cena: dict, biblia: dict) -> tuple[str, int]:
    cfg = config()["visual"]
    pers = {p["id"]: p for p in biblia.get("personagens", [])}
    cens = {s["id"]: s for s in biblia.get("cenarios", [])}
    partes = [cena.get("visual", "")]
    ids = [i for i in cena.get("personagens", []) if i in pers]
    for i in ids:
        partes.append(f"{pers[i]['nome']}: {pers[i]['ficha']}")
    if cena.get("cenario") in cens:
        partes.append("setting: " + cens[cena["cenario"]]["ficha"])
    partes.append(cfg["prompt_mestre"])
    seed = pers[ids[0]]["seed"] if ids else _seed(cena.get("visual", "") + cena["id"])
    return ". ".join(p.strip().rstrip(".") for p in partes if p), seed


def cartao(texto: str, destino: Path, base: Path | None = None) -> None:
    W, H = 1920, 1080
    if base and base.exists():
        img = Image.open(base).convert("RGB").resize((W, H)).filter(ImageFilter.GaussianBlur(18))
        img = Image.blend(img, Image.new("RGB", (W, H), (8, 10, 14)), 0.55)
    else:
        img = Image.new("RGB", (W, H), (12, 14, 18))
        d = ImageDraw.Draw(img)
        for y in range(H):
            c = int(14 + 22 * (1 - abs(y - H / 2) / (H / 2)))
            d.line([(0, y), (W, y)], fill=(c, c + 2, c + 6))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONTE, 74)
    linhas, atual = [], ""
    for w in texto.split():
        if d.textlength(atual + " " + w, font=f) > W * 0.75:
            linhas.append(atual.strip())
            atual = ""
        atual += " " + w
    linhas.append(atual.strip())
    y = H / 2 - len(linhas) * 50
    for ln in linhas:
        d.text((W / 2, y), ln, font=f, fill=(235, 225, 205), anchor="mm")
        y += 100
    img.save(destino, quality=92)


def _salvar(dados: bytes, destino: Path) -> bool:
    try:
        Image.open(io.BytesIO(dados)).convert("RGB").save(destino, quality=93)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- principal
def gerar(roteiro: dict, biblia: dict, pasta: Path, fotos_disp: list[dict] | None = None) -> dict:
    cfg = config()["visual"]
    pasta.mkdir(parents=True, exist_ok=True)
    manifesto = ler_json(pasta / "imagens.json", {}) or {}
    fotos_por_nome = {f["arquivo"]: f for f in (fotos_disp or [])}
    usadas: set[str] = {m.get("arquivo") for m in manifesto.values() if m.get("arquivo")}

    for parte in roteiro["partes"]:
        for c in parte["cenas"]:
            destino = pasta / f"{c['id']}.jpg"
            if c["id"] in manifesto and destino.exists():
                continue
            info = None
            # 1) foto real (parte da história)
            nome = c.get("foto")
            if parte["tipo"] == "historia" and (nome or fotos_disp):
                candidatas = []
                if nome:
                    candidatas.append(fotos_por_nome.get(nome) or next(iter(fontes.arquivos_exatos([nome])), None))
                # reserva: outras fotos livres do mesmo tema, as mais parecidas com a cena primeiro
                termos = (c.get("visual", "") + " " + c.get("narracao", "") + " " + (nome or ""))
                candidatas += sorted((f for f in (fotos_disp or []) if f["arquivo"] not in usadas),
                                     key=lambda f: -fontes.pontuar(f, termos))[:3]
                for foto in candidatas:
                    if foto and fontes.baixar(foto, destino):
                        info = {"tipo": "foto", **{k: foto[k] for k in ("arquivo", "autor", "licenca", "pagina")}}
                        usadas.add(foto["arquivo"])
                        break
            # 2) desenho SVG (se for o estilo escolhido)
            if not info and cfg["estilo"] == "svg" and parte["tipo"] == "livro":
                from . import personagens_svg
                if personagens_svg.renderizar_cena(c, biblia, destino):
                    info = {"tipo": "svg"}
            # 3) IA cinematográfica
            if not info:
                prompt, seed = montar_prompt(c, biblia)
                for nomep in cfg["provedores_ia"]:
                    try:
                        dados = PROVEDORES[nomep](prompt, seed)
                    except requests.RequestException as e:
                        log(f"{nomep}: {e}")
                        dados = None
                    if dados and _salvar(dados, destino):
                        info = {"tipo": "ia", "provedor": nomep, "seed": seed, "prompt": prompt}
                        break
            # 4) reserva: cartão
            if not info:
                cartao(c.get("capitulo") or roteiro["livro"]["titulo"], destino)
                info = {"tipo": "cartao"}
            manifesto[c["id"]] = info
            gravar_json(pasta / "imagens.json", manifesto)
            log(f"Imagem {c['id']}: {info['tipo']} {info.get('provedor', '')}")

    # tomadas extras: mais imagens por cena (plano aberto, close, detalhe), trocando a cada ~5 s
    for parte in roteiro["partes"]:
        for c in parte["cenas"]:
            info = manifesto.get(c["id"], {})
            extras = info.get("extras", [])
            if extras and all((pasta / e).exists() for e in extras):
                continue
            extras = []
            if info.get("tipo") == "foto":
                termos = c.get("visual", "") + " " + c.get("narracao", "")
                for nome in c.get("fotos_extra", [])[:2]:
                    foto = fotos_por_nome.get(nome)
                    dest = pasta / f"{c['id']}_{len(extras) + 2}.jpg"
                    if foto and foto["arquivo"] not in usadas and fontes.baixar(foto, dest):
                        extras.append(dest.name)
                        usadas.add(foto["arquivo"])
                        info.setdefault("creditos_extras", []).append(
                            {k: foto[k] for k in ("arquivo", "autor", "licenca", "pagina")})
            elif info.get("tipo") == "ia":
                for k, visual in enumerate(c.get("visuais", [])[:2], start=2):
                    dest = pasta / f"{c['id']}_{k}.jpg"
                    prompt, seed = montar_prompt({**c, "visual": visual}, biblia)
                    if _gerar_ia(prompt, seed + k, dest):
                        extras.append(dest.name)
            info["extras"] = extras
            manifesto[c["id"]] = info
            gravar_json(pasta / "imagens.json", manifesto)
            if extras:
                log(f"Imagem {c['id']}: +{len(extras)} tomadas")

    # abertura: gancho e "capa" do livro
    ab = roteiro.get("abertura") or {}
    for g in ab.get("gancho", []):
        if g.get("imagem_de") or (pasta / f"{g['id']}.jpg").exists():
            continue
        prompt, seed = montar_prompt({**g, "id": g["id"]}, biblia)
        if not _gerar_ia(prompt, seed, pasta / f"{g['id']}.jpg"):
            cartao(roteiro["livro"]["titulo"], pasta / f"{g['id']}.jpg")
    if ab.get("livro") and not (pasta / "livro_capa.jpg").exists():
        visual = ab["livro"].get("visual") or (
            "an old closed leather-bound book lying on a dark wooden desk, a single warm beam of light from above, "
            "floating dust, candle bokeh in the background, mysterious atmosphere, plain cover without any text")
        if not _gerar_ia(visual + ". " + cfg["prompt_mestre"], 777, pasta / "livro_capa.jpg"):
            cartao(roteiro["livro"]["titulo"], pasta / "livro_capa.jpg")
    return manifesto


def _gerar_ia(prompt: str, seed: int, destino: Path) -> bool:
    for nomep in config()["visual"]["provedores_ia"]:
        try:
            dados = PROVEDORES[nomep](prompt, seed)
        except requests.RequestException as e:
            log(f"{nomep}: {e}")
            dados = None
        if dados and _salvar(dados, destino):
            return True
    return False
