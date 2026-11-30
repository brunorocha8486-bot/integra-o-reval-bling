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
MARGEM_VENDA = 1.65
FILTRO_PALAVRAS = ["MOCHILA", "CADERNO"]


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


def get_reval_token():
    r = requests.get(
        f"{REVAL_BASE}/get-token",
        params={"username": REVAL_USER, "password": REVAL_PASS}
    )
    if r.status_code != 200:
        raise Exception(f"Erro ao autenticar na Reval: {r.text}")
    data = r.json()
    if isinstance(data, str):
        return data
    return data.get("token") or data.get("access_token") or str(data)


def get_reval_products(reval_token):
    headers = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    produtos = []
    pagina_inicial = 1
    if os.path.exists("ultima_pagina.txt"):
        try:
            with open("ultima_pagina.txt", "r") as f:
                pagina_inicial = int(f.read().strip())
        except Exception:
            pagina_inicial = 1
    if pagina_inicial > 220:
        pagina_inicial = 1
    with open("ultima_pagina.txt", "w") as f:
        f.write(str(pagina_inicial + 110))

    if FILTRO_PALAVRAS:
        skus_vistos = set()
        for termo in FILTRO_PALAVRAS:
            for pg in range(1, 25):
                try:
                    html_busca = requests.get(f"https://reval.net{termo.lower()}&page={pg}", headers={"User-Agent": "Mozilla/5.0"}, timeout=20).text
                    achados = re.findall(r'/produto/[^"\']+-(\d{5,7})"', html_busca)
                    novos = [s for s in dict.fromkeys(achados) if s not in skus_vistos]
                    if not novos:
                        break
                    for s in novos:
                        skus_vistos.add(s)
                        r_it = requests.get(f"{REVAL_BASE}/produto/{s}", headers=headers, params={"usuario": REVAL_USER}, timeout=15)
                        if r_it.status_code == 200 and r_it.text.strip():
                            dado = r_it.json()
                            if isinstance(dado, dict) and dado.get("codigo"):
                                produtos.append(dado)
                        time.sleep(0.15)
                except Exception:
                    break
        return produtos

    for pagina in range(pagina_inicial, pagina_inicial + 110):
        try:
            r = requests.get(
                f"{REVAL_BASE}/produto/get-page-tabela",
                headers=headers,
                params={"usuario": REVAL_USER, "pageIndex": pagina, "pageSize": 110},
            )
            if r.status_code != 200 or not r.text.strip():
                time.sleep(2)
                continue
            resp = r.json()
            lista = resp.get("models") if isinstance(resp, dict) else resp
            if not lista:
                break
            produtos.extend(lista)
            time.sleep(0.3)
        except Exception:
         time.sleep(2)
         continue
    return produtos
def gerar_links_fotos_reval(reval_token, sku):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
    try:
        r = requests.get(
            f"{REVAL_BASE}/imagem/get-all-imagem",
            headers=headers_rev,
            params={"produto": sku},
            timeout=15
        )
        if r.status_code == 200 and r.text.strip():
            dados = r.json()
            if isinstance(dados, dict) and dados.get("arquivo"):
                lista = [dados]
            elif isinstance(dados, list):
                lista = dados
            else:
                lista = dados.get("models") or dados.get("data") or []

            os.makedirs("fotos", exist_ok=True)
            repo = os.getenv("GITHUB_REPOSITORY", "")
            for idx, img in enumerate(lista[:6]):
                    if not isinstance(img, dict):
                        continue
                    b64_data = img.get("arquivo")
                    if not b64_data:
                        continue
                    if "," in b64_data:
                        b64_data = b64_data.split(",", 1)[1]
                    nome_arq = f"{sku}_{idx}.jpg"
                    with open(f"fotos/{nome_arq}", "wb") as f_img:
                        f_img.write(base64.b64decode(b64_data))
                    if repo:
                        link_direto = f"https://raw.githubusercontent.com/{repo}/main/fotos/{nome_arq}"
                        externas.append({"link": link_direto})
    except Exception as e:
        print("Erro foto:", sku, str(e)[:120], flush=True)
    if externas:
        tok = os.getenv("GITHUB_TOKEN", "")
        url_git = f"https://x-access-token:{tok}@github.com/{repo}.git"
        os.system('git config user.name "bot" && git config user.email "bot@github.com"')
        os.system(f'git add fotos && git commit -m "fotos" && git pull --rebase --autostash {url_git} main && git push {url_git} HEAD:main')
        time.sleep(5)
    return externas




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
    bling_headers = {
        "Authorization": f"Bearer {bling_token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    deposito_id = get_bling_deposito_id(bling_headers)
    print("Deposito padrao Bling:", deposito_id, flush=True)

    print("2. Autenticando na Reval...", flush=True)
    reval_token = get_reval_token()

    print("3. Buscando catalogo e estoque da Reval...", flush=True)
    produtos_reval = get_reval_products(reval_token)
    print("Total de produtos lidos da Reval:", len(produtos_reval), flush=True)

    atualizados = 0
    criados = 0

    for item in produtos_reval:
        sku = str(item.get("codigo") or "").strip()
        if not sku:
            continue
        est_raw = str(item.get("estoque") or "").strip().upper()
        disponivel = (est_raw in ("S", "SIM", "TRUE", "1", "DISPONIVEL", "DISPONÍVEL")) or (est_raw.isdigit() and int(est_raw) >= 50)
        estoque_seguro = SALDO_DISPONIVEL if disponivel else 0

        tipo_nome = str(item.get("nome") or "").strip()
        desc_base = str(item.get("descricao") or f"Produto {sku}").strip()
        marca_txt = str(item.get("marca") or "").strip()
        if tipo_nome and tipo_nome.upper() not in desc_base.upper():
            nome = f"{tipo_nome} {desc_base}"
        else:
            nome = desc_base
        if marca_txt and marca_txt.upper() not in nome.upper():
            nome = f"{nome} {marca_txt}"
        nome = nome[:120]
        if FILTRO_PALAVRAS and not any(p in nome.upper() for p in FILTRO_PALAVRAS):
            continue

        desc_curta = str(item.get("infAdicionais") or nome).strip()
        preco_custo = parse_preco(item.get("preco") or item.get("precoTabela") or item.get("precoVenda")or item.get("prrecoUnitario") or item.get("valor"))
        if preco_custo <= 0:
            continue
        embalagem = 1.50
        seguranca_cpf = 3.00
        margem_liquida = 0.15

        preco_venda = (preco_custo + 4.50 + seguranca_cpf + embalagem) / (1.0 - 0.20 - margem_liquida) if preco_custo > 0 else 10.0
        if preco_venda >= 80.0:
            preco_venda = (preco_custo + 16.00 + seguranca_cpf + embalagem) / (1.0 - 0.14 - margem_liquida)
        if preco_venda >= 100.0:
            preco_venda = (preco_custo + 20.00 + seguranca_cpf + embalagem) / (1.0 - 0.14 - margem_liquida)
        if preco_venda >= 200.0:
            preco_venda = (preco_custo + 26.00 + seguranca_cpf + embalagem) / (1.0 - 0.14 - margem_liquida)
        preco_venda = round(preco_venda, 2)


        r_busca = requests.get(
            f"{BLING_BASE}/produtos",
            headers=bling_headers,
            params={"codigo": sku}
        )
        time.sleep(0.35)

        lista_bling = r_busca.json().get("data") if r_busca.status_code == 200 else []
        if lista_bling:
            prod_existente = next(iter(lista_bling))
            prod_id = prod_existente.get("id")
            if prod_id and deposito_id:
                payload_est = {
                    "produto": {"id": prod_id},
                    "deposito": {"id": deposito_id},
                    "operacao": "B",
                    "quantidade": estoque_seguro,
                    "observacoes": f"Reval status: {est_raw}"
                }
                requests.post(f"{BLING_BASE}/estoques", headers=bling_headers, json=payload_est)
                time.sleep(0.35)
                atualizados += 1
        else:
            if not disponivel:
                continue

            externas = gerar_links_fotos_reval(reval_token, sku)
            payload_novo = {
                "nome": nome,
                "codigo": sku,
                "preco": preco_venda,
                "tipo": "P",
                "situacao": "A",
                "formato": "S",
                "unidade": "UN",
                "descricaoCurta": desc_curta,
                "gtin": str(item.get("codigoBarras") or "").strip(),
                "marca": str(item.get("marca") or "").strip(),
                "pesoLiquido": parse_preco(item.get("peso")),
                "pesoBruto": parse_preco(item.get("peso")),
                "dimensoes": {
                    "largura": parse_preco(item.get("largura")),
                    "altura": parse_preco(item.get("altura")),
                    "profundidade": parse_preco(item.get("comprimento")),
                    "unidadeMedida": 1
                }
            }
            if externas:
                payload_novo["midia"] = {"imagens": {"imagensURL": externas}}
                print(f"Links fotos {sku}: {externas}", flush=True)


            r_cria = requests.post(f"{BLING_BASE}/produtos", headers=bling_headers, json=payload_novo)
            time.sleep(0.4)
            if r_cria.status_code in (200, 201):
                prod_id = r_cria.json().get("data", {}).get("id")

                criados += 1
                if prod_id and externas:
                 requests.put(f"{BLING_BASE}/produtos/{prod_id}", headers=bling_headers, json=payload_novo)
                 time.sleep(0.35)
                print(f"Criado ({criados}): {sku} - {nome[:30]}", flush=True)
                

                if prod_id and deposito_id:
                    payload_est = {
                        "produto": {"id": prod_id},
                        "deposito": {"id": deposito_id},
                        "operacao": "B",
                        "quantidade": estoque_seguro,
                        "observacoes": "Estoque inicial Reval"
                    }
                    requests.post(f"{BLING_BASE}/estoques", headers=bling_headers, json=payload_est)
                    time.sleep(0.35)
            else:
                print(f"Aviso Bling ao criar {sku}: {r_cria.status_code} {r_cria.text[:250]}", flush=True)

            if criados >= 30:
                break


if __name__ == "__main__":
    sincronizar()
