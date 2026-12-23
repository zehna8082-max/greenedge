import asyncio
import io
import json
import os
import re
import time
import base64
import hashlib
import hmac
import secrets
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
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
    "ar condicionado",
    "ar-condicionado",
    "split inverter",
    "creme",
    "cremes",
    "hidratante",
    "hidratantes",
    "loção",
    "locao",
    "sérum",
    "serum",
    "protetor solar",
    "filtro solar",
    "perfume",
    "colônia",
    "colonia",
    "desodorante",
    "sabonete",
    "shampoo",
    "condicionador",
    "máscara capilar",
    "mascara capilar",
    "óleo capilar",
    "oleo capilar",
    "maquiagem",
    "batom",
    "base líquida",
    "base liquida",
    "rímel",
    "rimel",
    "máscara de cílios",
    "mascara de cilios",
    "blush",
    "corretivo",
    "pó compacto",
    "po compacto",
    "esmalte",
    "tintura",
    "chapinha",
    "prancha alisadora",
    "escova secadora",
    "secador de cabelo",
    "cosmético",
    "cosmetico",
    "cosméticos",
    "cosmeticos",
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
    "Televisores": [
        "smart tv", "televisor", "televisão", "tv led", "tv qled", "tv oled", "tv 4k", "tv",
    ],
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
    "Beleza e Cuidado Pessoal": [
        "barbeador", "aparador", "massageador",
    ],
}

MARCAS_COMUNS = {
    "mondial", "britania", "arno", "philco", "tramontina", "ventisol",
    "wap", "oster", "electrolux", "samsung", "lg", "xiaomi", "jbl", "sony",
}

STOPWORDS_MATCH = {
    "de", "da", "do", "das", "dos", "para", "com", "sem", "em", "e",
    "preto", "preta", "branco", "branca", "cinza", "prata", "azul", "vermelho",
    "inox", "110v", "127v", "220v", "bivolt", "volt", "volts", "original", "novo", "nova",
}

# Palavras genéricas que aparecem em muitos produtos diferentes (câmera, TV, caixa de som...)
# e NÃO servem para provar que dois anúncios são o mesmo produto.
GENERICAS_MATCH = {
    "wifi", "wi-fi", "alexa", "audio", "4k", "2k", "8k", "hd", "fhd", "full", "uhd", "led", "smart",
    "bluetooth", "gamer", "usb", "hdmi", "sem", "fio", "fios", "portatil", "digital", "profissional",
    "kit", "pro", "plus", "max", "mini", "ultra", "controle", "remoto", "recarregavel", "bateria",
    "tv", "polegadas", "pol", "inteligente", "externa", "interna", "casa", "residencial",
    "seguranca", "camera", "projetor", "caixa", "som", "fone", "ouvido", "relogio", "carregador",
    "cabo", "suporte", "universal", "android", "ios", "wireless", "anti", "mais", "unidade", "unidades",
    "garantia", "lacrado", "importado", "nacional", "oficial", "premium", "super", "nova", "novo",
}

OFERTAS_EXEMPLO = [
    {"titulo": "Aspirador Vertical Portátil", "categoria": "Eletrodomésticos", "preco": 219.90, "custo": 129.00},
    {"titulo": "TV Stick Full HD", "categoria": "Eletrônicos, Áudio e Vídeo", "preco": 249.00, "custo": 145.00},
    {"titulo": "Esmerilhadeira Compacta", "categoria": "Ferramentas", "preco": 349.00, "custo": 210.00},
]


def _teclado_fixo_estoque() -> dict:
    return {
        "keyboard": [
            [
                {"text": "📦 Estoque Canoas", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=canoas"}},
                {"text": "📦 Estoque Montenegro", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=mgo"}},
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
    tmp = ML_TOKEN_FILE.with_suffix(ML_TOKEN_FILE.suffix + ".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ML_TOKEN_FILE)


async def _persistir_ml_tokens_render_env(registro: dict):
    global _ULTIMO_SYNC_RENDER_ENV
    if os.getenv("ML_TOKEN_ENV_SYNC", "false").lower() != "true":
        return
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


async def _ml_get_json(url: str, params: dict | None = None, extra_headers: dict | None = None) -> tuple[int, dict | list]:
    token = await _obter_access_token_ml()
    headers = {"Accept": "application/json", **(extra_headers or {})}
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
                    headers={**(extra_headers or {}), "Authorization": f"Bearer {novo_token}", "Accept": "application/json"},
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
    limpa = url.strip().replace("&amp;", "&").replace("\\u0026", "&")
    if limpa.startswith("data:image/"):
        return limpa if len(limpa) <= 400000 else None  # foto enviada pelo painel (item por fora)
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
            "doubleclick",
            "googlesyndication",
            "pixel",
            "tracking",
            "sprite",
            "logo",
            "favicon",
            "avatar",
            "icon",
            "banner",
            "w=16",
            "w=24",
            "w=32",
            "w=48",
            "64x64",
            "32x32",
            "16x16",
        )
    ):
        return None
    return limpa


def _normalizar_mlb_id(valor: str | None) -> str | None:
    if not valor or not isinstance(valor, str):
        return None
    texto = valor.strip().upper()
    m = re.search(r"MLB-?(\d{5,})", texto)
    if m:
        return "MLB" + m.group(1)
    if re.fullmatch(r"\d{5,}", texto):
        return "MLB" + texto
    return None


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


def _tokens_lista(texto: str) -> list[str]:
    baixo = _remover_acentos((texto or "").lower())
    baixo = baixo.replace("air fryer", "airfryer").replace("air-fryer", "airfryer")
    limpo = re.sub(r"[^\w\s-]", " ", baixo)
    tokens: list[str] = []
    for p in limpo.split():
        p_clean = p.strip("-")
        if len(p_clean) >= 2 and p_clean not in STOPWORDS_MATCH:
            tokens.append(p_clean)
    return tokens


CODIGOS_GENERICOS = {
    "am4", "am5", "am3", "lga1700", "lga1200", "lga1151", "ddr3", "ddr4", "ddr5", "usb2", "usb3",
    "wifi5", "wifi6", "wifi7", "h264", "h265", "hdmi2", "type-c", "typec", "rgb", "argb", "m2", "nvme",
    "ps4", "ps5", "2in1", "3in1", "4in1", "5g", "4g", "3d", "5v", "12v", "24v",
}
_RE_UNIDADE = re.compile(r"^\d+(?:[.,]\d+)?(?:cm|mm|w|l|ml|gb|tb|mb|hz|mah|ghz|mhz|pol|v|a|kg|g|m)$")


def _extrair_codigos_modelo(texto: str) -> set[str]:
    """Códigos que identificam o modelo (MC510, 5800x3d, 90mb14a0-c1bay0). Ignora specs genéricas
    (am4, ddr4...) e medidas (16gb, 30cm), que aparecem em produtos totalmente diferentes."""
    baixo = _remover_acentos((texto or "").lower())
    codigos: set[str] = set()
    for tok in re.findall(r"[a-z0-9][a-z0-9\-]*[a-z0-9]", baixo):
        if not (re.search(r"[a-z]", tok) and re.search(r"\d", tok)):
            continue
        if len(tok) < 3 or tok in CODIGOS_GENERICOS or tok in STOPWORDS_MATCH or tok in MARCAS_COMUNS:
            continue
        if _RE_UNIDADE.match(tok):
            continue
        codigos.add(tok)
    return codigos


def _extrair_medidas(texto: str) -> set[str]:
    baixo = _remover_acentos((texto or "").lower())
    return set(re.findall(r"\b\d{2,3}(?:cm|mm|w|l|ml|gb|tb)\b", baixo))


def _variacoes_consulta(nome_produto: str) -> list[list[str]]:
    tokens = _tokens_lista(nome_produto)
    if not tokens:
        return []
    variacoes: list[list[str]] = [tokens]
    if len(tokens) >= 10:
        variacoes.append(tokens[:-4])
    elif len(tokens) >= 7:
        variacoes.append(tokens[:-3])
    elif len(tokens) >= 5:
        variacoes.append(tokens[:-2])
    if len(tokens) >= 4:
        variacoes.append(tokens[:4])
    if len(tokens) >= 3:
        variacoes.append(tokens[:3])
    unicas: list[list[str]] = []
    vistas: set[tuple[str, ...]] = set()
    for v in variacoes:
        ch = tuple(v)
        if ch and ch not in vistas:
            vistas.add(ch)
            unicas.append(v)
    return unicas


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


async def _get_com_retry(url: str, params: dict | None = None, tentativas: int = 4) -> tuple[int, dict | list]:
    """GET no ML que espera e tenta de novo quando o ML limita (429) ou dá erro temporário (5xx)."""
    st, corpo = 0, {}
    for t in range(tentativas):
        st, corpo = await _ml_get_json(url, params=params)
        if st not in (429, 500, 502, 503, 504):
            return st, corpo
        await asyncio.sleep(1.2 * (t + 1))
    return st, corpo


async def _buscar_anuncios_ml(user_id: str, statuses: tuple = ("active",)) -> tuple[list[dict], dict]:
    """Busca TODOS os anúncios do vendedor nos status pedidos. Devolve (anúncios, resumo por status).
    resumo[status] = {"total_ml": quanto o ML diz que existe, "ids": quantos ids vieram, "lidos": quantos viraram anúncio}."""
    anuncios: list[dict] = []
    resumo: dict = {}
    vistos: set[str] = set()
    for status in statuses:
        ids: list[str] = []
        total_ml = 0
        offset = 0
        limit = 50
        for _ in range(40):  # até 2000 anúncios por status
            st_ids, ids_data = await _get_com_retry(
                f"https://api.mercadolibre.com/users/{user_id}/items/search",
                params={"status": status, "limit": limit, "offset": offset},
            )
            if st_ids != 200 or not isinstance(ids_data, dict):
                resumo.setdefault(status, {})["erro_busca"] = st_ids
                break
            resultados = ids_data.get("results") or []
            total_ml = int((ids_data.get("paging") or {}).get("total") or total_ml or 0)
            if not isinstance(resultados, list) or not resultados:
                break
            for x in resultados:
                if x and str(x) not in ids:
                    ids.append(str(x))
            offset += len(resultados)  # avança pelo que veio de fato (página pode vir menor que o limite)
            if offset >= total_ml:
                break
            await asyncio.sleep(0.25)

        lidos = 0
        falhas: list[str] = []
        for i in range(0, len(ids), 20):
            lote = ids[i : i + 20]
            st_m, multi = await _get_com_retry("https://api.mercadolibre.com/items", params={"ids": ",".join(lote)})
            resolvidos: set[str] = set()
            if st_m == 200 and isinstance(multi, list):
                for entrada in multi:
                    if not isinstance(entrada, dict):
                        continue
                    body = entrada.get("body")
                    if int(entrada.get("code") or 200) == 200 and isinstance(body, dict) and body.get("id"):
                        resolvidos.add(str(body["id"]))
                        if str(body["id"]) not in vistos:
                            vistos.add(str(body["id"]))
                            anuncios.append(body)
                            lidos += 1
            # o que o multiget não devolveu (limite do ML, erro temporário) é buscado um a um
            for item_id in lote:
                if item_id in resolvidos:
                    continue
                st_i, it = await _get_com_retry(f"https://api.mercadolibre.com/items/{item_id}")
                if st_i == 200 and isinstance(it, dict) and it.get("id"):
                    if str(it["id"]) not in vistos:
                        vistos.add(str(it["id"]))
                        anuncios.append(it)
                        lidos += 1
                else:
                    falhas.append(f"{item_id}:{st_i}")
                await asyncio.sleep(0.15)
            await asyncio.sleep(0.25)
        r = resumo.setdefault(status, {})
        r.update({"total_ml": total_ml, "ids": len(ids), "lidos": lidos})
        if falhas:
            r["falhas"] = falhas[:10]
    return anuncios, resumo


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

    anuncios, _resumo = await _buscar_anuncios_ml(user_id, ("active",))
    por_id: dict[str, dict] = {str(x["id"]): x for x in anuncios if x.get("id")}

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
    variacoes = _variacoes_consulta(nome_produto)
    consultas: list[str] = [nome_produto.strip()]
    if len(variacoes) > 1:
        consultas.append(" ".join(variacoes[1]))

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    }

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        for q_txt in consultas:
            q = urllib.parse.quote_plus(q_txt)

            # 1) Bing Images
            try:
                r_bing = await client.get(f"https://www.bing.com/images/search?q={q}&form=HDRSC3", headers=headers)
                if r_bing.status_code == 200 and r_bing.text:
                    for m in re.finditer(r'"murl":"(https?://[^"]+)"', r_bing.text):
                        u = _normalizar_url_imagem(urllib.parse.unquote(m.group(1)))
                        if u and not u.lower().endswith(".svg"):
                            return u
                    for m in re.finditer(r'"murl":"(https?://[^"]+)"', r_bing.text):
                        u = _normalizar_url_imagem(m.group(1).replace("\\/", "/"))
                        if u and not u.lower().endswith(".svg"):
                            return u
            except Exception:
                pass

            # 2) Yahoo Images
            try:
                r_yah = await client.get(f"https://images.search.yahoo.com/search/images?p={q}", headers=headers)
                if r_yah.status_code == 200 and r_yah.text:
                    for m in re.finditer(r"imgurl=([^&\"']+)", r_yah.text):
                        u = _normalizar_url_imagem(urllib.parse.unquote(m.group(1)))
                        if u and not u.lower().endswith(".svg"):
                            return u
            except Exception:
                pass

            # 3) DuckDuckGo HTML fallback
            try:
                r_ddg = await client.get(f"https://html.duckduckgo.com/html/?q={q}", headers=headers)
                if r_ddg.status_code == 200 and r_ddg.text:
                    for m in re.finditer(r"uddg=([^&\"']+)", r_ddg.text):
                        alvo = urllib.parse.unquote(m.group(1))
                        if not alvo.startswith("https://"):
                            continue
                        if any(
                            d in alvo
                            for d in (
                                "duckduckgo.com",
                                "youtube.com",
                                "google.com",
                                "facebook.com",
                                "instagram.com",
                                "wikipedia.org",
                                "wikimedia.org",
                            )
                        ):
                            continue
                        try:
                            sub = await client.get(alvo, headers=headers, timeout=5.0)
                            if sub.status_code == 200 and sub.text:
                                og = re.search(
                                    r'<meta[^>]+(?:property=["\']og:image["\']|name=["\']twitter:image["\'])[^>]+content=["\']([^"\']+)["\']',
                                    sub.text,
                                    flags=re.IGNORECASE,
                                )
                                if og:
                                    u = _normalizar_url_imagem(og.group(1))
                                    if u and not u.lower().endswith(".svg"):
                                        return u
                        except Exception:
                            continue
            except Exception:
                pass

    return None


def _pontuar_anuncio_catalogo(nome_produto: str, anuncio: dict) -> tuple[float, int]:
    """Pontua o quanto um anúncio é o MESMO produto. Retorna (0, x) se não for confiável."""
    titulo = str(anuncio.get("title") or "")
    return _pontuar_titulo_ml(nome_produto, titulo)


def _pontuar_titulo_ml(nome_produto: str, titulo: str) -> tuple[float, int]:
    tokens_alvo = [t for t in _tokens_lista(nome_produto) if t not in MARCAS_COMUNS]
    tokens_anuncio = [t for t in _tokens_lista(titulo) if t not in MARCAS_COMUNS]
    set_alvo = set(tokens_alvo)
    set_anuncio = set(tokens_anuncio)

    if not set_alvo or not set_anuncio:
        return (0.0, 0)

    # só palavras que realmente distinguem o produto
    dist_alvo = {t for t in set_alvo if t not in GENERICAS_MATCH}
    dist_anuncio = {t for t in set_anuncio if t not in GENERICAS_MATCH}
    inter_dist = len(dist_alvo & dist_anuncio)
    inter = len(set_alvo & set_anuncio)

    cod_alvo = _extrair_codigos_modelo(nome_produto)
    cod_anuncio = _extrair_codigos_modelo(titulo)
    cod_match = len(cod_alvo & cod_anuncio)

    med_alvo = _extrair_medidas(nome_produto)
    med_anuncio = _extrair_medidas(titulo)
    if med_alvo and med_anuncio and not (med_alvo & med_anuncio):
        return (0.0, inter)

    if cod_alvo:
        # O produto tem código de modelo (ex: MC510, A12): o anúncio TEM que ter o mesmo código.
        if cod_match == 0:
            return (0.0, inter)
    else:
        # Sem código: exige várias palavras distintivas em comum e boa cobertura.
        if inter_dist < 3:
            return (0.0, inter)
        if inter_dist / max(1, len(dist_alvo)) < 0.6:
            return (0.0, inter)

    score = float(inter_dist) * 2.0 + float(inter - inter_dist) * 0.5 + float(cod_match) * 5.0
    if tokens_alvo and tokens_alvo[0] in set_anuncio:
        score += 2.5
    cobertura = inter_dist / max(1, len(dist_alvo))
    score += cobertura * 3.0

    return (round(score, 4), inter)


MERCADO_PUBLICO_STATUS: dict = {"ultimo_status": None}


async def _buscar_mercado_publico_ml(nome_produto: str) -> dict | None:
    """Procura o produto no marketplace inteiro do ML (não só nos seus anúncios).
    Só aceita resultados que passam no match estrito; preço = mediana dos que batem."""
    tokens = [t for t in _tokens_lista(nome_produto) if t not in GENERICAS_MATCH][:7]
    if not tokens:
        tokens = _tokens_lista(nome_produto)[:7]
    if not tokens:
        return None
    try:
        st, data = await _ml_get_json(
            "https://api.mercadolibre.com/sites/MLB/search",
            params={"q": " ".join(tokens), "limit": 30},
        )
    except Exception as exc:
        MERCADO_PUBLICO_STATUS["ultimo_status"] = f"erro: {exc}"
        return None
    MERCADO_PUBLICO_STATUS["ultimo_status"] = st
    if st != 200 or not isinstance(data, dict):
        return None
    bons: list[tuple[float, dict]] = []
    for r in data.get("results") or []:
        if not isinstance(r, dict):
            continue
        sc, _ = _pontuar_titulo_ml(nome_produto, str(r.get("title") or ""))
        if sc > 0 and r.get("price") is not None:
            bons.append((sc, r))
    if not bons:
        return None
    bons.sort(key=lambda x: x[0], reverse=True)
    melhor = bons[0][1]
    precos = sorted(float(r["price"]) for _, r in bons if r.get("price"))
    if not precos:
        return None
    n = len(precos)
    mediana = precos[n // 2] if n % 2 else (precos[n // 2 - 1] + precos[n // 2]) / 2
    thumb = melhor.get("thumbnail") or ""
    if thumb.startswith("http://"):
        thumb = "https://" + thumb[len("http://"):]
    thumb = re.sub(r"-[IVOEF]\.(jpg|webp)$", r"-O.\1", thumb)
    return {
        "item_id": melhor.get("id"),
        "titulo": melhor.get("title"),
        "imagem": thumb or None,
        "preco": round(mediana, 2),
        "amostras": n,
    }


async def _buscar_dados_ml_produto(
    nome_produto: str,
    preco_compra: float = 0.0,
    ml_item_id: str | None = None,
    forcar_catalogo: bool = False,
    validar_vinculo: bool = False,
) -> dict:
    cat = _detectar_categoria(nome_produto)
    vinculo_descartado = False
    regra = _regra_por_categoria(cat)

    mlb_limpo = _normalizar_mlb_id(ml_item_id)
    if mlb_limpo:
        item_data = await _obter_item_ml_por_id(mlb_limpo)
        if isinstance(item_data, dict) and validar_vinculo:
            # vínculo feito automaticamente antes: confere se o título realmente bate com o produto
            sc, _ = _pontuar_titulo_ml(nome_produto, str(item_data.get("title") or ""))
            if sc <= 0:
                item_data = None
                vinculo_descartado = True
        if item_data is None and not validar_vinculo:
            # vínculo manual: NUNCA troca por outro anúncio; só avisa que não conseguiu ler agora
            return {"ok": False, "error": f"Não consegui ler o anúncio {mlb_limpo} agora (ML/autenticação). O vínculo foi mantido."}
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
        if score >= 6.0 and (score > melhor_score or (score == melhor_score and inter > melhor_inter)):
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

    pub = None
    if os.getenv("ML_BUSCA_PUBLICA", "false").lower() == "true":
        pub = await _buscar_mercado_publico_ml(nome_produto)
    if pub:
        preco_val = pub["preco"]
        ganho_estimado = round(
            preco_val - (preco_val * (regra["classico_pct"] / 100.0)) - regra["frete_padrao_calc"] - float(preco_compra or 0.0),
            2,
        )
        return {
            "ok": True,
            "origem": "mercado_publico",
            "vinculo_descartado": vinculo_descartado,
            "amostras": pub["amostras"],
            "item_id": pub["item_id"],
            "titulo_ml": pub["titulo"] or nome_produto,
            "imagem_ml": pub["imagem"],
            "preco_medio_ml": preco_val,
            "ganho_estimado_venda": ganho_estimado,
            "categoria_detectada": cat,
        }

    imagem_web = await _buscar_imagem_buscadores_alternativos(nome_produto)
    if imagem_web:
        return {
            "ok": True,
            "origem": "web",
            "vinculo_descartado": vinculo_descartado,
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
        "vinculo_descartado": vinculo_descartado,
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
    nome: str = ""
    quantidade: int = 1
    preco_compra: float
    divisao: str = "sem categoria"
    ml_item_id: str | None = None
    preco_ml: float | None = None       # preço no ML digitado (item sem código)
    por_fora: bool = False              # item vendido fora do ML
    valor_receber: float | None = None  # por fora: quanto vai receber por unidade
    imagem: str | None = None           # foto (data URL) opcional


class VendaLocalRequest(BaseModel):
    local: str
    item_id: str
    preco_venda: float
    unidades: int = 1


class TransferirRequest(BaseModel):
    local: str
    item_id: str
    quantidade: int = 1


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


class AtualizarRegistroVendaRequest(BaseModel):
    venda_id: str
    nome: str | None = None
    preco_compra: float | None = None
    preco_venda: float | None = None
    taxa: float | None = None
    unidades: int | None = None


class DesfazerVendaRequest(BaseModel):
    venda_id: str


class RemoverItemRequest(BaseModel):
    local: str
    item_id: str
    unidades: int | None = None  # se informado, remove só essas unidades (sem contar venda)


class AtualizarVendaItemRequest(BaseModel):
    local: str
    item_id: str
    preco_venda: float | None = None
    taxa: float | None = None


class AtualizarItemEstoqueRequest(BaseModel):
    local: str
    item_id: str
    nome: str | None = None
    quantidade: int | None = None
    preco_compra: float | None = None
    preco_medio_ml: float | None = None
    divisao: str | None = None
    ganho_estimado_venda: float | None = None
    imagem_ml: str | None = None
    ml_item_id: str | None = None
    recebo_ml: float | None = None  # quanto você recebe por unidade (valor do painel do ML); <=0 limpa


class SincronizarMlItemRequest(BaseModel):
    local: str
    item_id: str
    forcar_catalogo: bool = False


class SincronizarMlLocalRequest(BaseModel):
    local: str
    apenas_novos_ou_sem_dados: bool = True
    forcar_catalogo: bool = True


ULTIMA_ALTERACAO = 0.0
POS_DEPLOY_ATE = 0.0      # janela em que a instância nova ainda espera o flush final da antiga
REMOTO_TS_BASE = 0       # carimbo do backup do GitHub que esta instância adotou


def _salvar_estoque_sync(dados: dict):
    global ULTIMA_ALTERACAO
    dados["atualizado_em"] = int(time.time() * 1000)   # usado p/ nunca trocar dados novos por backup velho
    ULTIMA_ALTERACAO = time.time()
    ESTOQUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ESTOQUE_FILE.with_suffix(ESTOQUE_FILE.suffix + ".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ESTOQUE_FILE)


def _normalizar_dados_estoque(raw: dict) -> dict:
    canoas = raw.get("canoas") if isinstance(raw.get("canoas"), list) else []
    mgo = raw.get("mgo") if isinstance(raw.get("mgo"), list) else []

    for idx, item in enumerate(canoas):
        nome = str(item.get("nome") or "")
        div = _normalizar_divisao(item.get("divisao") or item.get("bloco_planilha"), nome)
        item["divisao"] = div
        item["bloco_planilha"] = div
        if not item.get("criado_em"):
            item["criado_em"] = idx + 1
        _recalcular_valores_venda(item)

    for idx, item in enumerate(mgo):
        nome = str(item.get("nome") or "")
        div = _normalizar_divisao(item.get("divisao") or item.get("bloco_planilha"), nome)
        item["divisao"] = div
        item["bloco_planilha"] = div
        if not item.get("criado_em"):
            item["criado_em"] = idx + 1
        _recalcular_valores_venda(item)

    vendas = raw.get("vendas")
    if not isinstance(vendas, list):
        # migração: itens já zerados viram registros de venda (1 unidade, preço que já estava salvo)
        vendas = []
        for loc, lista in (("canoas", canoas), ("mgo", mgo)):
            for it in lista:
                if int(it.get("quantidade") or 0) != 0:
                    continue
                if it.get("preco_venda") is None and (not it.get("vendido_em") or it.get("vendido_em") == it.get("criado_em")):
                    continue
                rec = _nova_venda(loc, it, 1, it.get("preco_venda"), it.get("taxa"), False, it.get("vendido_em"))
                rec["id"] = f"v_{it.get('id')}_mig"
                vendas.append(rec)

    out = {"canoas": canoas, "mgo": mgo, "vendas": vendas}
    for k in ("ml_vendas_desde", "ml_orders_registrados", "atualizado_em"):
        if raw.get(k) is not None:
            out[k] = raw[k]
    return out


def _nova_venda(local: str, item: dict, unidades: int, venda, taxa, estimado: bool, quando=None,
                taxa_site=None, taxa_envio=None) -> dict:
    rec = {
        "id": f"v_{uuid.uuid4().hex[:10]}",
        "local": local,
        "item_id": item.get("id"),
        "nome": item.get("nome"),
        "imagem_ml": item.get("imagem_ml"),
        "ml_item_id": item.get("ml_item_id"),
        "divisao": item.get("divisao"),
        "unidades": int(unidades),
        "preco_compra": round(float(item.get("preco_compra") or 0.0), 2),
        "preco_venda": round(float(venda), 2) if venda is not None else None,
        "taxa": round(float(taxa), 2) if taxa is not None else 0.0,
        "estimado": bool(estimado),
        "vendido_em": int(quando or time.time() * 1000),
    }
    if taxa_site is not None and taxa_envio is not None:
        rec["taxa_site"] = round(float(taxa_site), 2)
        rec["taxa_envio"] = round(float(taxa_envio), 2)
    return rec


def _carregar_estoque_sync() -> dict:
    padrao = {"canoas": [], "mgo": [], "vendas": []}
    if not ESTOQUE_FILE.exists():
        semente = BASE_DIR / "estoque_data.json"
        if semente.exists() and semente.resolve() != ESTOQUE_FILE.resolve():
            try:
                ESTOQUE_FILE.parent.mkdir(parents=True, exist_ok=True)
                ESTOQUE_FILE.write_text(semente.read_text(encoding="utf-8"), encoding="utf-8")
                print(f"[ESTOQUE] Disco vazio: copiei {semente} -> {ESTOQUE_FILE}", flush=True)
                raw = json.loads(ESTOQUE_FILE.read_text(encoding="utf-8"))
                return _normalizar_dados_estoque(raw if isinstance(raw, dict) else {})
            except Exception as e:
                print(f"[ESTOQUE] Falha ao semear: {e}", flush=True)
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
    if local_limpo not in ("canoas", "mgo"):
        return {"ok": False, "erro": "Local inválido. Use 'canoas' ou 'mgo'."}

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
        unidades_reais = atual - nova_qtd

        if preco_venda is not None:
            item["preco_venda"] = round(float(preco_venda), 2)
        if taxa is not None:
            item["taxa"] = round(float(taxa), 2)
        if nova_qtd == 0:
            item["vendido_em"] = int(time.time() * 1000)

        _recalcular_valores_venda(item)

        if unidades_reais > 0:
            # registra a venda (aparece na guia Vendidos). Sem preço informado: usa o preço que já estava
            # no item; se não tiver, estima pelo preço do anúncio no ML (marcado como estimado).
            estimado = False
            site_reg = None
            envio_reg = None
            venda_reg = preco_venda
            taxa_reg = taxa
            if venda_reg is None:
                if item.get("preco_venda") is not None:
                    venda_reg = item.get("preco_venda")
                    taxa_reg = taxa if taxa is not None else item.get("taxa")
                elif item.get("preco_medio_ml") is not None:
                    if item.get("recebo_ml") is not None:
                        # usa o "quanto recebo" do ML (nenhuma taxa é chutada)
                        venda_reg = float(item["preco_medio_ml"])
                        taxa_reg = round(max(0.0, venda_reg - float(item["recebo_ml"])), 2)
                        estimado = True
            dados.setdefault("vendas", []).append(
                _nova_venda(local_limpo, item, unidades_reais, venda_reg, taxa_reg, estimado,
                            taxa_site=site_reg, taxa_envio=envio_reg)
            )
        _recalcular_valores_venda(item)
        _salvar_estoque_sync(dados)
        return {"ok": True, "item": item, "sem_estoque": nova_qtd == 0}


async def _repor_estoque_item(local: str, item_id: str, unidades: int = 1) -> dict:
    local_limpo = (local or "").strip().lower()
    if local_limpo not in ("canoas", "mgo"):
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
    if local_limpo not in ("canoas", "mgo"):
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
                regs = [v for v in dados.get("vendas", []) if v.get("item_id") == item_id]
                if regs:
                    ult = max(regs, key=lambda v: int(v.get("vendido_em") or 0))
                    if preco_venda is not None:
                        ult["preco_venda"] = round(float(preco_venda), 2)
                        ult["estimado"] = False
                    if taxa is not None:
                        ult["taxa"] = round(float(taxa), 2)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item}
        return {"ok": False, "erro": "Produto não encontrado."}


async def _atualizar_item_estoque(dados_req: AtualizarItemEstoqueRequest) -> dict:
    local_limpo = (dados_req.local or "").strip().lower()
    if local_limpo not in ("canoas", "mgo"):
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
                    if not item.get("ml_item_id"):
                        item["preco_ml_manual"] = True
                    if dados_req.ganho_estimado_venda is None:
                        item["ganho_estimado_venda"] = None
                if dados_req.ganho_estimado_venda is not None:
                    item["ganho_estimado_venda"] = round(float(dados_req.ganho_estimado_venda), 2)
                if dados_req.imagem_ml is not None:
                    item["imagem_ml"] = _normalizar_url_imagem(dados_req.imagem_ml)
                    item["imagem_manual"] = bool(item["imagem_ml"])
                if dados_req.nome is not None and dados_req.nome.strip():
                    item["nome"] = dados_req.nome.strip()[:200]
                if dados_req.divisao is not None and dados_req.divisao.strip():
                    item["divisao"] = dados_req.divisao.strip().lower()
                    item.pop("bloco_planilha", None)
                if dados_req.recebo_ml is not None:
                    if float(dados_req.recebo_ml) > 0:
                        item["recebo_ml"] = round(float(dados_req.recebo_ml), 2)
                        item["recebo_origem"] = "manual"
                    else:
                        item["recebo_ml"] = None
                        item["recebo_origem"] = None
                if dados_req.ml_item_id is not None:
                    item["ml_item_id"] = _normalizar_mlb_id(dados_req.ml_item_id)
                    item["ml_vinculo_manual"] = bool(item["ml_item_id"])
                _recalcular_valores_venda(item)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item}
        return {"ok": False, "erro": "Produto não encontrado."}


async def _buscar_recebo_ml(mlb: str | None, preco=None) -> dict:
    """Quanto você recebe por unidade = preço - comissão (listing_prices) - frete que o vendedor paga
    (users/{id}/shipping_options/free?item_id=...). Fontes: documentação oficial da API do ML.
    Devolve também as respostas cruas (comissao_raw / frete_raw) para conferência."""
    out: dict = {"ok": False}
    mlb = _normalizar_mlb_id(mlb)
    if not mlb:
        out["erro"] = "sem código do anúncio"
        return out
    try:
        it = await _obter_item_ml_por_id(mlb)
        if not isinstance(it, dict):
            out["erro"] = "não consegui ler o anúncio"
            return out
        p = float(preco if preco is not None else (it.get("price") or 0))
        if p <= 0:
            out["erro"] = "anúncio sem preço"
            return out
        tipo = it.get("listing_type_id")
        ship = it.get("shipping") or {}
        params = {"price": p, "listing_type_id": tipo, "category_id": it.get("category_id")}
        if ship.get("logistic_type"):
            params["logistic_type"] = ship.get("logistic_type")
        st, lp = await _ml_get_json("https://api.mercadolibre.com/sites/MLB/listing_prices", params=params)
        out["comissao_status"] = st
        out["comissao_raw"] = lp
        if st != 200:
            out["erro"] = f"listing_prices respondeu {st}"
            return out
        if isinstance(lp, list):
            lp = next((x for x in lp if isinstance(x, dict) and x.get("listing_type_id") == tipo), lp[0] if lp else None)
        if not isinstance(lp, dict) or lp.get("sale_fee_amount") is None:
            out["erro"] = "listing_prices sem sale_fee_amount"
            return out
        comissao = float(lp["sale_fee_amount"])
        frete = 0.0
        if ship.get("free_shipping"):
            uid = await _ml_user_id_avisos()
            if not uid:
                out["erro"] = "ML sem autenticação"
                return out
            st2, fr = await _ml_get_json(
                f"https://api.mercadolibre.com/users/{uid}/shipping_options/free",
                params={"item_id": mlb},
            )
            out["frete_status"] = st2
            out["frete_raw"] = fr
            if st2 != 200 or not isinstance(fr, dict):
                out["erro"] = f"shipping_options/free respondeu {st2}"
                return out
            try:
                frete = float(((fr.get("coverage") or {}).get("all_country") or {}).get("list_cost"))
            except (TypeError, ValueError):
                out["erro"] = "shipping_options/free sem list_cost"
                return out
        recebo = round(p - comissao - frete, 2)
        if not (0 < recebo < p):
            out["erro"] = f"resultado fora do esperado ({recebo})"
            return out
        out.update({"ok": True, "preco": p, "comissao": round(comissao, 2), "frete": round(frete, 2), "recebo": recebo})
        return out
    except Exception as exc:
        out["erro"] = f"exceção: {exc}"
        return out


async def _sincronizar_item_ml(local: str, item_id: str, forcar_catalogo: bool = False) -> dict:
    local_limpo = (local or "").strip().lower()
    if local_limpo not in ("canoas", "mgo"):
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
        if alvo.get("por_fora") or (alvo.get("preco_ml_manual") and not mlb_vinculado):
            return {"ok": True, "item": alvo, "ml": {"origem": "manual"}}
        vinculo_manual = bool(alvo.get("ml_vinculo_manual"))
        recebo_manual = alvo.get("recebo_origem") == "manual"

    consulta_ml = await _buscar_dados_ml_produto(
        nome_item,
        preco_compra=compra_item,
        ml_item_id=mlb_vinculado,
        forcar_catalogo=forcar_catalogo,
        validar_vinculo=bool(mlb_vinculado) and not vinculo_manual,
    )
    if not consulta_ml.get("ok"):
        return consulta_ml

    recebo_api = None
    if (
        not recebo_manual
        and consulta_ml.get("origem") in ("vinculo_mlb", "catalogo_ativo")
        and consulta_ml.get("item_id")
    ):
        r_api = await _buscar_recebo_ml(consulta_ml.get("item_id"), consulta_ml.get("preco_medio_ml"))
        if r_api.get("ok"):
            recebo_api = r_api["recebo"]

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        for item in dados[local_limpo]:
            if item.get("id") == item_id:
                item["ml_ultima_tentativa"] = int(time.time())
                if item.get("recebo_origem") != "manual":
                    if recebo_api is not None:
                        item["recebo_ml"] = recebo_api
                        item["recebo_origem"] = "api"
                    elif item.get("recebo_origem") == "api":
                        item["recebo_ml"] = None
                        item["recebo_origem"] = None
                if consulta_ml.get("origem") in ("vinculo_mlb", "catalogo_ativo", "mercado_publico"):
                    item["ml_validado_v2"] = True
                if consulta_ml.get("vinculo_descartado") and not item.get("ml_vinculo_manual"):
                    # vínculo automático errado: limpa tudo que veio dele
                    item["ml_item_id"] = None
                    item["imagem_ml"] = None
                    item["preco_medio_ml"] = None
                    item["ganho_estimado_venda"] = None
                if consulta_ml.get("item_id") and not item.get("ml_vinculo_manual"):
                    item["ml_item_id"] = consulta_ml["item_id"]
                if consulta_ml.get("origem") == "web" and consulta_ml.get("vinculo_descartado"):
                    item["imagem_ml"] = consulta_ml.get("imagem_ml")
                if consulta_ml.get("origem") in ("vinculo_mlb", "catalogo_ativo", "mercado_publico"):
                    item["preco_medio_ml"] = consulta_ml.get("preco_medio_ml")
                    item["ganho_estimado_venda"] = consulta_ml.get("ganho_estimado_venda")
                    if consulta_ml.get("imagem_ml") and not item.get("imagem_manual"):
                        item["imagem_ml"] = consulta_ml.get("imagem_ml")
                elif consulta_ml.get("origem") == "web":
                    if not item.get("imagem_ml") and consulta_ml.get("imagem_ml"):
                        item["imagem_ml"] = consulta_ml.get("imagem_ml")
                _recalcular_valores_venda(item)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item, "ml": consulta_ml}

    return {"ok": False, "error": "Produto não encontrado após busca."}


async def _sincronizar_local_ml(
    local: str,
    apenas_novos_ou_sem_dados: bool = True,
    forcar_catalogo: bool = True,
    intervalo_minimo_s: int = 0,
) -> dict:
    local_limpo = (local or "").strip().lower()
    if local_limpo not in ("canoas", "mgo"):
        return {"ok": False, "error": "Local inválido."}

    # Carrega o catálogo completo uma única vez com paginação e delay
    await _carregar_catalogo_ativo_ml(forcar_atualizar=forcar_catalogo)

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        candidatos = []
        ignorados = 0
        agora_ts = int(time.time())
        for item in dados[local_limpo]:
            # vínculo automático antigo ainda não conferido com o match estrito (vale p/ vendidos também)
            revalidar = bool(
                item.get("ml_item_id")
                and not item.get("ml_vinculo_manual")
                and not item.get("ml_validado_v2")
            )
            if item.get("por_fora") or (item.get("preco_ml_manual") and not item.get("ml_item_id")):
                continue
            if int(item.get("quantidade") or 0) <= 0 and not revalidar:
                continue
            ja_tem_dados = bool(
                item.get("ml_item_id")
                or item.get("imagem_ml")
                or item.get("preco_medio_ml") is not None
            )
            precisa_recebo = bool(
                item.get("ml_item_id")
                and item.get("recebo_ml") is None
                and item.get("recebo_origem") is None
            )
            if apenas_novos_ou_sem_dados and ja_tem_dados and not revalidar and not precisa_recebo:
                ignorados += 1
                continue
            ult = int(item.get("ml_ultima_tentativa") or 0)
            if intervalo_minimo_s and not revalidar and (agora_ts - ult) < intervalo_minimo_s:
                ignorados += 1
                continue
            candidatos.append((0 if revalidar else 1, ult, item.get("id")))
        candidatos.sort()
        candidatos = [c[2] for c in candidatos]

    lote = candidatos[:15]
    atualizados = 0
    sem_match = 0
    for item_id in lote:
        res = await _sincronizar_item_ml(local_limpo, item_id, forcar_catalogo=False)
        if res.get("ok"):
            origem = (res.get("ml") or {}).get("origem")
            if origem in ("vinculo_mlb", "catalogo_ativo", "mercado_publico", "web"):
                atualizados += 1
            else:
                sem_match += 1
        else:
            sem_match += 1

    return {
        "ok": True,
        "processados": len(lote),
        "atualizados": atualizados,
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
            filtradas.append({
                "titulo": titulo,
                **calc,
            })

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
            await client.post(
                url,
                data=data,
                files={"photo": ("oferta.jpg", foto_bytes, "image/jpeg")},
            )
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


OFERTA_ML_STATUS: dict = {"ultimo": None}


def _nome_da_oferta(texto: str) -> str:
    """Pega o nome do produto da mensagem da oferta: ignora títulos de chamada ("OFERTA RELÂMPAGO"),
    links, preços e emojis, e fica com a primeira linha que parece um nome de produto."""
    chamadas = re.compile(r"\b(oferta|ofertas|promo[cç][aã]o|rel[aâ]mpago|cupom|desconto|imperd[ií]vel|corre|aproveite|"
                          r"frete|link|compre|comprar|clique|gr[aá]tis|lan[cç]amento|queda de pre[cç]o|achadinho|"
                          r"menor pre[cç]o|hist[oó]rico|parcelado|[aà] vista|pix)\b", re.IGNORECASE)
    candidatas: list[str] = []
    for linha in (texto or "").splitlines():
        t = re.sub(r"https?://\S+", " ", linha)
        t = re.sub(r"R\$\s*[0-9][0-9.,]*", " ", t)
        t = re.sub(r"[*_`~\[\]()|>#]", " ", t)
        t = re.sub(r"[^\w\s\-\"'/.,+%]", " ", t, flags=re.UNICODE)   # tira emojis e símbolos
        t = re.sub(r"\s+", " ", t).strip(" -.,:;")
        if len(t) >= 8 and re.search(r"[A-Za-zÀ-ÿ]{3,}", t):
            candidatas.append(t[:140])
    for t in candidatas:
        if len(t.split()) >= 3 and not chamadas.search(t):
            return t
    for t in candidatas:
        if len(t.split()) >= 3:
            return chamadas.sub(" ", t).strip()[:140] or t
    return max(candidatas, key=len, default="")


BUSCA_ML_BLOQUEADA = {"ate": 0.0}   # /sites/MLB/search respondeu 401/403: usa o catálogo por um tempo


async def _pesquisar_ml_catalogo(consulta: str) -> list[dict]:
    """Plano B quando a busca pública do ML dá 403: catálogo oficial.
    GET /products/search?status=active&site_id=MLB&q=... (até 5 produtos) e, para cada um,
    GET /products/{id} -> buy_box_winner (publicação que ganha a página: price, item_id, category_id, shipping).
    Devolve no mesmo formato da busca normal. Só cobre produtos que existem no catálogo do ML."""
    st, data = await _sim_get("https://api.mercadolibre.com/products/search",
                              {"status": "active", "site_id": "MLB", "q": consulta, "limit": 5})
    OFERTA_ML_STATUS["ultimo"] = st
    OFERTA_ML_STATUS["corpo"] = "" if st == 200 else str(data)[:140]
    if st != 200 or not isinstance(data, dict):
        return []
    achados: list[dict] = []
    for prod in (data.get("results") or [])[:5]:
        pid = prod.get("id") if isinstance(prod, dict) else None
        if not pid:
            continue
        ps, pd = await _sim_get(f"https://api.mercadolibre.com/products/{pid}")
        if ps != 200 or not isinstance(pd, dict):
            continue
        bb = pd.get("buy_box_winner") or {}
        if not isinstance(bb, dict) or not bb.get("price"):
            continue
        achados.append({"id": bb.get("item_id"), "price": bb.get("price"), "title": pd.get("name") or prod.get("name"),
                        "permalink": pd.get("permalink"), "category_id": bb.get("category_id"),
                        "shipping": bb.get("shipping") or {}})
    OFERTA_ML_STATUS["ultimo"] = 200
    return achados


async def _pesquisar_ml_oferta(consulta: str) -> list[dict]:
    """Primeiros 5 resultados (sem anúncios patrocinados) com preço. Busca pública do ML; se ela der
    401/403, passa a usar o catálogo (products/search + buy_box_winner) por 6 horas."""
    if time.time() < BUSCA_ML_BLOQUEADA["ate"]:
        try:
            return await _pesquisar_ml_catalogo(consulta)
        except Exception as exc:
            OFERTA_ML_STATUS["ultimo"] = f"erro: {exc}"
            return []
    params = {"q": consulta, "limit": 10}
    st, data = 0, None
    try:
        st, data = await _sim_get("https://api.mercadolibre.com/sites/MLB/search", params)
    except Exception as exc:
        OFERTA_ML_STATUS["ultimo"] = f"erro: {exc}"
    OFERTA_ML_STATUS["ultimo"] = st
    OFERTA_ML_STATUS["corpo"] = "" if st == 200 else str(data)[:140]
    if st in (401, 403):
        BUSCA_ML_BLOQUEADA["ate"] = time.time() + 6 * 3600
        try:
            return await _pesquisar_ml_catalogo(consulta)
        except Exception as exc:
            OFERTA_ML_STATUS["ultimo"] = f"erro: {exc}"
            return []
    if st != 200 or not isinstance(data, dict):
        return []
    itens = [r for r in (data.get("results") or []) if isinstance(r, dict) and r.get("price")]
    return itens[:5]


async def _comparar_com_ml(nome: str) -> dict | None:
    """Pesquisa o nome inteiro; se nada voltar, vai encurtando (7, 5 e 4 primeiras palavras)."""
    palavras = nome.split()
    tentativas: list[str] = [" ".join(palavras)]
    for n in (7, 5, 4):
        if len(palavras) > n:
            t = " ".join(palavras[:n])
            if t not in tentativas:
                tentativas.append(t)
    for idx, consulta in enumerate(tentativas, 1):
        res = await _pesquisar_ml_oferta(consulta)
        if res:
            menor = min(res, key=lambda r: float(r["price"]))
            return {"preco": round(float(menor["price"]), 2), "titulo": menor.get("title"),
                    "link": menor.get("permalink"), "consulta": consulta, "tentativa": idx, "amostras": len(res),
                    "item_id": menor.get("id"), "categoria": menor.get("category_id"),
                    "frete_gratis": bool((menor.get("shipping") or {}).get("free_shipping"))}
        if OFERTA_ML_STATUS.get("ultimo") not in (200,):
            break   # erro de acesso (403/etc.): encurtar o nome não adianta
    return None


OFERTAS_LOCK = asyncio.Lock()          # uma oferta por vez
_ML_SIM_LOCK = asyncio.Lock()          # uma chamada de simulação por vez
_ML_SIM_ULTIMA = {"t": 0.0}
SIM_STATUS: dict = {"ultimo": None}
ML_SIM_INTERVALO = float(os.getenv("ML_SIM_INTERVALO_S", "2") or 2)       # pausa entre chamadas da simulação
OFERTAS_INTERVALO = float(os.getenv("OFERTAS_INTERVALO_S", "3") or 3)     # pausa entre uma oferta e a próxima


async def _sim_get(url: str, params: dict | None = None) -> tuple[int, dict | list]:
    """GET na API do ML com pausa mínima entre chamadas (nunca em rajada)."""
    async with _ML_SIM_LOCK:
        espera = ML_SIM_INTERVALO - (time.time() - _ML_SIM_ULTIMA["t"])
        if espera > 0:
            await asyncio.sleep(espera)
        try:
            return await _ml_get_json(url, params=params)
        finally:
            _ML_SIM_ULTIMA["t"] = time.time()


async def _simular_venda_ml(preco_venda: float, comp: dict | None, debug: dict | None = None) -> dict | None:
    """Simula a venda pela API do ML (documentação oficial), no máximo 3 chamadas por oferta aprovada:
    1) frete pago pelo vendedor: GET /users/{id}/shipping_options/free com verbose=true, item_price,
       listing_type_id, mode=me2, logistic_type, condition=new, free_shipping=true e item_id (do anúncio de
       referência). Se o ML não aceitar, tenta com as dimensões do anúncio (GET /items/{id} -> shipping.dimensions).
       Com verbose=true o list_cost já vem com o desconto do vendedor (rate/promoted_amount mostram o desconto);
    2) comissão: GET /sites/MLB/listing_prices com price, category_id, listing_type_id, shipping_mode,
       logistic_type e billable_weight (sem eles o fixed_fee não bate com o cobrado)."""
    if not comp or not preco_venda:
        return None
    tipo = os.getenv("ML_SIM_TIPO", "gold_special")
    logistica = os.getenv("ML_SIM_LOGISTICA", "xd_drop_off")
    out: dict = {"preco": round(float(preco_venda), 2), "tipo": tipo, "logistica": logistica}
    dbg = debug if debug is not None else {}
    try:
        peso = None
        uid = await _ml_user_id_avisos()
        base = {"item_price": preco_venda, "listing_type_id": tipo, "mode": "me2", "logistic_type": logistica,
                "condition": "new", "free_shipping": "true", "verbose": "true"}
        if comp.get("categoria"):
            base["category_id"] = comp["categoria"]

        def _ler(st_, fr_):
            cov = (fr_.get("coverage") or {}).get("all_country") or {} if isinstance(fr_, dict) else {}
            try:
                custo = float(cov.get("list_cost"))
            except (TypeError, ValueError):
                return None
            if st_ != 200 or custo <= 0:
                return None
            desc = (fr_.get("coverage") or {}).get("discount") or cov.get("discount") or {}
            return custo, cov.get("billable_weight"), (desc.get("rate") if isinstance(desc, dict) else None)

        if uid and comp.get("item_id"):
            url_f = f"https://api.mercadolibre.com/users/{uid}/shipping_options/free"
            st2, fr = await _sim_get(url_f, {**base, "item_id": comp["item_id"]})
            dbg["frete_item_id"] = [st2, fr]
            SIM_STATUS["ultimo"] = f"frete {st2}"
            r = _ler(st2, fr)
            if not r:
                # plano B: dimensões do anúncio de referência
                sti, it = await _sim_get(f"https://api.mercadolibre.com/items/{comp['item_id']}")
                dims = ((it.get("shipping") or {}).get("dimensions") if isinstance(it, dict) else None)
                dbg["item_dimensoes"] = [sti, dims]
                if dims:
                    st3, fr3 = await _sim_get(url_f, {**base, "dimensions": dims})
                    dbg["frete_dimensoes"] = [st3, fr3]
                    r = _ler(st3, fr3)
                    if not r:
                        st2, fr = st3, fr3
            if r:
                out["frete"] = round(r[0], 2)
                peso = r[1]
                if r[2]:
                    out["desconto_frete"] = r[2]
            else:
                out["frete_erro"] = f"ML respondeu {st2}: {str(fr)[:90]}"
        else:
            out["frete_erro"] = "sem autenticação ou sem anúncio de referência"
        params = {"price": preco_venda, "listing_type_id": tipo, "shipping_mode": "me2", "logistic_type": logistica}
        if comp.get("categoria"):
            params["category_id"] = comp["categoria"]
        if peso:
            params["billable_weight"] = peso
        st, lp = await _sim_get("https://api.mercadolibre.com/sites/MLB/listing_prices", params)
        dbg["listing_prices"] = [st, lp]
        SIM_STATUS["ultimo"] = f"listing_prices {st}"
        if isinstance(lp, list):
            lp = next((x for x in lp if isinstance(x, dict) and x.get("listing_type_id") == tipo), lp[0] if lp else None)
        if st != 200 or not isinstance(lp, dict) or lp.get("sale_fee_amount") is None:
            out["erro"] = f"comissão indisponível (ML respondeu {st})"
            return out
        out["comissao"] = round(float(lp["sale_fee_amount"]), 2)
        return out
    except Exception as exc:
        out["erro"] = f"erro: {exc}"
        return out


def _msg_simulacao_ml(preco_oferta: float, sim: dict | None) -> str:
    if not sim:
        return ""
    if sim.get("erro"):
        return f"\n🧮 Simulação de venda: {sim['erro']}"
    nome_tipo = "Clássico" if sim.get("tipo") == "gold_special" else ("Premium" if sim.get("tipo") == "gold_pro" else sim.get("tipo"))
    txt = f"\n\n🧮 Simulação de venda a {_brl(sim['preco'])} ({nome_tipo})\n💸 Comissão ML: {_brl(sim['comissao'])}"
    if sim.get("frete_erro"):
        txt += f"\n🚚 Frete: não consegui calcular ({sim['frete_erro']})"
        recebe = sim["preco"] - sim["comissao"]
        txt += f"\n✅ Você recebe (sem frete): {_brl(recebe)}"
    else:
        frete = sim.get("frete") or 0.0
        txt += f"\n🚚 Frete (você paga): {_brl(frete)}" + (f" (já com {sim['desconto_frete']*100:.0f}% de desconto)" if sim.get("desconto_frete") else "")
        recebe = sim["preco"] - sim["comissao"] - frete
        txt += f"\n✅ Você recebe: {_brl(recebe)}"
    lucro = recebe - preco_oferta
    pct = (lucro / preco_oferta * 100.0) if preco_oferta else 0.0
    sinal = "+" if lucro >= 0 else "-"
    txt += f"\n📦 Lucro estimado: {sinal}{_brl(abs(lucro))} ({sinal}{abs(pct):.1f}% sobre o custo da oferta)"
    return txt


def _msg_comparacao_ml(preco_oferta: float, comp: dict | None) -> str:
    if not comp:
        return (f"📊 Comparação com o ML: indisponível (não achei resultado"
                f"{'' if OFERTA_ML_STATUS.get('ultimo') in (None, 200) else ', ML respondeu ' + str(OFERTA_ML_STATUS.get('ultimo')) + ': ' + str(OFERTA_ML_STATUS.get('corpo') or '')}).\n"
                f"💰 Preço da oferta: {_brl(preco_oferta)}")
    dif = comp["preco"] - preco_oferta
    pct = (dif / preco_oferta * 100.0) if preco_oferta else 0.0
    sinal = "+" if dif >= 0 else "-"
    txt = (
        "📊 Comparação com o Mercado Livre\n"
        f"💰 Oferta: {_brl(preco_oferta)}\n"
        f"🛒 No ML (menor dos {comp['amostras']} primeiros): {_brl(comp['preco'])}\n"
        f"📈 Diferença: {sinal}{_brl(abs(dif))} ({sinal}{abs(pct):.1f}% sobre o preço da oferta)"
        + ("" if dif >= 0 else "\n⚠️ No ML está mais barato que a oferta")
        + f"\n🔎 Busca: \"{comp['consulta']}\""
        + (f" (tentativa {comp['tentativa']})" if comp["tentativa"] > 1 else "")
        + f"\n{comp.get('titulo') or ''}"
    )
    if comp.get("link"):
        txt += f"\n{comp['link']}"
    return txt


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
        async with OFERTAS_LOCK:     # uma oferta por vez, com pausa entre elas
            comparar = os.getenv("ML_COMPARAR_OFERTAS", "true").lower() == "true"
            simular = os.getenv("ML_SIMULAR_VENDA", "true").lower() == "true"
            comp = None
            sim = None
            if comparar:
                try:
                    nome_of = _nome_da_oferta(texto_limpo)
                    if nome_of:
                        comp = await asyncio.wait_for(_comparar_com_ml(nome_of), timeout=70)
                except Exception as exc:
                    OFERTA_ML_STATUS["ultimo"] = f"erro: {exc}"
                if comp and simular:
                    try:
                        sim = await asyncio.wait_for(_simular_venda_ml(comp["preco"], comp), timeout=30)
                    except Exception as exc:
                        sim = {"erro": f"erro: {exc}"}
            await _enviar_telegram(destino_alerta, texto_limpo, foto_bytes=foto_bytes)
            if comparar:
                await asyncio.sleep(1.5)
                await _enviar_telegram(destino_alerta,
                                       _msg_comparacao_ml(oferta["preco_atual"], comp) + _msg_simulacao_ml(oferta["preco_atual"], sim))
            await asyncio.sleep(OFERTAS_INTERVALO)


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


# ------------------------------------------------------------------
# AVISOS NO TELEGRAM: vendas, entregas do dia (06h), disputas e perguntas
# ------------------------------------------------------------------
AVISOS_STATE_FILE = ESTOQUE_FILE.parent / "ml_avisos_state.json"
AVISOS_STATUS: dict = {}
try:
    from zoneinfo import ZoneInfo
    TZ_AVISOS = ZoneInfo(os.getenv("AVISOS_TZ", "America/Sao_Paulo"))
except Exception:
    TZ_AVISOS = timezone(timedelta(hours=-3))


def _avisos_ler() -> dict:
    try:
        raw = json.loads(AVISOS_STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except Exception:
        pass
    return {}


def _avisos_salvar(estado: dict):
    for k in ("orders_vistos", "claims_vistos", "questions_vistas"):
        lista = estado.get(k)
        if isinstance(lista, list) and len(lista) > 600:
            estado[k] = lista[-600:]
    AVISOS_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = AVISOS_STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, AVISOS_STATE_FILE)


async def _ml_user_id_avisos() -> str | None:
    ml = TOKENS.get("ml") or _carregar_ml_tokens_sync()
    uid = ml.get("user_id") if isinstance(ml, dict) else None
    if uid:
        return str(uid)
    st, me = await _ml_get_json("https://api.mercadolibre.com/users/me")
    if st == 200 and isinstance(me, dict) and me.get("id"):
        return str(me["id"])
    return None


def _brl(v) -> str:
    try:
        return f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "R$ -"


def _titulo_pedido(o: dict) -> str:
    partes = []
    for it in o.get("order_items") or []:
        t = ((it.get("item") or {}).get("title")) or "Produto"
        partes.append(f"{t} x{it.get('quantity') or 1}")
    return " + ".join(partes) or "Produto"


async def _registrar_venda_ml(o: dict, resultado: dict | None = None, baixar: bool = True) -> list[str]:
    """Venda detectada pela API do ML: baixa o estoque e grava em Vendidos com preço e taxa REAIS.
    Se você já tinha dado '-1 (venda)' à mão para esse item nos últimos 3 dias, esse registro é
    reescrito com os valores da API (sem baixar o estoque de novo)."""
    notas: list[str] = []
    if resultado is not None:
        resultado["completo"] = True
    oid = str(o.get("id"))
    itens = [oi for oi in (o.get("order_items") or []) if isinstance(oi, dict)]
    total_un = sum(int(oi.get("quantity") or 1) for oi in itens) or 1

    frete_vendedor = 0.0
    ship_id = (o.get("shipping") or {}).get("id")
    if ship_id:
        try:
            st, c = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{ship_id}/costs")
            if st == 200 and isinstance(c, dict):
                for snd in c.get("senders") or []:
                    frete_vendedor += float((snd or {}).get("cost") or 0.0)
        except Exception:
            pass

    for oi in itens:
        mlb = _normalizar_mlb_id(str((oi.get("item") or {}).get("id") or ""))
        qtd = max(1, int(oi.get("quantity") or 1))
        preco = round(float(oi.get("unit_price") or 0.0), 2)
        site_un = round(float(oi.get("sale_fee") or 0.0), 2)
        envio_un = round(frete_vendedor / total_un, 2)
        taxa_un = round(site_un + envio_un, 2)
        async with ESTOQUE_LOCK:
            dados = _carregar_estoque_sync()
            alvo = None
            loc_alvo = None
            for loc in ("canoas", "mgo"):
                cands = [it for it in dados[loc] if mlb and it.get("ml_item_id") == mlb]
                cands.sort(key=lambda it: int(it.get("quantidade") or 0), reverse=True)
                if cands:
                    alvo, loc_alvo = cands[0], loc
                    if int(cands[0].get("quantidade") or 0) > 0:
                        break
            if alvo is None:
                # plano B: mesmo título (exato, sem acento/pontuação) quando o código não bate
                tit = _norm_titulo_venda((oi.get("item") or {}).get("title"))
                if tit:
                    for loc in ("canoas", "mgo"):
                        cands = [it for it in dados[loc] if _norm_titulo_venda(it.get("nome")) == tit]
                        cands.sort(key=lambda it: int(it.get("quantidade") or 0), reverse=True)
                        if cands:
                            alvo, loc_alvo = cands[0], loc
                            if int(cands[0].get("quantidade") or 0) > 0:
                                break
            if alvo is None:
                notas.append(f"⚠️ Não achei {mlb or 'o anúncio'} no estoque, venda não registrada na guia Vendidos.")
                if resultado is not None:
                    resultado["completo"] = False
                continue
            if any(v.get("api_order_id") == oid and v.get("item_id") == alvo.get("id") for v in dados.get("vendas", [])):
                continue
            agora_ms = int(time.time() * 1000)
            manual = None
            for v in dados.get("vendas", []):
                if (
                    v.get("item_id") == alvo.get("id")
                    and not v.get("api_order_id")
                    and agora_ms - int(v.get("vendido_em") or 0) < 3 * 24 * 3600 * 1000
                ):
                    manual = v
            if manual is not None:
                manual.update({"preco_venda": preco, "taxa": taxa_un, "taxa_site": site_un, "taxa_envio": envio_un,
                               "unidades": qtd, "estimado": False, "api_order_id": oid})
                notas.append("🔁 Venda manual que você tinha lançado foi atualizada com os valores reais do ML.")
            else:
                atual = int(alvo.get("quantidade") or 0)
                if baixar:
                    alvo["quantidade"] = max(0, atual - qtd)
                    if alvo["quantidade"] == 0:
                        alvo["vendido_em"] = agora_ms
                rec = _nova_venda(loc_alvo, alvo, qtd, preco, taxa_un, False, taxa_site=site_un, taxa_envio=envio_un)
                rec["api_order_id"] = oid
                dados.setdefault("vendas", []).append(rec)
                nome_loc = "Montenegro" if loc_alvo == "mgo" else "Canoas"
                notas.append(f"📦 Estoque {nome_loc}: -{qtd} (restam {alvo['quantidade']})" if baixar else f"📦 Venda importada ({nome_loc}), estoque não alterado")
            _recalcular_valores_venda(alvo)
            _salvar_estoque_sync(dados)
            notas.append(
                f"Vendido por {_brl(preco)} | Recebido {_brl(preco - taxa_un)} "
                f"| Lucro/un: {_brl(preco - taxa_un - float(alvo.get('preco_compra') or 0))}"
            )
    return notas


def _norm_titulo_venda(t) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.findall(r"[a-z0-9]+", t))


async def _marcar_pedido_registrado(oid: str):
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        lst = [str(x) for x in d.get("ml_orders_registrados", [])]
        if oid not in lst:
            lst.append(oid)
        d["ml_orders_registrados"] = lst[-1000:]
        _salvar_estoque_sync(d)


async def _buscar_pedidos_ml(uid: str, paginas: int = 2) -> tuple[int, list]:
    pedidos: list = []
    st = 0
    for pg in range(paginas):
        st, data = await _ml_get_json(
            "https://api.mercadolibre.com/orders/search",
            params={"seller": uid, "sort": "date_desc", "limit": 50, "offset": pg * 50},
        )
        if st != 200 or not isinstance(data, dict):
            break
        lote = [o for o in (data.get("results") or []) if isinstance(o, dict)]
        pedidos += lote
        if len(lote) < 50:
            break
    return st, pedidos


def _ms_pedido(o: dict) -> int | None:
    try:
        txt = str(o.get("date_created") or o.get("date_closed") or "")
        return int(datetime.fromisoformat(txt.replace("Z", "+00:00")).timestamp() * 1000)
    except Exception:
        return None


async def _avisos_checar_vendas(estado: dict, uid: str, destino: str | None):
    """Registra em Vendidos TODA venda paga do ML feita depois da ativação (mesmo se o servidor ficou
    fora do ar ou o Telegram não está configurado) e avisa no Telegram se possível."""
    pedidos = []
    for off in (0, 50):
        st, data = await _ml_get_json(
            "https://api.mercadolibre.com/orders/search",
            params={"seller": uid, "sort": "date_desc", "limit": 50, "offset": off},
        )
        AVISOS_STATUS["vendas"] = st
        if st != 200 or not isinstance(data, dict):
            if off == 0:
                return
            break
        lote = [o for o in (data.get("results") or []) if isinstance(o, dict)]
        pedidos += lote
        if len(lote) < 50:
            break
    agora_ms = int(time.time() * 1000)
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        if d.get("ml_vendas_desde") is None:
            d["ml_vendas_desde"] = agora_ms   # vendas anteriores a isso já foram tratadas à mão
            _salvar_estoque_sync(d)
        desde = int(d["ml_vendas_desde"])
        registrados = set(str(x) for x in d.get("ml_orders_registrados", []))
        registrados |= {str(v.get("api_order_id")) for v in d.get("vendas", []) if v.get("api_order_id")}
    vistos = set(str(x) for x in estado.get("orders_vistos", []))
    sem_match = set(str(x) for x in estado.get("orders_sem_match", []))
    for o in reversed(pedidos):
        oid = str(o.get("id"))
        if str(o.get("status")) not in ("paid", "confirmed"):
            continue
        ms = _ms_pedido(o)
        antigo = ms is not None and ms < desde
        if antigo and ms < desde - 2 * 86400000:
            vistos.add(oid)
            continue
        if oid in registrados:
            continue
        res: dict = {}
        try:
            # vendas de até 2 dias ANTES da ativação entram em Vendidos sem mexer no estoque
            notas = await _registrar_venda_ml(o, res, baixar=not antigo)
        except Exception as exc:
            notas = [f"(não consegui registrar na guia Vendidos: {exc})"]
            res["completo"] = False
        if res.get("completo"):
            async with ESTOQUE_LOCK:
                d = _carregar_estoque_sync()
                lst = [str(x) for x in d.get("ml_orders_registrados", [])]
                lst.append(oid)
                d["ml_orders_registrados"] = lst[-1000:]
                _salvar_estoque_sync(d)
            registrados.add(oid)
            sem_match.discard(oid)
        elif oid in sem_match:
            continue   # já avisei que não achei; tento de novo em silêncio
        else:
            sem_match.add(oid)
        if oid in vistos and res.get("completo"):
            continue
        vistos.add(oid)
        if destino and TELEGRAM_BOT_TOKEN and not antigo:
            msg = (
                "💰 VENDA no Mercado Livre!\n"
                f"{_titulo_pedido(o)}\n"
                f"Total: {_brl(o.get('total_amount'))}\n"
                f"Pedido #{oid}"
            )
            if notas:
                msg += "\n" + "\n".join(notas)
            await _enviar_telegram(destino, msg)
    estado["orders_vistos"] = list(vistos)
    estado["orders_sem_match"] = list(sem_match)[-200:]
    AVISOS_STATUS["vendas_ultima_checagem"] = int(time.time())
    AVISOS_STATUS["vendas_sem_item_no_estoque"] = len(sem_match)


async def _avisos_checar_novos_anuncios(estado: dict, uid: str, destino: str):
    ids: list[str] = []
    offset = 0
    for _ in range(10):
        st, d = await _ml_get_json(
            f"https://api.mercadolibre.com/users/{uid}/items/search",
            params={"status": "active", "limit": 50, "offset": offset},
        )
        AVISOS_STATUS["anuncios"] = st
        if st != 200 or not isinstance(d, dict):
            return
        res = d.get("results") or []
        ids += [str(x) for x in res if x]
        total = int((d.get("paging") or {}).get("total") or 0)
        offset += 50
        if offset >= total or len(res) < 50:
            break
        await asyncio.sleep(0.2)
    if not ids:
        return
    primeiro = "anuncios_vistos" not in estado
    vistos = set(str(x) for x in estado.get("anuncios_vistos", []))
    novos = [i for i in ids if i not in vistos]
    if not primeiro:
        for i in novos[:10]:
            it = await _obter_item_ml_por_id(i)
            titulo = (it or {}).get("title") or i
            preco = (it or {}).get("price")
            codigo = i.replace("MLB", "")
            fotos = (it or {}).get("pictures") or []
            foto = (fotos[0].get("secure_url") if fotos and isinstance(fotos[0], dict) else None) or (it or {}).get("thumbnail")
            lista_novos = estado.setdefault("novos_anuncios", [])
            lista_novos.append({
                "id": i, "codigo": codigo, "titulo": titulo, "preco": preco,
                "imagem": _normalizar_url_imagem(foto), "quando": int(time.time() * 1000),
            })
            estado["novos_anuncios"] = lista_novos[-30:]
            await _enviar_telegram(
                destino,
                f"🆕 Novo anúncio no seu catálogo do ML:\n{titulo}\n{_brl(preco)}\nCódigo da venda: {codigo}\n"
                "Adicione no estoque pelo painel.",
            )
    estado["anuncios_vistos"] = list(vistos | set(ids))


async def _avisos_checar_disputas(estado: dict, uid: str, destino: str):
    st, data = await _ml_get_json(
        "https://api.mercadolibre.com/post-purchase/v1/claims/search",
        params={"status": "opened", "limit": 30},
    )
    AVISOS_STATUS["disputas"] = st
    if st != 200 or not isinstance(data, dict):
        return
    claims = [c for c in (data.get("data") or data.get("results") or []) if isinstance(c, dict)]
    primeiro = "claims_vistos" not in estado
    vistos = set(str(x) for x in estado.get("claims_vistos", []))
    for c in claims:
        cid = str(c.get("id"))
        if cid in vistos:
            continue
        vistos.add(cid)
        if primeiro:
            continue
        msg = (
            "⚠️ DISPUTA / RECLAMAÇÃO aberta!\n"
            f"Reclamação #{cid} | Pedido #{c.get('resource_id')}\n"
            f"Tipo: {c.get('type') or '-'} | Etapa: {c.get('stage') or '-'}\n"
            f"Motivo: {c.get('reason_id') or '-'}\n"
            "Responda no ML o quanto antes."
        )
        await _enviar_telegram(destino, msg)
    estado["claims_vistos"] = list(vistos)


async def _avisos_checar_perguntas(estado: dict, uid: str, destino: str):
    st, data = await _ml_get_json(
        "https://api.mercadolibre.com/questions/search",
        params={"seller_id": uid, "status": "UNANSWERED", "sort_fields": "date_created", "sort_types": "DESC", "limit": 20},
    )
    AVISOS_STATUS["perguntas"] = st
    if st != 200 or not isinstance(data, dict):
        return
    perguntas = [q for q in (data.get("questions") or []) if isinstance(q, dict)]
    primeiro = "questions_vistas" not in estado
    vistos = set(str(x) for x in estado.get("questions_vistas", []))
    for q in reversed(perguntas):
        qid = str(q.get("id"))
        if qid in vistos:
            continue
        vistos.add(qid)
        if primeiro:
            continue
        msg = f"❓ Pergunta nova no anúncio {q.get('item_id')}:\n\"{q.get('text')}\""
        await _enviar_telegram(destino, msg)
    estado["questions_vistas"] = list(vistos)


async def _avisos_resumo_entregas(estado: dict, uid: str, destino: str):
    """Uma vez por dia, a partir das 06h (horário de Brasília): só o que vence HOJE ou está atrasado.
    Pedidos de dias futuros e pedidos sem data limite não entram na lista."""
    agora = datetime.now(TZ_AVISOS)
    hoje = agora.strftime("%Y-%m-%d")
    if estado.get("ultimo_resumo") == hoje or not (6 <= agora.hour < 12):
        return
    res = await _listar_envios_ml(forcar=True)
    AVISOS_STATUS["entregas"] = 200 if res.get("ok") else res.get("error")
    if not res.get("ok"):
        return
    linhas, sem_data, futuros = [], 0, 0
    for e in res["envios"]:
        lim = e.get("limite_envio")
        if not lim:
            sem_data += 1
            continue
        if lim > hoje:
            futuros += 1
            continue
        atraso = " ⏰ ATRASADO" if lim < hoje else ""
        antes = " (pode enviar antes)" if e.get("pode_antes") and lim >= hoje else ""
        linhas.append(f"• {e.get('titulo')} (pedido #{e.get('pedido')}){atraso}{antes}")
    estado["ultimo_resumo"] = hoje
    if not linhas and not sem_data:
        return
    txt = f"📦 Despachos de HOJE ({len(linhas)}):\n" + "\n".join(linhas) if linhas else "📦 Nenhum despacho vence hoje."
    if futuros:
        txt += f"\n\n🗓 {futuros} pedido(s) com prazo em dias futuros (não listados)."
    if sem_data:
        txt += f"\n❔ {sem_data} pedido(s) sem data limite informada pelo ML (não listados)."
    await _enviar_telegram(destino, txt)


async def _avisos_rodar_uma_vez(forcar_resumo: bool = False):
    destino = TELEGRAM_NOTIFY_CHAT_ID
    uid = await _ml_user_id_avisos()
    if not uid:
        AVISOS_STATUS["erro"] = "ML sem autenticação"
        AVISOS_STATUS["vendas_ultima_tentativa_sem_ml"] = int(time.time())
        return
    if not destino or not TELEGRAM_BOT_TOKEN:
        AVISOS_STATUS["erro"] = "TELEGRAM_NOTIFY_CHAT_ID/TELEGRAM_BOT_TOKEN ausentes (só registrando vendas)"
        estado = _avisos_ler()
        try:
            await _avisos_checar_vendas(estado, uid, None)
        except Exception as exc:
            AVISOS_STATUS["_avisos_checar_vendas"] = f"erro: {exc}"
        _avisos_salvar(estado)
        return
    AVISOS_STATUS.pop("erro", None)
    estado = _avisos_ler()
    ativando = "orders_vistos" not in estado and bool(destino)
    for fn in (_avisos_checar_vendas, _avisos_checar_novos_anuncios, _avisos_checar_disputas, _avisos_checar_perguntas):
        try:
            await fn(estado, uid, destino)
        except Exception as exc:
            AVISOS_STATUS[fn.__name__] = f"erro: {exc}"
    try:
        if forcar_resumo:
            estado.pop("ultimo_resumo", None)
        await _avisos_resumo_entregas(estado, uid, destino)
    except Exception as exc:
        AVISOS_STATUS["resumo"] = f"erro: {exc}"
    _avisos_salvar(estado)
    if ativando:
        await _enviar_telegram(destino, "✅ Avisos do Mercado Livre ativados (vendas, entregas às 6h, anúncios novos, disputas e perguntas).")


async def _avisos_loop():
    intervalo = max(2, int(os.getenv("AVISOS_INTERVALO_MIN", "5") or 5))
    await asyncio.sleep(60)
    while True:
        try:
            await _avisos_rodar_uma_vez()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[AVISOS] erro: {exc}", flush=True)
        await asyncio.sleep(intervalo * 60)


# ------------------------------------------------------------------
# BACKUP DO ESTOQUE a cada 12h: pasta backups/ + Telegram (arquivo .json) + GitHub (opcional)
# ------------------------------------------------------------------
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
GITHUB_REPO = os.getenv("GITHUB_REPO", "").strip()  # ex: seuusuario/greenedge
GITHUB_BACKUP_BRANCH = os.getenv("GITHUB_BACKUP_BRANCH", "backup-estoque").strip()
GITHUB_BACKUP_PATH = os.getenv("GITHUB_BACKUP_PATH", "estoque_data.json").strip()
GITHUB_BACKUP_DIR = os.getenv("GITHUB_BACKUP_DIR", "backups").strip().strip("/")
BACKUP_RETENCAO_DIAS = int(os.getenv("BACKUP_RETENCAO_DIAS", "7") or 7)
BACKUP_STATUS: dict = {}


def _gh_headers(raw: bool = False) -> dict:
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _total_itens_estoque(dados: dict) -> int:
    return len(dados.get("canoas", [])) + len(dados.get("mgo", [])) + len(dados.get("vendas", []))


async def _github_podar_backups(c, base: str) -> int:
    """Apaga da pasta de backups os arquivos com mais de BACKUP_RETENCAO_DIAS dias."""
    r = await c.get(f"{base}/contents/{GITHUB_BACKUP_DIR}", headers=_gh_headers(), params={"ref": GITHUB_BACKUP_BRANCH})
    if r.status_code != 200 or not isinstance(r.json(), list):
        return 0
    limite = datetime.now(TZ_AVISOS) - timedelta(days=BACKUP_RETENCAO_DIAS)
    apagados = 0
    for f in r.json():
        m = re.match(r"estoque_(\d{8})_(\d{4})\.json$", str(f.get("name", "")))
        if not m:
            continue
        try:
            dt = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M").replace(tzinfo=TZ_AVISOS)
        except ValueError:
            continue
        if dt < limite:
            rd = await c.request(
                "DELETE", f"{base}/contents/{GITHUB_BACKUP_DIR}/{f['name']}", headers=_gh_headers(),
                json={"message": "remove backup antigo", "sha": f.get("sha"), "branch": GITHUB_BACKUP_BRANCH},
            )
            if rd.status_code in (200, 204):
                apagados += 1
    return apagados


async def _github_salvar_backup(conteudo: str, nome_arquivo: str | None = None) -> str:
    if not (GITHUB_TOKEN and GITHUB_REPO):
        return "desligado"
    base = f"https://api.github.com/repos/{GITHUB_REPO}"
    async with httpx.AsyncClient(timeout=30.0) as c:
        rb = await c.get(f"{base}/branches/{GITHUB_BACKUP_BRANCH}", headers=_gh_headers())
        if rb.status_code == 404:
            rr = await c.get(base, headers=_gh_headers())
            if rr.status_code != 200:
                return f"erro repo {rr.status_code}"
            padrao = rr.json().get("default_branch", "main")
            rd = await c.get(f"{base}/branches/{padrao}", headers=_gh_headers())
            if rd.status_code != 200:
                return f"erro branch {rd.status_code}"
            sha_base = rd.json()["commit"]["sha"]
            rn = await c.post(
                f"{base}/git/refs", headers=_gh_headers(),
                json={"ref": f"refs/heads/{GITHUB_BACKUP_BRANCH}", "sha": sha_base},
            )
            if rn.status_code not in (200, 201):
                return f"erro criando branch {rn.status_code}"
        elif rb.status_code != 200:
            return f"erro {rb.status_code}"

        async def gravar(caminho: str, msg: str) -> int:
            rf = await c.get(f"{base}/contents/{caminho}", headers=_gh_headers(), params={"ref": GITHUB_BACKUP_BRANCH})
            sha_arq = rf.json().get("sha") if rf.status_code == 200 else None
            corpo = {
                "message": msg,
                "content": base64.b64encode(conteudo.encode("utf-8")).decode("ascii"),
                "branch": GITHUB_BACKUP_BRANCH,
            }
            if sha_arq:
                corpo["sha"] = sha_arq
            rp = await c.put(f"{base}/contents/{caminho}", headers=_gh_headers(), json=corpo)
            return rp.status_code

        # 1) cópia numerada na pasta de backups (a mais recente também fica em estoque_data.json p/ restaurar)
        if nome_arquivo:
            st = await gravar(f"{GITHUB_BACKUP_DIR}/{nome_arquivo}", "backup automatico do estoque")
            if st not in (200, 201):
                return f"erro gravando pasta {st}"
        st = await gravar(GITHUB_BACKUP_PATH, "backup automatico do estoque (mais recente)")
        if st not in (200, 201):
            return f"erro gravando {st}"
        try:
            BACKUP_STATUS["github_apagados"] = await _github_podar_backups(c, base)
        except Exception as exc:
            BACKUP_STATUS["github_apagados"] = f"erro: {exc}"
        return "ok"


async def _github_salvar_estoque_no_arquivo(conteudo: str) -> dict:
    """Botão 'Salvar no GitHub': grava o estoque atual no arquivo estoque_data.json do repositório
    (procura o caminho certo no repo; usa a branch padrão, ou GITHUB_MANUAL_BRANCH se definida)."""
    if not (GITHUB_TOKEN and GITHUB_REPO):
        return {"ok": False, "error": "Faltam GITHUB_TOKEN e GITHUB_REPO nas variáveis do Render."}
    base = f"https://api.github.com/repos/{GITHUB_REPO}"
    async with httpx.AsyncClient(timeout=30.0) as c:
        rr = await c.get(base, headers=_gh_headers())
        if rr.status_code != 200:
            return {"ok": False, "error": f"GitHub respondeu {rr.status_code} ao abrir o repositório (token/nome do repo corretos?)."}
        branch = os.getenv("GITHUB_MANUAL_BRANCH", "").strip() or rr.json().get("default_branch", "main")
        caminho = os.getenv("GITHUB_ESTOQUE_PATH", "").strip()
        if not caminho:
            caminho = "estoque_data.json"
            rt = await c.get(f"{base}/git/trees/{branch}", headers=_gh_headers(), params={"recursive": "1"})
            if rt.status_code == 200:
                achados = [
                    t.get("path", "") for t in rt.json().get("tree", [])
                    if t.get("type") == "blob" and t.get("path", "").endswith("estoque_data.json")
                ]
                if achados:
                    caminho = sorted(achados, key=len)[0]
        rf = await c.get(f"{base}/contents/{caminho}", headers=_gh_headers(), params={"ref": branch})
        sha_arq = rf.json().get("sha") if rf.status_code == 200 else None
        agora = datetime.now(TZ_AVISOS).strftime("%d/%m/%Y %H:%M")
        corpo = {
            "message": f"estoque salvo pelo painel ({agora})",
            "content": base64.b64encode(conteudo.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha_arq:
            corpo["sha"] = sha_arq
        rp = await c.put(f"{base}/contents/{caminho}", headers=_gh_headers(), json=corpo)
        if rp.status_code not in (200, 201):
            return {"ok": False, "error": f"GitHub recusou gravar ({rp.status_code}): {rp.text[:200]}"}
        return {"ok": True, "arquivo": caminho, "branch": branch}


async def _github_ler_backup() -> str | None:
    if not (GITHUB_TOKEN and GITHUB_REPO):
        return None
    async with httpx.AsyncClient(timeout=25.0) as c:
        r = await c.get(
            f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_BACKUP_PATH}",
            headers=_gh_headers(raw=True), params={"ref": GITHUB_BACKUP_BRANCH},
        )
        return r.text if r.status_code == 200 else None


def _ts_dados(raw) -> int:
    try:
        return int((raw or {}).get("atualizado_em") or 0)
    except Exception:
        return 0


async def _restaurar_backup_na_partida():
    """Sem Disk, cada deploy volta o arquivo do repositório (antigo). Aqui o backup do GitHub vence
    sempre que for mais novo que o arquivo local (ou se o local estiver vazio/ilegível/ausente)."""
    local_raw = None
    if ESTOQUE_FILE.exists():
        try:
            local_raw = json.loads(ESTOQUE_FILE.read_text(encoding="utf-8"))
        except Exception:
            local_raw = None
    try:
        txt = await _github_ler_backup()
        if not txt:
            return
        raw = json.loads(txt)
        if not isinstance(raw, dict) or _total_itens_estoque(_normalizar_dados_estoque(dict(raw))) == 0:
            return
        local_vazio = (not isinstance(local_raw, dict)) or _total_itens_estoque(_normalizar_dados_estoque(dict(local_raw))) == 0
        ts_remoto = _ts_dados(raw) or 1
        global REMOTO_TS_BASE
        REMOTO_TS_BASE = ts_remoto
        ts_local = _ts_dados(local_raw)
        if local_vazio or ts_remoto > ts_local:
            if ESTOQUE_FILE.exists():
                try:
                    pasta = ESTOQUE_FILE.parent / "backups"
                    pasta.mkdir(parents=True, exist_ok=True)
                    (pasta / f"antes_restaurar_{int(time.time())}.json").write_text(ESTOQUE_FILE.read_text(encoding="utf-8"), encoding="utf-8")
                except Exception:
                    pass
            _salvar_estoque_sync(raw)
            print("[BACKUP] Estoque restaurado do GitHub (backup mais novo que o arquivo local).", flush=True)
            BACKUP_STATUS["restaurado_em"] = int(time.time())
    except Exception as exc:
        print(f"[BACKUP] Falha ao restaurar: {exc}", flush=True)


async def _fazer_backup_estoque(enviar_telegram: bool = False, rapido: bool = False) -> dict:
    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
    if _total_itens_estoque(dados) == 0:
        BACKUP_STATUS["ultimo"] = "ignorado (estoque vazio, não sobrescrevo backup bom)"
        return BACKUP_STATUS
    conteudo = json.dumps(dados, ensure_ascii=False, indent=2)
    agora = datetime.now(TZ_AVISOS)
    # nunca sobrescreve um backup do GitHub mais novo que os dados daqui (ex.: deploy sem Disk voltou ao arquivo antigo)
    pular_github = False
    try:
        remoto = await _github_ler_backup()
        if remoto and _ts_dados(json.loads(remoto)) > _ts_dados(dados):
            pular_github = True
            BACKUP_STATUS["github"] = "ignorado (o backup do GitHub é mais novo que os dados locais)"
    except Exception:
        pass
    # 1) cópia local (pasta backups, guarda as 20 últimas)
    try:
        if rapido:
            raise RuntimeError("rapido")
        pasta = ESTOQUE_FILE.parent / "backups"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"estoque_{agora.strftime('%Y%m%d_%H%M')}.json").write_text(conteudo, encoding="utf-8")
        limite_ts = time.time() - BACKUP_RETENCAO_DIAS * 86400
        for velho in pasta.glob("estoque_*.json"):
            if velho.stat().st_mtime < limite_ts:
                velho.unlink(missing_ok=True)
        BACKUP_STATUS["local"] = "ok"
    except Exception as exc:
        if not rapido:
            BACKUP_STATUS["local"] = f"erro: {exc}"
    # 2) GitHub (branch separada: não dispara deploy)
    try:
        if not pular_github:
            BACKUP_STATUS["github"] = await _github_salvar_backup(conteudo, None if rapido else f"estoque_{agora.strftime('%Y%m%d_%H%M')}.json")
    except Exception as exc:
        BACKUP_STATUS["github"] = f"erro: {exc}"
    # 3) Telegram (arquivo .json no seu chat)
    if enviar_telegram and TELEGRAM_BOT_TOKEN and TELEGRAM_NOTIFY_CHAT_ID:
        try:
            async with httpx.AsyncClient(timeout=30.0) as c:
                r = await c.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument",
                    data={"chat_id": str(TELEGRAM_NOTIFY_CHAT_ID), "caption": f"💾 Backup do estoque {agora.strftime('%d/%m/%Y %H:%M')}"},
                    files={"document": (f"estoque_{agora.strftime('%Y%m%d_%H%M')}.json", conteudo.encode("utf-8"), "application/json")},
                )
                BACKUP_STATUS["telegram"] = r.status_code
        except Exception as exc:
            BACKUP_STATUS["telegram"] = f"erro: {exc}"
    BACKUP_STATUS["ultimo"] = int(time.time())
    return BACKUP_STATUS


async def _backup_loop():
    horas = max(1, int(os.getenv("BACKUP_INTERVALO_H", "12") or 12))
    await asyncio.sleep(300)
    while True:
        try:
            await _fazer_backup_estoque()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[BACKUP] erro: {exc}", flush=True)
        await asyncio.sleep(horas * 3600)


EXTRAS_ULTIMO_HASH: dict = {}
ARQ_AVISOS_GH = "ml_avisos_state.json"


async def _gh_ler_arquivo(caminho: str) -> str | None:
    if not (GITHUB_TOKEN and GITHUB_REPO):
        return None
    async with httpx.AsyncClient(timeout=25.0) as c:
        r = await c.get(
            f"https://api.github.com/repos/{GITHUB_REPO}/contents/{caminho}",
            headers=_gh_headers(raw=True), params={"ref": GITHUB_BACKUP_BRANCH},
        )
        return r.text if r.status_code == 200 else None


async def _gh_gravar_arquivo(caminho: str, conteudo: str, msg: str) -> int:
    base = f"https://api.github.com/repos/{GITHUB_REPO}"
    async with httpx.AsyncClient(timeout=30.0) as c:
        rf = await c.get(f"{base}/contents/{caminho}", headers=_gh_headers(), params={"ref": GITHUB_BACKUP_BRANCH})
        corpo = {"message": msg, "content": base64.b64encode(conteudo.encode("utf-8")).decode("ascii"), "branch": GITHUB_BACKUP_BRANCH}
        if rf.status_code == 200:
            corpo["sha"] = rf.json().get("sha")
        rp = await c.put(f"{base}/contents/{caminho}", headers=_gh_headers(), json=corpo)
        return rp.status_code


async def _salvar_extras_github() -> dict:
    """Sem Disk: o estado dos avisos (o que já foi notificado) também vai pro GitHub, só se mudou."""
    res = {}
    if not (GITHUB_TOKEN and GITHUB_REPO) or not AVISOS_STATE_FILE.exists():
        return res
    try:
        txt = AVISOS_STATE_FILE.read_text(encoding="utf-8")
        h = hashlib.sha256(txt.encode("utf-8")).hexdigest()
        if EXTRAS_ULTIMO_HASH.get(ARQ_AVISOS_GH) != h:
            st = await _gh_gravar_arquivo(ARQ_AVISOS_GH, txt, "backup automatico (estado dos avisos)")
            res[ARQ_AVISOS_GH] = st
            if st in (200, 201):
                EXTRAS_ULTIMO_HASH[ARQ_AVISOS_GH] = h
    except Exception as exc:
        res[ARQ_AVISOS_GH] = f"erro: {exc}"
    if res:
        BACKUP_STATUS["extras"] = res
    return res


async def _restaurar_extras_na_partida():
    if not (GITHUB_TOKEN and GITHUB_REPO) or AVISOS_STATE_FILE.exists():
        return
    try:
        av = await _gh_ler_arquivo(ARQ_AVISOS_GH)
        if av:
            json.loads(av)
            AVISOS_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            AVISOS_STATE_FILE.write_text(av, encoding="utf-8")
            print("[BACKUP] Estado dos avisos restaurado do GitHub.", flush=True)
    except Exception as exc:
        print(f"[BACKUP] Falha ao restaurar estado dos avisos: {exc}", flush=True)


async def _backup_rapido_loop():
    """Sem Disk os dados só sobrevivem a deploys se estiverem no GitHub: ~45s depois de qualquer
    alteração, o estoque mais recente é gravado na branch de backup (sem disparar deploy)."""
    global REMOTO_TS_BASE
    ultimo = 0.0
    while True:
        try:
            if time.time() < POS_DEPLOY_ATE:
                # deploy sem parada: a instância antiga ainda grava o backup final depois que esta já subiu.
                # Enquanto isso, só adota o que for mais novo no GitHub (e não sobrescreve nada).
                txt = await _github_ler_backup()
                if txt:
                    raw = json.loads(txt)
                    ts = _ts_dados(raw)
                    if ts > REMOTO_TS_BASE and _total_itens_estoque(_normalizar_dados_estoque(dict(raw))) > 0:
                        async with ESTOQUE_LOCK:
                            _salvar_estoque_sync(raw)
                        REMOTO_TS_BASE = ts
                        print("[BACKUP] Adotado o backup final da instância anterior.", flush=True)
                await asyncio.sleep(10)
                continue
            if ULTIMA_ALTERACAO > ultimo and time.time() - ULTIMA_ALTERACAO >= 20:
                ultimo = ULTIMA_ALTERACAO
                await _fazer_backup_estoque(rapido=True)
            await _salvar_extras_github()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[BACKUP] erro (rápido): {exc}", flush=True)
        await asyncio.sleep(20)


async def _atualizar_precos_ml_uma_vez() -> dict:
    """Preço mudou no ML? Atualiza o preço (e o 'recebido') dos itens em estoque ligados ao anúncio.
    As vendas já registradas NÃO são tocadas: cada uma guarda o preço da época."""
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        ids = sorted({it.get("ml_item_id") for loc in ("canoas", "mgo") for it in d[loc]
                      if it.get("ml_item_id") and not it.get("por_fora")})
    mudou = 0
    mudancas = []
    for mlb in ids:
        st, data = await _ml_get_json(f"https://api.mercadolibre.com/items/{mlb}")
        if st != 200 or not isinstance(data, dict) or data.get("price") is None:
            continue
        preco = round(float(data["price"]), 2)
        async with CATALOGO_ML_LOCK:
            CATALOGO_ML_CACHE.setdefault("por_id", {})[mlb] = data
        async with ESTOQUE_LOCK:
            d = _carregar_estoque_sync()
            precisa = any(it.get("ml_item_id") == mlb and abs(float(it.get("preco_medio_ml") or 0) - preco) > 0.005
                          for loc in ("canoas", "mgo") for it in d[loc])
        if not precisa:
            continue
        r = await _buscar_recebo_ml(mlb, preco)
        async with ESTOQUE_LOCK:
            d = _carregar_estoque_sync()
            for loc in ("canoas", "mgo"):
                for it in d[loc]:
                    if it.get("ml_item_id") != mlb or abs(float(it.get("preco_medio_ml") or 0) - preco) <= 0.005:
                        continue
                    mudancas.append(f"{it.get('nome')}: {it.get('preco_medio_ml')} -> {preco}")
                    it["preco_medio_ml"] = preco
                    it["ganho_estimado_venda"] = None
                    if it.get("recebo_origem") != "manual" and isinstance(r, dict) and r.get("recebo") is not None:
                        it["recebo_ml"] = r["recebo"]
                        it["recebo_origem"] = "api"
                    _recalcular_valores_venda(it)
                    mudou += 1
            if mudou:
                _salvar_estoque_sync(d)
    return {"verificados": len(ids), "atualizados": mudou, "mudancas": mudancas[:20]}


async def _precos_ml_loop():
    intervalo = max(10, int(os.getenv("ML_PRECO_SYNC_MIN", "30") or 30))
    await asyncio.sleep(120)
    while True:
        try:
            res = await _atualizar_precos_ml_uma_vez()
            if res.get("atualizados"):
                print(f"[ML-PRECO] {res}", flush=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[ML-PRECO] erro: {exc}", flush=True)
        await asyncio.sleep(intervalo * 60)


async def _auto_sync_ml_loop():
    """Puxa seus anúncios do ML periodicamente e vincula itens novos do estoque automaticamente."""
    intervalo_min = max(5, int(os.getenv("ML_AUTO_SYNC_MIN", "20") or 20))
    await asyncio.sleep(45)
    while True:
        try:
            for loc in ("canoas", "mgo"):
                res = await _sincronizar_local_ml(
                    loc,
                    apenas_novos_ou_sem_dados=True,
                    forcar_catalogo=True,
                    intervalo_minimo_s=6 * 3600,
                )
                if res.get("processados"):
                    print(f"[ML-AUTO] {loc}: {res}", flush=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[ML-AUTO] erro: {exc}", flush=True)
        await asyncio.sleep(intervalo_min * 60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global INICIALIZADO_EM
    INICIALIZADO_EM = time.time()
    global POS_DEPLOY_ATE
    POS_DEPLOY_ATE = time.time() + 150
    await _restaurar_extras_na_partida()
    async with ML_TOKEN_LOCK:
        ml = _carregar_ml_tokens_sync()
        if ml.get("access_token"):
            TOKENS["ml"] = ml
            print(f"[ML] Token carregado. user_id={ml.get('user_id')}", flush=True)

    await _restaurar_backup_na_partida()

    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
        un_canoas = sum(int(i.get("quantidade", 0)) for i in dados.get("canoas", []))
        un_mgo = sum(int(i.get("quantidade", 0)) for i in dados.get("mgo", []))
        print(
            f"[ESTOQUE] Arquivo={ESTOQUE_FILE} (existe={ESTOQUE_FILE.exists()}) | "
            f"Canoas={len(dados.get('canoas', []))} itens ({un_canoas} un.) | "
            f"Montenegro={len(dados.get('mgo', []))} itens ({un_mgo} un.)",
            flush=True,
        )

    tasks = []
    if os.getenv("ENABLE_KEEPALIVE", "false").lower() == "true":
        tasks.append(asyncio.create_task(_keepalive_loop()))
    if TG_SESSION_STRING and TG_CANAL_ALVO:
        tasks.append(asyncio.create_task(_userbot_loop()))
    if os.getenv("BACKUP_ESTOQUE", "true").lower() == "true":
        tasks.append(asyncio.create_task(_backup_loop()))
        tasks.append(asyncio.create_task(_backup_rapido_loop()))
    if os.getenv("ML_AVISOS", "true").lower() == "true":
        tasks.append(asyncio.create_task(_avisos_loop()))
    if os.getenv("ML_AUTO_SYNC", "true").lower() == "true":
        tasks.append(asyncio.create_task(_auto_sync_ml_loop()))
        tasks.append(asyncio.create_task(_precos_ml_loop()))
    try:
        yield
    finally:
        # deploy/reinício: grava no GitHub antes de morrer (sem Disk, é o que sobrevive)
        try:
            async def _flush():
                if ULTIMA_ALTERACAO > 0:
                    await _fazer_backup_estoque(rapido=True)
                await _salvar_extras_github()
            await asyncio.wait_for(_flush(), timeout=20)
        except Exception as exc:
            print(f"[BACKUP] flush final falhou: {exc}", flush=True)
        for t in tasks:
            t.cancel()


app = FastAPI(title="Green Edge Backend", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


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
          min-height: 100vh;
          display: flex;
          align-items: center;
          justify-content: center;
          background: radial-gradient(circle at top, #132a1e 0%, #090d0b 70%);
          color: #eef5f0;
          font-family: system-ui, -apple-system, sans-serif;
          padding: 24px;
        }}
        .card {{
          width: 100%;
          max-width: 440px;
          background: rgba(16, 24, 20, 0.9);
          border: 1px solid rgba(52, 211, 153, 0.25);
          border-radius: 16px;
          padding: 28px;
          box-shadow: 0 20px 50px rgba(0, 0, 0, 0.5);
        }}
        .badge {{
          display: inline-flex;
          align-items: center;
          gap: 8px;
          font-size: 13px;
          color: #34d399;
          background: rgba(52, 211, 153, 0.12);
          padding: 6px 12px;
          border-radius: 999px;
          margin-bottom: 16px;
        }}
        .dot {{
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: #34d399;
        }}
        h1 {{ font-size: 24px; margin-bottom: 8px; }}
        p {{ color: #9fb3a8; font-size: 14px; line-height: 1.5; margin-bottom: 22px; word-break: break-word; }}
        .btn {{
          display: block; text-align: center; text-decoration: none;
          background: #10b981; color: #06120c; font-weight: 700;
          padding: 13px 18px; border-radius: 10px; margin-bottom: 10px;
        }}
        .btn-sec {{
          display: block; text-align: center; text-decoration: none;
          background: rgba(52, 211, 153, 0.14); color: #34d399; font-weight: 600;
          padding: 12px 18px; border-radius: 10px; border: 1px solid rgba(52, 211, 153, 0.3);
        }}
        .meta {{ margin-top: 18px; font-size: 12px; color: #72877c; }}
      </style>
    </head>
    <body>
      <div class="card">
        <div class="badge"><span class="dot"></span> API Online</div>
        <h1>Green Edge</h1>
        <p>Servidor ativo e conectado:<br /><strong>{TUNNEL_URL}</strong></p>
        <a class="btn" href="/estoque">Abrir Estoque (Canoas / Montenegro)</a>
        <div class="meta">Rotas: /estoque · /api/estoque · /api/ml/status · /health · /callback · /webhook · /telegram/webhook</div>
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
          background: #0b110e;
          color: #eef5f0;
          font-family: system-ui, -apple-system, sans-serif;
          padding: 16px;
          padding-bottom: 54px;
        }
        .topbar {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          margin-bottom: 12px;
        }
        h1 { font-size: 20px; }
        .sub { font-size: 12px; color: #8da397; margin-top: 2px; }
        .status-msg {
          font-size: 12px;
          color: #93c5fd;
          margin-bottom: 10px;
          min-height: 16px;
        }
        .btn-sync-all {
          padding: 8px 11px;
          border-radius: 8px;
          border: 1px solid rgba(52, 211, 153, 0.35);
          background: rgba(52, 211, 153, 0.14);
          color: #34d399;
          font-size: 12px;
          font-weight: 700;
          cursor: pointer;
          white-space: nowrap;
        }
        .tabs {
          display: grid;
          grid-template-columns: 1fr 1fr 1fr 1fr;
          gap: 6px;
          margin-bottom: 12px;
        }
        .tab {
          padding: 10px 8px;
          border-radius: 10px;
          border: 1px solid rgba(52, 211, 153, 0.25);
          background: #121c17;
          color: #9fb3a8;
          font-weight: 700;
          font-size: 13px;
          cursor: pointer;
        }
        .tab.active {
          background: #10b981;
          color: #06120c;
          border-color: #10b981;
        }
        .search-row { margin-bottom: 10px; }
        .div-bar {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
          margin-bottom: 12px;
        }
        .div-btn {
          padding: 6px 11px;
          border-radius: 999px;
          border: 1px solid rgba(255, 255, 255, 0.14);
          background: #121c17;
          color: #c3d4ca;
          font-size: 12px;
          font-weight: 600;
          cursor: pointer;
        }
        .div-btn.active {
          background: rgba(52, 211, 153, 0.2);
          color: #34d399;
          border-color: #34d399;
        }
        .sort-row { margin-bottom: 12px; }
        .card {
          background: #121c17;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 12px;
          padding: 14px;
          margin-bottom: 12px;
        }
        .resumo-card {
          background: #101d16;
          border: 1px solid rgba(52, 211, 153, 0.25);
          border-radius: 12px;
          padding: 12px;
          margin-bottom: 12px;
          font-size: 12px;
          color: #c3d4ca;
          line-height: 1.5;
        }
        .form-title { font-size: 14px; font-weight: 700; margin-bottom: 10px; color: #34d399; }
        .grid {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 8px;
          margin-bottom: 10px;
        }
        .full { grid-column: 1 / -1; }
        input, select {
          width: 100%;
          padding: 10px;
          border-radius: 8px;
          border: 1px solid rgba(255, 255, 255, 0.14);
          background: #0b110e;
          color: #eef5f0;
          font-size: 14px;
        }
        .btn-add {
          width: 100%;
          padding: 11px;
          border: none;
          border-radius: 8px;
          background: #10b981;
          color: #06120c;
          font-weight: 700;
          font-size: 14px;
          cursor: pointer;
        }
        .item {
          background: #121c17;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 12px;
          padding: 13px;
          margin-bottom: 10px;
        }
        .item-header {
          display: flex;
          gap: 10px;
          align-items: flex-start;
          margin-bottom: 8px;
        }
        .item-thumb {
          display: block;
          width: 72px;
          height: 72px;
          min-width: 72px;
          aspect-ratio: 1 / 1;
          border-radius: 8px;
          object-fit: contain;
          object-position: center center;
          padding: 4px;
          background: #ffffff;
          border: 1px solid rgba(255, 255, 255, 0.12);
          flex-shrink: 0;
        }
        .item-body { flex: 1; min-width: 0; }
        .item-top {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          gap: 8px;
          margin-bottom: 6px;
        }
        .item-nome { font-weight: 700; font-size: 14px; line-height: 1.35; }
        .qtd-badge {
          background: rgba(52, 211, 153, 0.14);
          color: #34d399;
          padding: 4px 10px;
          border-radius: 999px;
          font-size: 12px;
          font-weight: 700;
          white-space: nowrap;
        }
        .qtd-badge.zero {
          background: rgba(245, 158, 11, 0.16);
          color: #fbbf24;
        }
        .tag-div {
          display: inline-block;
          font-size: 11px;
          font-weight: 700;
          color: #93c5fd;
          background: rgba(59, 130, 246, 0.14);
          border: 1px solid rgba(59, 130, 246, 0.28);
          padding: 2px 8px;
          border-radius: 999px;
          margin-bottom: 4px;
        }
        .linha {
          font-size: 13px;
          color: #c3d4ca;
          margin-bottom: 4px;
        }
        .lucro-ok { color: #34d399; font-weight: 700; }
        .lucro-neg { color: #fca5a5; font-weight: 700; }
        .venda-box {
          display: grid;
          grid-template-columns: 1fr 1fr auto;
          gap: 6px;
          margin-top: 8px;
        }
        .venda-box input { padding: 7px 8px; font-size: 12px; }
        .vinculo-box {
          display: flex;
          gap: 6px;
          margin-top: 8px;
        }
        .vinculo-box input { padding: 7px 8px; font-size: 12px; flex: 1; }
        .acoes {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          margin-top: 10px;
        }
        .btn-sm {
          padding: 8px 10px;
          border-radius: 8px;
          border: 1px solid rgba(255, 255, 255, 0.14);
          background: #18251e;
          color: #eef5f0;
          font-size: 12px;
          font-weight: 600;
          cursor: pointer;
        }
        .acoes .btn-sm { flex: 1 1 28%; }
        .acoes .btn-roxo { flex: 0 0 auto; }
        .btn-roxo { background: rgba(139, 92, 246, 0.25); border-color: rgba(139, 92, 246, 0.7); color: #ddd6fe; }
        .overlay { position: fixed; inset: 0; background: rgba(5, 10, 8, 0.92); z-index: 50; display: none; align-items: center; justify-content: center; padding: 16px; }
        .modal { background: #121c17; border: 1px solid rgba(52, 211, 153, 0.3); border-radius: 14px; padding: 16px; width: 100%; max-width: 360px; }
        .modal input { margin: 8px 0; }
        .seg { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 10px; }
        .seg-btn { padding: 9px; border-radius: 8px; border: 1px solid rgba(255, 255, 255, 0.14); background: #0b110e; color: #c3d4ca; font-weight: 700; font-size: 12px; cursor: pointer; }
        .seg-btn.active { background: rgba(52, 211, 153, 0.2); color: #34d399; border-color: #34d399; }
        .foto-prev { max-width: 90px; max-height: 90px; border-radius: 8px; background: #fff; object-fit: contain; display: none; }
        details.reg summary { cursor: pointer; font-size: 12px; color: #93c5fd; margin: 8px 0; }
        .reg-linha { border-top: 1px solid rgba(255, 255, 255, 0.08); padding: 8px 0; }
        #lista-itens.modo-grade details .venda-box { display: grid; }
        .btn-ml {
          background: rgba(59, 130, 246, 0.18);
          border-color: rgba(59, 130, 246, 0.4);
          color: #bfdbfe;
        }
        .tab { font-size: 12px; padding: 10px 4px; }
        #lista-itens.modo-grade {
          display: grid;
          grid-template-columns: repeat(2, 1fr);
          gap: 10px;
        }
        @media (min-width: 720px) {
          #lista-itens.modo-grade { grid-template-columns: repeat(3, 1fr); }
        }
        #lista-itens.modo-grade .item { margin-bottom: 0; padding: 10px; }
        #lista-itens.modo-grade .item-header { flex-direction: column; }
        #lista-itens.modo-grade .item-thumb {
          width: 100%; height: auto; min-width: 0; aspect-ratio: 1 / 1; padding: 8px;
        }
        #lista-itens.modo-grade .item-body { width: 100%; }
        #lista-itens.modo-grade .venda-box { display: none; }
        #lista-itens.modo-grade .acoes { flex-wrap: wrap; }
        #lista-itens.modo-grade .item-nome { font-size: 13px; }
        #lista-itens.modo-grade details.reg .venda-box { display: grid; }
        .sw { margin-right: 16px; display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: #c3d4ca; cursor: pointer; user-select: none; }
        .sw input { display: none; }
        .sw-trilho { width: 38px; height: 22px; border-radius: 999px; background: #243029; border: 1px solid rgba(255, 255, 255, 0.18); position: relative; transition: background .2s, box-shadow .2s; }
        .sw-bola { position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; border-radius: 50%; background: #9fb3a8; transition: left .2s, background .2s; }
        .sw input:checked + .sw-trilho { background: #2e1065; border-color: #7c3aed; box-shadow: 0 0 10px rgba(124, 58, 237, 0.6); }
        .sw input:checked + .sw-trilho .sw-bola { left: 18px; background: #c4b5fd; }
        body.aura { background: #0a0612; color: #ede9fe; }
        body.aura .card, body.aura .item, body.aura .modal { background: #140b24; border-color: rgba(124, 58, 237, 0.28); box-shadow: 0 0 18px rgba(88, 28, 135, 0.22); }
        body.aura .resumo-card { background: #170d2b; border-color: rgba(139, 92, 246, 0.4); box-shadow: 0 0 20px rgba(109, 40, 217, 0.2); }
        body.aura .tab, body.aura .div-btn, body.aura .seg-btn { background: #140b24; border-color: rgba(124, 58, 237, 0.35); color: #b8a9d9; }
        body.aura .tab.active { background: #6d28d9; border-color: #8b5cf6; color: #f5f3ff; box-shadow: 0 0 14px rgba(139, 92, 246, 0.55); }
        body.aura .div-btn.active, body.aura .seg-btn.active { background: rgba(124, 58, 237, 0.28); color: #c4b5fd; border-color: #8b5cf6; }
        body.aura .btn-sync-all { background: rgba(124, 58, 237, 0.2); border-color: rgba(139, 92, 246, 0.5); color: #c4b5fd; }
        body.aura .btn-add { background: #7c3aed; color: #f5f3ff; box-shadow: 0 0 14px rgba(124, 58, 237, 0.45); }
        body.aura .qtd-badge { background: rgba(124, 58, 237, 0.2); color: #c4b5fd; }
        body.aura input, body.aura select, body.aura textarea { background: #0a0612; border-color: rgba(139, 92, 246, 0.3); color: #ede9fe; }
        body.aura .btn-roxo { background: rgba(217, 70, 239, 0.18); border-color: rgba(217, 70, 239, 0.7); color: #f5d0fe; }
        body.aura .lucro-ok { color: #a78bfa; }
        body.aura .sw { color: #c4b5fd; }
        body.aura #barra-fill { background: #8b5cf6 !important; }
        @media (max-width: 600px) {
          .sw { flex-basis: 100%; justify-content: flex-end; margin-right: 4px; margin-bottom: 8px; }
        }
        .vazio {
          text-align: center;
          color: #8da397;
          padding: 24px 12px;
          font-size: 14px;
        }
      </style>
    </head>
    <body>
      <div class="topbar">
        <div>
          <h1>Estoque</h1>
          <div class="sub" id="resumo-topo">Carregando...</div>
        </div>
        <div style="display:flex; gap:6px; flex-wrap:wrap; justify-content:flex-end;">
          <label class="sw" title="Tema">
            <input type="checkbox" id="sw-aura" onchange="aplicarAura(this.checked)" />
            <span class="sw-trilho"><span class="sw-bola"></span></span>
          </label>
          <button class="btn-sync-all" id="btn-github" onclick="salvarNoGithub()">Salvar</button>
          <button class="btn-sync-all" onclick="document.getElementById('arq-restaurar').click()">Restaurar</button>
          <input type="file" id="arq-restaurar" accept=".json,application/json" style="display:none" onchange="restaurarBackup(this)" />
        </div>
      </div>
      <div id="barra-salvar" style="display:none; margin:6px 0 10px;">
        <div style="font-size:12px; margin-bottom:4px;" id="barra-txt">Salvando... 0%</div>
        <div style="height:10px; border-radius:999px; background:rgba(255,255,255,0.1); overflow:hidden;">
          <div id="barra-fill" style="height:100%; width:0%; background:#10b981; transition:width .15s;"></div>
        </div>
      </div>
      <div class="status-msg" id="status-msg"></div>
      <div id="novos-anuncios"></div>
      <div id="resumo-sem-estoque"></div>
      <div id="lucro-total" style="display:none"></div>

      <div class="tabs">
        <button class="tab active" id="tab-canoas" onclick="selecionarGuia('canoas')">Canoas</button>
        <button class="tab" id="tab-mgo" onclick="selecionarGuia('mgo')">Montenegro</button>
        <button class="tab" id="tab-vendidos" onclick="selecionarGuia('vendidos')">Vendidos</button>
        <button class="tab" id="tab-envios" onclick="selecionarGuia('envios')">Envios</button>
      </div>

      <div class="search-row">
        <input id="busca-nome" type="text" placeholder="Buscar produto pelo nome..." oninput="render()" />
      </div>

      <div class="div-bar" id="div-bar"></div>

      <div class="sort-row" style="display:flex; gap:8px;">
        <button class="btn-sm" id="btn-visao" onclick="alternarVisao()" style="white-space:nowrap;">▦ Quadrinhos</button>
        <select id="ordenacao" onchange="render()">
          <option value="novos">Ordenar: Adições mais novas</option>
          <option value="preco_asc">Ordenar: Preço menor → maior</option>
          <option value="preco_desc">Ordenar: Preço maior → menor</option>
        </select>
      </div>

      <div class="card" id="card-add">
        <button class="btn-add" id="btn-add-toggle" onclick="alternarAdd()">➕ Adicionar item</button>
        <div id="add-painel" style="display:none; margin-top:12px;">
          <div class="seg">
            <button class="seg-btn active" id="modo-ml" onclick="setModoAdd('ml')">Do Mercado Livre</button>
            <button class="seg-btn" id="modo-fora" onclick="setModoAdd('fora')">Por fora (sem ML)</button>
          </div>
          <div class="grid" id="form-ml">
            <input class="full" id="mlb-add" type="text" placeholder="Código da venda" />
            <input class="full" id="nome" type="text" placeholder="Nome (opcional)" />
            <input id="qtd" type="number" min="1" step="1" value="1" placeholder="Qtd" />
            <input id="preco" type="number" min="0" step="0.01" placeholder="Preço de compra" />
            <input class="full" id="ml-foto" type="file" accept="image/*" onchange="escolherFoto(this, 'ml-prev')" />
            <img class="foto-prev full" id="ml-prev" alt="Foto" />
            <select id="local-select">
              <option value="canoas">Estoque Canoas</option>
              <option value="mgo">Estoque Montenegro</option>
            </select>
            <select id="divisao-select">
              <option value="tech">tech</option>
              <option value="cozinha">cozinha</option>
              <option value="ferramentas">ferramentas</option>
              <option value="ventiladores">ventiladores</option>
              <option value="sem categoria">sem categoria</option>
              <option value="geral">geral</option>
            </select>
          </div>
          <div class="grid" id="form-fora" style="display:none;">
            <input class="full" id="pf-nome" type="text" placeholder="Nome do produto" />
            <input id="pf-qtd" type="number" min="1" step="1" value="1" placeholder="Qtd" />
            <input id="pf-pago" type="number" min="0" step="0.01" placeholder="Valor pago" oninput="atualizarLucroPF()" />
            <input class="full" id="pf-receber" type="number" min="0" step="0.01" placeholder="Valor a receber" oninput="atualizarLucroPF()" />
            <select id="pf-local">
              <option value="canoas">Estoque Canoas</option>
              <option value="mgo">Estoque Montenegro</option>
            </select>
            <select id="pf-divisao">
              <option value="tech">tech</option>
              <option value="cozinha">cozinha</option>
              <option value="ferramentas">ferramentas</option>
              <option value="ventiladores">ventiladores</option>
              <option value="sem categoria">sem categoria</option>
              <option value="geral">geral</option>
            </select>
            <div class="full linha" id="pf-lucro">Lucro: —</div>
            <input class="full" id="pf-foto" type="file" accept="image/*" onchange="escolherFoto(this, 'pf-prev')" />
            <img class="foto-prev full" id="pf-prev" alt="Foto" />
          </div>
          <button class="btn-add" onclick="adicionarItem()">Salvar no estoque</button>
        </div>
      </div>

      <div id="lista-itens"></div>

      <div class="overlay" id="login-overlay" style="display:flex;">
        <div class="modal">
          <div class="form-title">🔒 Acesso ao estoque</div>
          <div class="linha" id="login-msg">Verificando acesso...</div>
          <div id="login-form" style="display:none;">
            <input id="login-codigo" type="text" placeholder="Código" autocomplete="off" onkeydown="if(event.key==='Enter') entrarComCodigo()" />
            <button class="btn-add" id="login-btn" onclick="entrarComCodigo()">Entrar</button>
          </div>
        </div>
      </div>

      <div class="overlay" id="modal-overlay">
        <div class="modal">
          <div class="form-title" id="modal-titulo"></div>
          <div class="linha" id="modal-msg" style="white-space:pre-line;"></div>
          <input id="modal-input" type="number" step="0.01" style="display:none;" onkeydown="if(event.key==='Enter') document.getElementById('modal-ok').click()" />
          <div class="acoes">
            <button class="btn-sm" id="modal-cancel">Cancelar</button>
            <button class="btn-add" id="modal-ok" style="flex:1 1 50%;">OK</button>
          </div>
        </div>
      </div>

      <script>
        if (window.Telegram && window.Telegram.WebApp) {
          window.Telegram.WebApp.ready();
          window.Telegram.WebApp.expand();
        }

        function aplicarAura(on) {
          document.body.classList.toggle("aura", !!on);
          const sw = document.getElementById("sw-aura");
          if (sw) sw.checked = !!on;
          try { localStorage.setItem("tema_aura", on ? "1" : "0"); } catch (e) {}
        }
        try { aplicarAura(localStorage.getItem("tema_aura") === "1"); } catch (e) {}

        let SESSAO = null;   // só em memória: recarregar a página pede o código de novo
        let USUARIO = null;
        const _fetchOrig = window.fetch.bind(window);
        window.fetch = function (url, opts) {
          opts = opts || {};
          const api = typeof url === "string" && url.startsWith("/api/") && !url.startsWith("/api/login");
          if (api && SESSAO) {
            opts.headers = Object.assign({}, opts.headers || {}, { "X-Session": SESSAO });
          }
          return _fetchOrig(url, opts).then((r) => {
            if (r.status === 401 && api) {
              SESSAO = null;
              mostrarLogin("Sessão expirada. Digite o código de novo.");
            }
            return r;
          });
        };

        function mostrarLogin(msg) {
          document.getElementById("login-msg").textContent = msg || "Digite o código de acesso.";
          document.getElementById("login-form").style.display = "block";
          document.getElementById("login-overlay").style.display = "flex";
        }

        function entrar(d) {
          SESSAO = d.token;
          USUARIO = d.usuario;
          document.getElementById("login-overlay").style.display = "none";
          document.getElementById("login-codigo").value = "";
          carregar();
        }

        async function iniciarSessao() {
          const initData = (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData) || "";
          if (initData) {
            try {
              const r = await _fetchOrig("/api/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ init_data: initData })
              });
              const d = await r.json();
              if (d.ok) { entrar(d); return; }
            } catch (e) {}
          }
          mostrarLogin("");
        }

        async function entrarComCodigo() {
          const cod = document.getElementById("login-codigo").value.trim();
          if (!cod) return;
          const btn = document.getElementById("login-btn");
          btn.disabled = true;
          document.getElementById("login-msg").textContent = "Entrando... (criando backup de segurança)";
          try {
            const r = await _fetchOrig("/api/login", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ codigo: cod })
            });
            const d = await r.json();
            if (d.ok) { entrar(d); }
            else { document.getElementById("login-msg").textContent = d.error || "Código inválido."; }
          } catch (e) {
            document.getElementById("login-msg").textContent = "Erro de rede.";
          } finally {
            btn.disabled = false;
          }
        }

        function abrirModal(cfg) {
          return new Promise((resolve) => {
            const ov = document.getElementById("modal-overlay");
            const inp = document.getElementById("modal-input");
            document.getElementById("modal-titulo").textContent = cfg.titulo || "";
            document.getElementById("modal-msg").textContent = cfg.msg || "";
            inp.style.display = cfg.input ? "block" : "none";
            inp.value = cfg.padrao || "";
            ov.style.display = "flex";
            if (cfg.input) setTimeout(() => inp.focus(), 50);
            const fechar = (v) => { ov.style.display = "none"; resolve(v); };
            document.getElementById("modal-ok").onclick = () => fechar(cfg.input ? inp.value : true);
            document.getElementById("modal-cancel").onclick = () => fechar(null);
          });
        }

        async function confirmar(msg, titulo) {
          return (await abrirModal({ titulo: titulo || "Confirmar", msg })) !== null;
        }

        async function pedirNumero(titulo, msg, padrao) {
          const r = await abrirModal({ titulo, msg, input: true, padrao: padrao === undefined || padrao === null ? "" : String(padrao) });
          if (r === null) return null;
          const n = parseFloat(String(r).replace(",", "."));
          return isNaN(n) ? null : n;
        }

        async function postJSON(url, body) {
          try {
            const resp = await fetch(url, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body)
            });
            const data = await resp.json().catch(() => ({}));
            return { ok: resp.ok && data.ok !== false, data };
          } catch (e) {
            return { ok: false, data: { error: "Erro de rede." } };
          }
        }

        const params = new URLSearchParams(window.location.search);
        const paramLocal = (params.get("local") || "").toLowerCase();
        let guiaAtual = (paramLocal === "mgo" || paramLocal === "canoas") ? paramLocal : "canoas";
        let divisaoFiltro = "ALL";
        let estoqueCache = { canoas: [], mgo: [] };

        function fmtBRL(v) {
          const n = Number(v || 0);
          return "R$ " + n.toFixed(2).replace(".", ",");
        }

        function setStatus(msg) {
          document.getElementById("status-msg").textContent = msg || "";
        }

        function obterDivisao(item) {
          const nome = String(item.nome || "").toLowerCase();
          const d = String(item.divisao || item.bloco_planilha || "sem categoria").trim().toLowerCase();
          if (nome.includes("ventilador") || d === "ventilador" || d === "ventiladores") {
            return "ventiladores";
          }
          if (d === "etc" || !d) return "sem categoria";
          return d;
        }

        function renderThumb(item) {
          if (!item.imagem_ml) return "";
          return `<img class="item-thumb" src="${item.imagem_ml}" alt="Produto" loading="lazy" onerror="this.style.display='none'" />`;
        }

        function selecionarGuia(guia) {
          guiaAtual = guia;
          if (guia === "canoas" || guia === "mgo") {
            ultimaGuiaLocal = guia;
            document.getElementById("local-select").value = guia;
            document.getElementById("pf-local").value = guia;
          }
          document.getElementById("tab-canoas").classList.toggle("active", guia === "canoas");
          document.getElementById("tab-mgo").classList.toggle("active", guia === "mgo");
          document.getElementById("tab-vendidos").classList.toggle("active", guia === "vendidos");
          document.getElementById("tab-envios").classList.toggle("active", guia === "envios");
          document.getElementById("card-add").style.display = (guia === "vendidos" || guia === "envios" || guia === "anuncios") ? "none" : "block";
          renderDivisoes();
          render();
        }

        function selecionarDivisao(div) {
          divisaoFiltro = div;
          renderDivisoes();
          render();
        }

        function renderDivisoes() {
          const todas = [
            ...(estoqueCache.canoas || []),
            ...(estoqueCache.mgo || []),
          ];
          const divsSet = new Set(["tech", "cozinha", "ferramentas", "ventiladores", "sem categoria"]);
          todas.forEach((it) => {
            const d = obterDivisao(it);
            if (d) divsSet.add(d);
          });
          const divs = ["ALL", ...Array.from(divsSet)];
          const bar = document.getElementById("div-bar");
          bar.innerHTML = divs.map((d) => {
            const label = d === "ALL" ? "Todas" : d;
            const active = divisaoFiltro === d ? "active" : "";
            return `<button class="div-btn ${active}" onclick="selecionarDivisao('${d.replace(/'/g, "\\'")}')">${label}</button>`;
          }).join("");
        }

        function ordenarLista(lista) {
          const modo = document.getElementById("ordenacao").value;
          const copia = [...lista];
          if (modo === "preco_asc") {
            copia.sort((a, b) => Number(a.preco_compra || 0) - Number(b.preco_compra || 0));
          } else if (modo === "preco_desc") {
            copia.sort((a, b) => Number(b.preco_compra || 0) - Number(a.preco_compra || 0));
          } else {
            copia.sort((a, b) => Number(b.vendido_em || b.criado_em || 0) - Number(a.vendido_em || a.criado_em || 0));
          }
          return copia;
        }

        async function carregar() {
          const res = await fetch("/api/estoque");
          if (!res.ok) return;
          estoqueCache = await res.json();
          atualizarLucroTotal();
          renderDivisoes();
          selecionarGuia(guiaAtual);
          carregarNovosAnuncios();
        }

        function nomeLocal(loc) { return loc === "mgo" ? "Montenegro" : "Canoas"; }

        function calcVendas(lista) {
          let unidades = 0, compra = 0, receita = 0, taxas = 0, lucro = 0, semPreco = 0, posTaxas = 0;
          lista.forEach((v) => {
            const u = Number(v.unidades || 1);
            const c = Number(v.preco_compra || 0);
            unidades += u;
            if (v.preco_venda === null || v.preco_venda === undefined) { semPreco += 1; return; }
            const pv = Number(v.preco_venda), tx = Number(v.taxa || 0);
            compra += c * u;
            receita += pv * u;
            taxas += tx * u;
            lucro += (pv - tx - c) * u;
            posTaxas += (pv - tx) * u;
          });
          return { unidades, compra, receita, taxas, lucro, semPreco, posTaxas };
        }

        function atualizarLucroTotal() {
          const r = calcVendas(estoqueCache.vendas || []);
          const box = document.getElementById("lucro-total");
          box.innerHTML = `
            <div>Total recebido: <strong>${fmtBRL(r.posTaxas)}</strong></div>
            <div>Lucro total das vendas: <strong class="${r.lucro >= 0 ? "lucro-ok" : "lucro-neg"}">${fmtBRL(r.lucro)}</strong>
            · ${r.unidades} un. vendida(s)${r.semPreco ? ` · ${r.semPreco} sem preço de venda (não entram no lucro)` : ""}</div>`;
        }

        async function salvarRegistroVenda(vid, silencioso) {
          const vRaw = document.getElementById(`rv-venda-${vid}`).value.trim().replace(",", ".");
          const rRaw = document.getElementById(`rv-rec-${vid}`).value.trim().replace(",", ".");
          const uRaw = document.getElementById(`rv-un-${vid}`).value.trim();
          const body = { venda_id: vid };
          const nomeEl = document.getElementById(`rv-nome-${vid}`);
          const compraEl = document.getElementById(`rv-compra-${vid}`);
          if (nomeEl && nomeEl.value.trim()) body.nome = nomeEl.value.trim();
          if (compraEl && compraEl.value.trim() !== "" && !isNaN(parseFloat(compraEl.value.replace(",", ".")))) body.preco_compra = parseFloat(compraEl.value.replace(",", "."));
          if (vRaw !== "" && !isNaN(parseFloat(vRaw))) body.preco_venda = parseFloat(vRaw);
          if (rRaw !== "" && !isNaN(parseFloat(rRaw)) && body.preco_venda !== undefined) {
            body.taxa = Math.max(0, Math.round((body.preco_venda - parseFloat(rRaw)) * 100) / 100);
          }
          if (uRaw !== "" && parseInt(uRaw, 10) >= 1) body.unidades = parseInt(uRaw, 10);
          await fetch("/api/vendas/atualizar", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body)
          });
          if (silencioso) { setStatus("Salvo ✓"); return; }
          await carregar();
        }

        async function desfazerVenda(vid) {
          if (!(await confirmar("Desfazer esta venda? As unidades voltam para o estoque.", "Desfazer venda"))) return;
          await fetch("/api/vendas/desfazer", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ venda_id: vid })
          });
          await carregar();
        }

        let visao = "grade";
        try { visao = localStorage.getItem("visao2") || "grade"; } catch (e) {}

        function atualizarBotaoVisao() {
          document.getElementById("btn-visao").textContent = visao === "grade" ? "☰ Lista" : "▦ Quadrinhos";
        }

        function alternarVisao() {
          visao = visao === "grade" ? "lista" : "grade";
          try { localStorage.setItem("visao2", visao); } catch (e) {}
          atualizarBotaoVisao();
          render();
        }

        function fmtData(iso) {
          if (!iso) return "—";
          const m = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(String(iso));
          if (m) return `${m[3]}/${m[2]}/${m[1]}`;   // só data: não passa por fuso (evita "um dia antes")
          const d = new Date(iso);
          if (isNaN(d.getTime())) return String(iso);
          const soData = String(iso).length <= 10;
          return soData
            ? d.toLocaleDateString("pt-BR")
            : d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
        }

        async function atualizarStatusVendas() {
          setTimeout(async () => {
            const el = document.getElementById("vendas-status");
            if (!el) return;
            try {
              const r = await fetch("/api/vendas/status");
              const d = await r.json();
              let t;
              if (!d.ml_autenticado) t = "ML desconectado: autentique o ML de novo.";
              else if (!d.ultima_checagem) t = "ML conectado, mas o servidor ainda não checou as vendas (checa a cada 5 min)." + (d.erro ? " " + d.erro : "");
              else {
                const min = Math.round((Date.now() / 1000 - d.ultima_checagem) / 60);
                t = `Última checagem das vendas do ML: há ${min} min` + (d.http_vendas && d.http_vendas !== 200 ? ` (ML respondeu ${d.http_vendas})` : "") + (d.sem_item_no_estoque ? ` · ${d.sem_item_no_estoque} venda(s) sem item correspondente no estoque` : "");
              }
              el.innerHTML = "<small>" + esc(t) + "</small>";
            } catch (e) {}
          }, 50);
        }

        async function puxarVendasMl(dias) {
          if (dias && !(await confirmar(`Importar as vendas dos últimos ${dias} dias que ainda não estão em Vendidos? O estoque NÃO é alterado.`, "Importar"))) return;
          setStatus("Puxando vendas do ML...");
          const r = await postJSON("/api/vendas/sincronizar", dias ? { dias } : {});
          setStatus(r.ok ? `Pronto: ${r.data.novas} venda(s) nova(s) em Vendidos.` : (r.data.error || "Não consegui puxar."));
          await carregar();
        }

        async function diagVendas() {
          const box = document.getElementById("lista-itens");
          box.innerHTML = '<div class="vazio">Conferindo com o ML...</div>';
          try {
            const r = await fetch("/api/vendas/diag");
            const d = await r.json();
            box.innerHTML = '<div class="linha">Situação de cada pedido recente (copie e mande pro Claude se precisar).</div><textarea readonly rows="18" style="width:100%;font-size:11px;background:#0b110e;color:#c3d4ca;border-radius:8px;padding:8px;">' + esc(JSON.stringify(d, null, 1)) + '</textarea><button class="btn-sm" style="width:100%;margin-top:8px" onclick="render()">Voltar</button>';
          } catch (e) {
            box.innerHTML = '<div class="vazio">Erro ao conferir.</div>';
          }
        }

        async function diagEnvios() {
          const box = document.getElementById("lista-itens");
          box.innerHTML = '<div class="vazio">Buscando dados crus do ML...</div>';
          try {
            const r = await fetch("/api/envios/raw?n=4");
            const d = await r.json();
            box.innerHTML = '<div class="linha">Copie tudo abaixo e mande pro Claude (sem dados pessoais).</div><textarea readonly rows="18" style="width:100%;font-size:11px;background:#0b110e;color:#c3d4ca;border-radius:8px;padding:8px;">' + esc(JSON.stringify(d, null, 1)) + '</textarea><button class="btn-sm" style="width:100%;margin-top:8px" onclick="renderEnvios(true)">Voltar</button>';
          } catch (e) {
            box.innerHTML = '<div class="vazio">Erro ao buscar.</div>';
          }
        }

        async function renderEnvios(forcar) {
          const box = document.getElementById("lista-itens");
          document.getElementById("resumo-sem-estoque").innerHTML = "";
          box.className = "";
          box.innerHTML = '<div class="vazio">Carregando envios...</div>';
          let d = null;
          try {
            const r = await fetch("/api/envios" + (forcar ? "?forcar=1" : ""));
            d = await r.json();
          } catch (e) {
            d = { ok: false, error: "Erro de rede." };
          }
          if (guiaAtual !== "envios") return;
          if (!d || !d.ok) {
            box.innerHTML = `<div class="vazio">Não consegui ler os envios: ${(d && d.error) || "erro"}</div>`;
            return;
          }
          const lista = d.envios || [];
          document.getElementById("resumo-topo").textContent = `Próximos envios: ${lista.length} pendente(s)`;
          if (!lista.length) {
            const dg = d.diag || {};
            box.innerHTML = `<div class="vazio">Nenhum envio pendente.<br><small>Pedidos lidos: ${dg.pedidos || 0} · status: ${esc(JSON.stringify(dg.status || {}))}${dg.erro_envio ? " · falhas: " + dg.erro_envio : ""}${dg.erro_exemplo ? " · ex.: " + esc(dg.erro_exemplo) : ""}${dg.sem_envio ? " · sem envio: " + dg.sem_envio : ""}${dg.sla_exemplo ? " · sla " + esc(dg.sla_exemplo) : ""}${dg.amostra_chaves ? " · campos " + esc(JSON.stringify(dg.amostra_chaves)) : ""}${dg.excecao ? " · erro: " + esc(dg.excecao) : ""}</small></div><button class="btn-sm" style="width:100%" onclick="renderEnvios(true)">Atualizar envios</button>`;
            return;
          }
          const agora = Date.now();
          const hojeStr = d.hoje || "";
          let html = '<div class="acoes"><button class="btn-sm" onclick="renderEnvios(true)">Atualizar envios</button><button class="btn-sm" onclick="diagEnvios()">Diagnóstico</button></div>';
          let dia = null;
          lista.forEach((e) => {
            const chave = e.limite_envio ? String(e.limite_envio).slice(0, 10) : "sem-data";
            if (chave !== dia) {
              dia = chave;
              const titulo = chave === "sem-data" ? "Sem data limite informada pelo ML"
                : (chave <= hojeStr ? (chave < hojeStr ? "⏰ ATRASADO · era até " : "🔥 HOJE · despachar até ") : "📅 Despachar até ") + fmtData(chave);
              html += `<div class="resumo-card"><strong>${titulo}</strong></div>`;
            }
            const atrasado = e.limite_envio && String(e.limite_envio).slice(0, 10) < hojeStr;
            html += `
              <div class="item">
                <div class="item-nome">${e.titulo}${atrasado ? " ⏰ ATRASADO" : ""}</div>
                <div class="linha">Pedido #${e.pedido} · Status: <strong>${e.status}${e.substatus ? " / " + e.substatus : ""}</strong></div>
                <div class="linha">Vendido em: <strong>${fmtData(e.data_venda)}</strong></div>
                ${e.preco_compra !== null && e.preco_compra !== undefined ? `<div class="linha">Preço de compra: <strong>${fmtBRL(e.preco_compra)}</strong></div>` : ""}
                <div class="linha">Despachar até: <strong>${e.limite_envio ? fmtData(e.limite_envio) : "—"}</strong></div>
                ${e.pode_antes ? '<div class="linha">↩️ <strong>Pode enviar antes</strong> — esse dia é só o limite</div>' : ""}
                <div class="linha">Entrega estimada: <strong>${fmtData(e.entrega_estimada)}</strong></div>
                ${e.tipo_logistica ? `<div class="linha">Logística: ${e.tipo_logistica}</div>` : ""}
              </div>`;
          });
          const dg2 = d.diag || {};
          if (lista.some((e) => !e.limite_envio)) {
            html += `<div class="linha"><small>Diagnóstico: ${dg2.sla_exemplo ? "sla " + esc(dg2.sla_exemplo) + " · " : ""}${dg2.amostra_chaves ? "campos " + esc(JSON.stringify(dg2.amostra_chaves)) : ""}</small></div>`;
          }
          box.innerHTML = html;
        }

        function render() {
          const box = document.getElementById("lista-itens");
          if (guiaAtual === "envios") { renderEnvios(false); return; }
          box.className = visao === "grade" ? "modo-grade" : "";
          const resumoBox = document.getElementById("resumo-sem-estoque");
          const busca = (document.getElementById("busca-nome").value || "").trim().toLowerCase();

          if (guiaAtual === "vendidos") {
            const regs = (estoqueCache.vendas || []).filter((v) => {
              const condDiv = divisaoFiltro === "ALL" || obterDivisao(v) === divisaoFiltro;
              const condBusca = !busca || String(v.nome || "").toLowerCase().includes(busca);
              return condDiv && condBusca;
            });
            const lista = ordenarLista(regs);
            const r = calcVendas(lista);
            document.getElementById("resumo-topo").textContent = `Vendidos: ${r.unidades} unidade(s) em ${lista.length} venda(s)`;
            atualizarStatusVendas();
            const barraVendas = `<div class="linha" id="vendas-status" style="margin:0 0 6px;"><small>Verificando vendas do ML...</small></div><div class="acoes" style="margin:0 0 8px;">
                <button class="btn-sm" onclick="puxarVendasMl(0)">Puxar vendas do ML</button>
                <button class="btn-sm" onclick="puxarVendasMl(7)">Importar 7 dias</button>
                <button class="btn-sm" onclick="diagVendas()">Conferir</button></div>`;
            resumoBox.innerHTML = barraVendas + (lista.length ? `
              <div class="resumo-card">
                <div>Compra: <strong>${fmtBRL(r.compra)}</strong> · Vendido: <strong>${fmtBRL(r.receita)}</strong></div>
                <div>Recebido: <strong>${fmtBRL(r.posTaxas)}</strong></div>
                <div>Lucro total (este filtro): <strong class="${r.lucro >= 0 ? "lucro-ok" : "lucro-neg"}">${fmtBRL(r.lucro)}</strong></div>
              </div>` : "");
            if (!lista.length) {
              box.innerHTML = '<div class="vazio">Nenhuma venda registrada neste filtro.</div>';
              return;
            }
            const grupos = agruparVendas(lista);
            box.innerHTML = grupos.map((g) => {
              const r = calcVendas(g.regs);
              const uTot = r.unidades;
              const uPreco = g.regs.reduce((a, v) => a + ((v.preco_venda !== null && v.preco_venda !== undefined) ? Number(v.unidades || 1) : 0), 0);
              const compraMedia = uPreco ? r.compra / uPreco : g.regs.reduce((a, v) => a + Number(v.preco_compra || 0) * Number(v.unidades || 1), 0) / Math.max(1, uTot);
              const vendaMedia = uPreco ? r.receita / uPreco : null;
              const recMedio = uPreco ? r.posTaxas / uPreco : null;
              const lucroUn = uPreco ? r.lucro / uPreco : null;
              const cls = !uPreco ? "" : (r.lucro >= 0 ? "lucro-ok" : "lucro-neg");
              const ultima = Math.max(...g.regs.map((v) => Number(v.vendido_em || 0)));
              const data = ultima ? new Date(ultima).toLocaleDateString("pt-BR") : "";
              const med = g.regs.length > 1 ? " (média)" : "";
              return `
                <div class="item">
                  <div class="item-header">
                    ${renderThumb(g)}
                    <div class="item-body">
                      <div class="item-top">
                        <div class="item-nome">${esc(g.nome)}</div>
                        <div class="qtd-badge zero">${uTot} un.</div>
                      </div>
                      <div class="tag-div">${esc(obterDivisao(g))} · ${nomeLocal(g.local)}</div>
                    </div>
                  </div>
                  <div class="linha">Preço de compra: <strong>${fmtBRL(compraMedia)}</strong></div>
                  <div class="linha">Preço de venda${med}: <strong>${vendaMedia !== null ? fmtBRL(vendaMedia) : "—"}</strong></div>
                  <div class="linha">Recebido${med}: <strong>${recMedio !== null ? fmtBRL(recMedio) : "—"}</strong></div>
                  <div class="linha">Lucro por unidade: <span class="${cls}">${lucroUn !== null ? fmtBRL(lucroUn) : "—"}</span></div>
                  <div class="linha">Lucro total (${uTot} un.): <span class="${cls}">${uPreco ? fmtBRL(r.lucro) : "—"}</span></div>
                  <details class="reg">
                    <summary>${g.regs.length} registro(s) · ver / editar</summary>
                    ${g.regs.map(registroVendaHtml).join("")}
                  </details>
                </div>
              `;
            }).join("");
            return;
          }

          if (guiaAtual === "sem_estoque") {
            const zerados = [
              ...(estoqueCache.canoas || []).map((i) => ({ ...i, _local: "canoas" })),
              ...(estoqueCache.mgo || []).map((i) => ({ ...i, _local: "mgo" })),
            ].filter((i) => {
              const condZero = Number(i.quantidade || 0) === 0;
              const condDiv = divisaoFiltro === "ALL" || obterDivisao(i) === divisaoFiltro;
              const condBusca = !busca || String(i.nome || "").toLowerCase().includes(busca);
              return condZero && condDiv && condBusca;
            });

            const itens = ordenarLista(zerados);
            document.getElementById("resumo-topo").textContent =
              `Sem estoque / Já vendidos: ${itens.length} item(ns)`;

            let somaCompra = 0, somaVenda = 0, somaTaxa = 0, somaFinal = 0, somaLucro = 0, comVendaCount = 0;
            itens.forEach((it) => {
              const c = Number(it.preco_compra || 0);
              const v = (it.preco_venda !== null && it.preco_venda !== undefined) ? Number(it.preco_venda) : null;
              const t = (it.taxa !== null && it.taxa !== undefined) ? Number(it.taxa) : 0;
              somaCompra += c;
              if (v !== null) {
                comVendaCount += 1;
                somaVenda += v;
                somaTaxa += t;
                somaFinal += (v - t);
                somaLucro += (v - t - c);
              }
            });

            resumoBox.innerHTML = itens.length ? `
              <div class="resumo-card">
                <div><strong>Resumo (${comVendaCount} com venda informada):</strong></div>
                <div>Compra total: <strong>${fmtBRL(somaCompra)}</strong> · Venda total: <strong>${fmtBRL(somaVenda)}</strong> · Taxas: <strong>${fmtBRL(somaTaxa)}</strong></div>
                <div>Preço final total: <strong>${fmtBRL(somaFinal)}</strong> · Lucro total: <strong class="${somaLucro >= 0 ? "lucro-ok" : "lucro-neg"}">${fmtBRL(somaLucro)}</strong></div>
              </div>
            ` : "";

            if (!itens.length) {
              box.innerHTML = '<div class="vazio">Nenhum item sem estoque neste filtro.</div>';
              return;
            }

            box.innerHTML = itens.map((item) => {
              const compra = Number(item.preco_compra || 0);
              const venda = (item.preco_venda !== null && item.preco_venda !== undefined) ? Number(item.preco_venda) : null;
              const taxa = (item.taxa !== null && item.taxa !== undefined) ? Number(item.taxa) : 0;
              const precoFinal = (venda !== null) ? (venda - taxa) : null;
              const lucro = (venda !== null) ? (venda - taxa - compra) : null;
              const lucroClasse = lucro === null ? "" : (lucro >= 0 ? "lucro-ok" : "lucro-neg");

              return `
                <div class="item">
                  <div class="item-header">
                    ${renderThumb(item)}
                    <div class="item-body">
                      <div class="item-top">
                        <div class="item-nome">${item.nome}</div>
                        <div class="qtd-badge zero">Qtd: 0</div>
                      </div>
                      <div class="tag-div">${obterDivisao(item)}</div>
                    </div>
                  </div>
                  <div class="linha">Preço de compra: <strong>${fmtBRL(compra)}</strong></div>
                  <div class="linha">Preço de venda: <strong>${venda !== null ? fmtBRL(venda) : "—"}</strong></div>
                  <div class="linha">Taxa: <strong>${venda !== null ? fmtBRL(taxa) : "—"}</strong></div>
                  <div class="linha">Preço final: <strong>${precoFinal !== null ? fmtBRL(precoFinal) : "—"}</strong></div>
                  <div class="linha">Lucro: <span class="${lucroClasse}">${lucro !== null ? fmtBRL(lucro) : "—"}</span></div>
                  <div class="venda-box">
                    <input id="venda-${item.id}" type="number" step="0.01" placeholder="Venda (R$)" value="${venda !== null ? venda : ""}" />
                    <input id="taxa-${item.id}" type="number" step="0.01" placeholder="Taxa (R$)" value="${venda !== null ? taxa : ""}" />
                    <button class="btn-sm" onclick="salvarVenda('${item._local}', '${item.id}')">Salvar</button>
                  </div>
                  <div class="acoes">
                    <button class="btn-sm" onclick="reporUm('${item._local}', '${item.id}')">+1 estoque</button>
                  </div>
                </div>
              `;
            }).join("");
            return;
          }

          resumoBox.innerHTML = "";
          const baseLista = (estoqueCache[guiaAtual] || []).filter((i) => Number(i.quantidade || 0) > 0);
          const filtrados = baseLista.filter((i) => {
            const condDiv = divisaoFiltro === "ALL" || obterDivisao(i) === divisaoFiltro;
            const condBusca = !busca || String(i.nome || "").toLowerCase().includes(busca);
            return condDiv && condBusca;
          });

          const itens = ordenarLista(filtrados);
          const totalUnidades = itens.reduce((acc, i) => acc + Number(i.quantidade || 0), 0);
          const tituloGuia = guiaAtual === "canoas" ? "Canoas" : "Montenegro";
          document.getElementById("resumo-topo").textContent =
            `${tituloGuia}: ${itens.length} produto(s) · ${totalUnidades} un.`;

          if (!itens.length) {
            box.innerHTML = '<div class="vazio">Nenhum produto encontrado neste filtro.</div>';
            return;
          }

          box.innerHTML = itens.map((item) => {
            const qtdNum = Number(item.quantidade || 0);
            const mediaMl = (item.preco_medio_ml !== null && item.preco_medio_ml !== undefined) ? Number(item.preco_medio_ml) : null;
            const ganhoEst = (item.ganho_estimado_venda !== null && item.ganho_estimado_venda !== undefined) ? Number(item.ganho_estimado_venda) : null;
            const ganhoReal = (item.ganho_real !== null && item.ganho_real !== undefined) ? Number(item.ganho_real) : null;
            const ganhoClasse = ganhoReal === null ? "" : (ganhoReal >= 0 ? "lucro-ok" : "lucro-neg");
            const porFora = !!item.por_fora;
            const semCodigo = !item.ml_item_id && !porFora;
            const recVal = (item.recebo_ml !== null && item.recebo_ml !== undefined) ? Number(item.recebo_ml) : null;
            const outro = guiaAtual === "canoas" ? "Montenegro" : "Canoas";
            const linhasPreco = porFora ? `
                <div class="linha">Valor a receber: <strong>${recVal !== null ? fmtBRL(recVal) : "—"}</strong></div>` : `
                <div class="linha">Preço de venda (ML): <strong>${mediaMl !== null ? fmtBRL(mediaMl) : "—"}</strong></div>
                <div class="linha">Recebido: <strong>${recVal !== null ? fmtBRL(recVal) : "—"}</strong></div>`;
            const boxes = porFora ? `
                <div class="vinculo-box">
                  <input id="rec-${item.id}" onchange="salvarRecebo('${guiaAtual}', '${item.id}', true)" type="number" step="0.01" placeholder="Valor a receber" value="${recVal !== null ? recVal : ""}" />
                  <button class="btn-sm" onclick="salvarRecebo('${guiaAtual}', '${item.id}')">Salvar</button>
                </div>` : `
                ${semCodigo ? `
                <div class="vinculo-box">
                  <input id="pml-${item.id}" onchange="salvarPrecoMl('${guiaAtual}', '${item.id}', true)" type="number" step="0.01" placeholder="Preço no ML (R$)" value="${mediaMl !== null ? mediaMl : ""}" />
                  <button class="btn-sm" onclick="salvarPrecoMl('${guiaAtual}', '${item.id}')">Salvar</button>
                </div>` : ""}
                <div class="vinculo-box">
                  <input id="mlb-${item.id}" type="text" placeholder="Código da venda" value="${esc(String(item.ml_item_id || "").replace("MLB", ""))}" />
                  <button class="btn-sm" onclick="vincularMlb('${guiaAtual}', '${item.id}')">Vincular</button>
                </div>
                ${recVal === null ? `
                <div class="vinculo-box">
                  <input id="rec-${item.id}" onchange="salvarRecebo('${guiaAtual}', '${item.id}', true)" type="number" step="0.01" placeholder="Digite quanto recebe" />
                  <button class="btn-sm" onclick="salvarRecebo('${guiaAtual}', '${item.id}')">Salvar</button>
                </div>` : ""}`;
            return `
              <div class="item">
                <div class="item-header">
                  ${renderThumb(item)}
                  <div class="item-body">
                    <div class="item-top">
                      <div class="item-nome">${esc(item.nome)}</div>
                      <div class="qtd-badge">Qtd: ${qtdNum}</div>
                    </div>
                    <div class="tag-div">${esc(obterDivisao(item))}${porFora ? " · por fora" : ""}</div>
                  </div>
                </div>
                <div class="linha">Preço de compra: <strong>${fmtBRL(item.preco_compra)}</strong></div>
                ${linhasPreco}
                <div class="linha">Lucro: <span class="${ganhoClasse}">${ganhoReal !== null ? fmtBRL(ganhoReal) : "—"}</span></div>
                ${boxes}
                <details class="reg">
                  <summary>Editar</summary>
                  <div class="grid" id="ed-${item.id}">
                    <input class="full" id="ed-nome-${item.id}" type="text" placeholder="Nome" value="${esc(item.nome)}" />
                    <input id="ed-qtd-${item.id}" type="number" min="0" step="1" placeholder="Quantidade" value="${qtdNum}" />
                    <input id="ed-compra-${item.id}" type="number" min="0" step="0.01" placeholder="Preço de compra" value="${item.preco_compra !== null && item.preco_compra !== undefined ? item.preco_compra : ""}" />
                    ${porFora ? "" : `<input id="ed-venda-${item.id}" type="number" min="0" step="0.01" placeholder="Preço de venda (ML)" value="${mediaMl !== null ? mediaMl : ""}" />`}
                    <input id="ed-rec-${item.id}" type="number" min="0" step="0.01" placeholder="${porFora ? "Valor a receber" : "Recebido"}" value="${recVal !== null ? recVal : ""}" />
                    ${porFora ? "" : `<input class="full" id="ed-cod-${item.id}" type="text" placeholder="Código da venda" value="${esc(String(item.ml_item_id || "").replace("MLB", ""))}" />`}
                    <select class="full" id="ed-cat-${item.id}">
                      ${categoriasLista(obterDivisao(item)).map((c) => `<option value="${esc(c)}" ${c === obterDivisao(item) ? "selected" : ""}>${esc(c)}</option>`).join("")}
                    </select>
                    <input class="full" type="file" accept="image/*" onchange="trocarFoto('${guiaAtual}', '${item.id}', this)" />
                    <button class="btn-add full" onclick="salvarEdicao('${guiaAtual}', '${item.id}', ${porFora})">Salvar alterações</button>
                  </div>
                </details>
                <div class="acoes">
                  ${porFora ? "" : `<button class="btn-sm" onclick="baixarUm('${guiaAtual}', '${item.id}')">-1 (venda)</button>`}
                  <button class="btn-sm" onclick="reporUm('${guiaAtual}', '${item.id}')">+1 estoque</button>
                  <button class="btn-sm" onclick="transferirItem('${guiaAtual}', '${item.id}')">➜ ${outro}</button>
                  <button class="btn-sm btn-roxo" title="Venda local (fora do ML)" onclick="vendaLocal('${guiaAtual}', '${item.id}')">Venda local</button>
                </div>
                <div class="acoes">
                  <button class="btn-sm" onclick="removerUnidade('${guiaAtual}', '${item.id}')">Remover 1 un. (sem venda)</button>
                  <button class="btn-sm" onclick="removerItem('${guiaAtual}', '${item.id}')">Remover item (sem venda)</button>
                </div>
              </div>
            `;
          }).join("");
        }

        async function salvarNoGithub() {
          const btn = document.getElementById("btn-github");
          if (btn.disabled) return;
          const antes = btn.textContent;
          const barra = document.getElementById("barra-salvar");
          const fill = document.getElementById("barra-fill");
          const txt = document.getElementById("barra-txt");
          btn.disabled = true;
          btn.textContent = "Salvando...";
          barra.style.display = "block";
          let pct = 0;
          const atualizar = () => { fill.style.width = pct + "%"; txt.textContent = "Salvando... " + Math.round(pct) + "%"; };
          atualizar();
          const timer = setInterval(() => { pct = Math.min(90, pct + (90 - pct) * 0.08 + 0.5); atualizar(); }, 150);
          let ok = false;
          let msg = "";
          try {
            const resp = await fetch("/api/github/salvar-estoque", { method: "POST" });
            const d = await resp.json();
            ok = resp.ok && d.ok;
            msg = ok ? `Salvo no GitHub: ${d.arquivo} (branch ${d.branch}).` : "Não salvou: " + (d.error || "erro desconhecido");
          } catch (e) {
            msg = "Erro de rede ao salvar no GitHub.";
          }
          clearInterval(timer);
          if (ok) { pct = 100; atualizar(); txt.textContent = "Salvo 100%"; }
          else { txt.textContent = "Falhou"; fill.style.background = "#ef4444"; }
          setStatus(msg);
          setTimeout(() => {
            barra.style.display = "none";
            fill.style.background = "";
            fill.style.width = "0%";
            btn.disabled = false;
            btn.textContent = antes;
          }, ok ? 1200 : 2500);
        }

        async function restaurarBackup(input) {
          const f = input.files && input.files[0];
          input.value = "";
          if (!f) return;
          let raw;
          try { raw = JSON.parse(await f.text()); } catch (e) { setStatus("Arquivo inválido."); return; }
          const n = ((raw.canoas || []).length) + ((raw.mgo || []).length);
          if (!(await confirmar(`Restaurar este backup (${n} itens, ${(raw.vendas || []).length} vendas)? O estoque atual é substituído (uma cópia dele é guardada).`, "Restaurar"))) return;
          const r = await postJSON("/api/estoque/restaurar", raw);
          setStatus(r.ok ? "Backup restaurado." : (r.data.error || "Não restaurou."));
          await carregar();
        }

        async function removerItem(loc, itemId) {
          if (!(await confirmar("Remover este item do catálogo? NÃO será contado como venda.", "Remover item"))) return;
          const resp = await fetch("/api/estoque/remover", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local: loc, item_id: itemId })
          });
          if (!resp.ok) setStatus("Não consegui remover o item.");
          await carregar();
        }

        async function salvarRecebo(loc, itemId, silencioso) {
          const raw = document.getElementById(`rec-${itemId}`).value.trim().replace(",", ".");
          const v = raw === "" ? 0 : parseFloat(raw);
          if (isNaN(v)) { setStatus("Valor inválido."); return; }
          await fetch("/api/estoque/atualizar-item", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local: loc, item_id: itemId, recebo_ml: v })
          });
          if (silencioso) { setStatus("Salvo ✓"); return; }
          await carregar();
        }

        async function vincularMlb(loc, itemId) {
          const mlb = document.getElementById(`mlb-${itemId}`).value.trim();
          const resp = await fetch("/api/estoque/atualizar-item", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local: loc, item_id: itemId, ml_item_id: mlb })
          });
          const data = await resp.json();
          if (resp.ok && data.ok) {
            await buscarMlItem(loc, itemId);
          } else {
            setStatus("Falha ao vincular o código da venda.");
          }
        }

        async function buscarMlItem(loc, itemId) {
          const btn = document.getElementById(`btn-ml-${itemId}`);
          if (btn) {
            btn.textContent = "Buscando...";
            btn.disabled = true;
          }
          setStatus("");
          try {
            const resp = await fetch("/api/estoque/sincronizar-ml", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ local: loc, item_id: itemId, forcar_catalogo: true })
            });
            const data = await resp.json();
            if (!resp.ok || !data.ok) {
              setStatus(data.error || "Não foi possível puxar.");
            } else {
              const origem = data.ml?.origem || "ok";
              setStatus(`Origem: ${origem}${data.ml?.item_id ? " (" + data.ml.item_id + ")" : ""}`);
            }
            await carregar();
          } catch (e) {
            setStatus("Erro de rede ao consultar.");
          } finally {
            if (btn) {
              btn.textContent = "Buscar ML";
              btn.disabled = false;
            }
          }
        }

        let ultimaGuiaLocal = "canoas";

        function esc(t) {
          return String(t === null || t === undefined ? "" : t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
        }

        let modoAdd = "ml";
        let fotoPF = null;

        function alternarAdd() {
          const pn = document.getElementById("add-painel");
          const abrir = pn.style.display === "none";
          pn.style.display = abrir ? "block" : "none";
          document.getElementById("btn-add-toggle").textContent = abrir ? "➖ Fechar" : "➕ Adicionar item";
        }

        function abrirAdd() {
          document.getElementById("add-painel").style.display = "block";
          document.getElementById("btn-add-toggle").textContent = "➖ Fechar";
        }

        function setModoAdd(m) {
          modoAdd = m;
          document.getElementById("modo-ml").classList.toggle("active", m === "ml");
          document.getElementById("modo-fora").classList.toggle("active", m === "fora");
          document.getElementById("form-ml").style.display = m === "ml" ? "grid" : "none";
          document.getElementById("form-fora").style.display = m === "fora" ? "grid" : "none";
        }

        function atualizarLucroPF() {
          const pago = parseFloat((document.getElementById("pf-pago").value || "").replace(",", "."));
          const rec = parseFloat((document.getElementById("pf-receber").value || "").replace(",", "."));
          const el = document.getElementById("pf-lucro");
          if (isNaN(pago) || isNaN(rec)) { el.textContent = "Lucro: —"; return; }
          const l = rec - pago;
          el.innerHTML = `Lucro: <span class="${l >= 0 ? "lucro-ok" : "lucro-neg"}">${fmtBRL(l)}</span>`;
        }

        function escolherFoto(input, prevId) {
          fotoPF = null;
          const prev = document.getElementById(prevId || "pf-prev");
          prev.style.display = "none";
          const f = input.files && input.files[0];
          if (!f) return;
          const rd = new FileReader();
          rd.onload = () => {
            const img = new Image();
            img.onload = () => {
              function gerar(max, q) {
                const esc2 = Math.min(1, max / Math.max(img.width, img.height));
                const cv = document.createElement("canvas");
                cv.width = Math.max(1, Math.round(img.width * esc2));
                cv.height = Math.max(1, Math.round(img.height * esc2));
                const cx = cv.getContext("2d");
                cx.fillStyle = "#ffffff";
                cx.fillRect(0, 0, cv.width, cv.height);
                cx.drawImage(img, 0, 0, cv.width, cv.height);
                return cv.toDataURL("image/jpeg", q);
              }
              let url = gerar(560, 0.8);
              if (url.length > 380000) url = gerar(380, 0.55);
              fotoPF = url;
              prev.src = url;
              prev.style.display = "block";
            };
            img.src = rd.result;
          };
          rd.readAsDataURL(f);
        }

        async function salvarEdicao(loc, itemId, porFora) {
          const it = (estoqueCache[loc] || []).find((x) => x.id === itemId);
          if (!it) return;
          const num = (id) => {
            const el = document.getElementById(id);
            if (!el || el.value.trim() === "") return null;
            const n = parseFloat(el.value.replace(",", "."));
            return isNaN(n) ? null : n;
          };
          const body = { local: loc, item_id: itemId };
          const nome = document.getElementById(`ed-nome-${itemId}`).value.trim();
          if (nome && nome !== it.nome) body.nome = nome;
          const q = num(`ed-qtd-${itemId}`);
          if (q !== null && Math.floor(q) !== Number(it.quantidade)) body.quantidade = Math.max(0, Math.floor(q));
          const c = num(`ed-compra-${itemId}`);
          if (c !== null && c !== Number(it.preco_compra)) body.preco_compra = c;
          const rec = num(`ed-rec-${itemId}`);
          if (rec !== null && rec > 0 && rec !== Number(it.recebo_ml)) {
            body.recebo_ml = rec;
            if (porFora) body.preco_medio_ml = rec;
          }
          if (!porFora) {
            const v = num(`ed-venda-${itemId}`);
            if (v !== null && v !== Number(it.preco_medio_ml)) body.preco_medio_ml = v;
          }
          let codigoMudou = false;
          if (!porFora) {
            const cod = document.getElementById(`ed-cod-${itemId}`).value.trim();
            const atual = String(it.ml_item_id || "").replace("MLB", "");
            if (cod !== atual) { body.ml_item_id = cod; codigoMudou = !!cod; }
          }
          const cat = document.getElementById(`ed-cat-${itemId}`).value;
          if (cat && cat !== obterDivisao(it)) body.divisao = cat;
          if (Object.keys(body).length <= 2) { setStatus("Nada para alterar."); return; }
          const r = await postJSON("/api/estoque/atualizar-item", body);
          setStatus(r.ok ? "Alterações salvas ✓" : (r.data.erro || r.data.error || "Não salvou."));
          await carregar();
          if (r.ok && codigoMudou) await buscarMlItem(loc, itemId);
        }

        function categoriasLista(atual) {
          const base = ["tech", "cozinha", "ferramentas", "ventiladores", "sem categoria", "geral"];
          const extra = [];
          ["canoas", "mgo"].forEach((l) => (estoqueCache[l] || []).forEach((it) => extra.push(obterDivisao(it))));
          const todas = Array.from(new Set(base.concat(extra, [atual]))).filter(Boolean);
          return todas;
        }

        async function mudarCategoria(loc, itemId, valor) {
          const r = await postJSON("/api/estoque/atualizar-item", { local: loc, item_id: itemId, divisao: valor });
          setStatus(r.ok ? "Categoria alterada ✓" : (r.data.erro || r.data.error || "Não alterou."));
          await carregar();
        }

        function reduzirImagem(file) {
          return new Promise((resolve) => {
            const rd = new FileReader();
            rd.onload = () => {
              const img = new Image();
              img.onload = () => {
                const gerar = (max, q) => {
                  const k = Math.min(1, max / Math.max(img.width, img.height));
                  const cv = document.createElement("canvas");
                  cv.width = Math.max(1, Math.round(img.width * k));
                  cv.height = Math.max(1, Math.round(img.height * k));
                  const cx = cv.getContext("2d");
                  cx.fillStyle = "#ffffff";
                  cx.fillRect(0, 0, cv.width, cv.height);
                  cx.drawImage(img, 0, 0, cv.width, cv.height);
                  return cv.toDataURL("image/jpeg", q);
                };
                let url = gerar(560, 0.8);
                if (url.length > 380000) url = gerar(380, 0.55);
                resolve(url);
              };
              img.onerror = () => resolve(null);
              img.src = rd.result;
            };
            rd.onerror = () => resolve(null);
            rd.readAsDataURL(file);
          });
        }

        async function trocarFoto(loc, itemId, input) {
          const f = input.files && input.files[0];
          input.value = "";
          if (!f) return;
          setStatus("Enviando foto...");
          const url = await reduzirImagem(f);
          if (!url) { setStatus("Não consegui ler a imagem."); return; }
          const r = await postJSON("/api/estoque/atualizar-item", { local: loc, item_id: itemId, imagem_ml: url });
          setStatus(r.ok ? "Foto salva ✓" : (r.data.erro || r.data.error || "Não salvou a foto."));
          await carregar();
        }

        function usarNoCadastro(codigo) {
          selecionarGuia(ultimaGuiaLocal);
          abrirAdd();
          setModoAdd("ml");
          document.getElementById("mlb-add").value = codigo;
          document.getElementById("card-add").scrollIntoView({ behavior: "smooth", block: "start" });
        }

        async function carregarNovosAnuncios() {
          const box = document.getElementById("novos-anuncios");
          try {
            const r = await fetch("/api/novos-anuncios");
            if (!r.ok) return;
            const d = await r.json();
            const lista = (d.novos || []).slice(0, 8);
            if (!lista.length) { box.innerHTML = ""; return; }
            box.innerHTML = `<div class="resumo-card"><strong>🆕 Novos anúncios no ML (${(d.novos || []).length})</strong>` + lista.map((a) => {
              const codigo = String(a.id || "").replace("MLB", "");
              return `<div style="margin-top:8px; border-top:1px solid rgba(255,255,255,0.08); padding-top:8px;">
                <div>${esc(a.titulo)}</div>
                <div>Código: <strong>${esc(codigo)}</strong>${a.preco !== null && a.preco !== undefined ? " · " + fmtBRL(a.preco) : ""}</div>
                <div class="acoes">
                  <button class="btn-sm" onclick="usarNoCadastro('${esc(codigo)}')">Adicionar</button>
                  <button class="btn-sm" onclick="dispensarNovo('${esc(a.id)}')">Dispensar</button>
                </div></div>`;
            }).join("") + `<div class="acoes"><button class="btn-sm" onclick="dispensarNovo('todos')">Dispensar todos</button></div></div>`;
          } catch (e) {}
        }

        async function dispensarNovo(id) {
          await postJSON("/api/novos-anuncios/dispensar", { id });
          carregarNovosAnuncios();
        }

        async function adicionarItem() {
          let body;
          if (modoAdd === "fora") {
            const nome = document.getElementById("pf-nome").value.trim();
            const pago = parseFloat((document.getElementById("pf-pago").value || "").replace(",", "."));
            const rec = parseFloat((document.getElementById("pf-receber").value || "").replace(",", "."));
            const q = parseInt(document.getElementById("pf-qtd").value || "1", 10);
            if (!nome || isNaN(pago) || isNaN(rec)) { setStatus("Informe nome, valor pago e valor a receber."); return; }
            body = {
              local: document.getElementById("pf-local").value, nome, quantidade: isNaN(q) ? 1 : q,
              preco_compra: pago, divisao: document.getElementById("pf-divisao").value,
              por_fora: true, valor_receber: rec, imagem: fotoPF
            };
          } else {
            const nome = document.getElementById("nome").value.trim();
            const quantidade = parseInt(document.getElementById("qtd").value || "1", 10);
            const preco_compra = parseFloat((document.getElementById("preco").value || "0").replace(",", "."));
            const ml_item_id = document.getElementById("mlb-add").value.trim() || null;
            if ((!nome && !ml_item_id) || isNaN(preco_compra)) {
              setStatus("Informe o código da venda (ou o nome) e o preço de compra.");
              return;
            }
            body = {
              local: document.getElementById("local-select").value, nome,
              quantidade: isNaN(quantidade) ? 1 : quantidade, preco_compra,
              divisao: document.getElementById("divisao-select").value, ml_item_id,
              preco_ml: null,
              imagem: fotoPF
            };
          }
          const r = await postJSON("/api/estoque", body);
          if (!r.ok) { setStatus(r.data.error || r.data.erro || "Não consegui adicionar o item."); return; }
          ["nome", "preco", "mlb-add", "pf-nome", "pf-pago", "pf-receber", "pf-foto", "ml-foto"].forEach((i) => { document.getElementById(i).value = ""; });
          document.getElementById("qtd").value = "1";
          document.getElementById("pf-qtd").value = "1";
          document.getElementById("pf-prev").style.display = "none";
          document.getElementById("ml-prev").style.display = "none";
          fotoPF = null;
          atualizarLucroPF();
          document.getElementById("add-painel").style.display = "none";
          document.getElementById("btn-add-toggle").textContent = "➕ Adicionar item";
          guiaAtual = body.local;
          await carregar();
          if (modoAdd === "ml" && r.data.item && r.data.item.id && !body.ml_item_id && body.preco_ml === null) {
            await buscarMlItem(body.local, r.data.item.id);
          }
        }

        async function vendaLocal(loc, itemId) {
          const it = (estoqueCache[loc] || []).find((x) => x.id === itemId);
          if (!it) return;
          const pad = it.recebo_ml !== null && it.recebo_ml !== undefined ? it.recebo_ml : (it.preco_medio_ml || "");
          const v = await pedirNumero("Venda local", `${it.nome}\nPor quanto foi vendido (1 un.)?`, pad);
          if (v === null || v < 0) return;
          const r = await postJSON("/api/estoque/venda-local", { local: loc, item_id: itemId, preco_venda: v, unidades: 1 });
          setStatus(r.ok ? `Venda local registrada. Lucro: ${fmtBRL(v - Number(it.preco_compra || 0))}` : (r.data.error || "Não registrou."));
          await carregar();
        }

        async function transferirItem(loc, itemId) {
          const it = (estoqueCache[loc] || []).find((x) => x.id === itemId);
          if (!it) return;
          const destino = loc === "canoas" ? "Montenegro" : "Canoas";
          let q = 1;
          if (Number(it.quantidade) > 1) {
            q = await pedirNumero("Transferir para " + destino, `${it.nome}\nQuantas unidades? (há ${it.quantidade})`, 1);
            if (q === null) return;
            q = Math.floor(q);
          } else if (!(await confirmar(`Mover "${it.nome}" para ${destino}?`, "Transferir"))) return;
          const r = await postJSON("/api/estoque/transferir", { local: loc, item_id: itemId, quantidade: q });
          setStatus(r.ok ? `Transferido ${q} un. para ${destino}.` : (r.data.error || "Não transferiu."));
          await carregar();
        }

        async function removerUnidade(loc, itemId) {
          if (!(await confirmar("Remover 1 unidade? NÃO será contada como venda.", "Remover 1 un."))) return;
          const r = await postJSON("/api/estoque/remover", { local: loc, item_id: itemId, unidades: 1 });
          if (!r.ok) setStatus(r.data.error || "Não consegui remover.");
          await carregar();
        }

        async function salvarPrecoMl(loc, itemId, silencioso) {
          const v = parseFloat(document.getElementById(`pml-${itemId}`).value.replace(",", "."));
          if (isNaN(v)) { setStatus("Valor inválido."); return; }
          await postJSON("/api/estoque/atualizar-item", { local: loc, item_id: itemId, preco_medio_ml: v });
          if (silencioso) { setStatus("Salvo ✓"); return; }
          await carregar();
        }

        function agruparVendas(lista) {
          const mapa = new Map();
          lista.forEach((v) => {
            const chave = (v.local || "") + "|" + (v.ml_item_id || String(v.nome || "").trim().toLowerCase()) + "|" + ((v.preco_venda !== null && v.preco_venda !== undefined) ? Number(v.preco_venda).toFixed(2) : "sem-preco");
            if (!mapa.has(chave)) mapa.set(chave, { nome: v.nome, local: v.local, divisao: v.divisao, imagem_ml: v.imagem_ml, regs: [] });
            const g = mapa.get(chave);
            if (!g.imagem_ml && v.imagem_ml) g.imagem_ml = v.imagem_ml;
            g.regs.push(v);
          });
          return Array.from(mapa.values());
        }

        function registroVendaHtml(v) {
          const u = Number(v.unidades || 1);
          const c = Number(v.preco_compra || 0);
          const pv = (v.preco_venda !== null && v.preco_venda !== undefined) ? Number(v.preco_venda) : null;
          const tx = Number(v.taxa || 0);
          const lucroTot = pv !== null ? (pv - tx - c) * u : null;
          const cls = lucroTot === null ? "" : (lucroTot >= 0 ? "lucro-ok" : "lucro-neg");
          const origem = v.origem === "local" ? "Venda local" : (v.api_order_id ? "ML" : "manual");
          const data = v.vendido_em ? new Date(Number(v.vendido_em)).toLocaleDateString("pt-BR") : "";
          return `
            <div class="reg-linha">
              <div class="linha">${origem} · ${u} un. · Lucro: <span class="${cls}">${lucroTot !== null ? fmtBRL(lucroTot) : "—"}</span>${v.estimado ? " (estimado)" : ""}</div>
              <div class="venda-box">
                <input id="rv-nome-${v.id}" onchange="salvarRegistroVenda('${v.id}', true)" type="text" placeholder="Nome" value="${esc(v.nome)}" />
                <input id="rv-compra-${v.id}" onchange="salvarRegistroVenda('${v.id}', true)" type="number" step="0.01" placeholder="Preço de compra" value="${c}" />
                <input id="rv-venda-${v.id}" onchange="salvarRegistroVenda('${v.id}', true)" type="number" step="0.01" placeholder="Venda (R$)" value="${pv !== null ? pv : ""}" />
                <input id="rv-rec-${v.id}" onchange="salvarRegistroVenda('${v.id}', true)" type="number" step="0.01" placeholder="Recebido (R$)" value="${pv !== null ? (pv - tx).toFixed(2) : ""}" />
                <input id="rv-un-${v.id}" onchange="salvarRegistroVenda('${v.id}', true)" type="number" min="1" step="1" placeholder="Un." value="${u}" />
                <button class="btn-sm" onclick="salvarRegistroVenda('${v.id}')">Salvar</button>
              </div>
              <div class="acoes"><button class="btn-sm" onclick="desfazerVenda('${v.id}')">Desfazer venda</button></div>
            </div>`;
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

        async function salvarVenda(loc, itemId) {
          const vRaw = document.getElementById(`venda-${itemId}`).value.trim().replace(",", ".");
          const tRaw = document.getElementById(`taxa-${itemId}`).value.trim().replace(",", ".");
          const preco_venda = vRaw === "" ? null : parseFloat(vRaw);
          const taxa = tRaw === "" ? 0.0 : parseFloat(tRaw);

          await fetch("/api/estoque/atualizar-venda", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              local: loc,
              item_id: itemId,
              preco_venda: (preco_venda !== null && isNaN(preco_venda)) ? null : preco_venda,
              taxa: isNaN(taxa) ? 0.0 : taxa
            })
          });
          await carregar();
        }

        atualizarBotaoVisao();
        iniciarSessao();
      </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html)


# ------------------------------------------------------------------
# LOGIN: Telegram (Mini App assinado) = passe livre; convidado = código "kssio"
# ------------------------------------------------------------------
CODIGO_CONVIDADO = os.getenv("CODIGO_CONVIDADO", "kssio").strip().lower()
CODIGO_TOTAL = os.getenv("CODIGO_TOTAL", "naonao").strip().lower()  # acesso total (igual ao Telegram): sem backup nem alertas
NOME_CONVIDADO = os.getenv("NOME_CONVIDADO", "kssio").strip() or "kssio"
TG_USUARIOS_LIBERADOS = {x.strip() for x in os.getenv("TG_USUARIOS_LIBERADOS", "").split(",") if x.strip()}
SESSAO_HORAS = 12
SESSOES: dict = {}
LOGIN_FALHAS: dict = {}
ROTAS_PROTEGIDAS = (
    "/api/estoque", "/api/vendas", "/api/envios", "/api/github",
    "/api/ml/anuncios", "/api/ml/catalogo", "/api/ml/buscar-produto", "/api/ml/simular", "/api/novos-anuncios",
)


def _validar_init_data(init_data: str) -> dict | None:
    """Confere a assinatura do Telegram Mini App (HMAC com o token do bot). Retorna o usuário ou None."""
    if not init_data or not TELEGRAM_BOT_TOKEN:
        return None
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        recebido = parsed.pop("hash", None)
        if not recebido:
            return None
        check = "\n".join(f"{k}={parsed[k]}" for k in sorted(parsed))
        segredo = hmac.new(b"WebAppData", TELEGRAM_BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(segredo, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, recebido):
            return None
        if time.time() - int(parsed.get("auth_date", "0")) > 86400:
            return None
        user = json.loads(parsed.get("user", "{}"))
        return user if isinstance(user, dict) and user.get("id") else None
    except Exception:
        return None


SEGREDO_ALEATORIO = secrets.token_hex(32)


def _segredo_sessao() -> bytes:
    seed = os.getenv("SESSAO_SEGREDO", "").strip() or f"{ML_CLIENT_SECRET}|{TELEGRAM_BOT_TOKEN}"
    if seed.strip("|") == "":
        seed = SEGREDO_ALEATORIO
    return hashlib.sha256(("sessao|" + seed).encode("utf-8")).digest()


def _criar_sessao(usuario: str, papel: str) -> str:
    """Token assinado (sem estado no servidor, sem prazo): vale até a pessoa fechar a página,
    mesmo que o servidor reinicie ou haja deploy no meio."""
    payload = base64.urlsafe_b64encode(json.dumps({"u": usuario, "p": papel, "t": int(time.time())}).encode("utf-8")).decode("ascii")
    sig = hmac.new(_segredo_sessao(), payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _sessao_valida(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    payload, _, sig = token.partition(".")
    esperado = hmac.new(_segredo_sessao(), payload.encode("ascii", "ignore"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, esperado):
        return None
    try:
        d = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")).decode("utf-8"))
        return {"usuario": d["u"], "papel": d["p"], "exp": 0}
    except Exception:
        return None


class LoginRequest(BaseModel):
    init_data: str | None = None
    codigo: str | None = None


def _nome_local_br(loc) -> str:
    return "Montenegro" if str(loc or "").lower() == "mgo" else "Canoas"


def _descrever_alteracao(path: str, b: dict, antes: dict) -> str:
    def item_nome():
        loc = str(b.get("local") or "").lower()
        for it in antes.get(loc, []):
            if it.get("id") == b.get("item_id"):
                return it.get("nome") or "item"
        return b.get("nome") or "item"

    def venda_nome():
        for v in antes.get("vendas", []):
            if v.get("id") == b.get("venda_id"):
                return v.get("nome") or "item"
        return "item"

    loc = _nome_local_br(b.get("local"))
    if path == "/api/estoque":
        quem = "item POR FORA" if b.get("por_fora") else "item"
        ref = b.get("nome") or (f"código {b.get('ml_item_id')}" if b.get("ml_item_id") else "sem nome")
        return f"adicionou {quem} '{ref}' ({b.get('quantidade', 1)} un., compra R$ {b.get('preco_compra')}) em {loc}"
    if path == "/api/estoque/baixar-venda":
        return f"deu baixa de {b.get('unidades', 1)} un. (venda ML) de '{item_nome()}' em {loc}"
    if path == "/api/estoque/venda-local":
        return f"registrou VENDA LOCAL de '{item_nome()}' por R$ {b.get('preco_venda')} em {loc}"
    if path == "/api/estoque/repor":
        return f"repôs {b.get('unidades', 1)} un. de '{item_nome()}' em {loc}"
    if path == "/api/estoque/remover":
        if b.get("unidades") is not None:
            return f"removeu {b.get('unidades')} un. de '{item_nome()}' em {loc} SEM contar venda"
        return f"removeu o item '{item_nome()}' de {loc} do catálogo (sem venda)"
    if path == "/api/estoque/transferir":
        destino = "Montenegro" if str(b.get("local")).lower() == "canoas" else "Canoas"
        return f"transferiu {b.get('quantidade', 1)} un. de '{item_nome()}' de {loc} para {destino}"
    if path in ("/api/estoque/atualizar-item", "/api/estoque/atualizar-venda"):
        campos = ", ".join(f"{k}={v}" for k, v in b.items() if k not in ("local", "item_id", "imagem_ml") and v is not None)
        return f"editou '{item_nome()}' em {loc} ({campos})"
    if path == "/api/vendas/atualizar":
        campos = ", ".join(f"{k}={v}" for k, v in b.items() if k != "venda_id" and v is not None)
        return f"editou uma venda de '{venda_nome()}' ({campos})"
    if path == "/api/vendas/desfazer":
        return f"desfez a venda de '{venda_nome()}'"
    if path == "/api/github/salvar-estoque":
        return "salvou o estoque no GitHub"
    if path == "/api/estoque/restaurar":
        return "RESTAUROU o estoque a partir de um backup"
    if path.startswith("/api/estoque/sincronizar-ml"):
        return "sincronizou itens com o ML"
    if path == "/api/novos-anuncios/dispensar":
        return "dispensou um aviso de anúncio novo"
    return f"fez uma alteração ({path})"


async def _avisar_alteracao(usuario: str, path: str, corpo: bytes, antes: dict):
    try:
        try:
            b = json.loads(corpo.decode("utf-8")) if corpo else {}
        except Exception:
            b = {}
        if not isinstance(b, dict):
            b = {}
        desc = _descrever_alteracao(path, b, antes)
        await _enviar_telegram(TELEGRAM_NOTIFY_CHAT_ID, f"👤 {usuario} alterou: {desc}")
    except Exception as exc:
        print(f"[LOGIN] falha ao avisar alteração: {exc}", flush=True)


class AuthMiddleware:
    """Exige sessão nas rotas do estoque. Convidado: cada alteração (POST) é avisada no Telegram."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(ROTAS_PROTEGIDAS):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        sessao = _sessao_valida(headers.get("x-session"))
        if not sessao:
            resp = JSONResponse({"ok": False, "error": "login_necessario"}, status_code=401)
            return await resp(scope, receive, send)
        if scope["method"] not in ("POST", "PUT", "PATCH", "DELETE") or sessao["papel"] == "dono":
            return await self.app(scope, receive, send)

        corpo = b""
        mais = True
        while mais:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                break
            corpo += msg.get("body", b"")
            mais = msg.get("more_body", False)
        enviado = False

        async def replay():
            nonlocal enviado
            if not enviado:
                enviado = True
                return {"type": "http.request", "body": corpo, "more_body": False}
            return await receive()

        status = {"code": 0}

        async def send2(msg):
            if msg["type"] == "http.response.start":
                status["code"] = msg["status"]
            await send(msg)

        try:
            antes = _carregar_estoque_sync()  # para citar o nome do item mesmo se ele for removido
        except Exception:
            antes = {}
        await self.app(scope, replay, send2)
        if status["code"] and status["code"] < 400:
            asyncio.create_task(_avisar_alteracao(sessao["usuario"], scope["path"], corpo, antes))


app.add_middleware(AuthMiddleware)


@app.post("/api/login")
async def post_login(dados: LoginRequest, request: Request):
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    if dados.init_data:
        user = _validar_init_data(dados.init_data)
        if user is None:
            return JSONResponse(status_code=401, content={"ok": False, "error": "Telegram não validado."})
        if TG_USUARIOS_LIBERADOS and str(user.get("id")) not in TG_USUARIOS_LIBERADOS:
            return JSONResponse(status_code=403, content={"ok": False, "error": "Usuário do Telegram não liberado."})
        nome = user.get("first_name") or user.get("username") or "dono"
        return {"ok": True, "token": _criar_sessao(str(nome), "dono"), "usuario": str(nome), "papel": "dono"}

    agora = time.time()
    falhas, ate = LOGIN_FALHAS.get(ip, (0, 0.0))
    if ate > agora:
        return JSONResponse(status_code=429, content={"ok": False, "error": "Muitas tentativas. Aguarde alguns minutos."})
    codigo = (dados.codigo or "").strip().lower()
    if codigo and CODIGO_TOTAL and hmac.compare_digest(codigo.encode(), CODIGO_TOTAL.encode()):
        LOGIN_FALHAS.pop(ip, None)
        try:
            await _enviar_telegram(TELEGRAM_NOTIFY_CHAT_ID, "🔓 Entrada com o código de acesso total no painel do estoque.")
        except Exception:
            pass
        return {"ok": True, "token": _criar_sessao("admin", "dono"), "usuario": "admin", "papel": "dono"}
    if not codigo or not hmac.compare_digest(codigo.encode(), CODIGO_CONVIDADO.encode()):
        falhas += 1
        LOGIN_FALHAS[ip] = (falhas, agora + 600 if falhas >= 5 else 0.0)
        return JSONResponse(status_code=401, content={"ok": False, "error": "Código inválido."})
    LOGIN_FALHAS.pop(ip, None)

    # backup ANTES de liberar o acesso: vai pro Telegram antes que o convidado possa alterar algo
    try:
        await _fazer_backup_estoque(enviar_telegram=True)
    except Exception as exc:
        print(f"[LOGIN] backup do login falhou: {exc}", flush=True)
    try:
        await _enviar_telegram(TELEGRAM_NOTIFY_CHAT_ID, f"🔑 {NOME_CONVIDADO} entrou no painel do estoque.")
    except Exception:
        pass
    return {"ok": True, "token": _criar_sessao(NOME_CONVIDADO, "convidado"), "usuario": NOME_CONVIDADO, "papel": "convidado"}


def _enriquecer_taxas_est(dados: dict) -> dict:
    """Só para exibição: ganho usando o 'quanto recebo' do ML (nada é estimado por tabela)."""
    for loc in ("canoas", "mgo"):
        for it in dados.get(loc, []):
            rec = it.get("recebo_ml")
            if rec is None:
                continue
            try:
                it["ganho_real"] = round(float(rec) - float(it.get("preco_compra") or 0.0), 2)
                if it.get("preco_medio_ml") is not None:
                    it["taxas_total_ml"] = round(float(it["preco_medio_ml"]) - float(rec), 2)
            except Exception:
                pass
    return dados


@app.get("/api/estoque")
async def get_estoque():
    async with ESTOQUE_LOCK:
        return _enriquecer_taxas_est(_carregar_estoque_sync())


@app.post("/api/estoque")
async def post_estoque(dados: CriarItemEstoqueRequest):
    local_limpo = (dados.local or "").strip().lower()
    if local_limpo not in ("canoas", "mgo"):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Local deve ser 'canoas' ou 'mgo'."})

    nome_limpo = (dados.nome or "").strip()
    mlb_novo = None if dados.por_fora else _normalizar_mlb_id(dados.ml_item_id)
    dados_ml: dict | None = None
    if dados.por_fora and (not nome_limpo or dados.valor_receber is None):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Item por fora: informe nome, valor pago e valor a receber."})
    if mlb_novo:
        dados_ml = await _buscar_dados_ml_produto(
            nome_limpo or mlb_novo,
            preco_compra=float(dados.preco_compra or 0.0),
            ml_item_id=mlb_novo,
        )
        if not dados_ml.get("ok") or dados_ml.get("origem") != "vinculo_mlb":
            dados_ml = None
            if not nome_limpo:
                return JSONResponse(status_code=400, content={
                    "ok": False,
                    "error": f"Não consegui ler o anúncio {mlb_novo} no ML. Confira o MLB (ou a autenticação do ML) e tente de novo.",
                })
        elif not nome_limpo:
            nome_limpo = str(dados_ml.get("titulo_ml") or "").strip()
    if not nome_limpo:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Informe o MLB ou o nome do produto."})

    recebo_novo = None
    if dados_ml:
        r_novo = await _buscar_recebo_ml(mlb_novo, dados_ml.get("preco_medio_ml"))
        if r_novo.get("ok"):
            recebo_novo = r_novo["recebo"]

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
            "preco_medio_ml": (
                round(float(dados.valor_receber), 2) if dados.por_fora
                else (round(float(dados.preco_ml), 2) if (not mlb_novo and dados.preco_ml) else (dados_ml or {}).get("preco_medio_ml"))
            ),
            "ganho_estimado_venda": (dados_ml or {}).get("ganho_estimado_venda"),
            "imagem_ml": _normalizar_url_imagem(dados.imagem) if dados.imagem else (dados_ml or {}).get("imagem_ml"),
            "ml_item_id": mlb_novo,
            "ml_vinculo_manual": bool(mlb_novo),
            "ml_validado_v2": bool(mlb_novo),
            "recebo_ml": round(float(dados.valor_receber), 2) if dados.por_fora else recebo_novo,
            "recebo_origem": "manual" if dados.por_fora else ("api" if recebo_novo is not None else None),
        }
        if dados.por_fora:
            novo_item["por_fora"] = True
        elif not mlb_novo and dados.preco_ml:
            novo_item["preco_ml_manual"] = True
        dados_atuais[local_limpo].append(novo_item)
        _salvar_estoque_sync(dados_atuais)

    return {"ok": True, "item": novo_item}


@app.post("/api/estoque/baixar-venda")
async def post_baixar_venda(dados: BaixaVendaEstoqueRequest):
    res = await _baixar_estoque_por_venda(
        local=dados.local,
        item_id=dados.item_id,
        nome=dados.nome,
        unidades=dados.unidades,
        preco_venda=dados.preco_venda,
        taxa=dados.taxa,
    )
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.post("/api/estoque/repor")
async def post_repor_estoque(dados: ReporEstoqueRequest):
    res = await _repor_estoque_item(
        local=dados.local,
        item_id=dados.item_id,
        unidades=dados.unidades,
    )
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.post("/api/estoque/atualizar-venda")
async def post_atualizar_venda(dados: AtualizarVendaItemRequest):
    res = await _atualizar_venda_item(
        local=dados.local,
        item_id=dados.item_id,
        preco_venda=dados.preco_venda,
        taxa=dados.taxa,
    )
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
        {
            "id": it.get("id"),
            "title": it.get("title"),
            "price": it.get("price"),
            "status": it.get("status"),
        }
        for it in itens
    ]
    return {"total": len(resumo), "itens": resumo}


@app.get("/api/ml/buscar-produto")
async def get_ml_buscar_produto(q: str, custo: float = 0.0, ml_item_id: str | None = None, forcar: bool = False):
    res = await _buscar_dados_ml_produto(q, preco_compra=custo, ml_item_id=ml_item_id, forcar_catalogo=forcar)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    res["mercado_publico_status"] = MERCADO_PUBLICO_STATUS.get("ultimo_status")
    return res


@app.post("/api/vendas/atualizar")
async def post_vendas_atualizar(dados: AtualizarRegistroVendaRequest):
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        for v in d.get("vendas", []):
            if v.get("id") == dados.venda_id:
                if dados.preco_venda is not None:
                    v["preco_venda"] = round(float(dados.preco_venda), 2)
                    v["estimado"] = False
                if dados.taxa is not None:
                    v["taxa"] = round(float(dados.taxa), 2)
                    v.pop("taxa_site", None)
                    v.pop("taxa_envio", None)
                if dados.unidades is not None and dados.unidades >= 1:
                    v["unidades"] = int(dados.unidades)
                if dados.nome is not None and dados.nome.strip():
                    v["nome"] = dados.nome.strip()[:200]
                if dados.preco_compra is not None:
                    v["preco_compra"] = round(float(dados.preco_compra), 2)
                _salvar_estoque_sync(d)
                return {"ok": True, "venda": v}
    return JSONResponse(status_code=404, content={"ok": False, "error": "Venda não encontrada."})


@app.get("/api/vendas/diag")
async def get_vendas_diag():
    """Por que uma venda do ML apareceu (ou não) em Vendidos."""
    uid = await _ml_user_id_avisos()
    info = {"ml_autenticado": bool(uid), "avisos": AVISOS_STATUS, "telegram_configurado": bool(TELEGRAM_NOTIFY_CHAT_ID)}
    if not uid:
        return {"ok": False, "error": "ML sem autenticação (sem Disk o token se perde a cada deploy: autentique o ML de novo).", **info}
    st, pedidos = await _buscar_pedidos_ml(uid, 1)
    if not pedidos:
        return {"ok": False, "error": f"ML respondeu {st} e nenhum pedido veio.", **info}
    d = _carregar_estoque_sync()
    desde = d.get("ml_vendas_desde")
    regs = {str(x) for x in d.get("ml_orders_registrados", [])} | {str(v.get("api_order_id")) for v in d.get("vendas", []) if v.get("api_order_id")}
    linhas = []
    for o in pedidos[:25]:
        oid = str(o.get("id"))
        itens = [oi for oi in (o.get("order_items") or []) if isinstance(oi, dict)]
        mlb = _normalizar_mlb_id(str(((itens[0] if itens else {}).get("item") or {}).get("id") or ""))
        ms = _ms_pedido(o)
        if str(o.get("status")) not in ("paid", "confirmed"):
            motivo = f"não considerada (status {o.get('status')})"
        elif oid in regs:
            motivo = "já registrada em Vendidos"
        elif desde is not None and ms is not None and ms < int(desde):
            motivo = "anterior à ativação do registro automático (use 'Importar 7 dias')"
        else:
            achou = any(
                (mlb and it.get("ml_item_id") == mlb) or _norm_titulo_venda(it.get("nome")) == _norm_titulo_venda(((itens[0] if itens else {}).get("item") or {}).get("title"))
                for loc in ("canoas", "mgo") for it in d[loc]
            )
            motivo = "pronta para registrar no próximo ciclo (5 min)" if achou else f"SEM item no estoque com o código {mlb} (cadastre/vincule o código)"
        linhas.append({"pedido": oid, "data": o.get("date_created"), "status": o.get("status"), "codigo": mlb,
                       "titulo": _titulo_pedido(o), "situacao": motivo})
    return {"ok": True, "registro_ativo_desde": desde, **info, "pedidos": linhas}


@app.get("/api/vendas/status")
async def get_vendas_status():
    uid = await _ml_user_id_avisos()
    ult = AVISOS_STATUS.get("vendas_ultima_checagem")
    return {
        "ml_autenticado": bool(uid),
        "ultima_checagem": ult,
        "http_vendas": AVISOS_STATUS.get("vendas"),
        "sem_item_no_estoque": AVISOS_STATUS.get("vendas_sem_item_no_estoque", 0),
        "erro": AVISOS_STATUS.get("_avisos_checar_vendas") or AVISOS_STATUS.get("erro"),
        "servidor_ligado_ha_s": int(time.time() - INICIALIZADO_EM) if INICIALIZADO_EM else None,
    }


class SincronizarVendasRequest(BaseModel):
    dias: int | None = None


@app.post("/api/vendas/sincronizar")
async def post_vendas_sincronizar(dados: SincronizarVendasRequest):
    """Puxa agora as vendas do ML para Vendidos. Com 'dias', importa também vendas antigas
    (só grava em Vendidos, NÃO mexe no estoque)."""
    uid = await _ml_user_id_avisos()
    if not uid:
        return {"ok": False, "error": "ML sem autenticação. Autentique o ML de novo."}
    antes = len(_carregar_estoque_sync().get("vendas", []))
    if dados.dias:
        limite_ms = int(time.time() * 1000) - int(max(1, min(dados.dias, 60))) * 86400000
        st, pedidos = await _buscar_pedidos_ml(uid, 2)
        d0 = _carregar_estoque_sync()
        regs = {str(x) for x in d0.get("ml_orders_registrados", [])} | {str(v.get("api_order_id")) for v in d0.get("vendas", []) if v.get("api_order_id")}
        for o in reversed(pedidos):
            oid = str(o.get("id"))
            ms = _ms_pedido(o)
            if str(o.get("status")) not in ("paid", "confirmed") or oid in regs or (ms is not None and ms < limite_ms):
                continue
            res: dict = {}
            await _registrar_venda_ml(o, res, baixar=False)
            if res.get("completo"):
                await _marcar_pedido_registrado(oid)
    else:
        await _avisos_checar_vendas(_avisos_ler(), uid, TELEGRAM_NOTIFY_CHAT_ID or None)
    depois = len(_carregar_estoque_sync().get("vendas", []))
    return {"ok": True, "novas": depois - antes}


@app.post("/api/estoque/atualizar-precos")
async def post_atualizar_precos():
    return {"ok": True, **(await _atualizar_precos_ml_uma_vez())}


@app.post("/api/vendas/desfazer")
async def post_vendas_desfazer(dados: DesfazerVendaRequest):
    """Remove o registro de venda e devolve as unidades ao estoque."""
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        vendas = d.get("vendas", [])
        alvo = next((v for v in vendas if v.get("id") == dados.venda_id), None)
        if not alvo:
            return JSONResponse(status_code=404, content={"ok": False, "error": "Venda não encontrada."})
        d["vendas"] = [v for v in vendas if v.get("id") != dados.venda_id]
        loc = alvo.get("local") if alvo.get("local") in ("canoas", "mgo") else None
        if loc:
            for it in d[loc]:
                if it.get("id") == alvo.get("item_id"):
                    it["quantidade"] = int(it.get("quantidade") or 0) + int(alvo.get("unidades") or 1)
                    it["vendido_em"] = None
                    break
        _salvar_estoque_sync(d)
    return {"ok": True}


ENVIOS_CACHE: dict = {"t": 0.0, "dados": None}


def _data_br(txt) -> str | None:
    """Converte a data do ML para YYYY-MM-DD no horário de Brasília (sem deslocar o dia)."""
    if not txt or not isinstance(txt, str):
        return None
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(TZ_AVISOS)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return txt[:10] if re.match(r"\d{4}-\d{2}-\d{2}", txt) else None


def _achar_data_limite(obj, _prof: int = 0) -> str | None:
    if _prof > 5 or not isinstance(obj, (dict, list)):
        return None
    for k, v in (obj.items() if isinstance(obj, dict) else enumerate(obj)):
        ks = str(k).lower()
        if ("handling_limit" in ks or "schedule_limit" in ks) and v:
            if isinstance(v, str):
                return v
            if isinstance(v, dict) and isinstance(v.get("date"), str):
                return v["date"]
    for v in (obj.values() if isinstance(obj, dict) else obj):
        r = _achar_data_limite(v, _prof + 1)
        if r:
            return r
    return None


def _limpar_envio_diag(obj, prof: int = 0):
    """Tira dados pessoais (endereço, comprador, telefone...) antes de mostrar o JSON cru do envio."""
    bloqueadas = ("address", "receiver", "sender", "comment", "tracking", "buyer", "phone", "email", "document", "identification", "cpf")
    if prof > 6:
        return "..."
    if isinstance(obj, dict):
        return {k: _limpar_envio_diag(v, prof + 1) for k, v in obj.items() if not any(b in str(k).lower() for b in bloqueadas)}
    if isinstance(obj, list):
        return [_limpar_envio_diag(v, prof + 1) for v in obj[:10]]
    return obj


async def _listar_envios_ml(forcar: bool = False) -> dict:
    """Pedidos pagos que AINDA precisam ser despachados (o que o painel do ML chama de 'a enviar'),
    com o prazo de despacho de cada um."""
    if not forcar and ENVIOS_CACHE["dados"] is not None and time.time() - ENVIOS_CACHE["t"] < 120:
        return ENVIOS_CACHE["dados"]
    uid = await _ml_user_id_avisos()
    if not uid:
        return {"ok": False, "error": "ML sem autenticação."}
    pedidos = []
    for off in (0, 50):
        st, data = await _ml_get_json(
            "https://api.mercadolibre.com/orders/search",
            params={"seller": uid, "order.status": "paid", "sort": "date_desc", "limit": 50, "offset": off},
        )
        if st != 200 or not isinstance(data, dict):
            if off == 0:
                return {"ok": False, "error": f"ML respondeu {st} ao listar pedidos: {str(data)[:160]}"}
            break
        lote = [o for o in (data.get("results") or []) if isinstance(o, dict)]
        pedidos += lote
        if len(lote) < 50:
            break
    hdr = {"X-Format-New": "true"}
    diag = {"pedidos": len(pedidos), "sem_envio": 0, "erro_envio": 0, "status": {}, "erro_exemplo": None}
    FINAIS = {"shipped", "delivered", "cancelled", "not_delivered", "returned", "lost", "closed", "failed"}
    sem = asyncio.Semaphore(6)

    async def tratar(o: dict):
        ship_id = (o.get("shipping") or {}).get("id")
        if not ship_id:
            diag["sem_envio"] += 1
            return None
        async with sem:
            s_st, ship = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{ship_id}", extra_headers=hdr)
            if s_st != 200 or not isinstance(ship, dict):
                # tenta sem o cabeçalho de formato novo
                s_st, ship = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{ship_id}")
            if s_st != 200 or not isinstance(ship, dict):
                diag["erro_envio"] += 1
                if not diag["erro_exemplo"]:
                    diag["erro_exemplo"] = f"{s_st}: {str(ship)[:160]}"
                return None
            status = str(ship.get("status") or "")
            diag["status"][status] = diag["status"].get(status, 0) + 1
            if status in FINAIS:
                return None  # já despachado / entregue / cancelado
            opt = ship.get("shipping_option") or {}
            lead = ship.get("lead_time") or {}
            limite = ((opt.get("estimated_handling_limit") or {}).get("date")
                      or (lead.get("estimated_handling_limit") or {}).get("date"))
            entrega = ((opt.get("estimated_delivery_final") or opt.get("estimated_delivery_time") or {}).get("date")
                       or (lead.get("estimated_delivery_final") or lead.get("estimated_delivery_time") or {}).get("date"))
            fonte = "handling_limit" if limite else None
            if not limite:
                # prazo oficial de despacho (SLA do vendedor). Pedidos "despache quando quiser" não têm prazo
                # aqui e ficam sem data (não invento um dia).
                l_st, lt = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{ship_id}/sla")
                diag["sla_exemplo"] = diag.get("sla_exemplo") or f"{l_st}: {str(lt)[:120]}"
                if l_st == 200 and isinstance(lt, dict) and lt.get("expected_date"):
                    limite = lt.get("expected_date")
                    fonte = "sla"
            if not limite:
                for cab in (hdr, None):
                    lt_st, lt = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{ship_id}/lead_time", extra_headers=cab)
                    diag["lead_exemplo"] = diag.get("lead_exemplo") or f"{lt_st}: {str(lt)[:160]}"
                    if lt_st == 200 and isinstance(lt, dict):
                        cand = ((lt.get("estimated_handling_limit") or {}).get("date")
                                or ((lt.get("lead_time") or {}).get("estimated_handling_limit") or {}).get("date"))
                        if cand:
                            limite, fonte = cand, "handling_limit"
                            break
            if not limite:
                limite = (lead.get("estimated_schedule_limit") or {}).get("date") or _achar_data_limite(ship)
                fonte = "aproximada" if limite else None
            if not limite and not diag.get("amostra_chaves"):
                diag["amostra_chaves"] = {"envio": sorted(ship.keys())[:40], "lead_time": sorted(lead.keys()), "opcao": sorted(opt.keys())}
            logi = ship.get("logistic_type") or (ship.get("logistic") or {}).get("type") if isinstance(ship.get("logistic") or {}, dict) else ship.get("logistic_type")
            return {
                "pedido": o.get("id"),
                "titulo": _titulo_pedido(o),
                "mlb": _normalizar_mlb_id(str((((o.get("order_items") or [{}])[0]).get("item") or {}).get("id") or "")),
                "status": status,
                "substatus": ship.get("substatus"),
                "tipo_logistica": logi,
                "data_venda": o.get("date_created"),
                "limite_envio": _data_br(limite),
                "fonte_prazo": fonte,
                "pode_antes": bool(limite) and (fonte != "handling_limit" or str(logi or "") in ("xd_drop_off", "drop_off", "cross_docking_drop_off")),
                "entrega_estimada": _data_br(entrega),
            }

    resultados = await asyncio.gather(*[tratar(o) for o in pedidos], return_exceptions=True)
    envios = [r for r in resultados if isinstance(r, dict)]
    erros = [r for r in resultados if isinstance(r, Exception)]
    if erros:
        diag["excecao"] = str(erros[0])[:200]
    envios.sort(key=lambda e: (e["limite_envio"] is None, str(e["limite_envio"] or "")))
    res = {"ok": True, "envios": envios, "diag": diag, "hoje": datetime.now(TZ_AVISOS).strftime("%Y-%m-%d")}
    ENVIOS_CACHE["t"] = time.time()
    ENVIOS_CACHE["dados"] = res
    return res


@app.get("/api/envios")
async def get_envios(forcar: bool = False):
    res = await _listar_envios_ml(forcar)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    async with ESTOQUE_LOCK:
        est = _carregar_estoque_sync()
    compra = {}
    for loc in ("canoas", "mgo"):
        for it in est.get(loc, []):
            if it.get("ml_item_id"):
                compra.setdefault(it["ml_item_id"], it.get("preco_compra"))
    return {"ok": True, "hoje": res.get("hoje"), "diag": res.get("diag"),
            "envios": [dict(e, preco_compra=compra.get(e.get("mlb"))) for e in res["envios"]]}


@app.get("/api/envios/raw")
async def get_envios_raw(n: int = 4):
    """JSON cru (sem dados pessoais) dos primeiros envios a despachar, para conferir de onde vem cada data."""
    uid = await _ml_user_id_avisos()
    if not uid:
        return {"ok": False, "error": "ML sem autenticação."}
    st, data = await _ml_get_json("https://api.mercadolibre.com/orders/search",
                                  params={"seller": uid, "order.status": "paid", "sort": "date_desc", "limit": 30})
    out = []
    for o in (data.get("results") or [] if isinstance(data, dict) else []):
        sid = (o.get("shipping") or {}).get("id")
        if not sid:
            continue
        s_st, ship = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{sid}", extra_headers={"X-Format-New": "true"})
        if s_st != 200 or not isinstance(ship, dict) or str(ship.get("status")) in ("shipped", "delivered", "cancelled", "not_delivered", "returned"):
            continue
        a_st, sla = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{sid}/sla")
        l_st, lt = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{sid}/lead_time", extra_headers={"X-Format-New": "true"})
        out.append({"titulo": _titulo_pedido(o), "envio": _limpar_envio_diag(ship),
                    "sla": [a_st, _limpar_envio_diag(sla)], "lead_time": [l_st, _limpar_envio_diag(lt)]})
        if len(out) >= max(1, min(n, 8)):
            break
    return {"ok": True, "amostras": out}


@app.get("/api/ml/simular")
async def get_ml_simular(preco: float, item_id: str, categoria: str = ""):
    """Diagnóstico: roda a simulação com um anúncio de referência e devolve as respostas cruas do ML."""
    dbg: dict = {}
    comp = {"item_id": _normalizar_mlb_id(item_id) or item_id, "categoria": categoria or None}
    res = await _simular_venda_ml(preco, comp, dbg)
    return {"ok": True, "resultado": res, "respostas_ml": dbg}


@app.get("/api/novos-anuncios")
async def get_novos_anuncios():
    lista = _avisos_ler().get("novos_anuncios", [])
    async with ESTOQUE_LOCK:
        est = _carregar_estoque_sync()
    usados = {it.get("ml_item_id") for loc in ("canoas", "mgo") for it in est[loc] if it.get("ml_item_id")}
    return {"ok": True, "novos": [a for a in lista if a.get("id") not in usados]}


@app.post("/api/novos-anuncios/dispensar")
async def post_novos_anuncios_dispensar(request: Request):
    try:
        b = await request.json()
    except Exception:
        b = {}
    estado = _avisos_ler()
    alvo = str((b or {}).get("id") or "")
    if alvo == "todos":
        estado["novos_anuncios"] = []
    else:
        estado["novos_anuncios"] = [a for a in estado.get("novos_anuncios", []) if a.get("id") != alvo]
    _avisos_salvar(estado)
    return {"ok": True}


@app.post("/api/estoque/venda-local")
async def post_venda_local(dados: VendaLocalRequest):
    """Venda fora do ML: baixa unidades e grava em Vendidos com o valor informado, sem taxas."""
    loc = (dados.local or "").strip().lower()
    if loc not in ("canoas", "mgo"):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Local inválido."})
    if dados.preco_venda < 0:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Valor inválido."})
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        item = next((it for it in d[loc] if it.get("id") == dados.item_id), None)
        if item is None:
            return JSONResponse(status_code=404, content={"ok": False, "error": "Item não encontrado."})
        atual = int(item.get("quantidade") or 0)
        qtd = min(max(1, int(dados.unidades)), atual)
        if qtd <= 0:
            return JSONResponse(status_code=400, content={"ok": False, "error": "Item sem estoque."})
        item["quantidade"] = atual - qtd
        if item["quantidade"] == 0:
            item["vendido_em"] = int(time.time() * 1000)
        rec = _nova_venda(loc, item, qtd, dados.preco_venda, 0.0, False)
        rec["origem"] = "local"
        d.setdefault("vendas", []).append(rec)
        _salvar_estoque_sync(d)
    return {"ok": True, "venda": rec}


@app.post("/api/estoque/transferir")
async def post_estoque_transferir(dados: TransferirRequest):
    """Move unidades de um estoque para o outro (Canoas <-> Montenegro). Não gera venda."""
    origem = (dados.local or "").strip().lower()
    if origem not in ("canoas", "mgo"):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Local inválido."})
    destino = "mgo" if origem == "canoas" else "canoas"
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        src = next((it for it in d[origem] if it.get("id") == dados.item_id), None)
        if src is None:
            return JSONResponse(status_code=404, content={"ok": False, "error": "Item não encontrado."})
        atual = int(src.get("quantidade") or 0)
        qtd = int(dados.quantidade)
        if qtd < 1 or qtd > atual:
            return JSONResponse(status_code=400, content={"ok": False, "error": f"Quantidade inválida (há {atual} un.)."})
        nome_norm = str(src.get("nome") or "").strip().lower()
        alvo = None
        for it in d[destino]:
            mesmo_ml = src.get("ml_item_id") and it.get("ml_item_id") == src.get("ml_item_id")
            mesmo_nome = str(it.get("nome") or "").strip().lower() == nome_norm and bool(nome_norm)
            if mesmo_ml or mesmo_nome:
                alvo = it
                break
        if alvo is not None:
            alvo["quantidade"] = int(alvo.get("quantidade") or 0) + qtd
        else:
            copia = json.loads(json.dumps(src))
            copia["id"] = f"{destino}_{int(time.time() * 1000)}_{len(d[destino])}"
            copia["quantidade"] = qtd
            copia["criado_em"] = int(time.time() * 1000)
            copia["vendido_em"] = None
            d[destino].append(copia)
        src["quantidade"] = atual - qtd
        if src["quantidade"] == 0:
            tem_historico = any(v.get("item_id") == src.get("id") for v in d.get("vendas", []))
            if not tem_historico:
                d[origem] = [it for it in d[origem] if it.get("id") != src.get("id")]
            else:
                src["vendido_em"] = None
        _salvar_estoque_sync(d)
    return {"ok": True, "destino": destino}


@app.post("/api/estoque/remover")
async def post_estoque_remover(dados: RemoverItemRequest):
    """Remove o item do catálogo SEM registrar venda (ex: cadastrei errado). Vendas já registradas dele continuam na guia Vendidos."""
    loc = (dados.local or "").strip().lower()
    if loc not in ("canoas", "mgo"):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Local inválido."})
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        item = next((it for it in d[loc] if it.get("id") == dados.item_id), None)
        if item is None:
            return JSONResponse(status_code=404, content={"ok": False, "error": "Item não encontrado."})
        if dados.unidades is not None:
            # remove só algumas unidades, sem registrar venda
            nova = int(item.get("quantidade") or 0) - max(1, int(dados.unidades))
            if nova > 0:
                item["quantidade"] = nova
            else:
                tem_historico = any(v.get("item_id") == item.get("id") for v in d.get("vendas", []))
                if tem_historico:
                    item["quantidade"] = 0
                else:
                    d[loc] = [it for it in d[loc] if it.get("id") != dados.item_id]
        else:
            d[loc] = [it for it in d[loc] if it.get("id") != dados.item_id]
        _salvar_estoque_sync(d)
    return {"ok": True}


@app.post("/api/github/salvar-estoque")
async def post_github_salvar_estoque():
    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
    if _total_itens_estoque(dados) == 0:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Estoque vazio: não vou sobrescrever o arquivo do GitHub."})
    res = await _github_salvar_estoque_no_arquivo(json.dumps(dados, ensure_ascii=False, indent=2))
    if not res.get("ok"):
        return JSONResponse(status_code=400, content=res)
    return res


@app.get("/api/backup/agora")
async def get_backup_agora(telegram: bool = False):
    return await _fazer_backup_estoque(enviar_telegram=telegram)


@app.post("/api/estoque/restaurar")
async def post_estoque_restaurar(request: Request):
    """Restaura o estoque a partir de um JSON de backup (corpo = conteúdo do arquivo). Guarda o atual antes."""
    try:
        raw = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"ok": False, "error": "JSON inválido."})
    if not isinstance(raw, dict) or not isinstance(raw.get("canoas"), list) or not isinstance(raw.get("mgo"), list):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Formato inesperado (precisa ter canoas e mgo)."})
    async with ESTOQUE_LOCK:
        try:
            if ESTOQUE_FILE.exists():
                pasta = ESTOQUE_FILE.parent / "backups"
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta / f"antes_restaurar_{int(time.time())}.json").write_text(ESTOQUE_FILE.read_text(encoding="utf-8"), encoding="utf-8")
        except Exception:
            pass
        _salvar_estoque_sync(_normalizar_dados_estoque(raw))
    return {"ok": True}


@app.get("/api/persistencia")
async def get_persistencia():
    """Diagnóstico: onde o estoque e o token do ML estão sendo gravados (precisa ser dentro do Disk, ex: /data)."""
    def info(path: Path) -> dict:
        return {
            "caminho": str(path),
            "existe": path.exists(),
            "dentro_de_disk_persistente": str(path.resolve()).startswith("/data/"),
        }
    ml = TOKENS.get("ml") or _carregar_ml_tokens_sync()
    return {
        "estoque": info(ESTOQUE_FILE),
        "token_ml": info(ML_TOKEN_FILE),
        "ml_autenticado": bool(ml.get("access_token")),
        "tem_refresh_token": bool(ml.get("refresh_token")),
        "dica": "Se dentro_de_disk_persistente for false, o arquivo some a cada deploy (crie o Disk em /data e ajuste ESTOQUE_FILE_PATH e ML_TOKEN_FILE_PATH).",
    }


@app.get("/api/ml/anuncios")
async def get_ml_anuncios(forcar: bool = True):
    """Todos os seus anúncios no ML (ativos e pausados), sem tentar encaixar em nada do estoque."""
    user_id = await _obter_user_id_ml()
    if not user_id:
        return JSONResponse(status_code=400, content={"ok": False, "error": "ML não autenticado."})
    itens, resumo = await _buscar_anuncios_ml(user_id, ("active", "paused"))
    if not itens:
        return JSONResponse(status_code=400, content={
            "ok": False,
            "error": "Não veio nenhum anúncio. Confira se o ML está autenticado e se você tem anúncios ativos.",
            "resumo": resumo,
        })
    ordem = {"active": 0, "paused": 1}
    itens.sort(key=lambda it: (ordem.get(str(it.get("status")), 2), str(it.get("title") or "")))
    lista = [{
        "id": it.get("id"),
        "titulo": it.get("title"),
        "preco": it.get("price"),
        "status": it.get("status"),
        "imagem": _extrair_foto_item_ml(it),
        "estoque_ml": it.get("available_quantity"),
    } for it in itens]
    return {"ok": True, "total": len(lista), "anuncios": lista, "resumo": resumo}


@app.get("/api/ml/recebo")
async def get_ml_recebo(item: str):
    """Diagnóstico: mostra comissão, frete e quanto você recebe, com as respostas cruas do ML.
    Compare 'recebo' com o valor do painel do ML. Ex: /api/ml/recebo?item=8000012170"""
    return await _buscar_recebo_ml(item)


@app.get("/api/avisos/status")
async def get_avisos_status(rodar: bool = False, resumo: bool = False):
    """Diagnóstico: mostra o status HTTP de cada consulta ao ML (200 = ok). ?rodar=1 roda agora; ?resumo=1 força o resumo de entregas."""
    if rodar or resumo:
        await _avisos_rodar_uma_vez(forcar_resumo=resumo)
    return {"status": AVISOS_STATUS, "destino_configurado": bool(TELEGRAM_NOTIFY_CHAT_ID), "estado_existe": AVISOS_STATE_FILE.exists()}


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)


@app.get("/robots.txt", include_in_schema=False)
async def robots():
    return Response(content="User-agent: *\nDisallow: /\n", media_type="text/plain")


@app.get("/callback")
async def oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if error:
        return JSONResponse(status_code=400, content={"ok": False, "error": error})
    if not code:
        return JSONResponse(
            status_code=400,
            content={"ok": False, "error": "Parâmetro 'code' ausente na URL de callback"},
        )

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
        "detalhe_token": None if troca.get("ok") else troca.get("error"),
    }


@app.get("/api/ml/status")
async def ml_status():
    status_code, usuario = await _ml_get_json("https://api.mercadolibre.com/users/me")
    if status_code != 200 or not isinstance(usuario, dict):
        return JSONResponse(
            status_code=status_code if isinstance(status_code, int) else 400,
            content={"conectado": False, "detalhe": usuario},
        )
    return {
        "conectado": True,
        "user_id": usuario.get("id"),
        "nickname": usuario.get("nickname"),
        "site_id": usuario.get("site_id"),
    }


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
    return {
        "filtro": f"{CONFIG_FILTRO['preco_min']} < preco < {CONFIG_FILTRO['preco_max']}",
        "total": len(ofertas),
        "ofertas": ofertas,
    }


@app.post("/api/analisar-oferta-texto")
async def analisar_oferta_texto(dados: AnaliseTextoOfertaRequest):
    return _analisar_texto_dict(dados)


@app.get("/api/dre-resumo")
async def dre_resumo():
    return _dre_resumo_dict()


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    data = await request.json()
    message = (
        data.get("message")
        or data.get("edited_message")
        or data.get("channel_post")
        or data.get("edited_channel_post")
    )
    if not message:
        return {"ok": True}

    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    texto = (message.get("text") or "").strip()

    if not chat_id or not texto:
        return {"ok": True}

    forward_chat = message.get("forward_from_chat")
    if forward_chat and forward_chat.get("id"):
        await _enviar_telegram(
            chat_id,
            f"ID do canal detectado: {forward_chat.get('id')}\nColoque isso em TELEGRAM_CHANNEL_ID no Render.",
            reply_markup=_teclado_fixo_estoque(),
        )
        return {"ok": True}

    if not _canal_autorizado(chat_id):
        return {"ok": True}

    destino = TELEGRAM_CHANNEL_ID or chat_id
    partes_cmd = texto.split()[0].lower().split("@")[0] if texto.split() else ""

    if partes_cmd in ("/start", "/estoque"):
        msg = (
            "Green Edge ativo!\n\n"
            "Use os botões abaixo ou comandos:\n"
            f"/faixa <min> <max> - Ajusta faixa (atual: R$ {CONFIG_FILTRO['preco_min']:.2f} a R$ {CONFIG_FILTRO['preco_max']:.2f})\n"
            "/blacklist - Ver termos bloqueados\n"
            "/blacklist add <termo> - Bloquear produto/palavra\n"
            "/blacklist del <termo> - Remover da blacklist\n"
            "/ofertas - Lista ofertas filtradas\n"
            "/lucro <venda> <custo> [frete] - Simula lucro\n"
            "/dre - Ver resumo atual"
        )
        teclado_inline = {
            "inline_keyboard": [
                [{"text": "📦 Canoas", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=canoas"}},
                 {"text": "📦 Montenegro", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=mgo"}}],
                [{"text": "📦 Abrir Estoque Completo", "web_app": {"url": f"{TUNNEL_URL}/estoque"}}],
            ]
        }
        await _enviar_telegram(destino, msg, reply_markup=teclado_inline)
        await _enviar_telegram(destino, "Atalhos fixos ativados:", reply_markup=_teclado_fixo_estoque())
        return {"ok": True}

    elif partes_cmd == "/faixa":
        partes = texto.split()
        if len(partes) == 1:
            await _enviar_telegram(
                destino,
                f"Faixa atual de aviso: acima de R$ {CONFIG_FILTRO['preco_min']:.2f} e abaixo de R$ {CONFIG_FILTRO['preco_max']:.2f}\n"
                "Para alterar: /faixa <min> <max> (ex: /faixa 80 600)",
                reply_markup=_teclado_fixo_estoque(),
            )
            return {"ok": True}

        if len(partes) < 3:
            await _enviar_telegram(
                destino,
                "Use: /faixa <min> <max>\nEx: /faixa 80 600",
                reply_markup=_teclado_fixo_estoque(),
            )
            return {"ok": True}

        try:
            novo_min = float(partes[1].replace(",", "."))
            novo_max = float(partes[2].replace(",", "."))
        except ValueError:
            await _enviar_telegram(destino, "Valores inválidos. Ex: /faixa 80 600", reply_markup=_teclado_fixo_estoque())
            return {"ok": True}

        if novo_min < 0 or novo_max <= novo_min:
            await _enviar_telegram(destino, "O valor máximo deve ser maior que o mínimo.", reply_markup=_teclado_fixo_estoque())
            return {"ok": True}

        CONFIG_FILTRO["preco_min"] = novo_min
        CONFIG_FILTRO["preco_max"] = novo_max
        await _enviar_telegram(
            destino,
            f"Faixa atualizada: avisar ofertas acima de R$ {novo_min:.2f} e abaixo de R$ {novo_max:.2f}.",
            reply_markup=_teclado_fixo_estoque(),
        )
        return {"ok": True}

    elif partes_cmd == "/blacklist":
        partes = texto.split(maxsplit=2)
        if len(partes) == 1:
            itens_ordenados = sorted(BLACKLIST_TERMOS)
            lista_str = ", ".join(itens_ordenados) if itens_ordenados else "(vazia)"
            await _enviar_telegram(
                destino,
                f"Blacklist atual ({len(itens_ordenados)} termos):\n{lista_str}\n\n"
                "Adicionar: /blacklist add <termo>\n"
                "Remover: /blacklist del <termo>",
                reply_markup=_teclado_fixo_estoque(),
            )
            return {"ok": True}

        acao = partes[1].lower()
        if len(partes) < 3 or not partes[2].strip():
            await _enviar_telegram(
                destino,
                "Use:\n/blacklist add <termo>\n/blacklist del <termo>",
                reply_markup=_teclado_fixo_estoque(),
            )
            return {"ok": True}

        termo = partes[2].strip().lower()
        if acao in ("add", "adicionar", "+"):
            BLACKLIST_TERMOS.add(termo)
            await _enviar_telegram(destino, f"Adicionado à blacklist: '{termo}'", reply_markup=_teclado_fixo_estoque())
        elif acao in ("del", "remover", "rm", "-"):
            if termo in BLACKLIST_TERMOS:
                BLACKLIST_TERMOS.remove(termo)
                await _enviar_telegram(destino, f"Removido da blacklist: '{termo}'", reply_markup=_teclado_fixo_estoque())
            else:
                await _enviar_telegram(destino, f"Termo '{termo}' não estava na blacklist.", reply_markup=_teclado_fixo_estoque())
        else:
            await _enviar_telegram(
                destino,
                "Ação inválida. Use /blacklist add <termo> ou /blacklist del <termo>.",
                reply_markup=_teclado_fixo_estoque(),
            )
        return {"ok": True}

    elif partes_cmd == "/ofertas":
        ofertas = await _buscar_ofertas_filtradas()
        if not ofertas:
            await _enviar_telegram(destino, "Nenhuma oferta encontrada.", reply_markup=_teclado_fixo_estoque())
            return {"ok": True}

        linhas = ["Ofertas:"]
        for item in ofertas:
            linhas.append(
                f"\n• {item['titulo']} ({item['categoria']})\n"
                f"  Venda: R$ {item['preco_venda']:.2f} | Custo: R$ {item['custo_produto']:.2f}\n"
                f"  Comissão ({item['taxa_ml_percentual']:.1f}%): R$ {item['comissao_ml']:.2f} | "
                f"Frete: R$ {item['frete_vendedor']:.2f}\n"
                f"  Lucro líq.: R$ {item['lucro_liquido']:.2f} ({item['margem_percentual']:.1f}%)"
            )
        await _enviar_telegram(destino, "\n".join(linhas), reply_markup=_teclado_fixo_estoque())
        return {"ok": True}

    elif partes_cmd == "/dre":
        dre = _dre_resumo_dict()
        msg = (
            "Resumo DRE\n"
            f"Receita bruta: R$ {dre['receita_bruta']:.2f}\n"
            f"Deduções (taxas/frete): R$ {dre['deducoes_taxas_frete']:.2f}\n"
            f"CMV: R$ {dre['cmv_custo_produtos']:.2f}\n"
            f"Resultado líquido: R$ {dre['resultado_liquido']:.2f}\n"
            f"Webhooks recebidos: {dre['webhooks_recebidos']}\n"
            f"OAuth ML conectado: {'Sim' if dre['oauth_conectado'] else 'Não'}"
        )
        await _enviar_telegram(destino, msg, reply_markup=_teclado_fixo_estoque())
        return {"ok": True}

    elif partes_cmd == "/lucro":
        partes = texto.split()
        if len(partes) < 3:
            await _enviar_telegram(
                destino,
                "Use: /lucro <venda> <custo> [frete]\nEx: /lucro 320 180 22",
                reply_markup=_teclado_fixo_estoque(),
            )
            return {"ok": True}

        try:
            venda = float(partes[1].replace(",", "."))
            custo = float(partes[2].replace(",", "."))
            frete = float(partes[3].replace(",", ".")) if len(partes) >= 4 else None
        except ValueError:
            await _enviar_telegram(
                destino,
                "Valores inválidos. Ex: /lucro 320 180 22",
                reply_markup=_teclado_fixo_estoque(),
            )
            return {"ok": True}

        res = _calcular_lucro_dict(
            CalculoLucroRequest(
                preco_venda=venda,
                custo_produto=custo,
                frete_vendedor=frete,
            )
        )
        msg = (
            f"Simulação ({res['categoria']})\n"
            f"Venda: R$ {res['preco_venda']:.2f}\n"
            f"Custo: R$ {res['custo_produto']:.2f}\n"
            f"Comissão ({res['taxa_ml_percentual']:.1f}%): R$ {res['comissao_ml']:.2f}\n"
            f"Frete: R$ {res['frete_vendedor']:.2f}\n"
            f"Lucro líquido: R$ {res['lucro_liquido']:.2f} ({res['margem_percentual']:.1f}%)"
        )
        await _enviar_telegram(destino, msg, reply_markup=_teclado_fixo_estoque())
        return {"ok": True}

    await _enviar_telegram(
        destino,
        "Comando não reconhecido. Use os botões abaixo ou digite /start.",
        reply_markup=_teclado_fixo_estoque(),
    )
    return {"ok": True}
