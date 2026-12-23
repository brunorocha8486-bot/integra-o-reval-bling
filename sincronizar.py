import os
import re
import json
import time
import base64
import hashlib
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

REVAL_BASE = "https://" + "api.reval.net/api"
BLING_BASE = "https://" + "api.bling.com.br/Api/v3"

REVAL_USER = os.environ.get("REVAL_USER", "")
REVAL_PASS = os.environ.get("REVAL_PASS", "")
BLING_CLIENT_ID = os.environ.get("BLING_CLIENT_ID", "")
BLING_CLIENT_SECRET = os.environ.get("BLING_CLIENT_SECRET", "")
BLING_AUTH_CODE = os.environ.get("BLING_AUTH_CODE", "")

TOKEN_FILE = "bling_tokens.json"
CACHE_ESTOQUE_FILE = "estoque_cache.json"
ESTADO_NCM_FILE = "ncm_verificados.json"
FOTOS_BLING_FILE = "fotos_enviadas_bling.json"
CACHE_FOTOS_DIR = "fotos"
CACHE_FOTOS_INDEX = os.path.join(CACHE_FOTOS_DIR, "index.json")

NCM_PADRAO = "9503.00.99"
ORIGEM_PADRAO = 0
CONDICAO_PADRAO = 1  # 1 = Novo (0 = Nao especificado, 2 = Usado)
SALDO_DISPONIVEL = 5
ESTOQUE_PAUSA_LIMITE = 15

# Regras de brinquedos (do prin.py)
CATEGORIA_BRINQUEDO_ID = 14913921
CAMPOS_CUSTOM_BRINQUEDO = [
    {"idCampoCustomizado": 14745414, "valor": 370432159},
    {"idCampoCustomizado": 14745417, "valor": "NÃ£o se aplica"},
    {"idCampoCustomizado": 14800000, "valor": "NÃ£o se aplica"},
    {"idCampoCustomizado": 14800004, "valor": "NÃ£o se aplica"},
]
PALAVRAS_BRINQUEDO = [
    "JOGO", "BRINQUEDO", "BONECO", "PELUCIA", "MINIATURA", "ACTION FIGURE",
    "BICICLETA", "TRICICLO", "VELOTROL", "SKATE", "BOLA", "PETECA", "PIPA",
    "RAQUETE", "PATINETE", "BLOCOS", "LEGO", "SLIME", "AMOEBAS", "AMOEBA",
    "PISTA", "COZINHA INFANTIL", "FERREMENTAS INFANTIL", "CUBO MAGICO",
    "XADREZ", "DAMA", "KIT MEDICO", "IOIO", "BONECA", "CARRINHO",
    "MASSA DE MODELAR", "MASSA PARA MODELAR", "MASSINHA",
    "QUEBRA-CABECA", "QUEBRA CABECA", "DOMINO", "BARALHO", "PUZZLE",
]
PALAVRAS_RADIO = [
    "BLUETOOTH", "BLUET.", "WIFI", "WI-FI", "CONTROLE", "RADIO", "PILHA", "BATERIA",
]

# Limites enxutos para economizar minutos no GitHub Actions
LIMITE_NOVOS_POR_RODADA = 50
LIMITE_PUT_POR_RODADA = 50
LIMITE_FOTOS_EXISTENTES_POR_RODADA = int(os.environ.get("LIMITE_FOTOS_EXISTENTES_POR_RODADA", "50"))
MAX_BUSCAS_FOTO_POR_RODADA = int(os.environ.get("MAX_BUSCAS_FOTO_POR_RODADA", "50"))
MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "360"))
SALVAR_FOTOS_NO_DISCO = os.environ.get("SALVAR_FOTOS_NO_DISCO", "0").strip() == "1"


def carregar_json(caminho, padrao):
    if not os.path.exists(caminho):
        return padrao
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return padrao


def salvar_json(caminho, dados):
    pasta = os.path.dirname(caminho)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)


def parse_preco(valor):
    if valor is None:
        return 0.0
    if isinstance(valor, (int, float)):
        return float(valor)
    txt = str(valor).replace("R$", "").replace(".", "").replace(",", ".").strip()
    try:
        return float(txt)
    except Exception:
        return 0.0


def calcular_preco_venda(preco_custo):
    embalagem = 1.50
    seguranca_cpf = 3.00
    margem_liquida = 0.15

    preco_venda = (preco_custo + 4.50 + seguranca_cpf + embalagem) / (1.0 - 0.20 - margem_liquida)
    if preco_venda >= 80.0:
        preco_venda = (preco_custo + 16.00 + seguranca_cpf + embalagem) / (1.0 - 0.14 - margem_liquida)
    if preco_venda >= 100.0:
        preco_venda = (preco_custo + 20.00 + seguranca_cpf + embalagem) / (1.0 - 0.14 - margem_liquida)
    if preco_venda >= 200.0:
        preco_venda = (preco_custo + 26.00 + seguranca_cpf + embalagem) / (1.0 - 0.14 - margem_liquida)
    return round(preco_venda * 1.065, 2)


def montar_nome_produto(item, sku):
    tipo_nome = str(item.get("nome") or "").strip()
    desc_base = str(item.get("descricao") or item.get("titulo") or f"Produto {sku}").strip()
    marca_txt = str(item.get("marca") or "").strip()

    if tipo_nome and tipo_nome.upper() not in desc_base.upper():
        nome = f"{tipo_nome} {desc_base}"
    else:
        nome = desc_base
    if marca_txt and marca_txt.upper() not in nome.upper():
        nome = f"{nome} {marca_txt}"
    nome = " ".join(nome.split()).strip()

    qtd_emb = int(parse_preco(item.get("embalagem") or item.get("qtdeEmbalagem") or item.get("fator") or 1))
    if qtd_emb > 1 and str(qtd_emb) not in nome:
        sufixo = f" - C/ {qtd_emb} UN"
        nome = f"{nome[: 120 - len(sufixo)]}{sufixo}"
    return nome[:120]


def req_bling(session, method, url, **kwargs):
    kwargs.setdefault("timeout", 20)
    tentativas = 0
    while True:
        try:
            r = session.request(method, url, **kwargs)
        except requests.RequestException:
            tentativas += 1
            if tentativas >= 4:
                raise
            time.sleep(min(2.0 * tentativas, 8.0))
            continue

        if r.status_code == 429 and tentativas < 6:
            tentativas += 1
            time.sleep(min(2.0 * tentativas, 10.0))
            continue
        return r


def get_bling_token():
    auth_str = f"{BLING_CLIENT_ID}:{BLING_CLIENT_SECRET}"
    b64_auth = base64.b64encode(auth_str.encode()).decode()
    headers = {
        "Authorization": f"Basic {b64_auth}",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "1.0",
    }

    tokens = carregar_json(TOKEN_FILE, {})
    if tokens.get("refresh_token"):
        r = requests.post(
            f"{BLING_BASE}/oauth/token",
            headers=headers,
            data={"grant_type": "refresh_token", "refresh_token": tokens.get("refresh_token")},
            timeout=25,
        )
        if r.status_code == 200:
            new_tokens = r.json()
            salvar_json(TOKEN_FILE, new_tokens)
            return new_tokens.get("access_token")

    if not BLING_AUTH_CODE:
        raise Exception("Token do Bling expirado/ausente e BLING_AUTH_CODE nao configurado.")

    r = requests.post(
        f"{BLING_BASE}/oauth/token",
        headers=headers,
        data={"grant_type": "authorization_code", "code": BLING_AUTH_CODE},
        timeout=25,
    )
    if r.status_code != 200:
        raise Exception(f"Falha ao obter token inicial do Bling: {r.text}")

    new_tokens = r.json()
    salvar_json(TOKEN_FILE, new_tokens)
    return new_tokens.get("access_token")


def get_reval_token():
    r = requests.get(
        f"{REVAL_BASE}/get-token",
        params={"username": REVAL_USER, "password": REVAL_PASS},
        verify=False,
        timeout=30,
    )
    if r.status_code != 200:
        raise Exception(f"Erro ao autenticar na Reval: {r.text}")
    data = r.json()
    if isinstance(data, str):
        return data
    return data.get("token") or data.get("access_token") or str(data)


def get_reval_products(reval_token):
    headers = {"Authorization": f"Bearer {reval_token}"}
    r = requests.get(
        f"{REVAL_BASE}/produto/get-all-tabela",
        headers=headers,
        params={"usuario": REVAL_USER},
        timeout=60,
        verify=False,
    )
    if r.status_code == 200 and r.text.strip():
        resp = r.json()
        return resp.get("models") if isinstance(resp, dict) else resp
    return []


def gerar_links_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
    repo = os.getenv("GITHUB_REPOSITORY", "")

    url_img = item.get("urlImagem") or item.get("imagem") or item.get("foto")
    if isinstance(url_img, str) and url_img.startswith("http"):
        externas.append({"link": url_img})

    chave_sku = f"sku_{sku}"
    if SALVAR_FOTOS_NO_DISCO and cache_fotos.get(chave_sku):
        for nome_arq in cache_fotos[chave_sku]:
            caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
            link = f"https://raw.githubusercontent.com/{repo}/main/fotos/{nome_arq}" if repo else ""
            if os.path.exists(caminho) and link and not any(e.get("link") == link for e in externas):
                externas.append({"link": link})
        if externas:
            return externas

    if contador_fotos["buscas"] >= MAX_BUSCAS_FOTO_POR_RODADA:
        return externas

    contador_fotos["buscas"] += 1
    try:
        r = requests.get(
            f"{REVAL_BASE}/imagem/get-all-imagem",
            headers=headers_rev,
            params={"produto": sku},
            timeout=10,
            verify=False,
        )
        if r.status_code == 200 and r.text.strip():
            dados = r.json()
            if isinstance(dados, dict) and dados.get("arquivo"):
                lista = [dados]
            elif isinstance(dados, list):
                lista = dados
            else:
                lista = dados.get("models") or dados.get("data") or []

            nomes_salvos = []
            for idx, img in enumerate(lista[:6]):
                if not isinstance(img, dict):
                    continue
                b64_data = img.get("arquivo")
                if not b64_data:
                    continue
                if "," in b64_data:
                    b64_data = b64_data.split(",", 1)[1]
                raw_bytes = base64.b64decode(b64_data)
                if SALVAR_FOTOS_NO_DISCO:
                    os.makedirs(CACHE_FOTOS_DIR, exist_ok=True)
                    digest = hashlib.sha256(raw_bytes).hexdigest()[:10]
                    nome_arq = f"{sku}_{idx}_{digest}.jpg"
                    caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
                    with open(caminho, "wb") as f_img:
                        f_img.write(raw_bytes)
                    nomes_salvos.append(nome_arq)
                    if repo:
                        link = f"https://raw.githubusercontent.com/{repo}/main/fotos/{nome_arq}"
                        if not any(e.get("link") == link for e in externas):
                            externas.append({"link": link})
            if nomes_salvos:
                cache_fotos[chave_sku] = nomes_salvos
    except Exception as e:
        print("Erro foto:", sku, str(e)[:120], flush=True)

    return externas


def produto_tem_midia(data_prod):
    midia = data_prod.get("midia") or {}
    imagens = midia.get("imagens") or {}
    return bool(imagens.get("internas") or imagens.get("externas"))


def aplicar_regras_brinquedo(session, prod_id, nome_prod):
    nome_up = str(nome_prod or "").upper()
    eh_brinquedo = any(k in nome_up for k in PALAVRAS_BRINQUEDO)
    tem_radio = any(k in nome_up for k in PALAVRAS_RADIO)
    if not (prod_id and eh_brinquedo and not tem_radio):
        return
    try:
        req_bling(session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}", json={"categoria": {"id": CATEGORIA_BRINQUEDO_ID}})
        time.sleep(0.25)
        req_bling(session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}", json={"camposCustomizados": CAMPOS_CUSTOM_BRINQUEDO})
        time.sleep(0.25)
    except Exception as exc:
        print(f"Aviso brinquedo {prod_id}: {str(exc)[:120]}", flush=True)


def get_bling_deposito_id(session):
    r = req_bling(session, "GET", f"{BLING_BASE}/depositos")
    if r.status_code == 200:
        depositos = (r.json() or {}).get("data", [])
        for d in depositos:
            if d.get("padrao"):
                return d.get("id")
        if depositos:
            return next(iter(depositos)).get("id")
    return None


def sincronizar():
    inicio = time.monotonic()
    print("1. Autenticando no Bling...", flush=True)
    bling_token = get_bling_token()
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {bling_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })

    deposito_id = get_bling_deposito_id(session)
    print("Deposito padrao Bling:", deposito_id, flush=True)

    print("2. Autenticando na Reval...", flush=True)
    reval_token = get_reval_token()

    print("3. Buscando catalogo e estoque da Reval...", flush=True)
    produtos_reval = get_reval_products(reval_token) or []
    total_reval = len(produtos_reval)
    print(f"Total de produtos lidos da Reval: {total_reval} ({time.monotonic() - inicio:.1f}s)", flush=True)

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})
    verificados_ncm = set(carregar_json(ESTADO_NCM_FILE, []))
    fotos_enviadas_bling = set(carregar_json(FOTOS_BLING_FILE, []))
    cache_fotos = carregar_json(CACHE_FOTOS_INDEX, {})

    print("4. Listando produtos no Bling...", flush=True)
    skus_no_bling
