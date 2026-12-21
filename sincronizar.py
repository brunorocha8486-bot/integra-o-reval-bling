import json, requests, os

# Usa o mesmo token salvo pelo robÃ´
with open("bling_tokens.json") as f:
    token = json.load(f)["access_token"]

headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

# Busca o caderno 128420 pelo cÃ³digo (SKU)
r = requests.get("https://api.bling.com.br/Api/v3/produtos", headers=headers, params={"codigo": "128420"})
prod_id = r.json()["data"][0]["id"]

# Busca os dados COMPLETOS dele
detalhe = requests.get(f"https://api.bling.com.br/Api/v3/produtos/{prod_id}", headers=headers).json()
print(json.dumps(detalhe, indent=2, ensure_ascii=False))
