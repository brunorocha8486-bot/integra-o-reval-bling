import os
import re
import io
import json
import time
import base64
import requests
import urllib3
from PIL import Image, ImageEnhance

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

REVAL_BASE = "https://" + "api.reval.net/api"
BLING_BASE = "https://" + "api.bling.com.br/Api/v3"

REVAL_USER = os.environ.get("REVAL_USER", "")
REVAL_PASS = os.environ.get("REVAL_PASS", "")
BLING_CLIENT_ID = os.environ.get("BLING_CLIENT_ID", "")
BLING_CLIENT_SECRET = os.environ.get("BLING_CLIENT_SECRET", "")
BLING_AUTH_CODE = os.environ.get("BLING_AUTH_CODE", "")

GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")

TOKEN_FILE = "bling_tokens.json"
CACHE_ESTOQUE_FILE = "estoque_cache.json"
CACHE_FOTOS_FILE = "fotos_enviadas_bling.json"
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
PREENCHER_MARCA = os.environ.get("PREENCHER_MARCA", "0").strip() == "1"
ATUALIZAR_ESTOQUE = os.environ.get("ATUALIZAR_ESTOQUE", "1").strip() == "1"
ATUALIZAR_PRECO = os.environ.get("ATUALIZAR_PRECO", "0").strip() == "1"
FORCAR_REENVIO_FOTOS = os.environ.get("FORCAR_REENVIO_FOTOS", "0").strip() == "1"

MIN_FOTOS_PRODUTO = int(os.environ.get("MIN_FOTOS_PRODUTO", "3"))
LIMITE_NOVOS_POR_RODADA = int(os.environ.get("LIMITE_NOVOS_POR_RODADA", "80"))
LIMITE_FOTOS_POR_RODADA = int(os.environ.get("LIMITE_FOTOS_POR_RODADA", "120"))
MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "1200"))

FILTRO_TEXTO = os.environ.get("FILTRO_TEXTO", "").strip().lower()
FILTRO_EXCLUIR = [
    t.strip().lower()
    for t in os.environ.get("FILTRO_EXCLUIR", "cadeira,guarda-sol,guarda sol,acessorio,balao").split(",")
    if t.strip()
]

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


def extrair_urls_imagens(item):
    urls = []
    candidatos = [
        item.get("imagens"), item.get("fotos"), item.get("urlImagem"),
        item.get("imagem"), item.get("foto"), item.get("imagensUrl"), item.get("urlFotos"),
    ]
    for c in candidatos:
        if isinstance(c, str) and c.startswith("http"):
            urls.append(c.strip())
        elif isinstance(c, list):
            for entry in c:
                if isinstance(entry, str) and entry.startswith("http"):
                    urls.append(entry.strip())
                elif isinstance(entry, dict):
                    u = entry.get("url") or entry.get("link") or entry.get("imagem") or entry.get("foto")
                    if isinstance(u, str) and u.startswith("http"):
                        urls.append(u.strip())
    return list(dict.fromkeys(urls))


def calcular_saldo_reval(item):
    est_raw = str((item or {}).get("estoque") or (item or {}).get("saldo") or "").strip().upper()
    if re.match(r"^\d+([.,]\d+)?$", est_raw):
        est_num = float(est_raw.replace(",", "."))
        return SALDO_DISPONIVEL if est_num > ESTOQUE_PAUSA_LIMITE else 0
    if est_raw in ("A", "S", "R", "SIM", "TRUE", "DISPONIVEL", "DISPONÍVEL"):
        return SALDO_DISPONIVEL
    return 0


def req_bling(session, method, url, **kwargs):
    kwargs.setdefault("timeout", 20)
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
    if not isinstance(tokens, dict):
        tokens = {}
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
            return data if isinstance(data, str) else (data.get("token") or data.get("access_token") or str(data))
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


def preparar_fotos_locais(sku, urls_reval):
    os.makedirs(PASTA_FOTOS, exist_ok=True)
    imagens_base = []
    for u in urls_reval[:MIN_FOTOS_PRODUTO]:
        try:
            resp = requests.get(u, timeout=12, verify=False)
            if resp.status_code == 200 and resp.content:
                imagens_base.append(Image.open(io.BytesIO(resp.content)).convert("RGB"))
        except Exception:
            continue
    if not imagens_base:
        return []

    while len(imagens_base) < MIN_FOTOS_PRODUTO:
        base = imagens_base[0]
        if len(imagens_base) == 1:
            w, h = base.size
            imagens_base.append(base.crop((int(w * 0.06), int(h * 0.06), int(w * 0.94), int(h * 0.94))).resize((w, h)))
        else:
            imagens_base.append(ImageEnhance.Contrast(base).enhance(1.08))

    repo = GITHUB_REPOSITORY or "brunorocha8486-bot/integra-o-reval-bling"
    urls_raw = []
    for idx, img in enumerate(imagens_base[:MIN_FOTOS_PRODUTO]):
        nome_arq = f"{re.sub(r'[^A-Za-z0-9_-]', '_', sku)}_{idx}.jpg"
        img.save(os.path.join(PASTA_FOTOS, nome_arq), format="JPEG", quality=86, optimize=True)
        urls_raw.append(f"https://raw.githubusercontent.com/{repo}/{GITHUB_BRANCH}/{PASTA_FOTOS}/{nome_arq}")
    return urls_raw


def montar_payload_produto(item, preco_venda, urls_raw, cache_ncm, incluir_gtin=True, incluir_midia=True):
    if not isinstance(cache_ncm, dict):
        cache_ncm = {}
    sku = str(item.get("codigo") or "").strip()
    nome = str(item.get("nome") or item.get("descricao") or f"Produto {sku}").strip()[:120]
    marca = str(item.get("marca") or "").strip()
    gtin = extrair_gtin(item)
    ncm = normalizar_ncm(item.get("ncm") or cache_ncm.get(sku))
    cache_ncm[sku] = ncm

    payload = {
        "nome": nome,
        "codigo": sku,
        "preco": preco_venda,
        "tipo": "P",
        "situacao": "A",
        "formato": "S",
        "unidade": "UN",
        "ncm": ncm,
    }
    cest = resolver_cest(item, ncm)
    if cest:
        payload["cest"] = cest
    if incluir_gtin and gtin:
        payload["gtin"] = gtin
    if PREENCHER_MARCA and marca:
        payload["marca"] = marca
    if incluir_midia and urls_raw:
        payload["midia"] = {"imagens": {"internas": [{"link": u} for u in urls_raw]}}
    return payload


def codigo_ja_cadastrado(resp_json):
    if not isinstance(resp_json, dict):
        return False
    erro = resp_json.get("error") or {}
    for campo in erro.get("fields") or []:
        if isinstance(campo, dict) and campo.get("element") == "codigo" and campo.get("code") == 4:
            return True
    return False


def lancar_estoque_bling(session, deposito_id, prod_id, saldo, obs):
    if not deposito_id:
        return False
    r_est = req_bling(
        session, "POST", f"{BLING_BASE}/estoques",
        json={
            "produto": {"id": prod_id},
            "deposito": {"id": deposito_id},
            "operacao": "B",
            "quantidade": saldo,
            "observacoes": obs,
        },
    )
    time.sleep(0.20)
    return r_est.status_code in (200, 201)


def sincronizar():
    inicio = time.monotonic()
    print(
        f"Sincronizar COM ESTOQUE | NOVOS={int(CADASTRO_NOVOS_HABILITADO)} | FOTOS={int(MODO_FOTOS)} | "
        f"ESTOQUE={int(ATUALIZAR_ESTOQUE)} | FORCAR={int(FORCAR_REENVIO_FOTOS)}",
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
    total_bruto = len(produtos_reval)
    if FILTRO_TEXTO or FILTRO_EXCLUIR:
        produtos_reval = [it for it in produtos_reval if passa_filtro_produto(it)]
    print(f"Reval filtrada: {len(produtos_reval)}/{total_bruto}", flush=True)

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})
    if not isinstance(cache_estoque, dict):
        cache_estoque = {}

    cache_fotos = carregar_json(CACHE_FOTOS_FILE, [])
    fotos_set = set(str(x) for x in cache_fotos) if isinstance(cache_fotos, list) else set()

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
        time.sleep(0.15)

    print(f"Total SKUs no Bling: {len(skus_no_bling)}", flush=True)

    criados = 0
    duplicados_ignorados = 0
    fotos_enviadas = 0
    sem_foto_reval = 0
    estoque_atualizado = 0
    erros = 0
    parou_tempo = False

    for item in produtos_reval:
        if time.monotonic() - inicio >= MAX_SEGUNDOS_EXECUCAO:
            parou_tempo = True
            break
        if criados >= LIMITE_NOVOS_POR_RODADA and (not MODO_FOTOS or fotos_enviadas >= LIMITE_FOTOS_POR_RODADA):
            break

        sku = str(item.get("codigo") or "").strip()
        if not sku:
            continue

        preco_custo = parse_preco(
            item.get("preco") or item.get("precoTabela") or item.get("precoVenda")
            or item.get("precoUnitario") or item.get("valor")
        )
        preco_venda = calcular_preco_venda(preco_custo) if preco_custo > 0 else 0.0

        prod_id = skus_no_bling.get(sku) or skus_norm_bling.get(normalizar_sku_chave(sku))

        if prod_id is None:
            if not CADASTRO_NOVOS_HABILITADO or criados >= LIMITE_NOVOS_POR_RODADA:
                continue
            urls_raw = preparar_fotos_locais(sku, extrair_urls_imagens(item)) if MODO_FOTOS else []
            tentativas_payload = [
                montar_payload_produto(item, preco_venda, urls_raw, cache_ncm, incluir_gtin=True, incluir_midia=bool(urls_raw)),
                montar_payload_produto(item, preco_venda, urls_raw, cache_ncm, incluir_gtin=False, incluir_midia=bool(urls_raw)),
                montar_payload_produto(item, preco_venda, urls_raw, cache_ncm, incluir_gtin=False, incluir_midia=False),
            ]
            r_post = None
            for payload_novo in tentativas_payload:
                r_post = req_bling(session, "POST", f"{BLING_BASE}/produtos", json=payload_novo)
                time.sleep(0.20)
                if r_post.status_code in (200, 201):
                    break
                try:
                    if codigo_ja_cadastrado(r_post.json()):
                        break
                except Exception:
                    pass
                if r_post.status_code != 400:
                    break

            if r_post is not None and r_post.status_code in (200, 201):
                novo_id = ((r_post.json() or {}).get("data") or {}).get("id")
                if novo_id:
                    skus_no_bling[sku] = novo_id
                    skus_norm_bling[normalizar_sku_chave(sku)] = novo_id
                    criados += 1
                    if payload_novo.get("midia"):
                        fotos_set.add(str(novo_id))
                        fotos_enviadas += 1
                    if ATUALIZAR_ESTOQUE and deposito_id:
                        saldo = calcular_saldo_reval(item)
                        if lancar_estoque_bling(session, deposito_id, novo_id, saldo, "Cadastro Reval"):
                            cache_estoque[sku] = saldo
                            estoque_atualizado += 1
            else:
                ja_existe = False
                try:
                    ja_existe = r_post is not None and codigo_ja_cadastrado(r_post.json())
                except Exception:
                    ja_existe = False
                if ja_existe:
                    duplicados_ignorados += 1
                    skus_norm_bling[normalizar_sku_chave(sku)] = "EXISTENTE"
                    continue
                erros += 1
                msg = r_post.text[:800] if r_post is not None else "sem resposta"
                print(f"Erro POST {sku}: {r_post.status_code if r_post else ''} {msg}", flush=True)
            continue

        if prod_id == "EXISTENTE":
            continue

        if MODO_FOTOS and fotos_enviadas < LIMITE_FOTOS_POR_RODADA:
            if FORCAR_REENVIO_FOTOS or str(prod_id) not in fotos_set:
                urls_raw = preparar_fotos_locais(sku, extrair_urls_imagens(item))
                if urls_raw:
                    ncm_put = normalizar_ncm(item.get("ncm") or cache_ncm.get(sku))
                    cache_ncm[sku] = ncm_put
                    payload_put = {
                        "nome": str(item.get("nome") or item.get("descricao") or f"Produto {sku}").strip()[:120],
                        "codigo": sku,
                        "preco": preco_venda,
                        "tipo": "P",
                        "situacao": "A",
                        "formato": "S",
                        "ncm": ncm_put,
                        "midia": {"imagens": {"internas": [{"link": u} for u in urls_raw]}},
                    }
                    cest_put = resolver_cest(item, ncm_put)
                    if cest_put:
                        payload_put["cest"] = cest_put
                    if PREENCHER_MARCA and item.get("marca"):
                        payload_put["marca"] = str(item.get("marca")).strip()
                    r_put = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload_put)
                    time.sleep(0.20)
                    if r_put.status_code in (200, 201, 204):
                        fotos_set.add(str(prod_id))
                        fotos_enviadas += 1
                    else:
                        erros += 1
                        print(f"Erro PUT {sku}: {r_put.status_code} {r_put.text[:800]}", flush=True)
                else:
                    sem_foto_reval += 1

        if ATUALIZAR_ESTOQUE and deposito_id:
            saldo = calcular_saldo_reval(item)
            if cache_estoque.get(sku) != saldo:
                if lancar_estoque_bling(session, deposito_id, prod_id, saldo, "Reval"):
                    cache_estoque[sku] = saldo
                    estoque_atualizado += 1

    salvar_json(CACHE_ESTOQUE_FILE, cache_estoque)
    salvar_json(CACHE_FOTOS_FILE, sorted(fotos_set))
    salvar_json(CACHE_NCM_FILE, cache_ncm)
    print(
        f"RESUMO | Bling: {len(skus_no_bling)} | Criados: {criados} | Duplicados: {duplicados_ignorados} | "
        f"FotosEnv: {fotos_enviadas} | SemFotoReval: {sem_foto_reval} | Estoque: {estoque_atualizado} | "
        f"Erros: {erros} | ParouTempo: {parou_tempo}",
        flush=True,
    )


if __name__ == "__main__":
    sincronizar()
