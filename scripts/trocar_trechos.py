"""Troca trechos do vídeo de uma Release sem refazer a produção.

Lê correcoes/<tag>/trechos.json: "cortes" são tempos logo antes de quadros-chave (o vídeo é dividido
neles sem recompressão), "trocar" diz qual pedaço (índice) é substituído por qual arquivo da pasta.
O áudio original é mantido. Envia como video.mp4 só se a contagem de quadros bater.
"""
import json
import subprocess
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import github  # noqa: E402

tag = sys.argv[1]
pasta = Path("correcoes") / tag
cfg = json.loads((pasta / "trechos.json").read_text())
tmp = Path("tmp_troca")
tmp.mkdir(exist_ok=True)
video = github.baixar_release(tag, tmp, so={"video.mp4"})[0]


def rodar(*a):
    subprocess.run(a, check=True)


def quadros(f):
    return int(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries",
                               "stream=nb_read_packets", "-of", "csv=p=0", str(f)],
                              capture_output=True, text=True, check=True).stdout.strip())


rodar("ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-map", "0:v", "-c", "copy", "-f", "segment",
      "-segment_times", ",".join(str(t) for t in cfg["cortes"]), "-reset_timestamps", "1",
      "-segment_format_options", "video_track_timescale=15360", str(tmp / "seg_%d.mp4"))
partes = []
for i in range(len(cfg["cortes"]) + 1):
    seg = tmp / f"seg_{i}.mp4"
    novo = cfg["trocar"].get(str(i))
    if novo:
        assert quadros(seg) == quadros(pasta / novo), f"pedaço {i}: {quadros(seg)} != {quadros(pasta / novo)}"
        seg = pasta / novo
    partes.append(seg.resolve())
(tmp / "lista.txt").write_text("".join(f"file '{p}'\n" for p in partes))
rodar("ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(tmp / "lista.txt"), "-c", "copy",
      str(tmp / "v.mp4"))
saida = tmp / "video_corrigido.mp4"
rodar("ffmpeg", "-loglevel", "error", "-y", "-i", str(tmp / "v.mp4"), "-i", str(video), "-map", "0:v", "-map", "1:a",
      "-c", "copy", "-movflags", "+faststart", str(saida))
assert quadros(saida) == cfg["quadros_total"], f"quadros: {quadros(saida)}"
rodar("ffmpeg", "-v", "error", "-i", str(saida), "-t", "30", "-f", "null", "-")

# envia com outro nome, apaga o antigo e renomeia: o vídeo nunca some da Release
assert github.anexar(tag, saida), "falhou o envio"
rel = requests.get(f"{github.API}/repos/{github._repo()}/releases/tags/{tag}", headers=github._h(), timeout=60).json()
ids = {a["name"]: a["id"] for a in rel["assets"]}
requests.delete(f"{github.API}/repos/{github._repo()}/releases/assets/{ids['video.mp4']}", headers=github._h(),
                timeout=60).raise_for_status()
requests.patch(f"{github.API}/repos/{github._repo()}/releases/assets/{ids['video_corrigido.mp4']}",
               headers=github._h(), json={"name": "video.mp4"}, timeout=60).raise_for_status()
print("Vídeo corrigido na Release", tag)
