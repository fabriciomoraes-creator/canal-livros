"""Ponto de entrada usado pelo GitHub Actions.

  python -m canal.painel tick        -> lê o Telegram, propõe livros, escolhe vencidos, decide o que fazer
  python -m canal.painel produzir ID -> produz o vídeo da produção ID e manda para aprovação
  python -m canal.painel publicar ID -> envia ao YouTube (só se aprovado)
  python -m canal.painel teste SLUG  -> produz um vídeo a partir de livros/SLUG/roteiro.json (sem agenda)
  python -m canal.painel autorizar   -> liga o YouTube (uma vez só)
"""
from __future__ import annotations

import datetime as dt
import os
import re
import sys

from . import agenda, github, pipeline, shopee, telegram
from .util import DADOS, LIVROS, SAIDA, agora, config, gravar_json, ler_json, log, slug

AJUDA = """🤖 <b>Comandos</b>
/livro Nome do livro — coloca na fila (tem prioridade)
/fila — mostra a fila
/status — próximos vídeos
/opcoes — manda já as opções do próximo vídeo
/escolher 2 — escolhe a opção 2 do próximo vídeo
/aprovar — aprova o vídeo que está esperando
/refazer — refaz o vídeo que está esperando
/agora — produz agora o vídeo já escolhido
/testar Nome do livro — faz um vídeo completo de teste (não publica)
/relatorio — números do canal agora (sai sozinho toda segunda)
/link https://s.shopee.com.br/... — usa este link de afiliado no vídeo esperando aprovação (ou no último publicado)
Os botões das mensagens fazem o mesmo."""


def _saida(nome: str, valor: str) -> None:
    arq = os.environ.get("GITHUB_OUTPUT")
    if arq:
        with open(arq, "a") as f:
            f.write(f"{nome}={valor}\n")
    log(f"saída {nome}={valor}")


def _pendente(status: str):
    ps = [p for p in agenda.producoes() if p["status"] == status]
    return sorted(ps, key=lambda p: p["data_video"])[0] if ps else None


def tratar_comandos() -> set[str]:
    forcar = set()
    for ev in telegram.ler_novidades():
        d = ev["dado"]
        log(f"Telegram: {d}")
        if ev["tipo"] == "botao":
            acao, pid, *resto = d.split(":")
            if acao == "esc":
                telegram.enviar(agenda.escolher(pid, int(resto[0])))
            elif acao == "apr" and pid.startswith("teste-") and not any(x["id"] == pid for x in agenda.producoes()):
                telegram.enviar("👍 Anotado! Era só um teste, então nada vai para o YouTube.")
            elif acao == "apr":
                agenda.marcar(pid, status="aprovado")
                telegram.enviar("✅ Aprovado! Vou agendar no YouTube na próxima rodada.")
            elif acao == "ref":
                _refazer(pid)
            elif acao == "des":
                agenda.marcar(pid, status="descartado")
                telegram.enviar("🗑 Vídeo descartado. Ele não será publicado.")
            continue
        cmd, _, arg = d.partition(" ")
        cmd = cmd.lower().split("@")[0]
        if cmd == "/livro":
            telegram.enviar(agenda.adicionar_fila(arg))
        elif cmd == "/fila":
            f = agenda.fila()
            telegram.enviar("📋 <b>Fila</b>\n" + ("\n".join(f"{i}. {x['titulo']}" for i, x in enumerate(f, 1))
                                                 or "(vazia)"))
        elif cmd == "/status":
            linhas = [f"• {p['data_video']}: {p['status']} — "
                      f"{p['opcoes'][p['escolhido']]['titulo'] if p.get('escolhido') is not None else 'a escolher'}"
                      for p in agenda.producoes()[-8:]]
            telegram.enviar("📅 <b>Agenda</b>\n" + ("\n".join(linhas) or "(nada ainda)"))
        elif cmd == "/opcoes":
            _opcoes_ja()
        elif cmd == "/escolher" and arg.strip().isdigit():
            p = _pendente("opcoes_enviadas")
            telegram.enviar(agenda.escolher(p["id"], int(arg) - 1) if p else "Nenhuma escolha pendente.")
        elif cmd == "/aprovar":
            p = _pendente("aguardando_aprovacao")
            if p:
                agenda.marcar(p["id"], status="aprovado")
                telegram.enviar("✅ Aprovado! Vou agendar no YouTube na próxima rodada.")
            else:
                telegram.enviar("Nenhum vídeo esperando aprovação.")
        elif cmd == "/refazer":
            p = _pendente("aguardando_aprovacao")
            _refazer(p["id"]) if p else telegram.enviar("Nenhum vídeo esperando aprovação.")
        elif cmd == "/testar":
            if not arg.strip():
                telegram.enviar("Use assim: /testar Nome do livro")
                continue
            pid = "teste-" + agora().strftime("%m%d%H%M")
            grade = config()["grade"]
            tema = grade.get(agora().weekday()) or next(iter(grade.values()))
            ps = agenda.producoes()
            ps.append({"id": pid, "data_video": agora().date().isoformat(), "tema": tema["tema"], "publico": tema["publico"],
                       "opcoes": [{"titulo": arg.strip(), "autor": "", "por_que": "teste", "da_fila": False}],
                       "escolhido": 0, "slug": f"{slug(arg.strip())}-{pid}", "limite": agora().isoformat(), "status": "escolhido",
                       "teste": True})
            agenda.salvar_producoes(ps)
            forcar.add(pid)
            telegram.enviar(f"🎬 Fazendo um vídeo de teste de <b>{arg.strip()}</b>. Leva uns 30 a 60 minutos; "
                            "te mando a prévia aqui. Não vai para o YouTube.")
        elif cmd == "/link":
            _link_manual(arg.strip())
        elif cmd == "/relatorio":
            relatorio(forcado=True)
        elif cmd == "/agora":
            ps = sorted([x for x in agenda.producoes() if agenda.livre_para_produzir(x)], key=lambda x: x["data_video"])
            p = ps[0] if ps else None
            if p:
                forcar.add(p["id"])
                telegram.enviar(f"🎬 Começando a produção de {p['data_video']} agora.")
            else:
                telegram.enviar("Nenhum vídeo escolhido esperando produção.")
        else:
            telegram.enviar(AJUDA)
    return forcar


def _refazer(pid: str) -> None:
    p = next((x for x in agenda.producoes() if x["id"] == pid), None)
    if not p:
        telegram.enviar("Esse era um vídeo de teste: para refazer, me diga o que mudar.")
        return
    from .util import LIVROS
    for nome in ("roteiro.json", "imagens.json", "dossie.json", "biblia.json", "secoes.json"):
        (LIVROS / p["slug"] / nome).unlink(missing_ok=True)
    agenda.marcar(pid, status="escolhido")
    telegram.enviar("🔁 Certo, vou refazer do zero (roteiro novo) na próxima madrugada. Para já, mande /agora.")


def _opcoes_ja() -> None:
    """Propõe já as opções do próximo dia de vídeo sem produção."""
    ids = {p["id"] for p in agenda.producoes()}
    for d in agenda.proximas_datas(7):
        if d.isoformat() not in ids and d > agora().date():
            grade = config()["grade"]
            tema = grade.get(d.weekday()) or grade.get(str(d.weekday()))
            p = {"id": d.isoformat(), "data_video": d.isoformat(), "tema": tema["tema"], "publico": tema["publico"],
                 "opcoes": agenda.gerar_opcoes(tema, agenda.fila()), "escolhido": None,
                 "limite": (agora() + dt.timedelta(hours=6)).isoformat(), "status": "opcoes_enviadas"}
            ps = agenda.producoes()
            ps.append(p)
            agenda.salvar_producoes(ps)
            agenda.enviar_opcoes(p)
            return
    telegram.enviar("Os próximos vídeos já têm opções.")


def tick() -> None:
    forcar = tratar_comandos()
    for etapa in (agenda.propor_se_preciso, agenda.escolher_vencidos, relatorio, afiliado_publicados):
        try:   # um erro aqui (ex.: IA fora) não pode travar o resto do robô
            etapa()
        except Exception as e:
            log(f"{etapa.__name__} falhou: {e}")
    # 05h-09h: a cota do Gemini (08h UTC) e a das imagens (00h UTC) já renovaram e dá tempo antes das 12h
    madrugada = 5 <= agora().hour < 9 or os.environ.get("FORCAR_PRODUCAO") == "1"
    # fora da janela da manhã, só produz o que foi segurado de propósito até um horário (produzir_apos)
    # o GitHub às vezes pula o horário das 05h25: depois das 5h, qualquer rodada produz o vídeo de hoje
    # (ou um atrasado) que ainda não foi feito, em vez de esperar o dia seguinte
    hoje = agora().date()
    atrasado = lambda p: (dt.date.fromisoformat(p["data_video"]) < hoje
                          or (dt.date.fromisoformat(p["data_video"]) == hoje and agora().hour >= 5))
    produzir = [p["id"] for p in agenda.a_produzir() if madrugada or p.get("produzir_apos") or atrasado(p)]
    produzir = sorted(set(produzir) | forcar)
    if os.environ.get("PRODUZIR_ID"):
        produzir = [os.environ["PRODUZIR_ID"]]
    if produzir:
        # marca já aqui (o tick grava o estado antes da produção começar): assim um clique no Telegram
        # durante a produção não dispara uma segunda produção do mesmo vídeo
        p = next((x for x in agenda.producoes() if x["id"] == produzir[0]), None)
        if p and p.get("status") == "produzindo" and not agenda.livre_para_produzir(p):
            produzir = []
        else:
            agenda.marcar(produzir[0], status="produzindo", inicio=agora().isoformat(), falhou=False)
    _saida("produzir", produzir[0] if produzir else "")
    _saida("roteirizar", "" if produzir else (a_roteirizar() or ""))
    aprovados = [p["id"] for p in agenda.producoes() if p["status"] == "aprovado"]
    _saida("publicar", aprovados[0] if aprovados else "")


FRASE_LINK = ("E se você quiser ter este livro na estante e ler cada página com calma, "
              "deixei o link aqui na descrição.")


def _frase_do_link(slug_livro: str) -> None:
    """Fecha a parte do livro com o convite para o link da descrição (uma vez só)."""
    arq = LIVROS / slug_livro / "roteiro.json"
    r = ler_json(arq, {}) or {}
    cenas = ((r.get("partes") or [{}])[0]).get("cenas") or []
    if cenas and FRASE_LINK not in cenas[-1].get("narracao", ""):
        cenas[-1]["narracao"] = cenas[-1].get("narracao", "").rstrip() + " " + FRASE_LINK
        gravar_json(arq, r)
        log("Frase do link da Shopee incluída no fim da parte do livro")


def _comentario(pub: dict, p: dict) -> str:
    loja = (p.get("shopee") or {}).get("link")
    return pub["comentario"] + (f"\n\n📚 Quer o livro? Está aqui: {loja}" if loja else "")


def _livro_de(p: dict) -> tuple[str, str]:
    r = ler_json(LIVROS / (p.get("slug") or "-") / "roteiro.json", {}) or {}
    lv = r.get("livro") or {}
    op = (p.get("opcoes") or [{}])[p.get("escolhido") or 0]
    return lv.get("titulo") or op.get("titulo", ""), lv.get("autor") or op.get("autor", "")


def _link_shopee(p: dict) -> str:
    """Link de afiliado do livro: o que já foi achado/mandado, ou busca agora."""
    if p.get("shopee") is None and shopee.ativo():
        achado = shopee.livro(*_livro_de(p)) or {}
        agenda.marcar(p["id"], shopee=achado)
        p["shopee"] = achado
    return (p.get("shopee") or {}).get("link", "")


def _aviso_shopee(pid: str) -> str:
    p = next((x for x in agenda.producoes() if x["id"] == pid), None)
    if not p or not shopee.ativo():
        return ""
    if not _link_shopee(p):
        return ("🛒 Não achei um anúncio confiável do livro na Shopee. Se quiser, gere o link no app de "
                "afiliados e mande aqui: /link endereço\n\n")
    s = p["shopee"]
    return (f"🛒 Link da Shopee que vai na descrição: <b>{s.get('nome', '')[:90]}</b> — R$ {s.get('preco')} "
            f"({s.get('vendas')} vendidos, nota {s.get('nota')})\n{s['link']}\n"
            "Se não for o livro certo, mande outro com /link endereço\n\n")


def _link_manual(url: str) -> None:
    if not re.match(r"https?://\S*shope", url):
        telegram.enviar("Mande assim: /link https://s.shopee.com.br/... (o link gerado no app de afiliados)")
        return
    ps = agenda.producoes()
    p = (next((x for x in ps if x["status"] in ("aguardando_aprovacao", "aprovado")), None)
         or next((x for x in reversed(ps) if x.get("youtube")), None))
    if not p:
        telegram.enviar("Não achei vídeo para pôr o link.")
        return
    agenda.marcar(p["id"], shopee={"link": url, "manual": True}, link_na_descricao=False)
    titulo = _livro_de(p)[0]
    if p.get("youtube"):
        afiliado_publicados()
        telegram.enviar(f"🛒 Link trocado na descrição do vídeo de <b>{titulo}</b> no YouTube.")
    else:
        telegram.enviar(f"🛒 Anotado! Esse link vai na descrição de <b>{titulo}</b> quando for publicado.")


def afiliado_publicados(limite: int = 3) -> None:
    """Põe (ou troca) o link da Shopee na descrição dos vídeos já publicados, poucos por rodada."""
    if not shopee.ativo() and not any((x.get("shopee") or {}).get("manual") for x in agenda.producoes()):
        return
    from . import youtube
    feitos = 0
    for p in agenda.producoes():
        if feitos >= limite or not p.get("youtube") or p.get("teste") or p.get("link_na_descricao"):
            continue
        loja = _link_shopee(p)
        if not loja:
            if shopee.ativo():
                agenda.marcar(p["id"], link_na_descricao=True)    # sem anúncio confiável: não tenta toda hora
            continue
        def mudar(d: str) -> str:
            d = re.sub(r"\n*📚 Compre o livro na Shopee:.*\n\(link de afiliado[^\n]*\)", "", d)
            return shopee.com_link(d, loja)
        try:
            youtube.trocar_descricao(p["youtube"], mudar)
        except RuntimeError:
            return       # autorização vencida: o aviso já foi para o Telegram
        agenda.marcar(p["id"], link_na_descricao=True)
        feitos += 1


def relatorio(forcado: bool = False) -> None:
    """Toda segunda (ou com /relatorio): números do canal e de cada vídeo, com o que mudou na semana.
    De quebra, põe nas playlists de tema os vídeos publicados que ainda não estão em nenhuma."""
    from . import youtube
    arq = DADOS / "relatorio.json"
    antes = ler_json(arq, {}) or {}
    hoje = agora().date()
    if not forcado and (hoje.weekday() != 0 or agora().hour < 7 or antes.get("data") == hoje.isoformat()):
        return
    if not config()["youtube"].get("auditoria_aprovada"):
        return
    ps = [p for p in agenda.producoes() if p.get("youtube") and not p.get("teste")]
    for p in ps:
        try:
            youtube.colocar_na_playlist(p.get("tema") or "Livros", p["youtube"])
        except Exception as e:
            log(f"Playlist falhou para {p['id']}: {e}")
    ids = [p["youtube"] for p in ps] + [s for p in ps for s in (p.get("shorts") or p.get("shorts_ids") or [])]
    try:
        canal, vids = youtube.numeros(ids)
    except RuntimeError:
        return       # autorização vencida: o aviso já foi para o Telegram
    v_ant = antes.get("videos", {})
    dif = lambda vid: vids[vid]["views"] - v_ant.get(vid, 0)
    insc, insc_ant = int(canal.get("subscriberCount", 0)), antes.get("inscritos")
    views, views_ant = int(canal.get("viewCount", 0)), antes.get("views")
    mais = lambda a, b: f" (+{a - b} na semana)" if b is not None else ""
    longos = [p["youtube"] for p in ps if p["youtube"] in vids and vids[p["youtube"]]["publico"]]
    shorts = [s for s in ids[len(ps):] if s in vids and vids[s]["publico"]]
    linhas = [f"📊 <b>Relatório do canal</b> — {hoje.strftime('%d/%m')}",
              f"👥 Inscritos: <b>{insc}</b>{mais(insc, insc_ant)} — faltam {max(0, 1000 - insc)} para 1.000",
              f"👁 Visualizações totais: <b>{views}</b>{mais(views, views_ant)}", "",
              "🎬 <b>Vídeos longos</b> (views na semana · total · curtidas · comentários)"]
    for vid in sorted(longos, key=dif, reverse=True):
        v = vids[vid]
        linhas.append(f"• +{dif(vid)} · {v['views']} · 👍{v['likes']} · 💬{v['comentarios']} — {v['titulo'][:60]}")
    if shorts:
        tot = sum(vids[s]["views"] for s in shorts)
        top = max(shorts, key=dif)
        linhas += ["", f"📱 <b>Shorts</b>: {len(shorts)} no ar, {tot} views no total",
                   f"🏆 Short da semana: +{dif(top)} views — {vids[top]['titulo'][:60]}"]
    linhas += ["", "⏱ Horas assistidas, cliques na capa e retenção: YouTube Studio → Análises "
               "(meta para ganhar dinheiro: 1.000 inscritos e 4.000 horas)."]
    if v_ant:
        campeao = max(longos, key=dif, default=None)
        if campeao and dif(campeao) > 0:
            linhas.append(f"\n💡 O que mais cresceu: <b>{vids[campeao]['titulo'][:70]}</b>. "
                          "Livros parecidos com esse tendem a ir bem: vale pedir com /livro.")
    telegram.enviar("\n".join(linhas))
    gravar_json(arq, {"data": hoje.isoformat(), "inscritos": insc, "views": views,
                      "videos": {k: v["views"] for k, v in vids.items()}})


def a_roteirizar() -> str | None:
    """À noite (20h-5h), escreve com calma o roteiro do vídeo do dia seguinte, só com o Gemini."""
    h = agora().hour
    if not (h >= 20 or h < 5):
        return None
    from .util import LIVROS
    amanha = (agora() + dt.timedelta(hours=10)).date()
    for p in agenda.producoes():
        if not agenda.livre_para_produzir(p, ignorar_horario=True) or p.get("teste") or p.get("escolhido") is None:
            continue
        if dt.date.fromisoformat(p["data_video"]) > amanha or (LIVROS / p["slug"] / "roteiro.json").exists():
            continue
        try:
            if agora() - dt.datetime.fromisoformat(p.get("roteiro_tentativa", "")) < dt.timedelta(minutes=50):
                continue
        except ValueError:
            pass
        agenda.marcar(p["id"], roteiro_tentativa=agora().isoformat())
        return p["id"]
    return None


def roteirizar(pid: str) -> None:
    from . import llm, roteiro as rot
    p = next(x for x in agenda.producoes() if x["id"] == pid)
    livro = p["opcoes"][p["escolhido"]]
    llm.SO_GEMINI = True
    try:
        rot.gerar(livro, {"tema": p["tema"], "publico": p["publico"]}, p["slug"])
        log(f"Roteiro de {livro['titulo']} pronto (100% Gemini)")
    except Exception as e:
        log(f"Roteiro ainda não ficou pronto ({e}); tento de novo mais tarde")
        if 3 <= agora().hour < 5:
            telegram.enviar(f"⚠️ O Gemini ficou sobrecarregado a noite toda e o roteiro de <b>{livro['titulo']}</b> "
                            "ainda não ficou pronto (a IA reserva não escreve roteiro, para não perder qualidade). "
                            "Às 5h25 eu tento de novo com o Gemini; se ele continuar fora, o vídeo atrasa e eu te aviso.")


def produzir(pid: str) -> None:
    p = next(x for x in agenda.producoes() if x["id"] == pid)
    livro = p["opcoes"][p["escolhido"]]
    agenda.marcar(pid, status="produzindo", inicio=agora().isoformat(), falhou=False)
    from . import llm
    # sem permissão, a IA reserva não escreve roteiro (qualidade menor): se o Gemini estiver fora, espera
    llm.SO_GEMINI = not config()["roteiro"].get("reserva_permitida", False)
    try:
        if _link_shopee(p):
            _frase_do_link(p["slug"])
    except Exception as e:
        log(f"Shopee falhou (o vídeo sai sem a frase do link): {e}")
    try:
        res = pipeline.produzir(livro, {"tema": p["tema"], "publico": p["publico"]}, p["slug"])
    except Exception as e:
        agenda.marcar(pid, status="produzindo", falhou=True)   # libera para a próxima tentativa
        telegram.enviar(f"⚠️ A produção de <b>{livro['titulo']}</b> falhou: <code>{str(e)[:500]}</code>\n"
                        "Vou tentar de novo na próxima rodada da manhã (ou mande /agora).")
        raise
    pub = res["publicacao"]
    url = github.publicar_release(f"video-{pid}", f"{pid} — {pub['titulo']}", pub["descricao"],
                                  [res["video"], *(res.get("miniaturas") or [res["miniatura"]]), res["srt"],
                                   *res["cortes"], res["pasta"] / "publicacao.json"])
    agenda.marcar(pid, status="aguardando_aprovacao", release=url,
                  publicacao={k: pub[k] for k in ("titulo", "descricao", "tags", "shorts", "comentario") if k in pub})
    enviar_para_aprovacao(pid, res, url)


def enviar_para_aprovacao(pid: str, res: dict, url: str | None) -> None:
    pub = res["publicacao"]
    minis = res.get("miniaturas") or [res["miniatura"]]
    for k, m in enumerate(minis, 1):
        telegram.enviar_arquivo(m, f"🖼 Capa {k} de {len(minis)} — <b>{pub['titulo']}</b>"
                                + ("\n(No YouTube Studio, use \"Testar e comparar\" para testar as 3.)" if k == len(minis) > 1 else ""), "foto")
    telegram.enviar_arquivo(res["previa"], f"🎬 Prévia (qualidade reduzida) — {pub['duracao'] / 60:.1f} min", "video")
    for c in res["cortes"]:
        telegram.enviar_arquivo(c, f"✂️ Corte: {c.name}", "video")
    aviso = ""
    pct = (res.get("autoria") or {}).get("reserva_pct")
    if pct is not None:
        aviso += ("✍️ Roteiro: 100% escrito pelo Gemini.\n\n" if pct == 0 else
                  f"⚠️ Roteiro: <b>{pct}% escrito pela IA reserva</b> (o Gemini estava fora; o texto pode estar "
                  "menos caprichado). Se não gostar, toque em 🔁 Refazer.\n\n")
    if res.get("sem_imagem"):
        aviso = (f"⚠️ <b>{res['sem_imagem']} cenas ficaram sem imagem</b> (cartão escuro com texto): a cota grátis "
                 "diária de imagens acabou. Se não gostar, toque em 🔁 Refazer e eu faço de novo amanhã com a cota renovada.\n\n")
    aviso += _aviso_shopee(pid)
    texto = (aviso + f"📝 <b>{pub['titulo']}</b>\n\n{pub['descricao'][:1500]}\n\n"
             + (f"🎥 Vídeo em qualidade total: {url}\n\n" if url else "")
             + "Nada vai para o YouTube sem o seu OK.")
    telegram.enviar(texto, [[("✅ Aprovar", f"apr:{pid}"), ("🔁 Refazer", f"ref:{pid}")],
                            [("🗑 Descartar", f"des:{pid}")]])


def reenviar(pid: str) -> None:
    """Manda de novo para o Telegram o pedido de aprovação de um vídeo que já está na Release."""
    from . import montagem
    pasta = SAIDA / "reenviar" / pid
    arqs = {a.name: a for a in github.baixar_release(f"video-{pid}", pasta)}
    pub = ler_json(arqs["publicacao.json"])
    dur = float(montagem.rodar(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                "default=nw=1:nk=1", str(arqs["video.mp4"])]).stdout)
    res = {"publicacao": {**pub, "duracao": dur},
           "miniaturas": [arqs[n] for n in ("miniatura.jpg", "miniatura_2.jpg", "miniatura_3.jpg") if n in arqs],
           "previa": montagem.previa_leve(arqs["video.mp4"], pasta / "previa.mp4"),
           "cortes": [arqs[n] for n in sorted(arqs) if n.startswith("corte")]}
    p = next(x for x in agenda.producoes() if x["id"] == pid)
    enviar_para_aprovacao(pid, res, p.get("release"))


def publicar(pid: str) -> None:
    from . import youtube
    p = next(x for x in agenda.producoes() if x["id"] == pid)
    if p["status"] != "aprovado":
        log("Não aprovado: nada a publicar.")
        return
    if p.get("teste") or not config()["youtube"].get("auditoria_aprovada", False):
        publicar_manual(p)
        return
    pasta = SAIDA / "publicar" / pid
    arqs = {a.name: a for a in github.baixar_release(f"video-{pid}", pasta)}
    pub = ler_json(arqs["publicacao.json"])
    h, m = map(int, config()["horarios"]["publicar_as"].split(":"))
    d = dt.date.fromisoformat(p["data_video"])
    quando = agora().replace(year=d.year, month=d.month, day=d.day, hour=h, minute=m, second=0, microsecond=0)
    if quando < agora() + dt.timedelta(minutes=30):
        quando = agora() + dt.timedelta(minutes=45)
    utc = lambda x: x.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    try:
        youtube._token()
    except RuntimeError:
        return   # o aviso já foi para o Telegram; o vídeo continua aprovado e sai na próxima rodada
    vid = p.get("youtube")          # se uma tentativa anterior já enviou o vídeo, não envia de novo
    if not vid:
        loja = _link_shopee(p)
        desc = shopee.com_link(pub["descricao"], loja) if loja else pub["descricao"]
        vid = youtube.enviar_video(arqs["video.mp4"], pub["titulo"], desc, pub["tags"], utc(quando),
                                   arqs.get("miniatura.jpg"), arqs.get("legenda.srt"))
        agenda.marcar(pid, youtube=vid, link_na_descricao=bool(loja))
    try:
        youtube.colocar_na_playlist(p.get("tema") or "Livros", vid)
    except Exception as e:
        log(f"Playlist falhou (o vídeo segue normal): {e}")
    shorts = list(p.get("shorts_ids") or [])
    textos = {sh.get("arquivo"): sh for sh in pub.get("shorts") or []}
    for i, c in enumerate(pub.get("cortes", [])):
        if c["arquivo"] not in arqs or i < len(shorts):
            continue
        q = quando + dt.timedelta(hours=6 + 24 * i)      # 1º Short no fim do dia, os outros nos dias seguintes
        sh = textos.get(c["arquivo"]) or {}
        titulo = (sh.get("titulo") or f"{c['gancho'] or pub['titulo']} #shorts")[:100]
        desc = (sh.get("descricao") or f"Vídeo completo no canal: {pub['titulo']}\n\n#shorts #livros")
        desc += f"\n\n▶ Vídeo completo: https://youtu.be/{vid}"
        shorts.append(youtube.enviar_video(arqs[c["arquivo"]], titulo, desc, sh.get("tags") or pub["tags"],
                                           utc(q), short=True))
        agenda.marcar(pid, shorts_ids=shorts)
    agenda.marcar(pid, status="publicado", youtube=vid, shorts=shorts, publica_em=quando.isoformat())
    agenda.registrar_historico(p)
    telegram.enviar(f"📺 Agendado! Fica público em {quando.strftime('%d/%m às %H:%M')}.\n"
                    f"https://youtu.be/{vid}\nShorts: {len(shorts)} agendados (fim do dia de hoje e dias seguintes, 18h).")
    if pub.get("comentario"):
        telegram.enviar("💬 <b>COMENTÁRIO PARA FIXAR</b> (quando o vídeo ficar público, comente e toque em ⋮ → Fixar):"
                        f"\n\n<code>{_comentario(pub, p)}</code>")


def publicar_manual(p: dict) -> None:
    """Enquanto o YouTube não aprova a auditoria: manda tudo pronto para você publicar pelo app."""
    pub = p.get("publicacao") or {}
    if not pub:
        try:
            pasta = SAIDA / "publicar" / p["id"]
            arqs = {a.name: a for a in github.baixar_release(f"video-{p['id']}", pasta, so={"publicacao.json"})}
            pub = ler_json(arqs["publicacao.json"])
        except Exception as e:
            log(f"Sem publicacao.json: {e}")
    link = p.get("release") or "(veja em GitHub → Actions → a última execução do Canal → Artifacts)"
    d = dt.date.fromisoformat(p["data_video"])
    hora = config()["horarios"]["publicar_as"]
    if p.get("teste"):
        passo = "É um vídeo de TESTE: publique só se quiser."
    elif d < agora().date() or (d == agora().date() and agora().strftime("%H:%M") >= hora):
        passo = "Pode publicar <b>agora mesmo</b>."
    else:
        passo = f"Publique no dia <b>{d.strftime('%d/%m')}</b> às <b>{hora}</b> (ou agende no app)."
    telegram.enviar(f"✅ <b>Aprovado!</b> {passo}\n\n"
                    f"1️⃣ Baixe o vídeo, a miniatura e os cortes aqui:\n{link}\n\n"
                    "2️⃣ No app do YouTube: <b>+ → Enviar vídeo</b>, escolha o vídeo e cole o título e a descrição "
                    "que mando abaixo. Em <b>Configurações avançadas</b>, marque <b>Conteúdo alterado ou sintético: Sim</b>.\n"
                    "3️⃣ Troque a miniatura pela que veio no link.\n"
                    "4️⃣ Os cortes (corte1, corte2...) vão como Shorts nos dias seguintes.")
    if pub:
        telegram.enviar(f"📌 <b>TÍTULO</b> (toque e segure para copiar):\n\n<code>{pub.get('titulo', '')}</code>")
        telegram.enviar(f"📝 <b>DESCRIÇÃO</b>:\n\n<code>{pub.get('descricao', '')[:3800]}</code>")
        if pub.get("tags"):
            telegram.enviar(f"🏷 <b>TAGS</b>:\n\n<code>{', '.join(pub['tags'])}</code>")
    if pub.get("comentario"):
        telegram.enviar("💬 <b>COMENTÁRIO PARA FIXAR</b> (depois de publicar, comente no vídeo e toque em ⋮ → Fixar):"
                        f"\n\n<code>{_comentario(pub, p)}</code>")
    for i, sh in enumerate(pub.get("shorts") or [], 1):
        telegram.enviar(f"📱 <b>SHORT {i}</b> ({sh.get('arquivo', f'corte{i}.mp4')}) — publique "
                        + ("hoje" if i == 1 else "amanhã" if i == 2 else f"daqui a {i - 1} dias")
                        + f". No app: + → Criar um Short → escolha o arquivo → cole o título; em "
                          "<b>Vídeo relacionado</b> escolha o vídeo completo. Depois, no YouTube Studio, cole a descrição e as tags.")
        telegram.enviar(f"📌 Título do Short {i}:\n\n<code>{sh.get('titulo', '')}</code>")
        telegram.enviar(f"📝 Descrição do Short {i}:\n\n<code>{sh.get('descricao', '')}</code>")
        if sh.get("tags"):
            telegram.enviar(f"🏷 Tags do Short {i}:\n\n<code>{', '.join(sh['tags'])}</code>")
    agenda.marcar(p["id"], status="publicar_manual")
    if not p.get("teste"):
        agenda.registrar_historico(p)


def teste(slug_livro: str) -> None:
    """Produz um vídeo a partir de um roteiro pronto (usado no vídeo de teste)."""
    from .util import LIVROS
    r = ler_json(LIVROS / slug_livro / "roteiro.json")
    res = pipeline.produzir(r["livro"], {}, slug_livro)
    url = github.publicar_release(f"teste-{slug_livro}", f"TESTE — {res['publicacao']['titulo']}",
                                  res["publicacao"]["descricao"],
                                  [res["video"], res["miniatura"], res["srt"], *res["cortes"]])
    if telegram.chat_id():
        enviar_para_aprovacao(f"teste-{slug_livro}", res, url)
    log(f"Release: {url}")


def autorizar() -> None:
    from . import youtube
    tok = youtube.autorizar_pelo_celular(telegram.enviar)
    print(f"::add-mask::{tok}")
    telegram.enviar("✅ YouTube autorizado! Copie o código abaixo, cole no GitHub em Settings > Secrets > "
                    "Actions > New secret com o nome <b>YOUTUBE_REFRESH_TOKEN</b>, e depois APAGUE esta "
                    f"mensagem:\n\n<code>{tok}</code>")


if __name__ == "__main__":
    acao = sys.argv[1] if len(sys.argv) > 1 else "tick"
    arg = sys.argv[2] if len(sys.argv) > 2 else ""
    {"tick": tick, "produzir": lambda: produzir(arg), "publicar": lambda: publicar(arg),
     "reenviar": lambda: reenviar(arg),
     "roteirizar": lambda: roteirizar(arg),
     "teste": lambda: teste(arg), "autorizar": autorizar}[acao]()
