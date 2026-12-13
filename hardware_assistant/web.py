"""Loopback-only web interface for the existing hardware assistant."""
import argparse
import hmac
import secrets
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .cli import Assistant

MAX_SESSIONS = 32
SESSION_TTL = 3600
HOSTS = {"127.0.0.1", "localhost", "[::1]"}

class SessionRequest(BaseModel):
    previous: str | None = Field(default=None, max_length=128)

class ChatRequest(BaseModel):
    session: str = Field(min_length=1, max_length=128)
    question: str = Field(min_length=1, max_length=1500)

def create_app(model=None, assistant_factory=Assistant):
    app = FastAPI(title="Local Hardware Assistant", docs_url=None,
                  redoc_url=None, openapi_url=None)
    token = secrets.token_urlsafe(32)
    sessions = {}
    lock = threading.Lock()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "")
        # A strict host and origin check also blocks DNS-rebinding requests.
        host_name = host.rsplit(":", 1)[0] if not host.endswith("]") and ":" in host else host
        if host_name not in HOSTS:
            return JSONResponse({"detail": "Local access only"}, status_code=403)
        if request.client and request.client.host not in {"127.0.0.1", "::1"}:
            return JSONResponse({"detail": "Local access only"}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin != "http://" + host:
            return JSONResponse({"detail": "Invalid origin"}, status_code=403)
        if request.method == "POST":
            supplied = request.headers.get("x-local-token", "")
            if not hmac.compare_digest(supplied.encode(), token.encode()):
                return JSONResponse({"detail": "Invalid local token"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    def index():
        return Path(__file__).with_name("index.html").read_text(encoding="utf-8")

    @app.get("/api/config")
    def config():
        return {"token": token, "mode": "Local LLM + rules" if model else "Rule-based"}

    @app.post("/api/session")
    def new_session(body: SessionRequest):
        now = time.monotonic()
        with lock:
            for sid, state in list(sessions.items()):
                if now - state["last"] > SESSION_TTL and not state["busy"]:
                    del sessions[sid]
            if body.previous in sessions and not sessions[body.previous]["busy"]:
                del sessions[body.previous]
            if len(sessions) >= MAX_SESSIONS:
                raise HTTPException(429, "Session limit reached; restart local server")
            sid = secrets.token_urlsafe(24)
            sessions[sid] = {"assistant": assistant_factory(model=model),
                             "last": now, "busy": False}
        return {"session": sid}

    @app.post("/api/chat")
    def chat(body: ChatRequest):
        question = body.question.strip()
        if not question:
            raise HTTPException(422, "Enter a question")
        with lock:
            state = sessions.get(body.session)
            if state is None or time.monotonic() - state["last"] > SESSION_TTL:
                raise HTTPException(404, "Session expired; start a new chat")
            if state["busy"]:
                raise HTTPException(409, "Question already being processed")
            state["busy"] = True
        try:
            assistant = state["assistant"]
            answer = assistant.ask(question)
            return {"answer": answer, "evidence": assistant.last_evidence}
        finally:
            with lock:
                state["busy"] = False
                state["last"] = time.monotonic()

    return app

def main():
    parser = argparse.ArgumentParser(description="Local hardware chat dashboard")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--model", help="Optional locally installed Ollama model")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a port between 1024 and 65535")
    uvicorn.run(create_app(model=args.model), host="127.0.0.1", port=args.port,
                proxy_headers=False, access_log=False)

if __name__ == "__main__":
    main()
