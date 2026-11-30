"""Live traffic-kit backend: state, simulator, device ingest, REST + WebSocket.

Real-time data flow
    ESP32/Arduino kit ──HTTP POST 1 Hz──> POST /api/live/ingest (X-Device-Key)
        sensors: IR break-beam count, ultrasonic stop-bar presence, DS18B20 temp
        actuators: traffic-light LEDs follow the signal config returned in the reply
    Simulator (asyncio, 10 Hz) fills in when no device is connected (or between
        device heartbeats) so the map is always live.
    Browser  <──WS /ws/live (JWT)──  10 Hz snapshot: vehicles, signals, routes, sensors

All state lives in a single event-loop object — no locks needed.
"""
import asyncio
import json
import random
import secrets
import time
from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from . import roadmap as rm
from .auth import ROLE_RANK, decode_token, require

BACKEND_DIR = Path(__file__).resolve().parent
DEVICE_KEY_PATH = BACKEND_DIR / ".device_key"

TICK_SECS = 0.1
DEVICE_TIMEOUT_SECS = 3.0


def _device_key() -> str:
    if not DEVICE_KEY_PATH.exists():
        DEVICE_KEY_PATH.write_text(secrets.token_hex(16), encoding="utf-8")
    return DEVICE_KEY_PATH.read_text(encoding="utf-8").strip()


def _check_device_key(x_device_key: Optional[str]) -> None:
    if not x_device_key or not secrets.compare_digest(x_device_key, _device_key()):
        raise HTTPException(status_code=401, detail="Invalid device key")


class IngestRequest(BaseModel):
    device_id: str = Field(default="kit-01", max_length=64)
    ir_total: int = Field(ge=0, le=10**9, description="IR break-beam cumulative count")
    ultrasonic: int = Field(ge=0, le=1, description="stop-bar presence 0/1")
    temp_c: float = Field(ge=-40.0, le=85.0, description="DS18B20 temperature")


class SignalRequest(BaseModel):
    signal_id: str
    green_secs: int = Field(ge=rm.GREEN_MIN, le=rm.GREEN_MAX)


class RouteRequest(BaseModel):
    route: str


class LiveState:
    def __init__(self):
        now = time.monotonic()
        self.vehicles: dict = {}
        self.next_id = 1
        self.signals: dict = {}
        for sid in rm.SIGNALS:
            g = rm.DEFAULT_GREEN_SECS
            self.signals[sid] = {
                "green": g,
                "started": now - random.uniform(0, rm.signal_cycle(g)),
            }
        self.primary = "center"
        self.spawned = 0
        self.completed = 0
        self.ir_sim = 0
        self.ir_device = 0
        self.device_spawns = 0
        self.stopbar = 0
        self.temp_device: Optional[float] = None
        self.temp_c = 24.5
        self.device_last = 0.0
        self.device_id: Optional[str] = None
        self.spawn_acc = 0.0
        self.spawn_interval = random.uniform(0.9, 2.0)

    # ---------- helpers ----------

    def device_connected(self) -> bool:
        return (time.monotonic() - self.device_last) < DEVICE_TIMEOUT_SECS

    def signal_view(self, sid: str, now: float) -> dict:
        s = self.signals[sid]
        state, left = rm.signal_state_at(s["green"], now - s["started"])
        cfg = rm.SIGNALS[sid]
        return {
            "state": state,
            "secs_left": round(left, 1),
            "green": s["green"],
            "label": cfg["label"],
            "edge": cfg["edge"],
        }

    def can_enter(self, edge_id: str, now: float) -> bool:
        sid = rm.signal_id_for_edge(edge_id)
        if sid is None:
            return True
        s = self.signals[sid]
        state, _ = rm.signal_state_at(s["green"], now - s["started"])
        return state == "green"

    def etas(self, counts: dict) -> dict:
        signals_state = {sid: {"green": s["green"]} for sid, s in self.signals.items()}
        return {
            route: round(rm.route_eta_secs(route, signals_state, counts), 1)
            for route in rm.ROUTES
        }

    # ---------- simulation ----------

    def _spawn(self, now: float) -> None:
        others = [r for r in rm.ROUTES if r != self.primary]
        route = self.primary if (not others or random.random() < 0.7) else random.choice(others)
        edge = rm.ROUTES[route][0]
        vid = f"v{self.next_id}"
        self.next_id += 1
        self.vehicles[vid] = {
            "id": vid,
            "route": route,
            "idx": 0,
            "edge": edge,
            "t": 0.0,
            "entered": self.can_enter(edge, now),
        }
        self.spawned += 1

    def step(self, dt: float) -> None:
        now = time.monotonic()

        # --- spawning: device-driven (IR) when connected, else synthetic Poisson ---
        if self.device_connected():
            n = 0
            while self.ir_device > self.device_spawns and n < 4:
                self._spawn(now)
                self.device_spawns += 1
                n += 1
        else:
            self.spawn_acc += dt
            if self.spawn_acc >= self.spawn_interval:
                self._spawn(now)
                self.ir_sim += 1
                self.spawn_acc = 0.0
                self.spawn_interval = random.uniform(0.8, 2.4)
            # slow temperature drift when no DS18B20 feed
            self.temp_c = max(20.0, min(30.0, self.temp_c + random.uniform(-0.05, 0.05)))

        # --- movement ---
        counts = Counter(v["edge"] for v in self.vehicles.values())
        finished = []
        for v in self.vehicles.values():
            if v["t"] >= 1.0:
                edges = rm.ROUTES[v["route"]]
                nxt = edges[v["idx"] + 1] if v["idx"] + 1 < len(edges) else None
                if nxt is None:
                    finished.append(v["id"])
                elif self.can_enter(nxt, now):
                    v["idx"] += 1
                    v["edge"] = nxt
                    v["t"] = 0.0
                    v["entered"] = True
                continue
            if not v["entered"]:
                if self.can_enter(v["edge"], now):
                    v["entered"] = True
                else:
                    continue
            speed = rm.edge_speed(v["edge"], counts.get(v["edge"], 1))
            v["t"] = min(1.0, v["t"] + speed * dt / rm.edge_length(v["edge"]))
        for vid in finished:
            del self.vehicles[vid]
            self.completed += 1

    # ---------- snapshot ----------

    def snapshot(self) -> dict:
        now = time.monotonic()
        connected = self.device_connected()
        waiting = sum(1 for v in self.vehicles.values() if not v["entered"])
        counts = Counter(v["edge"] for v in self.vehicles.values())
        temp = self.temp_device if (connected and self.temp_device is not None) else self.temp_c
        return {
            "ts": round(now, 3),
            "map": rm.map_geometry(),
            "vehicles": [
                {
                    "id": v["id"],
                    "edge": v["edge"],
                    "t": round(v["t"], 3),
                    "route": v["route"],
                    "waiting": (not v["entered"]) or v["t"] >= 1.0,
                }
                for v in self.vehicles.values()
            ],
            "signals": {sid: self.signal_view(sid, now) for sid in rm.SIGNALS},
            "routes": {"primary": self.primary, "etas": self.etas(counts)},
            "sensors": {
                "ir_total": self.ir_device if connected else self.ir_sim,
                "queue": waiting,
                "stopbar": self.stopbar if connected else (1 if waiting else 0),
                "temp_c": round(temp, 1),
                "device_connected": connected,
                "device_id": self.device_id,
            },
            "stats": {
                "active": len(self.vehicles),
                "spawned": self.spawned,
                "completed": self.completed,
            },
        }


STATE = LiveState()
_CLIENTS: set = set()
_TASK: Optional[asyncio.Task] = None


async def _sim_loop() -> None:
    while True:
        t0 = time.monotonic()
        STATE.step(TICK_SECS)
        message = json.dumps(STATE.snapshot())
        dead = []
        for ws in list(_CLIENTS):
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            _CLIENTS.discard(ws)
        await asyncio.sleep(max(0.0, TICK_SECS - (time.monotonic() - t0)))


async def start_simulator() -> None:
    global _TASK
    if _TASK is None or _TASK.done():
        _TASK = asyncio.create_task(_sim_loop())


# ---------------- REST ----------------

router = APIRouter(prefix="/api/live")


@router.get("/state")
async def live_state(_user: dict = Depends(require("viewer"))) -> dict:
    return STATE.snapshot()


@router.post("/signal")
async def set_signal(req: SignalRequest, _user: dict = Depends(require("analyst"))) -> dict:
    if req.signal_id not in rm.SIGNALS:
        raise HTTPException(status_code=404, detail=f"Unknown signal '{req.signal_id}'")
    STATE.signals[req.signal_id]["green"] = req.green_secs
    now = time.monotonic()
    return {"signals": {sid: STATE.signal_view(sid, now) for sid in rm.SIGNALS}}


@router.post("/route")
async def set_route(req: RouteRequest, _user: dict = Depends(require("analyst"))) -> dict:
    if req.route not in rm.ROUTES:
        raise HTTPException(status_code=400, detail=f"Unknown route '{req.route}'")
    STATE.primary = req.route
    counts = Counter(v["edge"] for v in STATE.vehicles.values())
    return {"primary": STATE.primary, "etas": STATE.etas(counts)}


@router.post("/ingest")
async def ingest(req: IngestRequest, x_device_key: Optional[str] = Header(default=None)) -> dict:
    """Device telemetry push (1 Hz from the kit). Returns current signal config
    so the firmware can drive its LEDs and pick up dial changes."""
    _check_device_key(x_device_key)
    STATE.ir_device = req.ir_total
    STATE.stopbar = req.ultrasonic
    STATE.temp_device = req.temp_c
    STATE.device_last = time.monotonic()
    STATE.device_id = req.device_id
    now = time.monotonic()
    return {
        "ok": True,
        "signals": {
            sid: {**STATE.signal_view(sid, now), "green": STATE.signals[sid]["green"]}
            for sid in rm.SIGNALS
        },
        "primary": STATE.primary,
    }


@router.get("/config")
async def device_config(x_device_key: Optional[str] = Header(default=None)) -> dict:
    """Same payload as the ingest reply, for firmware that polls instead of POSTs."""
    _check_device_key(x_device_key)
    now = time.monotonic()
    return {
        "signals": {
            sid: {**STATE.signal_view(sid, now), "green": STATE.signals[sid]["green"]}
            for sid in rm.SIGNALS
        },
        "primary": STATE.primary,
    }


@router.get("/device-key")
async def get_device_key(_user: dict = Depends(require("admin"))) -> dict:
    return {"device_key": _device_key()}


# ---------------- WebSocket (browser live stream) ----------------

ws_router = APIRouter(prefix="/ws")


@ws_router.websocket("/live")
async def ws_live(ws: WebSocket, token: str = Query(default="")) -> None:
    payload = decode_token(token) if token else None
    role = payload.get("role", "") if payload else ""
    if ROLE_RANK.get(role, 0) < ROLE_RANK["viewer"]:
        await ws.close(code=4401, reason="unauthorized")
        return
    await ws.accept()
    _CLIENTS.add(ws)
    try:
        await ws.send_text(json.dumps(STATE.snapshot()))
        while True:
            await ws.receive_text()  # keep-alive pings from the client
    except WebSocketDisconnect:
        pass
    finally:
        _CLIENTS.discard(ws)
