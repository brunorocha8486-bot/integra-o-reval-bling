import os
import json
import base64
import time
import re
import requests

REVAL_BASE = "https://reval.net"
BLING_BASE = "https://bling.com.br"

REVAL_USER = os.environ.get("REVAL_USER")
REVAL_PASS = os.environ.get("REVAL_PASS")
BLING_CLIENT_ID = os.environ.get("BLING_CLIENT_ID")
BLING_CLIENT_SECRET = os.environ.get("BLING_CLIENT_SECRET")
BLING_AUTH_CODE = os.environ.get("BLING_AUTH_CODE", "")

TOKEN_FILE = "bling_tokens.json"
CACHE_ESTOQUE_FILE = "estoque_cache.json"
SALDO_DISPONIVEL = 5
LIMITE_SEGURANCA = 30
META_NOVOS_POR_RODADA = 125
MARGEM_VENDA = 1.65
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
        "Accept": "1.0",
    }

    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, "r") as f:
            tokens = json.load(f)
        data = {
            "grant_type": "refresh_token",
            "refresh_token": tokens.get("refresh_token"),
        }
        r = requests.post(f"{BLING_BASE}/oauth/token", headers=headers, data=data)
        if r.status_code == 200:
            new_tokens = r.json()
            with open(TOKEN_FILE, "w") as f:
                json.dump(new_tokens, f)
            return new_tokens.get("access_token")

    data = {
        "grant_type": "authorization_code",
        "code": BLING_AUTH_CODE,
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
        params={"username": REVAL_USER, "password": REVAL_PASS},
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
    )
    if r.status_code == 200 and r.text.strip():
        resp = r.json()
        return resp.get("models") if isinstance(resp, dict) else resp
    return []


def gerar_links_fotos_reval(reval_token, sku):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
    try:
        r = requests.get(
            f"{REVAL_BASE}/imagem/get-all-imagem",
            headers=headers_rev,
            params={"produto": sku},
            timeout=15,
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
                    link_direto = f"https://githubusercontent.com{repo}/main/fotos/{nome_arq}"
                    externas.append({"link": link_direto})
    except Exception as e:
        print(f"Erro foto {sku}: {str(e)[:120]}", flush=True)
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
        "Accept": "application/json",
    }

    deposito_id = get_bling_deposito_id(bling_headers)
    print(f"Depósito padrão Bling: {deposito_id}", flush=True)

    print("2. Autenticando na Reval...", flush=True)
    reval_token = get_reval_token()

    print("3. Buscando catálogo e estoque da Reval...", flush=True)
    produtos_reval = get_reval_products(reval_token)
    print(f"Total de produtos lidos da Reval: {len(produtos_reval)}", flush=True)

    cache_estoque = {}
    if os.path.exists(CACHE_ESTOQUE_FILE):
        try:
            with open(CACHE_ESTOQUE_FILE, "r") as f:
                cache_estoque = json.load(f)
        except Exception:
            cache_estoque = {}

    print("4. Mapeando SKUs no Bling...", flush=True)
    skus_no_bling = {}
    pg_b = 1
    while True:
        rb = requests.get(
            f"{BLING_BASE}/produtos",
            headers=bling_headers,
            params={"pagina": pg_b, "limite": 100},
        )
        if rb.status_code != 200:
            break
        itens_b = rb.json().get("data") or []
        if not itens_b:
            break
        for ib in itens_b:
            if ib.get("codigo") and ib.get("id"):
                skus_no_bling[str(ib["codigo"]).strip()] = ib["id"]
        pg_b += 1
        time.sleep(0.35)

    print(f"Total já cadastrado no Bling: {len(skus_no_bling)}", flush=True)

    atualizados = 0
    criados = 0
    fotos_pendentes = []

    for item in produtos_reval:
        sku = str(item.get("codigo") or "").strip()
        if not sku:
            continue

        est_raw = str(
            item.get("estoque")
            or item.get("saldo")
            or item.get("estoqueDisponivel")
            or item.get("quantidadeDisponivel")
            or ""
        ).strip().upper()
        est_num = float(est_raw.replace(",", ".")) if re.match(r"^\d+([.,]\d+)?$", est_raw) else -1
        disponivel = (est_num > LIMITE_SEGURANCA) if est_num >= 0 else (est_raw in ("S", "R", "SIM", "TRUE", "DISPONIVEL", "DISPONÍVEL"))
        estoque_seguro = SALDO_DISPONIVEL if disponivel else 0

        if sku in skus_no_bling:
            if cache_estoque.get(sku) == estoque_seguro:
                continue
            prod_id = skus_no_bling[sku]
            if prod_id and deposito_id:
                payload_est = {
                    "produto": {"id": prod_id},
                    "deposito": {"id": deposito_id},
                    "operacao": "B",
                    "quantidade": estoque_seguro,
                    "observacoes": f"Reval status: {est_raw}",
                }
                r_est = requests.post(f"{BLING_BASE}/estoques", headers=bling_headers, json=payload_est)
                time.sleep(0.35)
                if r_est.status_code in (200, 201):
                    cache_estoque[sku] = estoque_seguro
                    atualizados += 1
                    print(f"Estoque atualizado [{sku}] -> {estoque_seguro} (Reval: {est_raw})", flush=True)
            continue

        if not disponivel:
            continue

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
        preco_custo = parse_preco(
            item.get("preco")
            or item.get("precoTabela")
            or item.get("precoVenda")
            or item.get("precoUnitario")
            or item.get("valor")
        )
        if preco_custo <= 0:
            continue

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
        preco_venda = round(preco_venda, 2)

        qtd_emb = int(parse_preco(item.get("embalagem") or item.get("qtdeEmbalagem") or item.get("fator") or 1))
        nome_final = f"{nome} - C/ {qtd_emb} UN" if qtd_emb > 1 and f"{qtd_emb}" not in nome else nome
        externas = gerar_links_fotos_reval(reval_token, sku)

        payload_novo = {
            "nome": nome_final,
            "codigo": sku,
            "preco": preco_venda,
            "tipo": "P",
            "condicao": 1,
            "situacao": "A",
            "formato": "S",
            "unidade": "UN",
            "descricaoCurta": desc_curta,
            "gtin": str(item.get("codigoBarras") or "").strip(),
            "marca": marca_txt,
            "pesoLiquido": parse_preco(item.get("peso")),
            "pesoBruto": parse_preco(item.get("peso")),
            "dimensoes": {
                "largura": parse_preco(item.get("largura")),
                "altura": parse_preco(item.get("altura")),
                "profundidade": parse_preco(item.get("comprimento")),
                "unidadeMedida": 1,
            },
        }

        r_cria = requests.post(f"{BLING_BASE}/produtos", headers=bling_headers, json=payload_novo)
        time.sleep(0.4)

        if r_cria.status_code in (200, 201):
            prod_id = r_cria.json().get("data", {}).get("id")
            criados += 1
            skus_no_bling[sku] = prod_id

            if prod_id and externas:
                fotos_pendentes.append((prod_id, externas))

            nome_up = nome_final.upper()
            eh_brinquedo = any(
                k in nome_up
                for k in [
                    "JOGO", "BRINQUEDO", "BONECO", "PELUCIA", "MINIATURA",
                    "ACTION FIGURE", "BICICLETA", "TRICICLO", "VELOTROL", "SKATE", "BOLA", "PETECA",
                ]
            )
            tem_radio = any(
                k in nome_up
                for k in ["BLUETOOTH", "BLUET.", "WIFI", "WI-FI", "CONTROLE", "RADIO", "PILHA", "BATERIA"]
            )
            if prod_id and eh_brinquedo and not tem_radio:
                requests.patch(
                    f"{BLING_BASE}/produtos/{prod_id}",
                    headers=bling_headers,
                    json={"categoria": {"id": 14913921}},
                )
                requests.patch(
                    f"{BLING_BASE}/produtos/{prod_id}",
                    headers=bling_headers,
                    json={
                        "camposCustomizados": [
                            {"idCampoCustomizado": 14745414, "valor": "370432159"},
                            {"idCampoCustomizado": 14745417, "valor": "Não se aplica"},
                            {"idCampoCustomizado": 14800000, "valor": "Não se aplica"},
                            {"idCampoCustomizado": 14800004, "valor": "Não se aplica"},
                        ]
                    },
                )
                time.sleep(0.35)

            print(f"Criado ({criados}): {sku} - {nome_final[:30]}", flush=True)

            if prod_id and deposito_id:
                payload_est = {
                    "produto": {"id": prod_id},
                    "deposito": {"id": deposito_id},
                    "operacao": "B",
                    "quantidade": estoque_seguro,
                    "observacoes": "Estoque inicial Reval",
                }
                r_est = requests.post(f"{BLING_BASE}/estoques", headers=bling_headers, json=payload_est)
                time.sleep(0.4)
                if r_est.status_code in (200, 201):
                    cache_estoque[sku] = estoque_seguro
                else:
                    print(f"Aviso Estoque {sku}: {r_est.status_code} {r_est.text[:200]}", flush=True)

        if criados >= META_NOVOS_POR_RODADA:
            break

    with open(CACHE_ESTOQUE_FILE, "w") as f:
        json.dump(cache_estoque, f)

    repo = os.getenv("GITHUB_REPOSITORY", "")
    tok = os.getenv("GITHUB_TOKEN", "")
    if repo and tok:
        url_git = f"https://x-access-token:{tok}@github.com/{repo}.git"
        os.system('git config user.name "bot" && git config user.email "bot@github.com"')
        os.system(
            f'git add fotos {CACHE_ESTOQUE_FILE} && '
            f'git commit -m "fotos e cache" && '
            f'git pull --rebase --autostash {url_git} main && '
            f'git push {url_git} HEAD:main'
        )
        time.sleep(5)

    if fotos_pendentes:
        print(f"5. Vinculando fotos em {len(fotos_pendentes)} produtos no Bling...", flush=True)
        for prod_id, externas in fotos_pendentes:
            requests.patch(
                f"{BLING_BASE}/produtos/{prod_id}",
                headers=bling_headers,
                json={"midia": {"imagens": {"imagensURL": externas}}},
            )
            time.sleep(0.35)

    print(f"Sincronização finalizada! Criados: {criados} | Estoques alterados: {atualizados}", flush=True)


if __name__ == "__main__":
    sincronizar()
