"""Reenvia o vídeo de uma produção para a Release (recomprimindo se passar de 2 GB).
Se a Release não existir, cria com todos os arquivos guardados (vídeo, cortes, capas, legenda).

Uso (no GitHub Actions): python scripts/reenviar_video.py <tag-da-release> <pasta-com-os-arquivos>
"""
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import github  # noqa: E402

tag, pasta = sys.argv[1], Path(sys.argv[2])
videos = sorted(pasta.rglob("video.mp4"))
if not videos:
    sys.exit(f"Nenhum video.mp4 em {pasta}")
v = github.caber(videos[0])
existe = requests.get(f"{github.API}/repos/{github._repo()}/releases/tags/{tag}", headers=github._h(), timeout=60).ok
if existe:
    sys.exit(0 if github.anexar(tag, v) else 1)
pub = {}
for p in pasta.rglob("publicacao.json"):
    pub = json.loads(p.read_text(encoding="utf-8"))
arquivos = [v] + sorted(pasta.rglob("miniatura*.jpg")) + sorted(pasta.rglob("corte*.mp4")) + sorted(pasta.rglob("legenda.srt"))
url = github.publicar_release(tag, f"{tag.removeprefix('video-')} — {pub.get('titulo', '')}", pub.get("descricao", ""), arquivos)
print(url)
sys.exit(0 if url else 1)
