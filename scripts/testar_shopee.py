"""Diagnóstico da API de afiliados da Shopee: tenta vários formatos de pedido (não mostra as chaves)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import shopee  # noqa: E402

testes = {
    "minimo": '{productOfferV2(keyword:"livro",limit:1){nodes{productName}}}',
    "pagina": '{productOfferV2(keyword:"livro",page:1,limit:1){nodes{productName offerLink}}}',
    "ordem": '{productOfferV2(keyword:"livro pai rico",sortType:2,page:1,limit:3){nodes{productName offerLink sales ratingStar priceMin priceMax shopName}}}',
    "campos": '{productOfferV2(keyword:"livro pai rico",page:1,limit:3){nodes{itemId productName offerLink price sales ratingStar shopName}}}',
    "sem_filtro": '{productOfferV2(page:1,limit:1){nodes{productName}}}',
    "shopee_offer": '{shopeeOfferV2(page:1,limit:1){nodes{offerName}}}',
    "link": 'mutation{generateShortLink(input:{originUrl:"https://shopee.com.br/",subIds:["canal"]}){shortLink}}',
}
for nome, q in testes.items():
    try:
        print(nome, "OK", str(shopee._gql(q))[:400])
    except Exception as e:
        print(nome, "ERRO", str(e)[:300])
