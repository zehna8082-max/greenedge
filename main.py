import asyncio
import io
import json
import os
import re
import time
import base64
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
    limpa = url.strip().replace("&amp;", "&").replace("\\u0026", "&")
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
    preco_venda: float | None = None
    taxa: float | None = None
    unidades: int | None = None


class DesfazerVendaRequest(BaseModel):
    venda_id: str


class RemoverItemRequest(BaseModel):
    local: str
    item_id: str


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
    recebo_ml: float | None = None  # quanto você recebe por unidade (valor do painel do ML); <=0 limpa


class SincronizarMlItemRequest(BaseModel):
    local: str
    item_id: str
    forcar_catalogo: bool = False


class SincronizarMlLocalRequest(BaseModel):
    local: str
    apenas_novos_ou_sem_dados: bool = True
    forcar_catalogo: bool = True


def _salvar_estoque_sync(dados: dict):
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

    return {"canoas": canoas, "mgo": mgo, "vendas": vendas}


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
                    if dados_req.ganho_estimado_venda is None:
                        item["ganho_estimado_venda"] = None
                if dados_req.ganho_estimado_venda is not None:
                    item["ganho_estimado_venda"] = round(float(dados_req.ganho_estimado_venda), 2)
                if dados_req.imagem_ml is not None:
                    item["imagem_ml"] = _normalizar_url_imagem(dados_req.imagem_ml)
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
                    if consulta_ml.get("imagem_ml"):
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


async def _registrar_venda_ml(o: dict) -> list[str]:
    """Venda detectada pela API do ML: baixa o estoque e grava em Vendidos com preço e taxa REAIS.
    Se você já tinha dado '-1 (venda)' à mão para esse item nos últimos 3 dias, esse registro é
    reescrito com os valores da API (sem baixar o estoque de novo)."""
    notas: list[str] = []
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
                notas.append(f"⚠️ Não achei {mlb or 'o anúncio'} no estoque, venda não registrada na guia Vendidos.")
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
                alvo["quantidade"] = max(0, atual - qtd)
                if alvo["quantidade"] == 0:
                    alvo["vendido_em"] = agora_ms
                rec = _nova_venda(loc_alvo, alvo, qtd, preco, taxa_un, False, taxa_site=site_un, taxa_envio=envio_un)
                rec["api_order_id"] = oid
                dados.setdefault("vendas", []).append(rec)
                nome_loc = "Montenegro" if loc_alvo == "mgo" else "Canoas"
                notas.append(f"📦 Estoque {nome_loc}: -{qtd} (restam {alvo['quantidade']})")
            _recalcular_valores_venda(alvo)
            _salvar_estoque_sync(dados)
            notas.append(
                f"Vendido por {_brl(preco)} | Você recebe {_brl(preco - taxa_un)} "
                f"| Lucro/un: {_brl(preco - taxa_un - float(alvo.get('preco_compra') or 0))}"
            )
    return notas


async def _avisos_checar_vendas(estado: dict, uid: str, destino: str):
    st, data = await _ml_get_json(
        "https://api.mercadolibre.com/orders/search",
        params={"seller": uid, "sort": "date_desc", "limit": 30},
    )
    AVISOS_STATUS["vendas"] = st
    if st != 200 or not isinstance(data, dict):
        return
    pedidos = [o for o in (data.get("results") or []) if isinstance(o, dict)]
    primeiro = "orders_vistos" not in estado
    vistos = set(str(x) for x in estado.get("orders_vistos", []))
    for o in reversed(pedidos):
        oid = str(o.get("id"))
        if oid in vistos:
            continue
        if str(o.get("status")) not in ("paid", "confirmed"):
            continue  # só avisa quando o pagamento foi confirmado
        vistos.add(oid)
        if primeiro:
            continue
        try:
            notas = await _registrar_venda_ml(o)
        except Exception as exc:
            notas = [f"(não consegui registrar na guia Vendidos: {exc})"]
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
    """Uma vez por dia, a partir das 06h (horário de Brasília): o que precisa ser despachado hoje."""
    agora = datetime.now(TZ_AVISOS)
    hoje = agora.strftime("%Y-%m-%d")
    if estado.get("ultimo_resumo") == hoje or not (6 <= agora.hour < 12):
        return
    st, data = await _ml_get_json(
        "https://api.mercadolibre.com/orders/search",
        params={"seller": uid, "order.status": "paid", "sort": "date_desc", "limit": 50},
    )
    AVISOS_STATUS["entregas"] = st
    if st != 200 or not isinstance(data, dict):
        return
    linhas = []
    for o in data.get("results") or []:
        if not isinstance(o, dict):
            continue
        ship_id = (o.get("shipping") or {}).get("id")
        if not ship_id:
            continue
        s_st, ship = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{ship_id}")
        await asyncio.sleep(0.2)
        if s_st != 200 or not isinstance(ship, dict):
            continue
        status = str(ship.get("status") or "")
        if status not in ("ready_to_ship", "pending", "handling"):
            continue  # já enviado/entregue/cancelado
        limite = (((ship.get("shipping_option") or {}).get("estimated_handling_limit")) or {}).get("date")
        limite_dia = str(limite)[:10] if limite else None
        if limite_dia and limite_dia > hoje:
            continue  # prazo de despacho é depois de hoje
        atraso = " ⏰ ATRASADO" if limite_dia and limite_dia < hoje else ""
        linhas.append(f"• {_titulo_pedido(o)} (pedido #{o.get('id')}){atraso}")
    estado["ultimo_resumo"] = hoje
    if linhas:
        await _enviar_telegram(destino, f"📦 Entregas/despachos de HOJE ({len(linhas)}):\n" + "\n".join(linhas))


async def _avisos_rodar_uma_vez(forcar_resumo: bool = False):
    destino = TELEGRAM_NOTIFY_CHAT_ID
    if not destino or not TELEGRAM_BOT_TOKEN:
        AVISOS_STATUS["erro"] = "TELEGRAM_NOTIFY_CHAT_ID/TELEGRAM_BOT_TOKEN ausentes"
        return
    uid = await _ml_user_id_avisos()
    if not uid:
        AVISOS_STATUS["erro"] = "ML sem autenticação"
        return
    AVISOS_STATUS.pop("erro", None)
    estado = _avisos_ler()
    ativando = "orders_vistos" not in estado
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
BACKUP_STATUS: dict = {}


def _gh_headers(raw: bool = False) -> dict:
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _total_itens_estoque(dados: dict) -> int:
    return len(dados.get("canoas", [])) + len(dados.get("mgo", [])) + len(dados.get("vendas", []))


async def _github_salvar_backup(conteudo: str) -> str:
    if not (GITHUB_TOKEN and GITHUB_REPO):
        return "desligado"
    base = f"https://api.github.com/repos/{GITHUB_REPO}"
    async with httpx.AsyncClient(timeout=25.0) as c:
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
        rf = await c.get(f"{base}/contents/{GITHUB_BACKUP_PATH}", headers=_gh_headers(), params={"ref": GITHUB_BACKUP_BRANCH})
        sha_arq = rf.json().get("sha") if rf.status_code == 200 else None
        corpo = {
            "message": "backup automatico do estoque",
            "content": base64.b64encode(conteudo.encode("utf-8")).decode("ascii"),
            "branch": GITHUB_BACKUP_BRANCH,
        }
        if sha_arq:
            corpo["sha"] = sha_arq
        rp = await c.put(f"{base}/contents/{GITHUB_BACKUP_PATH}", headers=_gh_headers(), json=corpo)
        return "ok" if rp.status_code in (200, 201) else f"erro gravando {rp.status_code}"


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


async def _restaurar_backup_na_partida():
    """Se o arquivo do estoque não existe (deploy novo sem disco), tenta voltar do backup no GitHub."""
    if ESTOQUE_FILE.exists():
        return
    try:
        txt = await _github_ler_backup()
        if not txt:
            return
        raw = json.loads(txt)
        if isinstance(raw, dict) and _total_itens_estoque(_normalizar_dados_estoque(dict(raw))) > 0:
            _salvar_estoque_sync(raw)
            print("[BACKUP] Estoque restaurado do GitHub.", flush=True)
            BACKUP_STATUS["restaurado_em"] = int(time.time())
    except Exception as exc:
        print(f"[BACKUP] Falha ao restaurar: {exc}", flush=True)


async def _fazer_backup_estoque(enviar_telegram: bool = True) -> dict:
    async with ESTOQUE_LOCK:
        dados = _carregar_estoque_sync()
    if _total_itens_estoque(dados) == 0:
        BACKUP_STATUS["ultimo"] = "ignorado (estoque vazio, não sobrescrevo backup bom)"
        return BACKUP_STATUS
    conteudo = json.dumps(dados, ensure_ascii=False, indent=2)
    agora = datetime.now(TZ_AVISOS)
    # 1) cópia local (pasta backups, guarda as 20 últimas)
    try:
        pasta = ESTOQUE_FILE.parent / "backups"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"estoque_{agora.strftime('%Y%m%d_%H%M')}.json").write_text(conteudo, encoding="utf-8")
        for velho in sorted(pasta.glob("estoque_*.json"))[:-20]:
            velho.unlink(missing_ok=True)
        BACKUP_STATUS["local"] = "ok"
    except Exception as exc:
        BACKUP_STATUS["local"] = f"erro: {exc}"
    # 2) GitHub (branch separada: não dispara deploy)
    try:
        BACKUP_STATUS["github"] = await _github_salvar_backup(conteudo)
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
    if os.getenv("ML_AVISOS", "true").lower() == "true":
        tasks.append(asyncio.create_task(_avisos_loop()))
    if os.getenv("ML_AUTO_SYNC", "true").lower() == "true":
        tasks.append(asyncio.create_task(_auto_sync_ml_loop()))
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
        <a class="btn-sec" href="/docs">Abrir /docs</a>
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
        .acoes .btn-sm { flex: 1; }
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
          <button class="btn-sync-all" id="btn-github" onclick="salvarNoGithub()">💾 Salvar no GitHub</button>
          <button class="btn-sync-all" id="btn-sync-all" onclick="sincronizarLocal()">Meus anúncios (ML)</button>
        </div>
      </div>
      <div class="status-msg" id="status-msg"></div>
      <div class="resumo-card" id="lucro-total"></div>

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
        <div class="form-title">+ Adicionar produto</div>
        <div class="grid">
          <input class="full" id="mlb-add" type="text" placeholder="Código da venda" />
          <input class="full" id="nome" type="text" placeholder="Nome (opcional)" />
          <input id="qtd" type="number" min="1" step="1" value="1" placeholder="Qtd" />
          <input id="preco" type="number" min="0" step="0.01" placeholder="Preço de compra" />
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
        <button class="btn-add" onclick="adicionarItem()">Salvar no estoque</button>
      </div>

      <div id="resumo-sem-estoque"></div>
      <div id="lista-itens"></div>

      <script>
        if (window.Telegram && window.Telegram.WebApp) {
          window.Telegram.WebApp.ready();
          window.Telegram.WebApp.expand();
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
            document.getElementById("btn-sync-all").style.display = "inline-block";
          } else {
            document.getElementById("btn-sync-all").style.display = "none";
          }
          document.getElementById("tab-canoas").classList.toggle("active", guia === "canoas");
          document.getElementById("tab-mgo").classList.toggle("active", guia === "mgo");
          document.getElementById("tab-vendidos").classList.toggle("active", guia === "vendidos");
          document.getElementById("tab-envios").classList.toggle("active", guia === "envios");
          document.getElementById("lucro-total").style.display = guia === "vendidos" ? "block" : "none";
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
          estoqueCache = await res.json();
          atualizarLucroTotal();
          renderDivisoes();
          selecionarGuia(guiaAtual);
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

        async function salvarRegistroVenda(vid) {
          const vRaw = document.getElementById(`rv-venda-${vid}`).value.trim().replace(",", ".");
          const rRaw = document.getElementById(`rv-rec-${vid}`).value.trim().replace(",", ".");
          const uRaw = document.getElementById(`rv-un-${vid}`).value.trim();
          const body = { venda_id: vid };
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
          await carregar();
        }

        async function desfazerVenda(vid) {
          if (!confirm("Desfazer esta venda? As unidades voltam para o estoque.")) return;
          await fetch("/api/vendas/desfazer", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ venda_id: vid })
          });
          await carregar();
        }

        let visao = "lista";
        try { visao = localStorage.getItem("visao") || "lista"; } catch (e) {}

        function atualizarBotaoVisao() {
          document.getElementById("btn-visao").textContent = visao === "grade" ? "☰ Lista" : "▦ Quadrinhos";
        }

        function alternarVisao() {
          visao = visao === "grade" ? "lista" : "grade";
          try { localStorage.setItem("visao", visao); } catch (e) {}
          atualizarBotaoVisao();
          render();
        }

        function fmtData(iso) {
          if (!iso) return "—";
          const d = new Date(iso);
          if (isNaN(d.getTime())) return String(iso);
          const soData = String(iso).length <= 10;
          return soData
            ? d.toLocaleDateString("pt-BR")
            : d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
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
            box.innerHTML = '<div class="vazio">Nenhum envio pendente.</div>';
            return;
          }
          const agora = Date.now();
          let html = '<button class="btn-sm" style="width:100%;margin-bottom:10px" onclick="renderEnvios(true)">Atualizar envios</button>';
          let dia = null;
          lista.forEach((e) => {
            const chave = e.limite_envio ? String(e.limite_envio).slice(0, 10) : "sem-data";
            if (chave !== dia) {
              dia = chave;
              const titulo = chave === "sem-data" ? "Sem prazo informado" : "📅 Despachar até " + fmtData(chave);
              html += `<div class="resumo-card"><strong>${titulo}</strong></div>`;
            }
            const atrasado = e.limite_envio && new Date(e.limite_envio).getTime() < agora - 24 * 3600 * 1000;
            html += `
              <div class="item">
                <div class="item-nome">${e.titulo}${atrasado ? " ⏰ ATRASADO" : ""}</div>
                <div class="linha">Pedido #${e.pedido} · Status: <strong>${e.status}${e.substatus ? " / " + e.substatus : ""}</strong></div>
                <div class="linha">Vendido em: <strong>${fmtData(e.data_venda)}</strong></div>
                ${e.preco_compra !== null && e.preco_compra !== undefined ? `<div class="linha">Preço de compra: <strong>${fmtBRL(e.preco_compra)}</strong></div>` : ""}
                <div class="linha">Despachar até: <strong>${fmtData(e.limite_envio)}</strong></div>
                <div class="linha">Entrega estimada: <strong>${fmtData(e.entrega_estimada)}</strong></div>
                ${e.tipo_logistica ? `<div class="linha">Logística: ${e.tipo_logistica}</div>` : ""}
              </div>`;
          });
          box.innerHTML = html;
        }

        function render() {
          const box = document.getElementById("lista-itens");
          if (guiaAtual === "envios") { renderEnvios(false); return; }
          if (guiaAtual === "anuncios") { renderAnuncios(); return; }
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
            resumoBox.innerHTML = lista.length ? `
              <div class="resumo-card">
                <div>Compra: <strong>${fmtBRL(r.compra)}</strong> · Vendido: <strong>${fmtBRL(r.receita)}</strong></div>
                <div>Recebido: <strong>${fmtBRL(r.posTaxas)}</strong></div>
                <div>Lucro total (este filtro): <strong class="${r.lucro >= 0 ? "lucro-ok" : "lucro-neg"}">${fmtBRL(r.lucro)}</strong></div>
              </div>` : "";
            if (!lista.length) {
              box.innerHTML = '<div class="vazio">Nenhuma venda registrada neste filtro.</div>';
              return;
            }
            box.innerHTML = lista.map((v) => {
              const u = Number(v.unidades || 1);
              const c = Number(v.preco_compra || 0);
              const pv = (v.preco_venda !== null && v.preco_venda !== undefined) ? Number(v.preco_venda) : null;
              const tx = Number(v.taxa || 0);
              const lucroUn = pv !== null ? (pv - tx - c) : null;
              const lucroTot = lucroUn !== null ? lucroUn * u : null;
              const cls = lucroTot === null ? "" : (lucroTot >= 0 ? "lucro-ok" : "lucro-neg");
              const data = v.vendido_em ? new Date(Number(v.vendido_em)).toLocaleDateString("pt-BR") : "";
              return `
                <div class="item">
                  <div class="item-header">
                    ${renderThumb(v)}
                    <div class="item-body">
                      <div class="item-top">
                        <div class="item-nome">${v.nome}</div>
                        <div class="qtd-badge zero">${u} un.${v.api_order_id ? " · ML" : ""}</div>
                      </div>
                      <div class="tag-div">${obterDivisao(v)} · ${nomeLocal(v.local)} · ${data}</div>
                    </div>
                  </div>
                  <div class="linha">Preço de compra: <strong>${fmtBRL(c)}</strong></div>
                  <div class="linha">Preço de venda: <strong>${pv !== null ? fmtBRL(pv) : "—"}</strong>${v.estimado ? " (estimado pelo ML)" : ""}</div>
                  <div class="linha">Você recebe: <strong>${pv !== null ? fmtBRL(pv - tx) : "—"}</strong></div>
                  <div class="linha">Lucro por unidade: <span class="${cls}">${lucroUn !== null ? fmtBRL(lucroUn) : "—"}</span></div>
                  <div class="linha">Lucro total (${u} un.): <span class="${cls}">${lucroTot !== null ? fmtBRL(lucroTot) : "—"}</span></div>
                  <div class="venda-box">
                    <input id="rv-venda-${v.id}" type="number" step="0.01" placeholder="Venda (R$)" value="${pv !== null ? pv : ""}" />
                    <input id="rv-rec-${v.id}" type="number" step="0.01" placeholder="Recebido (R$)" value="${pv !== null ? (pv - tx).toFixed(2) : ""}" />
                    <input id="rv-un-${v.id}" type="number" min="1" step="1" placeholder="Un." value="${u}" />
                    <button class="btn-sm" onclick="salvarRegistroVenda('${v.id}')">Salvar</button>
                  </div>
                  <div class="acoes">
                    <button class="btn-sm" onclick="desfazerVenda('${v.id}')">Desfazer venda</button>
                  </div>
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
            return `
              <div class="item">
                <div class="item-header">
                  ${renderThumb(item)}
                  <div class="item-body">
                    <div class="item-top">
                      <div class="item-nome">${item.nome}</div>
                      <div class="qtd-badge">Qtd: ${qtdNum}</div>
                    </div>
                    <div class="tag-div">${obterDivisao(item)}</div>
                  </div>
                </div>
                <div class="linha">Preço de compra: <strong>${fmtBRL(item.preco_compra)}</strong></div>
                <div class="linha">Preço de venda (ML): <strong>${mediaMl !== null ? fmtBRL(mediaMl) : "—"}</strong></div>
                <div class="linha">Você recebe: <strong>${item.recebo_ml !== null && item.recebo_ml !== undefined ? fmtBRL(item.recebo_ml) : "—"}</strong></div>
                <div class="linha">Quanto ganharia vendendo: <span class="${ganhoClasse}">${ganhoReal !== null ? fmtBRL(ganhoReal) : "— (informe quanto você recebe)"}</span></div>
                <div class="vinculo-box">
                  <input id="mlb-${item.id}" type="text" placeholder="Código da venda" value="${String(item.ml_item_id || "").replace("MLB", "")}" />
                  <button class="btn-sm" onclick="vincularMlb('${guiaAtual}', '${item.id}')">Vincular</button>
                </div>
                ${(item.recebo_ml === null || item.recebo_ml === undefined) ? `
                <div class="vinculo-box">
                  <input id="rec-${item.id}" type="number" step="0.01" placeholder="Não consegui puxar do ML - digite quanto recebe" />
                  <button class="btn-sm" onclick="salvarRecebo('${guiaAtual}', '${item.id}')">Salvar</button>
                </div>` : ""}
                <div class="acoes">
                  <button class="btn-sm btn-ml" id="btn-ml-${item.id}" onclick="buscarMlItem('${guiaAtual}', '${item.id}')">Buscar ML</button>
                  <button class="btn-sm" onclick="baixarUm('${guiaAtual}', '${item.id}')">-1 (venda)</button>
                  <button class="btn-sm" onclick="reporUm('${guiaAtual}', '${item.id}')">+1 estoque</button>
                </div>
                <div class="acoes">
                  <button class="btn-sm" onclick="removerItem('${guiaAtual}', '${item.id}')">Remover do catálogo (sem contar venda)</button>
                </div>
              </div>
            `;
          }).join("");
        }

        async function salvarNoGithub() {
          if (!confirm("Salvar o estoque atual no arquivo do GitHub? (se o deploy automático do Render estiver ligado, ele reinicia por ~1-2 min)")) return;
          const btn = document.getElementById("btn-github");
          btn.disabled = true;
          const antes = btn.textContent;
          btn.textContent = "Salvando...";
          try {
            const resp = await fetch("/api/github/salvar-estoque", { method: "POST" });
            const d = await resp.json();
            setStatus(resp.ok && d.ok
              ? `Salvo no GitHub: ${d.arquivo} (branch ${d.branch}).`
              : "Não salvou: " + (d.error || "erro desconhecido"));
          } catch (e) {
            setStatus("Erro de rede ao salvar no GitHub.");
          } finally {
            btn.disabled = false;
            btn.textContent = antes;
          }
        }

        async function removerItem(loc, itemId) {
          if (!confirm("Remover este item do catálogo? NÃO será contado como venda.")) return;
          const resp = await fetch("/api/estoque/remover", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local: loc, item_id: itemId })
          });
          if (!resp.ok) setStatus("Não consegui remover o item.");
          await carregar();
        }

        async function salvarRecebo(loc, itemId) {
          const raw = document.getElementById(`rec-${itemId}`).value.trim().replace(",", ".");
          const v = raw === "" ? 0 : parseFloat(raw);
          if (isNaN(v)) { setStatus("Valor inválido."); return; }
          await fetch("/api/estoque/atualizar-item", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ local: loc, item_id: itemId, recebo_ml: v })
          });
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

        function sincronizarLocal() {
          selecionarGuia("anuncios");
        }

        async function renderAnuncios() {
          const box = document.getElementById("lista-itens");
          document.getElementById("resumo-sem-estoque").innerHTML = "";
          box.className = "";
          box.innerHTML = '<div class="vazio">Buscando seus anúncios no ML...</div>';
          let d = null;
          try {
            const r = await fetch("/api/ml/anuncios");
            d = await r.json();
          } catch (e) {
            d = { ok: false, error: "Erro de rede." };
          }
          if (guiaAtual !== "anuncios") return;
          if (!d || !d.ok) {
            box.innerHTML = `<div class="vazio">${esc((d && d.error) || "Não consegui buscar os anúncios.")}</div>`;
            return;
          }
          const rs = d.resumo || {};
          const partes = Object.keys(rs).map((k) => `${k === "active" ? "ativos" : (k === "paused" ? "pausados" : k)}: ${rs[k].lidos || 0}/${rs[k].total_ml || 0}`);
          document.getElementById("resumo-topo").textContent = `Meus anúncios no ML: ${d.total} (${partes.join(" · ")})`;
          const faltou = Object.keys(rs).some((k) => (rs[k].lidos || 0) < (rs[k].total_ml || 0));
          box.className = visao === "grade" ? "modo-grade" : "";
          box.innerHTML = (faltou ? '<div class="resumo-card">⚠️ O ML informou mais anúncios do que consegui ler. Toque em "Meus anúncios (ML)" de novo em alguns segundos.</div>' : "") + d.anuncios.map((a) => {
            const codigo = String(a.id || "").replace("MLB", "");
            return `
              <div class="item">
                <div class="item-header">
                  ${a.imagem ? `<img class="item-thumb" src="${esc(a.imagem)}" alt="Anúncio" loading="lazy" onerror="this.style.display='none'" />` : ""}
                  <div class="item-body">
                    <div class="item-nome">${esc(a.titulo)}</div>
                    ${a.status === "paused" ? '<div class="tag-div">pausado</div>' : ""}
                  </div>
                </div>
                <div class="linha">Código da venda: <strong>${esc(codigo)}</strong></div>
                <div class="linha">Preço no ML: <strong>${a.preco !== null && a.preco !== undefined ? fmtBRL(a.preco) : "—"}</strong></div>
                <div class="acoes">
                  <button class="btn-sm" onclick="usarNoCadastro('${esc(codigo)}')">Usar no cadastro</button>
                </div>
              </div>`;
          }).join("");
        }

        function usarNoCadastro(codigo) {
          selecionarGuia(ultimaGuiaLocal);
          document.getElementById("mlb-add").value = codigo;
          const card = document.getElementById("card-add");
          card.scrollIntoView({ behavior: "smooth", block: "start" });
        }

        async function adicionarItem() {
          const nome = document.getElementById("nome").value.trim();
          const quantidade = parseInt(document.getElementById("qtd").value || "1", 10);
          const preco_compra = parseFloat((document.getElementById("preco").value || "0").replace(",", "."));
          const local = document.getElementById("local-select").value;
          const divisao = document.getElementById("divisao-select").value;
          const ml_item_id = document.getElementById("mlb-add").value.trim() || null;

          if ((!nome && !ml_item_id) || isNaN(preco_compra)) {
            setStatus("Informe o código da venda (ou o nome) e o preço de compra.");
            return;
          }

          const resp = await fetch("/api/estoque", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              local,
              nome,
              quantidade: isNaN(quantidade) ? 1 : quantidade,
              preco_compra,
              divisao,
              ml_item_id
            })
          });
          const data = await resp.json();
          if (!data || !data.ok) {
            setStatus((data && (data.error || data.erro)) || "Não consegui adicionar o item.");
            return;
          }

          document.getElementById("nome").value = "";
          document.getElementById("preco").value = "";
          document.getElementById("qtd").value = "1";
          document.getElementById("mlb-add").value = "";
          guiaAtual = local;
          await carregar();

          if (data && data.ok && data.item && data.item.id && !ml_item_id) {
            await buscarMlItem(local, data.item.id);
          }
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
        carregar();
      </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html)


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
    mlb_novo = _normalizar_mlb_id(dados.ml_item_id)
    dados_ml: dict | None = None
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
            "preco_medio_ml": (dados_ml or {}).get("preco_medio_ml"),
            "ganho_estimado_venda": (dados_ml or {}).get("ganho_estimado_venda"),
            "imagem_ml": (dados_ml or {}).get("imagem_ml"),
            "ml_item_id": mlb_novo,
            "ml_vinculo_manual": bool(mlb_novo),
            "ml_validado_v2": bool(mlb_novo),
            "recebo_ml": recebo_novo,
            "recebo_origem": "api" if recebo_novo is not None else None,
        }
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
                _salvar_estoque_sync(d)
                return {"ok": True, "venda": v}
    return JSONResponse(status_code=404, content={"ok": False, "error": "Venda não encontrada."})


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


async def _listar_envios_ml(forcar: bool = False) -> dict:
    if not forcar and ENVIOS_CACHE["dados"] is not None and time.time() - ENVIOS_CACHE["t"] < 300:
        return ENVIOS_CACHE["dados"]
    uid = await _ml_user_id_avisos()
    if not uid:
        return {"ok": False, "error": "ML sem autenticação."}
    st, data = await _ml_get_json(
        "https://api.mercadolibre.com/orders/search",
        params={"seller": uid, "order.status": "paid", "sort": "date_desc", "limit": 50},
    )
    if st != 200 or not isinstance(data, dict):
        return {"ok": False, "error": f"ML respondeu {st} ao listar pedidos."}
    envios = []
    for o in data.get("results") or []:
        if not isinstance(o, dict):
            continue
        ship_id = (o.get("shipping") or {}).get("id")
        if not ship_id:
            continue
        s_st, ship = await _ml_get_json(f"https://api.mercadolibre.com/shipments/{ship_id}")
        await asyncio.sleep(0.15)
        if s_st != 200 or not isinstance(ship, dict):
            continue
        status = str(ship.get("status") or "")
        if status in ("delivered", "cancelled", "not_delivered"):
            continue
        opt = ship.get("shipping_option") or {}
        envios.append({
            "pedido": o.get("id"),
            "titulo": _titulo_pedido(o),
            "mlb": _normalizar_mlb_id(str((((o.get("order_items") or [{}])[0]).get("item") or {}).get("id") or "")),
            "status": status,
            "substatus": ship.get("substatus"),
            "tipo_logistica": ship.get("logistic_type"),
            "data_venda": o.get("date_created"),
            "limite_envio": (opt.get("estimated_handling_limit") or {}).get("date"),
            "entrega_estimada": (opt.get("estimated_delivery_final") or opt.get("estimated_delivery_time") or {}).get("date"),
        })
    envios.sort(key=lambda e: (e["limite_envio"] is None, str(e["limite_envio"] or "")))
    res = {"ok": True, "envios": envios}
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
    return {"ok": True, "envios": [dict(e, preco_compra=compra.get(e.get("mlb"))) for e in res["envios"]]}


@app.post("/api/estoque/remover")
async def post_estoque_remover(dados: RemoverItemRequest):
    """Remove o item do catálogo SEM registrar venda (ex: cadastrei errado). Vendas já registradas dele continuam na guia Vendidos."""
    loc = (dados.local or "").strip().lower()
    if loc not in ("canoas", "mgo"):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Local inválido."})
    async with ESTOQUE_LOCK:
        d = _carregar_estoque_sync()
        antes = len(d[loc])
        d[loc] = [it for it in d[loc] if it.get("id") != dados.item_id]
        if len(d[loc]) == antes:
            return JSONResponse(status_code=404, content={"ok": False, "error": "Item não encontrado."})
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
async def get_backup_agora(telegram: bool = True):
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
