"""Junta duas versões de um arquivo de dados/ quando duas partes do robô gravaram ao mesmo tempo.

uso: python scripts/mesclar_dados.py ARQUIVO VERSAO_REMOTA VERSAO_NOSSA  (escreve o resultado em ARQUIVO)
"""
import json
import sys
from pathlib import Path

ORDEM = ["opcoes_enviadas", "escolhido", "produzindo", "aguardando_aprovacao", "aprovado",
         "publicar_manual", "publicado", "descartado"]


def ler(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def nivel(p):
    return ORDEM.index(p.get("status")) if p.get("status") in ORDEM else -1


def main():
    arq, remoto, nosso = sys.argv[1], ler(sys.argv[2]), ler(sys.argv[3])
    nome = Path(arq).name
    if remoto is None or nosso is None:
        res = nosso if nosso is not None else remoto
    elif nome == "producoes.json":
        por_id = {p["id"]: p for p in remoto}
        for p in nosso:
            r = por_id.get(p["id"])
            if r is None or nivel(p) >= nivel(r):
                por_id[p["id"]] = {**(r or {}), **p}
            else:
                por_id[p["id"]] = {**p, **r}
        res = sorted(por_id.values(), key=lambda p: p["id"])
    elif nome == "historico.json":
        vistos, res = set(), []
        for h in remoto + nosso:
            if h.get("slug") not in vistos:
                vistos.add(h.get("slug"))
                res.append(h)
    elif nome == "fila.json":
        res = nosso   # a fila só muda por comando seu; a versão mais nova é a nossa
    elif nome == "telegram.json":
        res = {**remoto, **nosso, "offset": max(remoto.get("offset", 0), nosso.get("offset", 0))}
    else:
        res = nosso
    Path(arq).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


main()
