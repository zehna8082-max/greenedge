import asyncio
import io
import json
import os
import re
import time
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
ML_TOKEN_LOCK = asyncio.Lock()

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
        "cafeteira", "batedeira", "sanduicheira", "mixer", "purificador",
        "chaleira elétrica", "ferro de passar", "passadeira", "extrator",
        "geladeira", "micro-ondas", "microondas", "lava e seca", "lavadora",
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
                {"text": "📦 Estoque MGO", "web_app": {"url": f"{TUNNEL_URL}/estoque?local=mgo"}},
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


def _carregar_ml_tokens_sync() -> dict:
    if not ML_TOKEN_FILE.exists():
        return {}
    try:
        raw = json.loads(ML_TOKEN_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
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

    async with httpx.AsyncClient(timeout=20.0) as client:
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

    async with httpx.AsyncClient(timeout=20.0) as client:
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


async def _ml_get_json(url: str, params: dict | None = None) -> tuple[int, dict]:
    token = await _obter_access_token_ml()
    if not token:
        return 401, {"error": "access_token do Mercado Livre ausente"}

    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url, headers=headers, params=params)
        if resp.status_code == 401:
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


def _salvar_estoque_sync(dados: dict):
    ESTOQUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    ESTOQUE_FILE.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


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

    return {"canoas": canoas, "mgo": mgo}


def _carregar_estoque_sync() -> dict:
    padrao = {"canoas": [], "mgo": []}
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
                _recalcular_valores_venda(item)
                _salvar_estoque_sync(dados)
                return {"ok": True, "item": item}
        return {"ok": False, "erro": "Produto não encontrado."}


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
        un_canoas = sum(int(i.get("quantidade", 0)) for i in dados.get("canoas", []))
        un_mgo = sum(int(i.get("quantidade", 0)) for i in dados.get("mgo", []))
        print(
            f"[ESTOQUE] Arquivo={ESTOQUE_FILE} (existe={ESTOQUE_FILE.exists()}) | "
            f"Canoas={len(dados.get('canoas', []))} itens ({un_canoas} un.) | "
            f"MGO={len(dados.get('mgo', []))} itens ({un_mgo} un.)",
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
