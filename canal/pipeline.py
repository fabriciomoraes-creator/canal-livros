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


def textos_shorts(r: dict) -> list[dict]:
    """Título, descrição e tags de cada Short (prontos para copiar); completa o que a IA não mandou."""
    livro = r["livro"]["titulo"]
    tag_livro = "#" + "".join(ch for ch in livro.title() if ch.isalnum())
    saida = []
    for i, s in enumerate(r.get("shorts") or [], 1):
        titulo = s.get("titulo") or f"{s.get('gancho', livro)} #shorts"
        if "#shorts" not in titulo.lower():
            titulo = f"{titulo} #shorts"
        desc = s.get("descricao") or (
            f"{s.get('gancho', '')}: um trecho de \"{livro}\".\n\n"
            "🎬 O filme completo, com o livro inteiro e a história real, está no canal Livros em Cena.\n\n"
            f"#shorts {tag_livro} #livros #resumodelivros #livrosemcena")
        tags = s.get("tags") or [*(r.get("tags") or [])[:9], "shorts"]
        saida.append({"arquivo": f"corte{i}.mp4", "titulo": titulo, "descricao": desc, "tags": tags})
    return saida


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

    if (config()["visual"].get("estilo") == "ia" and not imagens.cota_cloudflare_ok()
            and not imagens.segredo("POLLINATIONS_KEY")):
        raise RuntimeError("a cota grátis diária de imagens (Cloudflare) está esgotada agora; "
                           "o vídeo sairia cheio de cartões escuros. Tento de novo mais tarde.")
    narracao.narrar(r, out / "audio")
    manifesto = imagens.gerar(r, biblia, out / "img", fotos_disp, fotos_autor)
    from . import curadoria
    manifesto = curadoria.revisar(r, biblia, out / "img", manifesto)
    gravar_json(pasta_livro / "imagens.json", manifesto)
    res = montagem.montar(r, out / "audio", out / "img", manifesto, out)

    clips = []
    shorts = r.get("shorts") or []
    for n, c in enumerate((shorts or r.get("cortes", []))[: config()["cortes"]["quantidade"]], 1):
        try:
            v = (cortes.gerar_short(r, c, n, out / "img", manifesto, out) if shorts
                 else cortes.gerar(r, c, n, out / "audio", out / "img", manifesto, out))
            if v:
                clips.append({"arquivo": v.name, "gancho": c.get("gancho", ""), "texto": c.get("narracao", "")})
        except Exception as e:
            log(f"Corte {n} falhou: {e}")
    # capas: até 3 opções (o YouTube deixa testar as 3 em "Testar e comparar")
    minis = []
    ideias = r.get("miniaturas") or [{"texto": r.get("chamada_miniatura") or r.get("titulo", ""), "destaque": ""}]
    reserva = next((k for k, m in manifesto.items() if m.get("tipo") == "ia" and not m.get("reaproveitada")), None)
    for k, m in enumerate(ideias[:3], 1):
        base = out / "img" / f"capa{k}.jpg"
        if not base.exists():
            base = out / "img" / f"{reserva or 'c01'}.jpg"
        destino = out / ("miniatura.jpg" if k == 1 else f"miniatura_{k}.jpg")
        try:
            minis.append(cortes.miniatura_pro(base, m.get("texto", ""), m.get("destaque", ""), r["livro"]["titulo"],
                                              r["livro"].get("autor", ""), destino))
        except Exception as e:
            log(f"Capa {k} falhou: {e}")
    mini = minis[0] if minis else cortes.miniatura(r["livro"]["titulo"], r.get("titulo", ""),
                                                    out / "img" / "c01.jpg", out / "miniatura.jpg")
    desc = descricao(r, res["capitulos"], manifesto)
    pub_shorts = textos_shorts(r)
    pub = {"titulo": r.get("titulo") or r["livro"]["titulo"], "descricao": desc, "tags": r.get("tags", []),
           "shorts": pub_shorts, "comentario": r.get("comentario", ""),
           "cortes": clips, "duracao": res["duracao"], "gerado_em": dt.datetime.now().isoformat(timespec="minutes")}
    gravar_json(out / "publicacao.json", pub)
    gravar_json(pasta_livro / "publicacao.json", pub)
    previa = montagem.previa_leve(res["video"], out / "previa.mp4")
    log(f"PRONTO: {res['video']} ({res['duracao'] / 60:.1f} min), {len(clips)} cortes")
    return {"pasta": out, "video": res["video"], "previa": previa, "miniatura": mini, "miniaturas": minis or [mini],
            "publicacao": pub,
            "autoria": r.get("autoria") or {},
            "sem_imagem": sum(1 for v in manifesto.values() if isinstance(v, dict) and v.get("tipo") == "cartao"),
            "cortes": [out / c["arquivo"] for c in clips], "srt": out / "legenda.srt"}
