"""FlowSight FastAPI backend application."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine, get_db
from .domain import (
    calculate_drops_per_min,
    compute_eta_minutes,
    compute_flow_deviation_pct,
    format_eta,
    get_or_create_settings,
    process_telemetry,
    rate_ml_hr_to_drops_per_min,
    refresh_bed_status,
    resolve_prescription,
)
from .models import Alert, Bed, TelemetryLog
from .schemas import (
    AlertAcknowledgeIn,
    AlertOut,
    BedCreate,
    BedOut,
    BedUpdate,
    DripCalculationIn,
    DripCalculationOut,
    SettingsOut,
    SettingsUpdate,
    TelemetryIn,
    TelemetryPointOut,
    TelemetryResponse,
)
from .websocket import ws_manager


SEED_BEDS = [
    {
        "bed_id": "ICU-01",
        "device_id": "ESP32-ICU-01",
        "patient_name": "Eleanor Vance",
        "medication": "0.9% Normal Saline",
        "bag_volume_ml": 500.0,
        "remaining_volume_ml": 410.0,
        "drop_factor": 20,
        "target_rate_ml_hr": 125.0,
        "status": "Active",
    },
    {
        "bed_id": "ICU-02",
        "device_id": "ESP32-ICU-02",
        "patient_name": "Marcus Chen",
        "medication": "Lactated Ringer's",
        "bag_volume_ml": 1000.0,
        "remaining_volume_ml": 720.0,
        "drop_factor": 20,
        "target_rate_ml_hr": 150.0,
        "status": "Active",
    },
    {
        "bed_id": "ICU-03",
        "device_id": "ESP32-ICU-03",
        "patient_name": "Sofia Patel",
        "medication": "D5W + 20 mEq KCl (Micro-drip)",
        "bag_volume_ml": 250.0,
        "remaining_volume_ml": 185.0,
        "drop_factor": 60,
        "target_rate_ml_hr": 45.0,
        "status": "Active",
    },
    {
        "bed_id": "ICU-04",
        "device_id": "ESP32-ICU-04",
        "patient_name": "David Morales",
        "medication": "Vancomycin 1g / 250mL",
        "bag_volume_ml": 250.0,
        "remaining_volume_ml": 95.0,
        "drop_factor": 20,
        "target_rate_ml_hr": 120.0,
        "status": "Active",
    },
]


def seed_initial_data(db: Session) -> None:
    get_or_create_settings(db)
    existing = db.scalar(select(Bed.id).limit(1))
    if existing is not None:
        return

    now = datetime.now(timezone.utc)
    for item in SEED_BEDS:
        rate, duration = resolve_prescription(item["bag_volume_ml"], item["target_rate_ml_hr"], None)
        eta = compute_eta_minutes(item["remaining_volume_ml"], rate)
        bed = Bed(
            bed_id=item["bed_id"],
            device_id=item["device_id"],
            patient_name=item["patient_name"],
            medication=item["medication"],
            status=item["status"],
            desired_status=item["status"],
            bag_volume_ml=item["bag_volume_ml"],
            remaining_volume_ml=item["remaining_volume_ml"],
            last_weight_ml=item["remaining_volume_ml"],
            drop_factor=item["drop_factor"],
            target_rate_ml_hr=rate,
            target_duration_min=duration,
            current_rate_ml_hr=rate,
            smoothed_rate_ml_hr=rate,
            current_drops_per_min=round(rate_ml_hr_to_drops_per_min(rate, item["drop_factor"]), 1),
            eta_minutes=eta,
            last_flow_at=now,
        )
        db.add(bed)
    db.commit()


def _find_bed(db: Session, bed_ref: str) -> Bed | None:
    if bed_ref.isdigit():
        bed = db.get(Bed, int(bed_ref))
        if bed is not None:
            return bed
    return db.scalar(select(Bed).where(Bed.bed_id == bed_ref))


def serialize_bed(db: Session, bed: Bed) -> BedOut:
    active_alerts = db.scalars(
        select(Alert)
        .where(Alert.bed_pk == bed.id, Alert.acknowledged.is_(False))
        .order_by(Alert.created_at.desc())
    ).all()

    recent_logs = db.scalars(
        select(TelemetryLog)
        .where(TelemetryLog.bed_pk == bed.id)
        .order_by(TelemetryLog.id.desc())
        .limit(18)
    ).all()
    recent_rates = [round(log.computed_rate_ml_hr, 1) for log in reversed(recent_logs)]

    pct = round((bed.remaining_volume_ml / bed.bag_volume_ml) * 100.0, 1) if bed.bag_volume_ml > 0 else 0.0
    pct = max(0.0, min(100.0, pct))
    target_dpm = round(rate_ml_hr_to_drops_per_min(bed.target_rate_ml_hr, bed.drop_factor), 1)
    deviation = (
        compute_flow_deviation_pct(bed.smoothed_rate_ml_hr, bed.target_rate_ml_hr)
        if bed.status in ("Active", "Alert") and bed.smoothed_rate_ml_hr > 0
        else 0.0
    )

    return BedOut(
        id=bed.id,
        bed_id=bed.bed_id,
        device_id=bed.device_id,
        patient_name=bed.patient_name,
        medication=bed.medication,
        status=bed.status,
        desired_status=bed.desired_status,
        bag_volume_ml=bed.bag_volume_ml,
        remaining_volume_ml=bed.remaining_volume_ml,
        remaining_percent=pct,
        drop_factor=bed.drop_factor,
        target_rate_ml_hr=bed.target_rate_ml_hr,
        target_drops_per_min=target_dpm,
        target_duration_min=bed.target_duration_min,
        current_rate_ml_hr=bed.current_rate_ml_hr,
        smoothed_rate_ml_hr=bed.smoothed_rate_ml_hr,
        current_drops_per_min=bed.current_drops_per_min,
        flow_deviation_pct=deviation,
        eta_minutes=bed.eta_minutes,
        eta_formatted=format_eta(bed.eta_minutes),
        total_drops=bed.total_drops,
        sensor_mode=bed.sensor_mode,
        no_flow_duration_ms=bed.no_flow_duration_ms,
        last_telemetry_at=bed.last_telemetry_at,
        updated_at=bed.updated_at,
        active_alerts=[AlertOut.model_validate(a) for a in active_alerts],
        recent_rates=recent_rates,
    )


def build_snapshot(db: Session) -> dict[str, Any]:
    beds = db.scalars(select(Bed).order_by(Bed.bed_id.asc())).all()
    alerts = db.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(100)).all()
    settings = get_or_create_settings(db)
    return {
        "type": "snapshot",
        "beds": [serialize_bed(db, b).model_dump(mode="json") for b in beds],
        "alerts": [AlertOut.model_validate(a).model_dump(mode="json") for a in alerts],
        "settings": SettingsOut.model_validate(settings).model_dump(mode="json"),
    }


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    if os.getenv("FLOWSIGHT_SKIP_SEED", "0") != "1":
        db = SessionLocal()
        try:
            seed_initial_data(db)
        finally:
            db.close()
    yield


app = FastAPI(
    title="FlowSight Smart IV Drip Monitoring API",
    version="1.0.0",
    description="Real-time hospital IV infusion monitoring, ETA prediction, and safety alert backend.",
    lifespan=lifespan,
)

_raw_cors = os.getenv("FLOWSIGHT_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
_cors_origins = [o.strip() for o in _raw_cors.split(",") if o.strip()] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "flowsight-backend",
        "websocket_clients": ws_manager.active_count,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/telemetry", response_model=TelemetryResponse)
async def ingest_telemetry(payload: TelemetryIn, db: Session = Depends(get_db)) -> TelemetryResponse:
    bed = db.scalar(select(Bed).where(Bed.bed_id == payload.bed_id))
    if bed is None:
        # Plug-and-play provisioning for new ESP32 hardware
        initial_vol = payload.weight_ml if (payload.weight_ml and payload.weight_ml > 0) else 500.0
        rate, duration = resolve_prescription(initial_vol, 125.0, None)
        bed = Bed(
            bed_id=payload.bed_id,
            device_id=payload.device_id,
            patient_name=f"Unassigned ({payload.bed_id})",
            medication="IV Fluid",
            status="Active",
            desired_status="Active",
            bag_volume_ml=round(max(initial_vol, 500.0), 1),
            remaining_volume_ml=round(initial_vol, 2),
            last_weight_ml=round(initial_vol, 2),
            drop_factor=20,
            target_rate_ml_hr=rate,
            target_duration_min=duration,
        )
        db.add(bed)
        db.commit()
        db.refresh(bed)

    triggered = process_telemetry(
        db,
        bed,
        device_id=payload.device_id,
        weight_ml=payload.weight_ml,
        drop_count=payload.drop_count,
        interval_ms=payload.interval_ms,
        timestamp=payload.timestamp,
    )

    bed_out = serialize_bed(db, bed)
    triggered_out = [AlertOut.model_validate(a) for a in triggered]

    await ws_manager.broadcast(
        {
            "type": "telemetry_update",
            "bed": bed_out.model_dump(mode="json"),
            "triggered_alerts": [a.model_dump(mode="json") for a in triggered_out],
        }
    )

    return TelemetryResponse(bed=bed_out, triggered_alerts=triggered_out)


@app.get("/api/beds", response_model=list[BedOut])
def list_beds(db: Session = Depends(get_db)) -> list[BedOut]:
    beds = db.scalars(select(Bed).order_by(Bed.bed_id.asc())).all()
    return [serialize_bed(db, b) for b in beds]


@app.get("/api/beds/{bed_ref}", response_model=BedOut)
def get_bed(bed_ref: str, db: Session = Depends(get_db)) -> BedOut:
    bed = _find_bed(db, bed_ref)
    if bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bed '{bed_ref}' not found.")
    return serialize_bed(db, bed)


@app.post("/api/beds", response_model=BedOut, status_code=status.HTTP_201_CREATED)
async def create_bed(payload: BedCreate, db: Session = Depends(get_db)) -> BedOut:
    normalized_bed_id = payload.bed_id.strip().upper()
    existing = db.scalar(select(Bed).where(Bed.bed_id == normalized_bed_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Bed '{normalized_bed_id}' already exists.",
        )

    rate, duration = resolve_prescription(
        payload.bag_volume_ml,
        payload.target_rate_ml_hr,
        payload.target_duration_min,
    )
    remaining = payload.remaining_volume_ml if payload.remaining_volume_ml is not None else payload.bag_volume_ml
    remaining = min(remaining, payload.bag_volume_ml)

    is_active = payload.status == "Active"
    eta = compute_eta_minutes(remaining, rate) if is_active else None
    bed = Bed(
        bed_id=normalized_bed_id,
        device_id=payload.device_id or f"ESP32-{normalized_bed_id}",
        patient_name=payload.patient_name.strip(),
        medication=payload.medication.strip(),
        status=payload.status,
        desired_status=payload.status,
        bag_volume_ml=round(payload.bag_volume_ml, 1),
        remaining_volume_ml=round(remaining, 2),
        last_weight_ml=round(remaining, 2),
        drop_factor=payload.drop_factor,
        target_rate_ml_hr=rate,
        target_duration_min=duration,
        current_rate_ml_hr=rate if is_active else 0.0,
        smoothed_rate_ml_hr=rate if is_active else 0.0,
        current_drops_per_min=round(rate_ml_hr_to_drops_per_min(rate, payload.drop_factor), 1) if is_active else 0.0,
        eta_minutes=eta,
        last_flow_at=datetime.now(timezone.utc) if is_active else None,
    )
    db.add(bed)
    db.commit()
    db.refresh(bed)

    bed_out = serialize_bed(db, bed)
    await ws_manager.broadcast({"type": "bed_updated", "bed": bed_out.model_dump(mode="json")})
    return bed_out


@app.patch("/api/beds/{bed_ref}", response_model=BedOut)
async def update_bed(bed_ref: str, payload: BedUpdate, db: Session = Depends(get_db)) -> BedOut:
    bed = _find_bed(db, bed_ref)
    if bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bed '{bed_ref}' not found.")

    if payload.device_id is not None:
        bed.device_id = payload.device_id.strip()
    if payload.patient_name is not None:
        bed.patient_name = payload.patient_name.strip()
    if payload.medication is not None:
        bed.medication = payload.medication.strip()
    if payload.drop_factor is not None:
        bed.drop_factor = payload.drop_factor
    if payload.bag_volume_ml is not None:
        bed.bag_volume_ml = round(payload.bag_volume_ml, 1)

    if payload.target_rate_ml_hr is not None or payload.target_duration_min is not None:
        rate, duration = resolve_prescription(
            bed.bag_volume_ml,
            payload.target_rate_ml_hr,
            payload.target_duration_min,
        )
        bed.target_rate_ml_hr = rate
        bed.target_duration_min = duration

    if payload.refill_bag:
        bed.remaining_volume_ml = bed.bag_volume_ml
        bed.last_weight_ml = bed.bag_volume_ml
        bed.no_flow_duration_ms = 0
        bed.total_drops = 0
        bed.last_flow_at = datetime.now(timezone.utc)
        # Clear low/empty bag unacknowledged alerts upon refill
        bag_alerts = db.scalars(
            select(Alert).where(
                Alert.bed_pk == bed.id,
                Alert.acknowledged.is_(False),
                Alert.alert_type.in_(["LOW_BAG", "EMPTY_BAG"]),
            )
        ).all()
        now = datetime.now(timezone.utc)
        for alert in bag_alerts:
            alert.acknowledged = True
            alert.acknowledged_by = "Bag Refill"
            alert.acknowledged_at = now
    elif payload.remaining_volume_ml is not None:
        bed.remaining_volume_ml = round(payload.remaining_volume_ml, 2)
        bed.last_weight_ml = bed.remaining_volume_ml

    if payload.status is not None:
        bed.desired_status = payload.status
        if payload.status in ("Paused", "Idle"):
            bed.current_rate_ml_hr = 0.0
            bed.smoothed_rate_ml_hr = 0.0
            bed.current_drops_per_min = 0.0
            bed.no_flow_duration_ms = 0
            bed.eta_minutes = None
        else:
            bed.no_flow_duration_ms = 0
            bed.last_flow_at = datetime.now(timezone.utc)
            if bed.smoothed_rate_ml_hr <= 0:
                bed.smoothed_rate_ml_hr = bed.target_rate_ml_hr
                bed.current_rate_ml_hr = bed.target_rate_ml_hr
                bed.current_drops_per_min = round(
                    rate_ml_hr_to_drops_per_min(bed.target_rate_ml_hr, bed.drop_factor), 1
                )

    if bed.desired_status == "Active":
        bed.eta_minutes = compute_eta_minutes(bed.remaining_volume_ml, bed.smoothed_rate_ml_hr)

    db.flush()
    refresh_bed_status(db, bed)
    db.commit()
    db.refresh(bed)

    bed_out = serialize_bed(db, bed)
    await ws_manager.broadcast({"type": "bed_updated", "bed": bed_out.model_dump(mode="json")})
    return bed_out


@app.delete("/api/beds/{bed_ref}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_bed(bed_ref: str, db: Session = Depends(get_db)) -> None:
    bed = _find_bed(db, bed_ref)
    if bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bed '{bed_ref}' not found.")
    deleted_bed_id = bed.bed_id
    db.delete(bed)
    db.commit()
    await ws_manager.broadcast({"type": "bed_deleted", "bed_id": deleted_bed_id})


@app.get("/api/beds/{bed_ref}/telemetry", response_model=list[TelemetryPointOut])
def get_bed_telemetry(
    bed_ref: str,
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[TelemetryPointOut]:
    bed = _find_bed(db, bed_ref)
    if bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bed '{bed_ref}' not found.")
    logs = db.scalars(
        select(TelemetryLog)
        .where(TelemetryLog.bed_pk == bed.id)
        .order_by(TelemetryLog.id.desc())
        .limit(limit)
    ).all()
    return [TelemetryPointOut.model_validate(item) for item in reversed(logs)]


@app.get("/api/alerts", response_model=list[AlertOut])
def list_alerts(
    bed_id: str | None = Query(default=None),
    acknowledged: bool | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AlertOut]:
    stmt = select(Alert)
    if bed_id is not None:
        stmt = stmt.where(Alert.bed_id == bed_id)
    if acknowledged is not None:
        stmt = stmt.where(Alert.acknowledged.is_(acknowledged))
    if severity is not None:
        stmt = stmt.where(Alert.severity == severity)
    alerts = db.scalars(stmt.order_by(Alert.created_at.desc()).limit(limit)).all()
    return [AlertOut.model_validate(a) for a in alerts]


@app.post("/api/alerts/{alert_id}/acknowledge", response_model=AlertOut)
async def acknowledge_alert(
    alert_id: int,
    payload: AlertAcknowledgeIn | None = None,
    db: Session = Depends(get_db),
) -> AlertOut:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Alert {alert_id} not found.")

    alert.acknowledged = True
    alert.acknowledged_by = payload.acknowledged_by if payload else "Charge Nurse"
    alert.acknowledged_at = datetime.now(timezone.utc)
    db.flush()

    bed = db.get(Bed, alert.bed_pk)
    if bed is not None:
        refresh_bed_status(db, bed)

    db.commit()
    db.refresh(alert)

    alert_out = AlertOut.model_validate(alert)
    bed_payload = serialize_bed(db, bed).model_dump(mode="json") if bed is not None else None
    await ws_manager.broadcast(
        {
            "type": "alert_acknowledged",
            "alert": alert_out.model_dump(mode="json"),
            "bed": bed_payload,
        }
    )
    return alert_out


@app.post("/api/alerts/acknowledge-all")
async def acknowledge_all_alerts(
    bed_id: str | None = Query(default=None),
    payload: AlertAcknowledgeIn | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(Alert).where(Alert.acknowledged.is_(False))
    if bed_id is not None:
        stmt = stmt.where(Alert.bed_id == bed_id)
    alerts = db.scalars(stmt).all()
    now = datetime.now(timezone.utc)
    actor = payload.acknowledged_by if payload else "Charge Nurse"

    affected_bed_pks: set[int] = set()
    for alert in alerts:
        alert.acknowledged = True
        alert.acknowledged_by = actor
        alert.acknowledged_at = now
        affected_bed_pks.add(alert.bed_pk)

    db.flush()
    for pk in affected_bed_pks:
        bed = db.get(Bed, pk)
        if bed is not None:
            refresh_bed_status(db, bed)

    db.commit()
    await ws_manager.broadcast(build_snapshot(db))
    return {"acknowledged_count": len(alerts)}


@app.get("/api/settings", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)) -> SettingsOut:
    return SettingsOut.model_validate(get_or_create_settings(db))


@app.patch("/api/settings", response_model=SettingsOut)
async def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)) -> SettingsOut:
    settings = get_or_create_settings(db)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(settings, field, value)
    db.commit()
    db.refresh(settings)
    out = SettingsOut.model_validate(settings)
    await ws_manager.broadcast({"type": "settings_updated", "settings": out.model_dump(mode="json")})
    return out


@app.post("/api/calculator", response_model=DripCalculationOut)
def calculate_drip(payload: DripCalculationIn) -> DripCalculationOut:
    rate_ml_hr, time_minutes = resolve_prescription(
        payload.volume_ml,
        payload.target_rate_ml_hr,
        payload.time_minutes,
    )
    drops_per_min = round(calculate_drops_per_min(payload.volume_ml, time_minutes, payload.drop_factor), 2)
    seconds_per_drop = round(60.0 / drops_per_min, 2) if drops_per_min > 0 else None
    return DripCalculationOut(
        volume_ml=payload.volume_ml,
        drop_factor=payload.drop_factor,
        time_minutes=time_minutes,
        rate_ml_hr=rate_ml_hr,
        drops_per_min=drops_per_min,
        seconds_per_drop=seconds_per_drop,
        eta_formatted=format_eta(time_minutes),
    )


@app.websocket("/ws/dashboard")
async def dashboard_websocket(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        db = SessionLocal()
        try:
            await websocket.send_json(build_snapshot(db))
        finally:
            db.close()

        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
            elif msg == "refresh":
                db = SessionLocal()
                try:
                    await websocket.send_json(build_snapshot(db))
                finally:
                    db.close()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
