import asyncio
import io
import os
import re
import time
from contextlib import asynccontextmanager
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

# Categorias internas do ML para cálculo de taxa Clássica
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
    return {
        "receita_bruta": 0.0,
        "deducoes_taxas_frete": 0.0,
        "cmv_custo_produtos": 0.0,
        "resultado_liquido": 0.0,
        "webhooks_recebidos": len(EVENTS),
        "oauth_conectado": "last_auth_code" in TOKENS,
    }


async def _enviar_telegram(chat_id: int | str, texto: str, foto_bytes: bytes | None = None):
    if not TELEGRAM_BOT_TOKEN or not chat_id:
        return
    async with httpx.AsyncClient(timeout=15.0) as client:
        if foto_bytes:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
            await client.post(
                url,
                data={"chat_id": str(chat_id), "caption": texto},
                files={"photo": ("oferta.jpg", foto_bytes, "image/jpeg")},
            )
        else:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            await client.post(url, json={"chat_id": chat_id, "text": texto})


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
        # 1) Envia o post original diretamente (com foto se houver)
        await _enviar_telegram(destino_alerta, texto_limpo, foto_bytes=foto_bytes)

        # 2) Envia logo abaixo os campos de simulação (sem "Oferta encontrada" nem "Categoria")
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
          padding: 13px 18px; border-radius: 10px;
        }}
        .meta {{ margin-top: 18px; font-size: 12px; color: #72877c; }}
      </style>
    </head>
    <body>
      <div class="card">
        <div class="badge"><span class="dot"></span> API Online</div>
        <h1>Green Edge</h1>
        <p>Servidor ativo e conectado:<br /><strong>{TUNNEL_URL}</strong></p>
        <a class="btn" href="/docs">Abrir /docs</a>
        <div class="meta">Rotas: /health · /callback · /webhook · /telegram/webhook · /api/calcular-lucro · /api/ofertas · /api/analisar-oferta-texto · /api/dre-resumo</div>
      </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html)


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)


@app.get("/robots.txt", include_in_schema=False)
async def robots():
    return Response(content="User-agent: *\nDisallow: /\n", media_type="text/plain")


@app.get("/callback")
async def oauth_callback(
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
    return {
        "ok": True,
        "message": "Código OAuth recebido com sucesso.",
        "state": state,
    }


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
        )
        return {"ok": True}

    if not _canal_autorizado(chat_id):
        return {"ok": True}

    destino = TELEGRAM_CHANNEL_ID or chat_id

    if texto.startswith("/start"):
        msg = (
            "Green Edge ativo!\n\n"
            "Comandos:\n"
            f"/faixa <min> <max> - Ajusta faixa de aviso (atual: R$ {CONFIG_FILTRO['preco_min']:.2f} a R$ {CONFIG_FILTRO['preco_max']:.2f})\n"
            "/blacklist - Ver termos bloqueados\n"
            "/blacklist add <termo> - Bloquear produto/palavra\n"
            "/blacklist del <termo> - Remover da blacklist\n"
            "/ofertas - Lista ofertas filtradas\n"
            "/lucro <venda> <custo> [frete] - Simula lucro\n"
            "/dre - Ver resumo atual"
        )
        await _enviar_telegram(destino, msg)
        return {"ok": True}

    if texto.startswith("/faixa"):
        partes = texto.split()
        if len(partes) == 1:
            await _enviar_telegram(
                destino,
                f"Faixa atual de aviso: acima de R$ {CONFIG_FILTRO['preco_min']:.2f} e abaixo de R$ {CONFIG_FILTRO['preco_max']:.2f}\n"
                "Para alterar: /faixa <min> <max> (ex: /faixa 80 600)",
            )
            return {"ok": True}

        if len(partes) < 3:
            await _enviar_telegram(
                destino,
                "Use: /faixa <min> <max>\nEx: /faixa 80 600",
            )
            return {"ok": True}

        try:
            novo_min = float(partes[1].replace(",", "."))
            novo_max = float(partes[2].replace(",", "."))
        except ValueError:
            await _enviar_telegram(destino, "Valores inválidos. Ex: /faixa 80 600")
            return {"ok": True}

        if novo_min < 0 or novo_max <= novo_min:
            await _enviar_telegram(destino, "O valor máximo deve ser maior que o mínimo.")
            return {"ok": True}

        CONFIG_FILTRO["preco_min"] = novo_min
        CONFIG_FILTRO["preco_max"] = novo_max
        await _enviar_telegram(
            destino,
            f"Faixa atualizada: avisar ofertas acima de R$ {novo_min:.2f} e abaixo de R$ {novo_max:.2f}.",
        )
        return {"ok": True}

    if texto.startswith("/blacklist"):
        partes = texto.split(maxsplit=2)
        if len(partes) == 1:
            itens_ordenados = sorted(BLACKLIST_TERMOS)
            lista_str = ", ".join(itens_ordenados) if itens_ordenados else "(vazia)"
            await _enviar_telegram(
                destino,
                f"Blacklist atual ({len(itens_ordenados)} termos):\n{lista_str}\n\n"
                "Adicionar: /blacklist add <termo>\n"
                "Remover: /blacklist del <termo>",
            )
            return {"ok": True}

        acao = partes[1].lower()
        if len(partes) < 3 or not partes[2].strip():
            await _enviar_telegram(
                destino,
                "Use:\n/blacklist add <termo>\n/blacklist del <termo>",
            )
            return {"ok": True}

        termo = partes[2].strip().lower()
        if acao in ("add", "adicionar", "+"):
            BLACKLIST_TERMOS.add(termo)
            await _enviar_telegram(destino, f"Adicionado à blacklist: '{termo}'")
        elif acao in ("del", "remover", "rm", "-"):
            if termo in BLACKLIST_TERMOS:
                BLACKLIST_TERMOS.remove(termo)
                await _enviar_telegram(destino, f"Removido da blacklist: '{termo}'")
            else:
                await _enviar_telegram(destino, f"Termo '{termo}' não estava na blacklist.")
        else:
            await _enviar_telegram(
                destino,
                "Ação inválida. Use /blacklist add <termo> ou /blacklist del <termo>.",
            )
        return {"ok": True}

    if texto.startswith("/ofertas"):
        ofertas = await _buscar_ofertas_filtradas()
        if not ofertas:
            await _enviar_telegram(destino, "Nenhuma oferta encontrada.")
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
        await _enviar_telegram(destino, "\n".join(linhas))
        return {"ok": True}

    if texto.startswith("/dre"):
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
        await _enviar_telegram(destino, msg)
        return {"ok": True}

    if texto.startswith("/lucro"):
        partes = texto.split()
        if len(partes) < 3:
            await _enviar_telegram(
                destino,
                "Use: /lucro <venda> <custo> [frete]\nEx: /lucro 320 180 22",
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
        await _enviar_telegram(destino, msg)
        return {"ok": True}

    await _enviar_telegram(destino, "Comando não reconhecido. Digite /start para ver os comandos.")
    return {"ok": True}
