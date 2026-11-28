"""Reenvia o vídeo de uma produção para a Release (recomprimindo se passar de 2 GB).

Uso (no GitHub Actions): python scripts/reenviar_video.py <tag-da-release> <pasta-com-o-video>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import github  # noqa: E402

tag, pasta = sys.argv[1], Path(sys.argv[2])
videos = sorted(pasta.rglob("video.mp4"))
if not videos:
    sys.exit(f"Nenhum video.mp4 em {pasta}")
v = github.caber(videos[0])
sys.exit(0 if github.anexar(tag, v) else 1)
