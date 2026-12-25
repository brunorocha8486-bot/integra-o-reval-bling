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
MIN_FOTOS_PARA_CRIAR = int(os.environ.get("MIN_FOTOS_PARA_CRIAR", "2"))
MIN_FOTOS_EXIBICAO = int(os.environ.get("MIN_FOTOS_EXIBICAO", "3"))
DUPLICAR_FOTOS_MINIMO = os.environ.get("DUPLICAR_FOTOS_MINIMO", "1").strip() == "1"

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


def completar_fotos_minimo(externas, minimo=3, maximo=6):
    lista = []
    for item in (externas or []):
        link = item.get("link") if isinstance(item, dict) else item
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


def aplicar_dimensoes_minimas_shopee(payload, data_prod=None):
    origem = data_prod or {}
    peso_liq = float(origem.get("pesoLiquido") or 0)
    peso_bruto = float(origem.get("pesoBruto") or 0)
    dim = dict(origem.get("dimensoes") or {})
    largura = float(dim.get("largura") or 0)
    altura = float(dim.get("altura") or 0)
    profundidade = float(dim.get("profundidade") or 0)

    payload["pesoLiquido"] = peso_liq if peso_liq > 0 else 0.2
    payload["pesoBruto"] = peso_bruto if peso_bruto > 0 else 0.2
    payload["dimensoes"] = {
        "largura": largura if largura >= 1 else 10,
        "altura": altura if altura >= 1 else 2,
        "profundidade": profundidade if profundidade >= 1 else 15,
        "unidadeMedida": 1,  # 1 = Centimetros no Bling v3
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
                if SALVAR_FOTOS_NO_DISCO:
                    os.makedirs(CACHE_FOTOS_DIR, exist_ok=True)
                    if USAR_HASH_NO_NOME_FOTO:
                        digest = hashlib.sha256(raw_bytes).hexdigest()[:10]
                        nome_arq = f"{sku}_{idx}_{digest}.jpg"
                    else:
                        nome_arq = f"{sku}_{idx}.jpg"
                    caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
                    if not os.path.exists(caminho):
                        with open(caminho, "wb") as f_img:
                            f_img.write(raw_bytes)
                        baixou_novo = True
                    nomes_salvos.append(nome_arq)
                    link = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/main/fotos/{nome_arq}"
                    if not any(e.get("link") == link for e in externas):
                        externas.append({"link": link})
            if nomes_salvos:
                cache_fotos[chave_sku] = nomes_salvos
    except Exception as e:
        print("Erro foto:", sku, str(e)[:120], flush=True)

    return externas, baixou_novo


def produto_tem_midia(data_prod):
    midia = data_prod.get("midia") or {}
    imagens = midia.get("imagens") or {}
    return bool(imagens.get("internas") or imagens.get("externas") or imagens.get("imagensURL"))


def aplicar_regras_brinquedo(session, prod_id, nome_prod):
    nome_up = str(nome_prod or "").upper()
    eh_brinquedo = any(k in nome_up for k in PALAVRAS_BRINQUEDO)
    tem_radio = any(k in nome_up for k in PALAVRAS_RADIO)
    if not (prod_id and eh_brinquedo and not tem_radio):
        return
    try:
        req_bling(session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}", json={"categoria": {"id": CATEGORIA_BRINQUEDO_ID}})
        time.sleep(0.25)
        req_bling(session, "PATCH", f"{BLING_BASE}/produtos/{prod_id}", json={"camposCustomizados": CAMPOS_CUSTOM_BRINQUEDO})
        time.sleep(0.25)
    except Exception as exc:
        print(f"Aviso brinquedo {prod_id}: {str(exc)[:120]}", flush=True)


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


def enviar_fotos_lote_bling(
    session,
    reval_token,
    skus_no_bling,
    mapa_reval,
    fotos_enviadas_bling,
    cache_fotos,
    contador_fotos,
    limite_itens,
    max_segundos,
):
    inicio_fase = time.monotonic()
    enviados = 0
    erros = 0
    candidatos = [(sku, pid) for sku, pid in skus_no_bling.items() if pid not in fotos_enviadas_bling]
    print(f"Preparando fotos de SKUs sem imagem no Bling ({len(candidatos)} pendentes)...", flush=True)

    fila_put = []
    baixou_alguma = False

    for sku, prod_id in candidatos:
        if len(fila_put) >= limite_itens:
            break
        if time.monotonic() - inicio_fase >= max_segundos * 0.55:
            print("Aviso: metade da janela gasta baixando fotos; indo para push + PUT.", flush=True)
            break

        item = mapa_reval.get(sku, {"codigo": sku})
        try:
            det = req_bling(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
            if det.status_code != 200:
                continue
            data_prod = (det.json() or {}).get("data") or {}
            if produto_tem_midia(data_prod):
                fotos_enviadas_bling.add(prod_id)
                continue

            novas_externas, baixou_novo = baixar_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos)
            if baixou_novo:
                baixou_alguma = True
            if novas_externas:
                fila_put.append((sku, prod_id, item, data_prod, novas_externas))
        except Exception as exc:
            erros += 1
            print(f"Erro preparar foto {sku}: {str(exc)[:120]}", flush=True)

    if baixou_alguma:
        if not publicar_fotos_github():
            print("Aviso: push das novas fotos falhou; abortando PUT para nao enviar link quebrado.", flush=True)
            return 0, erros

    for sku, prod_id, item, data_prod, novas_externas in fila_put:
        if time.monotonic() - inicio_fase >= max_segundos:
            print(f"Aviso: janela de fotos ({max_segundos}s) atingida; continua na proxima rodada.", flush=True)
            break
        try:
            trib = dict(data_prod.get("tributacao") or {})
            trib["ncm"] = normalizar_ncm(item, trib.get("ncm"))
            trib["origem"] = ORIGEM_PADRAO
            nome_formatado = (
                montar_nome_produto(item, sku)
                if ATUALIZAR_NOME_EXISTENTES
                else (data_prod.get("nome") or montar_nome_produto(item, sku))
            )

            midia_payload = montar_payload_midia(novas_externas)
            qtd_midia = len((midia_payload.get("imagens") or {}).get("imagensURL") or [])

            payload_put = {
                "nome": nome_formatado,
                "codigo": data_prod.get("codigo") or sku,
                "preco": data_prod.get("preco") or 1.0,
                "tipo": data_prod.get("tipo", "P"),
                "situacao": data_prod.get("situacao", "A"),
                "formato": data_prod.get("formato", "S"),
                "unidade": data_prod.get("unidade") or "UN",
                "condicao": CONDICAO_PADRAO,
                "tributacao": trib,
                "midia": midia_payload,
            }
            if data_prod.get("gtin"):
                payload_put["gtin"] = data_prod["gtin"]
            if data_prod.get("marca"):
                payload_put["marca"] = data_prod["marca"]
            aplicar_dimensoes_minimas_shopee(payload_put, data_prod)

            r_upd = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload_put)
            time.sleep(0.25)
            if r_upd.status_code in (200, 201, 204):
                fotos_enviadas_bling.add(prod_id)
                enviados += 1
                aplicar_regras_brinquedo(session, prod_id, nome_formatado)
                print(f"Foto enviada SKU {sku} (id {prod_id}): {qtd_midia} img(s)", flush=True)
            else:
                erros += 1
                print(f"Aviso Bling PUT foto {sku}: {r_upd.status_code} {r_upd.text[:160]}", flush=True)
        except Exception as exc:
            erros += 1
            print(f"Erro PUT foto {sku}: {str(exc)[:120]}", flush=True)

    return enviados, erros


def sincronizar():
    inicio = time.monotonic()
    print(
        f"Iniciando | MODO_FOTOS={int(MODO_FOTOS)} | LIMITE_NOVOS={LIMITE_NOVOS_POR_RODADA} | "
        f"MIN_FOTOS={MIN_FOTOS_PARA_CRIAR} | MIN_EXIB={MIN_FOTOS_EXIBICAO} | "
        f"AFILIADO={COMISSAO_AFILIADO_PCT*100:.1f}% | HASH_FOTO={int(USAR_HASH_NO_NOME_FOTO)}",
        flush=True,
    )

    print("1. Autenticando no Bling...", flush=True)
    bling_token = get_bling_token()
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {bling_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })

    deposito_id = get_bling_deposito_id(session)
    print("Deposito padrao Bling:", deposito_id, flush=True)

    print("2. Autenticando na Reval...", flush=True)
    reval_token = get_reval_token()

    print("3. Buscando catalogo e estoque da Reval...", flush=True)
    produtos_reval = get_reval_products(reval_token) or []
    total_reval = len(produtos_reval)
    mapa_reval = {str(it.get("codigo") or "").strip(): it for it in produtos_reval if it.get("codigo")}
    print(f"Total de produtos lidos da Reval: {total_reval} ({time.monotonic() - inicio:.1f}s)", flush=True)

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})
    verificados_ncm = set(carregar_json(ESTADO_NCM_FILE, []))
    fotos_enviadas_bling = set(carregar_json(FOTOS_BLING_FILE, []))
    cache_fotos = carregar_json(CACHE_FOTOS_INDEX, {})

    print("4. Listando produtos no Bling...", flush=True)
    skus_no_bling = {}
    pg_b = 1
    while True:
        try:
            rb = req_bling(session, "GET", f"{BLING_BASE}/produtos", params={"pagina": pg_b, "limite": 100})
        except Exception as exc:
            print(f"Aviso pagina {pg_b} Bling: {str(exc)[:120]}", flush=True)
            break
        if rb.status_code != 200:
            print(f"Aviso status {rb.status_code} na pagina {pg_b} Bling", flush=True)
            break
        itens_b = (rb.json() or {}).get("data") or []
        if not itens_b:
            break
        for ib in itens_b:
            if ib.get("codigo") and ib.get("id"):
                skus_no_bling[str(ib["codigo"]).strip()] = ib["id"]
        if pg_b % 10 == 0:
            print(f"   Bling pag {pg_b}: {len(skus_no_bling)} SKUs ({time.monotonic() - inicio:.1f}s)", flush=True)
        pg_b += 1
        time.sleep(0.25)

    print(f"Total SKUs no Bling: {len(skus_no_bling)}.", flush=True)

    atualizados = 0
    atualizados_preco = 0
    atualizados_foto = 0
    criados = 0
    erros_loop = 0
    parou_por_tempo = False
    contador_fotos = {"buscas": 0}
    stats = {"ja_bling": 0, "sem_estoque": 0, "poucas_fotos": 0, "exemplo_pulado": ""}

    if MODO_FOTOS:
        env_f, err_f = enviar_fotos_lote_bling(
            session=session,
            reval_token=reval_token,
            skus_no_bling=skus_no_bling,
            mapa_reval=mapa_reval,
            fotos_enviadas_bling=fotos_enviadas_bling,
            cache_fotos=cache_fotos,
            contador_fotos=contador_fotos,
            limite_itens=LIMITE_FOTOS_EXISTENTES_POR_RODADA,
            max_segundos=MAX_SEGUNDOS_EXECUCAO,
        )
        atualizados_foto += env_f
        erros_loop += err_f
    else:
        saldos_bling = {}
        print("Buscando saldos...", flush=True)
        id_para_sku = {v: k for k, v in skus_no_bling.items()}
        todos_ids = list(id_para_sku.keys())
        for idx in range(0, len(todos_ids), 50):
            if time.monotonic() - inicio > MAX_SEGUNDOS_EXECUCAO * 0.35:
                print("Aviso: teto parcial atingido na leitura de saldos; seguindo com o que ja foi lido.", flush=True)
                break
            lote_ids = todos_ids[idx:idx + 50]
            try:
                rs = req_bling(session, "GET", f"{BLING_BASE}/estoques/saldos", params={"idsProdutos[]": lote_ids})
            except Exception as exc:
                print(f"Aviso saldos lote {idx}: {str(exc)[:120]}", flush=True)
                continue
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

        teto_loop_principal = MAX_SEGUNDOS_EXECUCAO * (0.72 if ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL else 1.0)
        print("5. Processando Reval -> Bling (novos ate 150, estoque seguranca, NCM/Shopee e afiliados)...", flush=True)
        novos_com_foto_pendente = []

        for i, item in enumerate(produtos_reval, start=1):
            if time.monotonic() - inicio >= teto_loop_principal:
                parou_por_tempo = True
                print(f"AVISO: Tempo do ciclo principal atingido no item {i}/{total_reval}.", flush=True)
                break

            if i % 250 == 0 or i == total_reval:
                print(
                    f"Progresso {i}/{total_reval} ({time.monotonic() - inicio:.0f}s) | "
                    f"Novos:{criados} Est:{atualizados} Put:{atualizados_preco} Fotos:{atualizados_foto} "
                    f"SemFoto:{stats['poucas_fotos']} Err:{erros_loop}",
                    flush=True,
                )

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
            disponivel = (est_num > ESTOQUE_PAUSA_LIMITE) if est_num >= 0 else (
                est_raw in ("A", "S", "R", "SIM", "TRUE", "DISPONIVEL", "DISPONÍVEL")
            )
            estoque_seguro = SALDO_DISPONIVEL if disponivel else 0

            preco_custo = parse_preco(
                item.get("preco")
                or item.get("precoTabela")
                or item.get("precoVenda")
                or item.get("precoUnitario")
                or item.get("valor")
            )
            preco_venda = calcular_preco_venda(preco_custo) if preco_custo > 0 else 0.0

            if sku in skus_no_bling:
                prod_id = skus_no_bling[sku]
                stats["ja_bling"] += 1
                precisa_repor = (
                    estoque_seguro == SALDO_DISPONIVEL
                    and saldos_bling.get(sku, SALDO_DISPONIVEL) < SALDO_DISPONIVEL
                )
                if cache_estoque.get(sku) != estoque_seguro or precisa_repor:
                    if deposito_id:
                        payload_est = {
                            "produto": {"id": prod_id},
                            "deposito": {"id": deposito_id},
                            "operacao": "B",
                            "quantidade": estoque_seguro,
                            "observacoes": f"Reval status: {est_raw}",
                        }
                        try:
                            r_est = req_bling(session, "POST", f"{BLING_BASE}/estoques", json=payload_est)
                            time.sleep(0.25)
                            if r_est.status_code in (200, 201):
                                cache_estoque[sku] = estoque_seguro
                                atualizados += 1
                            else:
                                erros_loop += 1
                        except Exception:
                            erros_loop += 1

                nome_alvo = montar_nome_produto(item, sku)
                precisa_ncm_preco = (
                    preco_venda > 0
                    and prod_id not in verificados_ncm
                    and atualizados_preco < LIMITE_PUT_POR_RODADA
                    and (
                        cache_estoque.get(f"preco_{sku}") != preco_venda
                        or (ATUALIZAR_NOME_EXISTENTES and cache_estoque.get(f"nome_{sku}") != nome_alvo)
                    )
                )
                if precisa_ncm_preco:
                    try:
                        det = req_bling(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
                        if det.status_code == 200:
                            data_prod = (det.json() or {}).get("data") or {}
                            trib = dict(data_prod.get("tributacao") or {})
                            trib["ncm"] = normalizar_ncm(item, trib.get("ncm"))
                            trib["origem"] = ORIGEM_PADRAO
                            nome_formatado = nome_alvo if ATUALIZAR_NOME_EXISTENTES else (data_prod.get("nome") or nome_alvo)
                            payload_put = {
                                "nome": nome_formatado,
                                "codigo": data_prod.get("codigo") or sku,
                                "preco": preco_venda if preco_venda > 0 else data_prod.get("preco"),
                                "tipo": data_prod.get("tipo", "P"),
                                "situacao": "A" if estoque_seguro > 0 else "I",
                                "formato": data_prod.get("formato", "S"),
                                "unidade": data_prod.get("unidade") or "UN",
                                "condicao": CONDICAO_PADRAO,
                                "tributacao": trib,
                            }
                            gtin_val = data_prod.get("gtin") or str(item.get("codigoBarras") or "").strip()
                            marca_val = data_prod.get("marca") or str(item.get("marca") or "").strip()
                            if gtin_val:
                                payload_put["gtin"] = gtin_val
                            if marca_val:
                                payload_put["marca"] = marca_val
                            if isinstance(data_prod.get("midia"), dict):
                                payload_put["midia"] = data_prod["midia"]
                            aplicar_dimensoes_minimas_shopee(payload_put, data_prod)

                            r_upd = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload_put)
                            time.sleep(0.25)
                            if r_upd.status_code in (200, 201, 204):
                                cache_estoque[f"preco_{sku}"] = preco_venda
                                cache_estoque[f"nome_{sku}"] = nome_formatado
                                verificados_ncm.add(prod_id)
                                atualizados_preco += 1
                                aplicar_regras_brinquedo(session, prod_id, nome_formatado)
                            else:
                                erros_loop += 1
                    except Exception:
                        erros_loop += 1
                continue

            if estoque_seguro <= 0:
                stats["sem_estoque"] += 1
                if not stats["exemplo_pulado"]:
                    stats["exemplo_pulado"] = sku
                continue

            if criados >= LIMITE_NOVOS_POR_RODADA or preco_custo <= 0:
                continue

            externas, baixou_novo = baixar_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos)
            if len(externas) < MIN_FOTOS_PARA_CRIAR:
                stats["poucas_fotos"] += 1
                continue

            nome_prod = montar_nome_produto(item, sku)
            descricao_curta = str(
                item.get("infAdicionais")
                or item.get("descricaoComplementar")
                or item.get("descricao")
                or nome_prod
            ).strip()
            peso = parse_preco(item.get("pesoBruto") or item.get("pesoLiquido") or item.get("peso")) or 0.3
            if peso <= 0:
                peso = 0.3

            payload_novo = {
                "nome": nome_prod,
                "codigo": sku,
                "preco": preco_venda,
                "tipo": "P",
                "situacao": "A",
                "formato": "S",
                "unidade": "UN",
                "condicao": CONDICAO_PADRAO,
                "descricaoCurta": descricao_curta,
                "gtin": str(item.get("codigoBarras") or "").strip(),
                "marca": str(item.get("marca") or "").strip(),
                "pesoLiquido": peso,
                "pesoBruto": peso,
                "dimensoes": {
                    "largura": parse_preco(item.get("largura")) or 15,
                    "altura": parse_preco(item.get("altura")) or 10,
                    "profundidade": parse_preco(item.get("comprimento")) or 20,
                    "unidadeMedida": 1,
                },
                "tributacao": {
                    "ncm": normalizar_ncm(item),
                    "origem": ORIGEM_PADRAO,
                },
                "midia": montar_payload_midia(externas),
            }

            try:
                r_cria = req_bling(session, "POST", f"{BLING_BASE}/produtos", json=payload_novo)
                time.sleep(0.25)
                if r_cria.status_code in (200, 201):
                    novo_id = ((r_cria.json() or {}).get("data") or {}).get("id")
                    if novo_id:
                        skus_no_bling[sku] = novo_id
                        verificados_ncm.add(novo_id)
                        cache_estoque[f"nome_{sku}"] = nome_prod
                        novos_com_foto_pendente.append((sku, novo_id, payload_novo, externas, baixou_novo))
                        aplicar_regras_brinquedo(session, novo_id, nome_prod)
                        criados += 1
                        if deposito_id:
                            payload_est = {
                                "produto": {"id": novo_id},
                                "deposito": {"id": deposito_id},
                                "operacao": "B",
                                "quantidade": estoque_seguro,
                                "observacoes": f"Cadastro inicial Reval: {est_raw}",
                            }
                            r_est = req_bling(session, "POST", f"{BLING_BASE}/estoques", json=payload_est)
                            time.sleep(0.25)
                            if r_est.status_code in (200, 201):
                                cache_estoque[sku] = estoque_seguro
                else:
                    erros_loop += 1
                    print(f"Aviso Bling ao criar {sku}: {r_cria.status_code} {r_cria.text[:200]}", flush=True)
            except Exception as exc:
                erros_loop += 1
                print(f"Erro ao criar {sku}: {str(exc)[:120]}", flush=True)

        if novos_com_foto_pendente:
            precisa_push = any(b for _, _, _, _, b in novos_com_foto_pendente)
            push_ok = publicar_fotos_github() if precisa_push else True
            if push_ok:
                for sku, novo_id, payload_novo, externas, _ in novos_com_foto_pendente:
                    payload_put = dict(payload_novo)
                    payload_put["midia"] = montar_payload_midia(externas)
                    try:
                        r_f = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{novo_id}", json=payload_put)
                        time.sleep(0.25)
                        if r_f.status_code in (200, 201, 204):
                            fotos_enviadas_bling.add(novo_id)
                            atualizados_foto += 1
                        else:
                            erros_loop += 1
                    except Exception:
                        erros_loop += 1

        if ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL:
            restante = max(15, MAX_SEGUNDOS_EXECUCAO - int(time.monotonic() - inicio))
            janela_fotos = min(MAX_SEGUNDOS_FOTOS_EXISTENTES, restante)
            env_f, err_f = enviar_fotos_lote_bling(
                session=session,
                reval_token=reval_token,
                skus_no_bling=skus_no_bling,
                mapa_reval=mapa_reval,
                fotos_enviadas_bling=fotos_enviadas_bling,
                cache_fotos=cache_fotos,
                contador_fotos=contador_fotos,
                limite_itens=LIMITE_FOTOS_NO_MODO_NORMAL,
                max_segundos=janela_fotos,
            )
            atualizados_foto += env_f
            erros_loop += err_f

    salvar_json(CACHE_ESTOQUE_FILE, cache_estoque)
    salvar_json(ESTADO_NCM_FILE, sorted(verificados_ncm))
    salvar_json(FOTOS_BLING_FILE, sorted(fotos_enviadas_bling))
    if SALVAR_FOTOS_NO_DISCO:
        salvar_json(CACHE_FOTOS_INDEX, cache_fotos)

    print(
        f"RESUMO | Bling: {len(skus_no_bling)} | Novos: {criados} | FotosEnv: {atualizados_foto} | "
        f"Estoque: {atualizados} | Preco/NCM: {atualizados_preco} | SemEst: {stats['sem_estoque']} | "
        f"PoucasFotos: {stats['poucas_fotos']} | Erros: {erros_loop} | ParouTempo: {parou_por_tempo}",
        flush=True,
    )


if __name__ == "__main__":
    sincronizar()
