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


def _cabecalho_ass(W: int, H: int, vertical: bool) -> str:
    tam = 76 if vertical else 54
    margem = 520 if vertical else 70
    return f"""[Script Info]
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


def eventos_legenda(itens: list[dict], rotulos: list[tuple[float, float]], vertical: bool = False,
                    ganchos=()) -> list[tuple]:
    """Lista de (camada, início, fim, estilo, texto) do vídeo inteiro."""
    ev = []
    for it in itens:
        for ini, fim, txt in _blocos(it["palavras"], 24 if vertical else 42, 5 if vertical else 8):
            ev.append((0, it["offset"] + ini, it["offset"] + fim + 0.12, "Leg", txt.replace("{", "(").replace("}", ")")))
    # duas legendas ao mesmo tempo fazem a de baixo "subir" na tela: cada uma termina antes da próxima
    ev.sort(key=lambda e: e[1])
    for i in range(len(ev) - 1):
        if ev[i][2] > ev[i + 1][1]:
            ev[i] = (ev[i][0], ev[i][1], max(ev[i][1] + 0.05, ev[i + 1][1] - 0.01), ev[i][3], ev[i][4])
    rot = config()["video"].get("rotulo_ia")
    if rot:
        ev += [(0, a, b, "Rot", rot) for a, b in rotulos]
    ev += [(1, a, b, "Gancho", txt) for a, b, txt in ganchos]
    return ev


def escrever_ass(eventos: list[tuple], destino: Path, W: int, H: int, vertical: bool = False,
                 ini: float = 0.0, fim: float | None = None) -> Path:
    """Escreve o .ass; com ini/fim, só o trecho daquele clipe (tempos relativos ao clipe)."""
    linhas = []
    for camada, a, b, estilo, txt in eventos:
        if fim is not None and (b <= ini or a >= fim):
            continue
        a2, b2 = max(0.0, a - ini), (min(b, fim) if fim is not None else b) - ini
        linhas.append(f"Dialogue: {camada},{_ass_tempo(a2)},{_ass_tempo(b2)},{estilo},,0,0,0,,{txt}")
    destino.write_text(_cabecalho_ass(W, H, vertical) + "\n".join(linhas) + "\n", encoding="utf-8")
    return destino


def legenda_ass(itens: list[dict], rotulos: list[tuple[float, float]], destino: Path,
                W: int, H: int, vertical: bool = False, ganchos=()) -> Path:
    return escrever_ass(eventos_legenda(itens, rotulos, vertical, ganchos), destino, W, H, vertical)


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
        rodar(["ffmpeg", "-y", "-v", "error", "-i", str(kw["arquivo"]), "-an", "-vf", f"scale={kw['W']}:{kw['H']}",
               *movimento.CODIFICACAO, str(kw["destino"])])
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


MAX_SEG_POR_TOMADA = 7.5


def _recortes(img: Path, W: int, H: int, quantos: int, usados: set) -> list[Path]:
    """Cortes de câmera ("punch-in") de uma imagem: os trechos com mais detalhe, ampliados.
    Como na edição de cinema, um corte para um plano mais fechado do mesmo momento."""
    import cv2
    src = cv2.imread(str(img))
    if src is None:
        return []
    h, w = src.shape[:2]
    # só corta se sobrar resolução: ampliar demais deixa a imagem borrada/estourada
    if w < 1100:
        return []
    cinza = cv2.cvtColor(cv2.resize(src, (w // 4, h // 4)), cv2.COLOR_BGR2GRAY)
    lap = np.abs(cv2.Laplacian(cinza, cv2.CV_32F))
    candidatos = []
    for esc in (0.82, 0.72):
        cw = int(w * esc)
        ch = int(cw * H / W)                 # sempre 16:9: nada esticado
        if ch > h or cw < 900:
            continue
        for fx in (0.0, 0.5, 1.0):
            for fy in (0.2, 0.5, 0.8):
                x, y = int((w - cw) * fx), int((h - ch) * fy)
                janela = cinza[y // 4:(y + ch) // 4, x // 4:(x + cw) // 4]
                brilho = float(janela.mean())
                if brilho < 25 or brilho > 225:  # trecho escuro demais ou estourado: não serve
                    continue
                nota = float(lap[y // 4:(y + ch) // 4, x // 4:(x + cw) // 4].mean())
                candidatos.append((nota, esc, x, y, cw, ch))
    candidatos.sort(reverse=True)
    saida, escolhidos = [], []
    for nota, esc, x, y, cw, ch in candidatos:
        if len(saida) >= quantos:
            break
        # não repete um enquadramento quase igual a outro já usado
        if any(abs(x - a) < cw * 0.2 and abs(y - b) < ch * 0.2 for a, b in escolhidos):
            continue
        destino = img.with_name(f"{img.stem}_z{len(escolhidos) + 1}.jpg")
        if destino in usados:
            continue
        ampliada = cv2.resize(src[y:y + ch, x:x + cw], (W, H), interpolation=cv2.INTER_CUBIC)
        suave = cv2.GaussianBlur(ampliada, (0, 0), 1.2)
        nitida = cv2.addWeighted(ampliada, 1.35, suave, -0.35, 0)   # devolve a nitidez perdida na ampliação
        cv2.imwrite(str(destino), nitida, [cv2.IMWRITE_JPEG_QUALITY, 93])
        escolhidos.append((x, y))
        saida.append(destino)
    return saida


def variar_tomadas(imgs: list[Path], dur: float, W: int, H: int) -> list[Path]:
    """Nenhuma imagem fica mais de ~7,5 s parada: se faltam imagens, cria cortes de câmera das que existem."""
    imgs = [i for i in imgs if Path(i).exists()]
    if not imgs:
        return imgs
    import math
    precisa = min(6, math.ceil(dur / MAX_SEG_POR_TOMADA))
    if len(imgs) >= precisa:
        return imgs
    faltam = precisa - len(imgs)
    extras = {i: _recortes(Path(i), W, H, math.ceil(faltam / len(imgs)), set()) for i in imgs}
    # intercala: plano aberto, plano fechado, próximo plano aberto, ...
    ordem = []
    for i in imgs:
        ordem.append(i)
        ordem += extras[i][:1]
    resto = [e for i in imgs for e in extras[i][1:]]
    ordem += resto
    return ordem[:max(precisa, len(imgs))]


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
    # 2) apresentação de prestígio do livro (várias falas; a primeira com o título na tela)
    for a in ab.get("apresentacao", []):
        meta = ler_json(pasta_aud / f"{a['id']}.json")
        img = pasta_img / f"{a['id']}.jpg"
        it = {"tipo": "cena", "id": a["id"], "dur": meta["duracao"] + 0.3, "meta": meta, "texto": a["narracao"],
              "imgs": [img if img.exists() else pasta_img / "livro_capa.jpg"], "ambiente": a.get("ambiente") or "poeira",
              "ia": manifesto.get(a["id"], {}).get("tipo") == "ia" and not a.get("capa"), "capitulo": "O livro e o autor"}
        if a.get("capa"):
            it.update({"titulo": [(livro["titulo"].upper(), "titulo", 96, (240, 214, 150)),
                                  (livro.get("autor", ""), "sub", 46, (232, 224, 208))], "texto_ini": 0.8,
                       "dur": meta["duracao"] + 0.9})
        seq.append(it)
    if ab.get("livro") and not ab.get("apresentacao"):   # formato antigo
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
        # pedido de inscrição do meio: depois do livro, prometendo a história real
        if parte["tipo"] == "livro" and pi + 1 < len(roteiro["partes"]):
            meio = ASSETS / "inscreva_meio.mp4"
            if meio.exists():
                seq.append({"tipo": "asset", "id": "inscreva_meio", "arquivo": meio, "dur": duracao_midia(meio)})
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

    # legenda e etiqueta "Recriação ilustrativa" (calculadas antes, para irem dentro de cada clipe)
    itens_leg, rotulos = [], []
    for it in seq:
        if it["tipo"] == "cena" and it.get("meta"):
            itens_leg.append({"offset": it["ini"], "palavras": pontuar(it["meta"]["palavras"], it["texto"])})
        if it["tipo"] == "cena" and it.get("ia"):
            rotulos.append((it["ini"], it["ini"] + it["dur"]))
    eventos = eventos_legenda(itens_leg, rotulos) if cfg["video"]["legenda"] else []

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
        if it["id"] != "livro" and not it["id"].startswith("parte") and not it.get("titulo"):
            it["imgs"] = variar_tomadas(it["imgs"], it["dur"], W, H)
        kw = {"imagens": it["imgs"], "dur": it["dur"], "destino": destino, "chave": it["id"],
              "ambiente": it.get("ambiente", ""), "fade_in": ant == "asset" or it["id"].startswith("parte"),
              "fade_out": prox == "asset" or (i + 1 < len(seq) and seq[i + 1]["id"].startswith("parte")),
              "indice": i, "W": W, "H": H, "fps": fps,
              "ass": escrever_ass(eventos, tmp / f"leg{i:03d}.ass", W, H, ini=it["ini"], fim=it["ini"] + it["dur"])}
        if it.get("titulo"):
            kw["texto_linhas"] = it["titulo"]
            kw["texto_ini"] = it.get("texto_ini", 0.5)
        trabalhos.append(("cena", kw))
    log(f"Renderizando {len(trabalhos)} cenas animadas ({total / 60:.1f} min)...")
    import os
    with ProcessPoolExecutor(max_workers=max(1, min(4, (os.cpu_count() or 2)))) as ex:
        list(ex.map(_render_trabalho, trabalhos))
    lista = tmp / "lista.txt"
    lista.write_text("".join(f"file '{it['clip'].name}'\n" for it in seq))

    # áudio: voz + efeitos/sons das vinhetas + trilha (que abaixa nas vinhetas)
    n = int(SR * (total + 1))
    voz = np.zeros(n, dtype=np.float32)
    efeitos = np.zeros(n, dtype=np.float32)
    env_trilha = np.ones(n, dtype=np.float32)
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
        if it.get("som") == "whoosh":
            w = sons.whoosh(1.2, True).astype(np.float32) * 0.35
            efeitos[i0:i0 + len(w)] += w[: n - i0]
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

    final_mp4 = pasta_out / "video.mp4"
    log("Juntando os clipes com a voz e a trilha...")
    rodar(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-i", str(audio),
           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
           "-movflags", "+faststart", str(final_mp4)])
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
