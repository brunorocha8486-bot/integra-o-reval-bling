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


def get_reval_token():
    r = requests.get(
        f"{REVAL_BASE}/get-token",
        params={"username": REVAL_USER, "password": REVAL_PASS}, verify=False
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
        timeout=60, verify=False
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
            timeout=15, verify=False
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

    cache_estoque = {}
    if os.path.exists("estoque_cache.json"):
        try:
            with open("estoque_cache.json", "r") as f:
                cache_estoque = json.load(f)
        except Exception:
            cache_estoque = {}

    skus_no_bling = {}
    saldos_bling = {}
    pg_b = 1
    while True:
        rb = requests.get(f"{BLING_BASE}/produtos", headers=bling_headers, params={"pagina": pg_b, "limite": 100})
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
    id_para_sku = {v: k for k, v in skus_no_bling.items()}
    todos_ids = list(id_para_sku.keys())
    for idx in range(0, len(todos_ids), 50):
        lote_ids = todos_ids[idx:idx + 50]
        rs = requests.get(f"{BLING_BASE}/estoques/saldos", headers=bling_headers, params={"idsProdutos[]": lote_ids})
        if rs.status_code == 200:
            for item_s in rs.json().get("data") or []:
                pid = item_s.get("produto", {}).get("id")
                sku_s = id_para_sku.get(pid)
                if sku_s:
                    deps = item_s.get("depositos") or []
                    saldo_val = item_s.get("saldoVirtualTotal")
                    if saldo_val is None and deps:
                        saldo_val = sum(float(d.get("saldoVirtual", 0)) for d in deps)
                    saldos_bling[sku_s] = float(saldo_val or 0)
        elif idx == 0:
            print("Aviso saldos Bling:", rs.status_code, rs.text[:150], flush=True)
        time.sleep(0.35)
    print("Debug 133168 Bling:", saldos_bling.get("133168"), "Total lidos:", len(saldos_bling), flush=True)

    
    stats = {"ja_bling": 0, "sem_estoque": 0, "exemplo_pulado": ""}

    for item in produtos_reval:
        sku = str(item.get("codigo") or "").strip()
        if not sku:
            continue

        est_raw = str(item.get("estoque") or item.get("saldo") or item.get("estoqueDisponivel") or item.get("quantidadeDisponivel") or "").strip().upper()
        est_num = float(est_raw.replace(",", ".")) if re.match(r"^\d+([.,]\d+)?$", est_raw) else -1
        disponivel = (est_num > 15) if est_num >= 0 else (est_raw in ("A", "S", "R", "SIM", "TRUE", "DISPONIVEL", "DISPONÍVEL"))
        estoque_seguro = SALDO_DISPONIVEL if disponivel else 0

        if sku in skus_no_bling:
            precisa_repor = (estoque_seguro == SALDO_DISPONIVEL and saldos_bling.get(sku, SALDO_DISPONIVEL) < SALDO_DISPONIVEL)
            if cache_estoque.get(sku) != estoque_seguro or precisa_repor:
               prod_id = skus_no_bling[sku]
               if prod_id and deposito_id:
                payload_est = {
                    "produto": {"id": prod_id},
                    "deposito": {"id": deposito_id},
                    "operacao": "B",
                    "quantidade": estoque_seguro,
                    "observacoes": f"Reval status: {est_raw}"
                }
                r_est = requests.post(f"{BLING_BASE}/estoques", headers=bling_headers, json=payload_est)
                time.sleep(0.35)
                if r_est.status_code in (200, 201):
                    cache_estoque[sku] = estoque_seguro
                    atualizados += 1
                else:
                    print(f"Erro estoque {sku}: {r_est.status_code} {r_est.text[:150]}", flush=True)
            if sku == "133168":
                print(f"Debug 133168 Reval: est_raw={est_raw} est_num={est_num} disp={disponivel} seguro={estoque_seguro}", flush=True)

            continue
        if criados >= 150:
            continue
        if not disponivel:
            stats["sem_estoque"] += 1
            if not stats["exemplo_pulado"]:
                stats["exmplo_pulado"] = str(item)[:300]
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
        qtd_emb = int(parse_preco(item.get("embalagem") or item.get("qtdeEmbalagem") or item.get("fator") or 1))
        if qtd_emb > 1 and f"{qtd_emb}" not in nome:
            nome = f"{nome} - C/ {qtd_emb} UN"    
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
       
  
        externas = gerar_links_fotos_reval(reval_token, sku)
        payload_novo = {
            "nome": nome,
            "codigo": sku,
            "preco": preco_venda,
            "tipo": "P",
            "condicao": 1 ,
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
            nome_up = nome.upper()
            eh_brinquedo = any(
                k in nome_up
                for k in [
                    "JOGO", "BRINQUEDO", "BONECO", "BONECA", "COPO", "BALAO", "VELA", "GARRAFA", "TAÇA", "OCULOS", "CARRINHO", "CARRO", "PELUCIA",
                    "MINIATURA", "LIVRO", "ACTION FIGURE", "BICICLETA", "TRICICLO", "VELOTROL", "SKATE",
                    "BOLA", "PETECA", "PISTA", "BASQUETE", "PANELA", "TINTA", "TABELA", "BLOCO", "EDUCATIVO", "MASSA", "SLIME", "QUEBRA-CABECA",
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
                    json={
                        "categoria": {"id": 14913921},
                        "camposCustomizados": [
                            {"idCampoCustomizado": 14745414, "valor": "370432159"},
                            {"idCampoCustomizado": 14745417, "valor": "Não se aplica"},
                            {"idCampoCustomizado": 14800000, "valor": "Não se aplica"},
                            {"idCampoCustomizado": 14800004, "valor": "Não se aplica"},
                        ],
                    },
                )
                time.sleep(0.35)

            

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

        
    print("RESUMO:", len(skus_no_bling), stats["sem_estoque"], stats["exemplo_pulado"], flush=True)        
    with open("estoque_cache.json", "w") as f:
        json.dump(cache_estoque, f)
    repo = os.getenv("GITHUB_REPOSITORY", "")
    tok = os.getenv("GITHUB_TOKEN", "")
    if repo and tok:
        url_git = f"https://x-access-token:{tok}@github.com/{repo}.git"
        os.system('git config user.name "bot" && git config user.email "bot@github.com"')
        os.system(f'git add fotos estoque_cache.json bling_tokens.json && git commit -m "fotos e cache" && git pull --rebase --autostash {url_git} main && git push {url_git} HEAD:main')


if __name__ == "__main__":
    sincronizar()
