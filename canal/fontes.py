"""Pesquisa da história real na Wikipédia e fotos livres no Wikimedia Commons.

Só usamos arquivos com licença livre (domínio público, CC0, CC BY, CC BY-SA)
e guardamos autor + licença + link para os créditos da descrição.
Nunca usamos fotos de sites de notícia.
"""
from __future__ import annotations

import html
import re
import time
from pathlib import Path

import requests

from .util import log

UA = {"User-Agent": "CanalLivrosBot/1.0 (video educativo; creditos na descricao)"}
LICENCAS_OK = re.compile(r"(public domain|^pd|cc0|cc[- ]by(?![- ]?nc)(?![- ]?nd)|cc-by-sa|cc by-sa|cc by \d|attribution)", re.I)
LICENCAS_RUINS = re.compile(r"(non-free|fair use|nc|nd\b|all rights)", re.I)
API_COMMONS = "https://commons.wikimedia.org/w/api.php"


def _get(url: str, params: dict, tentativas: int = 4) -> dict:
    for i in range(tentativas):
        try:
            r = requests.get(url, params={**params, "format": "json", "formatversion": 2},
                             headers=UA, timeout=60)
            if r.status_code == 429:
                time.sleep(5 * (i + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            log(f"Wikimedia: {e}")
            time.sleep(3)
    return {}


def artigo(titulo: str, idioma: str = "en") -> dict:
    """Texto de um artigo da Wikipédia (fonte para o roteiro da história real)."""
    d = _get(f"https://{idioma}.wikipedia.org/w/api.php",
             {"action": "query", "prop": "extracts|info", "explaintext": 1, "titles": titulo,
              "redirects": 1, "inprop": "url"})
    pags = d.get("query", {}).get("pages", [])
    if not pags or "missing" in pags[0]:
        return {}
    p = pags[0]
    return {"titulo": p["title"], "url": p.get("fullurl"), "texto": p.get("extract", "")[:60000],
            "idioma": idioma}


def _info_arquivos(titulos: list[str], api: str) -> list[dict]:
    out = []
    for i in range(0, len(titulos), 40):
        d = _get(api, {"action": "query", "prop": "imageinfo", "titles": "|".join(titulos[i:i + 40]),
                       "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 1920})
        for p in d.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [None])[0]
            if not ii or ii.get("mime") not in ("image/jpeg", "image/png", "image/tiff"):
                continue
            meta = ii.get("extmetadata", {})
            lic = re.sub("<[^>]+>", "", meta.get("LicenseShortName", {}).get("value", ""))
            if not LICENCAS_OK.search(lic) or LICENCAS_RUINS.search(lic.replace("-sa", "")):
                continue
            if ii.get("width", 0) < 700:
                continue
            autor = re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "desconhecido")).strip()
            autor = re.sub(r"^(.+?)\1+$", r"\1", autor)   # "Unknown authorUnknown author" -> "Unknown author"
            desc = re.sub("<[^>]+>", "", meta.get("ImageDescription", {}).get("value", "")).strip()
            out.append({"arquivo": p["title"], "url": html.unescape(ii.get("thumburl") or ii["url"]),
                        "pagina": ii.get("descriptionurl"), "licenca": lic, "autor": autor[:120],
                        "descricao": desc[:400], "largura": ii["width"], "altura": ii["height"]})
    return out


def fotos_do_artigo(titulo: str, idioma: str = "en") -> list[dict]:
    api = f"https://{idioma}.wikipedia.org/w/api.php"
    d = _get(api, {"action": "query", "prop": "images", "titles": titulo, "imlimit": 200, "redirects": 1})
    pags = d.get("query", {}).get("pages", [])
    nomes = [im["title"] for p in pags for im in p.get("images", [])
             if not re.search(r"(icon|logo|flag|symbol|\.svg|commons-logo|edit-clear|question_book)", im["title"], re.I)]
    return _info_arquivos(nomes, api)


def buscar_commons(termo: str, limite: int = 15) -> list[dict]:
    d = _get(API_COMMONS, {"action": "query", "list": "search", "srsearch": f"{termo} filetype:bitmap",
                           "srnamespace": 6, "srlimit": limite})
    nomes = [x["title"] for x in d.get("query", {}).get("search", [])]
    if not nomes:
        return []
    return _info_arquivos(nomes, API_COMMONS)


def arquivos_exatos(nomes: list[str]) -> list[dict]:
    nomes = [n if n.startswith("File:") else f"File:{n}" for n in nomes]
    return _info_arquivos(nomes, "https://en.wikipedia.org/w/api.php")


def baixar(foto: dict, destino: Path) -> Path | None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    for i in range(4):
        try:
            r = requests.get(foto["url"], headers=UA, timeout=120)
            if r.status_code == 429:
                time.sleep(5 * (i + 1))
                continue
            r.raise_for_status()
            destino.write_bytes(r.content)
            return destino
        except requests.RequestException as e:
            log(f"Falha ao baixar {foto['arquivo']}: {e}")
            time.sleep(3)
    return None


def pontuar(foto: dict, termos: str) -> int:
    alvo = (foto["arquivo"] + " " + foto["descricao"]).lower()
    return sum(1 for t in re.findall(r"\w{3,}", termos.lower()) if t in alvo)


def credito(foto: dict) -> str:
    nome = foto["arquivo"].replace("File:", "")
    return f"• {nome} — {foto['autor']} — {foto['licenca']} — {foto['pagina']}"


def buscar_artigo(termo: str, idioma: str = "en") -> dict:
    """Procura o artigo mais provável da Wikipédia para um termo (ex.: título do livro + autor)."""
    d = _get(f"https://{idioma}.wikipedia.org/w/api.php",
             {"action": "query", "list": "search", "srsearch": termo, "srlimit": 3})
    res = d.get("query", {}).get("search", [])
    return artigo(res[0]["title"], idioma) if res else {}


def _equivalente(titulo: str, de: str, para: str) -> str:
    d = _get(f"https://{de}.wikipedia.org/w/api.php",
             {"action": "query", "prop": "langlinks", "titles": titulo, "lllang": para, "redirects": 1})
    pags = d.get("query", {}).get("pages", [])
    ll = (pags[0].get("langlinks") if pags else None) or []
    return ll[0].get("title", "") if ll else ""


def fontes_do_livro(titulo: str, autor: str) -> dict:
    """Textos da Wikipédia sobre o livro e o autor (pt e en), para a apresentação não inventar fatos."""
    out = {"textos": [], "urls": [], "fotos_autor": []}

    def add(a):
        if a and a.get("url") not in out["urls"] and len(a.get("texto", "")) > 800:
            out["textos"].append(f"[{a['titulo']} — Wikipédia {a['idioma']}]\n{a['texto'][:12000]}")
            out["urls"].append(a["url"])
            return True
        return False

    livro_pt = {}
    sobrenome = autor.split()[-1].lower() if autor else ""
    for consulta in (f'intitle:"{titulo}"', f"{titulo} {autor}"):
        d = _get("https://pt.wikipedia.org/w/api.php", {"action": "query", "list": "search", "srsearch": consulta, "srlimit": 5})
        for res in d.get("query", {}).get("search", []):
            if res["title"].lower() == autor.lower():
                continue
            a = artigo(res["title"], "pt")
            if a and (not sobrenome or sobrenome in a.get("texto", "").lower()[:4000]):
                livro_pt = a
                break
        if livro_pt:
            break
    add(livro_pt)
    en = _equivalente(livro_pt["titulo"], "pt", "en") if livro_pt else ""
    add(artigo(en, "en") if en else buscar_artigo(f"{titulo} {autor} book", "en"))
    if autor:
        autor_pt = buscar_artigo(autor, "pt")
        add(autor_pt)
        autor_en_t = _equivalente(autor_pt["titulo"], "pt", "en") if autor_pt else ""
        autor_en = artigo(autor_en_t, "en") if autor_en_t else buscar_artigo(autor, "en")
        add(autor_en)
        if autor_en:
            out["fotos_autor"] = fotos_do_artigo(autor_en["titulo"])[:4]
    return out
