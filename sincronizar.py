import os
import json
import base64
import time
import requests

BLING_BASE = "https://api.bling.com.br/Api/v3"
BLING_CLIENT_ID = os.environ.get("BLING_CLIENT_ID")
BLING_CLIENT_SECRET = os.environ.get("BLING_CLIENT_SECRET")
BLING_AUTH_CODE = os.environ.get("BLING_AUTH_CODE", "")

TOKEN_FILE = "bling_tokens.json"
NCM_PADRAO = "9503.00.99"
LIMITE_POR_EXECUCAO = 1000  # SeguranÃ§a para nÃ£o estourar o tempo do GitHub Actions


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


def atualizar_apenas_ncm():
    print("1. Autenticando no Bling...", flush=True)
    bling_token = get_bling_token()

    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {bling_token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    })

    print("2. Buscando produtos no Bling e preenchendo NCM vazio...", flush=True)
    pg_b = 1
    lidos = 0
    atualizados = 0
    pulados = 0
    erros = 0

    while True:
        rb = session.get(
            f"{BLING_BASE}/produtos",
            params={"pagina": pg_b, "limite": 100}
        )
        if rb.status_code == 429:
            print("Rate limit na listagem, aguardando 2s...", flush=True)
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

            # Se jÃ¡ tiver NCM preenchido (nÃ£o vazio), pula
            if ncm_atual:
                pulados += 1
                continue

            # Atualiza apenas o NCM via PATCH
            while True:
                r_upd = session.patch(
                    f"{BLING_BASE}/produtos/{prod_id}",
                    json={"ncm": NCM_PADRAO}
                )
                if r_upd.status_code == 429:
                    time.sleep(1.5)
                    continue
                break

            if r_upd.status_code in (200, 201, 204):
                atualizados += 1
            else:
                erros += 1
                print(f"Erro NCM SKU {sku} (ID {prod_id}): {r_upd.status_code} {r_upd.text[:120]}", flush=True)

            time.sleep(0.35)

            if atualizados >= LIMITE_POR_EXECUCAO:
                print(f"Limite de {LIMITE_POR_EXECUCAO} atualizaÃ§Ãµes atingido nesta rodada.", flush=True)
                break

        print(f"PÃ¡gina {pg_b} | Lidos: {lidos} | Atualizados: {atualizados} | JÃ¡ tinham NCM: {pulados} | Erros: {erros}", flush=True)

        if atualizados >= LIMITE_POR_EXECUCAO:
            break

        pg_b += 1
        time.sleep(0.35)

    print(f"RESUMO FINAL -> Lidos: {lidos} | Atualizados com NCM: {atualizados} | Pulados: {pulados} | Erros: {erros}", flush=True)

    # Salva apenas o token atualizado no repositÃ³rio
    repo = os.getenv("GITHUB_REPOSITORY", "")
    tok = os.getenv("GITHUB_TOKEN", "")
    if repo and tok:
        url_git = f"https://x-access-token:{tok}@github.com/{repo}.git"
        os.system('git config user.name "bot" && git config user.email "bot@github.com"')
        os.system(f'git add bling_tokens.json && git commit -m "atualiza token bling" && git pull --rebase --autostash {url_git} main && git push {url_git} HEAD:main')


if __name__ == "__main__":
    atualizar_apenas_ncm()
