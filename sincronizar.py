import os
import re
import csv
import json
import time
import base64
import hashlib
import subprocess
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    PIL_DISPONIVEL = True
except Exception:
    PIL_DISPONIVEL = False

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
REVAL_SEM_FOTO_FILE = os.environ.get("REVAL_SEM_FOTO_FILE", "reval_sem_foto.json")
SKUS_ALVO_FILE = os.environ.get("SKUS_ALVO_FILE", "skus_imagem_shopee.csv")
MARCAS_POR_SKU_FILE = os.environ.get("MARCAS_POR_SKU_FILE", "marcas_por_sku.json")
FOTOS_POR_SKU_FILE = os.environ.get("FOTOS_POR_SKU_FILE", "fotos_por_sku.json")
CACHE_FOTOS_DIR = "fotos"
CACHE_FOTOS_INDEX = os.path.join(CACHE_FOTOS_DIR, "index.json")

# Trava de seguranca: NAO cadastra produtos novos por enquanto
CADASTRO_NOVOS_HABILITADO = False

# Regras fiscais, marca, peso, estoque de seguranca e afiliados
NCM_PADRAO = "9503.00.99"
ORIGEM_PADRAO = 0
CONDICAO_PADRAO = 1
SALDO_DISPONIVEL = 5
ESTOQUE_PAUSA_LIMITE = 15
PESO_PADRAO_KG = max(0.01, float(os.environ.get("PESO_PADRAO_KG", "0.2")))

PREENCHER_MARCA = os.environ.get("PREENCHER_MARCA", "1").strip() == "1"
PREENCHER_MARCA_FALLBACK = os.environ.get("PREENCHER_MARCA_FALLBACK", "1").strip() == "1"
MARCA_PADRAO = os.environ.get("MARCA_PADRAO", "Generico").strip()
SOBRESCREVER_MARCA_EXISTENTE = os.environ.get("SOBRESCREVER_MARCA_EXISTENTE", "0").strip() == "1"
ATUALIZAR_MARCA_SEM_FOTO = os.environ.get("ATUALIZAR_MARCA_SEM_FOTO", "1").strip() == "1"
RECHECK_404_DIAS = max(1, int(os.environ.get("RECHECK_404_DIAS", "7")))

FILTRO_TEXTO = os.environ.get("FILTRO_TEXTO", "").strip().lower()
FILTRO_EXCLUIR = [
    t.strip().lower()
    for t in os.environ.get("FILTRO_EXCLUIR", "").split(",")
    if t.strip()
]

EMBALAGEM_FIXA = 1.50
SEGURANCA_CPF = 3.00
MARGEM_LIQUIDA = 0.15
COMISSAO_AFILIADO_PCT = float(os.environ.get("COMISSAO_AFILIADO_PCT", "0.065"))

# Limites por rodada (configurados para lotes grandes)
LIMITE_PUT_POR_RODADA = int(os.environ.get("LIMITE_PUT_POR_RODADA", "300"))
LIMITE_FOTOS_EXISTENTES_POR_RODADA = int(os.environ.get("LIMITE_FOTOS_EXISTENTES_POR_RODADA", "400"))
LIMITE_FOTOS_NO_MODO_NORMAL = int(os.environ.get("LIMITE_FOTOS_NO_MODO_NORMAL", "250"))
MAX_BUSCAS_FOTO_POR_RODADA = int(os.environ.get("MAX_BUSCAS_FOTO_POR_RODADA", "600"))
MAX_SEGUNDOS_EXECUCAO = int(os.environ.get("MAX_SEGUNDOS_EXECUCAO", "1500"))
MAX_SEGUNDOS_FOTOS_EXISTENTES = int(os.environ.get("MAX_SEGUNDOS_FOTOS_EXISTENTES", "900"))
CONCORRENCIA_GET_BLING = max(1, min(6, int(os.environ.get("CONCORRENCIA_GET_BLING", "1"))))

ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL = (
    os.environ.get("ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL", "1").strip() == "1"
)
SALVAR_FOTOS_NO_DISCO = os.environ.get("SALVAR_FOTOS_NO_DISCO", "1").strip() == "1"
USAR_HASH_NO_NOME_FOTO = os.environ.get("USAR_HASH_NO_NOME_FOTO", "0").strip() == "1"
MODO_FOTOS = os.environ.get("MODO_FOTOS", "0").strip() == "1"
ATUALIZAR_NOME_EXISTENTES = os.environ.get("ATUALIZAR_NOME_EXISTENTES", "1").strip() == "1"
FORCAR_ATUALIZAR_ESPEC = os.environ.get("FORCAR_ATUALIZAR_ESPEC", "0").strip() == "1"
MIN_FOTOS_UNICAS = max(2, int(os.environ.get("MIN_FOTOS_UNICAS", "3")))
MAX_FOTOS_POR_ITEM = max(MIN_FOTOS_UNICAS, min(6, int(os.environ.get("MAX_FOTOS_POR_ITEM", "4"))))
GERAR_SEGUNDA_FOTO_LOCAL = os.environ.get("GERAR_SEGUNDA_FOTO_LOCAL", "1").strip() == "1"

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

MARCAS_CONHECIDAS = (
    "PENALTY", "IRIS", "FABER-CASTELL", "FABER CASTELL", "BIC", "TILIBRA",
    "CIS", "MAPED", "TRIS", "COMPACTOR", "STABILO", "PILOT", "PENTEL",
    "NEWPEN", "BRW", "LEO&LEO", "LEONORA", "HAVAIANAS", "ESTRELA", "MATTEL",
    "CANDIDE", "HASBRO", "XERYUS", "DERMIWIL", "SESTINI", "PACIFIC", "TODOLIVRO",
    "CIRANDA CULTURAL", "ACRILEX", "TEKBOND", "CASCOLAR", "MERCUR", "EURMAX",
)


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


def carregar_mapa_marcas(caminho):
    if not caminho or not os.path.exists(caminho):
        return {}
    if caminho.lower().endswith(".json"):
        dados = carregar_json(caminho, {})
        if isinstance(dados, dict):
            return {str(k).strip(): str(v).strip() for k, v in dados.items() if str(v or "").strip()}
        return {}
    mapa = {}
    try:
        with open(caminho, "r", encoding="utf-8-sig", newline="") as f:
            amostra = f.read(2048)
            f.seek(0)
            delim = ";" if amostra.count(";") > amostra.count(",") else ","
            for row in csv.reader(f, delimiter=delim):
                if len(row) >= 2:
                    sku = str(row[0] or "").strip()
                    marca = str(row[1] or "").strip()
                    if sku and marca and sku.lower() not in {"sku", "codigo", "cprod"}:
                        mapa[sku] = marca
    except Exception:
        pass
    return mapa


def carregar_mapa_fotos(caminho):
    if not caminho or not os.path.exists(caminho):
        return {}
    mapa = {}
    if caminho.lower().endswith(".json"):
        dados = carregar_json(caminho, {})
        if isinstance(dados, dict):
            for k, v in dados.items():
                sku = str(k or "").strip()
                if not sku:
                    continue
                urls = v if isinstance(v, list) else [v]
                limpos = [str(u).strip() for u in urls if str(u or "").strip().startswith("http")]
                if limpos:
                    mapa[sku] = limpos
        return mapa
    try:
        with open(caminho, "r", encoding="utf-8-sig", newline="") as f:
            amostra = f.read(2048)
            f.seek(0)
            delim = ";" if amostra.count(";") > amostra.count(",") else ","
            for row in csv.reader(f, delimiter=delim):
                if len(row) >= 2:
                    sku = str(row[0] or "").strip()
                    urls = [str(c).strip() for c in row[1:] if str(c or "").strip().startswith("http")]
                    if sku and urls and sku.lower() not in {"sku", "codigo", "cprod"}:
                        mapa[sku] = urls
    except Exception:
        pass
    return mapa


def limpar_marca(valor):
    if isinstance(valor, dict):
        valor = valor.get("nome") or valor.get("descricao") or valor.get("valor") or ""
    txt = re.sub(r"\s+", " ", str(valor or "")).strip(" -–—|/\\:;,.()")
    if not txt or txt.upper() in {"NONE", "NULL", "N/A", "NA", "SEM MARCA", "0"}:
        return ""
    return txt[:80]


def extrair_marca_produto(item, data_prod=None, nome_formatado="", mapa_marcas=None):
    if not PREENCHER_MARCA:
        return ""

    sku = str((data_prod or {}).get("codigo") or (item or {}).get("codigo") or "").strip()
    if mapa_marcas and sku in mapa_marcas:
        m_mapa = limpar_marca(mapa_marcas[sku])
        if m_mapa:
            return m_mapa

    item = item or {}
    data_prod = data_prod or {}

    for origem_dict in (item, data_prod):
        for chave in ("marca", "fabricante", "nomeMarca", "marcaNome", "brand"):
            candidato = limpar_marca(origem_dict.get(chave))
            if candidato:
                return candidato

    texto_busca = " ".join(
        str(x or "")
        for x in (
            nome_formatado,
            item.get("descricao"),
            item.get("nome"),
            item.get("titulo"),
            data_prod.get("nome"),
        )
    ).upper()

    for marca_ref in MARCAS_CONHECIDAS:
        if re.search(rf"(?<![A-Z0-9]){re.escape(marca_ref)}(?![A-Z0-9])", texto_busca):
            return marca_ref.title() if marca_ref.isupper() and len(marca_ref) > 4 else marca_ref

    base_nome = str(nome_formatado or item.get("descricao") or item.get("nome") or "").strip()
    if " - " in base_nome:
        sufixo = limpar_marca(base_nome.rsplit(" - ", 1)[-1])
        if sufixo and not re.fullmatch(r"C/?\s*\d+\s*UN", sufixo.upper()) and len(sufixo) >= 2:
            return sufixo

    if PREENCHER_MARCA_FALLBACK and MARCA_PADRAO:
        return MARCA_PADRAO
    return ""


def resolver_marca_final(item, data_prod, nome_formatado, mapa_marcas=None):
    marca_atual = limpar_marca((data_prod or {}).get("marca"))
    if not PREENCHER_MARCA:
        return marca_atual
    if marca_atual and not SOBRESCREVER_MARCA_EXISTENTE:
        return marca_atual
    marca_extraida = extrair_marca_produto(item, data_prod, nome_formatado, mapa_marcas)
    return marca_extraida or marca_atual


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


def parse_peso_kg(valor, forcar_gramas=False):
    if valor is None or str(valor).strip() == "":
        return 0.0
    if isinstance(valor, (int, float)):
        num = float(valor)
    else:
        txt = str(valor).strip().lower()
        if "grama" in txt or re.search(r"\b\d+(?:[.,]\d+)?\s*g\b", txt):
            forcar_gramas = True
        num = parse_preco(txt)
    if num <= 0:
        return 0.0
    if forcar_gramas or num > 50.0:
        num = num / 1000.0
    return round(num, 3)


def resolver_peso_final(item, data_prod=None):
    item = item or {}
    data_prod = data_prod or {}

    peso_atual_liq = float(data_prod.get("pesoLiquido") or 0)
    peso_atual_bruto = float(data_prod.get("pesoBruto") or 0)

    peso_reval = 0.0
    for chave in ("pesoBruto", "pesoLiquido", "peso", "pesoKg", "pesoUnitario"):
        val = parse_peso_kg(item.get(chave), forcar_gramas=False)
        if val > 0:
            peso_reval = val
            break
    if peso_reval <= 0:
        for chave in ("pesoGramas", "pesoGr", "gramas"):
            val = parse_peso_kg(item.get(chave), forcar_gramas=True)
            if val > 0:
                peso_reval = val
                break

    peso_liq = peso_atual_liq if peso_atual_liq > 0 else (peso_reval if peso_reval > 0 else PESO_PADRAO_KG)
    peso_bruto = peso_atual_bruto if peso_atual_bruto > 0 else (peso_reval if peso_reval > 0 else peso_liq)
    if peso_bruto < peso_liq:
        peso_bruto = peso_liq
    return round(peso_liq, 3), round(peso_bruto, 3)


def carregar_skus_alvo(caminho):
    if not caminho or not os.path.exists(caminho):
        return []
    skus = []
    vistos = set()
    try:
        with open(caminho, "r", encoding="utf-8-sig", newline="") as f:
            amostra = f.read(2048)
            f.seek(0)
            delim = ";" if amostra.count(";") > amostra.count(",") else ","
            reader = csv.reader(f, delimiter=delim)
            for row in reader:
                if not row:
                    continue
                candidato = str(row[0] or "").strip()
                if not candidato or candidato.lower() in {"sku", "codigo", "cprod", "sku principal"}:
                    continue
                if candidato not in vistos:
                    vistos.add(candidato)
                    skus.append(candidato)
    except Exception as exc:
        print(f"Aviso ao ler {caminho}: {str(exc)[:120]}", flush=True)
    return skus


def deduplicar_urls(externas, maximo=MAX_FOTOS_POR_ITEM):
    unicas = []
    for item in (externas or []):
        link = item.get("link") if isinstance(item, dict) else item
        if link and not any(x.get("link") == link for x in unicas):
            unicas.append({"link": link})
        if len(unicas) >= maximo:
            break
    return unicas


def montar_payload_midia(externas):
    unicas = deduplicar_urls(externas, maximo=MAX_FOTOS_POR_ITEM)
    return {"imagens": {"imagensURL": unicas}}


def contar_imagens_produto(data_prod):
    midia = data_prod.get("midia") or {}
    imagens = midia.get("imagens") or {}
    urls = imagens.get("imagensURL") or []
    externas = imagens.get("externas") or []
    internas = imagens.get("internas") or []
    return max(len(urls), len(externas), len(internas))


def extrair_urls_imagens_produto(data_prod):
    midia = data_prod.get("midia") or {}
    imagens = midia.get("imagens") or {}
    urls = []
    for item in (imagens.get("imagensURL") or []):
        link = item.get("link") if isinstance(item, dict) else item
        if isinstance(link, str) and link.startswith("http"):
            urls.append(link)
    for item in (imagens.get("externas") or []):
        if isinstance(item, dict):
            link = item.get("link") or item.get("url")
            if isinstance(link, str) and link.startswith("http"):
                urls.append(link)
    return deduplicar_urls(urls, maximo=MAX_FOTOS_POR_ITEM)


def aplicar_dimensoes_minimas_shopee(payload, item=None, data_prod=None):
    origem = data_prod or {}
    peso_liq, peso_bruto = resolver_peso_final(item, origem)
    dim = dict(origem.get("dimensoes") or {})
    largura = float(dim.get("largura") or 0)
    altura = float(dim.get("altura") or 0)
    profundidade = float(dim.get("profundidade") or 0)

    payload["pesoLiquido"] = peso_liq
    payload["pesoBruto"] = peso_bruto
    payload["dimensoes"] = {
        "largura": largura if largura >= 1 else 10,
        "altura": altura if altura >= 1 else 2,
        "profundidade": profundidade if profundidade >= 1 else 15,
        "unidadeMedida": 1,
    }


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
    marca_txt = limpar_marca(item.get("marca"))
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


def montar_descricao_especificacoes(item, data_prod, sku, nome_prod, ncm_norm, marca_final=""):
    base = str(
        item.get("descricaoDetalhada")
        or item.get("infAdicionais")
        or item.get("descricaoComplementar")
        or item.get("observacoes")
        or data_prod.get("descricaoCurta")
        or ""
    ).strip()

    marca = marca_final or limpar_marca(item.get("marca") or item.get("fabricante") or data_prod.get("marca"))
    gtin = str(item.get("codigoBarras") or item.get("gtin") or data_prod.get("gtin") or "").strip()
    modelo = str(item.get("modelo") or item.get("referencia") or "").strip()
    cor = str(item.get("cor") or "").strip()
    material = str(item.get("material") or item.get("composicao") or "").strip()
    qtd_emb = extrair_qtd_embalagem(item, f"{nome_prod} {base}")

    peso_kg, _ = resolver_peso_final(item, data_prod)
    dim = dict(data_prod.get("dimensoes") or {})
    larg = float(dim.get("largura") or 10)
    alt = float(dim.get("altura") or 2)
    prof = float(dim.get("profundidade") or 15)

    linhas = []
    if base:
        linhas.append(base)
    linhas.append("")
    linhas.append("ESPECIFICAÇÕES DO PRODUTO:")
    linhas.append(f"- SKU / Código: {sku}")
    if marca:
        linhas.append(f"- Marca: {marca}")
    if modelo:
        linhas.append(f"- Modelo/Referência: {modelo}")
    if cor:
        linhas.append(f"- Cor: {cor}")
    if material:
        linhas.append(f"- Material: {material}")
    if gtin:
        linhas.append(f"- EAN/GTIN: {gtin}")
    linhas.append(f"- Quantidade por embalagem: {qtd_emb} UN")
    linhas.append(f"- NCM: {ncm_norm}")
    linhas.append(f"- Peso: {peso_kg:.3f} kg")
    linhas.append(f"- Dimensões (C x L x A): {prof:.0f} x {larg:.0f} x {alt:.0f} cm")
    return "\n".join(linhas)[:5000]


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
                print(
                    f"Aviso: falha ao autenticar na Reval (tentativa {tentativa}/3): {str(exc)[:120]}. Tentando novamente...",
                    flush=True,
                )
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
    padrao = re.compile(rf"^{re.escape(str(sku))}_\d+(?:_[A-Za-z0-9]+)?\.jpg$")
    externas = []
    for nome_arq in sorted(os.listdir(CACHE_FOTOS_DIR)):
        if padrao.match(nome_arq) and repo:
            link = f"https://raw.githubusercontent.com/{repo}/main/fotos/{nome_arq}"
            if not any(e.get("link") == link for e in externas):
                externas.append({"link": link})
    return externas[:MAX_FOTOS_POR_ITEM]


def _fundo_gradiente(tamanho, cor_topo, cor_baixo):
    w, h = tamanho
    base = Image.new("RGB", (w, h), cor_topo)
    draw = ImageDraw.Draw(base)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(cor_topo[0] * (1 - t) + cor_baixo[0] * t)
        g = int(cor_topo[1] * (1 - t) + cor_baixo[1] * t)
        b = int(cor_topo[2] * (1 - t) + cor_baixo[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    return base


def _remover_fundo_claro_aproximado(img_rgb, limiar=242):
    rgba = img_rgb.convert("RGBA")
    px = rgba.getdata()
    novo = []
    for r, g, b, _ in px:
        if r >= limiar and g >= limiar and b >= limiar:
            novo.append((r, g, b, 0))
        else:
            novo.append((r, g, b, 255))
    rgba.putdata(novo)
    return rgba


def _gerar_variacao_fundo(base_rgb, destino, estilo, sku):
    if estilo == "estudio_angulo":
        w, h = base_rgb.size
        cw, ch = max(1, int(w * 0.86)), max(1, int(h * 0.86))
        left = max(0, min(w - cw, int((w - cw) * 0.35)))
        top = max(0, min(h - ch, int((h - ch) * 0.50)))
        rec = base_rgb.crop((left, top, left + cw, top + ch)).rotate(-4, resample=Image.BICUBIC, expand=True)
        canvas = _fundo_gradiente((1000, 1000), (248, 250, 252), (226, 232, 240))
        rec.thumbnail((840, 840), Image.Resampling.LANCZOS)
        ox = (1000 - rec.width) // 2 - 25
        oy = (1000 - rec.height) // 2
        canvas.paste(rec, (ox, oy))
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle([32, 928, 230, 968], radius=8, fill=(30, 41, 59))
        draw.text((48, 941), f"SKU {sku}", fill=(255, 255, 255))
        canvas.save(destino, format="JPEG", quality=88, optimize=True)
    elif estilo == "blur_sombra":
        bg = base_rgb.resize((1000, 1000), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=28))
        veio = Image.new("RGBA", (1000, 1000), (255, 255, 255, 165))
        canvas = Image.alpha_composite(bg.convert("RGBA"), veio).convert("RGB")
        recorte_rgba = _remover_fundo_claro_aproximado(base_rgb)
        recorte_rgba.thumbnail((820, 820), Image.Resampling.LANCZOS)
        sombra = Image.new("RGBA", recorte_rgba.size, (15, 23, 42, 0))
        alpha = recorte_rgba.split()[3].filter(ImageFilter.GaussianBlur(10))
        sombra.putalpha(alpha)
        canvas_rgba = canvas.convert("RGBA")
        ox = (1000 - recorte_rgba.width) // 2 + 25
        oy = (1000 - recorte_rgba.height) // 2
        canvas_rgba.paste(sombra, (ox + 10, oy + 14), sombra)
        canvas_rgba.paste(recorte_rgba, (ox, oy), recorte_rgba)
        canvas_rgba.convert("RGB").save(destino, format="JPEG", quality=88, optimize=True)
    else:
        canvas = Image.new("RGB", (1000, 1000), (238, 242, 246))
        rec = base_rgb.copy()
        rec.thumbnail((840, 840), Image.Resampling.LANCZOS)
        ox = (1000 - rec.width) // 2
        oy = (1000 - rec.height) // 2
        canvas.paste(rec, (ox, oy))
        canvas.save(destino, format="JPEG", quality=88, optimize=True)


def completar_fotos_ate_alvo(caminho_origem, sku, nomes_existentes, total_atual, alvo_total=3):
    faltam = max(0, alvo_total - total_atual)
    if faltam == 0 or not os.path.exists(caminho_origem):
        return []

    nomes_set = set(nomes_existentes or [])
    candidatos = [
        ("estudio_angulo", f"{sku}_1_ang.jpg"),
        ("blur_sombra", f"{sku}_2_fundo.jpg"),
        ("fundo_solido", f"{sku}_3_solido.jpg"),
    ]
    if faltam == 1:
        candidatos = [
            ("fundo_solido", f"{sku}_3_solido.jpg"),
            ("blur_sombra", f"{sku}_2_fundo.jpg"),
            ("estudio_angulo", f"{sku}_1_ang.jpg"),
        ]

    gerados = []
    if PIL_DISPONIVEL:
        try:
            with Image.open(caminho_origem) as img:
                base_rgb = ImageOps.exif_transpose(img).convert("RGB")
            for estilo, nome_arq in candidatos:
                if len(gerados) >= faltam:
                    break
                if nome_arq in nomes_set:
                    continue
                destino = os.path.join(CACHE_FOTOS_DIR, nome_arq)
                if not os.path.exists(destino):
                    _gerar_variacao_fundo(base_rgb, destino, estilo, sku)
                gerados.append(nome_arq)
            return gerados
        except Exception as exc:
            print(f"Aviso completar fotos {sku}: {str(exc)[:120]}", flush=True)
    return gerados


def sku_em_cache_404(sem_foto_cache, sku, agora):
    ts = sem_foto_cache.get(sku)
    if not ts:
        return False
    return (agora - float(ts)) < (RECHECK_404_DIAS * 86400)


def baixar_fotos_reval(reval_token, sku, item, cache_fotos, contador_fotos, sem_foto_cache=None, mapa_fotos=None):
    headers_rev = {"Authorization": f"Bearer {reval_token}", "Accept": "application/json"}
    externas = []
    baixou_novo = False
    agora = time.time()
    sem_foto_cache = sem_foto_cache if isinstance(sem_foto_cache, dict) else {}

    url_img = item.get("urlImagem") or item.get("imagem") or item.get("foto")
    if isinstance(url_img, str) and url_img.startswith("http"):
        externas.append({"link": url_img})

    if mapa_fotos and sku in mapa_fotos:
        for u in mapa_fotos[sku]:
            if not any(e.get("link") == u for e in externas):
                externas.append({"link": u})

    chave_sku = f"sku_{sku}"
    if cache_fotos.get(chave_sku):
        for nome_arq in cache_fotos[chave_sku]:
            caminho = os.path.join(CACHE_FOTOS_DIR, nome_arq)
            link = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/main/fotos/{nome_arq}"
            if os.path.exists(caminho) and not any(e.get("link") == link for e in externas):
                externas.append({"link": link})
        if len(externas) >= MIN_FOTOS_UNICAS:
            return deduplicar_urls(externas), False

    if SALVAR_FOTOS_NO_DISCO:
        em_disco = fotos_em_disco_para_sku(sku, GITHUB_REPOSITORY)
        for e in em_disco:
            if not any(x.get("link") == e["link"] for x in externas):
                externas.append(e)
        if len(externas) >= MIN_FOTOS_UNICAS:
            return deduplicar_urls(externas), False

    if (
        len(deduplicar_urls(externas)) < MIN_FOTOS_UNICAS
        and contador_fotos["buscas"] < MAX_BUSCAS_FOTO_POR_RODADA
        and not sku_em_cache_404(sem_foto_cache, sku, agora)
    ):
        contador_fotos["buscas"] += 1
        try:
            r = requests.get(
                f"{REVAL_BASE}/imagem/get-all-imagem",
                headers=headers_rev,
                params={"produto": sku},
                timeout=10,
                verify=False,
            )
            if r.status_code == 404:
                sem_foto_cache[sku] = agora
                if contador_fotos["buscas"] <= 10:
                    print(f"DEBUG Reval foto {sku}: status=404 (cacheado por {RECHECK_404_DIAS}d)", flush=True)
            elif r.status_code != 200 or not r.text.strip():
                if contador_fotos["buscas"] <= 10:
                    print(f"DEBUG Reval foto {sku}: status={r.status_code} corpo={r.text[:140]}", flush=True)
            else:
                dados = r.json()
                if isinstance(dados, dict) and dados.get("arquivo"):
                    lista = [dados]
                elif isinstance(dados, list):
                    lista = dados
                else:
                    lista = dados.get("models") or dados.get("data") or []

                if not lista:
                    sem_foto_cache[sku] = agora
                    if contador_fotos["buscas"] <= 10:
                        print(f"DEBUG Reval foto {sku}: lista vazia (tipo={type(dados).__name__})", flush=True)
                else:
                    sem_foto_cache.pop(sku, None)

                nomes_salvos = list(cache_fotos.get(chave_sku) or [])
                for idx, img in enumerate(lista[:MAX_FOTOS_POR_ITEM]):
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
                        if nome_arq not in nomes_salvos:
                            nomes_salvos.append(nome_arq)
                        link = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/main/fotos/{nome_arq}"
                        if not any(e.get("link") == link for e in externas):
                            externas.append({"link": link})
                if nomes_salvos:
                    cache_fotos[chave_sku] = nomes_salvos
        except Exception as e:
            print("Erro foto:", sku, str(e)[:120], flush=True)

    atuais_dedup = deduplicar_urls(externas)
    if SALVAR_FOTOS_NO_DISCO and GERAR_SEGUNDA_FOTO_LOCAL and 0 < len(atuais_dedup) < MIN_FOTOS_UNICAS:
        nomes_atuais = list(cache_fotos.get(chave_sku) or [])
        base_arq = next(
            (n for n in nomes_atuais if os.path.exists(os.path.join(CACHE_FOTOS_DIR, n))),
            None,
        )
        if not base_arq and os.path.isdir(CACHE_FOTOS_DIR):
            base_arq = next(
                (n for n in sorted(os.listdir(CACHE_FOTOS_DIR)) if n.startswith(f"{sku}_") and n.endswith(".jpg")),
                None,
            )
        if base_arq:
            extras = completar_fotos_ate_alvo(
                os.path.join(CACHE_FOTOS_DIR, base_arq),
                sku,
                nomes_atuais,
                total_atual=len(atuais_dedup),
                alvo_total=MIN_FOTOS_UNICAS,
            )
            for nome_extra in extras:
                caminho_extra = os.path.join(CACHE_FOTOS_DIR, nome_extra)
                if os.path.exists(caminho_extra):
                    if nome_extra not in nomes_atuais:
                        nomes_atuais.append(nome_extra)
                        baixou_novo = True
                    link_extra = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/main/fotos/{nome_extra}"
                    if not any(x.get("link") == link_extra for x in externas):
                        externas.append({"link": link_extra})
            if nomes_atuais:
                cache_fotos[chave_sku] = nomes_atuais

    return deduplicar_urls(externas), baixou_novo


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
    skus_prioritarios=None,
    mapa_marcas=None,
    sem_foto_cache=None,
    mapa_fotos=None,
):
    inicio_fase = time.monotonic()
    enviados = 0
    erros = 0
    pulados_ok = 0
    sem_foto_suf = 0
    pulados_404 = 0

    ordenados = []
    vistos = set()
    for sku in (skus_prioritarios or []):
        if sku in skus_no_bling and sku not in vistos:
            vistos.add(sku)
            ordenados.append((sku, skus_no_bling[sku]))
    for sku, pid in skus_no_bling.items():
        if sku not in vistos:
            vistos.add(sku)
            ordenados.append((sku, pid))

    candidatos = [(sku, pid) for sku, pid in ordenados if pid not in fotos_enviadas_bling]
    print(f"Preparando fotos (< {MIN_FOTOS_UNICAS} imagens) no Bling ({len(candidatos)} pendentes)...", flush=True)

    fila_put = []
    baixou_alguma = False
    agora = time.time()

    for sku, prod_id in candidatos:
        if len(fila_put) >= limite_itens:
            break
        if time.monotonic() - inicio_fase >= max_segundos * 0.60:
            print("Aviso: janela de download de fotos atingida; indo para push + PUT.", flush=True)
            break

        item = mapa_reval.get(sku, {"codigo": sku})
        try:
            det = req_bling(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
            if det.status_code != 200:
                continue
            data_prod = (det.json() or {}).get("data") or {}
            if contar_imagens_produto(data_prod) >= MIN_FOTOS_UNICAS:
                fotos_enviadas_bling.add(prod_id)
                pulados_ok += 1
                if pulados_ok <= 20:
                    print(f"Pulando {sku}: ja tem >= {MIN_FOTOS_UNICAS} imagens no Bling", flush=True)
                continue

            ja_404 = sku_em_cache_404(sem_foto_cache, sku, agora)
            novas_externas, baixou_novo = baixar_fotos_reval(
                reval_token, sku, item, cache_fotos, contador_fotos, sem_foto_cache, mapa_fotos
            )
            if baixou_novo:
                baixou_alguma = True

            if len(novas_externas) >= MIN_FOTOS_UNICAS:
                fila_put.append((sku, prod_id, item, data_prod, novas_externas, True))
            elif ATUALIZAR_MARCA_SEM_FOTO and PREENCHER_MARCA:
                urls_atuais = extrair_urls_imagens_produto(data_prod)
                marca_atual = limpar_marca(data_prod.get("marca"))
                nome_prev = montar_nome_produto(item, sku) if ATUALIZAR_NOME_EXISTENTES else (data_prod.get("nome") or "")
                marca_alvo = resolver_marca_final(item, data_prod, nome_prev, mapa_marcas)
                peso_liq, peso_bruto = resolver_peso_final(item, data_prod)
                peso_mudou = (
                    abs(float(data_prod.get("pesoLiquido") or 0) - peso_liq) > 0.001
                    or abs(float(data_prod.get("pesoBruto") or 0) - peso_bruto) > 0.001
                )
                if (marca_alvo and (marca_atual != marca_alvo or SOBRESCREVER_MARCA_EXISTENTE)) or peso_mudou:
                    fila_put.append((sku, prod_id, item, data_prod, urls_atuais, False))
                else:
                    sem_foto_suf += 1
                    if ja_404:
                        pulados_404 += 1
            else:
                sem_foto_suf += 1
                if ja_404:
                    pulados_404 += 1
                if sem_foto_suf <= 30:
                    print(f"Sem fotos suficientes para {sku}: encontrou {len(novas_externas)}", flush=True)
        except Exception as exc:
            erros += 1
            print(f"Erro preparar foto {sku}: {str(exc)[:120]}", flush=True)

    print(
        f"Diagnostico fotos | PuladosOK:{pulados_ok} | SemFotoSuf:{sem_foto_suf} | "
        f"Cache404:{pulados_404} | FilaPUT:{len(fila_put)}",
        flush=True,
    )

    if baixou_alguma:
        if not publicar_fotos_github():
            print("Aviso: push das novas fotos falhou; abortando PUT para nao enviar link quebrado.", flush=True)
            return 0, erros

    for sku, prod_id, item, data_prod, novas_externas, tem_fotos_suficientes in fila_put:
        if time.monotonic() - inicio_fase >= max_segundos:
            print(f"Aviso: janela de fotos ({max_segundos}s) atingida; continua na proxima rodada.", flush=True)
            break
        try:
            trib_atual = dict(data_prod.get("tributacao") or {})
            ncm_norm = normalizar_ncm(item, trib_atual.get("ncm"))
            if not trib_atual.get("ncm"):
                trib_atual["ncm"] = ncm_norm
            if trib_atual.get("origem") is None:
                trib_atual["origem"] = ORIGEM_PADRAO

            nome_formatado = (
                montar_nome_produto(item, sku)
                if ATUALIZAR_NOME_EXISTENTES
                else (data_prod.get("nome") or montar_nome_produto(item, sku))
            )
            marca_final = resolver_marca_final(item, data_prod, nome_formatado, mapa_marcas)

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
                "descricaoCurta": montar_descricao_especificacoes(
                    item, data_prod, sku, nome_formatado, ncm_norm, marca_final=marca_final
                ),
                "tributacao": trib_atual,
            }
            if qtd_midia > 0:
                payload_put["midia"] = midia_payload
            elif isinstance(data_prod.get("midia"), dict):
                payload_put["midia"] = data_prod["midia"]

            cat_id = (data_prod.get("categoria") or {}).get("id")
            if cat_id:
                payload_put["categoria"] = {"id": cat_id}
            gtin_val = data_prod.get("gtin") or str(item.get("codigoBarras") or "").strip()
            if gtin_val:
                payload_put["gtin"] = gtin_val
            if marca_final:
                payload_put["marca"] = marca_final
            aplicar_dimensoes_minimas_shopee(payload_put, item=item, data_prod=data_prod)

            r_upd = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload_put)
            time.sleep(0.20)
            if r_upd.status_code in (200, 201, 204):
                if tem_fotos_suficientes and qtd_midia >= MIN_FOTOS_UNICAS:
                    fotos_enviadas_bling.add(prod_id)
                    enviados += 1
                aplicar_regras_brinquedo(session, prod_id, nome_formatado)
                print(
                    f"{'Foto/marca' if tem_fotos_suficientes else 'Marca/peso'} SKU {sku} "
                    f"(id {prod_id}): {qtd_midia} img(s) | marca={marca_final or '-'} | peso={payload_put['pesoBruto']}kg",
                    flush=True,
                )
            else:
                erros += 1
                print(f"Aviso Bling PUT foto {sku}: {r_upd.status_code} {r_upd.text[:160]}", flush=True)
        except Exception as exc:
            erros += 1
            print(f"Erro PUT foto {sku}: {str(exc)[:120]}", flush=True)

    return enviados, erros


def sincronizar():
    inicio = time.monotonic()
    skus_prioritarios = carregar_skus_alvo(SKUS_ALVO_FILE)
    mapa_marcas = carregar_mapa_marcas(MARCAS_POR_SKU_FILE)
    mapa_fotos = carregar_mapa_fotos(FOTOS_POR_SKU_FILE)
    print(
        f"Iniciando (SOMENTE ATUALIZAR EXISTENTES; NOVOS={int(CADASTRO_NOVOS_HABILITADO)}) | "
        f"MODO_FOTOS={int(MODO_FOTOS)} | MIN_FOTOS_UNICAS={MIN_FOTOS_UNICAS} | "
        f"LIMITE_PUT={LIMITE_PUT_POR_RODADA} | LIMITE_FOTOS={LIMITE_FOTOS_EXISTENTES_POR_RODADA} | "
        f"ALVOS={len(skus_prioritarios)} | MARCAS_MAP={len(mapa_marcas)} | FOTOS_MAP={len(mapa_fotos)} | "
        f"PIL={int(PIL_DISPONIVEL)} | PESO_PADRAO={PESO_PADRAO_KG}kg | "
        f"FILTRO_TEXTO='{FILTRO_TEXTO}' | FILTRO_EXCLUIR={FILTRO_EXCLUIR} | PREENCHER_MARCA={int(PREENCHER_MARCA)}",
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
    total_reval_bruto = len(produtos_reval)
    if FILTRO_TEXTO or FILTRO_EXCLUIR:
        produtos_reval = [it for it in produtos_reval if passa_filtro_produto(it)]
    total_reval = len(produtos_reval)
    mapa_reval = {str(it.get("codigo") or "").strip(): it for it in produtos_reval if it.get("codigo")}
    print(
        f"Total de produtos lidos da Reval: {total_reval} (de {total_reval_bruto} brutos) "
        f"({time.monotonic() - inicio:.1f}s)",
        flush=True,
    )

    cache_estoque = carregar_json(CACHE_ESTOQUE_FILE, {})
    verificados_ncm = set(carregar_json(ESTADO_NCM_FILE, []))
    fotos_enviadas_bling = set(carregar_json(FOTOS_BLING_FILE, []))
    sem_foto_cache = carregar_json(REVAL_SEM_FOTO_FILE, {})
    if not isinstance(sem_foto_cache, dict):
        sem_foto_cache = {}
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
        time.sleep(0.20)

    total_bling_bruto = len(skus_no_bling)
    if FILTRO_TEXTO or FILTRO_EXCLUIR:
        skus_filtrados = {}
        for sku, pid in skus_no_bling.items():
            item_rev = mapa_reval.get(sku)
            if item_rev is not None:
                skus_filtrados[sku] = pid
            else:
                item_sintetico = {"codigo": sku, "nome": sku, "descricao": sku}
                if passa_filtro_produto(item_sintetico):
                    skus_filtrados[sku] = pid
        skus_no_bling = skus_filtrados

    print(f"Total SKUs no Bling: {len(skus_no_bling)} (de {total_bling_bruto} brutos).", flush=True)

    atualizados = 0
    atualizados_preco = 0
    atualizados_foto = 0
    erros_loop = 0
    parou_por_tempo = False
    contador_fotos = {"buscas": 0}
    stats = {"ja_bling": 0, "fora_do_bling": 0}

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
            skus_prioritarios=skus_prioritarios,
            mapa_marcas=mapa_marcas,
            sem_foto_cache=sem_foto_cache,
            mapa_fotos=mapa_fotos,
        )
        atualizados_foto += env_f
        erros_loop += err_f
    else:
        saldos_bling = {}
        print("Buscando saldos...", flush=True)
        id_para_sku = {v: k for k, v in skus_no_bling.items()}
        todos_ids = list(id_para_sku.keys())
        for idx in range(0, len(todos_ids), 50):
            if time.monotonic() - inicio > MAX_SEGUNDOS_EXECUCAO * 0.25:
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
            time.sleep(0.20)

        teto_loop_principal = MAX_SEGUNDOS_EXECUCAO * (0.65 if ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL else 1.0)
        print("5. Atualizando apenas SKUs existentes no Bling (sem cadastrar novos)...", flush=True)

        for i, item in enumerate(produtos_reval, start=1):
            if time.monotonic() - inicio >= teto_loop_principal:
                parou_por_tempo = True
                print(f"AVISO: Tempo do ciclo principal atingido no item {i}/{total_reval}.", flush=True)
                break

            if i % 250 == 0 or i == total_reval:
                print(
                    f"Progresso {i}/{total_reval} ({time.monotonic() - inicio:.0f}s) | "
                    f"Est:{atualizados} Put:{atualizados_preco} Fotos:{atualizados_foto} "
                    f"ForaBling:{stats['fora_do_bling']} Err:{erros_loop}",
                    flush=True,
                )

            sku = str(item.get("codigo") or "").strip()
            if not sku:
                continue

            if sku not in skus_no_bling:
                stats["fora_do_bling"] += 1
                continue

            prod_id = skus_no_bling[sku]
            stats["ja_bling"] += 1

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
                        time.sleep(0.20)
                        if r_est.status_code in (200, 201):
                            cache_estoque[sku] = estoque_seguro
                            atualizados += 1
                        else:
                            erros_loop += 1
                    except Exception:
                        erros_loop += 1

            nome_alvo = montar_nome_produto(item, sku)
            chave_espec = f"espec_v2_{sku}"
            ja_verificado = (prod_id in verificados_ncm) and (cache_estoque.get(chave_espec) == 1)

            precisa_put = (
                atualizados_preco < LIMITE_PUT_POR_RODADA
                and (
                    FORCAR_ATUALIZAR_ESPEC
                    or not ja_verificado
                    or (preco_venda > 0 and cache_estoque.get(f"preco_{sku}") != preco_venda)
                    or (ATUALIZAR_NOME_EXISTENTES and cache_estoque.get(f"nome_{sku}") != nome_alvo)
                )
            )

            if precisa_put:
                try:
                    det = req_bling(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
                    if det.status_code == 200:
                        data_prod = (det.json() or {}).get("data") or {}
                        trib = dict(data_prod.get("tributacao") or {})
                        ncm_norm = normalizar_ncm(item, trib.get("ncm"))
                        trib["ncm"] = ncm_norm
                        if trib.get("origem") is None:
                            trib["origem"] = ORIGEM_PADRAO
                        nome_formatado = nome_alvo if ATUALIZAR_NOME_EXISTENTES else (data_prod.get("nome") or nome_alvo)
                        marca_final = resolver_marca_final(item, data_prod, nome_formatado, mapa_marcas)

                        payload_put = {
                            "nome": nome_formatado,
                            "codigo": data_prod.get("codigo") or sku,
                            "preco": preco_venda if preco_venda > 0 else (data_prod.get("preco") or 1.0),
                            "tipo": data_prod.get("tipo", "P"),
                            "situacao": "A" if estoque_seguro > 0 else "I",
                            "formato": data_prod.get("formato", "S"),
                            "unidade": data_prod.get("unidade") or "UN",
                            "condicao": CONDICAO_PADRAO,
                            "descricaoCurta": montar_descricao_especificacoes(
                                item, data_prod, sku, nome_formatado, ncm_norm, marca_final=marca_final
                            ),
                            "tributacao": trib,
                        }
                        cat_id = (data_prod.get("categoria") or {}).get("id")
                        if cat_id:
                            payload_put["categoria"] = {"id": cat_id}
                        gtin_val = data_prod.get("gtin") or str(item.get("codigoBarras") or "").strip()
                        if gtin_val:
                            payload_put["gtin"] = gtin_val
                        if marca_final:
                            payload_put["marca"] = marca_final
                        if isinstance(data_prod.get("midia"), dict):
                            payload_put["midia"] = data_prod["midia"]
                        aplicar_dimensoes_minimas_shopee(payload_put, item=item, data_prod=data_prod)

                        r_upd = req_bling(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload_put)
                        time.sleep(0.20)
                        if r_upd.status_code in (200, 201, 204):
                            if preco_venda > 0:
                                cache_estoque[f"preco_{sku}"] = preco_venda
                            cache_estoque[f"nome_{sku}"] = nome_formatado
                            cache_estoque[chave_espec] = 1
                            verificados_ncm.add(prod_id)
                            atualizados_preco += 1
                            aplicar_regras_brinquedo(session, prod_id, nome_formatado)
                        else:
                            erros_loop += 1
                except Exception:
                    erros_loop += 1

        if ATUALIZAR_FOTOS_EXISTENTES_NO_MODO_NORMAL:
            restante = max(30, MAX_SEGUNDOS_EXECUCAO - int(time.monotonic() - inicio))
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
                skus_prioritarios=skus_prioritarios,
                mapa_marcas=mapa_marcas,
                sem_foto_cache=sem_foto_cache,
                mapa_fotos=mapa_fotos,
            )
            atualizados_foto += env_f
            erros_loop += err_f

    salvar_json(CACHE_ESTOQUE_FILE, cache_estoque)
    salvar_json(ESTADO_NCM_FILE, sorted(verificados_ncm))
    salvar_json(FOTOS_BLING_FILE, sorted(fotos_enviadas_bling))
    salvar_json(REVAL_SEM_FOTO_FILE, sem_foto_cache)
    if SALVAR_FOTOS_NO_DISCO:
        salvar_json(CACHE_FOTOS_INDEX, cache_fotos)

    print(
        f"RESUMO | Bling: {len(skus_no_bling)} | ForaBling: {stats['fora_do_bling']} | "
        f"FotosEnv: {atualizados_foto} | Estoque: {atualizados} | PutEspec: {atualizados_preco} | "
        f"Erros: {erros_loop} | ParouTempo: {parou_por_tempo}",
        flush=True,
    )


if __name__ == "__main__":
    sincronizar()
