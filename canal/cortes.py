"""Cortes verticais (Shorts) e miniatura (thumbnail)."""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from . import montagem
from .imagens import FONTE
from .util import config, ler_json, log, rodar

W, H = 1080, 1920


def _quadro_vertical(img: Path, destino: Path) -> Path:
    """Fundo desfocado + imagem inteira no centro (formato 9:16)."""
    im = Image.open(img).convert("RGB")
    fundo = im.resize((int(im.width * H / im.height), H)).crop(((int(im.width * H / im.height) - W) // 2, 0,
                                                                (int(im.width * H / im.height) + W) // 2, H))
    fundo = ImageEnhance.Brightness(fundo.filter(ImageFilter.GaussianBlur(30))).enhance(0.45)
    # imagem central grande (ocupa ~60% da altura, cortando as laterais)
    alt = int(H * 0.58)
    larg = int(im.width * alt / im.height)
    frente = im.resize((larg, alt))
    if larg > W * 1.0:
        l = (larg - int(W * 1.0)) // 2
        frente = frente.crop((l, 0, l + int(W * 1.0), alt))
    fundo.paste(frente, ((W - frente.width) // 2, int(H * 0.20)))
    fundo.save(destino, quality=93)
    return destino


def gerar(roteiro: dict, corte: dict, n: int, pasta_aud: Path, pasta_img: Path, manifesto: dict,
          pasta_out: Path) -> Path | None:
    ids = [c["id"] for p in roteiro["partes"] for c in p["cenas"]]
    if corte["de"] not in ids or corte["ate"] not in ids:
        return None
    sel = ids[ids.index(corte["de"]): ids.index(corte["ate"]) + 1]
    tmp = pasta_out / "tmp" / f"corte{n}"
    tmp.mkdir(parents=True, exist_ok=True)
    clipes, itens, rotulos = [], [], []
    t = 0.0
    voz = []
    for i, cid in enumerate(sel):
        meta = ler_json(pasta_aud / f"{cid}.json")
        dur = meta["duracao"] + 0.2
        if t + dur > config()["cortes"]["segundos_max"]:
            break
        q = _quadro_vertical(pasta_img / f"{cid}.jpg", tmp / f"{cid}_v.jpg")
        destino = tmp / f"{cid}.mp4"
        rodar(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(q), "-t", f"{dur:.3f}", "-vf",
               f"scale=2160:-2,zoompan=z='1+0.06*on/{int(dur * 30)}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
               f":d=1:s={W}x{H}:fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               str(destino)])
        clipes.append(destino)
        a = montagem._ler_audio(pasta_aud / f"{cid}.mp3")
        voz.append(np.concatenate([a, np.zeros(int(0.2 * montagem.SR), dtype=np.float32)]))
        cena = next(x for p in roteiro["partes"] for x in p["cenas"] if x["id"] == cid)
        itens.append({"offset": t, "palavras": montagem.pontuar(meta["palavras"], cena["narracao"])})
        if manifesto.get(cid, {}).get("tipo") == "ia":
            rotulos.append((t, t + dur))
        t += dur
    if t < 15:
        return None
    lista = tmp / "lista.txt"
    lista.write_text("".join(f"file '{c.name}'\n" for c in clipes))
    mudo = tmp / "mudo.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy", str(mudo)])
    v = np.concatenate(voz)
    trilha = pasta_out / "tmp" / "trilha.wav"
    mix = montagem.trilha_mixada(v, trilha, config()["musica"]["volume"]) if trilha.exists() else v
    wav = tmp / "audio.wav"
    montagem._gravar_wav(mix, wav)
    ass = montagem.legenda_ass(itens, rotulos, tmp / "leg.ass", W, H, vertical=True,
                               ganchos=[(0, min(4.0, t), corte.get("gancho", ""))])
    destino = pasta_out / f"corte{n}.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-i", str(mudo), "-i", str(wav), "-vf", f"ass={ass}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "160k",
           "-shortest", "-movflags", "+faststart", str(destino)])
    log(f"Corte {n} pronto ({t:.0f}s)")
    return destino


def miniatura(titulo_livro: str, chamada: str, img: Path, destino: Path) -> Path:
    im = Image.open(img).convert("RGB")
    im = im.resize((1280, int(im.height * 1280 / im.width)))
    if im.height < 720:
        im = im.resize((int(im.width * 720 / im.height), 720))
    im = im.crop((0, 0, 1280, 720))
    im = ImageEnhance.Contrast(ImageEnhance.Brightness(im).enhance(0.8)).enhance(1.15)
    # degradê escuro à esquerda para o texto
    grad = Image.new("L", (1280, 720))
    gd = ImageDraw.Draw(grad)
    for x in range(1280):
        gd.line([(x, 0), (x, 720)], fill=int(max(0, 230 - x * 0.3)))
    im = Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, grad)
    d = ImageDraw.Draw(im)
    f1 = ImageFont.truetype(FONTE, 86)
    f2 = ImageFont.truetype(FONTE, 44)
    linhas, atual = [], ""
    for w in chamada.upper().split():
        if d.textlength(atual + " " + w, font=f1) > 700:
            linhas.append(atual.strip())
            atual = ""
        atual += " " + w
    linhas.append(atual.strip())
    y = 110
    for ln in linhas[:4]:
        d.text((60, y), ln, font=f1, fill=(255, 214, 90), stroke_width=4, stroke_fill=(0, 0, 0))
        y += 100
    d.text((60, y + 20), titulo_livro, font=f2, fill=(240, 240, 240), stroke_width=3, stroke_fill=(0, 0, 0))
    im.save(destino, quality=92)
    return destino


# ====================================================================== versão nova
FONTES_DIR = Path(__file__).resolve().parent.parent / "assets" / "fontes"


def _fonte(nome: str, tam: int) -> ImageFont.FreeTypeFont:
    arq = FONTES_DIR / nome
    return ImageFont.truetype(str(arq if arq.exists() else FONTE), tam)


def _cartao_final_vertical(fundo: Path, destino: Path, canal: str) -> Path:
    """Tela final dos Shorts: ▶ ASSISTA AO FILME COMPLETO."""
    im = Image.open(fundo).convert("RGB")
    im = im.resize((int(im.width * H / im.height), H))
    l = max(0, (im.width - W) // 2)
    im = im.crop((l, 0, l + W, H)).filter(ImageFilter.GaussianBlur(25))
    im = ImageEnhance.Brightness(im).enhance(0.35)
    d = ImageDraw.Draw(im)
    f_play, f1, f2, f3 = _fonte("Montserrat-ExtraBold.ttf", 210), _fonte("Montserrat-ExtraBold.ttf", 92), \
        _fonte("Cinzel-ExtraBold.ttf", 70), _fonte("Montserrat-SemiBold.ttf", 46)
    d.ellipse([W / 2 - 150, 520, W / 2 + 150, 820], fill=(204, 26, 26))
    d.polygon([(W / 2 - 45, 590), (W / 2 - 45, 750), (W / 2 + 75, 670)], fill=(255, 255, 255))
    for i, ln in enumerate(["ASSISTA AO", "FILME COMPLETO"]):
        d.text((W / 2, 950 + i * 110), ln, font=f1, fill=(255, 214, 60) if i else (255, 255, 255),
               anchor="mm", stroke_width=6, stroke_fill=(0, 0, 0))
    d.text((W / 2, 1210), "no canal", font=f3, fill=(235, 228, 210), anchor="mm")
    d.text((W / 2, 1290), canal.upper(), font=f2, fill=(240, 205, 120), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))
    d.text((W / 2, 1480), "toque no link logo abaixo", font=f3, fill=(255, 255, 255), anchor="mm",
           stroke_width=3, stroke_fill=(0, 0, 0))
    d.polygon([(W / 2 - 45, 1560), (W / 2 + 45, 1560), (W / 2, 1625)], fill=(255, 214, 60), outline=(0, 0, 0))
    im.save(destino, quality=93)
    return destino


# ---------------------------------------------------------------- imagens dos Shorts casadas com a fala
_STOP = set("""a o os as de da do das dos e é em no na nos nas um uma uns umas que se por para com como mais mas
ao aos à às seu sua seus suas ele ela eles elas isso esse essa este esta isto não sim foi ser era são há ter tem
quando onde porque pois já ou também muito muita sobre entre até sem pelo pela pelos pelas lhe lhes você vocês
cada todo toda todos todas qual quais quem mesmo mesma ainda depois antes assim então nunca sempre canal filme
completo livro inteiro história real toque link aqui embaixo""".split())
_USADAS: set[str] = set()      # cenas já usadas pelos Shorts deste vídeo (evita os 3 iguais)


def _termos(t: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-zà-úç]+", t.lower()) if len(w) > 3 and w not in _STOP}


def _trechos(texto: str, alvo: int = 30) -> list[str]:
    """Divide a fala em "parágrafos" de ~30 palavras (cerca de 12 s), sem quebrar frases."""
    frases = [f for f in re.split(r"(?<=[.!?])\s+", texto.strip()) if f]
    grupos, atual = [], []
    for fr in frases:
        atual.append(fr)
        if len(" ".join(atual).split()) >= alvo:
            grupos.append(" ".join(atual))
            atual = []
    if atual:
        if grupos and len(" ".join(atual).split()) < alvo / 2:
            grupos[-1] += " " + " ".join(atual)
        else:
            grupos.append(" ".join(atual))
    return grupos


def _cenas_com_imagem(roteiro: dict, pasta_img: Path, manifesto: dict) -> list[dict]:
    cenas = []
    for parte in roteiro.get("partes", []):
        for c in parte.get("cenas", []):
            info = manifesto.get(c["id"], {})
            if info.get("tipo") in ("ia", "foto") and (pasta_img / f"{c['id']}.jpg").exists():
                extras = [pasta_img / e for e in info.get("extras", []) if (pasta_img / e).exists()]
                cenas.append({"id": c["id"], "termos": _termos(c.get("narracao", "") + " " + c.get("capitulo", "")),
                              "imgs": [pasta_img / f"{c['id']}.jpg", *extras]})
    return cenas


def _escolher_imagens(texto: str, palavras: list[dict], dur_voz: float, cenas: list[dict]) -> list[tuple]:
    """Para cada trecho da fala, a cena do vídeo que fala da mesma coisa. Devolve (imagem, duração, id)."""
    trechos = _trechos(texto)
    total = max(1, sum(len(t.split()) for t in trechos))
    usadas_aqui, saida, acum, t0 = set(), [], 0, 0.0
    for i, tr in enumerate(trechos):
        acum += len(tr.split())
        if i == len(trechos) - 1 or not palavras:
            t1 = dur_voz + 0.3 if i == len(trechos) - 1 else dur_voz * acum / total
        else:
            t1 = palavras[min(len(palavras) - 1, round(len(palavras) * acum / total) - 1)]["fim"]
        q = _termos(tr)
        melhor, nota_m = None, -1.0
        for c in cenas:
            if c["id"] in usadas_aqui:
                continue
            nota = len(q & c["termos"]) / math.sqrt(len(c["termos"]) + 4)
            if c["id"] in _USADAS:
                nota *= 0.4
            if nota > nota_m:
                melhor, nota_m = c, nota
        if melhor is None:
            break
        usadas_aqui.add(melhor["id"])
        _USADAS.add(melhor["id"])
        dur = max(1.0, t1 - t0)
        imgs = melhor["imgs"][:2] if dur > 9 else melhor["imgs"][:1]   # 1 ou 2 imagens da MESMA cena
        saida += [(img, dur / len(imgs), melhor["id"]) for img in imgs]
        t0 = t1
    return saida


def gerar_short(roteiro: dict, short: dict, n: int, pasta_img: Path, manifesto: dict, pasta_out: Path) -> Path | None:
    """Short com mini-roteiro próprio (gancho → revelação → convite), imagens das cenas e tela final."""
    import asyncio
    from . import narracao
    tmp = pasta_out / "tmp" / f"short{n}"
    tmp.mkdir(parents=True, exist_ok=True)
    cfg = config()
    mp3 = tmp / "voz.mp3"
    palavras = asyncio.run(narracao._edge(short["narracao"], mp3, cfg["narracao"]["voz_edge"], "+4%"))
    dur_voz = montagem._ler_audio(mp3).shape[0] / montagem.SR
    if n == 1:
        _USADAS.clear()
    escolha = _escolher_imagens(short["narracao"], palavras, dur_voz, _cenas_com_imagem(roteiro, pasta_img, manifesto))
    if not escolha:
        return None
    imgs = [e[0] for e in escolha]
    ids_usados = sorted({e[2] for e in escolha})
    log(f"Short {n}: {len(imgs)} imagens das cenas {', '.join(ids_usados)}")
    clipes = []
    for i, (img, por, _) in enumerate(escolha):
        q = _quadro_vertical(img, tmp / f"q{i}.jpg")
        destino = tmp / f"s{i:02d}.mp4"
        rodar(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(q), "-t", f"{por:.3f}", "-vf",
               f"scale=2160:-2,zoompan=z='1+0.05*on/{int(por * 30)}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
               f":d=1:s={W}x{H}:fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               str(destino)])
        clipes.append(destino)
    final_img = _cartao_final_vertical(imgs[-1], tmp / "final.jpg", cfg["canal"]["nome"])
    rodar(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(final_img), "-t", "3.2", "-vf",
           f"fade=t=in:st=0:d=0.3,format=yuv420p", "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           str(tmp / "s99.mp4")])
    clipes.append(tmp / "s99.mp4")
    lista = tmp / "lista.txt"
    lista.write_text("".join(f"file '{c.name}'\n" for c in clipes))
    mudo = tmp / "mudo.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy", str(mudo)])
    total = sum(e[1] for e in escolha) + 3.2
    voz = np.zeros(int(montagem.SR * (total + 0.5)), dtype=np.float32)
    a = montagem._ler_audio(mp3)
    voz[: len(a)] += a[: len(voz)]
    from . import sons
    w = sons.whoosh(0.9, True).astype(np.float32) * 0.3
    i0 = int((total - 3.2) * montagem.SR)
    voz[i0:i0 + len(w)] += w[: len(voz) - i0]
    trilha = pasta_out / "tmp" / "trilha.wav"
    mix = montagem.trilha_mixada(voz, trilha, cfg["musica"]["volume"]) if trilha.exists() else voz
    wav = tmp / "audio.wav"
    montagem._gravar_wav(mix, wav)
    itens = [{"offset": 0.0, "palavras": montagem.pontuar(palavras, short["narracao"])}]
    rot = [(0.0, total - 3.2)] if any(manifesto.get(c, {}).get("tipo") == "ia" for c in ids_usados) else []
    ass = montagem.legenda_ass(itens, rot, tmp / "leg.ass", W, H, vertical=True,
                               ganchos=[(0, 3.5, short.get("gancho", ""))])
    destino = pasta_out / f"corte{n}.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-i", str(mudo), "-i", str(wav), "-vf", f"ass={ass}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "160k",
           "-shortest", "-movflags", "+faststart", str(destino)])
    log(f"Short {n} pronto ({total:.0f}s)")
    return destino


def miniatura_pro(img: Path, texto: str, destaque: str, livro: str, autor: str, destino: Path) -> Path:
    """Capa do vídeo: imagem forte à direita, 2 a 4 palavras enormes à esquerda, selo dourado do livro."""
    LW, LH = 1280, 720
    im = Image.open(img).convert("RGB")
    s = max(LW / im.width, LH / im.height)
    im = im.resize((int(im.width * s + 0.5), int(im.height * s + 0.5)), Image.LANCZOS)
    l = im.width - LW   # mantém o lado direito (onde fica o assunto)
    t = (im.height - LH) // 2
    im = im.crop((l, t, l + LW, t + LH))
    im = ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.25)).enhance(1.2)
    im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=80, threshold=3))
    # escurece a esquerda (texto) e as bordas
    msk = Image.new("L", (LW, LH))
    md = ImageDraw.Draw(msk)
    for x in range(LW):
        md.line([(x, 0), (x, LH)], fill=int(max(0, min(235, 300 - x * 0.42))))
    im = Image.composite(Image.new("RGB", (LW, LH), (5, 5, 8)), im, msk)
    yy, xx = np.mgrid[0:LH, 0:LW]
    vin = np.clip(1.15 - 0.55 * (((xx - LW * 0.62) / LW) ** 2 + ((yy - LH / 2) / LH) ** 2) * 2.2, 0.35, 1.0)
    im = Image.fromarray((np.array(im) * vin[..., None]).astype(np.uint8))
    # texto principal
    palavras = texto.upper().split()[:5]
    alvo = destaque.upper().strip()
    camada = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    tam = 170
    while True:
        f = _fonte("Montserrat-ExtraBold.ttf", tam)
        linhas, atual = [], []
        for p in palavras:
            teste = " ".join(atual + [p])
            if atual and d.textlength(teste, font=f) > 660:
                linhas.append(atual)
                atual = [p]
            else:
                atual.append(p)
        if atual:
            linhas.append(atual)
        altura = len(linhas) * tam * 1.02
        if (altura <= 450 and all(d.textlength(" ".join(ln), font=f) <= 680 for ln in linhas)) or tam <= 70:
            break
        tam -= 8
    y = (LH - 90 - altura) / 2
    sombra = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sombra)
    for ln in linhas:
        x = 56
        for p in ln:
            cor = (255, 212, 0) if p.strip(".,!?") == alvo or alvo in p else (255, 255, 255)
            ds.text((x + 6, y + 8), p, font=f, fill=(0, 0, 0, 230))
            d.text((x, y), p, font=f, fill=cor, stroke_width=max(6, tam // 16), stroke_fill=(0, 0, 0))
            x += d.textlength(p + " ", font=f)
        y += tam * 1.02
    sombra = sombra.filter(ImageFilter.GaussianBlur(8))
    im = Image.alpha_composite(Image.alpha_composite(im.convert("RGBA"), sombra), camada)
    # selo dourado com o livro
    d = ImageDraw.Draw(im)
    fs = _fonte("Montserrat-ExtraBold.ttf", 30)
    selo = f"{livro.upper()}  ·  {autor.upper()}" if autor else livro.upper()
    while d.textlength(selo, font=fs) > 640 and fs.size > 18:
        fs = _fonte("Montserrat-ExtraBold.ttf", fs.size - 2)
    wsel = d.textlength(selo, font=fs) + 44
    d.rounded_rectangle([50, LH - 92, 50 + wsel, LH - 38], radius=27, fill=(214, 166, 70))
    d.text((72, LH - 65), selo, font=fs, fill=(20, 14, 6), anchor="lm")
    im.convert("RGB").save(destino, quality=94)
    return destino
