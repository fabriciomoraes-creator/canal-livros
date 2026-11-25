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


def publicar_release(tag: str, nome: str, texto: str, arquivos: list[Path]) -> str | None:
    if not disponivel():
        log("(fora do GitHub Actions: release não criada)")
        return None
    r = requests.get(f"{API}/repos/{_repo()}/releases/tags/{tag}", headers=_h(), timeout=60)
    if r.ok:
        requests.delete(f"{API}/repos/{_repo()}/releases/{r.json()['id']}", headers=_h(), timeout=60)
        requests.delete(f"{API}/repos/{_repo()}/git/refs/tags/{tag}", headers=_h(), timeout=60)
    r = requests.post(f"{API}/repos/{_repo()}/releases", headers=_h(), timeout=60,
                      json={"tag_name": tag, "name": nome, "body": texto[:20000], "prerelease": True,
                            "target_commitish": os.environ.get("GITHUB_SHA", "main")})
    if not r.ok:
        log(f"Não consegui criar a Release ({r.status_code}): {r.text[:300]}\n"
            "Confira em Settings > Actions > General > Workflow permissions: 'Read and write permissions'. "
            "O vídeo continua disponível como 'artifact' da execução no GitHub Actions.")
        return None
    rel = r.json()
    for a in arquivos:
        if not a or not Path(a).exists():
            continue
        tipo = mimetypes.guess_type(a.name)[0] or "application/octet-stream"
        with open(a, "rb") as f:
            up = requests.post(f"https://uploads.github.com/repos/{_repo()}/releases/{rel['id']}/assets",
                               params={"name": a.name}, headers={**_h(), "Content-Type": tipo}, data=f, timeout=1800)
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
