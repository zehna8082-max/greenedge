import asyncio
import io
import json
import os
import re
import time
import unicodedata
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from telethon import TelegramClient, events
from telethon.sessions import StringSession

TOKENS = {}
EVENTS = []
IDS_PROCESSADOS: set[int] = set()
INICIALIZADO_EM: float = 0.0

BASE_DIR = Path(__file__).resolve().parent
ESTOQUE_ENV = os.getenv("ESTOQUE_FILE_PATH", "estoque_data.json").strip()
ESTOQUE_FILE = Path(ESTOQUE_ENV) if os.path.isabs(ESTOQUE_ENV) else (BASE_DIR / ESTOQUE_ENV)
ESTOQUE_LOCK = asyncio.Lock()

ML_TOKEN_ENV = os.getenv("ML_TOKEN_FILE_PATH", "ml_tokens.json").strip()
ML_TOKEN_FILE = Path(ML_TOKEN_ENV) if os.path.isabs(ML_TOKEN_ENV) else (BASE_DIR / ML_TOKEN_ENV)
ML_TOKEN_JSON_ENV = os.getenv("ML_TOKEN_JSON", "").strip()
ML_TOKEN_LOCK = asyncio.Lock()

CATALOGO_ML_LOCK = asyncio.Lock()
CATALOGO_ML_CACHE: dict = {
    "user_id": None,
    "atualizado_em": 0.0,
    "ttl_segundos": 900,
    "itens": [],
    "por_id": {},
}

RENDER_API_KEY = os.getenv("RENDER_API_KEY", "").strip()
RENDER_SERVICE_ID = os.getenv("RENDER_SERVICE_ID", "").strip()
_ULTIMO_SYNC_RENDER_ENV = 0.0

ML_CLIENT_ID = os.getenv("ML_CLIENT_ID", "3375103947625277").strip()
ML_CLIENT_SECRET = os.getenv("ML_CLIENT_SECRET", "").strip()
ML_REDIRECT_URI = os.getenv("ML_REDIRECT_URI", "").strip()

CONFIG_FILTRO = {
    "preco_min": 50.0,
    "preco_max": 500.0,
}

BLACKLIST_TERMOS: set[str] = {
    "ar condicionado", "ar-condicionado", "split inverter", "creme", "cremes",
    "hidratante", "hidratantes", "loção", "locao", "sérum", "serum",
    "protetor solar", "filtro solar", "perfume", "colônia", "colonia",
    "desodorante", "sabonete", "shampoo", "condicionador", "máscara capilar",
    "mascara capilar", "óleo capilar", "oleo capilar", "maquiagem", "batom",
    "base líquida", "base liquida", "rímel", "rimel", "máscara de cílios",
    "mascara de cilios", "blush", "corretivo", "pó compacto", "po compacto",
    "esmalte", "tintura", "chapinha", "prancha alisadora", "escova secadora",
    "secador de cabelo", "cosmético", "cosmetico", "cosméticos", "cosmeticos",
    "skincare",
}

TUNNEL_URL = os.getenv(
    "PUBLIC_BASE_URL",
    "https://greenedge-1.onrender.com",
).rstrip("/")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
TELEGRAM_NOTIFY_CHAT_ID = os.getenv("TELEGRAM_NOTIFY_CHAT_ID", "").strip()
OFFERS_FEED_URL = os.getenv("OFFERS_FEED_URL", "").strip()

TG_API_ID_RAW = os.getenv("TG_API_ID", "").strip()
TG_API_HASH = os.getenv("TG_API_HASH", "").strip()
TG_SESSION_STRING = os.getenv("TG_SESSION_STRING", "").strip()
TG_CANAL_ALVO = os.getenv("TG_CANAL_ALVO", "").strip()

CATEGORIAS_ML = {
    "Televisores": {"classico_pct": 11.5, "frete_padrao_calc": 25.00},
    "Celulares e Telefones": {"classico_pct": 11.5, "frete_padrao_calc": 17.50},
    "Informática": {"classico_pct": 11.5, "frete_padrao_calc": 19.00},
    "Eletrônicos, Áudio e Vídeo": {"classico_pct": 12.0, "frete_padrao_calc": 18.50},
    "Games": {"classico_pct": 12.0, "frete_padrao_calc": 18.00},
    "Eletrodomésticos": {"classico_pct": 12.0, "frete_padrao_calc": 21.00},
    "Casa, Móveis e Decoração": {"classico_pct": 12.0, "frete_padrao_calc": 19.00},
    "Ferramentas": {"classico_pct": 12.0, "frete_padrao_calc": 22.50},
    "Esportes e Fitness": {"classico_pct": 12.5, "frete_padrao_calc": 19.50},
    "Beleza e Cuidado Pessoal": {"classico_pct": 13.0, "frete_padrao_calc": 17.50},
    "A confirmar": {"classico_pct": 12.0, "frete_padrao_calc": 20.00},
}

PALAVRAS_CATEGORIA_ML = {
    "Televisores": ["smart tv", "televisor", "televisão", "tv led", "tv qled", "tv oled", "tv 4k", "tv"],
    "Eletrônicos, Áudio e Vídeo": [
        "tv stick", "fire tv", "chromecast", "fone", "headphone", "earbuds",
        "caixa de som", "soundbar", "jbl", "projetor", "câmera", "camera",
        "alexa", "echo dot",
    ],
    "Celulares e Telefones": [
        "smartphone", "celular", "iphone", "galaxy", "redmi", "poco",
        "motorola", "carregador", "power bank", "smartwatch", "relógio inteligente",
    ],
    "Informática": [
        "notebook", "monitor", "teclado", "mouse", "headset", "ssd",
        "hd externo", "placa de vídeo", "rtx", "processador", "memória ram",
        "roteador", "impressora", "tablet", "ipad", "webcam",
    ],
    "Games": [
        "playstation", "ps5", "ps4", "xbox", "nintendo", "switch",
        "controle", "dualsense", "joystick", "console",
    ],
    "Eletrodomésticos": [
        "aspirador", "fritadeira", "air fryer", "airfryer", "liquidificador",
        "cafeteira", "batedeira", "sanduicheira", "torradeira", "mixer", "purificador",
        "chaleira elétrica", "ferro de passar", "passadeira", "extrator",
        "geladeira", "micro-ondas", "microondas", "lava e seca", "lavadora",
        "ventilador",
    ],
    "Casa, Móveis e Decoração": [
        "panela", "frigideira", "jogo de jantar", "faqueiro", "travesseiro",
        "lençol", "edredom", "toalha", "luminária", "cadeira", "mesa",
        "organizador", "mop", "lixeira", "garrafa térmica", "guarda-roupa", "colchão",
    ],
    "Ferramentas": [
        "furadeira", "parafusadeira", "esmerilhadeira", "serra", "trena",
        "martelete", "chave de impacto", "soprador", "multímetro", "multimetro",
        "jogo de ferramentas", "lixadeira", "nível a laser", "compressor",
    ],
    "Esportes e Fitness": [
        "bicicleta", "haltere", "esteira", "suplemento", "whey", "creatina",
        "garrafa esportiva", "tênis corrida", "mochila trilha", "barraca",
    ],
    "Beleza e Cuidado Pessoal": ["barbeador", "aparador", "massageador"],
}

MARCAS_COMUNS = {
    "mondial", "britania", "arno", "philco", "tramontina", "ventisol",
    "wap", "oster", "electrolux", "samsung", "lg", "xiaomi", "jbl", "sony",
}

PALAVRAS_GENERICAS = {
    "de", "da", "do", "das", "dos", "para", "com", "sem", "em", "e",
    "preto", "preta", "branco", "branca", "cinza", "prata", "azul", "vermelho",
    "inox", "110v", "127v", "220v", "bivolt", "volt", "volts", "original", "novo", "nova",
    "wi", "fi", "wifi", "externa", "externo", "interna", "interno",
    "2k", "4k", "3mp", "5mp", "1080p", "hd", "full", "led", "portatil", "portátil",
    "video", "vídeo", "android", "espelho", "smartphone", "casa", "cinema",
    "rotacao", "rotação", "360", "visao", "visão", "noturna", "colorida",
    "deteccao", "detecção", "pessoas", "rastreamento", "movimento", "ip65",
    "audio", "áudio", "bidirecional", "alexa", "microsd", "ate", "até", "gb", "tb",
    "garantia", "nf", "nota", "fiscal", "kit", "pacote",
}

LOCAIS_VALIDOS = ("canoas", "mgo", "canoas2")

OFERTAS_EXEMPLO = [
    {"titulo": "Aspirador Vertical Portátil", "categoria": "Eletrodomésticos", "preco": 219.90, "custo": 129.00},
    {"titulo": "TV Stick Full HD", "categoria": "Eletrônicos, Áudio e Vídeo", "preco": 249.00, "custo": 145.00},
    {"titulo": "Esmerilhadeira Compacta", "categoria": "Ferramentas", "preco": 349.00, "custo": 210.00},
]


def _teclado_fixo_estoque() -> dict:
    return {
        "keyboard": [
            [
                {"text": "📦 Canoas", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=canoas"}},
                {"text": "📦 Canoas2", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=canoas2"}},
                {"text": "📦 MGO", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=mgo"}},
            ],
            [
                {"text": "📦 Abrir Painel Estoque", "web_app": {"url": f"{TUNNEL_URL}/estoque"}},
            ],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def _salvar_ml_tokens_sync(dados: dict):
    ML_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    ML_TOKEN_FILE.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


async def _persistir_ml_tokens_render_env(registro: dict):
    global _ULTIMO_SYNC_RENDER_ENV
    if not RENDER_API_KEY or not RENDER_SERVICE_ID:
        return
    agora = time.time()
    if agora - _ULTIMO_SYNC_RENDER_ENV < 300:
        return
    _ULTIMO_SYNC_RENDER_ENV = agora
    valor = json.dumps(registro, ensure_ascii=False, separators=(",", ":"))
    url = f"https://api.render.com/v1/services/{RENDER_SERVICE_ID}/env-vars/ML_TOKEN_JSON"
    headers = {
        "Authorization": f"Bearer {RENDER_API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.put(url, headers=headers, json={"value": valor})
            if resp.status_code not in (200, 201):
                await client.post(
                    f"https://api.render.com/v1/services/{RENDER_SERVICE_ID}/env-vars",
                    headers=headers,
                    json=[{"key": "ML_TOKEN_JSON", "value": valor}],
                )
    except Exception:
        pass


def _carregar_ml_tokens_sync() -> dict:
    if ML_TOKEN_FILE.exists():
        try:
            raw = json.loads(ML_TOKEN_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("access_token"):
                return raw
        except Exception:
            pass
    if ML_TOKEN_JSON_ENV:
        try:
            raw_env = json.loads(ML_TOKEN_JSON_ENV)
            if isinstance(raw_env, dict) and raw_env.get("access_token"):
                return raw_env
        except Exception:
            pass
    return {}


async def _trocar_code_por_token_ml(code: str, redirect_uri: str | None = None) -> dict:
    uri = (redirect_uri or ML_REDIRECT_URI or f"{TUNNEL_URL}/callback").strip()
    if not ML_CLIENT_ID or not ML_CLIENT_SECRET:
        return {"ok": False, "error": "ML_CLIENT_ID ou ML_CLIENT_SECRET não configurados."}

    payload = {
        "grant_type": "authorization_code",
        "client_id": ML_CLIENT_ID,
        "client_secret": ML_CLIENT_SECRET,
        "code": code,
        "redirect_uri": uri,
    }
    headers = {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}

    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post("https://api.mercadolibre.com/oauth/token", data=payload, headers=headers)
        data = resp.json()

    if resp.status_code != 200 or "access_token" not in data:
        return {"ok": False, "status_code": resp.status_code, "error": data}

    registro = {
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token"),
        "token_type": data.get("token_type"),
        "scope": data.get("scope"),
        "user_id": data.get("user_id"),
        "expires_in": data.get("expires_in"),
        "atualizado_em": int(time.time()),
        "expira_em": int(time.time()) + int(data.get("expires_in", 21600)),
    }
    async with ML_TOKEN_LOCK:
        _salvar_ml_tokens_sync(registro)
        TOKENS["ml"] = registro

    await _persistir_ml_tokens_render_env(registro)
    return {"ok": True, "tokens": registro}


async def _renovar_token_ml() -> dict:
    async with ML_TOKEN_LOCK:
        atual = TOKENS.get("ml") or _carregar_ml_tokens_sync()
    refresh_token = atual.get("refresh_token")
    if not refresh_token or not ML_CLIENT_ID or not ML_CLIENT_SECRET:
        return {"ok": False, "error": "Sem refresh_token ou credenciais ML configuradas."}

    payload = {
        "grant_type": "refresh_token",
        "client_id": ML_CLIENT_ID,
        "client_secret": ML_CLIENT_SECRET,
        "refresh_token": refresh_token,
    }
    headers = {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}

    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post("https://api.mercadolibre.com/oauth/token", data=payload, headers=headers)
        data = resp.json()

    if resp.status_code != 200 or "access_token" not in data:
        return {"ok": False, "status_code": resp.status_code, "error": data}

    registro = {
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token") or refresh_token,
        "token_type": data.get("token_type"),
        "scope": data.get("scope"),
        "user_id": data.get("user_id") or atual.get("user_id"),
        "expires_in": data.get("expires_in"),
        "atualizado_em": int(time.time()),
        "expira_em": int(time.time()) + int(data.get("expires_in", 21600)),
    }
    async with ML_TOKEN_LOCK:
        _salvar_ml_tokens_sync(registro)
        TOKENS["ml"] = registro

    await _persistir_ml_tokens_render_env(registro)
    return {"ok": True, "tokens": registro}


async def _obter_access_token_ml() -> str | None:
    async with ML_TOKEN_LOCK:
        ml = TOKENS.get("ml") or _carregar_ml_tokens_sync()
        if ml:
            TOKENS["ml"] = ml

    token = ml.get("access_token")
    expira_em = int(ml.get("expira_em") or 0)
    if not token:
        return None

    if expira_em and time.time() >= (expira_em - 300):
        renovado = await _renovar_token_ml()
        if renovado.get("ok"):
            return renovado["tokens"].get("access_token")

    return token


async def _ml_get_json(url: str, params: dict | None = None) -> tuple[int, dict | list]:
    token = await _obter_access_token_ml()
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(url, headers=headers, params=params)
        if resp.status_code == 401 and token:
            renovado = await _renovar_token_ml()
            if renovado.get("ok"):
                novo_token = renovado["tokens"].get("access_token")
                resp = await client.get(
                    url,
                    headers={"Authorization": f"Bearer {novo_token}", "Accept": "application/json"},
                    params=params,
                )
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text}
        return resp.status_code, body


def _normalizar_url_imagem(url: str | None) -> str | None:
    if not url or not isinstance(url, str):
        return None
    limpa = url.strip().replace("&", "&").replace("\\u0026", "&")
    if limpa.startswith("//"):
        limpa = "https:" + limpa
    elif limpa.startswith("http://"):
        limpa = "https://" + limpa[7:]
    if not limpa.startswith("https://"):
        return None
    baixo = limpa.lower()
    if any(
        x in baixo
        for x in (
            "doubleclick", "googlesyndication", "pixel", "tracking", "sprite",
            "logo", "favicon", "avatar", "icon", "banner",
            "w=16", "w=24", "w=32", "w=48", "64x64", "32x32", "16x16",
        )
    ):
        return None
    return limpa


def _normalizar_mlb_id(valor: str | None) -> str | None:
    if not valor or not isinstance(valor, str):
        return None
    m = re.search(r"(MLB\d{5,})", valor.strip().upper())
    return m.group(1) if m else None


def _extrair_foto_item_ml(item_data: dict) -> str | None:
    pics = item_data.get("pictures")
    if isinstance(pics, list):
        for p in pics:
            if isinstance(p, dict):
                u = _normalizar_url_imagem(p.get("secure_url") or p.get("url"))
                if u:
                    return u
    return _normalizar_url_imagem(item_data.get("thumbnail"))


def _remover_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _primeiras_5_palavras_uteis(texto: str, sem_marcas: bool = False) -> list[str]:
    baixo = _remover_acentos((texto or "").lower())
    baixo = baixo.replace("air fryer", "airfryer").replace("air-fryer", "airfryer")
    limpo = re.sub(r"[^\w\s-]", " ", baixo)
    tokens: list[str] = []
    for p in limpo.split():
        p_clean = p.strip("-")
        if len(p_clean) < 2:
            continue
        if p_clean in PALAVRAS_GENERICAS:
            continue
        if sem_marcas and p_clean in MARCAS_COMUNS:
            continue
        tokens.append(p_clean)
        if len(tokens) >= 5:
            break
    return tokens


async def _obter_user_id_ml() -> str | None:
    async with ML_TOKEN_LOCK:
        ml = TOKENS.get("ml") or _carregar_ml_tokens_sync()
    uid = ml.get("user_id")
    if uid:
        return str(uid)
    st, me = await _ml_get_json("https://api.mercadolibre.com/users/me")
    if st == 200 and isinstance(me, dict) and me.get("id"):
        uid_str = str(me["id"])
        async with ML_TOKEN_LOCK:
            ml["user_id"] = uid_str
            TOKENS["ml"] = ml
            _salvar_ml_tokens_sync(ml)
        return uid_str
    return None


async def _carregar_catalogo_ativo_ml(forcar_atualizar: bool = False) -> list[dict]:
    user_id = await _obter_user_id_ml()
    if not user_id:
        return []

    async with CATALOGO_ML_LOCK:
        agora = time.time()
        if (
            not forcar_atualizar
            and CATALOGO_ML_CACHE.get("user_id") == user_id
            and CATALOGO_ML_CACHE.get("itens")
            and (agora - float(CATALOGO_ML_CACHE.get("atualizado_em") or 0.0)) < float(CATALOGO_ML_CACHE.get("ttl_segundos") or 900)
        ):
            return list(CATALOGO_ML_CACHE["itens"])

    todos_ids: list[str] = []
    offset = 0
    limit = 50
    max_paginas = 10

    for _ in range(max_paginas):
        st_ids, ids_data = await _ml_get_json(
            f"https://api.mercadolibre.com/users/{user_id}/items/search",
            params={"status": "active", "limit": limit, "offset": offset},
        )
        if st_ids != 200 or not isinstance(ids_data, dict):
            break
        resultados = ids_data.get("results") or []
        if not isinstance(resultados, list) or not resultados:
            break
        for x in resultados:
            if x and str(x) not in todos_ids:
                todos_ids.append(str(x))
        paging = ids_data.get("paging") or {}
        total = int(paging.get("total") or 0)
        offset += limit
        if offset >= total or len(resultados) < limit:
            break
        await asyncio.sleep(0.25)

    anuncios: list[dict] = []
    por_id: dict[str, dict] = {}
    tamanho_lote = 20

    for i in range(0, len(todos_ids), tamanho_lote):
        lote = todos_ids[i : i + tamanho_lote]
        st_multi, multi_data = await _ml_get_json(
            "https://api.mercadolibre.com/items",
            params={"ids": ",".join(lote)},
        )
        if st_multi == 200 and isinstance(multi_data, list):
            for entrada in multi_data:
                if not isinstance(entrada, dict):
                    continue
                if int(entrada.get("code") or 200) != 200:
                    continue
                body = entrada.get("body")
                if isinstance(body, dict) and body.get("id"):
                    anuncios.append(body)
                    por_id[str(body["id"])] = body
        else:
            for item_id in lote:
                st_item, item_data = await _ml_get_json(f"https://api.mercadolibre.com/items/{item_id}")
                if st_item == 200 and isinstance(item_data, dict):
                    anuncios.append(item_data)
                    por_id[str(item_data["id"])] = item_data
                await asyncio.sleep(0.15)
        await asyncio.sleep(0.25)

    async with CATALOGO_ML_LOCK:
        CATALOGO_ML_CACHE["user_id"] = user_id
        CATALOGO_ML_CACHE["atualizado_em"] = time.time()
        CATALOGO_ML_CACHE["itens"] = anuncios
        CATALOGO_ML_CACHE["por_id"] = por_id

    return anuncios


async def _obter_item_ml_por_id(mlb_id: str) -> dict | None:
    mlb_limpo = _normalizar_mlb_id(mlb_id)
    if not mlb_limpo:
        return None
    async with CATALOGO_ML_LOCK:
        cached = CATALOGO_ML_CACHE.get("por_id", {}).get(mlb_limpo)
        if isinstance(cached, dict):
            return cached
    st_item, item_data = await _ml_get_json(f"https://api.mercadolibre.com/items/{mlb_limpo}")
    if st_item == 200 and isinstance(item_data, dict):
        async with CATALOGO_ML_LOCK:
            CATALOGO_ML_CACHE.setdefault("por_id", {})[mlb_limpo] = item_data
        return item_data
    return None


async def _buscar_imagem_buscadores_alternativos(nome_produto: str) -> str | None:
    tokens5 = _primeiras_5_palavras_uteis(nome_produto, sem_marcas=False)
    q_txt = " ".join(tokens5) if tokens5 else nome_produto.strip()
    q = urllib.parse.quote_plus(q_txt)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        try:
            r_bing = await client.get(f"https://www.bing.com/images/search?q={q}&form=HDRSC3", headers=headers)
            if r_bing.status_code == 200 and r_bing.text:
                for m in re.finditer(r'"murl":"(https?://[^"]+)"', r_bing.text):
                    u = _normalizar_url_imagem(m.group(1).replace("\\/", "/"))
                    if u and not u.lower().endswith(".svg"):
                        return u
        except Exception:
            pass
    return None


def _pontuar_anuncio_catalogo(nome_produto: str, anuncio: dict) -> tuple[float, int]:
    titulo = str(anuncio.get("title") or "")
    tokens_alvo = _primeiras_5_palavras_uteis(nome_produto, sem_marcas=True)
    tokens_anuncio = _primeiras_5_palavras_uteis(titulo, sem_marcas=True)
    set_alvo = set(tokens_alvo)
    set_anuncio = set(tokens_anuncio)

    if not set_alvo or not set_anuncio:
        return (0.0, 0)

    inter = len(set_alvo & set_anuncio)
    # Exige no mínimo 3 das 5 palavras úteis em comum (ou 2 se a 1ª palavra bater)
    primeira_bate = bool(tokens_alvo and tokens_alvo[0] in set_anuncio)
    if inter < 3 and not (inter >= 2 and primeira_bate):
        return (0.0, inter)

    score = float(inter) * 3.0 + (2.0 if primeira_bate else 0.0)
    return (round(score, 4), inter)


async def _buscar_dados_ml_produto(
    nome_produto: str,
    preco_compra: float = 0.0,
    ml_item_id: str | None = None,
    forcar_catalogo: bool = False,
    permitir_fallback_web: bool = False,
) -> dict:
    cat = _detectar_categoria(nome_produto)
    regra = _regra_por_categoria(cat)

    mlb_limpo = _normalizar_mlb_id(ml_item_id)
    if mlb_limpo:
        item_data = await _obter_item_ml_por_id(mlb_limpo)
        if isinstance(item_data, dict):
            imagem_url = _extrair_foto_item_ml(item_data)
            preco_anuncio = item_data.get("price")
            try:
                preco_val = round(float(preco_anuncio), 2) if preco_anuncio is not None else None
            except (TypeError, ValueError):
                preco_val = None
            ganho_estimado = None
            if preco_val is not None:
                ganho_estimado = round(
                    preco_val - (preco_val * (regra["classico_pct"] / 100.0)) - regra["frete_padrao_calc"] - float(preco_compra or 0.0),
                    2,
                )
            return {
                "ok": True,
                "origem": "vinculo_mlb",
                "item_id": mlb_limpo,
                "titulo_ml": item_data.get("title") or nome_produto,
                "imagem_ml": imagem_url,
                "preco_medio_ml": preco_val,
                "ganho_estimado_venda": ganho_estimado,
                "categoria_detectada": cat,
            }

    catalogo = await _carregar_catalogo_ativo_ml(forcar_atualizar=forcar_catalogo)
    melhor_item: dict | None = None
    melhor_score = 0.0
    melhor_inter = 0

    for anuncio in catalogo:
        score, inter = _pontuar_anuncio_catalogo(nome_produto, anuncio)
        if score >= 8.0 and (score > melhor_score or (score == melhor_score and inter > melhor_inter)):
            melhor_score = score
            melhor_inter = inter
            melhor_item = anuncio

    if melhor_item:
        imagem_url = _extrair_foto_item_ml(melhor_item)
        preco_anuncio = melhor_item.get("price")
        try:
            preco_val = round(float(preco_anuncio), 2) if preco_anuncio is not None else None
        except (TypeError, ValueError):
            preco_val = None
        ganho_estimado = None
        if preco_val is not None:
            ganho_estimado = round(
                preco_val - (preco_val * (regra["classico_pct"] / 100.0)) - regra["frete_padrao_calc"] - float(preco_compra or 0.0),
                2,
            )
        return {
            "ok": True,
            "origem": "catalogo_ativo",
            "score": melhor_score,
            "item_id": melhor_item.get("id"),
            "titulo_ml": melhor_item.get("title") or nome_produto,
            "imagem_ml": imagem_url,
            "preco_medio_ml": preco_val,
            "ganho_estimado_venda": ganho_estimado,
            "categoria_detectada": cat,
        }

    if permitir_fallback_web:
        imagem_web = await _buscar_imagem_buscadores_alternativos(nome_produto)
        if imagem_web:
            return {
                "ok": True,
                "origem": "web",
                "item_id": None,
                "titulo_ml": nome_produto,
                "imagem_ml": imagem_web,
                "preco_medio_ml": None,
                "ganho_estimado_venda": None,
                "categoria_detectada": cat,
            }

    return {
        "ok": True,
        "origem": "sem_match",
        "item_id": None,
        "titulo_ml": nome_produto,
        "imagem_ml": None,
        "preco_medio_ml": None,
        "ganho_estimado_venda": None,
        "categoria_detectada": cat,
    }


def _normalizar_divisao(valor: str | None, nome_item: str = "") -> str:
    bruto = (valor or "").strip().lower()
    if bruto in ("tech", "tecnologia"):
        return "tech"
    if "ventilador" in (nome_item or "").lower() or bruto in ("ventilador", "ventiladores"):
        return "ventiladores"
    if bruto in ("etc", "sem categoria", "sem_categoria", "outros"):
        return "sem categoria"
    if bruto in ("cozinha", "ferramentas", "geral"):
        return bruto
    if bruto:
        return bruto
    return "sem categoria"


def _recalcular_valores_venda(item: dict) -> dict:
    compra = round(float(item.get("preco_compra") or 0.0), 2)
    venda_raw = item.get("preco_venda")
    taxa_raw = item.get("taxa")

    if venda_raw is None or venda_raw == "":
        item["preco_venda"] = None
        item["taxa"] = round(float(taxa_raw), 2) if taxa_raw is not None and taxa_raw != "" else None
        item["preco_final"] = None
        item["lucro"] = None
    else:
        venda = round(float(venda_raw), 2)
        taxa = round(float(taxa_raw), 2) if taxa_raw is not None and taxa_raw != "" else 0.0
        item["preco_venda"] = venda
        item["taxa"] = taxa
        item["preco_final"] = round(venda - taxa, 2)
        item["lucro"] = round(venda - taxa - compra, 2)

    item["imagem_ml"] = _normalizar_url_imagem(item.get("imagem_ml"))
    item["ml_item_id"] = _normalizar_mlb_id(item.get("ml_item_id"))

    media_ml_raw = item.get("preco_medio_ml")
    if media_ml_raw is not None and media_ml_raw != "":
        media_ml = round(float(media_ml_raw), 2)
        item["preco_medio_ml"] = media_ml
        if item.get("ganho_estimado_venda") is None:
            cat = _detectar_categoria(str(item.get("nome") or ""))
            regra = _regra_por_categoria(cat)
            comissao = media_ml * (regra["classico_pct"] / 100.0)
            frete = regra["frete_padrao_calc"]
            item["ganho_estimado_venda"] = round(media_ml - comissao - frete - compra, 2)
    else:
        item["preco_medio_ml"] = None

    return item


class CalculoLucroRequest(BaseModel):
    preco_venda: float
    custo_produto: float
    categoria: str = "A confirmar"
    taxa_ml_percentual: float | None = None
    frete_vendedor: float | None = None
    outros_custos: float = 0.0


class AnaliseTextoOfertaRequest(BaseModel):
    texto: str
    custo_estimado: float | None = None
    outros_custos: float = 0.0


class CriarItemEstoqueRequest(BaseModel):
    local: str
    nome: str
    quantidade: int = 1
    preco_compra: float
    divisao: str = "sem categoria"
    ml_item_id: str | None = None


class BaixaVendaEstoqueRequest(BaseModel):
    local: str
    item_id: str | None = None
    nome: str | None = None
    unidades: int = 1
    preco_venda: float | None = None
    taxa: float | None = None


class ReporEstoqueRequest(BaseModel):
    local: str
    item_id: str
    unidades: int = 1


class AtualizarVendaItemRequest(BaseModel):
    local: str
    item_id: str
    preco_venda: float | None = None
    taxa: float | None = None


class AtualizarItemEstoqueRequest(BaseModel):
    local: str
    item_id: str
    quantidade: int | None = None
    preco_compra: float | None = None
    preco_medio_ml: float | None = None
    ganho_estimado_venda: float | None = None
    imagem_ml: str | None = None
    ml_item_id: str | None = None


class SincronizarMlItemRequest(BaseModel):
    local: str
    item_id: str
    forcar_catalogo: bool = False


class SincronizarMlLocalRequest(BaseModel):
    local: str
    destino_match: str = "canoas2"
    apenas_novos_ou_sem_dados: bool = True
    forcar_catalogo: bool = True


def _salvar_estoque_sync(dados: dict):
    ESTOQUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    ESTOQUE_FILE.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalizar_dados_estoque(raw: dict) -> dict:
    resultado = {}
    for loc in LOCAIS_VALIDOS:
        lista = raw.get(loc) if isinstance(raw.get(loc), list) else []
        for idx, item in enumerate(lista):
            nome = str(item.get("nome") or "")
            div = _normalizar_divisao(item.get("divisao") or item.get("bloco_planilha"), nome)
            item["divisao"] = div
            item["bloco_planilha"] = div
            if not item.get("criado_em"):
                item["criado_em"] = idx + 1
            _recalcular_valores_venda(item)
        resultado[loc] = lista
    return resultado


def _carregar_estoque_sync() -> dict:
    padrao = {"canoas": [], "canoas2": [], "mgo": []}
    if not ESTOQUE_FILE.exists():
        _salvar_estoque_sync(padrao)
        return padrao
    try:
        raw = json.loads(ESTOQUE_FILE.read_text(encoding="utf-8"))
        return _normalizar_dados_estoque(raw if isinstance(raw, dict) else {})
    except Exception as e:
        print(f"[ESTOQUE] Erro ao ler {ESTOQUE_FILE}: {e}", flush=True)
        return padrao


async def _baixar_estoque_por_venda(
    local: str,
    item_id: str | None = None,
    nome: str | None = None,
    unidades: int = 1,
    preco_venda: float | None = None,
    taxa: float | None = None,
) -> dict:
    local_limpo = (local or "").strip().lower()
    if local_limpo not in LOCAIS_VALIDOS:
        return {"ok": False, "erro": "Local inválido."}

    qtd_baixa = max(1, int(unidades))
    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        lista = dados[local_limpo]
        alvo = None
        for idx, item in enumerate(lista):
            if item_id and item.get("id") == item_id:
                alvo = idx
                break
            if nome and str(item.get("nome", "")).strip().lower() == nome.strip().lower():
                alvo = idx
                break

        if alvo is None:
            return {"ok": False, "erro": "Produto não encontrado no estoque."}

        item = lista[alvo]
        atual = int(item.get("quantidade", 0))
        nova_qtd = max(0, atual - qtd_baixa)
        item["quantidade"] = nova_qtd

        if preco_venda is not None:
            item["preco_venda"] = round(float(preco_venda), 2)
        if taxa is not None:
            item["taxa"] = round(float(taxa), 2)
        if nova_qtd == 0:
            item["vendido_em"] = int(time.time() * 1000)

        _recalcular_valores_venda(item)
        _salvar_estoque_sync(dados)
        return {"ok": True, "item": item, "sem_estoque": nova_qtd == 0}


async def _repor_estoque_item(local: str, item_id: str, unidades: int = 1) -> dict:
    local_limpo = (local or "").strip().lower()
    if local_limpo not in LOCAIS_VALIDOS:
        return {"ok": False, "erro": "Local inválido."}

    qtd_add = max(1, int(unidades))
    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        for item in dados[local_limpo]:
            if item.get("id") == item_id:
                atual = int(item.get("quantidade", 0))
                item["quantidade"] = atual + qtd_add
                _recalcular_valores_venda(item)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item}
        return {"ok": False, "erro": "Produto não encontrado."}


async def _atualizar_venda_item(
    local: str,
    item_id: str,
    preco_venda: float | None = None,
    taxa: float | None = None,
) -> dict:
    local_limpo = (local or "").strip().lower()
    if local_limpo not in LOCAIS_VALIDOS:
        return {"ok": False, "erro": "Local inválido."}

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        for item in dados[local_limpo]:
            if item.get("id") == item_id:
                if preco_venda is not None:
                    item["preco_venda"] = round(float(preco_venda), 2)
                if taxa is not None:
                    item["taxa"] = round(float(taxa), 2)
                _recalcular_valores_venda(item)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item}
        return {"ok": False, "erro": "Produto não encontrado."}


async def _atualizar_item_estoque(dados_req: AtualizarItemEstoqueRequest) -> dict:
    local_limpo = (dados_req.local or "").strip().lower()
    if local_limpo not in LOCAIS_VALIDOS:
        return {"ok": False, "erro": "Local inválido."}

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        for item in dados[local_limpo]:
            if item.get("id") == dados_req.item_id:
                if dados_req.quantidade is not None:
                    nova_q = max(0, int(dados_req.quantidade))
                    item["quantidade"] = nova_q
                    if nova_q == 0:
                        item["vendido_em"] = int(time.time() * 1000)
                if dados_req.preco_compra is not None:
                    item["preco_compra"] = round(float(dados_req.preco_compra), 2)
                if dados_req.preco_medio_ml is not None:
                    item["preco_medio_ml"] = round(float(dados_req.preco_medio_ml), 2)
                    if dados_req.ganho_estimado_venda is None:
                        item["ganho_estimado_venda"] = None
                if dados_req.ganho_estimado_venda is not None:
                    item["ganho_estimado_venda"] = round(float(dados_req.ganho_estimado_venda), 2)
                if dados_req.imagem_ml is not None:
                    item["imagem_ml"] = _normalizar_url_imagem(dados_req.imagem_ml)
                if dados_req.ml_item_id is not None:
                    item["ml_item_id"] = _normalizar_mlb_id(dados_req.ml_item_id)
                _recalcular_valores_venda(item)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item}
        return {"ok": False, "erro": "Produto não encontrado."}


async def _sincronizar_item_ml(local: str, item_id: str, forcar_catalogo: bool = False) -> dict:
    local_limpo = (local or "").strip().lower()
    if local_limpo not in LOCAIS_VALIDOS:
        return {"ok": False, "error": "Local inválido."}

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        alvo = None
        for item in dados[local_limpo]:
            if item.get("id") == item_id:
                alvo = item
                break
        if alvo is None:
            return {"ok": False, "error": "Produto não encontrado."}
        nome_item = str(alvo.get("nome") or "")
        compra_item = float(alvo.get("preco_compra") or 0.0)
        mlb_vinculado = alvo.get("ml_item_id")

    consulta_ml = await _buscar_dados_ml_produto(
        nome_item,
        preco_compra=compra_item,
        ml_item_id=mlb_vinculado,
        forcar_catalogo=forcar_catalogo,
        permitir_fallback_web=False,
    )
    if not consulta_ml.get("ok"):
        return consulta_ml

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        for item in dados[local_limpo]:
            if item.get("id") == item_id:
                if consulta_ml.get("origem") in ("vinculo_mlb", "catalogo_ativo"):
                    item["ml_item_id"] = consulta_ml.get("item_id")
                    item["preco_medio_ml"] = consulta_ml.get("preco_medio_ml")
                    item["ganho_estimado_venda"] = consulta_ml.get("ganho_estimado_venda")
                    if consulta_ml.get("imagem_ml"):
                        item["imagem_ml"] = consulta_ml.get("imagem_ml")
                _recalcular_valores_venda(item)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item, "ml": consulta_ml}

    return {"ok": False, "error": "Produto não encontrado após busca."}


async def _sincronizar_local_ml(
    local: str,
    destino_match: str = "canoas2",
    apenas_novos_ou_sem_dados: bool = True,
    forcar_catalogo: bool = True,
) -> dict:
    local_limpo = (local or "").strip().lower()
    destino_limpo = (destino_match or "canoas2").strip().lower()
    if local_limpo not in LOCAIS_VALIDOS:
        return {"ok": False, "error": "Local inválido."}
    if destino_limpo not in LOCAIS_VALIDOS:
        destino_limpo = "canoas2"

    await _carregar_catalogo_ativo_ml(forcar_atualizar=forcar_catalogo)

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        candidatos = []
        ignorados = 0
        for item in dados[local_limpo]:
            if int(item.get("quantidade") or 0) <= 0:
                continue
            ja_tem_dados = bool(
                item.get("ml_item_id")
                or item.get("imagem_ml")
                or item.get("preco_medio_ml") is not None
            )
            if apenas_novos_ou_sem_dados and ja_tem_dados:
                ignorados += 1
                continue
            candidatos.append(dict(item))

    lote = candidatos[:25]
    enviados_destino = 0
    sem_match = 0
    ids_destino_existentes: set[str] = set()

    async with ESTOQUE_LOCK:
        dados_check = _carregar_estoque_sync()
        for it in dados_check[destino_limpo]:
            if it.get("ml_item_id"):
                ids_destino_existentes.add(str(it["ml_item_id"]))

    for item in lote:
        consulta = await _buscar_dados_ml_produto(
            str(item.get("nome") or ""),
            preco_compra=float(item.get("preco_compra") or 0.0),
            ml_item_id=item.get("ml_item_id"),
            forcar_catalogo=False,
            permitir_fallback_web=False,
        )
        if consulta.get("origem") not in ("vinculo_mlb", "catalogo_ativo"):
            sem_match += 1
            continue

        mlb_id = consulta.get("item_id")
        if destino_limpo == local_limpo:
            async with ESTOQUE_LOCK:
                dados = _carregar_estoque_sync()
                for alvo in dados[local_limpo]:
                    if alvo.get("id") == item.get("id"):
                        alvo["ml_item_id"] = mlb_id
                        alvo["preco_medio_ml"] = consulta.get("preco_medio_ml")
                        alvo["ganho_estimado_venda"] = consulta.get("ganho_estimado_venda")
                        if consulta.get("imagem_ml"):
                            alvo["imagem_ml"] = consulta.get("imagem_ml")
                        _recalcular_valores_venda(alvo)
                        break
                _salvar_estoque_sync(dados)
            enviados_destino += 1
        else:
            if mlb_id and mlb_id in ids_destino_existentes:
                continue
            copia = dict(item)
            copia["id"] = f"{destino_limpo}_{int(time.time() * 1000)}_{enviados_destino}"
            copia["ml_item_id"] = mlb_id
            copia["preco_medio_ml"] = consulta.get("preco_medio_ml")
            copia["ganho_estimado_venda"] = consulta.get("ganho_estimado_venda")
            copia["imagem_ml"] = consulta.get("imagem_ml")
            copia["criado_em"] = int(time.time() * 1000)
            _recalcular_valores_venda(copia)
            async with ESTOQUE_LOCK:
                dados = _carregar_estoque_sync()
                dados[destino_limpo].append(copia)
                _salvar_estoque_sync(dados)
            if mlb_id:
                ids_destino_existentes.add(mlb_id)
            enviados_destino += 1

    return {
        "ok": True,
        "destino": destino_limpo,
        "processados": len(lote),
        "enviados_destino": enviados_destino,
        "ignorados_ja_existentes": ignorados,
        "sem_match": sem_match,
    }


def _regra_por_categoria(categoria: str) -> dict:
    nome = (categoria or "").strip()
    if nome in CATEGORIAS_ML:
        return CATEGORIAS_ML[nome]
    if " > " in nome:
        ultima = nome.split(" > ")[-1].strip()
        if ultima in CATEGORIAS_ML:
            return CATEGORIAS_ML[ultima]
    for chave, dados in CATEGORIAS_ML.items():
        if nome.lower() in chave.lower():
            return dados
    return CATEGORIAS_ML["A confirmar"]


def _detectar_categoria(texto: str) -> str:
    baixo = texto.lower()
    if re.search(r"\b(tv stick|fire tv|chromecast)\b", baixo):
        return "Eletrônicos, Áudio e Vídeo"
    for categoria, palavras in PALAVRAS_CATEGORIA_ML.items():
        for palavra in palavras:
            if re.search(rf"\b{re.escape(palavra)}\b", baixo):
                return categoria
    return "A confirmar"


def _verificar_blacklist(texto: str) -> str | None:
    baixo = texto.lower()
    for termo in sorted(BLACKLIST_TERMOS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(termo)}\b", baixo):
            return termo
    return None


def _extrair_preco_brl(texto: str) -> float | None:
    match_check = re.search(
        r"✅[^\n\r0-9]*([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{1,2})|[0-9]+(?:[.,][0-9]{1,2})?)",
        texto,
    )
    if match_check:
        limpo = match_check.group(1).replace(".", "").replace(",", ".")
        try:
            return float(limpo)
        except ValueError:
            pass

    matches = re.findall(
        r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{1,2})|[0-9]+(?:[.,][0-9]{1,2})?)",
        texto,
        flags=re.IGNORECASE,
    )
    valores: list[float] = []
    for bruto in matches:
        limpo = bruto.replace(".", "").replace(",", ".")
        try:
            valores.append(float(limpo))
        except ValueError:
            continue
    return min(valores) if valores else None


def _calcular_lucro_dict(dados: CalculoLucroRequest) -> dict:
    regra = _regra_por_categoria(dados.categoria)
    taxa_pct = dados.taxa_ml_percentual if dados.taxa_ml_percentual is not None else regra["classico_pct"]
    frete_vendedor = dados.frete_vendedor if dados.frete_vendedor is not None else regra["frete_padrao_calc"]

    comissao_ml = dados.preco_venda * (taxa_pct / 100.0)
    lucro_liquido = (
        dados.preco_venda
        - dados.custo_produto
        - comissao_ml
        - frete_vendedor
        - dados.outros_custos
    )
    margem_percentual = (
        (lucro_liquido / dados.preco_venda * 100.0) if dados.preco_venda > 0 else 0.0
    )

    return {
        "categoria": dados.categoria,
        "preco_venda": round(dados.preco_venda, 2),
        "custo_produto": round(dados.custo_produto, 2),
        "taxa_ml_percentual": round(taxa_pct, 2),
        "comissao_ml": round(comissao_ml, 2),
        "frete_vendedor": round(frete_vendedor, 2),
        "outros_custos": round(dados.outros_custos, 2),
        "lucro_liquido": round(lucro_liquido, 2),
        "margem_percentual": round(margem_percentual, 2),
    }


def _analisar_texto_dict(dados: AnaliseTextoOfertaRequest) -> dict:
    termo_bloqueado = _verificar_blacklist(dados.texto)
    if termo_bloqueado:
        return {
            "aprovada": False,
            "motivo": f"Bloqueado pela blacklist ({termo_bloqueado}).",
            "blacklist": termo_bloqueado,
        }

    preco_atual = _extrair_preco_brl(dados.texto)
    if preco_atual is None:
        return {"aprovada": False, "motivo": "Não foi possível extrair preço."}

    p_min = CONFIG_FILTRO["preco_min"]
    p_max = CONFIG_FILTRO["preco_max"]

    if not (p_min < preco_atual < p_max):
        return {
            "aprovada": False,
            "motivo": f"Preço R$ {preco_atual:.2f} fora da faixa (> {p_min:.2f} e < {p_max:.2f}).",
            "preco_detectado": round(preco_atual, 2),
        }

    categoria = _detectar_categoria(dados.texto)
    regra = _regra_por_categoria(categoria)
    return {
        "aprovada": True,
        "oferta": {
            "categoria": categoria,
            "preco_atual": round(preco_atual, 2),
            "classico_pct": regra["classico_pct"],
            "preco_medio": None,
            "lucro_simulado": None,
        },
    }


async def _buscar_ofertas_filtradas() -> list[dict]:
    itens = OFERTAS_EXEMPLO
    if OFFERS_FEED_URL:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(OFFERS_FEED_URL)
            resp.raise_for_status()
            payload = resp.json()
            if isinstance(payload, list):
                itens = payload
            elif isinstance(payload, dict) and isinstance(payload.get("items"), list):
                itens = payload["items"]

    p_min = CONFIG_FILTRO["preco_min"]
    p_max = CONFIG_FILTRO["preco_max"]

    filtradas = []
    for item in itens:
        titulo = str(item.get("titulo", "Oferta sem título"))
        if _verificar_blacklist(titulo):
            continue

        try:
            preco = float(item.get("preco", 0))
        except (TypeError, ValueError):
            continue

        if p_min < preco < p_max:
            categoria = str(item.get("categoria", "A confirmar"))
            regra = _regra_por_categoria(categoria)
            custo = float(item.get("custo", 0))
            frete = float(item.get("frete_vendedor", regra["frete_padrao_calc"]))
            taxa_ml = float(item.get("taxa_ml", regra["classico_pct"]))

            calc = _calcular_lucro_dict(
                CalculoLucroRequest(
                    preco_venda=preco,
                    custo_produto=custo,
                    categoria=categoria,
                    taxa_ml_percentual=taxa_ml,
                    frete_vendedor=frete,
                )
            )
            filtradas.append({"titulo": titulo, **calc})

    return filtradas


def _dre_resumo_dict() -> dict:
    ml = TOKENS.get("ml") or _carregar_ml_tokens_sync()
    return {
        "receita_bruta": 0.0,
        "deducoes_taxas_frete": 0.0,
        "cmv_custo_produtos": 0.0,
        "resultado_liquido": 0.0,
        "webhooks_recebidos": len(EVENTS),
        "oauth_conectado": bool(ml.get("access_token")),
    }


async def _enviar_telegram(
    chat_id: int | str,
    texto: str,
    foto_bytes: bytes | None = None,
    reply_markup: dict | None = None,
):
    if not TELEGRAM_BOT_TOKEN or not chat_id:
        return
    async with httpx.AsyncClient(timeout=15.0) as client:
        if foto_bytes:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
            data = {"chat_id": str(chat_id), "caption": texto}
            if reply_markup:
                data["reply_markup"] = json.dumps(reply_markup)
            await client.post(url, data=data, files={"photo": ("oferta.jpg", foto_bytes, "image/jpeg")})
        else:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            payload = {"chat_id": chat_id, "text": texto}
            if reply_markup:
                payload["reply_markup"] = reply_markup
            await client.post(url, json=payload)


def _canal_autorizado(chat_id: int | str) -> bool:
    if not TELEGRAM_CHANNEL_ID:
        return True
    return str(chat_id) == TELEGRAM_CHANNEL_ID


async def _avaliar_e_notificar_texto(
    texto: str,
    msg_id: int | None = None,
    foto_bytes: bytes | None = None,
):
    if msg_id is not None:
        if msg_id in IDS_PROCESSADOS:
            return
        IDS_PROCESSADOS.add(msg_id)
        if len(IDS_PROCESSADOS) > 5000:
            IDS_PROCESSADOS.clear()

    texto_limpo = (texto or "").strip()
    if not texto_limpo:
        return

    analise = _analisar_texto_dict(AnaliseTextoOfertaRequest(texto=texto_limpo))
    if not analise.get("aprovada"):
        return

    oferta = analise["oferta"]
    destino_alerta = TELEGRAM_NOTIFY_CHAT_ID or TELEGRAM_CHANNEL_ID
    if destino_alerta:
        await _enviar_telegram(destino_alerta, texto_limpo, foto_bytes=foto_bytes)
        caption_simulacao = (
            f"💰 Preço atual: R$ {oferta['preco_atual']:.2f}\n"
            "📊 Preço médio: \n"
            "📈 Lucro simulado: "
        )
        await _enviar_telegram(destino_alerta, caption_simulacao)


async def _userbot_loop():
    if not TG_SESSION_STRING or not TG_CANAL_ALVO or not TG_API_ID_RAW or not TG_API_HASH:
        print("[USERBOT] Variáveis ausentes. Loop não iniciado.", flush=True)
        return

    try:
        api_id = int(TG_API_ID_RAW)
    except ValueError:
        print("[USERBOT] TG_API_ID inválido.", flush=True)
        return

    canal = int(TG_CANAL_ALVO) if TG_CANAL_ALVO.lstrip("-").isdigit() else TG_CANAL_ALVO
    client = TelegramClient(StringSession(TG_SESSION_STRING), api_id, TG_API_HASH)

    @client.on(events.NewMessage(chats=canal))
    async def on_new_message(event):
        if event.date and event.date.timestamp() < INICIALIZADO_EM:
            if event.id is not None:
                IDS_PROCESSADOS.add(event.id)
            return

        foto_bytes: bytes | None = None
        if event.photo:
            buf = io.BytesIO()
            await event.download_media(file=buf)
            raw_bytes = buf.getvalue()
            if raw_bytes:
                foto_bytes = raw_bytes

        print(f"[USERBOT] Nova mensagem {event.id}: {(event.raw_text or '')[:60]}", flush=True)
        await _avaliar_e_notificar_texto(event.raw_text or "", event.id, foto_bytes=foto_bytes)

    espera_reconexao = 10
    while True:
        try:
            if not client.is_connected():
                await client.connect()
            if not await client.is_user_authorized():
                print("[USERBOT] Sessão não autorizada.", flush=True)
                return

            entidade = await client.get_entity(canal)
            print(f"[USERBOT] Conectado e monitorando: {getattr(entidade, 'title', canal)}", flush=True)
            espera_reconexao = 10

            async for mensagem in client.iter_messages(canal, limit=30):
                if mensagem and mensagem.id is not None:
                    IDS_PROCESSADOS.add(mensagem.id)

            await client.run_until_disconnected()
        except asyncio.CancelledError:
            try:
                await client.disconnect()
            except Exception:
                pass
            raise
        except Exception as e:
            print(f"[USERBOT] Erro: {type(e).__name__}: {e}", flush=True)
            try:
                await client.disconnect()
            except Exception:
                pass
            await asyncio.sleep(espera_reconexao)
            espera_reconexao = min(espera_reconexao * 2, 120)


async def _keepalive_loop():
    interval_seconds = int(os.getenv("KEEPALIVE_INTERVAL_SECONDS", "840"))
    target_url = os.getenv("SELF_PING_URL", "").strip() or f"{TUNNEL_URL}/health"

    async with httpx.AsyncClient(timeout=10.0) as client:
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await client.get(target_url)
            except Exception:
                pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    global INICIALIZADO_EM
    INICIALIZADO_EM = time.time()
    async with ML_TOKEN_LOCK:
        ml = _carregar_ml_tokens_sync()
        if ml.get("access_token"):
            TOKENS["ml"] = ml
            print(f"[ML] Token carregado. user_id={ml.get('user_id')}", flush=True)

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        print(
            f"[ESTOQUE] Arquivo={ESTOQUE_FILE} | "
            f"Canoas={len(dados.get('canoas', []))} | "
            f"Canoas2={len(dados.get('canoas2', []))} | "
            f"MGO={len(dados.get('mgo', []))}",
            flush=True,
        )

    tasks = []
    if os.getenv("ENABLE_KEEPALIVE", "false").lower() == "true":
        tasks.append(asyncio.create_task(_keepalive_loop()))
    if TG_SESSION_STRING and TG_CANAL_ALVO:
        tasks.append(asyncio.create_task(_userbot_loop()))
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()


app = FastAPI(title="Green Edge Backend", lifespan=lifespan)


@app.get("/health", include_in_schema=False)
@app.get("/ping", include_in_schema=False)
async def health():
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
async def home():
    html = f"""
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Green Edge</title>
      <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
          min-height: 100vh; display: flex; align-items: center; justify-content: center;
          background: radial-gradient(circle at top, #132a1e 0%, #090d0b 70%);
          color: #eef5f0; font-family: system-ui, -apple-system, sans-serif; padding: 24px;
        }}
        .card {{
          width: 100%; max-width: 440px; background: rgba(16, 24, 20, 0.9);
          border: 1px solid rgba(52, 211, 153, 0.25); border-radius: 16px; padding: 28px;
        }}
        .btn {{
          display: block; text-align: center; text-decoration: none;
          background: #10b981; color: #06120c; font-weight: 700;
          padding: 13px 18px; border-radius: 10px; margin-bottom: 10px;
        }}
      </style>
    </head>
    <body>
      <div class="card">
        <h1>Green Edge</h1>
        <p>{TUNNEL_URL}</p>
        <a class="btn" href="/estoque">Abrir Estoque</a>
      </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html)


@app.get("/estoque", response_class=HTMLResponse)
async def estoque_mini_app():
    html = """
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Estoque · Green Edge</title>
      <script src="https://telegram.org/js/telegram-web-app.js"></script>
      <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
          background: #0b110e; color: #eef5f0;
          font-family: system-ui, -apple-system, sans-serif;
          padding: 16px; padding-bottom: 54px;
        }
        .topbar { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 12px; }
        h1 { font-size: 20px; }
        .sub { font-size: 12px; color: #8da397; margin-top: 2px; }
        .status-msg { font-size: 12px; color: #93c5fd; margin-bottom: 10px; min-height: 16px; }
        .btn-sync-all {
          padding: 8px 11px; border-radius: 8px;
          border: 1px solid rgba(52, 211, 153, 0.35);
          background: rgba(52, 211, 153, 0.14); color: #34d399;
          font-size: 12px; font-weight: 700; cursor: pointer; white-space: nowrap;
        }
        .tabs { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-bottom: 12px; }
        .tab {
          padding: 10px 6px; border-radius: 10px;
          border: 1px solid rgba(52, 211, 153, 0.25); background: #121c17;
          color: #9fb3a8; font-weight: 700; font-size: 12px; cursor: pointer;
        }
        .tab.active { background: #10b981; color: #06120c; border-color: #10b981; }
        .search-row, .sort-row { margin-bottom: 10px; }
        .div-bar { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
        .div-btn {
          padding: 6px 11px; border-radius: 999px;
          border: 1px solid rgba(255, 255, 255, 0.14); background: #121c17;
          color: #c3d4ca; font-size: 12px; font-weight: 600; cursor: pointer;
        }
        .div-btn.active { background: rgba(52, 211, 153, 0.2); color: #34d399; border-color: #34d399; }
        .card, .item {
          background: #121c17; border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 12px; padding: 13px; margin-bottom: 10px;
        }
        .form-title { font-size: 14px; font-weight: 700; margin-bottom: 10px; color: #34d399; }
        .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 10px; }
        .full { grid-column: 1 / -1; }
        input, select {
          width: 100%; padding: 10px; border-radius: 8px;
          border: 1px solid rgba(255, 255, 255, 0.14);
          background: #0b110e; color: #eef5f0; font-size: 14px;
        }
        .btn-add {
          width: 100%; padding: 11px; border: none; border-radius: 8px;
          background: #10b981; color: #06120c; font-weight: 700; font-size: 14px; cursor: pointer;
        }
        .item-header { display: flex; gap: 10px; align-items: flex-start; margin-bottom: 8px; }
        .item-thumb {
          width: 56px; height: 56px; border-radius: 8px; object-fit: cover;
          background: #0b110e; border: 1px solid rgba(255, 255, 255, 0.12); flex-shrink: 0;
        }
        .item-body { flex: 1; min-width: 0; }
        .item-top { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
        .item-nome { font-weight: 700; font-size: 14px; line-height: 1.35; }
        .qtd-badge {
          background: rgba(52, 211, 153, 0.14); color: #34d399;
          padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; white-space: nowrap;
        }
        .tag-div {
          display: inline-block; font-size: 11px; font-weight: 700;
          color: #93c5fd; background: rgba(59, 130, 246, 0.14);
          border: 1px solid rgba(59, 130, 246, 0.28); padding: 2px 8px; border-radius: 999px;
        }
        .linha { font-size: 13px; color: #c3d4ca; margin-bottom: 4px; }
        .lucro-ok { color: #34d399; font-weight: 700; }
        .lucro-neg { color: #fca5a5; font-weight: 700; }
        .acoes { display: flex; gap: 8px; margin-top: 10px; }
        .btn-sm {
          flex: 1; padding: 8px 10px; border-radius: 8px;
          border: 1px solid rgba(255, 255, 255, 0.14);
          background: #18251e; color: #eef5f0; font-size: 12px; font-weight: 600; cursor: pointer;
        }
        .vazio { text-align: center; color: #8da397; padding: 24px 12px; font-size: 14px; }
      </style>
    </head>
    <body>
      <div class="topbar">
        <div>
          <h1>Estoque</h1>
          <div class="sub" id="resumo-topo">Carregando...</div>
        </div>
        <button class="btn-sync-all" id="btn-sync-all" onclick="sincronizarParaCanoas2()">Sync → canoas2</button>
      </div>
      <div class="status-msg" id="status-msg"></div>

      <div class="tabs">
        <button class="tab active" id="tab-canoas" onclick="selecionarGuia('canoas')">Canoas</button>
        <button class="tab" id="tab-canoas2" onclick="selecionarGuia('canoas2')">canoas2</button>
        <button class="tab" id="tab-mgo" onclick="selecionarGuia('mgo')">MGO</button>
        <button class="tab" id="tab-sem-estoque" onclick="selecionarGuia('sem_estoque')">Zero</button>
      </div>

      <div class="search-row">
        <input id="busca-nome" type="text" placeholder="Buscar produto pelo nome..." oninput="render()" />
      </div>

      <div class="div-bar" id="div-bar"></div>

      <div class="sort-row">
        <select id="ordenacao" onchange="render()">
          <option value="novos">Ordenar: Adições mais novas</option>
          <option value="preco_asc">Ordenar: Preço menor → maior</option>
          <option value="preco_desc">Ordenar: Preço maior → menor</option>
        </select>
      </div>

      <div class="card" id="card-add">
        <div class="form-title">+ Adicionar produto</div>
        <div class="grid">
          <input class="full" id="nome" type="text" placeholder="Nome do produto" />
          <input id="qtd" type="number" min="1" step="1" value="1" placeholder="Qtd" />
          <input id="preco" type="number" min="0" step="0.01" placeholder="Preço compra (R$)" />
          <select id="local-select">
            <option value="canoas">Estoque Canoas</option>
            <option value="canoas2">Estoque canoas2</option>
            <option value="mgo">Estoque MGO</option>
          </select>
          <select id="divisao-select">
            <option value="tech">tech</option>
            <option value="cozinha">cozinha</option>
            <option value="ferramentas">ferramentas</option>
            <option value="ventiladores">ventiladores</option>
            <option value="sem categoria">sem categoria</option>
          </select>
        </div>
        <button class="btn-add" onclick="adicionarItem()">Salvar no estoque</button>
      </div>

      <div id="lista-itens"></div>

      <script>
        if (window.Telegram && window.Telegram.WebApp) {
          window.Telegram.WebApp.ready();
          window.Telegram.WebApp.expand();
        }

        const params = new URLSearchParams(window.location.search);
        const paramLocal = (params.get("local") || "").toLowerCase();
        let guiaAtual = ["canoas", "canoas2", "mgo"].includes(paramLocal) ? paramLocal : "canoas";
        let divisaoFiltro = "ALL";
        let estoqueCache = { canoas: [], canoas2: [], mgo: [] };

        function fmtBRL(v) {
          return "R$ " + Number(v || 0).toFixed(2).replace(".", ",");
        }
        function setStatus(msg) {
          document.getElementById("status-msg").textContent = msg || "";
        }
        function obterDivisao(item) {
          const nome = String(item.nome || "").toLowerCase();
          const d = String(item.divisao || item.bloco_planilha || "sem categoria").trim().toLowerCase();
          if (nome.includes("ventilador") || d === "ventilador" || d === "ventiladores") return "ventiladores";
          return d || "sem categoria";
        }
        function selecionarGuia(guia) {
          guiaAtual = guia;
          if (["canoas", "canoas2", "mgo"].includes(guia)) {
            document.getElementById("local-select").value = guia;
            document.getElementById("btn-sync-all").style.display = "inline-block";
          } else {
            document.getElementById("btn-sync-all").style.display = "none";
          }
          ["canoas", "canoas2", "mgo", "sem_estoque"].forEach((g) => {
            const id = g === "sem_estoque" ? "tab-sem-estoque" : `tab-${g}`;
            document.getElementById(id).classList.toggle("active", guia === g);
          });
          document.getElementById("card-add").style.display = (guia === "sem_estoque") ? "none" : "block";
          renderDivisoes();
          render();
        }
        function selecionarDivisao(div) {
          divisaoFiltro = div;
          renderDivisoes();
          render();
        }
        function renderDivisoes() {
          const divs = ["ALL", "tech", "cozinha", "ferramentas", "ventiladores", "sem categoria"];
          document.getElementById("div-bar").innerHTML = divs.map((d) => {
            const label = d === "ALL" ? "Todas" : d;
            const active = divisaoFiltro === d ? "active" : "";
            return `<button class="div-btn ${active}" onclick="selecionarDivisao('${d}')">${label}</button>`;
          }).join("");
        }
        function ordenarLista(lista) {
          const modo = document.getElementById("ordenacao").value;
          const copia = [...lista];
          if (modo === "preco_asc") copia.sort((a, b) => Number(a.preco_compra || 0) - Number(b.preco_compra || 0));
          else if (modo === "preco_desc") copia.sort((a, b) => Number(b.preco_compra || 0) - Number(a.preco_compra || 0));
          else copia.sort((a, b) => Number(b.vendido_em || b.criado_em || 0) - Number(a.vendido_em || a.criado_em || 0));
          return copia;
        }
        async function carregar() {
          const res = await fetch("/api/estoque");
          estoqueCache = await res.json();
          renderDivisoes();
          selecionarGuia(guiaAtual);
        }
        function render() {
          const box = document.getElementById("lista-itens");
          const busca = (document.getElementById("busca-nome").value || "").trim().toLowerCase();

          let base = [];
          if (guiaAtual === "sem_estoque") {
            base = [
              ...(estoqueCache.canoas || []).map((i) => ({ ...i, _local: "canoas" })),
              ...(estoqueCache.canoas2 || []).map((i) => ({ ...i, _local: "canoas2" })),
              ...(estoqueCache.mgo || []).map((i) => ({ ...i, _local: "mgo" })),
            ].filter((i) => Number(i.quantidade || 0) === 0);
          } else {
            base = (estoqueCache[guiaAtual] || [])
              .filter((i) => Number(i.quantidade || 0) > 0)
              .map((i) => ({ ...i, _local: guiaAtual }));
          }

          const filtrados = base.filter((i) => {
            const condDiv = divisaoFiltro === "ALL" || obterDivisao(i) === divisaoFiltro;
            const condBusca = !busca || String(i.nome || "").toLowerCase().includes(busca);
            return condDiv && condBusca;
          });
          const itens = ordenarLista(filtrados);
          document.getElementById("resumo-topo").textContent = `${guiaAtual}: ${itens.length} item(ns)`;

          if (!itens.length) {
            box.innerHTML = '<div class="vazio">Nenhum item neste filtro.</div>';
            return;
          }

          box.innerHTML = itens.map((item) => {
            const thumb = item.imagem_ml ? `<img class="item-thumb" src="${item.imagem_ml}" alt="" loading="lazy" />` : "";
            const mediaMl = (item.preco_medio_ml !== null && item.preco_medio_ml !== undefined) ? fmtBRL(item.preco_medio_ml) : "—";
            const ganhoNum = (item.ganho_estimado_venda !== null && item.ganho_estimado_venda !== undefined) ? Number(item.ganho_estimado_venda) : null;
            const ganhoStr = ganhoNum !== null ? fmtBRL(ganhoNum) : "—";
            const ganhoCls = ganhoNum === null ? "" : (ganhoNum >= 0 ? "lucro-ok" : "lucro-neg");
            return `
              <div class="item">
                <div class="item-header">
                  ${thumb}
                  <div class="item-body">
                    <div class="item-top">
                      <div class="item-nome">${item.nome}</div>
                      <div class="qtd-badge">Qtd: ${item.quantidade}</div>
                    </div>
                    <div class="tag-div">${obterDivisao(item)}</div>
                  </div>
                </div>
                <div class="linha">Compra: <strong>${fmtBRL(item.preco_compra)}</strong> · ML: <strong>${mediaMl}</strong></div>
                <div class="linha">Ganho est.: <span class="${ganhoCls}">${ganhoStr}</span> ${item.ml_item_id ? "· " + item.ml_item_id : ""}</div>
                <div class="acoes">
                  <button class="btn-sm" onclick="baixarUm('${item._local}', '${item.id}')">-1 venda</button>
                  <button class="btn-sm" onclick="reporUm('${item._local}', '${item.id}')">+1 estoque</button>
                </div>
              </div>
            `;
          }).join("");
        }

        async function sincronizarParaCanoas2() {
          const origem = (guiaAtual === "sem_estoque") ? "canoas" : guiaAtual;
          const btn = document.getElementById("btn-sync-all");
          btn.textContent = "Sincronizando...";
          btn.disabled = true;
          setStatus(`Buscando (5 primeiras palavras úteis) em ${origem} e mandando matches para canoas2...`);
          try {
            const resp = await fetch("/api/estoque/sincronizar-ml-local", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                local: origem,
                destino_match: "canoas2",
                apenas_novos_ou_sem_dados: true,
                forcar_catalogo: true
              })
            });
            const data = await resp.json();
            if (!resp.ok || !data.ok) {
              setStatus(data.error || "Falha no sync.");
            } else {
              setStatus(`canoas2 recebeu: ${data.enviados_destino} · Sem match (ignorados): ${data.sem_match}`);
              if (data.enviados_destino > 0) guiaAtual = "canoas2";
            }
            await carregar();
          } finally {
            btn.textContent = "Sync → canoas2";
            btn.disabled = false;
          }
        }

        async function adicionarItem() {
          const nome = document.getElementById("nome").value.trim();
          const quantidade = parseInt(document.getElementById("qtd").value || "1", 10);
          const preco_compra = parseFloat((document.getElementById("preco").value || "0").replace(",", "."));
          const local = document.getElementById("local-select").value;
          const divisao = document.getElementById("divisao-select").value;
          if (!nome || isNaN(preco_compra)) return;

          await fetch("/api/estoque", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local, nome, quantidade, preco_compra, divisao })
          });
          document.getElementById("nome").value = "";
          document.getElementById("preco").value = "";
          document.getElementById("qtd").value = "1";
          guiaAtual = local;
          await carregar();
        }

        async function baixarUm(loc, itemId) {
          await fetch("/api/estoque/baixar-venda", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local: loc, item_id: itemId, unidades: 1 })
          });
          await carregar();
        }

        async function reporUm(loc, itemId) {
          await fetch("/api/estoque/repor", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local: loc, item_id: itemId, unidades: 1 })
          });
          await carregar();
        }

        carregar();
      </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html)


@app.get("/api/estoque")
async def get_estoque():
    async with ESTOQUE_LOCK:
        return _carregar_estoque_sync()


@app.post("/api/estoque")
async def post_estoque(dados: CriarItemEstoqueRequest):
    local_limpo = (dados.local or "").strip().lower()
    if local_limpo not in LOCAIS_VALIDOS:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Local inválido."})

    nome_limpo = (dados.nome or "").strip()
    if not nome_limpo:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Nome obrigatório."})

    div_limpa = _normalizar_divisao(dados.divisao, nome_limpo)
    agora_ms = int(time.time() * 1000)

    async with ESTOQUE_LOCK:
        dados_atuais = _carregar_estoque_sync()
        novo_item = {
            "id": f"{local_limpo}_{agora_ms}_{len(dados_atuais[local_limpo])}",
            "nome": nome_limpo,
            "quantidade": max(0, int(dados.quantidade)),
            "preco_compra": round(float(dados.preco_compra), 2),
            "preco_venda": None,
            "taxa": None,
            "preco_final": None,
            "lucro": None,
            "divisao": div_limpa,
            "bloco_planilha": div_limpa,
            "criado_em": agora_ms,
            "vendido_em": agora_ms if max(0, int(dados.quantidade)) == 0 else None,
            "preco_medio_ml": None,
            "ganho_estimado_venda": None,
            "imagem_ml": None,
            "ml_item_id": _normalizar_mlb_id(dados.ml_item_id),
        }
        dados_atuais[local_limpo].append(novo_item)
        _salvar_estoque_sync(dados_atuais)

    return {"ok": True, "item": novo_item}


@app.post("/api/estoque/baixar-venda")
async def post_baixar_venda(dados: BaixaVendaEstoqueRequest):
    res = await _baixar_estoque_por_venda(
        local=dados.local, item_id=dados.item_id, nome=dados.nome,
        unidades=dados.unidades, preco_venda=dados.preco_venda, taxa=dados.taxa,
    )
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.post("/api/estoque/repor")
async def post_repor_estoque(dados: ReporEstoqueRequest):
    res = await _repor_estoque_item(local=dados.local, item_id=dados.item_id, unidades=dados.unidades)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.post("/api/estoque/atualizar-venda")
async def post_atualizar_venda(dados: AtualizarVendaItemRequest):
    res = await _atualizar_venda_item(local=dados.local, item_id=dados.item_id, preco_venda=dados.preco_venda, taxa=dados.taxa)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.post("/api/estoque/atualizar-item")
async def post_atualizar_item(dados: AtualizarItemEstoqueRequest):
    res = await _atualizar_item_estoque(dados)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.post("/api/estoque/sincronizar-ml")
async def post_sincronizar_item_ml(dados: SincronizarMlItemRequest):
    res = await _sincronizar_item_ml(dados.local, dados.item_id, forcar_catalogo=dados.forcar_catalogo)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.post("/api/estoque/sincronizar-ml-local")
async def post_sincronizar_local_ml(dados: SincronizarMlLocalRequest):
    res = await _sincronizar_local_ml(
        dados.local,
        destino_match=dados.destino_match,
        apenas_novos_ou_sem_dados=dados.apenas_novos_ou_sem_dados,
        forcar_catalogo=dados.forcar_catalogo,
    )
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.get("/api/ml/catalogo")
async def get_ml_catalogo(forcar: bool = False):
    itens = await _carregar_catalogo_ativo_ml(forcar_atualizar=forcar)
    resumo = [
        {"id": it.get("id"), "title": it.get("title"), "price": it.get("price"), "status": it.get("status")}
        for it in itens
    ]
    return {"total": len(resumo), "itens": resumo}


@app.get("/api/ml/buscar-produto")
async def get_ml_buscar_produto(q: str, custo: float = 0.0, ml_item_id: str | None = None, forcar: bool = False):
    res = await _buscar_dados_ml_produto(q, preco_compra=custo, ml_item_id=ml_item_id, forcar_catalogo=forcar)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)


@app.get("/robots.txt", include_in_schema=False)
async def robots():
    return Response(content="User-agent: *\nDisallow: /\n", media_type="text/plain")


@app.get("/callback")
async def oauth_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return JSONResponse(status_code=400, content={"ok": False, "error": error})
    if not code:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Parâmetro 'code' ausente"})
    TOKENS["last_auth_code"] = code
    TOKENS["last_state"] = state
    redirect_usado = ML_REDIRECT_URI or str(request.url).split("?")[0]
    troca = await _trocar_code_por_token_ml(code, redirect_uri=redirect_usado)
    return {
        "ok": True,
        "message": "Código OAuth recebido com sucesso.",
        "state": state,
        "token_trocado": troca.get("ok", False),
        "user_id": (troca.get("tokens") or {}).get("user_id"),
    }


@app.get("/api/ml/status")
async def ml_status():
    status_code, usuario = await _ml_get_json("https://api.mercadolibre.com/users/me")
    if status_code != 200 or not isinstance(usuario, dict):
        return JSONResponse(status_code=status_code if isinstance(status_code, int) else 400, content={"conectado": False, "detalhe": usuario})
    return {"conectado": True, "user_id": usuario.get("id"), "nickname": usuario.get("nickname"), "site_id": usuario.get("site_id")}


@app.post("/api/ml/refresh")
async def ml_refresh():
    res = await _renovar_token_ml()
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return {"ok": True, "user_id": res["tokens"].get("user_id")}


@app.post("/webhook")
async def ml_webhook(request: Request):
    payload = await request.json()
    EVENTS.append(payload)
    return {"ok": True, "received": len(EVENTS)}


@app.post("/api/calcular-lucro")
async def calcular_lucro(dados: CalculoLucroRequest):
    return _calcular_lucro_dict(dados)


@app.get("/api/ofertas")
async def listar_ofertas():
    ofertas = await _buscar_ofertas_filtradas()
    return {"filtro": f"{CONFIG_FILTRO['preco_min']} < preco < {CONFIG_FILTRO['preco_max']}", "total": len(ofertas), "ofertas": ofertas}


@app.post("/api/analisar-oferta-texto")
async def analisar_oferta_texto(dados: AnaliseTextoOfertaRequest):
    return _analisar_texto_dict(dados)


@app.get("/api/dre-resumo")
async def dre_resumo():
    return _dre_resumo_dict()


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    data = await request.json()
    message = data.get("message") or data.get("edited_message") or data.get("channel_post") or data.get("edited_channel_post")
    if not message:
        return {"ok": True}
    chat_id = (message.get("chat") or {}).get("id")
    texto = (message.get("text") or "").strip()
    if not chat_id or not texto or not _canal_autorizado(chat_id):
        return {"ok": True}
    destino = TELEGRAM_CHANNEL_ID or chat_id
    partes_cmd = texto.split()[0].lower().split("@")[0]
    if partes_cmd in ("/start", "/estoque"):
        teclado_inline = {
            "inline_keyboard": [
                [
                    {"text": "📦 Canoas", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=canoas"}},
                    {"text": "📦 canoas2", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=canoas2"}},
                    {"text": "📦 MGO", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=mgo"}},
                ]
            ]
        }
        await _enviar_telegram(destino, "Green Edge ativo.", reply_markup=teclado_inline)
        await _enviar_telegram(destino, "Atalhos:", reply_markup=_teclado_fixo_estoque())
    return {"ok": True}
