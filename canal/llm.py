"""Texto por IA: Google Gemini (chave grátis, SEM faturamento) com Groq como reserva automática.

Os dois são chamados por HTTP simples. Nenhum deles cobra nada enquanto você
não ativar faturamento/cartão nas contas.
"""
from __future__ import annotations

import json
import re
import time

import requests

from .util import config, log, segredo


class SemIA(RuntimeError):
    pass


_MODELOS: dict[str, str] = {}


def _versao(nome: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)", nome)
    return float(m.group(1)) if m else 0.0


def modelo_gemini(tipo: str = "texto") -> str:
    """Descobre sozinho o melhor modelo grátis disponível (os nomes mudam com o tempo)."""
    chave = f"gemini-{tipo}"
    if chave in _MODELOS:
        return _MODELOS[chave]
    preferido = config()["roteiro"].get("modelo_gemini", "")
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         params={"key": segredo("GEMINI_API_KEY"), "pageSize": 200}, timeout=60)
        r.raise_for_status()
        nomes = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
    except Exception as e:
        log(f"Não consegui listar os modelos do Gemini: {e}")
        nomes = []
    if tipo == "tts":
        cand = [n for n in nomes if "tts" in n]
    elif tipo == "lite":       # versão leve do Gemini: cota diária bem maior (revisão de imagens, reserva)
        cand = [n for n in nomes if "flash" in n and "lite" in n and not re.search(r"tts|image|audio|live|embed", n)]
    else:
        cand = [n for n in nomes if "flash" in n and not re.search(r"tts|image|audio|live|embed|thinking|lite", n)]
        cand = cand or [n for n in nomes if "gemini" in n and not re.search(r"tts|image|audio|live|embed", n)]
    estaveis = sorted([n for n in cand if not re.search(r"preview|exp", n)],
                      key=lambda n: (_versao(n), "latest" in n), reverse=True)
    outros = sorted([n for n in cand if n not in estaveis], key=_versao, reverse=True)
    ordem = ([preferido] if preferido in cand else []) + estaveis + outros
    ordem = list(dict.fromkeys(ordem)) or [preferido or "gemini-flash-latest"]
    lista = ordem[:4]
    if tipo == "texto":
        # por último, a versão leve do próprio Gemini (cota maior) antes de desistir
        lista += [m for m in modelos_gemini("lite") if m not in lista][:2]
    _MODELOS[chave + "-lista"] = lista          # reservas, se o primeiro estiver sobrecarregado
    _MODELOS[chave] = ordem[0]
    log(f"Modelos Gemini ({tipo}): {lista}")
    return ordem[0]


def modelos_gemini(tipo: str = "texto") -> list[str]:
    modelo_gemini(tipo)
    return _MODELOS[f"gemini-{tipo}-lista"]


def modelo_groq() -> str:
    if "groq" in _MODELOS:
        return _MODELOS["groq"]
    preferido = config()["roteiro"].get("modelo_groq", "")
    try:
        r = requests.get("https://api.groq.com/openai/v1/models",
                         headers={"Authorization": f"Bearer {segredo('GROQ_API_KEY')}"}, timeout=60)
        r.raise_for_status()
        nomes = [m["id"] for m in r.json().get("data", []) if m.get("active", True)]
    except Exception as e:
        log(f"Não consegui listar os modelos do Groq: {e}")
        nomes = []
    texto = [n for n in nomes if not re.search(r"whisper|tts|guard|embed|vision|prompt|safeguard|orpheus|playai", n, re.I)]
    escolhido = preferido if preferido in texto else None
    for padrao in (r"gpt-oss-120b", r"llama-4-maverick", r"70b", r"kimi", r"qwen.*32b", r"gpt-oss"):
        if escolhido:
            break
        escolhido = next((n for n in texto if re.search(padrao, n)), None)
    escolhido = escolhido or (texto[0] if texto else preferido)
    _MODELOS["groq"] = escolhido
    log(f"Modelo Groq: {escolhido}")
    return escolhido


def _gemini(prompt: str, sistema: str, json_saida: bool) -> str:
    chave = segredo("GEMINI_API_KEY")
    if not chave:
        raise SemIA("sem GEMINI_API_KEY")
    corpo = {
        "systemInstruction": {"parts": [{"text": sistema}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.8, "maxOutputTokens": 30000},
    }
    if json_saida:
        corpo["generationConfig"]["responseMimeType"] = "application/json"
    erro = ""
    r = None
    for modelo in modelos_gemini("texto"):
        if modelo in _ESGOTADOS:
            continue
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        # pensar pouco: responde em segundos em vez de minutos (e não estoura o tempo)
        corpo_m = json.loads(json.dumps(corpo))
        if not modelo.startswith("gemini-2"):
            corpo_m["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
        try:
            r = requests.post(url, params={"key": chave}, json=corpo_m, timeout=(20, 240))
            if r.status_code == 400 and "thinking" in r.text.lower():
                r = requests.post(url, params={"key": chave}, json=corpo, timeout=(20, 240))
        except requests.Timeout:
            erro = f"Gemini {modelo}: demorou demais"
            log(erro)
            continue
        if r.status_code == 429 and "quota" in r.text.lower() and "day" in r.text.lower():
            _ESGOTADOS.add(modelo)      # cota do dia acabou: nem tenta mais este modelo hoje
        if r.status_code == 200:
            _MODELOS["gemini-usado"] = modelo
            break
        erro = f"Gemini {modelo} {r.status_code}: {r.text[:200]}"
        if r.status_code not in (404, 429, 500, 503):
            raise SemIA(erro)
        log(erro.splitlines()[0])
    else:
        raise SemIA(erro)
    partes = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in partes)


_ESGOTADOS: set[str] = set()

# O Groq grátis limita ~8 mil "tokens por minuto" (pergunta + resposta juntas). Pedidos maiores
# voltam com erro 413. Então: encurta o material de apoio e pede uma resposta que caiba.
_GROQ_LIMITE = 7600


def _tokens(txt: str) -> int:
    return len(txt) // 3 + 1          # estimativa conservadora para português


def _groq(prompt: str, sistema: str, json_saida: bool) -> str:
    chave = segredo("GROQ_API_KEY")
    if not chave:
        raise SemIA("sem GROQ_API_KEY")
    saida = 3800
    espaco = (_GROQ_LIMITE - saida - _tokens(sistema)) * 3
    if len(prompt) > espaco:
        # mantém o começo (instruções) e o fim (pedido final); corta o meio (fontes longas)
        meio = "\n[... material de apoio resumido por limite de tamanho ...]\n"
        prompt = prompt[: int(espaco * 0.7)] + meio + prompt[-int(espaco * 0.3) + len(meio):]
    corpo = {
        "model": modelo_groq(),
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": prompt}],
        "temperature": 0.8,
        "max_tokens": saida,
    }
    if "gpt-oss" in corpo["model"]:
        corpo["reasoning_effort"] = "low"
    if json_saida:
        corpo["response_format"] = {"type": "json_object"}
    for tentativa in range(3):
        r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                          headers={"Authorization": f"Bearer {chave}"}, json=corpo, timeout=300)
        if r.status_code == 200:
            return r.json()["choices"][0]["message"]["content"]
        if r.status_code == 429 and tentativa < 2:      # limite por minuto: espera o minuto virar
            time.sleep(62)
            continue
        break
    raise SemIA(f"Groq {r.status_code}: {r.text[:300]}")


def _gemini_sem_cota() -> bool:
    try:
        return bool(segredo("GEMINI_API_KEY")) is False or set(modelos_gemini("texto")) <= _ESGOTADOS
    except Exception:
        return False


# SO_GEMINI: na véspera o roteiro é escrito só pelo Gemini (a reserva escreve pior); se ele estiver fora,
# a tentativa falha e o robô tenta de novo mais tarde. ULTIMO diz quem respondeu o último pedido.
SO_GEMINI = False
ULTIMO = ""


def perguntar(prompt: str, sistema: str = "Você é um roteirista brasileiro.", json_saida=False,
              tentativas: int = 3):
    """Tenta o Gemini; se falhar (cota, erro), cai para o Groq (exceto em SO_GEMINI). Repete algumas vezes."""
    global ULTIMO
    if not (segredo("GEMINI_API_KEY") or segredo("GROQ_API_KEY")):
        raise SemIA("nenhuma chave de IA configurada (GEMINI_API_KEY / GROQ_API_KEY)")
    erros = []
    for rodada in range(tentativas):
        # O Gemini escreve melhor e mais longo. Quando está sobrecarregado (erro 503), isso costuma
        # passar em poucos minutos: espera e insiste antes de recorrer à reserva.
        for espera in (0, 45, 90, 120):
            if _gemini_sem_cota():
                break
            if espera:
                log(f"Gemini sobrecarregado; espero {espera}s e tento de novo")
                time.sleep(espera)
            try:
                txt = _gemini(prompt, sistema, json_saida)
                res = extrair_json(txt) if json_saida else txt
                ULTIMO = "gemini"
                return res
            except (SemIA, requests.RequestException, KeyError, ValueError) as e:
                erros.append(f"Gemini: {e}")
                log(f"IA Gemini falhou: {str(e)[:200]}")
        if SO_GEMINI:
            continue
        try:
            txt = _groq(prompt, sistema, json_saida)
            res = extrair_json(txt) if json_saida else txt
            ULTIMO = "reserva"
            return res
        except (SemIA, requests.RequestException, KeyError, ValueError) as e:
            erros.append(f"Groq: {e}")
            log(f"IA Groq falhou: {str(e)[:200]}")
        time.sleep(20 * (rodada + 1))
    raise SemIA("Nenhuma IA respondeu:\n" + "\n".join(erros[-6:]))


def extrair_json(txt: str):
    txt = txt.strip()
    txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        pass
    try:   # vírgula sobrando antes de } ou ] (erro comum das IAs)
        return json.loads(re.sub(r",\s*([}\]])", r"\1", txt))
    except json.JSONDecodeError:
        ini = min([i for i in (txt.find("{"), txt.find("[")) if i >= 0], default=0)
        fim = max(txt.rfind("}"), txt.rfind("]")) + 1
        return json.loads(txt[ini:fim])
