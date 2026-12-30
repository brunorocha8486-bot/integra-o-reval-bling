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

# Regras de estoque de seguranca e precificacao
SALDO_DISPONIVEL = 5
ESTOQUE_PAUSA_LIMITE = 15

EMBALAGEM_FIXA = 1.50
SEGURANCA_CPF = 3.00
MARGEM_LIQUIDA = 0.15
COMISSAO_AFILIADO_PCT = float(os.environ.get("COMISSAO_AFILIADO_PCT", "0.065"))

# Filtros opcionais (se vazios, atualiza todos os SKUs existentes no Bling)
FILTRO_TEXTO = os.environ.get("FILTRO_TEXTO", "").strip().lower()
FILTRO_EXCLUIR = [
    t.strip().lower()
    for t in os.environ.get("FILTRO_EXCLUIR", "").split(",")
    if t.strip()
]

MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "1500"))
ATUALIZAR_PRECO = os.environ.get("ATUALIZAR_PRECO", "0").strip() == "1"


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


def passa_filtro_produto(item):
    if not FILTRO_TEXTO and not FILTRO_EXCLUIR:
        return True
    item = item or {}
    texto = " ".join(
        str(item.get(k) or "")
        for k in ("codigo", "sku", "nome", "descricao", "titulo", "marca", "infAdicionais")
    ).lower()
    if FILTRO_TEXTO and FILTRO_TEXTO not in texto:
        return False
    if any(termo in texto for termo in FILTRO_EXCLUIR):
        return False
    return True


def parse_preco(valor):
    if valor is None:
        return 0.0
    if isinstance(valor, (int, float)):
        return float(valor)
    txt = str(valor).replace("R$", "").replace("kg", "").replace("KG", "").replace("g", "").replace("G", "")
    txt = txt.replace(".", "").replace(",", ".").strip()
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

    fator_afiliado = 1.0 + max(0.0, COMISSAO_AFILIADO_PCT)
    return round(preco_venda * fator_afiliado, 2)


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
    ultimo_erro = None
    for tentativa in range(1, 4):
        try:
            r = requests.get(
                f"{REVAL_BASE}/get-token",
                params={"username": REVAL_USER, "password": REVAL_PASS},
                verify=False,
                timeout=60,
            )
            if r.status_code != 200:
                raise Exception(f"Erro ao autenticar na Reval: {r.text}")
            data = r.json()
            if isinstance(data, str):
                return data
            return data.get("token") or data.get("access_token") or str(data)
        except Exception as exc:
            ultimo_erro = exc
            if tentativa < 3:
                time.sleep(5 * tentativa)
    raise ultimo_erro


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


def sincronizar():
    inicio = time.monotonic()
    print(
        f"Iniciando (SOMENTE ESTOQUE; ATUALIZAR_PRECO={int(ATUALIZAR_PRECO)}) | "
        f"FILTRO_TEXTO='{FILTRO_TEXTO}' | FILTRO_EXCLUIR={FILTRO_EXCLUIR}",
        flush=True,
    )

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
    total_reval_bruto = len(produtos_reval)
    if FILTRO_TEXTO or FILTRO_EXCLUIR:
        produtos_reval = [it for it in produtos_reval if passa_filtro_produto(it)]
    total_reval = len(produtos_reval)
    print(f"Reval filtrada: {total_reval}/{total_reval_bruto}", flush=True)

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})

    skus_no_bling = {}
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
                skus_no_bling[str(ib["codigo"]).strip()] = ib["id"]
        pg_b += 1
        time.sleep(0.20)

    print(f"Total SKUs no Bling: {len(skus_no_bling)}", flush=True)

    saldos_bling = {}
    id_para_sku = {v: k for k, v in skus_no_bling.items()}
    todos_ids = list(id_para_sku.keys())
    for idx in range(0, len(todos_ids), 50):
        if time.monotonic() - inicio > MAX_SEGUNDOS_EXECUCAO * 0.30:
            break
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
        time.sleep(0.20)

    atualizados_est = 0
    atualizados_preco = 0
    erros_loop = 0
    parou_por_tempo = False

    for i, item in enumerate(produtos_reval, start=1):
        if time.monotonic() - inicio >= MAX_SEGUNDOS_EXECUCAO:
            parou_por_tempo = True
            break

        sku = str(item.get("codigo") or "").strip()
        if not sku or sku not in skus_no_bling:
            continue

        prod_id = skus_no_bling[sku]
        est_raw = str(
            item.get("estoque") or item.get("saldo") or item.get("estoqueDisponivel")
            or item.get("quantidadeDisponivel") or ""
        ).strip().upper()
        est_num = float(est_raw.replace(",", ".")) if re.match(r"^\d+([.,]\d+)?$", est_raw) else -1
        disponivel = (est_num > ESTOQUE_PAUSA_LIMITE) if est_num >= 0 else (
            est_raw in ("A", "S", "R", "SIM", "TRUE", "DISPONIVEL", "DISPONÍVEL")
        )
        estoque_seguro = SALDO_DISPONIVEL if disponivel else 0

        precisa_repor = (
            estoque_seguro == SALDO_DISPONIVEL
            and saldos_bling.get(sku, SALDO_DISPONIVEL) < SALDO_DISPONIVEL
        )
        if cache_estoque.get(sku) != estoque_seguro or precisa_repor:
            if deposito_id:
                r_est = req_bling(
                    session, "POST", f"{BLING_BASE}/estoques",
                    json={
                        "produto": {"id": prod_id},
                        "deposito": {"id": deposito_id},
                        "operacao": "B",
                        "quantidade": estoque_seguro,
                        "observacoes": f"Reval status: {est_raw}",
                    },
                )
                time.sleep(0.20)
                if r_est.status_code in (200, 201):
                    cache_estoque[sku] = estoque_seguro
                    atualizados_est += 1
                else:
                    erros_loop += 1

        if ATUALIZAR_PRECO:
            preco_custo = parse_preco(
                item.get("preco") or item.get("precoTabela") or item.get("precoVenda")
                or item.get("precoUnitario") or item.get("valor")
            )
            preco_venda = calcular_preco_venda(preco_custo) if preco_custo > 0 else 0.0
            if preco_venda > 0 and cache_estoque.get(f"preco_{sku}") != preco_venda:
                r_preco = req_bling(
                    session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}",
                    json={"preco": preco_venda},
                )
                time.sleep(0.20)
                if r_preco.status_code in (200, 201, 204):
                    cache_estoque[f"preco_{sku}"] = preco_venda
                    atualizados_preco += 1
                else:
                    erros_loop += 1

    salvar_json(CACHE_ESTOQUE_FILE, cache_estoque)
    print(
        f"RESUMO | Bling: {len(skus_no_bling)} | Estoque: {atualizados_est} | "
        f"Preco: {atualizados_preco} | Erros: {erros_loop} | ParouTempo: {parou_por_tempo}",
        flush=True,
    )


if __name__ == "__main__":
    sincronizar()
