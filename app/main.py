"""REST + WebSocket 서버. 세션은 메모리에만 둔다 (데모용)."""
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field


def _load_env() -> None:
    path = Path(__file__).resolve().parent.parent / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and value.strip() and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


_load_env()

from app import agent  # noqa: E402

app = FastAPI(title="emma cs agent (mock)")
# 기본은 이 PC의 다른 포트에서 띄운 UI만 허용. 다른 주소면 CORS_ORIGIN_REGEX로 지정.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=os.getenv("CORS_ORIGIN_REGEX", r"https?://(localhost|127\.0\.0\.1)(:\d+)?"),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
SESSIONS: dict[str, agent.Session] = {}


class Start(BaseModel):
    caller_id: str = Field(max_length=20)


class Message(BaseModel):
    text: str = Field(max_length=500)


def _handoff(session: agent.Session) -> dict | None:
    """응답에는 사유와 접수 여부만 싣는다. 요약 원문과 고객 정보는 상담사 대기열로만 간다."""
    if session.escalation is None:
        return None
    return {key: session.escalation[key] for key in ("reason", "queued")}


def _view(session_id: str, session: agent.Session, text: str) -> dict:
    return {"session_id": session_id, "reply": text, "state": session.state,
            "done": session.done, "handoff": _handoff(session)}


def _open(caller_id: str) -> tuple[str, agent.Session]:
    session_id = uuid.uuid4().hex
    SESSIONS[session_id] = agent.Session(caller_id)
    return session_id, SESSIONS[session_id]


@app.get("/")
def index() -> FileResponse:
    return FileResponse(Path(__file__).resolve().parent.parent / "static" / "index.html")


@app.post("/sessions")
def create_session(body: Start) -> dict:
    session_id, session = _open(body.caller_id)
    return _view(session_id, session, agent.greet())


@app.post("/sessions/{session_id}/messages")
def post_message(session_id: str, body: Message) -> dict:
    session = SESSIONS.get(session_id)
    if session is None:
        raise HTTPException(404, "session not found")
    return _view(session_id, session, agent.reply(session, body.text))


@app.websocket("/ws")
async def websocket(ws: WebSocket, caller_id: str) -> None:
    await ws.accept()
    session_id, session = _open(caller_id[:20])
    try:
        await ws.send_json(_view(session_id, session, agent.greet()))
        while not session.done:
            text = str((await ws.receive_json()).get("text", ""))[:500]
            answer = await run_in_threadpool(agent.reply, session, text)
            await ws.send_json(_view(session_id, session, answer))
        await ws.close()
    except WebSocketDisconnect:
        pass
    finally:
        SESSIONS.pop(session_id, None)
