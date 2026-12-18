"""Escolha do livro: fila (/livro), histórico sem repetição, 3 opções e horário limite."""
from __future__ import annotations

import datetime as dt

from . import llm, telegram
from .util import DADOS, agora, config, gravar_json, ler_json, log, slug

HISTORICO = DADOS / "historico.json"     # livros já feitos (nunca repetir)
FILA = DADOS / "fila.json"               # pedidos do dono com /livro
PRODUCOES = DADOS / "producoes.json"     # agenda de vídeos

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def historico() -> list[dict]:
    return ler_json(HISTORICO, []) or []


def fila() -> list[dict]:
    return ler_json(FILA, []) or []


def producoes() -> list[dict]:
    return ler_json(PRODUCOES, []) or []


def salvar_producoes(p: list[dict]) -> None:
    gravar_json(PRODUCOES, p)


def ja_feito(titulo: str) -> bool:
    s = slug(titulo)
    usados = {h["slug"] for h in historico()}
    usados |= {slug(o["titulo"]) for p in producoes() if p.get("escolhido") is not None and not p.get("teste")
               and p.get("status") != "descartado" for o in [p["opcoes"][p["escolhido"]]]}
    return s in usados


def adicionar_fila(texto: str) -> str:
    texto = texto.strip()
    if not texto:
        return "Use assim: /livro Nome do livro"
    if ja_feito(texto):
        return f"⚠️ <b>{texto}</b> já foi feito (ou está agendado). Não vou repetir."
    f = fila()
    if any(slug(x["titulo"]) == slug(texto) for x in f):
        return f"<b>{texto}</b> já está na fila."
    f.append({"titulo": texto, "pedido_em": agora().isoformat(timespec="minutes")})
    gravar_json(FILA, f)
    return f"✅ <b>{texto}</b> entrou na fila (posição {len(f)}). Ele terá prioridade nas próximas opções."


def _limite(data_video: dt.date) -> dt.datetime:
    h, m = map(int, config()["horarios"]["limite_escolha"].split(":"))
    d = data_video - dt.timedelta(days=2)
    return agora().replace(year=d.year, month=d.month, day=d.day, hour=h, minute=m, second=0, microsecond=0)


def gerar_opcoes(tema: dict, pedidos: list[dict]) -> list[dict]:
    """Junta pedidos da fila (prioridade) e completa com sugestões da IA até dar 3."""
    opcoes = [{"titulo": p["titulo"], "autor": "", "por_que": "Pedido seu com /livro", "da_fila": True}
              for p in pedidos[:3]]
    faltam = 3 - len(opcoes)
    if faltam > 0:
        evitar = [h["titulo"] for h in historico()] + [o["titulo"] for o in opcoes]
        prompt = f"""Sugira {faltam + 3} livros para um vídeo de YouTube de resumo de livro.
Tema do dia: {tema['tema']}. Público: {tema['publico']}.
Regras:
- O canal é novo e cresce pela BUSCA: escolha livros MUITO procurados no Brasil (best-sellers e clássicos
  que as pessoas pesquisam como "resumo do livro ..." no YouTube e no Google), com edição em português e
  bons para contar como história. Ordene do mais procurado para o menos procurado.
- Prefira NÃO-FICÇÃO. Ficção somente se estiver em DOMÍNIO PÚBLICO (autor morto há mais de 70 anos).
- Cada livro precisa combinar com uma história real famosa e bem documentada (ex.: um evento histórico).
- NÃO sugira nenhum destes (já feitos): {evitar}
Responda em JSON: {{"livros": [{{"titulo": "...", "autor": "...", "por_que": "uma frase", "historia_real": "qual história real combina"}}]}}"""
        try:
            resp = llm.perguntar(prompt, json_saida=True)
            sug = resp if isinstance(resp, list) else (resp or {}).get("livros", [])
            sug = [x for x in sug if isinstance(x, dict) and x.get("titulo")]
        except llm.SemIA as e:
            log(f"Sem IA para sugerir livros: {e}")
            sug = _reserva_offline(tema)
        for s in sug:
            if len(opcoes) >= 3:
                break
            if not ja_feito(s["titulo"]) and all(slug(s["titulo"]) != slug(o["titulo"]) for o in opcoes):
                opcoes.append({**s, "da_fila": False})
    return opcoes[:3]


def _reserva_offline(tema: dict) -> list[dict]:
    lista = [
        {"titulo": "Líderes se Servem por Último", "autor": "Simon Sinek", "por_que": "Confiança e segurança nas equipes"},
        {"titulo": "A Arte da Guerra", "autor": "Sun Tzu", "por_que": "Estratégia clássica (domínio público)"},
        {"titulo": "O Príncipe", "autor": "Maquiavel", "por_que": "Poder e liderança (domínio público)"},
        {"titulo": "Meditações", "autor": "Marco Aurélio", "por_que": "Liderança estoica (domínio público)"},
        {"titulo": "Hábitos Atômicos", "autor": "James Clear", "por_que": "Pequenas mudanças, grandes resultados"},
    ]
    return [x for x in lista if not ja_feito(x["titulo"])]


def proximas_datas(dias: int = 3) -> list[dt.date]:
    hoje = agora().date()
    grade = {int(k) for k in config()["grade"]}
    return [hoje + dt.timedelta(days=i) for i in range(dias + 1) if (hoje + dt.timedelta(days=i)).weekday() in grade]


def enviar_opcoes(p: dict) -> None:
    linhas = [f"📚 <b>Vídeo de {DIAS[dt.date.fromisoformat(p['data_video']).weekday()]} "
              f"{dt.date.fromisoformat(p['data_video']).strftime('%d/%m')}</b> — {p['tema']}\n"]
    for i, o in enumerate(p["opcoes"], 1):
        autor = f" — {o['autor']}" if o.get("autor") else ""
        linhas.append(f"{i}. <b>{o['titulo']}</b>{autor}\n   <i>{o.get('por_que', '')}</i>")
    limite = dt.datetime.fromisoformat(p["limite"]).strftime("%d/%m às %H:%M")
    linhas.append(f"\nEscolha até <b>{limite}</b>. Se não escolher, eu fico com a opção 1.")
    botoes = [[(f"{i}. {o['titulo'][:30]}", f"esc:{p['id']}:{i - 1}")] for i, o in enumerate(p["opcoes"], 1)]
    telegram.enviar("\n".join(linhas), botoes)


def propor_se_preciso() -> None:
    """Cria a produção (com 3 opções) para vídeos que acontecem daqui a 2 dias."""
    prods = producoes()
    ids = {p["id"] for p in prods}
    grade = config()["grade"]
    for d in proximas_datas(2):
        if d.isoformat() in ids or (d - agora().date()).days != 2:
            continue
        tema = grade[d.weekday()] if d.weekday() in grade else grade[str(d.weekday())]
        pedidos = fila()
        opcoes = gerar_opcoes(tema, pedidos)
        p = {"id": d.isoformat(), "data_video": d.isoformat(), "tema": tema["tema"],
             "publico": tema["publico"], "opcoes": opcoes, "escolhido": None,
             "limite": _limite(d).isoformat(), "status": "opcoes_enviadas"}
        prods.append(p)
        salvar_producoes(prods)
        enviar_opcoes(p)
        log(f"Opções enviadas para {d}: {[o['titulo'] for o in opcoes]}")


def escolher(pid: str, idx: int, automatico: bool = False) -> str:
    prods = producoes()
    p = next((x for x in prods if x["id"] == pid), None)
    if not p:
        return "Não achei esse vídeo."
    if p["status"] not in ("opcoes_enviadas", "escolhido"):
        return "Esse vídeo já está em produção; não dá mais para trocar."
    p["escolhido"], p["status"] = idx, "escolhido"
    o = p["opcoes"][idx]
    p["slug"] = slug(o["titulo"])
    if o.get("da_fila"):
        gravar_json(FILA, [f for f in fila() if slug(f["titulo"]) != slug(o["titulo"])])
    salvar_producoes(prods)
    quem = "Escolhi automaticamente" if automatico else "Combinado"
    return f"✅ {quem}: <b>{o['titulo']}</b> para {pid}. Produzo de madrugada e te mando para aprovar."


def escolher_vencidos() -> None:
    for p in producoes():
        if p["status"] == "opcoes_enviadas" and agora() >= dt.datetime.fromisoformat(p["limite"]):
            telegram.enviar(escolher(p["id"], 0, automatico=True))


def a_produzir() -> list[dict]:
    """Produções escolhidas cujo vídeo é hoje (produz cedo, com as cotas grátis do dia renovadas)."""
    hoje = agora().date()
    return [p for p in producoes() if livre_para_produzir(p) and not p.get("teste")
            and (dt.date.fromisoformat(p["data_video"]) - hoje).days <= 0]


def livre_para_produzir(p: dict, ignorar_horario: bool = False) -> bool:
    """Escolhida e ninguém produzindo agora. "produzindo" só libera se falhou ou travou (mais de 6 h).
    "produzir_apos" (opcional) segura a produção até um horário (ex.: esperar a cota de imagens)."""
    try:
        if not ignorar_horario and p.get("produzir_apos") and agora() < dt.datetime.fromisoformat(p["produzir_apos"]):
            return False
    except ValueError:
        pass
    if p.get("status") == "escolhido":
        return True
    if p.get("status") != "produzindo":
        return False
    if p.get("falhou"):
        return True
    try:
        return agora() - dt.datetime.fromisoformat(p.get("inicio", "")) > dt.timedelta(hours=6)
    except ValueError:
        return True


def marcar(pid: str, **campos) -> None:
    prods = producoes()
    for p in prods:
        if p["id"] == pid:
            p.update(campos)
    salvar_producoes(prods)


def registrar_historico(p: dict) -> None:
    o = p["opcoes"][p["escolhido"]]
    h = historico()
    if all(x["slug"] != slug(o["titulo"]) for x in h):
        h.append({"titulo": o["titulo"], "autor": o.get("autor", ""), "slug": slug(o["titulo"]),
                  "data": p["data_video"]})
        gravar_json(HISTORICO, h)
