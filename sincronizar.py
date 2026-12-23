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

TOKEN_FILE = "bling_tokens.json"
CACHE_ESTOQUE_FILE = "estoque_cache.json"
ESTADO_NCM_FILE = "ncm_verificados.json"
FOTOS_BLING_FILE = "fotos_enviadas_bling.json"
CACHE_FOTOS_DIR = "fotos"
CACHE_FOTOS_INDEX = os.path.join(CACHE_FOTOS_DIR, "index.json")

# Regras fiscais, estoque de seguranca e afiliados
NCM_PADRAO = "9503.00.99"
ORIGEM_PADRAO = 0
CONDICAO_PADRAO = 1
SALDO_DISPONIVEL = 5
ESTOQUE_PAUSA_LIMITE = 15

EMBALAGEM_FIXA = 1.50
SEGURANCA_CPF = 3.00
MARGEM_LIQUIDA = 0.15
COMISSAO_AFILIADO_PCT = float(os.environ.get("COMISSAO_AFILIADO_PCT", "0.065"))

# Limites por rodada
LIMITE_NOVOS_POR_RODADA = int(os.environ.get("LIMITE_NOVOS_POR_RODADA", "150"))
LIMITE_PUT_POR_RODADA = int(os.environ.get("LIMITE_PUT_POR_RODADA", "50"))
LIMITE_FOTOS_EXISTENTES_POR_RODADA = int(os.environ.get("LIMITE_FOTOS_EXISTENTES_POR_RODADA", "100"))
LIMITE_FOTOS_NO_MODO_NORMAL = int(os.environ.get("LIMITE_FOTOS_NO_MODO_NORMAL", "60"))
MAX_BUSCAS_FOTO_POR_RODADA = int(os.environ.get("MAX_BUSCAS_FOTO_POR_RODADA", "180"))
MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "360"))
MAX_SEGUNDOS_FOTOS_EXISTENTES = int(os.environ.get("MAX_SEGUNDOS_FOTOS_EXISTENTES", "110"))
ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL = (
    os.environ.get("ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL", "1").strip() == "1"
)
SALVAR_FOTOS_NO_DISCO = os.environ.get("SALVAR_FOTOS_NO_DISCO", "1").strip() == "1"
USAR_HASH_NO_NOME_FOTO = os.environ.get("USAR_HASH_NO_NOME_FOTO", "0").strip() == "1"
MODO_FOTOS = os.environ.get("MODO_FOTOS", "0").strip() == "1"
ATUALIZAR_NOME_EXISTENTES = os.environ.get("ATUALIZAR_NOME_EXISTENTES", "1").strip() == "1"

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


def montar_payload_midia(externas):
    return {"imagens": {"imagensURL": externas}}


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

    fator_afiliado = 1.0 + max(0.0, COMISSAO_AFILIADO_PCT)
    return round(preco_venda * fator_afiliado, 2)


def extrair_qtd_embalagem(item, texto_referencia=""):
    campos = (
        "embalagem", "qtdeEmbalagem", "quantidadeEmbalagem", "qtdEmbalagem",
        "fator", "multiplo", "unidades", "qtdeUnidades", "quantidadeUnidades",
        "qtdePorCaixa", "pack",
    )
    for campo in campos:
        val = item.get(campo)
        if val is None or str(val).strip() == "":
            continue
        qtd = int(round(parse_preco(val)))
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
    if qtd_emb > 1:
        sufixo = f" - C/ {qtd_emb} UN"
        ja_tem_sufixo = bool(re.search(rf"(?:C/?\s*{qtd_emb}\s*UN|\b{qtd_emb}\s*UN\b)\s*$", nome.upper()))
        if not ja_tem_sufixo:
            nome = f"{nome[: max(1, 120 - len(sufixo))].rstrip()}{sufixo}"
    return nome[:120]


def normalizar_ncm(item, ncm_atual=""):
    bruto = str(item.get("ncm") or item.get("classificacaoFiscal") or ncm_atual or "").strip()
    digitos = re.sub(r"\D", "", bruto)
    if len(digitos) == 8:
        return f"{digitos[:4]}.{digitos[4:6]}.{digitos[6:]}"
    return NCM_PADRAO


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
    r = requests.get(
        f"{REVAL_BASE}/get-token",
        params={"username": REVAL_USER, "password": REVAL_PASS},
        verify=False,
        timeout=30,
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
        verify=False,
    )
    if r.status_code == 200 and r.text.strip():
        resp = r.json()
        return resp.get("models") if isinstance(resp, dict) else resp
    return []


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
            print("Aviso git commit fotos:", (c.stderr or c.stdout)[:160], flush=True)
            return False
        subprocess.run(["git", "pull", "--rebase", "--autostash", url_git, "main"], check=False)
        p = subprocess.run(["git", "push", url_git, "HEAD:main"], check=False, capture_output=True, text=True)
        if p.returncode == 0:
            print("Fotos publicadas no GitHub com sucesso. Aguardando 5s para propagacao raw...", flush=True)
            time.sleep(5)
            return True
        print("Aviso git push fotos:", (p.stderr or p.stdout)[:160], flush=True)
        return False
    except Exception as exc:
        print("Erro publicar_fotos_github:", str(exc)[:140], flush=True)
        return False


def fotos_em_disco_para_sku(sku, repo):
    if not os.path.isdir(CACHE_FOTOS_DIR):
        return []
    padrao = re.compile(rf"^{re.escape(str(sku))}_\d+(_[0-9a-fA-F]+)?\.jpg$")
    externas = []
    for nome_arq in sorted(os.listdir(CACHE_FOTOS_DIR)):
        if padrao.match(nome_arq) and repo:
            link = f"https://raw.githubusercontent.com/{repo}/main/fotos/{nome_arq}"
            if not any(e.get("link") == link for e in externas):
                externas.append({"link": link})
    return externas[:6]


def baixar_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
    baixou_novo = False

    url_img = item.get("urlImagem") or item.get("imagem") or item.get("foto")
    if isinstance(url_img, str) and url_img.startswith("http"):
        externas.append({"link": url_img})

    chave_sku = f"sku_{sku}"
    if cache_fotos.get(chave_sku):
        for nome_arq in cache_fotos[chave_sku]:
            caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
            link = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/main/fotos/{nome_arq}"
            if os.path.exists(caminho) and not any(e.get("link") == link for e in externas):
                externas.append({"link": link})
        if externas:
            return externas, False

    if SALVAR_FOTOS_NO_DISCO:
        em_disco = fotos_em_disco_para_sku(sku, GITHUB_REPOSITORY)
        if em_disco:
            for e in em_disco:
                if not any(x.get("link") == e["link"] for x in externas):
                    externas.append(e)
            return externas, False

    if contador_fotos["buscas"] >= MAX_BUSCAS_FOTO_POR_RODADA:
        return externas, False

    contador_fotos["buscas"] += 1
    try:
        r = requests.get(
            f"{REVAL_BASE}/imagem/get-all-imagem",
            headers=headers_rev,
            params={"produto": sku},
            timeout=10,
            verify=False,
        )
        if r.status_code == 200 and r.text.strip():
            dados = r.json()
            if isinstance(dados, dict) and dados.get("arquivo"):
                lista = [dados]
            elif isinstance(dados, list):
                lista = dados
            else:
                lista = dados.get("models") or dados.get("data") or []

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
                if SALVAR_FOTOS_NO_
