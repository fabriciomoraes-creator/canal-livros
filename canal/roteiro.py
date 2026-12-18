"""Roteiro no padrão Livros em Cena.

  1. Gancho (antes da vinheta): o momento mais intrigante do vídeo.
  2. Apresentação de prestígio do livro: autor, lançamento, sucesso, quem recomenda, curiosidades
     (só fatos das fontes da Wikipédia).
  3. [vinheta]
  4. O LIVRO COMPLETO: o robô monta o mapa do livro inteiro (todas as partes importantes, na ordem)
     e narra seção por seção, como filme, para quem não leu entender de verdade.
  5. [pedido de inscrição do meio, prometendo a parte 2]
  6. A história real: abertura que explica por que vale a pena ficar, a história, e a conexão com o livro.
  7. [pedido de inscrição final]

Antes de cada bloco, a IA relê a "bíblia" (personagens com ficha visual fixa, cenários e o que já
foi contado), para que personagens e lugares fiquem idênticos do começo ao fim.
"""
from __future__ import annotations

import hashlib
import re

from . import fontes, llm
from .util import LIVROS, config, gravar_json, ler_json, log

SISTEMA = """Você é o roteirista-chefe do "Livros em Cena", canal brasileiro de documentários sobre os
livros mais lidos do mundo, contados como cinema. Narração envolvente, frases curtas, suspense,
ganchos, imagens mentais fortes. Português do Brasil natural, falado, sem clichês de IA (nada de
"mergulhar", "jornada transformadora", "no mundo de hoje", "em suma", "vale ressaltar").

DIREITOS AUTORAIS (obrigatório):
- Resuma as IDEIAS do livro com palavras e exemplos próprios. NUNCA copie frases ou trechos do livro.
- Ficção protegida (autor vivo ou morto há menos de 70 anos): não reconte a trama com os personagens;
  explique temas e lições. Só reconte a história com personagens se a obra estiver em domínio público.
- Fatos sobre pessoas reais precisam ser verdadeiros. Não invente números, datas, vendas, prêmios,
  recomendações de famosos nem citações. Se não tiver certeza, não diga.

NARRAÇÃO:
- Quem assiste precisa ENTENDER o livro de verdade, mesmo sem nunca tê-lo lido: profundo, detalhado,
  com as histórias e os exemplos do livro contados por inteiro, e emocionante do começo ao fim.
- Conte como filme: cenas concretas, lugares, pessoas, conflito, virada, consequência.
- Cada cena tem de 30 a 70 palavras de narração.
- A narração é o texto que o locutor LÊ em voz alta. Nunca descreva o vídeo nem fale da produção:
  proibido "a câmera mostra/foca", "a cena", "o narrador", "nesta seção", "o terceiro ponto", "a explicação
  se aprofunda", "vemos na tela". Conte a história e explique as ideias diretamente.

IMAGENS (cada cena tem 3: "visual" + 2 em "visuais", em INGLÊS):
- Mostre LITERALMENTE o que a frase narra: o objeto, a ação, o gesto, o lugar, a emoção daquele
  momento. Nada genérico (proibido: "people in an office", "abstract concept", "person thinking").
- Pense como diretor de fotografia: plano (extreme wide, close-up, over the shoulder, low angle,
  silhouette, macro detail), luz (candlelight, dawn, harsh noon, storm), época e lugar corretos
  (roupas, arquitetura, armas, objetos do período).
- As 3 imagens da cena são 3 planos diferentes do mesmo momento (ex.: plano geral, rosto, detalhe da mão).
- Nunca peça texto, letras, placas ou números escritos na imagem.
- Não desenhe o rosto de pessoas reais famosas; use costas, silhueta, mãos, multidão, plano aberto.
- Personagens recorrentes entram pelo id (a ficha visual deles é adicionada automaticamente)."""

AMBIENTES = '"ambiente": efeito animado por cima ("neve", "poeira", "brasas", "chuva", "fumaca" ou "")'


def _seed(texto: str) -> int:
    return int(hashlib.sha1(texto.encode()).hexdigest()[:8], 16) % 2_000_000_000


def _cfg() -> dict:
    r = config().get("roteiro", {})
    return {"palavras_livro": int(r.get("palavras_livro", 2800)),
            "palavras_historia": int(r.get("palavras_historia", 1000))}


# ------------------------------------------------------------------ pesquisa

def _nota(r: dict) -> int:
    """Tamanho de uma resposta (para escolher a mais completa entre tentativas)."""
    return _palavras(r.get("cenas")) + 50 * len(r.get("mapa") or [])


_META = re.compile(r"\b(a câmera|câmera (?:mostra|foca|desliza|se aproxima)|a cena (?:mostra|reforça)|o narrador|"
                   r"nesta seção|desta seção|da seção|o (?:primeiro|segundo|terceiro|quarto) ponto|"
                   r"a explicação se aprofunda|vemos na tela)\b", re.I)


def _metalinguagem(cenas) -> int:
    """Quantas cenas falam do vídeo em vez de contar a história (sinal de texto mal escrito)."""
    return sum(1 for c in cenas or [] if isinstance(c, dict) and _META.search(str(c.get("narracao", ""))))


def _palavras(cenas) -> int:
    return sum(len(str(c.get("narracao", "")).split()) for c in cenas or [] if isinstance(c, dict))


def _normalizar_cenas(cenas: list) -> list[dict]:
    """Cena tem de ser um objeto com narração; texto solto vira cena (sem visual)."""
    saida = []
    for c in cenas:
        if isinstance(c, str) and c.strip():
            c = {"narracao": c.strip()}
        if isinstance(c, dict) and str(c.get("narracao", "")).strip():
            c["narracao"] = str(c["narracao"]).strip()
            if not isinstance(c.get("visuais"), list):
                c["visuais"] = []
            c["visuais"] = [v for v in c["visuais"] if isinstance(v, str) and v.strip()]
            if not isinstance(c.get("personagens"), list):
                c["personagens"] = []
            saida.append(c)
    return saida


def dividir_cenas_longas(cenas: list[dict], maximo: int = 85, alvo: int = 55) -> list[dict]:
    """Cena longa demais vira várias (cada uma com sua imagem): ninguém merece um minuto na mesma tela."""
    import re as _re
    saida = []
    for c in cenas:
        palavras = str(c.get("narracao", "")).split()
        if len(palavras) <= maximo:
            saida.append(c)
            continue
        frases = _re.split(r"(?<=[.!?…])\s+", c["narracao"].strip())
        pedacos, atual = [], []
        for f in frases:
            if atual and len(" ".join(atual + [f]).split()) > alvo:
                pedacos.append(" ".join(atual))
                atual = []
            atual.append(f)
        if atual:
            pedacos.append(" ".join(atual))
        visuais = [c.get("visual")] + list(c.get("visuais") or [])
        visuais = [v for v in visuais if v] or [""]
        for k, texto in enumerate(pedacos):
            nova = {**c, "narracao": texto}
            nova["visual"] = visuais[k % len(visuais)]
            nova["visuais"] = [v for v in visuais if v != nova["visual"]][:2]
            saida.append(nova)
    return saida


def _pedir(prompt: str, exige: str, tentativas: int = 3, valida=None) -> dict:
    """Pede um JSON à IA e confere se veio no formato certo (às vezes vem uma lista solta
    ou falta a chave principal). Arruma o que dá e, se não der, pede de novo."""
    ultimo = None
    for _ in range(tentativas):
        r = llm.perguntar(prompt, SISTEMA, json_saida=True)
        if isinstance(r, list):
            if len(r) == 1 and isinstance(r[0], dict) and exige in r[0]:
                r = r[0]
            elif r and all(isinstance(x, dict) for x in r) and exige == "cenas":
                r = {"cenas": r}
            else:
                r = {exige: r} if r else {}
        if isinstance(r, dict) and exige == "cenas" and isinstance(r.get("cenas"), list):
            r["cenas"] = _normalizar_cenas(r["cenas"])
            if r["cenas"] and _metalinguagem(r["cenas"]):
                ultimo = ultimo or r
                log(f"Narração falando do vídeo em {_metalinguagem(r['cenas'])} cenas (\"a câmera\", \"a cena\"...); pedindo de novo")
                prompt = prompt + ("\n\nATENÇÃO: a narração é lida pelo locutor. Não escreva \"a câmera\", \"a cena\", "
                                   "\"o narrador\", \"a seção\", \"o ponto\": conte e explique diretamente.")
                continue
            if r["cenas"] and sum(1 for c in r["cenas"] if c.get("visual")) < 0.7 * len(r["cenas"]):
                ultimo = ultimo or r
                log("Resposta da IA sem as descrições de imagem das cenas; pedindo de novo")
                prompt = prompt + "\n\nATENÇÃO: cada cena PRECISA ser um objeto JSON com \"narracao\" e \"visual\"."
                continue
        if isinstance(r, dict) and (r.get(exige) or (exige == "personagens" and exige in r)):
            problema = valida(r) if valida else ""
            if not problema:
                return r
            # guarda a melhor tentativa até agora e pede de novo explicando o que faltou
            if ultimo is None or not isinstance(ultimo, dict) or (valida and _nota(r) > _nota(ultimo)):
                ultimo = r
            log(f"Resposta da IA incompleta ({problema}); pedindo de novo")
            prompt = prompt + f"\n\nATENÇÃO: a resposta anterior veio incompleta: {problema}. Corrija isso."
            continue
        log(f"IA devolveu um formato inesperado (sem '{exige}'); pedindo de novo")
    if valida and isinstance(ultimo, dict) and ultimo.get(exige):
        log("Usando a melhor resposta obtida, mesmo incompleta")
        return ultimo
    raise llm.SemIA(f"a IA não devolveu '{exige}' no formato esperado: {str(ultimo)[:200]}")


def pesquisar(livro: dict, tema: dict, fontes_livro: dict) -> dict:
    textos = "\n\n".join(fontes_livro.get("textos", []))[:40000]
    prompt = f"""Livro: "{livro['titulo']}" {('de ' + livro['autor']) if livro.get('autor') else ''}.
Tema do canal neste dia: {tema.get('tema', '')}. Público: {tema.get('publico', '')}.

FONTES (Wikipédia) sobre o livro e o autor:
{textos or '(sem fontes encontradas)'}

Monte o dossiê do livro:
1) "ficha" para a apresentação de prestígio. Use SÓ fatos das fontes acima ou extremamente conhecidos;
   se não souber, deixe "" ou lista vazia. NÃO invente vendas, editoras, datas nem famosos.
   - autor_bio: quem é o autor, em 2 ou 3 frases marcantes.
   - lancamento: quando e onde o livro foi escrito/lançado (e editora original, se constar).
   - no_brasil: editora/ano no Brasil, se constar nas fontes.
   - impacto: vendas, traduções, listas de mais vendidos, influência.
   - quem_recomenda: pessoas/instituições conhecidas que usam ou recomendam o livro (só se constar).
   - curiosidades: 2 a 4 curiosidades surpreendentes.
2) "mapa": o livro INTEIRO dividido em 10 a 16 seções (livros grandes e densos merecem mais seções), na ordem do livro, cobrindo TODOS os capítulos,
   ideias e viradas: quem assistir precisa sair sabendo o livro inteiro, sem lacunas. Se o livro é uma
   lista (leis, regras, hábitos, princípios, estratagemas...), agrupe os itens em seções e NOMEIE CADA
   ITEM nos "pontos" (ex.: as 48 leis distribuídas em 12 seções, 4 leis por seção, todas citadas).
   Para cada seção: titulo (curto, de capítulo de filme), essencia (o que o leitor precisa entender),
   pontos (3 a 6 ideias/itens concretos), exemplo (um caso ou imagem que o próprio livro usa, contado
   com suas palavras), por_que_importa (aplicação hoje).
3) "licoes": as 5 lições práticas mais importantes.
4) Diga se é ficção e se está em domínio público.
5) "historias": 3 HISTÓRIAS REAIS famosas, grandiosas e bem documentadas (com artigo na Wikipédia em
   inglês) que provam as ideias CENTRAIS do livro na vida real. Prefira, nesta ordem: um caso que o
   próprio livro conta ou que envolve os protagonistas do livro; um episódio histórico clássico (batalha,
   império, descoberta, grande empresa, grande virada); uma trajetória célebre diretamente ligada à tese.
   NUNCA: crimes ou tragédias envolvendo pessoas comuns, casos policiais, fatos muito recentes ou
   celebridades sem ligação clara com o livro. Título EXATO do artigo em inglês e a conexão concreta.
JSON: {{"autor":"","ano":"","ficcao":false,"dominio_publico":false,"tese":"",
"ficha":{{"autor_bio":"","lancamento":"","no_brasil":"","impacto":"","quem_recomenda":[],"curiosidades":[]}},
"mapa":[{{"titulo":"","essencia":"","pontos":[""],"exemplo":"","por_que_importa":""}}],
"licoes":[""],"historias":[{{"artigo_wikipedia_en":"","conexao":""}}]}}"""
    d = _pedir(prompt, "mapa", valida=lambda r: "" if len(r.get("mapa") or []) >= 10 else
               f"o mapa tem só {len(r.get('mapa') or [])} seções; precisa de 10 a 14 cobrindo o livro inteiro")
    d["fontes_livro"] = fontes_livro.get("urls", [])
    return d


def escolher_historia(dossie: dict) -> dict:
    """1ª escolha: história com bom artigo e 4+ fotos livres. Se nenhuma tiver fotos (ex.: empresas,
    cujas fotos costumam ter direitos), fica com a de melhor artigo e as imagens viram recriações."""
    candidatas = []
    for h in dossie.get("historias", []):
        titulo = str(h.get("artigo_wikipedia_en", "")).replace("_", " ").strip()
        if not titulo:
            continue
        art = fontes.artigo(titulo) or fontes.buscar_artigo(titulo)
        if not art or len(art.get("texto", "")) < 2000:
            continue
        fotos = fontes.fotos_do_artigo(art["titulo"])
        if len(fotos) >= 4 and len(art["texto"]) > 3000:
            log(f"História real: {art['titulo']} ({len(fotos)} fotos livres)")
            return {"artigo": art, "conexao": h.get("conexao", ""), "fotos": fotos}
        candidatas.append((len(fotos), len(art["texto"]), art, h, fotos))
    if candidatas:
        _, _, art, h, fotos = max(candidatas, key=lambda c: (c[0], c[1]))
        log(f"História real: {art['titulo']} ({len(fotos)} fotos livres; o resto em recriação ilustrativa)")
        return {"artigo": art, "conexao": h.get("conexao", ""), "fotos": fotos}
    raise RuntimeError("Nenhuma história real com artigo na Wikipédia encontrada.")


def criar_biblia(livro: dict, dossie: dict) -> dict:
    prompt = f"""Crie a BÍBLIA VISUAL deste vídeo sobre "{livro['titulo']}".
Mapa do livro: {dossie.get('mapa')}
Defina os personagens recorrentes da parte do livro (pessoas dos casos contados, o próprio autor em
recriação, ou personagens ilustrativos — no máximo 6) e os cenários recorrentes (no máximo 6), com
época e lugar corretos.
Cada personagem precisa de uma FICHA VISUAL fixa em inglês, bem específica e marcante (idade, etnia,
cabelo, barba, roupa da época com cores, um acessório marcante), porque será repetida em todas as
imagens para manter o personagem igual.
JSON: {{"personagens":[{{"id":"p1","nome":"","papel":"","ficha":"english visual description"}}],
"cenarios":[{{"id":"s1","nome":"","ficha":"english visual description"}}]}}"""
    b = _pedir(prompt, "personagens")
    # às vezes a IA devolve só nomes (texto) em vez de fichas: transforma em fichas mínimas
    for chave, prefixo in (("personagens", "p"), ("cenarios", "s")):
        itens = []
        for i, x in enumerate(b.get(chave) or [], 1):
            if isinstance(x, str):
                x = {"id": f"{prefixo}{i}", "nome": x, "ficha": x}
            if isinstance(x, dict):
                x.setdefault("id", f"{prefixo}{i}")
                x.setdefault("nome", x["id"])
                x.setdefault("ficha", x.get("nome", ""))
                itens.append(x)
        b[chave] = itens
    for p in b["personagens"]:
        p["seed"] = _seed(livro["titulo"] + p["id"])
    b["ja_contado"] = []
    return b


# ------------------------------------------------------------------ parte 1: o livro completo
def _bloco_livro(livro, dossie, biblia, secoes, ini, total, palavras_por_secao, ultimo) -> list[dict]:
    lista = [{"n": ini + i + 1, **s} for i, s in enumerate(secoes)]
    prompt = f"""Escreva as seções {ini + 1} a {ini + len(secoes)} (de {total}) do FILME do livro "{livro['titulo']}".
Tese do livro: {dossie.get('tese')}
MAPA COMPLETO (para você saber o que vem antes e depois): {[s.get('titulo') for s in dossie.get('mapa', [])]}
SEÇÕES DESTE BLOCO (narre todas, na ordem): {lista}
BÍBLIA (use exatamente estes personagens e cenários pelos ids): {biblia['personagens']} {biblia['cenarios']}
O que JÁ foi contado (não repita, continue daí): {biblia['ja_contado'][-4:]}

Para CADA seção, NO MÍNIMO {palavras_por_secao} palavras de narração (soma das cenas). Se a seção tiver
muito conteúdo (vários itens, histórias, viradas), use quantas palavras forem necessárias (até o dobro):
profundidade vale mais que pressa. Nesta ordem natural:
- uma cena dramatizada que coloca quem assiste dentro da ideia (pessoas, lugar, tensão);
- a explicação clara da ideia do livro, com os pontos importantes, como se ensinasse um amigo;
- o exemplo que o próprio livro usa, contado com suas palavras;
- por que isso importa hoje (uma aplicação concreta).
Explique TODOS os "pontos" da seção, um por um, com profundidade: quem assiste tem que entender cada
item mesmo sem ter lido o livro. Não resuma em uma frase o que merece um parágrafo.
Faça transições suaves entre as seções. Sem despedidas, sem pedir inscrição, sem "neste capítulo".
{"Esta é a ÚLTIMA parte do livro: termine com uma recapitulação curta e marcante das grandes lições (3 a 5 frases). Não fale da segunda parte do vídeo." if ultimo else ""}
{AMBIENTES}.
Em cada cena, "secao" é o número da seção.
JSON: {{"cenas":[{{"secao":{ini + 1},"narracao":"","visual":"english prompt","visuais":["english prompt","english prompt"],
"ambiente":"","personagens":["p1"],"cenario":"s1"}}],"resumo_do_bloco":"3 frases"}}"""
    minimo = int(palavras_por_secao * len(secoes) * 0.8)
    r = _pedir(prompt, "cenas", tentativas=2, valida=lambda r: "" if _palavras(r.get("cenas")) >= minimo else
               f"a narração somou {_palavras(r.get('cenas'))} palavras; precisa de pelo menos "
               f"{palavras_por_secao * len(secoes)}, aprofundando cada ponto")
    for c in r["cenas"]:
        if isinstance(c, dict):
            c["_ia"] = llm.ULTIMO
    biblia["ja_contado"].append(r.get("resumo_do_bloco", ""))
    return r["cenas"]


def parte_livro(livro, dossie, biblia, palavras, pasta=None) -> list[dict]:
    mapa = dossie.get("mapa") or [{"titulo": i.get("nome", ""), "essencia": i.get("explicacao", ""),
                                   "exemplo": i.get("caso", "")} for i in dossie.get("ideias", [])]
    dossie["mapa"] = mapa
    por_secao = max(260, palavras // max(1, len(mapa)))
    # uma seção por pedido: respostas menores saem mais completas e cabem em qualquer IA de reserva.
    # Cada seção pronta fica guardada; se a produção cair, a próxima tentativa continua de onde parou.
    feitas = (ler_json(pasta / "secoes.json") if pasta else None) or {}
    cenas = []
    for ini, secao in enumerate(mapa):
        chave = str(ini + 1)
        if chave not in feitas:
            log(f"Roteiro: livro, seção {ini + 1} de {len(mapa)}: {secao.get('titulo', '')}")
            novas = _bloco_livro(livro, dossie, biblia, [secao], ini, len(mapa), por_secao, ini + 1 >= len(mapa))
            for c in novas:
                c["capitulo"] = secao.get("titulo", "")
            feitas[chave] = novas
            if pasta:
                gravar_json(pasta / "secoes.json", feitas)
                gravar_json(pasta / "biblia.json", biblia)
        cenas += feitas[chave]
    cenas = dividir_cenas_longas(_normalizar_cenas(cenas))
    log(f"Roteiro: livro com {_palavras(cenas)} palavras em {len(mapa)} seções, {len(cenas)} cenas")
    return cenas


# ------------------------------------------------------------------ parte 2: história real
def parte_historia(livro, dossie, historia, palavras) -> dict:
    fotos = [{"arquivo": f["arquivo"], "descricao": f["descricao"][:150]} for f in historia["fotos"]]
    prompt = f"""Escreva a SEGUNDA PARTE do vídeo: a história real "{historia['artigo']['titulo']}",
narrada como documentário, provando na vida real as ideias de "{livro['titulo']}".
Lições do livro: {dossie.get('licoes')}
Conexão: {historia['conexao']}
FONTE (use SÓ fatos desta fonte; não invente números, datas ou falas):
{historia['artigo']['texto'][:25000]}
Fotos reais disponíveis (domínio público/licença livre): {fotos}
Tamanho: NO MÍNIMO {palavras} palavras de narração (soma das cenas), em 18 a 35 cenas; se a fonte for rica,
use mais, para percorrer a história inteira com calma. Ela tem de EMOCIONAR: pessoas reais, o que estava em
jogo, o medo, a aposta, o preço pago, a virada. Estrutura:
1) ABERTURA DA HISTÓRIA (2 ou 3 cenas): por que essa história é fascinante e o que ela tem a ver com o
   livro, sem contar o final; quem assiste precisa pensar "eu preciso ver isso".
2) A HISTÓRIA, como filme: personagens, contexto, tensão, virada, desfecho.
3) A CONEXÃO (3 ou 4 cenas): mostre, ponto por ponto, onde as ideias do livro aparecem na história.
4) Última cena: uma pergunta para o público responder nos comentários.
Não peça inscrição (vem depois, numa tela própria).
Para cada cena: "foto" = nome exato de um arquivo da lista que combine (ou "" para imagem ilustrativa
a partir de "visual"); "fotos_extra" = até 2 outras fotos da lista que combinem, sem repetir fotos.
O primeiro item de cada um dos 4 blocos leva "capitulo" com um título curto; os outros, "".
{AMBIENTES}.
"titulo_pt": nome curto e forte da história em português (ex.: "A Batalha de Canas").
JSON: {{"titulo_pt":"","cenas":[{{"capitulo":"","narracao":"","foto":"File:...","fotos_extra":["File:..."],
"visual":"english prompt","ambiente":""}}]}}"""
    minimo = int(palavras * 0.8)
    return _pedir(prompt, "cenas", tentativas=2, valida=lambda r: "" if _palavras(r.get("cenas")) >= minimo else
                  f"a narração somou {_palavras(r.get('cenas'))} palavras; precisa de pelo menos {palavras}, "
                  "contando a história com mais detalhes, contexto e tensão")


# ------------------------------------------------------------------ abertura
def abertura(livro, dossie, roteiro, tem_foto_autor: bool) -> dict:
    cenas = [{"id": c["id"], "narracao": c["narracao"][:160]} for p in roteiro["partes"] for c in p["cenas"]]
    prompt = f"""Escreva a ABERTURA do vídeo sobre "{livro['titulo']}", de {roteiro['livro'].get('autor', '')}.
Cenas do vídeo: {cenas}
FICHA DO LIVRO (só use estes fatos; o que estiver vazio, não mencione): {dossie.get('ficha')}

1) "gancho" (vem antes da vinheta): 2 ou 3 falas curtas (20 a 35 palavras cada) que jogam quem assiste
   direto no momento mais intenso ou intrigante do vídeo, terminando em suspense. Sem "olá", sem
   apresentar o canal. Cada fala reaproveita a imagem de uma cena: "imagem_de" = id da cena.
2) "apresentacao" (logo depois do gancho): a APRESENTAÇÃO DE PRESTÍGIO do livro, em 4 a 6 falas
   (25 a 40 palavras cada, total de 130 a 200 palavras). Objetivo: quem assiste pensa "esse livro é
   gigante, eu PRECISO ver esse filme". Nesta ordem, usando só fatos da ficha:
   - o título e o autor, com peso;
   - quem é o autor (algo marcante da vida dele);
   - quando e como o livro surgiu, e (se houver na ficha) a edição brasileira;
   - o tamanho do sucesso: vendas, traduções, influência, quem recomenda ou usa;
   - uma curiosidade surpreendente;
   - a promessa: o que você vai entender até o fim deste filme, e que depois vem uma história real que
     prova tudo isso.
   Para cada fala, "visual" em inglês mostrando aquilo que ela diz (época, lugar, objetos). {"Na fala sobre o autor, use \"foto_autor\": true (temos uma imagem real dele ou da obra)." if tem_foto_autor else ""}
JSON: {{"gancho":[{{"id":"g1","narracao":"","imagem_de":"c05","ambiente":""}}],
"apresentacao":[{{"narracao":"","visual":"english prompt","foto_autor":false,"ambiente":""}}]}}"""
    ab = _pedir(prompt, "gancho")
    for i, g in enumerate(ab.get("gancho", []), 1):
        g["id"] = f"g{i}"
    for i, a in enumerate(ab.get("apresentacao", []), 1):
        a["id"] = f"a{i}"
    if ab.get("apresentacao"):
        ab["apresentacao"][0]["capa"] = True     # a primeira fala aparece com o título do livro na tela
    return ab


def metadados(livro, roteiro) -> dict:
    texto = " ".join(c["narracao"] for p in roteiro["partes"] for c in p["cenas"])[:14000]
    prompt = f"""Crie os dados de publicação no YouTube para este vídeo sobre "{livro['titulo']}".
Roteiro: {texto}
- "titulo": até 70 caracteres, COMEÇANDO pelo nome exato do livro (é o que as pessoas digitam na busca),
  seguido de ":" e uma promessa curiosa e honesta (sem clickbait enganoso).
  Ex.: "Pai Rico, Pai Pobre: o que a escola nunca te ensinou sobre dinheiro".
- "descricao": 3 parágrafos curtos sobre o vídeo (o livro completo + a história real), sem links. A 1ª frase
  diz com naturalidade que é o resumo completo do livro, com o nome do livro e do autor (ajuda na busca).
- "tags": 15 tags, começando pelas buscas reais: "resumo do livro <nome>", "<nome> resumo", "<nome>",
  "<autor>", "<nome> audiobook resumo"; depois o tema.
- "comentario": o comentário que o canal fixa logo depois de publicar: 2 a 4 frases, tom de conversa,
  uma pergunta instigante sobre o livro ou a história real que dê vontade de responder (sem pedir like).
- "miniaturas": 3 conceitos DIFERENTES de capa (thumbnail) que dão vontade irresistível de clicar,
  sem mentir. Cada um com: "texto" (2 a 4 palavras em português IMPECÁVEL, impactantes, que não repetem
  o título; confira concordância de gênero e número: "O REI", "OS SEGREDOS", nunca "O REIS"),
  "destaque" (a palavra mais forte do texto, que fica amarela) e "visual" (prompt em INGLÊS para a
  imagem da capa: UM assunto forte e dramático em close ou plano médio — um rosto com emoção intensa,
  um objeto icônico, um momento decisivo —, alto contraste, luz cinematográfica, o assunto ocupando o
  LADO DIREITO e o lado esquerdo escuro e vazio para o texto, sem nenhum texto na imagem).
- "shorts": 3 Shorts de cerca de 1 minuto e meio (85 a 100 segundos), cada um um MINI-ROTEIRO próprio
  (210 a 250 palavras), com começo, meio e fim:
  1ª frase = gancho fortíssimo (pergunta ou fato chocante); depois a revelação mais interessante do
  livro ou da história, contada de um jeito completo e satisfatório; última frase = convite natural para
  o filme completo no canal (ex.: "O filme completo, com o livro inteiro e a história real, está no
  canal. Toque no link aqui embaixo."). Cada um com "gancho" (até 7 palavras para o topo da tela),
  "narracao" e os dados para publicar o Short: "titulo" (até 80 caracteres, curioso, com o nome do livro,
  terminando com #shorts),
  "descricao" (2 ou 3 frases que contam o essencial sem entregar tudo + "🎬 O filme completo, com o livro
  inteiro e a história real, está no canal Livros em Cena." + 5 hashtags) e "tags" (10 tags, incluindo "shorts").
JSON: {{"titulo":"","descricao":"","tags":[],"comentario":"",
"miniaturas":[{{"texto":"","destaque":"","visual":"english prompt"}}],
"shorts":[{{"gancho":"","narracao":"",
"titulo":"","descricao":"","tags":[]}}]}}"""
    def _shorts_ok(r):
        curtos = [len(str(x.get("narracao", "")).split()) for x in r.get("shorts") or [] if isinstance(x, dict)]
        if len(curtos) < 3 or min(curtos) < 180:
            return (f"os Shorts precisam de 210 a 250 palavras de narração cada (vieram {curtos}); "
                    "conte com mais detalhes")
        return ""
    meta = _pedir(prompt, "titulo", valida=_shorts_ok)
    return revisar_textos(meta)


def revisar_textos(meta: dict) -> dict:
    """Revisão de português dos textos que aparecem escritos (título e capas): erro ali é fatal."""
    textos = {"titulo": meta.get("titulo", ""),
              "miniaturas": [{"texto": m.get("texto", ""), "destaque": m.get("destaque", "")}
                             for m in meta.get("miniaturas", [])],
              "shorts": [{"gancho": s.get("gancho", "")} for s in meta.get("shorts", [])]}
    prompt = f"""Você é revisor de português do Brasil. Corrija SÓ erros de ortografia, acentuação,
concordância (gênero e número) e regência nestes textos de capa e título de vídeo. Não mude o sentido,
não troque palavras corretas, mantenha maiúsculas como estão e o tamanho parecido. "destaque" precisa
ser uma palavra que aparece no "texto".
Textos: {textos}
Responda no MESMO formato JSON, com os textos corrigidos."""
    try:
        r = _pedir(prompt, "titulo", tentativas=2)
    except Exception as e:
        log(f"Revisão de português não feita ({e})")
        r = {}
    if r.get("titulo"):
        meta["titulo"] = r["titulo"]
    for m, c in zip(meta.get("miniaturas", []), r.get("miniaturas") or []):
        if isinstance(c, dict) and c.get("texto"):
            m["texto"], m["destaque"] = c["texto"], c.get("destaque") or m.get("destaque", "")
    for s, c in zip(meta.get("shorts", []), r.get("shorts") or []):
        if isinstance(c, dict) and c.get("gancho"):
            s["gancho"] = c["gancho"]
    for m in meta.get("miniaturas", []):     # o destaque tem de estar no texto, senão pinta a última palavra
        palavras = m.get("texto", "").split()
        if palavras and m.get("destaque", "").upper() not in [p.upper().strip(".,!?") for p in palavras]:
            m["destaque"] = palavras[-1].strip(".,!?")
    return meta


# ------------------------------------------------------------------ principal
def gerar(livro: dict, tema: dict, slug_livro: str) -> dict:
    pasta = LIVROS / slug_livro
    cfg = _cfg()

    fontes_livro = ler_json(pasta / "fontes_livro.json")
    if not fontes_livro:
        log("Pesquisando o livro e o autor na Wikipédia...")
        fontes_livro = fontes.fontes_do_livro(livro["titulo"], livro.get("autor", ""))
        gravar_json(pasta / "fontes_livro.json", fontes_livro)
    dossie = ler_json(pasta / "dossie.json") or pesquisar(livro, tema, fontes_livro)
    gravar_json(pasta / "dossie.json", dossie)
    historia = escolher_historia(dossie)
    biblia = ler_json(pasta / "biblia.json") or criar_biblia(livro, dossie)
    gravar_json(pasta / "biblia.json", biblia)

    cenas_livro = parte_livro(livro, dossie, biblia, cfg["palavras_livro"], pasta)
    gravar_json(pasta / "biblia.json", biblia)
    log("Roteiro: história real")
    # história rica (artigo longo) ganha mais tempo: até ~2x
    tam = len(historia["artigo"].get("texto", ""))
    palavras_hist = int(cfg["palavras_historia"] * (1.8 if tam > 40000 else 1.4 if tam > 20000 else 1.0))
    hist = parte_historia(livro, dossie, historia, palavras_hist)
    for c in hist["cenas"]:
        c["_ia"] = llm.ULTIMO
    hist["cenas"] = dividir_cenas_longas(hist["cenas"])

    roteiro = {
        "livro": {"titulo": livro["titulo"], "autor": dossie.get("autor") or livro.get("autor", ""),
                  "ano": dossie.get("ano", "")},
        "partes": [
            {"tipo": "livro", "nome": "O livro", "cenas": cenas_livro},
            {"tipo": "historia", "nome": historia["artigo"]["titulo"], "cenas": hist["cenas"],
             "fontes": [historia["artigo"]["url"]], "titulo_cartao": hist.get("titulo_pt") or historia["artigo"]["titulo"]},
        ],
        "fontes_livro": dossie.get("fontes_livro", []),
    }
    numerar(roteiro)
    try:
        roteiro["abertura"] = abertura(livro, dossie, roteiro, bool(fontes_livro.get("fotos_autor")))
    except Exception as e:
        if llm.SO_GEMINI:
            raise
        log(f"Abertura não gerada ({e}); o vídeo começa direto na vinheta.")
    roteiro.update(metadados(livro, roteiro))
    total = sum(len(c["narracao"].split()) for p in roteiro["partes"] for c in p["cenas"]) or 1
    reserva = sum(len(c["narracao"].split()) for p in roteiro["partes"] for c in p["cenas"] if c.get("_ia") == "reserva")
    roteiro["autoria"] = {"reserva_pct": round(100 * reserva / total)}
    gravar_json(pasta / "roteiro.json", roteiro)
    gravar_json(pasta / "fotos_disponiveis.json", historia["fotos"])
    gravar_json(pasta / "fotos_autor.json", fontes_livro.get("fotos_autor", []))
    return roteiro


def numerar(roteiro: dict) -> None:
    i = 0
    for parte in roteiro["partes"]:
        for c in parte["cenas"]:
            i += 1
            c["id"] = f"c{i:02d}"
