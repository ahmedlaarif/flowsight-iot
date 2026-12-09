"""SQLAlchemy ORM models for FlowSight."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Bed(Base):
    __tablename__ = "beds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    bed_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    device_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    patient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    medication: Mapped[str] = mapped_column(String(120), default="0.9% Normal Saline", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Active", nullable=False)  # Active, Idle, Paused, Alert
    desired_status: Mapped[str] = mapped_column(String(20), default="Active", nullable=False)  # Active, Idle, Paused

    # Infusion prescription
    bag_volume_ml: Mapped[float] = mapped_column(Float, default=500.0, nullable=False)
    remaining_volume_ml: Mapped[float] = mapped_column(Float, default=500.0, nullable=False)
    drop_factor: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    target_rate_ml_hr: Mapped[float] = mapped_column(Float, default=125.0, nullable=False)
    target_duration_min: Mapped[float] = mapped_column(Float, default=240.0, nullable=False)

    # Live sensor metrics
    current_rate_ml_hr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    smoothed_rate_ml_hr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    current_drops_per_min: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    eta_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_drops: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sensor_mode: Mapped[str] = mapped_column(String(24), default="gravimetric", nullable=False)  # gravimetric, dual, optical

    # Occlusion & telemetry tracking
    no_flow_duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_weight_ml: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_flow_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_telemetry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    alerts: Mapped[list["Alert"]] = relationship(
        "Alert", back_populates="bed", cascade="all, delete-orphan", order_by="desc(Alert.created_at)"
    )
    telemetry_logs: Mapped[list["TelemetryLog"]] = relationship(
        "TelemetryLog", back_populates="bed", cascade="all, delete-orphan", order_by="desc(TelemetryLog.timestamp)"
    )


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    bed_pk: Mapped[int] = mapped_column(Integer, ForeignKey("beds.id", ondelete="CASCADE"), index=True, nullable=False)
    bed_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    patient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    # OCCLUSION, LOW_BAG, EMPTY_BAG, OVERDOSE, UNDERDOSE
    severity: Mapped[str] = mapped_column(String(16), nullable=False)  # warning, critical
    message: Mapped[str] = mapped_column(Text, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    acknowledged_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    bed: Mapped["Bed"] = relationship("Bed", back_populates="alerts")


class TelemetryLog(Base):
    __tablename__ = "telemetry_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    bed_pk: Mapped[int] = mapped_column(Integer, ForeignKey("beds.id", ondelete="CASCADE"), index=True, nullable=False)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)
    weight_ml: Mapped[float | None] = mapped_column(Float, nullable=True)
    drop_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    interval_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    computed_rate_ml_hr: Mapped[float] = mapped_column(Float, nullable=False)
    computed_drops_per_min: Mapped[float] = mapped_column(Float, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    bed: Mapped["Bed"] = relationship("Bed", back_populates="telemetry_logs")


class SystemSettings(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    occlusion_timeout_sec: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    low_bag_warning_ml: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    low_bag_warning_pct: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    critical_bag_ml: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    flow_deviation_pct: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    ema_alpha: Mapped[float] = mapped_column(Float, default=0.35, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
