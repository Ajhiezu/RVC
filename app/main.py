"""
app/main.py — FastAPI application entry point
=============================================
Jalankan dengan:
    python app/main.py
    atau
    uvicorn app.main:app --host 127.0.0.1 --port 8000
"""

import sys
from pathlib import Path

# Pastikan root project ada di sys.path
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.config import API_HOST, API_PORT
from app.utils.logger import log

# ─── FastAPI app ───────────────────────────────────────────────────────────────

app = FastAPI(
    title       = "Hu Tao Voice Converter",
    description = "Local AI Voice Conversion — CPU Mode",
    version     = "1.0.0",
    docs_url    = "/api/docs",
    redoc_url   = "/api/redoc",
)

# CORS (localhost only)
app.add_middleware(
    CORSMiddleware,
    allow_origins  = ["http://localhost:*", "http://127.0.0.1:*"],
    allow_methods  = ["*"],
    allow_headers  = ["*"],
)

# ─── Include API routes ────────────────────────────────────────────────────────

app.include_router(api_router, prefix="/api")

# ─── Serve frontend ────────────────────────────────────────────────────────────

_FRONTEND_DIR = _ROOT / "frontend"

@app.get("/", response_class=HTMLResponse)
async def serve_frontend(request: Request):
    """Serve frontend HTML."""
    index_html = _FRONTEND_DIR / "index.html"
    if index_html.exists():
        return HTMLResponse(content=index_html.read_text(encoding="utf-8"))
    return HTMLResponse(
        content="<h1>Frontend not found</h1><p>Buat file frontend/index.html</p>"
    )


# ─── Startup/Shutdown events ───────────────────────────────────────────────────

@app.on_event("startup")
async def on_startup():
    log.info(f"Hu Tao Voice Converter server started")
    log.info(f"Docs: http://{API_HOST}:{API_PORT}/api/docs")
    log.info(f"UI:   http://{API_HOST}:{API_PORT}/")


@app.on_event("shutdown")
async def on_shutdown():
    log.info("Server shutting down")


# ─── Run ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    print()
    print("═" * 60)
    print("  🎵 Hu Tao Voice Converter — Web Server")
    print(f"     URL: http://{API_HOST}:{API_PORT}")
    print(f"     API Docs: http://{API_HOST}:{API_PORT}/api/docs")
    print("     Tekan Ctrl+C untuk berhenti")
    print("═" * 60)
    print()

    uvicorn.run(
        "app.main:app",
        host    = API_HOST,
        port    = API_PORT,
        reload  = False,
        workers = 1,        # Selalu 1 worker untuk CPU inference
        log_level = "warning",  # Kurangi noise
    )
