"""Cortes verticais (Shorts) e miniatura (thumbnail)."""
from __future__ import annotations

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
