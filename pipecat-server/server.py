"""FastAPI server for the Pipecat voice agent (port 8001)."""

import asyncio
import contextlib
import logging
import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

import aiohttp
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
    get_pipecat_stop_secs,
    normalize_tts_choice,
    resolve_groq_model,
)

configure_ssl()

from pipecat.pipeline.task import PipelineTask  # noqa: E402
from pipecat.transports.smallwebrtc.request_handler import (  # noqa: E402
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from loguru import logger as loguru_logger  # noqa: E402

from bot import create_pipecat_bot, update_task_eagerness  # noqa: E402
from metrics_collector import PipecatTurnTracker  # noqa: E402

LOG_DIR = REPO_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
PIPECAT_LOG_FILE = LOG_DIR / "pipecat.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(PIPECAT_LOG_FILE, encoding="utf-8"),
    ],
)
loguru_logger.add(str(PIPECAT_LOG_FILE), level="DEBUG", encoding="utf-8")
logger = logging.getLogger("pipecat-server")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await manager.stop_all()
    with contextlib.suppress(Exception):
        await manager.webrtc_handler.close()


app = FastAPI(title="Voice Agent Arena — Pipecat Server", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class StartRequest(BaseModel):
    eagerness: int = 3
    transport: Optional[str] = None
    tts_provider: Optional[str] = None


class EagernessRequest(BaseModel):
    eagerness: int


class TtsRequest(BaseModel):
    tts_provider: str


class OfferRequest(BaseModel):
    sdp: str
    type: str
    pc_id: Optional[str] = None
    restart_pc: Optional[bool] = None
    eagerness: Optional[int] = None
    tts_provider: Optional[str] = None


class PatchOfferCandidate(BaseModel):
    candidate: str
    sdpMid: str
    sdpMLineIndex: int


class PatchOfferRequest(BaseModel):
    pc_id: str
    candidates: list[PatchOfferCandidate]


class PipecatSessionManager:
    """Manages active Pipecat bot tasks, SmallWebRTC connections, and WS clients."""

    def __init__(self) -> None:
        self.eagerness: int = 3
        self.tts_provider: str = normalize_tts_choice(DEFAULT_TTS_PROVIDER)[0]
        self.active_tasks: dict[str, PipelineTask] = {}
        self.active_trackers: dict[str, PipecatTurnTracker] = {}
        self.bot_futures: dict[str, asyncio.Task[None]] = {}
        self.ws_clients: set[WebSocket] = set()
        self.webrtc_handler = SmallWebRTCRequestHandler()

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.ws_clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)

    async def stop_all(self) -> int:
        stopped = 0
        for sid, task in list(self.active_tasks.items()):
            with contextlib.suppress(Exception):
                await task.cancel()
            stopped += 1
        self.active_tasks.clear()
        self.active_trackers.clear()

        for sid, fut in list(self.bot_futures.items()):
            if not fut.done():
                fut.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await fut
        self.bot_futures.clear()
        await self.broadcast({"event": "status", "data": {"status": "disconnected", "framework": "pipecat"}})
        return stopped

    async def set_eagerness(self, eagerness: int) -> dict[str, Any]:
        self.eagerness = clamp_eagerness(eagerness)
        stop_secs = get_pipecat_stop_secs(self.eagerness)
        for tracker in list(self.active_trackers.values()):
            tracker.eagerness = self.eagerness
        for task in list(self.active_tasks.values()):
            with contextlib.suppress(Exception):
                await update_task_eagerness(task, self.eagerness)
        await self.broadcast({
            "event": "status",
            "data": {"status": "config_updated", "framework": "pipecat", "eagerness": self.eagerness, "stop_secs": stop_secs},
        })
        return {"eagerness": self.eagerness, "stop_secs": stop_secs}


manager = PipecatSessionManager()


async def _create_daily_room(api_key: str) -> tuple[str, str]:
    """Create an ephemeral Daily room + meeting token via REST API."""
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    async with aiohttp.ClientSession() as session:
        async with session.post("https://api.daily.co/v1/rooms", headers=headers, json={"properties": {"exp": 3600}}) as resp:
            if resp.status >= 400:
                raise HTTPException(status_code=502, detail=f"Daily room creation failed: {await resp.text()}")
            room_data = await resp.json()
        room_name = room_data["name"]
        room_url = room_data["url"]
        async with session.post(
            "https://api.daily.co/v1/meeting-tokens",
            headers=headers,
            json={"properties": {"room_name": room_name}},
        ) as resp:
            if resp.status >= 400:
                raise HTTPException(status_code=502, detail=f"Daily token creation failed: {await resp.text()}")
            token_data = await resp.json()
    return room_url, token_data["token"]


def _launch_bot_task(
    session_id: str,
    transport_config: dict[str, Any],
    eagerness: int,
    tts_provider: str,
) -> None:
    def on_task(task: PipelineTask) -> None:
        manager.active_tasks[session_id] = task

    def on_tracker(tracker: PipecatTurnTracker) -> None:
        manager.active_trackers[session_id] = tracker

    async def runner_coro() -> None:
        try:
            await create_pipecat_bot(
                transport_config=transport_config,
                eagerness=eagerness,
                tts_provider=tts_provider,
                emit_event=manager.broadcast,
                on_task_created=on_task,
                on_tracker_created=on_tracker,
            )
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.exception("Pipecat bot error for session %s", session_id)
            await manager.broadcast({"event": "error", "data": {"framework": "pipecat", "message": str(exc)}})
        finally:
            manager.active_tasks.pop(session_id, None)
            manager.active_trackers.pop(session_id, None)
            manager.bot_futures.pop(session_id, None)

    manager.bot_futures[session_id] = asyncio.create_task(runner_coro())


@app.get("/health")
async def health() -> dict[str, Any]:
    tts_provider, tts_model = normalize_tts_choice(manager.tts_provider)
    return {
        "status": "ok",
        "framework": "pipecat",
        "transport": os.getenv("PIPECAT_TRANSPORT", "smallwebrtc"),
        "stt_model": DEFAULT_STT_MODEL,
        "llm_model": resolve_groq_model(),
        "tts_provider": tts_provider,
        "tts_model": tts_model,
        "eagerness": manager.eagerness,
        "active_sessions": len(manager.active_tasks),
    }


@app.post("/start")
async def start_bot(payload: Optional[StartRequest] = None, eagerness: int = 3) -> dict[str, Any]:
    req_eagerness = payload.eagerness if payload else eagerness
    manager.eagerness = clamp_eagerness(req_eagerness)
    if payload and payload.tts_provider:
        manager.tts_provider = normalize_tts_choice(payload.tts_provider)[0]
    tts_provider, tts_model = normalize_tts_choice(manager.tts_provider)
    requested_transport = (payload.transport if payload and payload.transport else os.getenv("PIPECAT_TRANSPORT", "smallwebrtc")).lower()

    if requested_transport == "daily":
        daily_key = os.getenv("DAILY_API_KEY", "").strip()
        if not daily_key:
            raise HTTPException(status_code=400, detail="DAILY_API_KEY is not configured; use SmallWebRTC transport instead.")
        await manager.stop_all()
        room_url, token = await _create_daily_room(daily_key)
        session_id = str(uuid.uuid4())
        _launch_bot_task(session_id, {"mode": "daily", "room_url": room_url, "token": token}, manager.eagerness, tts_provider)
        return {
            "transport": "daily",
            "session_id": session_id,
            "room_url": room_url,
            "token": token,
            "eagerness": manager.eagerness,
            "tts_provider": tts_provider,
            "tts_model": tts_model,
            "stop_secs": get_pipecat_stop_secs(manager.eagerness),
        }

    # Default: SmallWebRTC (frontend subsequently POSTs SDP offer to /offer)
    await manager.stop_all()
    return {
        "transport": "smallwebrtc",
        "offer_url": "/offer",
        "eagerness": manager.eagerness,
        "tts_provider": tts_provider,
        "tts_model": tts_model,
        "stop_secs": get_pipecat_stop_secs(manager.eagerness),
    }


@app.post("/offer")
async def webrtc_offer(payload: OfferRequest) -> dict[str, Any]:
    if payload.eagerness is not None:
        manager.eagerness = clamp_eagerness(payload.eagerness)
    if payload.tts_provider is not None:
        manager.tts_provider = normalize_tts_choice(payload.tts_provider)[0]

    async def on_webrtc_connection(webrtc_connection: Any) -> None:
        session_id = getattr(webrtc_connection, "pc_id", None) or str(uuid.uuid4())
        _launch_bot_task(
            session_id,
            {"mode": "smallwebrtc", "webrtc_connection": webrtc_connection},
            manager.eagerness,
            manager.tts_provider,
        )

    answer = await manager.webrtc_handler.handle_web_request(
        SmallWebRTCRequest(
            sdp=payload.sdp,
            type=payload.type,
            pc_id=payload.pc_id,
            restart_pc=payload.restart_pc,
        ),
        on_webrtc_connection,
    )
    if answer is None:
        raise HTTPException(status_code=500, detail="Failed to negotiate SmallWebRTC SDP answer")
    return answer


@app.patch("/offer")
async def webrtc_ice_patch(payload: PatchOfferRequest) -> dict[str, str]:
    await manager.webrtc_handler.handle_patch_request(
        SmallWebRTCPatchRequest(
            pc_id=payload.pc_id,
            candidates=[
                IceCandidate(
                    candidate=c.candidate,
                    sdp_mid=c.sdpMid,
                    sdp_mline_index=c.sdpMLineIndex,
                )
                for c in payload.candidates
            ],
        )
    )
    return {"status": "ok"}


@app.post("/stop")
async def stop_bot() -> dict[str, Any]:
    stopped = await manager.stop_all()
    return {"status": "stopped", "stopped_sessions": stopped}


@app.post("/eagerness")
async def update_eagerness(payload: Optional[EagernessRequest] = None, eagerness: Optional[int] = None) -> dict[str, Any]:
    val = payload.eagerness if payload is not None else (eagerness if eagerness is not None else 3)
    return await manager.set_eagerness(val)


@app.post("/tts")
async def update_tts(payload: TtsRequest) -> dict[str, Any]:
    provider, model = normalize_tts_choice(payload.tts_provider)
    manager.tts_provider = provider
    await manager.broadcast({
        "event": "status",
        "data": {
            "status": "config_updated",
            "framework": "pipecat",
            "tts_provider": provider,
            "tts_model": model,
        },
    })
    return {"tts_provider": provider, "tts_model": model}


@app.websocket("/ws/metrics")
async def metrics_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    manager.ws_clients.add(websocket)
    try:
        await websocket.send_json({
            "event": "status",
            "data": {
                "status": "ws_ready",
                "framework": "pipecat",
                "eagerness": manager.eagerness,
                "stop_secs": get_pipecat_stop_secs(manager.eagerness),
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

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PIPECAT_PORT", "8001")))
