import asyncio
import os
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

TOKENS = {}
EVENTS = []

TUNNEL_URL = os.getenv(
    "PUBLIC_BASE_URL",
    "https://turbo-remarks-unified-anime.trycloudflare.com",
).rstrip("/")


async def _keepalive_loop():
    interval_seconds = int(os.getenv("KEEPALIVE_INTERVAL_SECONDS", "840"))  # 14 min
    target_url = os.getenv("SELF_PING_URL", "").strip()
    if not target_url:
        target_url = f"{TUNNEL_URL}/health"

    async with httpx.AsyncClient(timeout=10.0) as client:
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await client.get(target_url)
            except Exception:
                pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = None
    if os.getenv("ENABLE_KEEPALIVE", "false").lower() == "true":
        task = asyncio.create_task(_keepalive_loop())
    try:
        yield
    finally:
        if task:
            task.cancel()


app = FastAPI(title="Green Edge Backend", lifespan=lifespan)


class CalculoLucroRequest(BaseModel):
    preco_venda: float
    custo_produto: float
    taxa_ml_percentual: float = 16.5
    frete_cheio: float = 0.0
    subsidio_frete_percentual: float = 50.0
    outros_custos: float = 0.0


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
        h1 {{
          font-size: 24px;
          margin-bottom: 8px;
        }}
        p {{
          color: #9fb3a8;
          font-size: 14px;
          line-height: 1.5;
          margin-bottom: 22px;
          word-break: break-word;
        }}
        .btn {{
          display: block;
          text-align: center;
          text-decoration: none;
          background: #10b981;
          color: #06120c;
          font-weight: 700;
          padding: 13px 18px;
          border-radius: 10px;
          transition: opacity 0.15s ease;
        }}
        .btn:hover {{ opacity: 0.9; }}
        .meta {{
          margin-top: 18px;
          font-size: 12px;
          color: #72877c;
        }}
      </style>
    </head>
    <body>
      <div class="card">
        <div class="badge"><span class="dot"></span> API Online</div>
        <h1>Green Edge</h1>
        <p>Servidor ativo e conectado:<br /><strong>{TUNNEL_URL}</strong></p>
        <a class="btn" href="/docs">Abrir /docs</a>
        <div class="meta">Rotas: /health · /callback · /webhook · /api/calcular-lucro · /api/dre-resumo</div>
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
    comissao_ml = dados.preco_venda * (dados.taxa_ml_percentual / 100.0)
    frete_liquido = dados.frete_cheio * (1.0 - (dados.subsidio_frete_percentual / 100.0))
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
        "preco_venda": round(dados.preco_venda, 2),
        "custo_produto": round(dados.custo_produto, 2),
        "comissao_ml": round(comissao_ml, 2),
        "frete_cheio": round(dados.frete_cheio, 2),
        "frete_com_subsidio": round(frete_liquido, 2),
        "outros_custos": round(dados.outros_custos, 2),
        "lucro_liquido": round(lucro_liquido, 2),
        "margem_percentual": round(margem_percentual, 2),
    }


@app.get("/api/dre-resumo")
async def dre_resumo():
    return {
        "receita_bruta": 0.0,
        "deducoes_taxas_frete": 0.0,
        "cmv_custo_produtos": 0.0,
        "resultado_liquido": 0.0,
        "webhooks_recebidos": len(EVENTS),
        "oauth_conectado": "last_auth_code" in TOKENS,
    }