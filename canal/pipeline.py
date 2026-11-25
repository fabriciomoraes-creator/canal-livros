"""Produção completa de UM vídeo: roteiro -> narração -> imagens -> montagem -> cortes -> prévia."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import cortes, fontes, imagens, montagem, narracao, roteiro as rot
from .util import LIVROS, SAIDA, config, gravar_json, ler_json, log


def _fmt(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def descricao(r: dict, capitulos: list, manifesto: dict) -> str:
    livro = r["livro"]
    partes = [r.get("descricao", "").strip(), ""]
    caps, ultimo = [], -99
    for t, nome in capitulos:
        if t - ultimo >= 12:
            caps.append(f"{_fmt(t)} {nome}")
            ultimo = t
    if len(caps) >= 3:
        partes += ["⏱️ Capítulos", *caps, ""]
    partes += [f"📖 Livro: {livro['titulo']} — {livro.get('autor', '')}",
               "Este vídeo é um resumo com palavras próprias, feito para estimular a leitura da obra original.", ""]
    fontes_ = [u for p in r["partes"] for u in p.get("fontes", [])]
    if fontes_:
        partes += ["📚 Fontes da história real:", *[f"• {u}" for u in fontes_], ""]
    fotos = [m for m in manifesto.values() if m.get("tipo") == "foto"]
    fotos += [c for m in manifesto.values() for c in m.get("creditos_extras", [])]
    vistos, cred = set(), []
    for f in fotos:
        if f["arquivo"] not in vistos:
            vistos.add(f["arquivo"])
            cred.append(fontes.credito(f))
    if cred:
        partes += ["📷 Créditos das imagens reais (Wikimedia Commons, licenças livres):", *cred, ""]
    if any(m.get("tipo") == "ia" for m in manifesto.values()):
        partes += ["🎨 Cenas marcadas como \"Recriação ilustrativa\" foram geradas por inteligência artificial.", ""]
    partes += ["🎵 Trilha sonora original composta para o canal.", "",
               " ".join("#" + t.replace(" ", "") for t in (r.get("tags") or [])[:5])]
    return "\n".join(partes)


def produzir(livro: dict, tema: dict, slug_livro: str) -> dict:
    pasta_livro = LIVROS / slug_livro
    out = SAIDA / slug_livro
    out.mkdir(parents=True, exist_ok=True)
    r = ler_json(pasta_livro / "roteiro.json")
    if not r:
        log("Gerando roteiro com IA...")
        r = rot.gerar(livro, tema, slug_livro)
    biblia = ler_json(pasta_livro / "biblia.json", {}) or {}
    fotos_disp = ler_json(pasta_livro / "fotos_disponiveis.json", []) or []
    fotos_autor = ler_json(pasta_livro / "fotos_autor.json", []) or []

    narracao.narrar(r, out / "audio")
    manifesto = imagens.gerar(r, biblia, out / "img", fotos_disp, fotos_autor)
    from . import curadoria
    manifesto = curadoria.revisar(r, biblia, out / "img", manifesto)
    gravar_json(pasta_livro / "imagens.json", manifesto)
    res = montagem.montar(r, out / "audio", out / "img", manifesto, out)

    clips = []
    for n, c in enumerate(r.get("cortes", [])[: config()["cortes"]["quantidade"]], 1):
        try:
            v = cortes.gerar(r, c, n, out / "audio", out / "img", manifesto, out)
            if v:
                clips.append({"arquivo": v.name, "gancho": c.get("gancho", ""), "de": c["de"], "ate": c["ate"]})
        except Exception as e:
            log(f"Corte {n} falhou: {e}")
    # miniatura: primeira imagem de IA (ou a primeira cena)
    cand = next((k for k, m in manifesto.items() if m.get("tipo") in ("ia", "svg")), "c01")
    mini = cortes.miniatura(r["livro"]["titulo"], r.get("chamada_miniatura") or r.get("titulo", ""),
                            out / "img" / f"{cand}.jpg", out / "miniatura.jpg")
    desc = descricao(r, res["capitulos"], manifesto)
    pub = {"titulo": r.get("titulo") or r["livro"]["titulo"], "descricao": desc, "tags": r.get("tags", []),
           "cortes": clips, "duracao": res["duracao"], "gerado_em": dt.datetime.now().isoformat(timespec="minutes")}
    gravar_json(out / "publicacao.json", pub)
    gravar_json(pasta_livro / "publicacao.json", pub)
    previa = montagem.previa_leve(res["video"], out / "previa.mp4")
    log(f"PRONTO: {res['video']} ({res['duracao'] / 60:.1f} min), {len(clips)} cortes")
    return {"pasta": out, "video": res["video"], "previa": previa, "miniatura": mini, "publicacao": pub,
            "cortes": [out / c["arquivo"] for c in clips], "srt": out / "legenda.srt"}
