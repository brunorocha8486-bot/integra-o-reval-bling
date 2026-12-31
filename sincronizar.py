import os
import re
import json
import time
import base64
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

TOKEN_FILE = "bling_tokens.json"
CACHE_ESTOQUE_FILE = "estoque_cache.json"
CACHE_NCM_FILE = "ncm_verificados.json"
PASTA_FOTOS = "fotos"

SALDO_DISPONIVEL = 5
ESTOQUE_PAUSA_LIMITE = 15
EMBALAGEM_FIXA = 1.50
SEGURANCA_CPF = 3.00
MARGEM_LIQUIDA = 0.15
COMISSAO_AFILIADO_PCT = float(os.environ.get("COMISSAO_AFILIADO_PCT", "0.065"))

MODO_FOTOS = os.environ.get("MODO_FOTOS", "1").strip() == "1"
CADASTRO_NOVOS_HABILITADO = os.environ.get("CADASTRO_NOVOS_HABILITADO", "1").strip() == "1"
ATUALIZAR_ESTOQUE = os.environ.get("ATUALIZAR_ESTOQUE", "1").strip() == "1"
ATUALIZAR_PRECO = os.environ.get("ATUALIZAR_PRECO", "1").strip() == "1"
LIMITE_NOVOS_POR_RODADA = int(os.environ.get("LIMITE_NOVOS_POR_RODADA", "80"))
LIMITE_FOTOS_POR_RODADA = int(os.environ.get("LIMITE_FOTOS_POR_RODADA", "120"))
MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "1500"))

MAPA_CEST_POR_NCM = {
    "4820.10.00": "16.001.00",
    "9608.10.00": "19.019.00",
    "9503.00.99": "",
}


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


def normalizar_sku_chave(sku):
    s = str(sku or "").strip()
    sem_zeros = s.lstrip("0")
    return sem_zeros if sem_zeros else s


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
    preco_venda = (preco_custo + 4.50 + SEGURANCA_CPF + EMBALAGEM_FIXA) / (1.0 - 0.20 - MARGEM_LIQUIDA)
    if preco_venda >= 80.0:
        preco_venda = (preco_custo + 16.00 + SEGURANCA_CPF + EMBALAGEM_FIXA) / (1.0 - 0.14 - MARGEM_LIQUIDA)
    if preco_venda >= 100.0:
        preco_venda = (preco_custo + 20.00 + SEGURANCA_CPF + EMBALAGEM_FIXA) / (1.0 - 0.14 - MARGEM_LIQUIDA)
    if preco_venda >= 200.0:
        preco_venda = (preco_custo + 26.00 + SEGURANCA_CPF + EMBALAGEM_FIXA) / (1.0 - 0.14 - MARGEM_LIQUIDA)
    return round(preco_venda * (1.0 + max(0.0, COMISSAO_AFILIADO_PCT)), 2)


def normalizar_ncm(ncm_raw):
    digitos = re.sub(r"\D", "", str(ncm_raw or ""))
    if len(digitos) == 8:
        return f"{digitos[:4]}.{digitos[4:6]}.{digitos[6:]}"
    return "9503.00.99"


def formatar_cest(cest_raw):
    digitos = re.sub(r"\D", "", str(cest_raw or ""))
    if len(digitos) == 7:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:]}"
    return ""


def resolver_cest(item, ncm_normalizado, detalhe_bling=None):
    item = item or {}
    for chave in ("cest", "codigoCest", "cestCodigo"):
        cest_reval = formatar_cest(item.get(chave))
        if cest_reval:
            return cest_reval
    cest_mapa = formatar_cest(MAPA_CEST_POR_NCM.get(ncm_normalizado, ""))
    if cest_mapa:
        return cest_mapa
    if isinstance(detalhe_bling, dict):
        trib = detalhe_bling.get("tributacao") or {}
        cest_bling = formatar_cest(trib.get("cest") or detalhe_bling.get("cest"))
        if cest_bling:
            return cest_bling
    return ""


def extrair_gtin(item):
    item = item or {}
    for chave in ("gtin", "ean", "codigoBarras", "codigoBarrasUnit", "codigoBarrasMaster"):
        digitos = re.sub(r"\D", "", str(item.get(chave) or ""))
        if len(digitos) in (8, 12, 13, 14):
            return digitos
    return ""


def calcular_saldo_reval(item):
    est_raw = str(
        (item or {}).get("estoque")
        or (item or {}).get("saldo")
        or (item or {}).get("estoqueDisponivel")
        or (item or {}).get("quantidadeDisponivel")
        or ""
    ).strip().upper()
    if re.match(r"^\d+([.,]\d+)?$", est_raw):
        est_num = float(est_raw.replace(",", "."))
        return SALDO_DISPONIVEL if est_num > ESTOQUE_PAUSA_LIMITE else 0
    if est_raw in ("A", "S", "R", "SIM", "TRUE", "DISPONIVEL", "DISPONÍVEL"):
        return SALDO_DISPONIVEL
    return 0


def req_bling(session, method, url, **kwargs):
    kwargs.setdefault("timeout", 25)
    tentativas = 0
    while True:
        try:
            r = session.request(method, url, **kwargs)
        except requests.RequestException:
            tentativas += 1
            if tentativas >= 3:
                raise
            time.sleep(min(2.0 * tentativas, 6.0))
            continue
        if r.status_code == 429 and tentativas < 5:
            tentativas += 1
            time.sleep(min(2.0 * tentativas, 8.0))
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
    if isinstance(tokens, dict) and tokens.get("refresh_token"):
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
    if not BLING_AUTH_CODE:
        raise Exception("Token do Bling expirado/ausente e BLING_AUTH_CODE nao configurado.")
    r = requests.post(
        f"{BLING_BASE}/oauth/token",
        headers=headers,
        data={"grant_type": "authorization_code", "code": BLING_AUTH_CODE},
        timeout=25,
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
        timeout=60,
    )
    if r.status_code != 200:
        raise Exception(f"Erro ao autenticar na Reval: {r.text}")
    data = r.json()
    return data if isinstance(data, str) else (data.get("token") or data.get("access_token") or str(data))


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


def gerar_links_fotos_reval(reval_token, sku):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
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
            elif isinstance(dados, dict):
                lista = dados.get("models") or dados.get("data") or []
            else:
                lista = []

            os.makedirs(PASTA_FOTOS, exist_ok=True)
            repo = os.getenv("GITHUB_REPOSITORY", "")
            for idx, img in enumerate(lista[:6]):
                if not isinstance(img, dict):
                    continue
                b64_data = img.get("arquivo")
                if not b64_data:
                    continue
                if "," in b64_data:
                    b64_data = b64_data.split(",", 1)[1]
                nome_arq = f"{re.sub(r'[^A-Za-z0-9_-]', '_', sku)}_{idx}.jpg"
                with open(os.path.join(PASTA_FOTOS, nome_arq), "wb") as f_img:
                    f_img.write(base64.b64decode(b64_data))
                if repo:
                    externas.append({"link": f"https://raw.githubusercontent.com/{repo}/main/{PASTA_FOTOS}/{nome_arq}"})
    except Exception as e:
        print("Erro foto:", sku, str(e)[:120], flush=True)
    return externas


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


def codigo_ja_cadastrado(resp_json):
    if not isinstance(resp_json, dict):
        return False
    erro = resp_json.get("error") or {}
    for campo in erro.get("fields") or []:
        if isinstance(campo, dict) and campo.get("element") == "codigo" and campo.get("code") == 4:
            return True
    return False


def lancar_estoque(session, deposito_id, prod_id, saldo, obs):
    if not deposito_id:
        return False
    r_est = req_bling(
        session,
        "POST",
        f"{BLING_BASE}/estoques",
        json={
            "produto": {"id": prod_id},
            "deposito": {"id": deposito_id},
            "operacao": "B",
            "quantidade": saldo,
            "observacoes": obs,
        },
    )
    time.sleep(0.25)
    return r_est.status_code in (200, 201)


def sincronizar():
    inicio = time.monotonic()
    bling_token = get_bling_token()
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {bling_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })

    deposito_id = get_bling_deposito_id(session)
    reval_token = get_reval_token()
    produtos_reval = get_reval_products(reval_token) or []
    print("Total de produtos lidos da Reval:", len(produtos_reval), flush=True)

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})
    if not isinstance(cache_estoque, dict):
        cache_estoque = {}
    cache_ncm = carregar_json(CACHE_NCM_FILE, {})
    if not isinstance(cache_ncm, dict):
        cache_ncm = {}

    skus_no_bling = {}
    skus_norm_bling = {}
    pg_b = 1
    while True:
        rb = req_bling(session, "GET", f"{BLING_BASE}/produtos", params={"pagina": pg_b, "limite": 100})
        if rb.status_code != 200:
            break
        itens_b = (rb.json() or {}).get("data") or []
        if not itens_b:
            break
        for ib in itens_b:
            if ib.get("codigo") and ib.get("id"):
                cod = str(ib["codigo"]).strip()
                skus_no_bling[cod] = ib["id"]
                skus_norm_bling.setdefault(normalizar_sku_chave(cod), ib["id"])
        pg_b += 1
        time.sleep(0.25)

    saldos_bling = {}
    id_para_sku = {v: k for k, v in skus_no_bling.items()}
    todos_ids = list(id_para_sku.keys())
    for idx in range(0, len(todos_ids), 50):
        lote_ids = todos_ids[idx:idx + 50]
        rs = req_bling(session, "GET", f"{BLING_BASE}/estoques/saldos", params={"idsProdutos[]": lote_ids})
        if rs.status_code == 200:
            for item_s in (rs.json() or {}).get("data") or []:
                pid = (item_s.get("produto") or {}).get("id")
                sku_s = id_para_sku.get(pid)
                if sku_s:
                    deps = item_s.get("depositos") or []
                    saldo_val = item_s.get("saldoVirtualTotal")
                    if saldo_val is None and deps:
                        saldo_val = sum(float(d.get("saldoVirtual", 0)) for d in deps)
                    saldos_bling[sku_s] = float(saldo_val or 0)
        time.sleep(0.25)

    criados = 0
    fotos_env = 0
    atualizados_est = 0
    atualizados_preco = 0
    erros = 0

    for item in produtos_reval:
        if time.monotonic() - inicio >= MAX_SEGUNDOS_EXECUCAO:
            break
        sku = str(item.get("codigo") or "").strip()
        if not sku:
            continue

        saldo_alvo = calcular_saldo_reval(item)
        preco_custo = parse_preco(
            item.get("preco") or item.get("precoTabela") or item.get("precoVenda")
            or item.get("precoUnitario") or item.get("valor")
        )
        preco_venda = calcular_preco_venda(preco_custo) if preco_custo > 0 else 0.0
        ncm = normalizar_ncm(item.get("ncm") or cache_ncm.get(sku))
        cache_ncm[sku] = ncm
        cest = resolver_cest(item, ncm)
        gtin = extrair_gtin(item)

        prod_id = skus_no_bling.get(sku) or skus_norm_bling.get(normalizar_sku_chave(sku))

        if prod_id is None:
            if not CADASTRO_NOVOS_HABILITADO or criados >= LIMITE_NOVOS_POR_RODADA:
                continue
            fotos = gerar_links_fotos_reval(reval_token, sku) if (MODO_FOTOS and fotos_env < LIMITE_FOTOS_POR_RODADA) else []
            payload_post = {
                "nome": str(item.get("nome") or item.get("descricao") or f"Produto {sku}").strip()[:120],
                "codigo": sku,
                "preco": preco_venda,
                "tipo": "P",
                "situacao": "A",
                "formato": "S",
                "unidade": "UN",
                "ncm": ncm,
            }
            if cest:
                payload_post["cest"] = cest
            if gtin:
                payload_post["gtin"] = gtin
            if fotos:
                payload_post["midia"] = {"imagens": {"internas": fotos}}

            r_post = req_bling(session, "POST", f"{BLING_BASE}/produtos", json=payload_post)
            time.sleep(0.25)
            if r_post.status_code in (200, 201):
                novo_id = ((r_post.json() or {}).get("data") or {}).get("id")
                if novo_id:
                    skus_no_bling[sku] = novo_id
                    skus_norm_bling[normalizar_sku_chave(sku)] = novo_id
                    criados += 1
                    if fotos:
                        fotos_env += 1
                    if ATUALIZAR_ESTOQUE and lancar_estoque(session, deposito_id, novo_id, saldo_alvo, "Cadastro Reval"):
                        cache_estoque[sku] = saldo_alvo
                        atualizados_est += 1
            else:
                try:
                    if codigo_ja_cadastrado(r_post.json()):
                        skus_norm_bling[normalizar_sku_chave(sku)] = "EXISTENTE"
                        continue
                except Exception:
                    pass
                erros += 1
                print(f"Erro POST {sku}: {r_post.status_code} {r_post.text[:300]}", flush=True)
            continue

        if prod_id == "EXISTENTE":
            continue

        if ATUALIZAR_ESTOQUE:
            precisa_repor = (saldo_alvo == SALDO_DISPONIVEL and saldos_bling.get(sku, SALDO_DISPONIVEL) < SALDO_DISPONIVEL)
            if cache_estoque.get(sku) != saldo_alvo or precisa_repor:
                if lancar_estoque(session, deposito_id, prod_id, saldo_alvo, "Reval"):
                    cache_estoque[sku] = saldo_alvo
                    atualizados_est += 1

        if ATUALIZAR_PRECO and preco_venda > 0 and cache_estoque.get(f"preco_{sku}") != preco_venda:
            payload_upd = {"preco": preco_venda, "ncm": ncm}
            if cest:
                payload_upd["cest"] = cest
            r_upd = req_bling(session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}", json=payload_upd)
            time.sleep(0.25)
            if r_upd.status_code in (200, 201, 204):
                cache_estoque[f"preco_{sku}"] = preco_venda
                atualizados_preco += 1

    salvar_json(CACHE_ESTOQUE_FILE, cache_estoque)
    salvar_json(CACHE_NCM_FILE, cache_ncm)
    print(
        f"RESUMO | Bling: {len(skus_no_bling)} | Criados: {criados} | FotosEnv: {fotos_env} | "
        f"Estoque: {atualizados_est} | Preco: {atualizados_preco} | Erros: {erros}",
        flush=True,
    )

    repo = os.getenv("GITHUB_REPOSITORY", "")
    tok = os.getenv("GITHUB_TOKEN", "")
    if repo and tok:
        url_git = f"https://x-access-token:{tok}@github.com/{repo}.git"
        os.system('git config user.name "bot" && git config user.email "bot@github.com"')
        os.system(
            f'git add {PASTA_FOTOS} {CACHE_ESTOQUE_FILE} {CACHE_NCM_FILE} {TOKEN_FILE} && '
            f'git commit -m "fotos e cache" ; git pull --rebase --autostash {url_git} main && git push {url_git} HEAD:main'
        )


if __name__ == "__main__":
    sincronizar()
