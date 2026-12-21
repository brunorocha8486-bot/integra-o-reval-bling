import os
import re
import json
import time
import base64
import hashlib
from urllib.parse import urlparse
import requests

BLING_BASE = "https://api.bling.com.br/Api/v3"
TOKEN_FILE = "bling_tokens.json"
ESTADO_NCM_FILE = "ncm_verificados.json"
STORAGE_STATE_FILE = "bling_storage.json"
CACHE_FOTOS_DIR = "fotos"
CACHE_FOTOS_INDEX = os.path.join(CACHE_FOTOS_DIR, "index.json")

NCM_PADRAO = "9503.00.99"
ORIGEM_PADRAO = 0
LIMITE_NOVOS_POR_RODADA = 150
LIMITE_ARMAZENAMENTO_MB = float(os.environ.get("BLING_MAX_STORAGE_MB", "55.0"))
ESTOQUE_PAUSA_LIMITE = 15
MULTIPLICADOR_PRECO = float(os.environ.get("PRECO_MULTIPLICADOR", "1.6"))

REVAL_FEED_URL = os.environ.get("REVAL_FEED_URL", "").strip()
REVAL_FEED_FILE = os.environ.get("REVAL_FEED_FILE", "reval_produtos.json")
BLING_STORAGE_ENDPOINT = os.environ.get("BLING_STORAGE_ENDPOINT", "").strip()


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


def get_token():
    client_id = os.environ.get("BLING_CLIENT_ID", "")
    client_secret = os.environ.get("BLING_CLIENT_SECRET", "")
    tokens = carregar_json(TOKEN_FILE, {})

    auth = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    r = requests.post(
        f"{BLING_BASE}/oauth/token",
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "1.0",
        },
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens.get("refresh_token", ""),
        },
        timeout=30,
    )
    if r.status_code == 200:
        tokens = r.json()
        salvar_json(TOKEN_FILE, tokens)
    return tokens["access_token"]


def req(session, method, url, **kwargs):
    kwargs.setdefault("timeout", 30)
    tentativas = 0
    while True:
        r = session.request(method, url, **kwargs)
        if r.status_code == 429 and tentativas < 8:
            tentativas += 1
            time.sleep(min(2.0 * tentativas, 12.0))
            continue
        return r


def obter_armazenamento_mb(session, estado_storage):
    env_mb = os.environ.get("BLING_STORAGE_MB", "").strip()
    if env_mb:
        try:
            val = float(env_mb)
            estado_storage["origem_medicao"] = "env_override"
            estado_storage["estimado_mb"] = round(val, 3)
            return val
        except ValueError:
            pass

    if BLING_STORAGE_ENDPOINT:
        try:
            r = req(session, "GET", BLING_STORAGE_ENDPOINT)
            if r.status_code == 200:
                payload = r.json() or {}
                for chave in ("storage_mb", "used_mb", "armazenamento_mb"):
                    if chave in payload:
                        val = float(payload[chave])
                        estado_storage["origem_medicao"] = "endpoint"
                        estado_storage["estimado_mb"] = round(val, 3)
                        return val
        except Exception:
            pass

    estado_storage.setdefault("origem_medicao", "estimativa_local")
    estado_storage.setdefault("bytes_acumulados", 0)
    return round(float(estado_storage["bytes_acumulados"]) / (1024 * 1024), 3)


def carregar_reval():
    if REVAL_FEED_URL:
        r = requests.get(REVAL_FEED_URL, timeout=60)
        r.raise_for_status()
        data = r.json()
        return data.get("produtos") if isinstance(data, dict) else data
    data = carregar_json(REVAL_FEED_FILE, [])
    return data.get("produtos") if isinstance(data, dict) else data


def normalizar_sku(valor):
    return re.sub(r"\s+", "", str(valor or "").strip().upper())


def formatar_titulo_com_quantidade(nome, qtd):
    nome_limpo = " ".join(str(nome or "").split()).strip()
    qtd_int = max(int(qtd or 1), 1)
    if qtd_int <= 1:
        return nome_limpo
    padrao_qtd = rf"\b(kit|pack|cx|caixa|pct|pacote|un|und)\s*c/?\s*{qtd_int}\b|\b{qtd_int}\s*(un|und|pcs|peças|pecas)\b"
    if re.search(padrao_qtd, nome_limpo, flags=re.IGNORECASE):
        return nome_limpo
    return f"{nome_limpo} - Kit {qtd_int} un"


def calcular_preco(custo, preco_informado=None):
    if preco_informado is not None:
        try:
            val = float(preco_informado)
            if val > 0:
                return round(val, 2)
        except (TypeError, ValueError):
            pass
    try:
        c = float(custo or 0)
    except (TypeError, ValueError):
        c = 0.0
    if c <= 0:
        return 19.90
    return round(c * MULTIPLICADOR_PRECO, 2)


def extensao_imagem(url):
    path = urlparse(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    return ".jpg"


def preparar_midia_com_cache(urls_imagens, cache_index, existentes_midia=None):
    """Baixa/valida imagens no cache local `fotos/` e monta o bloco `midia` para o Bling."""
    urls_limpas = []
    for u in (urls_imagens or []):
        if isinstance(u, dict):
            u = u.get("url") or u.get("link") or ""
        u = str(u or "").strip()
        if u.startswith(("http://", "https://")) and u not in urls_limpas:
            urls_limpas.append(u)

    externas = []
    bytes_novos = 0
    for url in urls_limpas[:8]:
        chave = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        entrada = cache_index.get(chave)
        arquivo_local = entrada.get("arquivo") if isinstance(entrada, dict) else None

        if not arquivo_local or not os.path.exists(arquivo_local):
            ext = extensao_imagem(url)
            arquivo_local = os.path.join(CACHE_FOTOS_DIR, f"{chave}{ext}")
            try:
                resp = requests.get(url, timeout=25)
                if resp.status_code == 200 and resp.content:
                    conteudo = resp.content
                    os.makedirs(CACHE_FOTOS_DIR, exist_ok=True)
                    with open(arquivo_local, "wb") as f:
                        f.write(conteudo)
                    cache_index[chave] = {
                        "url": url,
                        "arquivo": arquivo_local,
                        "bytes": len(conteudo),
                    }
                    bytes_novos += len(conteudo)
                else:
                    continue
            except Exception:
                continue

        externas.append({"link": url})

    if externas:
        return {"imagens": {"externas": externas}}, bytes_novos
    if isinstance(existentes_midia, dict) and existentes_midia:
        return existentes_midia, 0
    return None, 0


def montar_payload_bling(prod, cache_index, existente=None):
    existente = existente or {}
    trib_atual = dict(existente.get("tributacao") or {})
    trib_atual["ncm"] = NCM_PADRAO
    trib_atual["origem"] = ORIGEM_PADRAO

    qtd = prod.get("quantidade_kit") or prod.get("quantidade") or 1
    nome = formatar_titulo_com_quantidade(prod.get("nome") or existente.get("nome"), qtd)
    codigo = normalizar_sku(prod.get("sku") or prod.get("codigo") or existente.get("codigo"))
    estoque_reval = int(float(prod.get("estoque") or 0))
    pausado_estoque = estoque_reval <= ESTOQUE_PAUSA_LIMITE

    payload = {
        "nome": nome,
        "codigo": codigo,
        "preco": calcular_preco(prod.get("custo"), prod.get("preco")),
        "tipo": existente.get("tipo", "P"),
        "situacao": "I" if pausado_estoque else "A",
        "formato": existente.get("formato", "S"),
        "unidade": prod.get("unidade") or existente.get("unidade") or "UN",
        "pesoLiquido": float(prod.get("peso_liquido") or existente.get("pesoLiquido") or 0.3),
        "pesoBruto": float(prod.get("peso_bruto") or existente.get("pesoBruto") or 0.3),
        "gtin": str(prod.get("gtin") or existente.get("gtin") or ""),
        "marca": str(prod.get("marca") or existente.get("marca") or ""),
        "descricaoCurta": str(prod.get("descricao_curta") or existente.get("descricaoCurta") or ""),
        "dimensoes": existente.get("dimensoes") or {
            "largura": 15,
            "altura": 10,
            "profundidade": 20,
            "unidadeMedida": 1,
        },
        "tributacao": trib_atual,
    }

    categoria_id = (
        prod.get("categoria_id")
        or (existente.get("categoria") or {}).get("id")
    )
    if categoria_id:
        payload["categoria"] = {"id": categoria_id}

    urls_fotos = prod.get("imagens") or prod.get("fotos") or []
    midia, bytes_fotos = preparar_midia_com_cache(urls_fotos, cache_index, existente.get("midia"))
    if midia:
        payload["midia"] = midia

    return payload, (0 if pausado_estoque else estoque_reval), bytes_fotos


def buscar_mapa_bling(session):
    mapa = {}
    pagina = 1
    while True:
        r = req(session, "GET", f"{BLING_BASE}/produtos", params={"pagina": pagina, "limite": 100})
        if r.status_code != 200:
            break
        itens = (r.json() or {}).get("data") or []
        if not itens:
            break
        for item in itens:
            sku = normalizar_sku(item.get("codigo"))
            if sku:
                mapa[sku] = item
        pagina += 1
    return mapa


def atualizar_estoque_bling(session, produto_id, saldo):
    deposito_id = os.environ.get("BLING_DEPOSITO_ID", "").strip()
    body = {
        "produto": {"id": produto_id},
        "operacao": "B",
        "quantidade": max(int(saldo), 0),
        "observacoes": "Sincronizacao Reval -> Bling",
    }
    if deposito_id:
        body["deposito"] = {"id": int(deposito_id)}
    r = req(session, "POST", f"{BLING_BASE}/estoques", json=body)
    return r.status_code in (200, 201, 204)


def rodar():
    token = get_token()
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })

    verificados_ncm = set(carregar_json(ESTADO_NCM_FILE, []))
    cache_fotos = carregar_json(CACHE_FOTOS_INDEX, {})
    estado_storage = carregar_json(STORAGE_STATE_FILE, {"bytes_acumulados": 0})
    produtos_reval = carregar_reval() or []
    mapa_bling = buscar_mapa_bling(session)

    storage_mb = obter_armazenamento_mb(session, estado_storage)
    bloqueio_novos_storage = storage_mb >= LIMITE_ARMAZENAMENTO_MB
    if bloqueio_novos_storage:
        print(
            f"AVISO: Armazenamento em {storage_mb:.2f} MB (>= {LIMITE_ARMAZENAMENTO_MB:.2f} MB). Novos cadastros pausados; apenas estoque/atualizacao.",
            flush=True,
        )

    novos_criados = 0
    ignorados_teto_storage = 0
    atualizados = 0
    estoques_atualizados = 0
    pausados = 0
    erros = 0

    for prod in produtos_reval:
        sku = normalizar_sku(prod.get("sku") or prod.get("codigo"))
        if not sku:
            continue

        item_bling = mapa_bling.get(sku)

        if not item_bling:
            if bloqueio_novos_storage:
                ignorados_teto_storage += 1
                continue
            if novos_criados >= LIMITE_NOVOS_POR_RODADA:
                continue

            payload, saldo_alvo, bytes_fotos = montar_payload_bling(prod, cache_fotos, None)
            bytes_payload = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            delta_bytes = bytes_payload + bytes_fotos

            if ((estado_storage.get("bytes_acumulados", 0) + delta_bytes) / (1024 * 1024)) >= LIMITE_ARMAZENAMENTO_MB:
                bloqueio_novos_storage = True
                ignorados_teto_storage += 1
                print(
                    f"Teto de {LIMITE_ARMAZENAMENTO_MB:.2f} MB atingido antes de cadastrar {sku}. Passando a modo somente estoque.",
                    flush=True,
                )
                continue

            r = req(session, "POST", f"{BLING_BASE}/produtos", json=payload)
            time.sleep(0.3)
            if r.status_code in (200, 201):
                novo_id = ((r.json() or {}).get("data") or {}).get("id")
                if novo_id:
                    verificados_ncm.add(novo_id)
                    if atualizar_estoque_bling(session, novo_id, saldo_alvo):
                        estoques_atualizados += 1
                estado_storage["bytes_acumulados"] = int(estado_storage.get("bytes_acumulados", 0)) + delta_bytes
                novos_criados += 1
                if saldo_alvo == 0:
                    pausados += 1
            else:
                erros += 1
                print(f"Erro POST {sku}: {r.status_code} {r.text[:180]}", flush=True)
            continue

        prod_id = item_bling.get("id")
        det = req(session, "GET", f"{BLING_BASE}/produtos/{prod_id}")
        time.sleep(0.2)
        if det.status_code != 200:
            erros += 1
            continue

        data = (det.json() or {}).get("data") or {}
        ncm_atual = str(((data.get("tributacao") or {}).get("ncm")) or "").replace(".", "").strip()
        estoque_reval = int(float(prod.get("estoque") or 0))
        precisa_ncm = (ncm_atual != NCM_PADRAO.replace(".", "")) and (prod_id not in verificados_ncm)
        precisa_pausa = estoque_reval <= ESTOQUE_PAUSA_LIMITE

        payload, saldo_alvo, _ = montar_payload_bling(prod, cache_fotos, data)
        if not bloqueio_novos_storage and (
            precisa_ncm or precisa_pausa or payload.get("nome") != data.get("nome") or payload.get("preco") != data.get("preco")
        ):
            put_r = req(session, "PUT", f"{BLING_BASE}/produtos/{prod_id}", json=payload)
            time.sleep(0.3)
            if put_r.status_code in (200, 201, 204):
                verificados_ncm.add(prod_id)
                atualizados += 1
            else:
                erros += 1
                print(f"Erro PUT {sku} ({prod_id}): {put_r.status_code} {put_r.text[:180]}", flush=True)

        saldo_final = 0 if precisa_pausa else saldo_alvo
        if atualizar_estoque_bling(session, prod_id, saldo_final):
            estoques_atualizados += 1
        if precisa_pausa:
            pausados += 1
        else:
            verificados_ncm.add(prod_id)

    storage_final_mb = obter_armazenamento_mb(session, estado_storage)
    estado_storage["estimado_mb"] = round(storage_final_mb, 3)

    salvar_json(ESTADO_NCM_FILE, sorted(verificados_ncm))
    salvar_json(CACHE_FOTOS_INDEX, cache_fotos)
    salvar_json(STORAGE_STATE_FILE, estado_storage)
    print(
        f"Resumo | Novos: {novos_criados} | Ignorados(55MB): {ignorados_teto_storage} | Atualizados: {atualizados} | Estoques: {estoques_atualizados} | Pausados: {pausados} | Storage: {storage_final_mb:.2f}MB | Fotos: {len(cache_fotos)} | Erros: {erros}",
        flush=True,
    )


if __name__ == "__main__":
    rodar()
