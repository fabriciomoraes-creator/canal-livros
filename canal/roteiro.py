"""Pesquisa + bíblia do livro + roteiro em duas partes (livro contado como filme + história real).

Livros longos viram várias partes. Antes de cada parte, a IA relê a "bíblia"
(personagens com ficha visual fixa, cenários e o que já foi contado), para que
personagens e lugares fiquem idênticos do começo ao fim.
"""
from __future__ import annotations

import hashlib

from . import fontes, llm
from .util import LIVROS, config, gravar_json, ler_json, log

PALAVRAS_POR_MINUTO = 140   # ritmo da narração calma de documentário

SISTEMA = """Você é o roteirista-chefe de um canal brasileiro de documentários sobre livros, no estilo
dos melhores canais "dark" do YouTube: narração envolvente, frases curtas, suspense, ganchos,
imagens mentais fortes. Você escreve em português do Brasil natural, falado, sem clichês de IA
(nada de "mergulhar", "jornada transformadora", "no mundo de hoje", "em suma").

REGRAS DE DIREITOS AUTORAIS (obrigatórias):
- Resuma as IDEIAS do livro com palavras e exemplos próprios. NUNCA copie frases ou trechos do livro.
  No máximo cite o título e uma ideia-chave com suas palavras.
- Se o livro for ficção protegida (autor vivo ou morto há menos de 70 anos), NÃO reconte a trama
  com os personagens: explique temas e lições. Só reconte a história com personagens se a obra
  estiver em domínio público.
- Fatos sobre pessoas reais precisam ser verdadeiros e conhecidos. Não invente diálogos de pessoas
  reais como se fossem citações literais.

REGRAS DE ROTEIRO:
- Quem assiste precisa ENTENDER o livro de verdade: as ideias centrais, por que importam e como aplicar.
- Conte como filme: cenas concretas, lugares, pessoas, conflito, virada, consequência.
- Cada cena tem de 25 a 70 palavras de narração e UMA imagem que a ilustra.
- O campo "visual" é um prompt em INGLÊS para gerar a imagem: descreva enquadramento (wide shot,
  close-up, over the shoulder, silhouette), ação, luz e lugar. Não descreva rostos de pessoas reais
  famosas; use silhueta, costas, mãos, plano aberto. Personagens recorrentes entram pelo id."""


def _seed(texto: str) -> int:
    return int(hashlib.sha1(texto.encode()).hexdigest()[:8], 16) % 2_000_000_000


def pesquisar(livro: dict, tema: dict) -> dict:
    prompt = f"""Livro: "{livro['titulo']}" {('de ' + livro['autor']) if livro.get('autor') else ''}.
Tema do canal neste dia: {tema.get('tema')}. Público: {tema.get('publico')}.

1) Faça um dossiê fiel do livro: autor, ano, tese central, 5 a 8 ideias principais (cada uma com
   explicação e um exemplo/caso que o próprio livro usa, contado com suas palavras), estrutura,
   críticas comuns, e 5 lições práticas.
2) Diga se é ficção ou não-ficção e se está em domínio público.
3) Sugira 3 HISTÓRIAS REAIS famosas e bem documentadas (com artigo na Wikipédia em inglês) que
   ilustram as ideias do livro de forma emocionante. Para cada uma: título EXATO do artigo na
   Wikipédia em inglês, e por que se conecta.
Responda em JSON:
{{"autor":"","ano":"","ficcao":false,"dominio_publico":false,"tese":"","ideias":[{{"nome":"","explicacao":"","caso":""}}],
"licoes":[""],"criticas":"","historias":[{{"artigo_wikipedia_en":"","conexao":""}}]}}"""
    return llm.perguntar(prompt, SISTEMA, json_saida=True)


def escolher_historia(dossie: dict) -> dict:
    for h in dossie.get("historias", []):
        art = fontes.artigo(h["artigo_wikipedia_en"])
        if art and len(art["texto"]) > 3000:
            fotos = fontes.fotos_do_artigo(art["titulo"])
            if len(fotos) >= 4:
                log(f"História real: {art['titulo']} ({len(fotos)} fotos livres)")
                return {"artigo": art, "conexao": h["conexao"], "fotos": fotos}
    raise RuntimeError("Nenhuma história real com fontes e fotos livres suficientes.")


def criar_biblia(livro: dict, dossie: dict) -> dict:
    prompt = f"""Crie a BÍBLIA VISUAL deste vídeo sobre "{livro['titulo']}".
Dossiê: {dossie}
Defina os personagens recorrentes da parte do livro (pessoas dos casos contados, ou personagens
ilustrativos como "a gerente" — no máximo 6) e os cenários recorrentes (no máximo 6).
Cada personagem precisa de uma FICHA VISUAL fixa em inglês, bem específica e marcante (idade,
etnia, cabelo, barba, roupa com cores, um acessório marcante), porque ela será repetida em todas
as imagens para manter o personagem igual.
JSON: {{"personagens":[{{"id":"p1","nome":"","papel":"","ficha":"english visual description"}}],
"cenarios":[{{"id":"s1","nome":"","ficha":"english visual description"}}]}}"""
    b = llm.perguntar(prompt, SISTEMA, json_saida=True)
    for p in b.get("personagens", []):
        p["seed"] = _seed(livro["titulo"] + p["id"])
    b["ja_contado"] = []
    return b


def _parte_livro(livro, dossie, biblia, n, total, palavras) -> list[dict]:
    prompt = f"""Escreva a PARTE {n} de {total} do resumo-filme do livro "{livro['titulo']}".
Dossiê do livro: {dossie}
BÍBLIA (use exatamente estes personagens e cenários pelos ids): {biblia['personagens']} {biblia['cenarios']}
O que JÁ foi contado nas partes anteriores (não repita, continue daí): {biblia['ja_contado']}
Tamanho: cerca de {palavras} palavras de narração no total.
{"Comece com um gancho forte nos primeiros 15 segundos (uma cena intrigante), depois apresente o livro e o autor." if n == 1 else "Continue sem reapresentar o livro."}
{"Termine fechando as ideias com as lições práticas e uma ponte para a história real que vem a seguir, sem contá-la ainda." if n == total else "Termine com um gancho para a próxima parte."}
Cada cena tem 3 imagens que se revezam na tela (como num filme): "visual" (plano principal) e
"visuais" (mais 2: por exemplo um close e um detalhe/ângulo diferente), sempre em inglês.
"ambiente" é o efeito animado por cima da cena: "neve", "poeira", "brasas", "chuva", "fumaca" ou "".
JSON: {{"cenas":[{{"capitulo":"título curto do capítulo","narracao":"","visual":"english prompt",
"visuais":["english close-up prompt","english detail prompt"],"ambiente":"poeira",
"personagens":["p1"],"cenario":"s1"}}],"resumo_desta_parte":"3 frases"}}"""
    r = llm.perguntar(prompt, SISTEMA, json_saida=True)
    biblia["ja_contado"].append(r.get("resumo_desta_parte", ""))
    return r["cenas"]


def _parte_historia(livro, dossie, historia, palavras) -> dict:
    fotos = [{"arquivo": f["arquivo"], "descricao": f["descricao"][:150]} for f in historia["fotos"]]
    prompt = f"""Agora escreva a SEGUNDA PARTE do vídeo: a história real "{historia['artigo']['titulo']}",
narrada como documentário, mostrando como ela ilustra as ideias de "{livro['titulo']}".
Conexão: {historia['conexao']}
FONTE (use SÓ fatos desta fonte; não invente números, datas ou falas):
{historia['artigo']['texto'][:25000]}
Fotos reais disponíveis (domínio público/licença livre): {fotos}
Tamanho: cerca de {palavras} palavras. Comece com uma cena forte. No final, amarre a história às
ideias do livro em 3 ou 4 cenas e termine com uma pergunta para o público responder nos comentários
(o convite para se inscrever vem depois, numa tela própria).
Para cada cena indique "foto": nome exato de um arquivo da lista acima que combine, ou "" se nenhuma
combinar (aí a cena usa uma imagem ilustrativa gerada a partir de "visual"). Em "fotos_extra", até 2
outras fotos da lista que também combinem (sem repetir fotos já usadas em outras cenas).
"ambiente": efeito animado por cima ("neve", "poeira", "brasas", "chuva", "fumaca" ou "").
JSON: {{"cenas":[{{"capitulo":"","narracao":"","foto":"File:...","fotos_extra":["File:..."],
"visual":"english prompt","ambiente":"neve"}}]}}"""
    return llm.perguntar(prompt, SISTEMA, json_saida=True)


def _abertura(livro, roteiro) -> dict:
    cenas = [{"id": c["id"], "narracao": c["narracao"][:200]} for p in roteiro["partes"] for c in p["cenas"]]
    prompt = f"""Escreva a ABERTURA do vídeo sobre "{livro['titulo']}" (vem ANTES da vinheta do canal).
Cenas do vídeo: {cenas}
1) "gancho": 2 ou 3 falas curtas (20 a 35 palavras cada) que jogam quem assiste direto no momento
   mais intenso ou intrigante do vídeo (pode ser do livro ou da história real), terminando em suspense.
   Sem "olá", sem apresentar o canal. Cada fala reaproveita a imagem de uma cena: "imagem_de" = id da cena.
2) "livro": UMA fala empolgante (30 a 45 palavras) dizendo que livro vamos explorar, por que ele é
   tão lido e o que a pessoa vai descobrir/ganhar assistindo. Não repita o título no começo da frase.
JSON: {{"gancho":[{{"id":"g1","narracao":"","imagem_de":"c05","ambiente":""}}],"livro":{{"narracao":""}}}}"""
    ab = llm.perguntar(prompt, SISTEMA, json_saida=True)
    for i, g in enumerate(ab.get("gancho", []), 1):
        g["id"] = f"g{i}"
    return ab


def _metadados(livro, roteiro) -> dict:
    texto = " ".join(c["narracao"] for p in roteiro["partes"] for c in p["cenas"])[:12000]
    prompt = f"""Crie os dados de publicação no YouTube para este vídeo sobre "{livro['titulo']}".
Roteiro: {texto}
- "titulo": até 70 caracteres, curioso e honesto (sem clickbait enganoso), com o nome do livro.
- "descricao": 3 parágrafos curtos sobre o vídeo, sem links.
- "tags": 12 tags.
- "cortes": 3 trechos para Shorts. Cada um com "de" e "ate" (ids de cena, contínuos, que somem
  de 35 a 55 segundos ≈ 80 a 130 palavras) e "gancho" (frase curta de até 8 palavras para o topo).
JSON: {{"titulo":"","descricao":"","tags":[],"cortes":[{{"de":"c03","ate":"c05","gancho":""}}]}}"""
    return llm.perguntar(prompt, SISTEMA, json_saida=True)


def gerar(livro: dict, tema: dict, slug_livro: str) -> dict:
    pasta = LIVROS / slug_livro
    cfg = config()["video"]
    minutos = cfg["minutos_alvo"]
    palavras_total = minutos * PALAVRAS_POR_MINUTO
    palavras_livro = int(palavras_total * 0.6)
    palavras_hist = palavras_total - palavras_livro

    dossie = ler_json(pasta / "dossie.json") or pesquisar(livro, tema)
    gravar_json(pasta / "dossie.json", dossie)
    historia = escolher_historia(dossie)
    biblia = ler_json(pasta / "biblia.json") or criar_biblia(livro, dossie)
    gravar_json(pasta / "biblia.json", biblia)

    partes = max(1, round(palavras_livro / 900))   # partes de ~6 minutos
    cenas_livro = []
    for n in range(1, partes + 1):
        log(f"Roteiro: parte {n}/{partes} do livro")
        cenas_livro += _parte_livro(livro, dossie, biblia, n, partes, palavras_livro // partes)
        gravar_json(pasta / "biblia.json", biblia)   # a bíblia guarda o que já foi contado
    log("Roteiro: história real")
    hist = _parte_historia(livro, dossie, historia, palavras_hist)

    roteiro = {
        "livro": {"titulo": livro["titulo"], "autor": dossie.get("autor") or livro.get("autor", ""),
                  "ano": dossie.get("ano", "")},
        "partes": [
            {"tipo": "livro", "nome": "O livro", "cenas": cenas_livro},
            {"tipo": "historia", "nome": historia["artigo"]["titulo"], "cenas": hist["cenas"],
             "fontes": [historia["artigo"]["url"]]},
        ],
    }
    numerar(roteiro)
    try:
        roteiro["abertura"] = _abertura(livro, roteiro)
    except Exception as e:
        log(f"Abertura não gerada ({e}); o vídeo começa direto na vinheta.")
    roteiro.update(_metadados(livro, roteiro))
    gravar_json(pasta / "roteiro.json", roteiro)
    gravar_json(pasta / "fotos_disponiveis.json", historia["fotos"])
    return roteiro


def numerar(roteiro: dict) -> None:
    i = 0
    for parte in roteiro["partes"]:
        for c in parte["cenas"]:
            i += 1
            c["id"] = f"c{i:02d}"
