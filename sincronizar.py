import os
import json
import base64
import time
import requests
import re

REVAL_BASE = "https://" + "api.reval.net/api"
BLING_BASE = "https://" + "api.bling.com.br/Api/v3"
IMG_HOST_URL = "https://" + "api.imgbb.com/1/upload"
IMGBB_KEY = "dfe01a854e6364a85a2449f4e897cbe6"

REVAL_USER = os.environ.get("REVAL_USER")
REVAL_PASS = os.environ.get("REVAL_PASS")
BLING_CLIENT_ID = os.environ.get("BLING_CLIENT_ID")
BLING_CLIENT_SECRET = os.environ.get("BLING_CLIENT_SECRET")
BLING_AUTH_CODE = os.environ.get("BLING_AUTH_CODE", "")

TOKEN_FILE = "bling_tokens.json"
SALDO_DISPONIVEL = 5
MARGEM_VENDA = 1.76
FILTRO_PALAVRAS = []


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


def get_bling_token():
    auth_str = f"{BLING_CLIENT_ID}:{BLING_CLIENT_SECRET}"
    b64_auth = base64.b64encode(auth_str.encode()).decode()
    headers = {
        "Authorization": f"Basic {b64_auth}",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "1.0"
    }

    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, "r") as f:
            tokens = json.load(f)
        data = {
            "grant_type": "refresh_token",
            "refresh_token": tokens.get("refresh_token")
        }
        r = requests.post(f"{BLING_BASE}/oauth/token", headers=headers, data=data)
        if r.status_code == 200:
            new_tokens = r.json()
            with open(TOKEN_FILE, "w") as f:
                json.dump(new_tokens, f)
            return new_tokens.get("access_token")

    data = {
        "grant_type": "authorization_code",
        "code": BLING_AUTH_CODE
    }
    r = requests.post(f"{BLING_BASE}/oauth/token", headers=headers, data=data)
    if r.status_code != 200:
        raise Exception(f"Falha ao obter token inicial do Bling: {r.text}")

    new_tokens = r.json()
    with open(TOKEN_FILE, "w") as f:
        json.dump(new_tokens, f)
    return new_tokens.get("access_token")


def get_bling_deposito_id(bling_headers):
    r = requests.get(f"{BLING_BASE}/depositos", headers=bling_headers)
    if r.status_code == 200:
        depositos = r.json().get("data", [])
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
        "Accept": "application/json"
    })

    print("2. Buscando produtos no Bling e preenchendo NCM/Unidade vazios...", flush=True)
    pg_b = 1
    lidos = atualizados = pulados = erros = 0
    LIMITE_POR_EXECUCAO = 1000
    NCM_PADRAO = "9503.00.99"
    UNIDADE_PADRAO = "UN"

    while True:
        rb = session.get(f"{BLING_BASE}/produtos", params={"pagina": pg_b, "limite": 100})
        if rb.status_code == 429:
            time.sleep(2)
            continue
        if rb.status_code != 200:
            print(f"Erro ao listar pÃ¡gina {pg_b}: {rb.status_code} {rb.text[:150]}", flush=True)
            break

        itens = rb.json().get("data") or []
        if not itens:
            break

        for item in itens:
            lidos += 1
            prod_id = item.get("id")
            sku = item.get("codigo", "")

            ncm_atual = str(item.get("ncm") or "").replace(".", "").strip()
            unidade_atual = str(item.get("unidade") or "").strip()

            payload = {}
            if not ncm_atual:
                payload["ncm"] = NCM_PADRAO
            if not unidade_atual:
                payload["unidade"] = UNIDADE_PADRAO

            if not payload:
                pulados += 1
                continue

            while True:
                r_upd = session.patch(f"{BLING_BASE}/produtos/{prod_id}", json=payload)
                if r_upd.status_code == 429:
                    time.sleep(1.5)
                    continue
                break

            if r_upd.status_code in (200, 201, 204):
                atualizados += 1
            else:
                erros += 1
                print(f"Erro SKU {sku} (ID {prod_id}): {r_upd.status_code} {r_upd.text[:120]}", flush=True)

            time.sleep(0.35)
            if atualizados >= LIMITE_POR_EXECUCAO:
                break

        print(f"PÃ¡g {pg_b} | Lidos: {lidos} | Atualizados: {atualizados} | Pulados: {pulados} | Erros: {erros}", flush=True)
        if atualizados >= LIMITE_POR_EXECUCAO:
            break
        pg_b += 1
        time.sleep(0.35)

    repo = os.getenv("GITHUB_REPOSITORY", "")
    tok = os.getenv("GITHUB_TOKEN", "")
    if repo and tok:
        url_git = f"https://x-access-token:{tok}@github.com/{repo}.git"
        os.system('git config user.name "bot" && git config user.email "bot@github.com"')
        os.system(f'git add bling_tokens.json && git commit -m "atualiza token bling" && git pull --rebase --autostash {url_git} main && git push {url_git} HEAD:main')


if __name__ == "__main__":
    sincronizar()
