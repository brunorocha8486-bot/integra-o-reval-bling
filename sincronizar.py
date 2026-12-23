import os
import json
import base64
import time
import requests

BLING_BASE = "https://api.bling.com.br/Api/v3"
BLING_CLIENT_ID = os.environ.get("BLING_CLIENT_ID", "")
BLING_CLIENT_SECRET = os.environ.get("BLING_CLIENT_SECRET", "")
TOKEN_FILE = "bling_tokens.json"

SKU_TESTE = "113421"
URL_FOTO = "https://raw.githubusercontent.com/brunorocha8486-bot/integra-o-reval-bling/main/fotos/113421_0.jpg"


def get_bling_token():
    with open(TOKEN_FILE, "r", encoding="utf-8") as f:
        tokens = json.load(f)
    auth_str = f"{BLING_CLIENT_ID}:{BLING_CLIENT_SECRET}"
    b64_auth = base64.b64encode(auth_str.encode()).decode()
    headers = {
        "Authorization": f"Basic {b64_auth}",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "1.0",
    }
    r = requests.post(
        f"{BLING_BASE}/oauth/token",
        headers=headers,
        data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]},
        timeout=25,
    )
    if r.status_code == 200:
        new_tokens = r.json()
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump(new_tokens, f, indent=2)
        return new_tokens["access_token"]
    return tokens["access_token"]


def main():
    token = get_bling_token()
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })

    # 1. Buscar ID do SKU 113421
    r = s.get(f"{BLING_BASE}/produtos", params={"codigo": SKU_TESTE}, timeout=20)
    print("BUSCA SKU:", r.status_code, r.text[:300])
    data_list = (r.json() or {}).get("data") or []
    if not data_list:
        print("SKU nao encontrado no Bling!")
        return
    prod_id = data_list[0]["id"]
    print("PROD_ID:", prod_id)

    # 2. Ler detalhes atuais
    det = s.get(f"{BLING_BASE}/produtos/{prod_id}", timeout=20)
    data_prod = (det.json() or {}).get("data") or {}
    print("MIDIA ANTES:", json.dumps(data_prod.get("midia"), ensure_ascii=False))

    # TESTE 1: PUT com midia.imagens.externas (formato oficial v3)
    payload_base = {
        "nome": data_prod.get("nome"),
        "codigo": data_prod.get("codigo"),
        "preco": data_prod.get("preco"),
        "tipo": data_prod.get("tipo", "P"),
        "situacao": data_prod.get("situacao", "A"),
        "formato": data_prod.get("formato", "S"),
        "unidade": data_prod.get("unidade", "UN"),
        "condicao": data_prod.get("condicao", 1),
        "tributacao": data_prod.get("tributacao") or {"ncm": "9503.00.99", "origem": 0},
    }

    p1 = dict(payload_base)
    p1["midia"] = {"imagens": {"externas": [{"link": URL_FOTO}]}}
    r1 = s.put(f"{BLING_BASE}/produtos/{prod_id}", json=p1, timeout=20)
    print("\n--- TESTE 1 (PUT midia.imagens.externas) ---")
    print("STATUS:", r1.status_code, "RESP:", r1.text[:400])
    time.sleep(2)
    det1 = (s.get(f"{BLING_BASE}/produtos/{prod_id}", timeout=20).json() or {}).get("data") or {}
    print("MIDIA DEPOIS T1:", json.dumps(det1.get("midia"), ensure_ascii=False))

    if (det1.get("midia") or {}).get("imagens", {}).get("externas"):
        print("\n>>> SUCESSO NO TESTE 1! Abra o SKU 113421 no Bling e confira a foto.")
        return

    # TESTE 2: PATCH apenas com midia.imagens.externas
    r2 = s.patch(
        f"{BLING_BASE}/produtos/{prod_id}",
        json={"midia": {"imagens": {"externas": [{"link": URL_FOTO}]}}},
        timeout=20,
    )
    print("\n--- TESTE 2 (PATCH midia.imagens.externas) ---")
    print("STATUS:", r2.status_code, "RESP:", r2.text[:400])
    time.sleep(2)
    det2 = (s.get(f"{BLING_BASE}/produtos/{prod_id}", timeout=20).json() or {}).get("data") or {}
    print("MIDIA DEPOIS T2:", json.dumps(det2.get("midia"), ensure_ascii=False))

    if (det2.get("midia") or {}).get("imagens", {}).get("externas"):
        print("\n>>> SUCESSO NO TESTE 2! Abra o SKU 113421 no Bling e confira a foto.")
        return

    # TESTE 3: PUT com midia.imagens.imagensURL (formato legado do teste.py)
    p3 = dict(payload_base)
    p3["midia"] = {"imagens": {"imagensURL": [{"link": URL_FOTO}]}}
    r3 = s.put(f"{BLING_BASE}/produtos/{prod_id}", json=p3, timeout=20)
    print("\n--- TESTE 3 (PUT midia.imagens.imagensURL) ---")
    print("STATUS:", r3.status_code, "RESP:", r3.text[:400])
    time.sleep(2)
    det3 = (s.get(f"{BLING_BASE}/produtos/{prod_id}", timeout=20).json() or {}).get("data") or {}
    print("MIDIA DEPOIS T3:", json.dumps(det3.get("midia"), ensure_ascii=False))


if __name__ == "__main__":
    main()
