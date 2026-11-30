"""Guarda os vídeos prontos como "Release" do próprio repositório (grátis e sem ocupar o git).

Você pode assistir/baixar pelo celular em: GitHub > seu repositório > Releases.
"""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path

import requests

from .util import log

API = "https://api.github.com"


def _h():
    return {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}


def _repo():
    return os.environ["GITHUB_REPOSITORY"]


def disponivel() -> bool:
    return bool(os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY"))


LIMITE = 1_150_000_000     # o GitHub aceita até 2 GB, mas arquivo menor baixa no celular sem corromper


def caber(video: Path) -> Path:
    """Se o vídeo passar de ~1,1 GB, recomprime (mesma resolução e duração, áudio intacto).
    Arquivos gigantes chegaram corrompidos no download pelo celular (trechos sumiram)."""
    import subprocess
    video = Path(video)
    if video.suffix.lower() != ".mp4" or video.stat().st_size <= LIMITE:
        return video
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(video)], capture_output=True, text=True).stdout.strip() or 0)
    if dur <= 0:
        return video
    kbps = max(2500, int((LIMITE * 0.95 * 8 / dur - 200_000) / 1000))
    destino = video.with_name(video.stem + "_comprimido.mp4")
    log(f"Vídeo com {video.stat().st_size / 1e9:.2f} GB: recomprimindo a {kbps} kbps para baixar com segurança...")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-c:v", "libx264", "-preset", "veryfast",
                    "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.4)}k", "-bufsize", f"{kbps * 2}k",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(destino)], check=True)
    destino.replace(video)
    log(f"Pronto: {video.stat().st_size / 1e9:.2f} GB")
    return video


def anexar(tag: str, arquivo: Path) -> bool:
    """Põe (ou substitui) um arquivo numa Release que já existe."""
    r = requests.get(f"{API}/repos/{_repo()}/releases/tags/{tag}", headers=_h(), timeout=60)
    r.raise_for_status()
    rel = r.json()
    for a in rel.get("assets", []):
        if a["name"] == arquivo.name:
            requests.delete(f"{API}/repos/{_repo()}/releases/assets/{a['id']}", headers=_h(), timeout=60)
    tipo = mimetypes.guess_type(arquivo.name)[0] or "application/octet-stream"
    with open(arquivo, "rb") as f:
        up = requests.post(f"https://uploads.github.com/repos/{_repo()}/releases/{rel['id']}/assets",
                           params={"name": arquivo.name}, headers={**_h(), "Content-Type": tipo}, data=f, timeout=3600)
    log(f"Release: {arquivo.name} {'ok' if up.ok else up.text[:200]}")
    return up.ok


def publicar_release(tag: str, nome: str, texto: str, arquivos: list[Path]) -> str | None:
    if not disponivel():
        log("(fora do GitHub Actions: release não criada)")
        return None
    r = requests.get(f"{API}/repos/{_repo()}/releases/tags/{tag}", headers=_h(), timeout=60)
    if r.ok:
        requests.delete(f"{API}/repos/{_repo()}/releases/{r.json()['id']}", headers=_h(), timeout=60)
    # a etiqueta (tag) pode sobrar de uma versão anterior mesmo sem a Release: apaga sempre
    requests.delete(f"{API}/repos/{_repo()}/git/refs/tags/{tag}", headers=_h(), timeout=60)
    for _ in range(2):
        r = requests.post(f"{API}/repos/{_repo()}/releases", headers=_h(), timeout=60,
                          json={"tag_name": tag, "name": nome, "body": texto[:20000], "prerelease": True,
                                "target_commitish": "main"})
        if r.ok:
            break
        log(f"Release: nova tentativa ({r.status_code}: {r.text[:200]})")
        __import__("time").sleep(5)
    if not r.ok:
        log(f"Não consegui criar a Release ({r.status_code}): {r.text[:300]}\n"
            "Confira em Settings > Actions > General > Workflow permissions: 'Read and write permissions'. "
            "O vídeo continua disponível como 'artifact' da execução no GitHub Actions.")
        return None
    rel = r.json()
    for a in arquivos:
        if not a or not Path(a).exists():
            continue
        a = caber(Path(a))
        tipo = mimetypes.guess_type(a.name)[0] or "application/octet-stream"
        with open(a, "rb") as f:
            up = requests.post(f"https://uploads.github.com/repos/{_repo()}/releases/{rel['id']}/assets",
                               params={"name": a.name}, headers={**_h(), "Content-Type": tipo}, data=f, timeout=3600)
        log(f"Release: {a.name} {'ok' if up.ok else up.text[:200]}")
    return rel["html_url"]


def baixar_artifact(nome: str, pasta: Path) -> list[Path]:
    """Reserva: baixa o vídeo guardado como artifact da execução do GitHub Actions."""
    import io
    import zipfile
    r = requests.get(f"{API}/repos/{_repo()}/actions/artifacts", params={"name": nome, "per_page": 5},
                     headers=_h(), timeout=60)
    r.raise_for_status()
    arts = [a for a in r.json().get("artifacts", []) if not a.get("expired")]
    if not arts:
        raise RuntimeError(f"Não achei o vídeo ({nome}) nem em Releases nem em artifacts.")
    z = requests.get(arts[0]["archive_download_url"], headers=_h(), timeout=1800)
    z.raise_for_status()
    pasta.mkdir(parents=True, exist_ok=True)
    saida = []
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            destino = pasta / Path(info.filename).name
            destino.write_bytes(zf.read(info))
            saida.append(destino)
    return saida


def baixar_release(tag: str, pasta: Path, so: set[str] | None = None) -> list[Path]:
    r = requests.get(f"{API}/repos/{_repo()}/releases/tags/{tag}", headers=_h(), timeout=60)
    if not r.ok:
        log(f"Release {tag} não encontrada; usando o artifact.")
        return baixar_artifact(tag, pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    saida = []
    for a in r.json()["assets"]:
        if so and a["name"] not in so:
            continue
        destino = pasta / a["name"]
        with requests.get(a["url"], headers={**_h(), "Accept": "application/octet-stream"}, stream=True,
                          timeout=1800) as d:
            d.raise_for_status()
            with open(destino, "wb") as f:
                for bloco in d.iter_content(1 << 20):
                    f.write(bloco)
        saida.append(destino)
    return saida
