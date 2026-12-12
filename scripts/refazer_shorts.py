"""Refaz só os 3 Shorts de um vídeo já produzido, com as imagens casadas com a fala.

As imagens das cenas não ficam guardadas; por isso tiramos um quadro do próprio vídeo da Release
no momento em que cada cena aparece (achado pela legenda), cortando a faixa de baixo das legendas.
Uso: python scripts/refazer_shorts.py <tag> <slug>   (ex.: video-2026-12-11 o-principe)
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import cortes, github  # noqa: E402


def norm(t: str) -> list[str]:
    return re.findall(r"[a-zà-úç0-9]+", t.lower())


def palavras_srt(srt: str) -> list[tuple[str, float]]:
    """Cada palavra da legenda com o instante (aproximado) em que é dita."""
    seq = []
    for bloco in re.split(r"\n\s*\n", srt.strip()):
        linhas = bloco.strip().splitlines()
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+) --> (\d+):(\d+):(\d+)[,.](\d+)", bloco)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        ws = norm(" ".join(linhas[2:]))
        for i, w in enumerate(ws):
            seq.append((w, a + (b - a) * i / max(1, len(ws))))
    return seq


def inicio_das_cenas(roteiro: dict, seq: list[tuple[str, float]]) -> dict[str, tuple[float, float]]:
    """id da cena -> (início, fim) no vídeo, casando as primeiras palavras da narração com a legenda."""
    ws = [w for w, _ in seq]
    pos, achadas = 0, []
    for parte in roteiro.get("partes", []):
        for c in parte.get("cenas", []):
            alvo = norm(c.get("narracao", ""))[:8]
            if len(alvo) < 3:
                continue
            melhor, nota_m = None, 0
            for p in range(pos, min(len(ws) - len(alvo), pos + 3000)):
                nota = sum(1 for k, w in enumerate(alvo) if ws[p + k] == w)
                if nota > nota_m:
                    melhor, nota_m = p, nota
                    if nota == len(alvo):
                        break
            if melhor is not None and nota_m >= max(3, len(alvo) * 0.6):
                achadas.append((c["id"], seq[melhor][1], len(norm(c.get("narracao", "")))))
                pos = melhor + 1
            else:
                print(f"cena {c['id']}: não achei na legenda")
    saida = {}
    for i, (cid, t, n) in enumerate(achadas):
        fim = achadas[i + 1][1] if i + 1 < len(achadas) else t + n * 0.45
        saida[cid] = (t, min(fim, t + n * 0.5 + 2))
    return saida


def quadro(video: Path, t: float, destino: Path):
    # corta os 20% de baixo (onde ficam as legendas); o canto de cima (capítulo) sai no corte vertical
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                    "-vf", "crop=iw:ih*0.80:0:0", "-q:v", "2", str(destino)], check=True)


def main(tag: str, slug: str):
    roteiro = json.loads(Path(f"livros/{slug}/roteiro.json").read_text())
    manifesto_orig = json.loads(Path(f"livros/{slug}/imagens.json").read_text())
    out = Path("tmp_shorts")
    img = out / "img"
    img.mkdir(parents=True, exist_ok=True)
    arqs = github.baixar_release(tag, out, so={"video.mp4", "legenda.srt"})
    video = next(a for a in arqs if a.name == "video.mp4")
    srt = next(a for a in arqs if a.name == "legenda.srt").read_text(encoding="utf-8")
    tempos = inicio_das_cenas(roteiro, palavras_srt(srt))
    print(f"{len(tempos)} cenas localizadas no vídeo")
    manifesto = {}
    for cid, (a, b) in tempos.items():
        if manifesto_orig.get(cid, {}).get("tipo") not in ("ia", "foto"):
            continue
        dur = b - a
        quadro(video, a + min(1.2, dur * 0.2), img / f"{cid}.jpg")
        extras = []
        if dur > 7:
            quadro(video, a + dur * 0.65, img / f"{cid}_b.jpg")
            extras = [f"{cid}_b.jpg"]
        manifesto[cid] = {**manifesto_orig[cid], "extras": extras}
    feitos = []
    for n, s in enumerate((roteiro.get("shorts") or [])[:3], 1):
        v = cortes.gerar_short(roteiro, s, n, img, manifesto, out)
        if v:
            feitos.append(v)
    assert len(feitos) == 3, f"só saíram {len(feitos)} Shorts"
    for v in feitos:
        assert github.anexar(tag, v), f"falhou o envio de {v.name}"
    print("Shorts trocados:", ", ".join(v.name for v in feitos))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
