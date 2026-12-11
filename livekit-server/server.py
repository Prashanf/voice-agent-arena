"""FastAPI token, eagerness, and metrics bridge server for LiveKit (port 8002)."""

import contextlib
import json
import logging
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.config import (  # noqa: E402
    DEFAULT_STT_MODEL,
    DEFAULT_TTS_PROVIDER,
    clamp_eagerness,
    configure_ssl,
    get_livekit_endpointing_delays,
    normalize_tts_choice,
    resolve_groq_model,
)

configure_ssl()

from livekit import api as lk_api  # noqa: E402

LOG_DIR = REPO_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LIVEKIT_SERVER_LOG_FILE = LOG_DIR / "livekit-server.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LIVEKIT_SERVER_LOG_FILE, encoding="utf-8"),
    ],
)
logger = logging.getLogger("livekit-server")

app = FastAPI(title="Voice Agent Arena — LiveKit Server", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class TokenRequest(BaseModel):
    room_name: Optional[str] = None
    participant_name: Optional[str] = "arena-user"
    eagerness: int = 3
    tts_provider: Optional[str] = None


class EagernessRequest(BaseModel):
    eagerness: int
    room_name: Optional[str] = None


class TtsRequest(BaseModel):
    tts_provider: str


class LiveKitSessionManager:
    def __init__(self) -> None:
        self.eagerness: int = 3
        self.tts_provider: str = normalize_tts_choice(DEFAULT_TTS_PROVIDER)[0]
        self.active_room: Optional[str] = None
        self.ws_clients: set[WebSocket] = set()

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.ws_clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)


manager = LiveKitSessionManager()


def _get_livekit_creds() -> tuple[str, str, str]:
    url = os.getenv("LIVEKIT_URL", "").strip()
    key = os.getenv("LIVEKIT_API_KEY", "").strip()
    secret = os.getenv("LIVEKIT_API_SECRET", "").strip()
    return url, key, secret


@app.get("/health")
async def health() -> dict[str, Any]:
    url, key, secret = _get_livekit_creds()
    min_delay, max_delay = get_livekit_endpointing_delays(manager.eagerness)
    tts_provider, tts_model = normalize_tts_choice(manager.tts_provider)
    return {
        "status": "ok",
        "framework": "livekit",
        "configured": bool(url and key and secret),
        "livekit_url": url or None,
        "stt_model": DEFAULT_STT_MODEL,
        "llm_model": resolve_groq_model(),
        "tts_provider": tts_provider,
        "tts_model": tts_model,
        "eagerness": manager.eagerness,
        "min_endpointing_delay": min_delay,
        "max_endpointing_delay": max_delay,
    }


@app.post("/token")
async def create_token(payload: Optional[TokenRequest] = None) -> dict[str, Any]:
    url, key, secret = _get_livekit_creds()
    if not (url and key and secret):
        raise HTTPException(
            status_code=503,
            detail=(
                "LiveKit credentials missing. Set LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET "
                "in .env (e.g. LiveKit Cloud or local livekit-server --dev)."
            ),
        )

    eagerness = clamp_eagerness(payload.eagerness if payload else manager.eagerness)
    manager.eagerness = eagerness
    if payload and payload.tts_provider:
        manager.tts_provider = normalize_tts_choice(payload.tts_provider)[0]
    tts_provider, tts_model = normalize_tts_choice(manager.tts_provider)

    room_name = (payload.room_name if payload and payload.room_name else f"arena-{uuid.uuid4().hex[:8]}")
    participant = (payload.participant_name if payload and payload.participant_name else "arena-user")
    manager.active_room = room_name

    # Best-effort room creation/metadata update so worker reads latest eagerness + tts_provider
    with contextlib.suppress(Exception):
        async with lk_api.LiveKitAPI(url=url, api_key=key, api_secret=secret) as lk:
            await lk.room.create_room(
                lk_api.CreateRoomRequest(
                    name=room_name,
                    metadata=json.dumps({"eagerness": eagerness, "tts_provider": tts_provider}),
                )
            )

    token = (
        lk_api.AccessToken(key, secret)
        .with_identity(participant)
        .with_name(participant)
        .with_grants(
            lk_api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .to_jwt()
    )

    min_delay, max_delay = get_livekit_endpointing_delays(eagerness)
    return {
        "token": token,
        "url": url,
        "room_name": room_name,
        "eagerness": eagerness,
        "tts_provider": tts_provider,
        "tts_model": tts_model,
        "min_endpointing_delay": min_delay,
        "max_endpointing_delay": max_delay,
    }


@app.post("/tts")
async def update_tts(payload: TtsRequest) -> dict[str, Any]:
    provider, model = normalize_tts_choice(payload.tts_provider)
    manager.tts_provider = provider
    await manager.broadcast({
        "event": "status",
        "data": {
            "status": "config_updated",
            "framework": "livekit",
            "tts_provider": provider,
            "tts_model": model,
        },
    })
    return {"tts_provider": provider, "tts_model": model}


@app.post("/eagerness")
async def update_eagerness(payload: Optional[EagernessRequest] = None, eagerness: Optional[int] = None) -> dict[str, Any]:
    val = payload.eagerness if payload is not None else (eagerness if eagerness is not None else 3)
    manager.eagerness = clamp_eagerness(val)
    min_delay, max_delay = get_livekit_endpointing_delays(manager.eagerness)

    url, key, secret = _get_livekit_creds()
    target_room = (payload.room_name if payload and payload.room_name else manager.active_room)
    if url and key and secret and target_room:
        with contextlib.suppress(Exception):
            async with lk_api.LiveKitAPI(url=url, api_key=key, api_secret=secret) as lk:
                await lk.room.update_room_metadata(
                    lk_api.UpdateRoomMetadataRequest(
                        room=target_room,
                        metadata=json.dumps({"eagerness": manager.eagerness, "tts_provider": manager.tts_provider}),
                    )
                )

    await manager.broadcast({
        "event": "status",
        "data": {
            "status": "config_updated",
            "framework": "livekit",
            "eagerness": manager.eagerness,
            "min_endpointing_delay": min_delay,
            "max_endpointing_delay": max_delay,
        },
    })
    return {
        "eagerness": manager.eagerness,
        "min_endpointing_delay": min_delay,
        "max_endpointing_delay": max_delay,
    }


@app.post("/internal/metrics")
async def ingest_metrics(envelope: dict[str, Any]) -> dict[str, str]:
    await manager.broadcast(envelope)
    return {"status": "ok"}


@app.websocket("/ws/metrics")
async def metrics_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    manager.ws_clients.add(websocket)
    min_delay, max_delay = get_livekit_endpointing_delays(manager.eagerness)
    try:
        await websocket.send_json({
            "event": "status",
            "data": {
                "status": "ws_ready",
                "framework": "livekit",
                "eagerness": manager.eagerness,
                "min_endpointing_delay": min_delay,
                "max_endpointing_delay": max_delay,
            },
        })
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.ws_clients.discard(websocket)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("LIVEKIT_SERVER_PORT", "8002")))
