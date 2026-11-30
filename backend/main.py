"""Backend API for the Urban Traffic Analytics dashboard.

Routes are separated per role, each behind its own APIRouter:

    public   POST /api/auth/login,  GET /api/health
    viewer   GET  /api/auth/me,  /api/viewer/metrics,  /api/viewer/sensors,
                                 /api/viewer/timeseries
    analyst  GET  /api/analyst/report, /api/analyst/data-quality,
                                 /api/analyst/scalability, /api/analyst/compute,
                                 /api/analyst/predictions
    admin    GET/POST /api/admin/users,  PUT /api/admin/users/{username}/role,
                                 DELETE /api/admin/users/{username}

Run from the project root:
    python -m uvicorn backend.main:app --host 127.0.0.1 --port 8050
"""
import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

import pandas as pd
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auth import (
    ROLE_RANK,
    TOKEN_TTL_SECONDS,
    authenticate,
    create_token,
    list_users,
    add_user,
    set_role,
    remove_user,
    require,
)
from contextlib import asynccontextmanager

from .live import router as live_router, ws_router as live_ws_router, start_simulator

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
REPORT_PATH = ROOT / "traffic_analytics_report.json"
RAW_CSV_PATH = ROOT / "data" / "raw" / "METR-LA.csv"
PREDICTIONS_PATH = ROOT / "predictions_sample.json"

@asynccontextmanager
async def lifespan(_app: FastAPI):
    await start_simulator()
    yield


app = FastAPI(
    title="Urban Traffic Analytics API",
    description="RBAC-separated backend: /api/viewer/*, /api/analyst/*, /api/admin/*, /api/live/*",
    version="1.2.0",
    lifespan=lifespan,
)

# ---------------- Per-role routers ----------------

public_router = APIRouter(prefix="/api")
viewer_router = APIRouter(prefix="/api/viewer", dependencies=[Depends(require("viewer"))])
analyst_router = APIRouter(prefix="/api/analyst", dependencies=[Depends(require("analyst"))])
admin_router = APIRouter(prefix="/api/admin", dependencies=[Depends(require("admin"))])
identity_router = APIRouter(prefix="/api", dependencies=[Depends(require("viewer"))])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    role: str = Field(pattern="^(viewer|analyst|admin)$")


class RoleUpdateRequest(BaseModel):
    role: str = Field(pattern="^(viewer|analyst|admin)$")


def _load_json(path: Path) -> dict:
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"{path.name} not found. Run the pipeline first: python -m src.main",
        )
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=500, detail=f"Invalid JSON in {path.name}: {e}")


@lru_cache(maxsize=1)
def _load_raw_csv() -> pd.DataFrame:
    if not RAW_CSV_PATH.exists():
        return pd.DataFrame(columns=["timestamp", "sensor_id", "speed"])
    df = pd.read_csv(RAW_CSV_PATH)
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df = df.dropna(subset=["timestamp"])
    df["speed"] = pd.to_numeric(df["speed"], errors="coerce")
    return df


# ---------------- Public ----------------

@public_router.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "report_available": REPORT_PATH.exists(),
        "predictions_available": PREDICTIONS_PATH.exists(),
        "raw_data_available": RAW_CSV_PATH.exists(),
    }


@public_router.post("/auth/login")
def login(req: LoginRequest) -> dict:
    user = authenticate(req.username, req.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_token(user["username"], user["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": user["username"],
        "role": user["role"],
        "expires_in": TOKEN_TTL_SECONDS,
    }


# ---------------- Identity (any authenticated role) ----------------

@identity_router.get("/auth/me")
def me(user: dict = Depends(require("viewer"))) -> dict:
    return user


# ---------------- Viewer ----------------

@viewer_router.get("/metrics")
def viewer_metrics() -> dict:
    report = _load_json(REPORT_PATH)
    return {
        "dataset": report.get("dataset"),
        "timestamp": report.get("timestamp"),
        "model_performance": report.get("model_performance", {}),
        "gold_summary": report.get("gold_summary", {}),
        "ingestion_results": report.get("ingestion_results", {}),
    }


@viewer_router.get("/sensors")
def viewer_sensors() -> list:
    df = _load_raw_csv()
    if df.empty:
        return []
    return sorted(df["sensor_id"].dropna().unique().tolist())


@viewer_router.get("/timeseries")
def viewer_timeseries(
    sensor_id: Optional[str] = Query(None),
    limit: int = Query(500, ge=1, le=5000),
) -> dict:
    df = _load_raw_csv()
    if df.empty:
        raise HTTPException(status_code=404, detail="Raw dataset not found")
    sensors = sorted(df["sensor_id"].dropna().unique().tolist())
    if not sensors:
        raise HTTPException(status_code=404, detail="No sensors in dataset")
    sid = sensor_id if sensor_id in sensors else sensors[0]
    series = (
        df[df["sensor_id"] == sid]
        .dropna(subset=["speed"])
        .sort_values("timestamp")
        .tail(limit)
    )
    return {
        "sensor_id": sid,
        "available_sensors": sensors,
        "points": [
            {"timestamp": row.timestamp.strftime("%Y-%m-%d %H:%M"), "speed": float(row.speed)}
            for row in series.itertuples()
        ],
    }


# ---------------- Analyst ----------------

@analyst_router.get("/report")
def analyst_report() -> dict:
    return _load_json(REPORT_PATH)


@analyst_router.get("/data-quality")
def analyst_data_quality() -> dict:
    report = _load_json(REPORT_PATH)
    return {
        "bronze": report.get("data_summary", {}),
        "silver": report.get("silver_quality", {}),
    }


@analyst_router.get("/scalability")
def analyst_scalability() -> list:
    report = _load_json(REPORT_PATH)
    return report.get("scalability_results", [])


@analyst_router.get("/compute")
def analyst_compute() -> list:
    report = _load_json(REPORT_PATH)
    return report.get("compute_results", [])


@analyst_router.get("/predictions")
def analyst_predictions(limit: int = Query(500, ge=1, le=5000)) -> dict:
    data = _load_json(PREDICTIONS_PATH)
    items = data.get("predictions", data if isinstance(data, list) else [])
    return {
        "generated_at": data.get("generated_at") if isinstance(data, dict) else None,
        "count": len(items),
        "points": items[:limit],
    }


# ---------------- Admin ----------------

@admin_router.get("/users")
def admin_list_users() -> dict:
    return {"users": list_users(), "roles": list(ROLE_RANK)}


@admin_router.post("/users", status_code=201)
def admin_create_user(req: CreateUserRequest) -> dict:
    try:
        return add_user(req.username, req.password, req.role)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@admin_router.put("/users/{username}/role")
def admin_change_role(username: str, req: RoleUpdateRequest, admin: dict = Depends(require("admin"))) -> dict:
    if username == admin["username"]:
        raise HTTPException(status_code=400, detail="You cannot change your own role")
    try:
        return set_role(username, req.role)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@admin_router.delete("/users/{username}")
def admin_delete_user(username: str, admin: dict = Depends(require("admin"))) -> dict:
    if username == admin["username"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    try:
        remove_user(username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"deleted": username}


# Order matters: identity first so /api/auth/me beats public /api/auth/login patterns,
# then role routers, then static frontend last so only unmatched paths hit it.
app.include_router(identity_router)
app.include_router(public_router)
app.include_router(viewer_router)
app.include_router(analyst_router)
app.include_router(admin_router)
app.include_router(live_router)
app.include_router(live_ws_router)

if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
