import asyncio
import os
import re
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

TUNNEL_URL = os.getenv(
    "PUBLIC_BASE_URL",
    "https://greenedge-1.onrender.com",
).rstrip("/")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
TELEGRAM_NOTIFY_CHAT_ID = os.getenv("TELEGRAM_NOTIFY_CHAT_ID", "").strip()
OFFERS_FEED_URL = os.getenv("OFFERS_FEED_URL", "").strip()

# Conta secundária (leitura contínua via MTProto)
TG_API_ID_RAW = os.getenv("TG_API_ID", "").strip()
TG_API_HASH = os.getenv("TG_API_HASH", "").strip()
TG_SESSION_STRING = os.getenv("TG_SESSION_STRING", "").strip()
TG_CANAL_ALVO = os.getenv("TG_CANAL_ALVO", "").strip()

REGRAS_PRODUTO = {
    "eletronicos": {"taxa_ml": 16.5, "frete_cheio": 42.0, "custo_padrao_pct": 0.55},
    "casa": {"taxa_ml": 16.5, "frete_cheio": 38.0, "custo_padrao_pct": 0.50},
    "ferramentas": {"taxa_ml": 16.5, "frete_cheio": 46.0, "custo_padrao_pct": 0.55},
    "geral": {"taxa_ml": 16.5, "frete_cheio": 35.0, "custo_padrao_pct": 0.50},
}

PALAVRAS_CATEGORIA = {
    "eletronicos": [
        "tv", "smart tv", "tv stick", "celular", "fone", "caixa de som",
        "monitor", "notebook", "camera", "câmera", "tablet", "roteador",
    ],
    "casa": [
        "aspirador", "fritadeira", "air fryer", "liquidificador", "cafeteira",
        "panela", "ventilador", "micro-ondas", "purificador", "chaleira",
    ],
    "ferramentas": [
        "furadeira", "parafusadeira", "esmerilhadeira", "serra", "trena",
        "martelete", "chave de impacto", "soprador", "multimetro", "multímetro",
    ],
}

OFERTAS_EXEMPLO = [
    {"titulo": "Mini Aspirador Portátil", "categoria": "casa", "preco": 89.90, "custo": 42.00, "frete_cheio": 34.00},
    {"titulo": "TV Stick Full HD", "categoria": "eletronicos", "preco": 219.00, "custo": 125.00, "frete_cheio": 40.00},
    {"titulo": "Esmerilhadeira Compacta", "categoria": "ferramentas", "preco": 349.00, "custo": 195.00, "frete_cheio": 48.00},
    {"titulo": "Chaveiro Simples", "categoria": "geral", "preco": 24.90, "custo": 8.00, "frete_cheio": 25.00},
    {"titulo": "Smart TV 50", "categoria": "eletronicos", "preco": 1899.00, "custo": 1350.00, "frete_cheio": 120.00},
]


class CalculoLucroRequest(BaseModel):
    preco_venda: float
    custo_produto: float
    categoria: str = "geral"
    taxa_ml_percentual: float | None = None
    frete_cheio: float | None = None
    subsidio_frete_percentual: float = 50.0
    outros_custos: float = 0.0


class AnaliseTextoOfertaRequest(BaseModel):
    texto: str
    custo_estimado: float | None = None
    outros_custos: float = 0.0


def _regra_por_categoria(categoria: str) -> dict:
    chave = (categoria or "geral").strip().lower()
    return REGRAS_PRODUTO.get(chave, REGRAS_PRODUTO["geral"])


def _detectar_categoria(texto: str) -> str:
    baixo = texto.lower()
    for categoria, palavras in PALAVRAS_CATEGORIA.items():
        if any(p in baixo for p in palavras):
            return categoria
    return "geral"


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
    taxa_pct = dados.taxa_ml_percentual if dados.taxa_ml_percentual is not None else regra["taxa_ml"]
    frete_base = dados.frete_cheio if dados.frete_cheio is not None else regra["frete_cheio"]

    comissao_ml = dados.preco_venda * (taxa_pct / 100.0)
    frete_liquido = frete_base * (1.0 - (dados.subsidio_frete_percentual / 100.0))
    lucro_liquido = (
        dados.preco_venda
        - dados.custo_produto
        - comissao_ml
        - frete_liquido
        - dados.outros_custos
    )
    margem_percentual = (
        (lucro_liquido / dados.preco_venda * 100.0) if dados.preco_venda > 0 else 0.0
    )

    return {
        "categoria": (dados.categoria or "geral").lower(),
        "preco_venda": round(dados.preco_venda, 2),
        "custo_produto": round(dados.custo_produto, 2),
        "taxa_ml_percentual": round(taxa_pct, 2),
        "comissao_ml": round(comissao_ml, 2),
        "frete_cheio": round(frete_base, 2),
        "frete_com_subsidio": round(frete_liquido, 2),
        "outros_custos": round(dados.outros_custos, 2),
        "lucro_liquido": round(lucro_liquido, 2),
        "margem_percentual": round(margem_percentual, 2),
    }


def _analisar_texto_dict(dados: AnaliseTextoOfertaRequest) -> dict:
    preco_compra = _extrair_preco_brl(dados.texto)
    if preco_compra is None:
        return {"aprovada": False, "motivo": "Não foi possível extrair preço após ✅ nem em R$."}

    if not (50.0 < preco_compra < 500.0):
        return {
            "aprovada": False,
            "motivo": f"Preço R$ {preco_compra:.2f} fora da faixa (> 50 e < 500).",
            "preco_detectado": round(preco_compra, 2),
        }

    categoria = _detectar_categoria(dados.texto)
    return {
        "aprovada": True,
        "filtro": "50 < preco < 500",
        "oferta": {
            "categoria": categoria,
            "preco_compra": round(preco_compra, 2),
            "preco_venda_ml": None,
            "lucro_liquido": None,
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

    filtradas = []
    for item in itens:
        try:
            preco = float(item.get("preco", 0))
        except (TypeError, ValueError):
            continue

        if 50.0 < preco < 500.0:
            categoria = str(item.get("categoria", "geral")).lower()
            regra = _regra_por_categoria(categoria)
            custo = float(item.get("custo", preco * regra["custo_padrao_pct"]))
            frete_cheio = float(item.get("frete_cheio", regra["frete_cheio"]))
            taxa_ml = float(item.get("taxa_ml", regra["taxa_ml"]))

            calc = _calcular_lucro_dict(
                CalculoLucroRequest(
                    preco_venda=preco,
                    custo_produto=custo,
                    categoria=categoria,
                    taxa_ml_percentual=taxa_ml,
                    frete_cheio=frete_cheio,
                )
            )
            filtradas.append({
                "titulo": str(item.get("titulo", "Oferta sem título")),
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


async def _enviar_telegram(chat_id: int | str, texto: str):
    if not TELEGRAM_BOT_TOKEN or not chat_id:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    async with httpx.AsyncClient(timeout=10.0) as client:
        await client.post(url, json={"chat_id": chat_id, "text": texto})


def _canal_autorizado(chat_id: int | str) -> bool:
    if not TELEGRAM_CHANNEL_ID:
        return True
    return str(chat_id) == TELEGRAM_CHANNEL_ID


async def _avaliar_e_notificar_texto(texto: str, msg_id: int | None = None):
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
        resumo = (
            "Oferta filtrada (> R$ 50 e < R$ 500)\n"
            f"Categoria: {oferta['categoria']}\n"
            f"Preço de compra (✅): R$ {oferta['preco_compra']:.2f}\n"
            "Venda / Taxa / Frete / Lucro ML: pendente de consulta no ML"
        )
        await _enviar_telegram(destino_alerta, resumo)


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
        print(f"[USERBOT] Nova mensagem {event.id}: {(event.raw_text or '')[:60]}", flush=True)
        await _avaliar_e_notificar_texto(event.raw_text or "", event.id)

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

            async for mensagem in client.iter_messages(canal, limit=20):
                if mensagem and mensagem.raw_text:
                    await _avaliar_e_notificar_texto(mensagem.raw_text, mensagem.id)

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
    return {"filtro": "50 < preco < 500", "total": len(ofertas), "ofertas": ofertas}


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
            "/ofertas - Puxa ofertas entre R$ 50 e R$ 500 e calcula margem\n"
            "/lucro <venda> <custo> [categoria] [frete_cheio]\n"
            "Ex: /lucro 250 120 eletronicos 40\n\n"
            "/dre - Ver resumo atual"
        )
        await _enviar_telegram(destino, msg)
        return {"ok": True}

    if texto.startswith("/ofertas"):
        ofertas = await _buscar_ofertas_filtradas()
        if not ofertas:
            await _enviar_telegram(destino, "Nenhuma oferta encontrada entre R$ 50 e R$ 500.")
            return {"ok": True}

        linhas = ["Ofertas filtradas (> R$ 50 e < R$ 500):"]
        for item in ofertas:
            linhas.append(
                f"\n• {item['titulo']} ({item['categoria']})\n"
                f"  Preço: R$ {item['preco_venda']:.2f} | Custo: R$ {item['custo_produto']:.2f}\n"
                f"  Taxa ({item['taxa_ml_percentual']:.1f}%): R$ {item['comissao_ml']:.2f} | "
                f"Frete c/ 50%: R$ {item['frete_com_subsidio']:.2f}\n"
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
                "Use: /lucro <venda> <custo> [categoria] [frete_cheio]\nEx: /lucro 250 120 eletronicos 40",
            )
            return {"ok": True}

        try:
            venda = float(partes[1].replace(",", "."))
            custo = float(partes[2].replace(",", "."))
            categoria = (
                partes[3].lower()
                if len(partes) >= 4 and not partes[3].replace(",", ".").replace(".", "", 1).isdigit()
                else "geral"
            )
            frete_idx = (
                4
                if categoria != "geral"
                or (len(partes) >= 4 and not partes[3].replace(",", ".").replace(".", "", 1).isdigit())
                else 3
            )
            frete = float(partes[frete_idx].replace(",", ".")) if len(partes) > frete_idx else None
        except ValueError:
            await _enviar_telegram(
                destino,
                "Valores inválidos. Ex: /lucro 250 120 eletronicos 40",
            )
            return {"ok": True}

        res = _calcular_lucro_dict(
            CalculoLucroRequest(
                preco_venda=venda,
                custo_produto=custo,
                categoria=categoria,
                frete_cheio=frete,
            )
        )
        msg = (
            f"Simulação de Lucro ({res['categoria']})\n"
            f"Venda: R$ {res['preco_venda']:.2f}\n"
            f"Custo: R$ {res['custo_produto']:.2f}\n"
            f"Taxa ML ({res['taxa_ml_percentual']:.1f}%): R$ {res['comissao_ml']:.2f}\n"
            f"Frete (50% subsídio): R$ {res['frete_com_subsidio']:.2f} (cheio R$ {res['frete_cheio']:.2f})\n"
            f"Lucro líquido: R$ {res['lucro_liquido']:.2f} ({res['margem_percentual']:.1f}%)"
        )
        await _enviar_telegram(destino, msg)
        return {"ok": True}

    await _enviar_telegram(destino, "Comando não reconhecido. Digite /start para ver os comandos.")
    return {"ok": True}