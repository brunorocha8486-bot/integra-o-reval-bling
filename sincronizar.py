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
BLING_STORAGE_ENDPOINT = os.environ.get("BLING_STORAGE_ENDPOINT", "").strip()

TOKEN_FILE = "bling_tokens.json"
CACHE_ESTOQUE_FILE = "estoque_cache.json"
ESTADO_NCM_FILE = "ncm_verificados.json"
STORAGE_STATE_FILE = "bling_storage.json"
CACHE_FOTOS_DIR = "fotos"
CACHE_FOTOS_INDEX = os.path.join(CACHE_FOTOS_DIR, "index.json")

NCM_PADRAO = "9503.00.99"
ORIGEM_PADRAO = 0
SALDO_DISPONIVEL = 5
ESTOQUE_PAUSA_LIMITE = 15
LIMITE_NOVOS_POR_RODADA = 150
LIMITE_ARMAZENAMENTO_MB = float(os.environ.get("BLING_MAX_STORAGE_MB", "55.0"))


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


def formatar_titulo_com_quantidade(nome, item=None, unidade="UN"):
    nome_limpo = " ".join(str(nome or "").split()).strip()
    item = item or {}

    qtd = 0
    for chave in ("quantidade", "quantidadeKit", "qtdEmbalagem", "qtdeEmbalagem", "quantidadeEmbalagem", "multipack"):
        val = item.get(chave)
        if val is not None:
            try:
                num = int(float(str(val).replace(",", ".")))
                if num > 1:
                    qtd = num
                    break
            except Exception:
                pass

    if qtd <= 1:
        m = re.search(
            r"\b(?:kit|pack|cx|caixa|pct|pacote|cj|conjunto)\s*(?:c/?|com)?\s*(\d+)\b|\b(\d+)\s*(?:un|und|pcs|peças|pecas)\b",
            nome_limpo,
            flags=re.IGNORECASE,
        )
        if m:
            qtd = int(m.group(1) or m.group(2))

    if qtd <= 1:
        return nome_limpo[:120]

    ja_tem = re.search(
        rf"\b(kit|pack|cx|caixa|pct|pacote|un|und)\s*c/?\s*{qtd}\b|\b{qtd}\s*(un|und|pcs|peças|pecas)\b",
        nome_limpo,
        flags=re.IGNORECASE,
    )
    if ja_tem:
        return nome_limpo[:120]

    un_txt = str(unidade or "UN").strip().lower()
    sufixo = f" - Kit {qtd} {un_txt}"
    return f"{nome_limpo[: 120 - len(sufixo)]}{sufixo}"


def req_bling(session, method, url, **kwargs):
    kwargs.setdefault("timeout", 30)
    tentativas = 0
    while True:
        r = session.request(method, url, **kwargs)
        if r.status_code == 429 and tentativas < 8:
            tentativas += 1
            time.sleep(min(2.0 * tentativas, 12.0))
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
            timeout=30,
        )
        if r.status_code == 200:
            new_tokens = r.json()
            salvar_json(TOKEN_FILE, new_tokens)
            return new_tokens.get("access_token")

    r = requests.post(
        f"{BLING_BASE}/oauth/token",
        headers=headers,
        data={"grant_type": "authorization_code", "code": BLING_AUTH_CODE},
        timeout=30,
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


def gerar_links_fotos_reval(reval_token, sku, cache_fotos):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
    bytes_novos = 0
    repo = os.getenv("GITHUB_REPOSITORY", "")

    chave_sku = f"sku_{sku}"
    if cache_fotos.get(chave_sku):
        for nome_arq in cache_fotos[chave_sku]:
            caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
            if os.path.exists(caminho) and repo:
                externas.append({"link": f"https://raw.githubusercontent.com/{repo}/main/fotos/{nome_arq}"})
        if externas:
            return externas, 0

    try:
        r = requests.get(
            f"{REVAL_BASE}/imagem/get-all-imagem",
            headers=headers_rev,
            params={"produto": sku},
            timeout=15,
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

            os.makedirs(CACHE_FOTOS_DIR, exist_ok=True)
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
                digest = hashlib.sha256(raw_bytes).hexdigest()[:10]
                nome_arq = f"{sku}_{idx}_{digest}.jpg"
                caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
                with open(caminho, "wb") as f_img:
                    f_img.write(raw_bytes)
                bytes_novos += len(raw_bytes)
                nomes_salvos.append(nome_arq)
                if repo:
                    externas.append({"link": f"https://raw.githubusercontent.com/{repo}/main/fotos/{nome_arq}"})
            if nomes_salvos:
                cache_fotos[chave_sku] = nomes_salvos
    except Exception as e:
        print("Erro foto:", sku, str(e)[:120], flush=True)

    return externas, bytes_novos


def obter_armazenamento_mb(session, estado_storage):
    env_mb = os.environ.get("BLING_STORAGE_MB", "").strip()
    if env_mb:
        try:
            val = float(env_mb)
            estado_storage["origem_medicao"] = "env_override"
            return val
        except ValueError:
            pass

    if BLING_STORAGE_ENDPOINT:
        try:
            r = req_bling(session, "GET", BLING_STORAGE_ENDPOINT)
            if r.status_code == 200:
                payload = r.json() or {}
                for chave in ("storage_mb", "used_mb", "armazenamento_mb"):
                    if chave in payload:
                        estado_storage["origem_medicao"] = "endpoint"
                        return float(payload[chave])
        except Exception:
            pass

    estado_storage.setdefault("origem_medicao", "estimativa_local")
    estado_storage.setdefault("bytes_acumulados", 0)
    return round(float(estado_storage["bytes_acumulados"]) / (1024 * 1024), 3)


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
    print("Total de produtos lidos da Reval:", len(produtos_reval), flush=True)

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})
    verificados_ncm = set(carregar_json(ESTADO_NCM_FILE, []))
    cache_fotos = carregar_json(CACHE_FOTOS_INDEX, {})
    estado_storage = carregar_json(STORAGE_STATE_FILE, {"bytes_acumulados": 0})

    storage_mb = obter_armazenamento_mb(session, estado_storage)
    bloqueio_novos_storage = storage_mb >= LIMITE_ARMAZENAMENTO_MB
    if bloqueio_novos_storage:
        print(
            f"AVISO: Armazenamento em {storage_mb:.2f} MB (>= {LIMITE_ARMAZENAMENTO_MB:.2f} MB). Apenas estoque.",
            flush=True,
        )

    skus_no_bling = {}
    pg_b = 1
    while True:
        rb = req_bling(session, "GET", f"{BLING_BASE}/produtos", params={"
