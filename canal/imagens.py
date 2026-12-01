"""Imagens das cenas.

Parte do livro: imagens cinematográficas por IA grátis (Cloudflare Workers AI / FLUX,
depois Pollinations), sempre com o PROMPT MESTRE + a FICHA FIXA de cada personagem
+ a SEED fixa do personagem, para manter a consistência.
Parte da história real: fotos reais livres do Wikimedia Commons (com crédito).
Se tudo falhar, a cena recebe um cartão escuro com o título (o vídeo nunca trava).
"""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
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
    if not (conta and token) or _GASTO["esgotou"]:
        return None
    base = f"https://api.cloudflare.com/client/v4/accounts/{conta}/ai/run/@cf/black-forest-labs/"
    h = {"Authorization": f"Bearer {token}"}
    for tentativa in range(2):
        r = requests.post(base + "flux-2-klein-4b", headers=h, timeout=70,
                          files={"prompt": (None, prompt[:2000]), "width": (None, "1344"),
                                 "height": (None, "768"), "seed": (None, str(seed))})
        if r.status_code == 200 and r.json().get("success"):
            return base64.b64decode(r.json()["result"]["image"])
        log(f"Cloudflare klein {r.status_code}: {r.text[:200]}")
        if "daily free allocation" in r.text:
            _GASTO["esgotou"] = True
            return None
        if r.status_code in (429, 500, 502, 503):
            time.sleep(10)
            continue
        break
    r = requests.post(base + "flux-1-schnell", headers=h, json={"prompt": prompt[:2000], "steps": 8}, timeout=70)
    if r.status_code == 200 and r.json().get("success"):
        return base64.b64decode(r.json()["result"]["image"])
    log(f"Cloudflare schnell {r.status_code}: {r.text[:200]}")
    return None


def cota_cloudflare_ok() -> bool:
    """Teste barato (imagem pequena) antes de produzir: sem cota, o vídeo sairia cheio de cartões escuros."""
    conta, token = segredo("CLOUDFLARE_ACCOUNT_ID"), segredo("CLOUDFLARE_API_TOKEN")
    if not (conta and token):
        return True
    try:
        r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{conta}/ai/run/@cf/black-forest-labs/flux-2-klein-4b",
                          headers={"Authorization": f"Bearer {token}"}, timeout=70,
                          files={"prompt": (None, "a small red book on a wooden table"), "width": (None, "256"),
                                 "height": (None, "256"), "seed": (None, "1")})
    except requests.RequestException:
        return True        # rede instável não é falta de cota
    return "daily free allocation" not in r.text


def pollinations(prompt: str, seed: int) -> bytes | None:
    chave = segredo("POLLINATIONS_KEY")
    q = urllib.parse.quote(prompt[:1500])
    if chave:
        url = f"https://gen.pollinations.ai/image/{q}"
        params = {"model": config()["visual"].get("modelo_pollinations", "flux"), "width": 1344, "height": 768,
                  "seed": seed, "nologo": "true"}
        h = {"Authorization": f"Bearer {chave}"}
    else:   # sem chave o Pollinations só dá um modelo fraco, com marca d'água e 1 imagem/45 s: não vale
        return None
    for _ in range(3):
        r = requests.get(url, params=params, headers=h, timeout=180)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            return r.content
        if r.status_code == 402:          # saldo grátis do dia acabou
            _GASTO["pol_esgotou"] = True
            log("Pollinations: saldo grátis acabou")
            return None
        if r.status_code == 429:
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
    partes = [cena.get("visual") or cena.get("narracao", "")[:300]]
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
def gerar(roteiro: dict, biblia: dict, pasta: Path, fotos_disp: list[dict] | None = None,
          fotos_autor: list[dict] | None = None) -> dict:
    cfg = config()["visual"]
    pasta.mkdir(parents=True, exist_ok=True)
    manifesto = ler_json(pasta / "imagens.json", {}) or {}
    fotos_por_nome = {f["arquivo"]: f for f in (fotos_disp or [])}
    usadas: set[str] = {m.get("arquivo") for m in manifesto.values() if m.get("arquivo")}
    fila_ia = []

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
            # 3) IA cinematográfica (fica para a rodada em paralelo, logo abaixo)
            if not info:
                prompt, seed = montar_prompt(c, biblia)
                fila_ia.append((c, destino, prompt, seed))
                continue
            manifesto[c["id"]] = info
            gravar_json(pasta / "imagens.json", manifesto)
            log(f"Imagem {c['id']}: {info['tipo']}")

    def fazer_ia(tarefa):
        c, destino, prompt, seed = tarefa
        if _gerar_ia(prompt, seed, destino):
            return c, {"tipo": "ia", "seed": seed, "prompt": prompt}
        return c, None

    falhas = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for c, info in ex.map(fazer_ia, fila_ia):
            if info is None:
                falhas.append(c)
                continue
            manifesto[c["id"]] = info
            gravar_json(pasta / "imagens.json", manifesto)
            log(f"Imagem {c['id']}: {info['tipo']}")
    # sem cota: reaproveita a imagem de IA mais próxima (melhor que um cartão escuro)
    ordem = [c["id"] for p in roteiro["partes"] for c in p["cenas"]]
    for c in falhas:
        destino = pasta / f"{c['id']}.jpg"
        i = ordem.index(c["id"])
        vizinhas = sorted((x for x in ordem if manifesto.get(x, {}).get("tipo") == "ia" and (pasta / f"{x}.jpg").exists()),
                          key=lambda x: abs(ordem.index(x) - i))
        if vizinhas:
            import shutil
            shutil.copy(pasta / f"{vizinhas[0]}.jpg", destino)
            manifesto[c["id"]] = {"tipo": "ia", "reaproveitada": vizinhas[0]}
        else:
            cartao(c.get("capitulo") or roteiro["livro"]["titulo"], destino)
            manifesto[c["id"]] = {"tipo": "cartao"}
        gravar_json(pasta / "imagens.json", manifesto)
        log(f"Imagem {c['id']}: {manifesto[c['id']]['tipo']} (sem cota)")

    # abertura primeiro (são poucas imagens e aparecem logo no começo)
    _abertura_imagens(roteiro, biblia, pasta, manifesto, fotos_autor, cfg)
    # capas (miniaturas): imagens próprias, feitas para chamar o clique
    for k, m in enumerate(roteiro.get("miniaturas", [])[:3], 1):
        dest = pasta / f"capa{k}.jpg"
        if not dest.exists() and m.get("visual"):
            prompt = (m["visual"] + ". dramatic thumbnail composition, subject on the right third, dark empty "
                      "negative space on the left, high contrast, vivid, ultra sharp, " + cfg["prompt_mestre"])
            _gerar_ia(prompt, 4242 + k, dest)

    # tomadas extras: 2ª imagem de todas as cenas; depois a 3ª, enquanto houver cota
    for parte in roteiro["partes"]:
        for c in parte["cenas"]:
            info = manifesto.get(c["id"], {})
            if info.get("tipo") != "foto" or info.get("extras") is not None:
                continue
            extras = []
            for nome in c.get("fotos_extra", [])[:2]:
                foto = fotos_por_nome.get(nome)
                dest = pasta / f"{c['id']}_{len(extras) + 2}.jpg"
                if foto and foto["arquivo"] not in usadas and fontes.baixar(foto, dest):
                    extras.append(dest.name)
                    usadas.add(foto["arquivo"])
                    info.setdefault("creditos_extras", []).append(
                        {k: foto[k] for k in ("arquivo", "autor", "licenca", "pagina")})
            info["extras"] = extras
    for k in (2, 3):
        tarefas = []
        for parte in roteiro["partes"]:
            for c in parte["cenas"]:
                info = manifesto.get(c["id"], {})
                if info.get("tipo") != "ia" or info.get("reaproveitada"):
                    continue
                visuais = c.get("visuais", [])
                dest = pasta / f"{c['id']}_{k}.jpg"
                if len(visuais) >= k - 1 and not dest.exists():
                    prompt, seed = montar_prompt({**c, "visual": visuais[k - 2]}, biblia)
                    tarefas.append((c["id"], prompt, seed + k, dest))
        tarefas = tarefas[:orcamento_restante()]
        with ThreadPoolExecutor(max_workers=3) as ex:
            feitos = list(ex.map(lambda t: (t, _gerar_ia(t[1], t[2], t[3])), tarefas))
        for (cid, _, _, dest), ok in feitos:
            if ok:
                ex_list = manifesto[cid].setdefault("extras", [])
                if dest.name not in ex_list:
                    ex_list.append(dest.name)
        gravar_json(pasta / "imagens.json", manifesto)
        log(f"Tomadas extras ({k}ª imagem): {sum(1 for _, ok in feitos if ok)} de {len(tarefas)}; "
            f"cota restante: {orcamento_restante()}")
    gravar_json(pasta / "imagens.json", manifesto)
    return manifesto


def _abertura_imagens(roteiro, biblia, pasta, manifesto, fotos_autor, cfg):
    # abertura: gancho e "capa" do livro
    ab = roteiro.get("abertura") or {}
    for g in ab.get("gancho", []):
        if g.get("imagem_de") or (pasta / f"{g['id']}.jpg").exists():
            continue
        prompt, seed = montar_prompt({**g, "id": g["id"]}, biblia)
        if not _gerar_ia(prompt, seed, pasta / f"{g['id']}.jpg"):
            cartao(roteiro["livro"]["titulo"], pasta / f"{g['id']}.jpg")
    capa_visual = ("an old closed leather-bound book lying on a dark wooden desk, a single warm beam of light from above, "
                   "floating dust, candle bokeh in the background, mysterious atmosphere, plain cover without any text")
    if (ab.get("livro") or ab.get("apresentacao")) and not (pasta / "livro_capa.jpg").exists():
        if not _gerar_ia(capa_visual + ". " + cfg["prompt_mestre"], 777, pasta / "livro_capa.jpg"):
            cartao(roteiro["livro"]["titulo"], pasta / "livro_capa.jpg")
    fotos_autor = list(fotos_autor or [])
    for a in ab.get("apresentacao", []):
        destino = pasta / f"{a['id']}.jpg"
        if a["id"] in manifesto and destino.exists():
            continue
        info = None
        if a.get("capa"):
            import shutil
            shutil.copy(pasta / "livro_capa.jpg", destino)
            info = {"tipo": "ia"}
        elif a.get("foto_autor") and fotos_autor:
            foto = fotos_autor.pop(0)
            if fontes.baixar(foto, destino):
                info = {"tipo": "foto", **{k: foto[k] for k in ("arquivo", "autor", "licenca", "pagina")}}
        if not info:
            prompt, seed = montar_prompt({**a, "id": a["id"]}, biblia)
            info = {"tipo": "ia"} if _gerar_ia(prompt, seed, destino) else None
        if not info and (pasta / "livro_capa.jpg").exists():   # sem cota: usa a imagem do livro
            import shutil
            shutil.copy(pasta / "livro_capa.jpg", destino)
            info = {"tipo": "ia"}
        if not info:
            cartao(roteiro["livro"]["titulo"], destino)
            info = {"tipo": "cartao"}
        manifesto[a["id"]] = info
        gravar_json(pasta / "imagens.json", manifesto)
    return manifesto


_GASTO = {"n": 0, "esgotou": False, "pol": 0, "pol_esgotou": False}
_TRAVA = __import__("threading").Lock()


def orcamento_restante() -> int:
    """Quantas imagens de IA ainda cabem: a cota do Cloudflare (~180 por 24 h) + a reserva do Pollinations."""
    v = config()["visual"]
    cf = 0 if _GASTO["esgotou"] else max(0, int(v.get("max_imagens_ia", 170)) - _GASTO["n"])
    pol = 0
    if segredo("POLLINATIONS_KEY") and "pollinations" in v.get("provedores_ia", []) and not _GASTO["pol_esgotou"]:
        pol = max(0, int(v.get("max_imagens_reserva", 150)) - _GASTO["pol"])
    return cf + pol


def _gerar_ia(prompt: str, seed: int, destino: Path) -> bool:
    if orcamento_restante() <= 0:
        return False
    fonte = _gerar_ia_bruto(prompt, seed, destino)
    with _TRAVA:
        if fonte == "cloudflare":
            _GASTO["n"] += 1
        elif fonte:
            _GASTO["pol"] += 1
    return bool(fonte)


def _gerar_ia_bruto(prompt: str, seed: int, destino: Path) -> str:
    """Tenta cada gerador na ordem (Cloudflare primeiro); devolve o nome do que funcionou ("" se nenhum)."""
    for nomep in config()["visual"]["provedores_ia"]:
        if nomep == "cloudflare" and _GASTO["esgotou"]:
            continue
        try:
            dados = PROVEDORES[nomep](prompt, seed)
        except requests.RequestException as e:
            log(f"{nomep}: {e}")
            dados = None
        if dados and _salvar(dados, destino):
            return nomep
    return ""
