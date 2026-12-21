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
LIMITE_PUT_POR_RODADA = 150
MAX_BUSCAS_FOTO_POR_RODADA = int(os.environ.get("MAX_BUSCAS_FOTO_POR_RODADA", "80"))
MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "1200"))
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

    r = requests.post(
        f"{BLING_BASE}/oauth/token",
        headers=headers,
        data={"grant_type": "authorization_code", "code": BLING_AUTH_CODE},
        timeout=25,
    )
    if r.status_code != 200:
        raise Exception(
