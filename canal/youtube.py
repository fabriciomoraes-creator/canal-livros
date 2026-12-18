"""YouTube Data API (grátis): envio agendado SÓ depois da aprovação no Telegram.

Precisa dos segredos YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET e YOUTUBE_REFRESH_TOKEN.
O refresh token é obtido uma única vez com o workflow "Autorizar YouTube"
(você digita um código em google.com/device pelo celular).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from .util import config, log, segredo

TOKEN_URL = "https://oauth2.googleapis.com/token"
ESCOPO = "https://www.googleapis.com/auth/youtube"


def _token() -> str:
    r = requests.post(TOKEN_URL, data={
        "client_id": segredo("YOUTUBE_CLIENT_ID", True),
        "client_secret": segredo("YOUTUBE_CLIENT_SECRET", True),
        "refresh_token": segredo("YOUTUBE_REFRESH_TOKEN", True),
        "grant_type": "refresh_token"}, timeout=60)
    if r.status_code in (400, 401) and "invalid_grant" in r.text:
        from . import telegram
        telegram.enviar("🔑 A ligação com o YouTube venceu (acontece a cada 7 dias com o app em modo teste).\n"
                        "No GitHub, abra <b>Actions → Autorizar YouTube → Run workflow</b>. Eu te mando um código "
                        "novo aqui; digite em google.com/device e troque o segredo <b>YOUTUBE_REFRESH_TOKEN</b>. "
                        "Depois mande /aprovar de novo.")
        raise RuntimeError("Autorização do YouTube vencida: é preciso autorizar de novo.")
    r.raise_for_status()
    return r.json()["access_token"]


def enviar_video(video: Path, titulo: str, descricao: str, tags: list[str], publicar_em: str | None,
                 miniatura: Path | None = None, legenda_srt: Path | None = None, short: bool = False) -> str:
    """Envia o vídeo como PRIVADO com data de publicação (publishAt). Devolve o id do vídeo."""
    cfg = config()["youtube"]
    tok = _token()
    status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": bool(cfg.get("conteudo_sintetico", True))}
    if publicar_em:
        status["publishAt"] = publicar_em
    meta = {"snippet": {"title": titulo[:100], "description": descricao[:4900], "tags": tags[:30],
                        "categoryId": cfg["categoria"], "defaultLanguage": "pt-BR",
                        "defaultAudioLanguage": "pt-BR"},
            "status": status}
    ini = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos",
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(video.stat().st_size)},
        data=json.dumps(meta), timeout=60)
    ini.raise_for_status()
    url = ini.headers["Location"]
    for tentativa in range(5):
        try:
            with open(video, "rb") as f:
                r = requests.put(url, data=f, headers={"Authorization": f"Bearer {tok}",
                                                       "Content-Type": "video/mp4"}, timeout=3600)
            if r.status_code in (200, 201):
                break
            log(f"Upload YouTube {r.status_code}: {r.text[:300]}")
        except requests.RequestException as e:
            log(f"Upload YouTube falhou: {e}")
        time.sleep(20 * (tentativa + 1))
    else:
        raise RuntimeError("Não consegui enviar o vídeo ao YouTube.")
    vid = r.json()["id"]
    log(f"YouTube: vídeo {vid} enviado (privado, publica em {publicar_em})")
    h = {"Authorization": f"Bearer {tok}"}
    if miniatura and miniatura.exists():
        rm = requests.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                           params={"videoId": vid}, headers={**h, "Content-Type": "image/jpeg"},
                           data=miniatura.read_bytes(), timeout=120)
        if not rm.ok:
            log(f"Miniatura não aceita (canal precisa ser verificado por telefone): {rm.text[:200]}")
    if legenda_srt and legenda_srt.exists():
        meta_c = {"snippet": {"videoId": vid, "language": "pt-BR", "name": "Português"}}
        boundary = "canal_livros_bnd"
        corpo = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta_c)}\r\n"
                 f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + \
            legenda_srt.read_bytes() + f"\r\n--{boundary}--".encode()
        rc = requests.post("https://www.googleapis.com/upload/youtube/v3/captions",
                           params={"part": "snippet", "uploadType": "multipart"},
                           headers={**h, "Content-Type": f"multipart/related; boundary={boundary}"},
                           data=corpo, timeout=120)
        if not rc.ok:
            log(f"Legenda não enviada: {rc.text[:200]}")
    return vid


# ---------------------------------------------------------------- números do canal e playlists
API = "https://www.googleapis.com/youtube/v3"


def _api(metodo: str, caminho: str, tok: str | None = None, **kw) -> dict:
    r = requests.request(metodo, f"{API}/{caminho}", headers={"Authorization": f"Bearer {tok or _token()}"},
                         timeout=60, **kw)
    r.raise_for_status()
    return r.json() if r.text else {}


def numeros(ids: list[str]) -> tuple[dict, dict]:
    """(estatísticas do canal, {id do vídeo: {titulo, views, likes, comentarios}})."""
    tok = _token()
    canal = (_api("GET", "channels", tok, params={"part": "statistics", "mine": "true"}).get("items") or [{}])[0]
    videos = {}
    for i in range(0, len(ids), 50):
        for v in _api("GET", "videos", tok, params={"part": "statistics,snippet,status",
                                                    "id": ",".join(ids[i:i + 50])}).get("items", []):
            st = v.get("statistics", {})
            videos[v["id"]] = {"titulo": v["snippet"]["title"], "views": int(st.get("viewCount", 0)),
                               "likes": int(st.get("likeCount", 0)), "comentarios": int(st.get("commentCount", 0)),
                               "publico": v.get("status", {}).get("privacyStatus") == "public"}
    return canal.get("statistics", {}), videos


def trocar_descricao(vid: str, mudar) -> bool:
    """Edita a descrição de um vídeo já enviado: mudar(descrição_atual) -> nova descrição."""
    tok = _token()
    itens = _api("GET", "videos", tok, params={"part": "snippet", "id": vid}).get("items") or []
    if not itens:
        return False
    sn = itens[0]["snippet"]
    nova = mudar(sn.get("description", ""))[:4900]
    if nova == sn.get("description", ""):
        return True
    corpo = {"id": vid, "snippet": {k: sn[k] for k in ("title", "categoryId", "tags", "defaultLanguage",
                                                       "defaultAudioLanguage") if k in sn}}
    corpo["snippet"]["description"] = nova
    _api("PUT", "videos", tok, params={"part": "snippet"}, json=corpo)
    log(f"Descrição de {vid} atualizada")
    return True


def colocar_na_playlist(nome: str, vid: str) -> None:
    """Põe o vídeo na playlist do tema (cria a playlist na primeira vez). Guarda tudo em dados/playlists.json."""
    from .util import DADOS, gravar_json, ler_json
    arq = DADOS / "playlists.json"
    dados = ler_json(arq, {}) or {}
    pl = dados.setdefault(nome, {"id": "", "videos": []})
    if vid in pl["videos"]:
        return
    tok = _token()
    if not pl["id"]:
        canal = config()["canal"]["nome"]
        r = _api("POST", "playlists", tok, params={"part": "snippet,status"}, json={
            "snippet": {"title": f"{nome} | Resumos de livros"[:150], "defaultLanguage": "pt-BR",
                        "description": f"Resumos completos de livros sobre {nome.lower()}, contados como cinema, "
                                       f"cada um com uma história real. Canal {canal}."},
            "status": {"privacyStatus": "public"}})
        pl["id"] = r["id"]
        log(f"Playlist criada: {nome} ({r['id']})")
    _api("POST", "playlistItems", tok, params={"part": "snippet"}, json={
        "snippet": {"playlistId": pl["id"], "resourceId": {"kind": "youtube#video", "videoId": vid}}})
    pl["videos"].append(vid)
    gravar_json(arq, dados)
    log(f"Vídeo {vid} posto na playlist {nome}")


# ---------------------------------------------------------------- autorização (uma vez só)
def autorizar_pelo_celular(avisar) -> str:
    """Fluxo de dispositivo do Google: mostra um código para digitar em google.com/device."""
    cid, sec = segredo("YOUTUBE_CLIENT_ID", True), segredo("YOUTUBE_CLIENT_SECRET", True)
    r = requests.post("https://oauth2.googleapis.com/device/code",
                      data={"client_id": cid, "scope": ESCOPO}, timeout=60)
    r.raise_for_status()
    d = r.json()
    avisar(f"🔑 Para ligar o YouTube: abra <b>{d['verification_url']}</b> no celular, entre com a conta "
           f"do canal e digite o código:\n\n<code>{d['user_code']}</code>\n\nVocê tem 10 minutos.")
    fim = time.time() + d.get("expires_in", 900)
    while time.time() < fim:
        time.sleep(d.get("interval", 5))
        t = requests.post(TOKEN_URL, data={"client_id": cid, "client_secret": sec, "device_code": d["device_code"],
                                           "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}, timeout=60)
        j = t.json()
        if "refresh_token" in j:
            return j["refresh_token"]
        if j.get("error") not in ("authorization_pending", "slow_down"):
            raise RuntimeError(f"Autorização recusada: {j}")
    raise RuntimeError("O código expirou. Rode o workflow de novo.")
