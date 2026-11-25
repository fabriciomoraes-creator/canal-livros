"""Montagem com FFmpeg: movimento leve de câmera, cartões de título, legenda, trilha e créditos."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import musica
from .imagens import FONTE
from .util import config, duracao_midia, gravar_json, ler_json, log, rodar

SR = 44100
PAUSA = 0.35          # respiro entre cenas
FONTE_SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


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


def trilha_mixada(voz: np.ndarray, trilha: Path, volume: float, env: np.ndarray | None = None) -> np.ndarray:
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
    if env is not None:
        ganho = ganho * env[: len(ganho)]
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
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _texto_camada(linhas: list[tuple[str, str, int, tuple]], W: int, H: int, y_centro: float = 0.5,
                  escurecer: int = 110) -> np.ndarray:
    """Camada RGBA (BGR+alfa) com títulos elegantes, para sobrepor ao vídeo (escurece o fundo junto)."""
    from PIL import Image as _I
    im = _I.new("RGBA", (W, H), (0, 0, 0, escurecer))
    d = ImageDraw.Draw(im)
    fontes = {"titulo": ASSETS / "fontes" / "Cinzel-ExtraBold.ttf", "sub": ASSETS / "fontes" / "Montserrat-Light.ttf",
              "rotulo": ASSETS / "fontes" / "Montserrat-SemiBold.ttf"}
    alturas = [tam + 26 for _, _, tam, _ in linhas]
    y = H * y_centro - sum(alturas) / 2
    for (texto, tipo, tam, cor), alt in zip(linhas, alturas):
        arq = fontes.get(tipo, fontes["sub"])
        f = ImageFont.truetype(str(arq if arq.exists() else FONTE), tam)
        while d.textlength(texto, font=f) > W * 0.84 and tam > 24:
            tam -= 4
            f = ImageFont.truetype(str(arq if arq.exists() else FONTE), tam)
        sombra = _I.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sombra).text((W / 2, y + tam / 2 + 4), texto, font=f, fill=(0, 0, 0, 200), anchor="mm")
        from PIL import ImageFilter as _F
        im = _I.alpha_composite(im, sombra.filter(_F.GaussianBlur(10)))
        d = ImageDraw.Draw(im)
        d.text((W / 2, y + tam / 2), texto, font=f, fill=cor + (255,), anchor="mm")
        y += alt
    arr = np.array(im)
    return np.dstack([arr[..., 2], arr[..., 1], arr[..., 0], arr[..., 3]]).astype(np.float32)


def _render_trabalho(args):
    from . import movimento
    tipo, kw = args
    if kw["destino"].exists():
        return kw["destino"]
    if tipo == "asset":
        rodar(["ffmpeg", "-y", "-v", "error", "-i", str(kw["arquivo"]), "-an", "-r", str(kw["fps"]), "-c:v", "libx264",
               "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-vf", f"scale={kw['W']}:{kw['H']}",
               str(kw["destino"])])
        return kw["destino"]
    texto = kw.pop("texto_linhas", None)
    W, H, y = kw.pop("W"), kw.pop("H"), kw.pop("y_texto", 0.5)
    camada = _texto_camada(texto, W, H, y) if texto else None
    kw.pop("fps", None)
    return movimento.renderizar_cena(texto=camada, **kw)


def _asset(nome: str) -> Path | None:
    p = ASSETS / nome
    if p.exists():
        return p
    try:   # gera na hora se tiver navegador (normalmente já vem pronto no repositório)
        from . import animacao
        return animacao.vinheta(p) if nome == "vinheta.mp4" else None
    except Exception as e:
        log(f"Sem {nome}: {e}")
        return None


def montar(roteiro: dict, pasta_aud: Path, pasta_img: Path, manifesto: dict, pasta_out: Path) -> dict:
    from concurrent.futures import ProcessPoolExecutor
    from . import sons
    cfg = config()
    W, H, fps = cfg["video"]["largura"], cfg["video"]["altura"], cfg["video"]["fps"]
    tmp = pasta_out / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    livro = roteiro["livro"]
    ab = roteiro.get("abertura") or {}

    def imgs_da_cena(cid: str) -> list[Path]:
        base = [pasta_img / f"{cid}.jpg"]
        return base + [pasta_img / e for e in manifesto.get(cid, {}).get("extras", []) if (pasta_img / e).exists()]

    seq = []   # cada item: tipo, dur, trabalho, fala(meta+id), ia, capitulo, som

    # 1) gancho
    for g in ab.get("gancho", []):
        meta = ler_json(pasta_aud / f"{g['id']}.json")
        origem = g.get("imagem_de")
        if origem and not (pasta_img / f"{origem}.jpg").exists():
            origem = None
        imgs = imgs_da_cena(origem) if origem else [pasta_img / f"{g['id']}.jpg"]
        if not imgs[0].exists():
            primeira = roteiro["partes"][0]["cenas"][0]["id"]
            origem, imgs = primeira, imgs_da_cena(primeira)
        seq.append({"tipo": "cena", "id": g["id"], "dur": meta["duracao"] + 0.25, "meta": meta, "texto": g["narracao"],
                    "imgs": imgs, "ambiente": g.get("ambiente", ""), "ia": manifesto.get(origem or "", {}).get("tipo", "ia") == "ia",
                    "capitulo": "Abertura"})
    # 2) apresentação do livro
    if ab.get("livro"):
        meta = ler_json(pasta_aud / "livro.json")
        seq.append({"tipo": "cena", "id": "livro", "dur": meta["duracao"] + 0.9, "meta": meta,
                    "texto": ab["livro"]["narracao"], "imgs": [pasta_img / "livro_capa.jpg"], "ambiente": "poeira",
                    "ia": False, "titulo": [(livro["titulo"].upper(), "titulo", 96, (240, 214, 150)),
                                            (livro.get("autor", ""), "sub", 46, (232, 224, 208))],
                    "texto_ini": 1.0})
    # 3) vinheta do canal
    vin = _asset("vinheta.mp4")
    if vin:
        seq.append({"tipo": "asset", "id": "vinheta", "arquivo": vin, "dur": duracao_midia(vin)})
    # 4) as partes do filme
    for pi, parte in enumerate(roteiro["partes"]):
        if pi > 0:
            primeira = parte["cenas"][0]["id"]
            seq.append({"tipo": "cena", "id": f"parte{pi}", "dur": 4.0, "meta": None, "texto": "",
                        "imgs": [pasta_img / f"{primeira}.jpg"], "ambiente": parte["cenas"][0].get("ambiente", ""),
                        "ia": False, "titulo": [(f"PARTE {pi + 1}", "rotulo", 40, (214, 172, 96)),
                                                ((parte.get("titulo_cartao") or "A história real").upper(), "titulo", 84,
                                                 (240, 226, 196))],
                        "texto_ini": 0.3, "escurecer": True, "som": "whoosh"})
        for c in parte["cenas"]:
            meta = ler_json(pasta_aud / f"{c['id']}.json")
            seq.append({"tipo": "cena", "id": c["id"], "dur": meta["duracao"] + PAUSA, "meta": meta, "texto": c["narracao"],
                        "imgs": imgs_da_cena(c["id"]), "ambiente": c.get("ambiente", ""),
                        "ia": manifesto.get(c["id"], {}).get("tipo") == "ia", "capitulo": c.get("capitulo")})
    # 5) tela de inscrição
    cta = ASSETS / "inscreva.mp4"
    if cta.exists():
        seq.append({"tipo": "asset", "id": "inscreva", "arquivo": cta, "dur": duracao_midia(cta)})

    # tempos e capítulos
    t, capitulos, cap_atual = 0.0, [], None
    for it in seq:
        it["ini"] = t
        cap = it.get("capitulo")
        if cap and cap != cap_atual:
            capitulos.append((t, cap))
            cap_atual = cap
        t += it["dur"]
    total = t

    # trabalhos de vídeo (em paralelo)
    trabalhos = []
    for i, it in enumerate(seq):
        destino = tmp / f"v{i:03d}_{it['id']}.mp4"
        it["clip"] = destino
        if it["tipo"] == "asset":
            trabalhos.append(("asset", {"arquivo": it["arquivo"], "destino": destino, "fps": fps, "W": W, "H": H}))
            continue
        ant = seq[i - 1]["tipo"] if i else "asset"
        prox = seq[i + 1]["tipo"] if i + 1 < len(seq) else "asset"
        kw = {"imagens": it["imgs"], "dur": it["dur"], "destino": destino, "chave": it["id"],
              "ambiente": it.get("ambiente", ""), "fade_in": ant == "asset" or it["id"].startswith("parte"),
              "fade_out": prox == "asset" or (i + 1 < len(seq) and seq[i + 1]["id"].startswith("parte")),
              "indice": i, "W": W, "H": H, "fps": fps}
        if it.get("titulo"):
            kw["texto_linhas"] = it["titulo"]
            kw["texto_ini"] = it.get("texto_ini", 0.5)
        trabalhos.append(("cena", kw))
    log(f"Renderizando {len(trabalhos)} cenas animadas ({total / 60:.1f} min)...")
    import os
    with ProcessPoolExecutor(max_workers=max(1, min(3, (os.cpu_count() or 2)))) as ex:
        list(ex.map(_render_trabalho, trabalhos))
    lista = tmp / "lista.txt"
    lista.write_text("".join(f"file '{it['clip'].name}'\n" for it in seq))
    video_mudo = tmp / "video_mudo.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy", str(video_mudo)])

    # áudio: voz + efeitos/sons das vinhetas + trilha (que abaixa nas vinhetas)
    n = int(SR * (total + 1))
    voz = np.zeros(n, dtype=np.float32)
    efeitos = np.zeros(n, dtype=np.float32)
    env_trilha = np.ones(n, dtype=np.float32)
    itens_leg, rotulos = [], []
    for it in seq:
        i0 = int(it["ini"] * SR)
        if it["tipo"] == "asset":
            a = _ler_audio(it["arquivo"])
            efeitos[i0:i0 + len(a)] += a[: n - i0]
            i1 = min(n, i0 + int(it["dur"] * SR))
            env_trilha[i0:i1] = 0.0
            continue
        if it.get("meta"):
            a = _ler_audio(pasta_aud / f"{it['id']}.mp3")
            voz[i0:i0 + len(a)] += a[: n - i0]
            itens_leg.append({"offset": it["ini"], "palavras": pontuar(it["meta"]["palavras"], it["texto"])})
        if it.get("som") == "whoosh":
            w = sons.whoosh(1.2, True).astype(np.float32) * 0.35
            efeitos[i0:i0 + len(w)] += w[: n - i0]
        if it.get("ia"):
            rotulos.append((it["ini"], it["ini"] + it["dur"]))
    janela = int(SR * 0.5)
    env_trilha = np.convolve(env_trilha, np.ones(janela) / janela, mode="same").astype(np.float32)
    trilha = musica.escolher(total + 2, tmp / "trilha.wav", semente=sum(map(ord, livro["titulo"])))
    if trilha != tmp / "trilha.wav":
        rodar(["ffmpeg", "-y", "-v", "error", "-i", str(trilha), "-ar", str(SR), "-ac", "2", str(tmp / "trilha.wav")])
        trilha = tmp / "trilha.wav"
    mix = trilha_mixada(voz, trilha, cfg["musica"]["volume"], env_trilha) + efeitos
    audio = tmp / "audio.wav"
    _gravar_wav(mix, audio)
    gravar_json(pasta_out / "linha_do_tempo.json",
                {"total": total, "cenas": [{"id": it["id"], "ini": it["ini"], "dur": it["dur"]} for it in seq],
                 "capitulos": capitulos})

    ass = legenda_ass(itens_leg, rotulos, tmp / "legenda.ass", W, H)
    final_mp4 = pasta_out / "video.mp4"
    vf = f"ass={ass}" if cfg["video"]["legenda"] else "null"
    log("Juntando vídeo, voz, trilha e legenda...")
    rodar(["ffmpeg", "-y", "-v", "error", "-i", str(video_mudo), "-i", str(audio), "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-maxrate", "9M", "-bufsize", "18M",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
           str(final_mp4)])
    srt, k = [], 0
    fmt = lambda s: f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{int(s % 60):02d},{int(s * 1000 % 1000):03d}"
    for it in itens_leg:
        for ini, fim, txt in _blocos(it["palavras"]):
            k += 1
            srt.append(f"{k}\n{fmt(it['offset'] + ini)} --> {fmt(it['offset'] + fim)}\n{txt}\n")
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
