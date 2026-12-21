import os
import json
import time
import base64
import requests

BLING_BASE = "https://api.bling.com.br/Api/v3"
TOKEN_FILE = "bling_tokens.json"
ESTADO_FILE = "ncm_verificados.json"

NCM_PADRAO = "9503.00.99"
LIMITE_POR_RODADA = 400
PAGINA_INICIAL = 22


def carregar_verificados():
    if not os.path.exists(ESTADO_FILE):
        return set()
    try:
        with open(ESTADO_FILE, "r") as f:
            return set(json.load(f))
    except Exception:
        return set()


def salvar_verificados(verificados):
    with open(ESTADO_FILE, "w") as f:
        json.dump(sorted(verificados), f)


def get_token():
    client_id = os.environ.get("BLING_CLIENT_ID", "")
    client_secret = os.environ.get("BLING_CLIENT_SECRET", "")
    with open(TOKEN_FILE, "r") as f:
        tokens = json.load(f)

    auth = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    r = requests.post(
        f"{BLING_BASE}/oauth/token",
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "1.0",
        },
        data={"grant_type": "refresh_token", "refresh_token": tokens.get("refresh_token")},
        timeout=30,
    )
    if r.status_code == 200:
        tokens = r.json()
        with open(TOKEN_FILE, "w") as f:
            json.dump(tokens, f)
    return tokens["access_token"]


def req(session, method, url, **kwargs):
    kwargs.setdefault("timeout", 30)
    while True:
        r = session.request(method, url, **kwargs)
        if r.status_code == 429:
            time.sleep(1.5)
            continue
        return r


def montar_payload_put(data, ncm_alvo):
    trib = dict(data.get("tributacao") or {})
    trib["ncm"] = ncm_alvo
    if "origem" not in trib or trib["origem"] is None:
        trib["origem"] = 0

    payload = {
        "nome": data.get("nome"),
        "codigo": data.get("codigo"),
        "preco": data.get("preco"),
        "tipo": data.get("tipo", "P"),
        "situacao": data.get("situacao", "A"),
        "formato": data.get("formato", "S"),
        "unidade": data.get("unidade") or "UN",
        "pesoLiquido": data.get("pesoLiquido", 0.3),
        "pesoBruto": data.get("pesoBruto", 0.3),
        "gtin": data.get("gtin", ""),
        "marca": data.get("marca", ""),
        "descricaoCurta": data.get("descricaoCurta", ""),
        "dimensoes": data.get("dimensoes") or {
            "largura": 15,
            "altura": 10,
            "profundidade": 20,
            "unidadeMedida": 1,
        },
        "tributacao": trib,
    }
    categoria_id = (data.get("categoria") or {}).get("id")
    if categoria_id:
        payload["categoria"] = {"id": categoria_id}

    midia = data.get("midia")
    if isinstance(midia, dict):
        payload["midia"] = midia

    return payload


def rodar():
    token = get_token()
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })

    verificados = carregar_verificados()
    pagina = PAGINA_INICIAL
    corrigidos = 0
    pulados = 0
    erros = 0
    teste_impresso = False

    while corrigidos < LIMITE_POR_RODADA:
        r = req(session, "GET", f"{BLING_BASE}/produtos", params={"pagina": pagina, "limite": 100})
        if r.status_code != 200:
            print(f"Erro listagem pÃ¡g {pagina}: {r.status_code} {r.text[:150]}", flush=True)
            break

        itens = (r.json() or {}).get("data") or []
        if not itens:
            print(f"Fim do catÃ¡logo na pÃ¡g {pagina}.", flush=True)
            break

        for item in itens:
            if corrigidos >= LIMITE_POR_RODADA:
                break
            prod_id = item.get("id")
            if not prod_id:
                continue

            if prod_id in verificados:
                pulados += 1
                continue

            det = req(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
            time.sleep(0.25)
            if det.status_code != 200:
                erros += 1
                continue

            data = (det.json() or {}).get("data") or {}
            ncm_atual = str(((data.get("tributacao") or {}).get("ncm")) or "").replace(".", "").strip()
            if ncm_atual:
                verificados.add(prod_id)
                pulados += 1
                continue

            payload = montar_payload_put(data, NCM_PADRAO)
            put_r = req(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload)
            time.sleep(0.3)

            if not teste_impresso:
                print(f"AMOSTRA PUT ID {prod_id} -> {put_r.status_code} {put_r.text[:250]}", flush=True)
                teste_impresso = True

            if put_r.status_code in (200, 201, 204):
                verificados.add(prod_id)
                corrigidos += 1
            else:
                erros += 1
                print(f"Falha PUT {data.get('codigo')} ({prod_id}): {put_r.status_code} {put_r.text[:180]}", flush=True)

        salvar_verificados(verificados)
        print(f"PÃ¡g {pagina} | Corrigidos: {corrigidos} | Pulados: {pulados} | Erros: {erros} | Total salvos: {len(verificados)}", flush=True)
        pagina += 1


if __name__ == "__main__":
    rodar()
