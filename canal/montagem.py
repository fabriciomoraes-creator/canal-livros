"""Montagem com FFmpeg: movimento leve de câmera, cartões de título, legenda, trilha e créditos."""
from __future__ import annotations

import random
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import musica
from .imagens import FONTE
from .util import config, gravar_json, ler_json, log, rodar

SR = 44100
PAUSA = 0.35          # respiro entre cenas
FONTE_SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


# ------------------------------------------------------------------ vídeo
def _movimento(i: int, dur: float, W: int, H: int, fps: int, quadrada: bool) -> str:
    """Escolhe um movimento de câmera suave (zoom lento ou panorâmica)."""
    frames = max(1, int(dur * fps))
    tipo = ["zoom_in", "pan_dir", "zoom_out", "pan_esq", "pan_cima"][i % 5]
    if quadrada and tipo in ("pan_dir", "pan_esq"):
        tipo = "pan_cima"
    vel = 0.10 / frames      # 10% de zoom ao longo da cena
    base = f"scale={W * 2}:-2"
    if tipo == "zoom_in":
        z = f"1.0+{vel}*on"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif tipo == "zoom_out":
        z = f"1.10-{vel}*on"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif tipo == "pan_dir":
        z, x, y = "1.12", f"(iw-iw/zoom)*on/{frames}", "ih/2-(ih/zoom/2)"
    elif tipo == "pan_esq":
        z, x, y = "1.12", f"(iw-iw/zoom)*(1-on/{frames})", "ih/2-(ih/zoom/2)"
    else:   # pan para cima (bom para imagens quadradas/retratos)
        z, x, y = "1.12", "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*(0.75-0.5*on/{frames})"
    return (f"{base},zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps}")


def _preparar(img: Path, W: int, H: int) -> tuple[Path, bool]:
    """Ajusta a imagem para 16:9 (ou quadrada, que ganha panorâmica vertical)."""
    im = Image.open(img).convert("RGB")
    w, h = im.size
    quadrada = h / w > 0.75
    if quadrada:   # mantém mais altura para a câmera "descer/subir"
        alvo_h = int(w * 9 / 16 * 1.45)
        if h > alvo_h:
            top = int((h - alvo_h) * 0.4)
            im = im.crop((0, top, w, top + alvo_h))
    else:
        alvo_w = int(h * 16 / 9)
        if w > alvo_w:
            l = (w - alvo_w) // 2
            im = im.crop((l, 0, l + alvo_w, h))
        elif w < alvo_w:
            alvo_h = int(w * 9 / 16)
            t = (h - alvo_h) // 2
            im = im.crop((0, t, w, t + alvo_h))
    saida = img.with_name(img.stem + "_prep.jpg")
    im.save(saida, quality=94)
    return saida, quadrada


def clipe(img: Path, dur: float, destino: Path, i: int, fade_in=False, fade_out=False) -> Path:
    cfg = config()["video"]
    W, H, fps = cfg["largura"], cfg["altura"], cfg["fps"]
    prep, quadrada = _preparar(img, W, H)
    vf = _movimento(i, dur, W, H, fps, quadrada)
    if fade_in:
        vf += ",fade=t=in:st=0:d=0.6"
    if fade_out:
        vf += f",fade=t=out:st={max(0, dur - 0.6):.2f}:d=0.6"
    vf += ",format=yuv420p"
    rodar(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(prep), "-t", f"{dur:.3f}",
           "-vf", vf, "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
           "-pix_fmt", "yuv420p", str(destino)])
    return destino


def cartao_titulo(linhas: list[tuple[str, int, tuple]], destino: Path, fundo: Path | None = None) -> Path:
    cfg = config()["video"]
    W, H = cfg["largura"], cfg["altura"]
    if fundo and fundo.exists():
        from PIL import ImageFilter, ImageEnhance
        im = Image.open(fundo).convert("RGB")
        im = im.resize((W, int(im.height * W / im.width))).crop((0, 0, W, H))
        im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(6))).enhance(0.35)
    else:
        im = Image.new("RGB", (W, H), (10, 11, 14))
    d = ImageDraw.Draw(im)
    total = sum(t + 30 for _, t, _ in linhas)
    y = (H - total) / 2
    for texto, tam, cor in linhas:
        f = ImageFont.truetype(FONTE, tam)
        while d.textlength(texto, font=f) > W * 0.86 and tam > 24:   # encolhe títulos longos
            tam -= 4
            f = ImageFont.truetype(FONTE, tam)
        d.text((W / 2, y + tam / 2), texto, font=f, fill=cor, anchor="mm")
        y += tam + 30
    im.save(destino, quality=94)
    return destino


# ------------------------------------------------------------------ áudio
def _ler_audio(arq: Path) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(arq), "-f", "s16le", "-ac", "1",
                        "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768


def _gravar_wav(x: np.ndarray, destino: Path) -> None:
    x = np.clip(x, -1, 1)
    s = (x * 32767).astype(np.int16)
    est = np.stack([s, s], axis=1) if s.ndim == 1 else s
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(est.tobytes())


def trilha_mixada(voz: np.ndarray, trilha: Path, volume: float) -> np.ndarray:
    m = _ler_audio(trilha)
    if len(m) < len(voz):
        m = np.tile(m, int(np.ceil(len(voz) / len(m))))
    m = m[: len(voz)]
    # "ducking": a música abaixa quando há voz e sobe um pouco nos silêncios
    env = np.abs(voz)
    janela = int(SR * 0.4)
    env = np.convolve(env, np.ones(janela) / janela, mode="same")
    tem_voz = np.clip(env * 25, 0, 1)
    ganho = volume * (1.0 - 0.45 * tem_voz) * 1.0
    fade = np.minimum(1, np.arange(len(m)) / (SR * 2)) * np.minimum(1, (len(m) - np.arange(len(m))) / (SR * 4))
    return voz * 0.95 + m * ganho * fade * 2.2


# ------------------------------------------------------------------ legenda
def _ass_tempo(s: float) -> str:
    h, r = divmod(max(0, s), 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def pontuar(palavras: list[dict], texto: str) -> list[dict]:
    """A voz devolve as palavras sem pontuação; recoloca a pontuação do roteiro (para a legenda quebrar certo)."""
    import re as _re
    tokens = texto.split()
    limpa = lambda t: _re.sub(r"[^\w]", "", t.lower())
    out, j = [], 0
    for p in palavras:
        alvo = limpa(p["p"])
        k = j
        while k < len(tokens) and k < j + 4 and not limpa(tokens[k]).startswith(alvo[:4] or "#"):
            k += 1
        if k < len(tokens) and k < j + 4:
            out.append({**p, "p": tokens[k]})
            j = k + 1
        else:
            out.append(p)
    return out


def _blocos(palavras: list[dict], max_chars=40, max_pal=8) -> list[tuple[float, float, str]]:
    out, atual = [], []
    for p in palavras:
        atual.append(p)
        texto = " ".join(x["p"] for x in atual)
        fim_frase = p["p"][-1:] in ".!?…:;"
        if len(texto) >= max_chars or len(atual) >= max_pal or fim_frase or p["p"].endswith(","):
            if len(atual) >= 3 or fim_frase or len(texto) >= max_chars:
                out.append((atual[0]["ini"], atual[-1]["fim"], texto))
                atual = []
    if atual:
        out.append((atual[0]["ini"], atual[-1]["fim"], " ".join(x["p"] for x in atual)))
    return out


def legenda_ass(itens: list[dict], rotulos: list[tuple[float, float]], destino: Path,
                W: int, H: int, vertical: bool = False, ganchos=()) -> Path:
    """itens: [{offset, palavras}] ; rotulos: trechos com imagem de IA."""
    cfg = config()["video"]
    tam = 76 if vertical else 54
    margem = 520 if vertical else 70
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Leg,DejaVu Sans,{tam},&H00FFFFFF,&H0000E5FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,{5 if vertical else 3},1,2,80,80,{margem},1
Style: Rot,DejaVu Sans,{24 if not vertical else 30},&H90FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,9,40,40,30,1
Style: Gancho,DejaVu Serif,{84 if vertical else 60},&H0000E5FF,&H00FFFFFF,&H00000000,&HA0000000,1,0,0,0,100,100,0,0,3,4,0,8,60,60,{260 if vertical else 80},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    linhas = []
    for it in itens:
        for ini, fim, txt in _blocos(it["palavras"], 24 if vertical else 42, 5 if vertical else 8):
            a, b = it["offset"] + ini, it["offset"] + fim + 0.12
            txt = txt.replace("{", "(").replace("}", ")")
            linhas.append(f"Dialogue: 0,{_ass_tempo(a)},{_ass_tempo(b)},Leg,,0,0,0,,{txt}")
    rot = cfg.get("rotulo_ia")
    if rot:
        for a, b in rotulos:
            linhas.append(f"Dialogue: 0,{_ass_tempo(a)},{_ass_tempo(b)},Rot,,0,0,0,,{rot}")
    for a, b, txt in ganchos:
        linhas.append(f"Dialogue: 1,{_ass_tempo(a)},{_ass_tempo(b)},Gancho,,0,0,0,,{txt}")
    destino.write_text(cab + "\n".join(linhas) + "\n", encoding="utf-8")
    return destino


# ------------------------------------------------------------------ principal
def montar(roteiro: dict, pasta_aud: Path, pasta_img: Path, manifesto: dict, pasta_out: Path) -> dict:
    cfg = config()
    W, H, fps = cfg["video"]["largura"], cfg["video"]["altura"], cfg["video"]["fps"]
    tmp = pasta_out / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    livro = roteiro["livro"]

    # Linha do tempo: [abertura] [cenas do livro] [cartão parte 2] [cenas da história] [final]
    seq = []   # (tipo, id/arquivo, duração, extra)
    t_abert = 4.5
    abertura = cartao_titulo([(livro["titulo"].upper(), 92, (240, 228, 200)),
                              (livro.get("autor", ""), 48, (190, 180, 160))],
                             tmp / "abertura.jpg", pasta_img / "c01.jpg")
    seq.append(("cartao", abertura, t_abert, None))
    capitulos = [(0.0, "Abertura")]
    for pi, parte in enumerate(roteiro["partes"]):
        if pi > 0:
            img = pasta_img / f"{parte['cenas'][0]['id']}.jpg"
            car = cartao_titulo([("PARTE 2", 46, (200, 170, 110)),
                                 (parte.get("titulo_cartao") or "A história real", 84, (240, 228, 200))],
                                tmp / f"parte{pi}.jpg", img)
            seq.append(("cartao", car, 4.0, None))
        for c in parte["cenas"]:
            meta = ler_json(pasta_aud / f"{c['id']}.json")
            seq.append(("cena", c, meta["duracao"] + PAUSA, meta))
    final = cartao_titulo([("Obrigado por assistir", 70, (240, 228, 200)),
                           ("Créditos das imagens e fontes na descrição", 40, (190, 180, 160))],
                          tmp / "final.jpg", pasta_img / f"{roteiro['partes'][-1]['cenas'][-1]['id']}.jpg")
    seq.append(("cartao", final, 6.0, None))

    # tempos
    t = 0.0
    tempos = []
    cap_atual = None
    for tipo, obj, dur, meta in seq:
        tempos.append(t)
        if tipo == "cena" and obj.get("capitulo") and obj["capitulo"] != cap_atual:
            cap_atual = obj["capitulo"]
            capitulos.append((t, cap_atual))
        t += dur
    total = t

    # clipes em paralelo
    trabalhos = []
    for i, ((tipo, obj, dur, meta), t0) in enumerate(zip(seq, tempos)):
        destino = tmp / f"v{i:03d}.mp4"
        img = obj if tipo == "cartao" else pasta_img / f"{obj['id']}.jpg"
        borda = tipo == "cartao" or (i + 1 < len(seq) and seq[i + 1][0] == "cartao") or seq[i - 1][0] == "cartao"
        trabalhos.append((img, dur, destino, i, tipo == "cartao" or seq[i - 1][0] == "cartao",
                          tipo == "cartao" or (i + 1 < len(seq) and seq[i + 1][0] == "cartao")))
    log(f"Renderizando {len(trabalhos)} clipes ({total / 60:.1f} min)...")
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(lambda a: clipe(*a) if not a[2].exists() else a[2], trabalhos))
    lista = tmp / "lista.txt"
    lista.write_text("".join(f"file '{a[2].name}'\n" for a in trabalhos))
    video_mudo = tmp / "video_mudo.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy",
           str(video_mudo)])

    # áudio
    voz = np.zeros(int(SR * (total + 1)), dtype=np.float32)
    itens, rotulos = [], []
    for (tipo, obj, dur, meta), t0 in zip(seq, tempos):
        if tipo != "cena":
            continue
        a = _ler_audio(pasta_aud / f"{obj['id']}.mp3")
        i0 = int(t0 * SR)
        voz[i0:i0 + len(a)] += a[: len(voz) - i0]
        itens.append({"offset": t0, "palavras": pontuar(meta["palavras"], obj["narracao"])})
        if manifesto.get(obj["id"], {}).get("tipo") == "ia":
            rotulos.append((t0, t0 + dur))
    trilha = musica.escolher(total + 2, tmp / "trilha.wav", semente=sum(map(ord, livro["titulo"])))
    if trilha != tmp / "trilha.wav":   # música da pasta: converte para os cortes reaproveitarem
        rodar(["ffmpeg", "-y", "-v", "error", "-i", str(trilha), "-ar", str(SR), "-ac", "2",
               str(tmp / "trilha.wav")])
        trilha = tmp / "trilha.wav"
    mix = trilha_mixada(voz, trilha, cfg["musica"]["volume"])
    audio = tmp / "audio.wav"
    _gravar_wav(mix, audio)
    gravar_json(pasta_out / "linha_do_tempo.json",
                {"total": total, "cenas": [{"id": o["id"], "ini": t0, "dur": d}
                                           for (tp, o, d, m), t0 in zip(seq, tempos) if tp == "cena"],
                 "capitulos": capitulos})

    ass = legenda_ass(itens, rotulos, tmp / "legenda.ass", W, H)
    final_mp4 = pasta_out / "video.mp4"
    vf = f"ass={ass}" if cfg["video"]["legenda"] else "null"
    log("Juntando vídeo, voz, trilha e legenda...")
    rodar(["ffmpeg", "-y", "-v", "error", "-i", str(video_mudo), "-i", str(audio), "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final_mp4)])
    # SRT separado (o YouTube aceita como legenda oficial também)
    srt = []
    n = 0
    for it in itens:
        for ini, fim, txt in _blocos(it["palavras"]):
            n += 1
            f = lambda s: f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{int(s % 60):02d},{int(s * 1000 % 1000):03d}"
            srt.append(f"{n}\n{f(it['offset'] + ini)} --> {f(it['offset'] + fim)}\n{txt}\n")
    (pasta_out / "legenda.srt").write_text("\n".join(srt), encoding="utf-8")
    return {"video": final_mp4, "duracao": total, "capitulos": capitulos, "audio": audio}


def previa_leve(video: Path, destino: Path) -> Path:
    """Versão 480p pequena para mandar no Telegram (limite de 50 MB)."""
    dur = float(rodar(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                       "default=nw=1:nk=1", str(video)]).stdout)
    kbps = int(min(900, (45 * 8 * 1024) / dur - 64))
    rodar(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", "scale=-2:480", "-c:v", "libx264",
           "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k",
           "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-movflags", "+faststart", str(destino)])
    return destino
