"""Instala (ou atualiza) o "porteiro" no Cloudflare Workers.

Precisa dos segredos: CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_WORKERS_TOKEN (modelo "Edit Cloudflare Workers"),
PORTEIRO_GITHUB_TOKEN (token do GitHub com permissão de Actions) e TELEGRAM_TOKEN.
"""
import json
import os

import requests

from . import telegram
from .util import RAIZ, log, segredo

NOME = "livros-em-cena-porteiro"


def instalar() -> None:
    conta = segredo("CLOUDFLARE_ACCOUNT_ID", True)
    tok = segredo("CLOUDFLARE_WORKERS_TOKEN", True)
    base = f"https://api.cloudflare.com/client/v4/accounts/{conta}/workers/scripts/{NOME}"
    h = {"Authorization": f"Bearer {tok}"}
    meta = {"main_module": "worker.js", "compatibility_date": "2025-01-01",
            "bindings": [{"type": "secret_text", "name": "GH_TOKEN", "text": segredo("PORTEIRO_GITHUB_TOKEN", True)},
                         {"type": "secret_text", "name": "TG_TOKEN", "text": segredo("TELEGRAM_TOKEN", True)},
                         {"type": "plain_text", "name": "REPO", "text": os.environ["GITHUB_REPOSITORY"]}]}
    codigo = (RAIZ / "porteiro" / "worker.js").read_bytes()
    r = requests.put(base, headers=h, timeout=60, files={
        "metadata": (None, json.dumps(meta), "application/json"),
        "worker.js": ("worker.js", codigo, "application/javascript+module")})
    print("script:", r.status_code, r.text[:300])
    r.raise_for_status()
    # contas novas precisam de um endereço workers.dev antes de ligar o relógio
    sub = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{conta}/workers/subdomain", headers=h, timeout=60)
    if not (sub.ok and (sub.json().get("result") or {}).get("subdomain")):
        nome_sub = f"livros-em-cena-{conta[:6]}"
        cs = requests.put(f"https://api.cloudflare.com/client/v4/accounts/{conta}/workers/subdomain",
                          headers={**h, "Content-Type": "application/json"},
                          data=json.dumps({"subdomain": nome_sub}), timeout=60)
        print("endereço workers.dev:", cs.status_code, cs.text[:300])
    c = requests.put(base + "/schedules", headers={**h, "Content-Type": "application/json"},
                     data=json.dumps([{"cron": "* * * * *"}]), timeout=60)
    print("relógio:", c.status_code, c.text[:300])
    c.raise_for_status()
    # liga o endereço público do porteiro (para o diagnóstico)
    requests.post(base + "/subdomain", headers={**h, "Content-Type": "application/json"},
                  data=json.dumps({"enabled": True, "previews_enabled": False}), timeout=60)
    s = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{conta}/workers/subdomain", headers=h, timeout=60)
    sub_nome = (s.json().get("result") or {}).get("subdomain", "")
    import time
    time.sleep(20)
    if sub_nome:
        diag = requests.get(f"https://{NOME}.{sub_nome}.workers.dev/teste?acordar=1", timeout=60)
        print("diagnóstico do porteiro:", diag.status_code, diag.text[:500])
    c2 = requests.get(base + "/schedules", headers=h, timeout=60)
    print("relógio ativo:", c2.status_code, c2.text[:300])
    # teste: o token do GitHub consegue ver o robô?
    t = requests.get(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/canal.yml",
                     headers={"Authorization": f"Bearer {segredo('PORTEIRO_GITHUB_TOKEN')}",
                              "Accept": "application/vnd.github+json"}, timeout=60)
    print("teste GitHub:", t.status_code)
    ok = t.ok
    telegram.enviar("🚪 Porteiro instalado! A partir de agora seus comandos e botões são atendidos em até 1–2 minutos."
                    if ok else f"⚠️ Porteiro instalado, mas o token do GitHub não funcionou ({t.status_code}). Confira as permissões.")
    log("pronto")


if __name__ == "__main__":
    instalar()
