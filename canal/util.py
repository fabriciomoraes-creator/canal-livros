"""Funções comuns: configuração, caminhos, arquivos JSON, datas."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
LIVROS = RAIZ / "livros"
SAIDA = RAIZ / "saida"          # vídeos gerados (não vai para o git)


def config() -> dict:
    with open(RAIZ / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def agora() -> dt.datetime:
    return dt.datetime.now(ZoneInfo(config()["canal"]["fuso"]))


def slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t[:60] or "livro"


def ler_json(caminho: Path, padrao=None):
    caminho = Path(caminho)
    if not caminho.exists():
        return padrao
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def gravar_json(caminho: Path, dados) -> None:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    tmp.replace(caminho)


def segredo(nome: str, obrigatorio: bool = False) -> str | None:
    v = os.environ.get(nome, "").strip() or None
    if obrigatorio and not v:
        raise SystemExit(
            f"Falta o segredo {nome}. Cadastre em GitHub > Settings > Secrets and variables > Actions."
        )
    return v


def rodar(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    """Roda um comando e mostra o erro de forma legível se falhar."""
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"Comando falhou: {' '.join(cmd[:6])}...\n{r.stderr[-3000:]}")
    return r


def duracao_midia(caminho: Path) -> float:
    r = rodar(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(caminho)])
    return float(r.stdout.strip())


def log(msg: str) -> None:
    print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)
