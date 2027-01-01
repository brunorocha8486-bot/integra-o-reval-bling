import os
import re
import json
import time
import base64
import hashlib
import subprocess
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
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "") or "brunorocha8486-bot/integra-o-reval-bling"
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")

TOKEN_FILE = "bling_tokens.json"
CACHE_ESTOQUE_FILE = "estoque_cache.json"
ESTADO_NCM_FILE = "ncm_verificados.json"
FOTOS_BLING_FILE = "fotos_enviadas_bling.json"
CACHE_FOTOS_DIR = "fotos"
CACHE_FOTOS_INDEX = os.path.join(CACHE_FOTOS_DIR, "index.json")

# Regras fiscais, estoque e precificacao
NCM_PADRAO = "9503.00.99"
ORIGEM_PADRAO = 0
CONDICAO_PADRAO = 1
SALDO_DISPONIVEL = 5
ESTOQUE_PAUSA_LIMITE = int(os.environ.get("ESTOQUE_PAUSA_LIMITE", "15"))

EMBALAGEM_FIXA = 1.50
SEGURANCA_CPF = 3.00
MARGEM_LIQUIDA = 0.15
COMISSAO_AFILIADO_PCT = float(os.environ.get("COMISSAO_AFILIADO_PCT", "0.065"))

# Limites e comportamento por rodada
LIMITE_NOVOS_POR_RODADA = int(os.environ.get("LIMITE_NOVOS_POR_RODADA", "80"))
LIMITE_PUT_POR_RODADA = int(os.environ.get("LIMITE_PUT_POR_RODADA", "80"))
LIMITE_FOTOS_EXISTENTES_POR_RODADA = int(os.environ.get("LIMITE_FOTOS_EXISTENTES_POR_RODADA", "80"))
LIMITE_FOTOS_NO_MODO_NORMAL = int(os.environ.get("LIMITE_FOTOS_NO_MODO_NORMAL", "40"))
MAX_BUSCAS_FOTO_POR_RODADA = int(os.environ.get("MAX_BUSCAS_FOTO_POR_RODADA", "180"))
MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "1500"))
MAX_SEGUNDOS_FOTOS_EXISTENTES = int(os.environ.get("MAX_SEGUNDOS_FOTOS_EXISTENTES", "180"))

MODO_FOTOS = os.environ.get("MODO_FOTOS", "1").strip() == "1"
CADASTRO_NOVOS_HABILITADO = os.environ.get("CADASTRO_NOVOS_HABILITADO", "1").strip() == "1"
ATUALIZAR_ESTOQUE_SEMPRE = os.environ.get("ATUALIZAR_ESTOQUE_SEMPRE", "1").strip() == "1"
ATUALIZAR_ESPECIFICACOES_EXISTENTES = os.environ.get("ATUALIZAR_ESPECIFICACOES_EXISTENTES", "1").strip() == "1"
ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL = (
    os.environ.get("ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL", "1").strip() == "1"
)
SALVAR_FOTOS_NO_DISCO = os.environ.get("SALVAR_FOTOS_NO_DISCO", "1").strip() == "1"
USAR_HASH_NO_NOME_FOTO = os.environ.get("USAR_HASH_NO_NOME_FOTO", "0").strip() == "1"
MIN_FOTOS_PARA_CRIAR = int(os.environ.get("MIN_FOTOS_PARA_CRIAR", "1"))
MIN_FOTOS_EXIBICAO = int(os.environ.get("MIN_FOTOS_EXIBICAO", "3"))
DUPLICAR_FOTOS_MINIMO = os.environ.get("DUPLICAR_FOTOS_MINIMO", "1").strip() == "1"

MAPA_CEST_POR_NCM = {
    "4820.10.00": "16.001.00",
    "9608.10.00": "19.019.00",
    "9503.00.99": "",
}

# Regras de brinquedos
CATEGORIA_BRINQUEDO_ID = 14913921
CAMPOS_CUSTOM_BRINQUEDO = [
    {"idCampoCustomizado": 14745414, "valor": 370432159},
    {"idCampoCustomizado": 14745417, "valor": "Não se aplica"},
    {"idCampoCustomizado": 14800000, "valor": "Não se aplica"},
    {"idCampoCustomizado": 14800004, "valor": "Não se aplica"},
]
PALAVRAS_BRINQUEDO = [
    "JOGO", "BRINQUEDO", "BONECO", "PELUCIA", "MINIATURA", "ACTION FIGURE",
    "BICICLETA", "TRICICLO", "VELOTROL", "SKATE", "BOLA", "PETECA", "PIPA",
    "RAQUETE", "PATINETE", "BLOCOS", "LEGO", "SLIME", "AMOEBAS", "AMOEBA",
    "PISTA", "COZINHA INFANTIL", "FERREMENTAS INFANTIL", "CUBO MAGICO",
    "XADREZ", "DAMA", "KIT MEDICO", "IOIO", "BONECA", "CARRINHO",
    "MASSA DE MODELAR", "MASSA PARA MODELAR", "MASSINHA",
    "QUEBRA-CABECA", "QUEBRA CABECA", "DOMINO", "BARALHO", "PUZZLE",
]
PALAVRAS_RADIO = [
    "BLUETOOTH", "BLUET.", "WIFI", "WI-FI", "CONTROLE", "RADIO", "PILHA", "BATERIA",
]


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


def parse_numero(valor):
    if valor is None:
        return 0.0
    if isinstance(valor, (int, float)):
        return float(valor)
    txt = str(valor).replace("R$", "").replace("kg", "").replace("KG", "").replace("cm", "").replace("CM", "")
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
    return round(preco_venda * (1.0 + max(0.0, COMISSAO_AFILIADO_PCT)), 2)


def normalizar_ncm(item, ncm_atual=""):
    item = item or {}
    bruto = str(item.get("ncm") or item.get("classificacaoFiscal") or ncm_atual or "").strip()
    digitos = re.sub(r"\D", "", bruto)
    if len(digitos) == 8:
        return f"{digitos[:4]}.{digitos[4:6]}.{digitos[6:]}"
    return NCM_PADRAO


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


def extrair_gtin_valido(item, data_prod=None):
    data_prod = data_prod or {}
    item = item or {}
    for fonte, chaves in (
        (data_prod, ("gtin", "gtinEmbalagem")),
        (item, ("gtin", "ean", "codigoBarras", "codigoBarrasUnit", "codigoBarrasMaster")),
    ):
        for chave in chaves:
            digitos = re.sub(r"\D", "", str(fonte.get(chave) or ""))
            if len(digitos) in (8, 12, 13, 14):
                return digitos
    return ""


def extrair_qtd_embalagem(item, texto_referencia=""):
    item = item or {}
    campos = (
        "embalagem", "qtdeEmbalagem", "quantidadeEmbalagem", "qtdEmbalagem",
        "fator", "multiplo", "unidades", "qtdeUnidades", "quantidadeUnidades",
        "qtdePorCaixa", "pack",
    )
    for campo in campos:
        val = item.get(campo)
        if val is None or str(val).strip() == "":
            continue
        qtd = int(round(parse_numero(val)))
        if 1 < qtd <= 999:
            return qtd

    txt = f" {str(texto_referencia or '').upper()} "
    padroes = [
        r"\bC/?\s*(\d{1,3})\s*(?:UN|UND|UNID|UNI|PCS|PC)\b",
        r"\b(?:PCT|PACOTE|PACK|KIT|CX|CAIXA|DISPLAY|DISP|CJ|CONJ|CARTELA|BLISTER)\s*(?:C/?|COM)?\s*(\d{1,3})\b",
        r"\b(\d{1,3})\s*(?:UNIDADES|UNIDS|UNID\.?|UND\.?|PECAS|PEÇAS)\b",
        r"(?<!\d/)\b(\d{1,3})\s*X\b(?!\s*\d)",
    ]
    for padrao in padroes:
        m = re.search(padrao, txt)
        if m:
            qtd = int(m.group(1))
            if 1 < qtd <= 999:
                return qtd
    return 1


def montar_nome_produto(item, sku):
    item = item or {}
    tipo_nome = str(item.get("nome") or "").strip()
    desc_base = str(item.get("descricao") or item.get("titulo") or f"Produto {sku}").strip()
    marca_txt = str(item.get("marca") or "").strip()
    inf_add = str(item.get("infAdicionais") or item.get("descricaoComplementar") or "").strip()

    if tipo_nome and tipo_nome.upper() not in desc_base.upper():
        nome = f"{tipo_nome} {desc_base}"
    else:
        nome = desc_base
    if marca_txt and marca_txt.upper() not in nome.upper():
        nome = f"{nome} {marca_txt}"
    nome = " ".join(nome.split()).strip()

    qtd_emb = extrair_qtd_embalagem(item, f"{nome} {inf_add}")
    sufixo = f" - C/ {qtd_emb} UN" if qtd_emb > 1 else " - 1 UN"
    nome_sem_sufixo = re.sub(r"\s*-\s*(?:C/\s*\d+\s*UN|\d+\s*UN)\s*$", "", nome, flags=re.IGNORECASE).strip()
    base = nome_sem_sufixo[: max(1, 120 - len(sufixo))].rstrip()
    return f"{base}{sufixo}"[:120]


def extrair_especificacoes(item, data_prod=None):
    item = item or {}
    origem = data_prod or {}

    peso_liq = parse_numero(item.get("pesoLiquido") or item.get("peso"))
    peso_bruto = parse_numero(item.get("pesoBruto") or item.get("peso"))
    if peso_liq <= 0:
        peso_liq = parse_numero(origem.get("pesoLiquido")) or 0.2
    if peso_bruto <= 0:
        peso_bruto = parse_numero(origem.get("pesoBruto")) or peso_liq

    dim_orig = origem.get("dimensoes") or {}
    largura = parse_numero(item.get("largura")) or parse_numero(dim_orig.get("largura"))
    altura = parse_numero(item.get("altura")) or parse_numero(dim_orig.get("altura"))
    profundidade = (
        parse_numero(item.get("comprimento") or item.get("profundidade"))
        or parse_numero(dim_orig.get("profundidade"))
    )

    marca = str(item.get("marca") or origem.get("marca") or "").strip()
    return {
        "marca": marca,
        "pesoLiquido": round(peso_liq, 3),
        "pesoBruto": round(peso_bruto, 3),
        "dimensoes": {
            "largura": largura if largura >= 1 else 10,
            "altura": altura if altura >= 1 else 2,
            "profundidade": profundidade if profundidade >= 1 else 15,
            "unidadeMedida": 1,
        },
    }


def avaliar_estoque_reval(item):
    item = item or {}
    est_raw = str(
        item.get("estoque")
        or item.get("saldo")
        or item.get("estoqueDisponivel")
        or item.get("quantidadeDisponivel")
        or ""
    ).strip().upper()
    if re.match(r"^\d+([.,]\d+)?$", est_raw):
        est_num = float(est_raw.replace(",", "."))
        acima_margem = est_num > ESTOQUE_PAUSA_LIMITE
        saldo_bling = SALDO_DISPONIVEL if acima_margem else 0
        return acima_margem, saldo_bling, est_raw, est_num
    disponivel = est_raw in ("A", "S", "R", "SIM", "TRUE", "DISPONIVEL", "DISPONÍVEL")
    return disponivel, (SALDO_DISPONIVEL if disponivel else 0), est_raw, -1.0


def completar_fotos_minimo(externas, minimo=3, maximo=6):
    lista = []
    for entry in (externas or []):
        link = entry.get("link") if isinstance(entry, dict) else entry
        if link and not any(x.get("link") == link for x in lista):
            lista.append({"link": link})
        if len(lista) >= maximo:
            return lista
    if not lista:
        return []
    if DUPLICAR_FOTOS_MINIMO:
        idx = 0
        alvo = min(max(1, int(minimo)), maximo)
        while len(lista) < alvo and len(lista) < maximo:
            lista.append({"link": lista[idx % len(lista)]["link"]})
            idx += 1
    return lista


def montar_payload_midia(externas):
    completas = completar_fotos_minimo(externas, minimo=MIN_FOTOS_EXIBICAO, maximo=6)
    return {"imagens": {"imagensURL": completas}}


def produto_tem_midia(data_prod):
    midia = (data_prod or {}).get("midia") or {}
    imagens = midia.get("imagens") or {}
    return bool(imagens.get("internas") or imagens.get("externas") or imagens.get("imagensURL"))


def req_bling(session, method, url, **kwargs):
    kwargs.setdefault("timeout", 25)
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
        timeout=45,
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


def lancar_estoque_bling(session, deposito_id, prod_id, saldo, obs):
    if not deposito_id or not prod_id:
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
            "observacoes": obs[:120],
        },
    )
    time.sleep(0.25)
    return r_est.status_code in (200, 201)


def aplicar_regras_brinquedo(session, prod_id, nome_prod):
    nome_up = str(nome_prod or "").upper()
    eh_brinquedo = any(k in nome_up for k in PALAVRAS_BRINQUEDO)
    tem_radio = any(k in nome_up for k in PALAVRAS_RADIO)
    if not (prod_id and eh_brinquedo and not tem_radio):
        return
    try:
        req_bling(session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}", json={"categoria": {"id": CATEGORIA_BRINQUEDO_ID}})
        time.sleep(0.20)
        req_bling(session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}", json={"camposCustomizados": CAMPOS_CUSTOM_BRINQUEDO})
        time.sleep(0.20)
    except Exception as exc:
        print(f"Aviso brinquedo {prod_id}: {str(exc)[:120]}", flush=True)


def publicar_fotos_github():
    if not (SALVAR_FOTOS_NO_DISCO and GITHUB_TOKEN and GITHUB_REPOSITORY and os.path.isdir(CACHE_FOTOS_DIR)):
        return False
    url_git = f"https://x-access-token:{GITHUB_TOKEN}@github.com/{GITHUB_REPOSITORY}.git"
    try:
        subprocess.run(["git", "config", "user.name", "bot"], check=False)
        subprocess.run(["git", "config", "user.email", "bot@github.com"], check=False)
        subprocess.run(["git", "add", CACHE_FOTOS_DIR], check=False)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], check=False)
        if diff.returncode == 0:
            return True
        c = subprocess.run(["git", "commit", "-m", "Atualizar fotos Reval"], check=False, capture_output=True, text=True)
        if c.returncode != 0:
            return False
        subprocess.run(["git", "pull", "--rebase", "--autostash", url_git, GITHUB_BRANCH], check=False)
        p = subprocess.run(["git", "push", url_git, f"HEAD:{GITHUB_BRANCH}"], check=False, capture_output=True, text=True)
        if p.returncode == 0:
            time.sleep(5)
            return True
        return False
    except Exception as exc:
        print("Erro publicar_fotos_github:", str(exc)[:140], flush=True)
        return False


def fotos_em_disco_para_sku(sku):
    if not os.path.isdir(CACHE_FOTOS_DIR):
        return []
    padrao = re.compile(rf"^{re.escape(str(sku))}_\d+(_[0-9a-fA-F]+)?\.jpg$")
    externas = []
    for nome_arq in sorted(os.listdir(CACHE_FOTOS_DIR)):
        if padrao.match(nome_arq) and GITHUB_REPOSITORY:
            link = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/{GITHUB_BRANCH}/fotos/{nome_arq}"
            if not any(e.get("link") == link for e in externas):
                externas.append({"link": link})
    return externas[:6]


def baixar_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
    baixou_novo = False

    chave_sku = f"sku_{sku}"
    if isinstance(cache_fotos, dict) and cache_fotos.get(chave_sku):
        for nome_arq in cache_fotos[chave_sku]:
            caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
            link = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/{GITHUB_BRANCH}/fotos/{nome_arq}"
            if os.path.exists(caminho) and not any(e.get("link") == link for e in externas):
                externas.append({"link": link})
        if externas:
            return externas, False

    if SALVAR_FOTOS_NO_DISCO:
        em_disco = fotos_em_disco_para_sku(sku)
        if em_disco:
            return em_disco, False

    if contador_fotos["buscas"] >= MAX_BUSCAS_FOTO_POR_RODADA:
        return externas, False

    contador_fotos["buscas"] += 1
    try:
        r = requests.get(
            f"{REVAL_BASE}/imagem/get-all-imagem",
            headers=headers_rev,
            params={"produto": sku},
            timeout=12,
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

            nomes_salvos = []
            for idx, img in enumerate(lista[:6]):
                if not isinstance(img, dict):
                    continue
                b64_data = img.get("arquivo")
                if not b64_data:
                    continue
                if "," in b64_data:
                    b64_data = b64_data.split(",", 1)[1]
                raw_bytes = base64.b64decode(b64_data)
                if SALVAR_FOTOS_NO_DISCO:
                    os.makedirs(CACHE_FOTOS_DIR, exist_ok=True)
                    if USAR_HASH_NO_NOME_FOTO:
                        digest = hashlib.sha256(raw_bytes).hexdigest()[:10]
                        nome_arq = f"{re.sub(r'[^A-Za-z0-9_-]', '_', sku)}_{idx}_{digest}.jpg"
                    else:
                        nome_arq = f"{re.sub(r'[^A-Za-z0-9_-]', '_', sku)}_{idx}.jpg"
                    caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
                    if not os.path.exists(caminho):
                        with open(caminho, "wb") as f_img:
                            f_img.write(raw_bytes)
                        baixou_novo = True
                    nomes_salvos.append(nome_arq)
                    link = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/{GITHUB_BRANCH}/fotos/{nome_arq}"
                    if not any(e.get("link") == link for e in externas):
                        externas.append({"link": link})
            if nomes_salvos and isinstance(cache_fotos, dict):
                cache_fotos[chave_sku] = nomes_salvos
    except Exception as e:
        print("Erro foto:", sku, str(e)[:120], flush=True)

    return externas, baixou_novo


def enviar_fotos_lote_bling(
    session, reval_token, skus_no_bling, mapa_reval,
    fotos_enviadas_bling, cache_fotos, contador_fotos, limite_itens, max_segundos,
):
    inicio_fase = time.monotonic()
    enviados = 0
    erros = 0
    candidatos = [(sku, pid) for sku, pid in skus_no_bling.items() if str(pid) not in fotos_enviadas_bling]
    fila_put = []
    baixou_alguma = False

    for sku, prod_id in candidatos:
        if len(fila_put) >= limite_itens:
            break
        if time.monotonic() - inicio_fase >= max_segundos * 0.55:
            break
        item = mapa_reval.get(sku, {"codigo": sku})
        try:
            det = req_bling(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
            if det.status_code != 200:
                continue
            data_prod = (det.json() or {}).get("data") or {}
            if produto_tem_midia(data_prod):
                fotos_enviadas_bling.add(str(prod_id))
                continue
            novas_externas, baixou_novo = baixar_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos)
            if baixou_novo:
                baixou_alguma = True
            if novas_externas:
                fila_put.append((sku, prod_id, item, data_prod, novas_externas))
        except Exception as exc:
            erros += 1
            print(f"Erro preparar foto {sku}: {str(exc)[:120]}", flush=True)

    if baixou_alguma and not publicar_fotos_github():
        return 0, erros

    for sku, prod_id, item, data_prod, novas_externas in fila_put:
        if time.monotonic() - inicio_fase >= max_segundos:
            break
        try:
            ncm = normalizar_ncm(item, (data_prod.get("tributacao") or {}).get("ncm"))
            cest = resolver_cest(item, ncm, data_prod)
            trib = dict(data_prod.get("tributacao") or {})
            trib["ncm"] = ncm
            trib["origem"] = ORIGEM_PADRAO
            if cest:
                trib["cest"] = cest

            specs = extrair_especificacoes(item, data_prod)
            nome_formatado = montar_nome_produto(item, sku)
            gtin = extrair_gtin_valido(item, data_prod)

            payload_put = {
                "nome": nome_formatado,
                "codigo": data_prod.get("codigo") or sku,
                "preco": data_prod.get("preco") or 1.0,
                "tipo": data_prod.get("tipo", "P"),
                "situacao": data_prod.get("situacao", "A"),
                "formato": data_prod.get("formato", "S"),
                "unidade": data_prod.get("unidade") or "UN",
                "condicao": CONDICAO_PADRAO,
                "pesoLiquido": specs["pesoLiquido"],
                "pesoBruto": specs["pesoBruto"],
                "dimensoes": specs["dimensoes"],
                "tributacao": trib,
                "midia": montar_payload_midia(novas_externas),
            }
            if gtin:
                payload_put["gtin"] = gtin
            if specs["marca"]:
                payload_put["marca"] = specs["marca"]

            r_upd = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload_put)
            time.sleep(0.25)
            if r_upd.status_code in (200, 201, 204):
                fotos_enviadas_bling.add(str(prod_id))
                enviados += 1
                aplicar_regras_brinquedo(session, prod_id, nome_formatado)
            else:
                erros += 1
                print(f"Aviso Bling PUT foto {sku}: {r_upd.status_code} {r_upd.text[:200]}", flush=True)
        except Exception as exc:
            erros += 1
            print(f"Erro PUT foto {sku}: {str(exc)[:120]}", flush=True)

    return enviados, erros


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
    total_reval = len(produtos_reval)
    mapa_reval = {str(it.get("codigo") or "").strip(): it for it in produtos_reval if it.get("codigo")}
    print(f"Reval lida: {total_reval} | Margem minima cadastro: >{ESTOQUE_PAUSA_LIMITE}", flush=True)

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})
    if not isinstance(cache_estoque, dict):
        cache_estoque = {}
    verificados_ncm = set(str(x) for x in carregar_json(ESTADO_NCM_FILE, []))
    fotos_enviadas_bling = set(str(x) for x in carregar_json(FOTOS_BLING_FILE, []))
    cache_fotos = carregar_json(CACHE_FOTOS_INDEX, {})
    if not isinstance(cache_fotos, dict):
        cache_fotos = {}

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
        time.sleep(0.20)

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

    criados = 0
    duplicados = 0
    atualizados_est = 0
    atualizados_spec = 0
    atualizados_foto = 0
    pulados_margem = 0
    sem_foto = 0
    erros = 0
    novos_com_foto_pendente = []
    contador_fotos = {"buscas": 0}

    teto_principal = MAX_SEGUNDOS_EXECUCAO * (0.75 if ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL else 1.0)

    for item in produtos_reval:
        if time.monotonic() - inicio >= teto_principal:
            break
        sku = str(item.get("codigo") or "").strip()
        if not sku:
            continue

        acima_margem, saldo_bling, est_raw, _ = avaliar_estoque_reval(item)
        preco_custo = parse_numero(
            item.get("preco") or item.get("precoTabela") or item.get("precoVenda")
            or item.get("precoUnitario") or item.get("valor")
        )
        preco_venda = calcular_preco_venda(preco_custo) if preco_custo > 0 else 0.0
        ncm = normalizar_ncm(item)
        cest = resolver_cest(item, ncm)
        specs = extrair_especificacoes(item)
        nome_prod = montar_nome_produto(item, sku)
        gtin = extrair_gtin_valido(item)

        prod_id = skus_no_bling.get(sku) or skus_norm_bling.get(normalizar_sku_chave(sku))

        # 1) Produto existente: sempre atualiza estoque e especifica/titulo quando necessario
        if prod_id is not None and prod_id != "EXISTENTE":
            if ATUALIZAR_ESTOQUE_SEMPRE and deposito_id:
                precisa_repor = (saldo_bling == SALDO_DISPONIVEL and saldos_bling.get(sku, SALDO_DISPONIVEL) < SALDO_DISPONIVEL)
                if cache_estoque.get(sku) != saldo_bling or precisa_repor:
                    if lancar_estoque_bling(session, deposito_id, prod_id, saldo_bling, f"Reval {est_raw}"):
                        cache_estoque[sku] = saldo_bling
                        atualizados_est += 1

            assinatura_spec = json.dumps({
                "nome": nome_prod,
                "preco": preco_venda,
                "ncm": ncm,
                "cest": cest,
                "gtin": gtin,
                "specs": specs,
            }, ensure_ascii=False, sort_keys=True)

            if (
                ATUALIZAR_ESPECIFICACOES_EXISTENTES
                and atualizados_spec < LIMITE_PUT_POR_RODADA
                and str(prod_id) not in verificados_ncm
                and cache_estoque.get(f"spec_{sku}") != assinatura_spec
            ):
                try:
                    det = req_bling(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
                    if det.status_code == 200:
                        data_prod = (det.json() or {}).get("data") or {}
                        trib = dict(data_prod.get("tributacao") or {})
                        trib["ncm"] = ncm
                        trib["origem"] = ORIGEM_PADRAO
                        cest_final = resolver_cest(item, ncm, data_prod)
                        if cest_final:
                            trib["cest"] = cest_final
                        specs_final = extrair_especificacoes(item, data_prod)
                        gtin_final = extrair_gtin_valido(item, data_prod)

                        payload_put = {
                            "nome": nome_prod,
                            "codigo": data_prod.get("codigo") or sku,
                            "preco": preco_venda if preco_venda > 0 else (data_prod.get("preco") or 1.0),
                            "tipo": data_prod.get("tipo", "P"),
                            "situacao": "A" if saldo_bling > 0 else "I",
                            "formato": data_prod.get("formato", "S"),
                            "unidade": data_prod.get("unidade") or "UN",
                            "condicao": CONDICAO_PADRAO,
                            "pesoLiquido": specs_final["pesoLiquido"],
                            "pesoBruto": specs_final["pesoBruto"],
                            "dimensoes": specs_final["dimensoes"],
                            "tributacao": trib,
                        }
                        if gtin_final:
                            payload_put["gtin"] = gtin_final
                        if specs_final["marca"]:
                            payload_put["marca"] = specs_final["marca"]
                        if isinstance(data_prod.get("midia"), dict):
                            payload_put["midia"] = data_prod["midia"]

                        r_upd = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload_put)
                        time.sleep(0.25)
                        if r_upd.status_code in (200, 201, 204):
                            cache_estoque[f"spec_{sku}"] = assinatura_spec
                            verificados_ncm.add(str(prod_id))
                            atualizados_spec += 1
                            aplicar_regras_brinquedo(session, prod_id, nome_prod)
                        else:
                            erros += 1
                except Exception:
                    erros += 1
            continue

        if prod_id == "EXISTENTE":
            continue

        # 2) Novo produto: so cadastra acima da margem de seguranca (15)
        if not acima_margem:
            pulados_margem += 1
            continue
        if not CADASTRO_NOVOS_HABILITADO or criados >= LIMITE_NOVOS_POR_RODADA or preco_custo <= 0:
            continue

        externas, baixou_novo = baixar_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos)
        if len(externas) < MIN_FOTOS_PARA_CRIAR:
            sem_foto += 1
            continue

        trib_novo = {"ncm": ncm, "origem": ORIGEM_PADRAO}
        if cest:
            trib_novo["cest"] = cest

        payload_novo = {
            "nome": nome_prod,
            "codigo": sku,
            "preco": preco_venda,
            "tipo": "P",
            "situacao": "A",
            "formato": "S",
            "unidade": "UN",
            "condicao": CONDICAO_PADRAO,
            "descricaoCurta": str(item.get("infAdicionais") or item.get("descricao") or nome_prod).strip()[:500],
            "pesoLiquido": specs["pesoLiquido"],
            "pesoBruto": specs["pesoBruto"],
            "dimensoes": specs["dimensoes"],
            "tributacao": trib_novo,
            "midia": montar_payload_midia(externas),
        }
        if gtin:
            payload_novo["gtin"] = gtin
        if specs["marca"]:
            payload_novo["marca"] = specs["marca"]

        r_cria = req_bling(session, "POST", f"{BLING_BASE}/produtos", json=payload_novo)
        time.sleep(0.25)
        if r_cria.status_code in (200, 201):
            novo_id = ((r_cria.json() or {}).get("data") or {}).get("id")
            if novo_id:
                skus_no_bling[sku] = novo_id
                skus_norm_bling[normalizar_sku_chave(sku)] = novo_id
                verificados_ncm.add(str(novo_id))
                criados += 1
                novos_com_foto_pendente.append((sku, novo_id, payload_novo, externas, baixou_novo))
                aplicar_regras_brinquedo(session, novo_id, nome_prod)
                if ATUALIZAR_ESTOQUE_SEMPRE and lancar_estoque_bling(session, deposito_id, novo_id, saldo_bling, f"Cadastro {est_raw}"):
                    cache_estoque[sku] = saldo_bling
                    atualizados_est += 1
        else:
            try:
                if codigo_ja_cadastrado(r_cria.json()):
                    duplicados += 1
                    skus_norm_bling[normalizar_sku_chave(sku)] = "EXISTENTE"
                    continue
            except Exception:
                pass
            erros += 1
            print(f"Erro POST {sku}: {r_cria.status_code} {r_cria.text[:240]}", flush=True)

    # 3) Publica fotos novas no GitHub e atualiza midia dos novos cadastrados
    if novos_com_foto_pendente:
        precisa_push = any(b for _, _, _, _, b in novos_com_foto_pendente)
        if (not precisa_push) or publicar_fotos_github():
            for sku, novo_id, payload_novo, externas, _ in novos_com_foto_pendente:
                payload_put = dict(payload_novo)
                payload_put["midia"] = montar_payload_midia(externas)
                r_f = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{novo_id}", json=payload_put)
                time.sleep(0.25)
                if r_f.status_code in (200, 201, 204):
                    fotos_enviadas_bling.add(str(novo_id))
                    atualizados_foto += 1
                else:
                    erros += 1

    # 4) Completa fotos em produtos existentes sem midia
    if MODO_FOTOS and ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL:
        restante = max(20, MAX_SEGUNDOS_EXECUCAO - int(time.monotonic() - inicio))
        env_f, err_f = enviar_fotos_lote_bling(
            session=session,
            reval_token=reval_token,
            skus_no_bling=skus_no_bling,
            mapa_reval=mapa_reval,
            fotos_enviadas_bling=fotos_enviadas_bling,
            cache_fotos=cache_fotos,
            contador_fotos=contador_fotos,
            limite_itens=LIMITE_FOTOS_NO_MODO_NORMAL,
            max_segundos=min(MAX_SEGUNDOS_FOTOS_EXISTENTES, restante),
        )
        atualizados_foto += env_f
        erros += err_f

    salvar_json(CACHE_ESTOQUE_FILE, cache_estoque)
    salvar_json(ESTADO_NCM_FILE, sorted(verificados_ncm))
    salvar_json(FOTOS_BLING_FILE, sorted(fotos_enviadas_bling))
    if SALVAR_FOTOS_NO_DISCO:
        salvar_json(CACHE_FOTOS_INDEX, cache_fotos)

    print(
        f"RESUMO | Bling: {len(skus_no_bling)} | Novos: {criados} | Duplicados: {duplicados} | "
        f"PuladosMargem<=15: {pulados_margem} | SemFoto: {sem_foto} | FotosEnv: {atualizados_foto} | "
        f"Estoque: {atualizados_est} | Specs: {atualizados_spec} | Erros: {erros}",
        flush=True,
    )


if __name__ == "__main__":
    sincronizar()
