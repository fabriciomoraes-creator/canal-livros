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
    # "diário" (KV) onde o porteiro anota cada rodada do relógio
    kv_base = f"https://api.cloudflare.com/client/v4/accounts/{conta}/storage/kv/namespaces"
    kvs = requests.get(kv_base, headers=h, params={"per_page": 100}, timeout=60).json().get("result") or []
    kv_id = next((k["id"] for k in kvs if k["title"] == "porteiro-diario"), None)
    if not kv_id:
        r = requests.post(kv_base, headers={**h, "Content-Type": "application/json"},
                          data=json.dumps({"title": "porteiro-diario"}), timeout=60)
        print("diário:", r.status_code, r.text[:200])
        kv_id = (r.json().get("result") or {}).get("id")
    meta = {"main_module": "worker.js", "compatibility_date": "2025-01-01",
            "bindings": [{"type": "secret_text", "name": "GH_TOKEN", "text": segredo("PORTEIRO_GITHUB_TOKEN", True)},
                         {"type": "secret_text", "name": "TG_TOKEN", "text": segredo("TELEGRAM_TOKEN", True)},
                         {"type": "plain_text", "name": "REPO", "text": os.environ["GITHUB_REPOSITORY"]}]}
    if kv_id:
        meta["bindings"].append({"type": "kv_namespace", "name": "DIARIO", "namespace_id": kv_id})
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
    # sem relógio no Cloudflare: quem avisa o porteiro é o próprio Telegram (webhook)
    requests.put(base + "/schedules", headers={**h, "Content-Type": "application/json"}, data="[]", timeout=60)
    requests.post(base + "/subdomain", headers={**h, "Content-Type": "application/json"},
                  data=json.dumps({"enabled": True, "previews_enabled": False}), timeout=60)
    s = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{conta}/workers/subdomain", headers=h, timeout=60)
    sub_nome = (s.json().get("result") or {}).get("subdomain", "")
    url = f"https://{NOME}.{sub_nome}.workers.dev"
    import hashlib
    import time
    chave = hashlib.sha256(("porteiro:" + segredo("TELEGRAM_TOKEN")).encode()).hexdigest()[:40]
    time.sleep(10)
    w = requests.post(f"https://api.telegram.org/bot{segredo('TELEGRAM_TOKEN')}/setWebhook", timeout=60,
                      data={"url": url + "/telegram", "secret_token": chave,
                            "allowed_updates": json.dumps(["message", "callback_query"]), "drop_pending_updates": "false"})
    print("Telegram → porteiro:", w.status_code, w.text[:300])
    w.raise_for_status()
    diag = requests.get(url + "/teste", timeout=60)
    print("diagnóstico do porteiro:", diag.status_code, diag.text[:300])
    from .util import DADOS, gravar_json
    gravar_json(DADOS / "porteiro.json", {"url": url})
    # teste: o token do GitHub consegue ver o robô?
    t = requests.get(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/canal.yml",
                     headers={"Authorization": f"Bearer {segredo('PORTEIRO_GITHUB_TOKEN')}",
                              "Accept": "application/vnd.github+json"}, timeout=60)
    print("teste GitHub:", t.status_code)
    ok = t.ok
    telegram.enviar("🚪 Porteiro instalado! Agora o Telegram avisa o robô na hora: comandos e botões são atendidos em cerca de 1 minuto."
                    if ok else f"⚠️ Porteiro instalado, mas o token do GitHub não funcionou ({t.status_code}). Confira as permissões.")
    log("pronto")


if __name__ == "__main__":
    instalar()
