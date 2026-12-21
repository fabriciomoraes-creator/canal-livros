"""Link de afiliado da Shopee para o livro do vídeo (API de afiliados, grátis).

Precisa dos segredos SHOPEE_APP_ID e SHOPEE_SECRET (painel de afiliado → Open API).
Sem eles, nada acontece e o vídeo sai normal, sem link.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata

import requests

from .util import log, segredo

URL = "https://open-api.affiliate.shopee.com.br/graphql"
# anúncios que não são o livro físico (ou podem ser cópia pirata): nunca usar
_EVITAR = ("pdf", "ebook", "e-book", "digital", "arquivo", "envio por email", "e-mail", "download", "audiobook",
           "resumo", "apostila", "capa para", "marcador")


def ativo() -> bool:
    return bool(segredo("SHOPEE_APP_ID") and segredo("SHOPEE_SECRET"))


def _gql(query: str) -> dict:
    app, sec = segredo("SHOPEE_APP_ID"), segredo("SHOPEE_SECRET")
    corpo = json.dumps({"query": query}, separators=(",", ":"))
    ts = str(int(time.time()))
    assinatura = hashlib.sha256((app + ts + corpo + sec).encode()).hexdigest()
    r = requests.post(URL, data=corpo, timeout=60, headers={
        "Content-Type": "application/json",
        "Authorization": f"SHA256 Credential={app}, Timestamp={ts}, Signature={assinatura}"})
    r.raise_for_status()
    d = r.json()
    if d.get("errors"):
        raise RuntimeError(f"Shopee: {str(d['errors'])[:300]}")
    return d.get("data") or {}


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def _palavras(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _sem_acento(t)) if len(w) > 2}


def livro(titulo: str, autor: str = "") -> dict | None:
    """O melhor anúncio do livro físico: nome bate com o título, boa nota, mais vendido.
    Devolve {"link", "nome", "preco", "loja", "vendas", "nota"} ou None."""
    if not ativo():
        return None
    busca = json.dumps(f"livro {titulo} {autor}".strip(), ensure_ascii=False)
    q = ("{productOfferV2(keyword:%s,sortType:2,limit:40,page:1){nodes{productName offerLink priceMin sales "
         "ratingStar shopName}}}" % busca)
    nos = None
    for tentativa in range(4):    # a Shopee às vezes devolve "System Error" passageiro
        try:
            nos = (_gql(q if tentativa < 2 else q.replace("sortType:2,", "")).get("productOfferV2") or {}).get("nodes") or []
            break
        except Exception as e:
            log(f"Shopee: busca falhou ({e}), tentativa {tentativa + 1}")
            time.sleep(5 * (tentativa + 1))
    if nos is None:
        return None
    chave = _palavras(titulo)
    bons = []
    for n in nos:
        nome = _sem_acento(n.get("productName") or "")
        if not n.get("offerLink") or any(x in nome for x in _EVITAR):
            continue
        if chave and len(chave & _palavras(nome)) < max(1, round(len(chave) * 0.8)):
            continue
        nota = float(n.get("ratingStar") or 0)
        if 0 < nota < 4.3:
            continue
        bons.append(n)
    if not bons:
        log(f"Shopee: nenhum anúncio confiável de '{titulo}' ({len(nos)} resultados)")
        return None
    # prefere o livro avulso (kits com vários livros só se não houver outro)
    kit = lambda x: bool(re.search(r"\bkit\b|\+|\bcombo\b|\d+ livros", _sem_acento(x["productName"])))
    n = max(bons, key=lambda x: (not kit(x), int(x.get("sales") or 0), float(x.get("ratingStar") or 0)))
    log(f"Shopee: {n['productName'][:80]} — R$ {n.get('priceMin')} ({n.get('sales')} vendidos)")
    return {"link": n["offerLink"], "nome": n["productName"], "preco": n.get("priceMin"), "loja": n.get("shopName"),
            "vendas": n.get("sales"), "nota": n.get("ratingStar")}


def texto_descricao(link: str) -> str:
    return (f"📚 Compre o livro na Shopee: {link}\n"
            "(link de afiliado: comprando por ele, o canal ganha uma pequena comissão, sem custo extra para você)")


def com_link(descricao: str, link: str) -> str:
    """Põe o link logo depois do 1º parágrafo (onde a pessoa ainda está lendo)."""
    if link in descricao:
        return descricao
    a, sep, b = descricao.partition("\n\n")
    return f"{a}\n\n{texto_descricao(link)}\n\n{b}" if sep else f"{descricao}\n\n{texto_descricao(link)}"
