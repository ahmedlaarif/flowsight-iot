"""Pydantic request and response schemas for FlowSight API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


BedStatus = Literal["Active", "Idle", "Paused", "Alert"]
DesiredBedStatus = Literal["Active", "Idle", "Paused"]
AlertSeverity = Literal["warning", "critical"]


class TelemetryIn(BaseModel):
    device_id: str = Field(..., min_length=1, max_length=64)
    bed_id: str = Field(..., min_length=1, max_length=32)
    weight_ml: float | None = Field(default=None, ge=0.0, le=10000.0)
    drop_count: int | None = Field(default=None, ge=0, le=100000)
    interval_ms: int = Field(default=2000, gt=0, le=3600000)
    timestamp: datetime | None = None

    @model_validator(mode="after")
    def validate_at_least_one_sensor(self) -> "TelemetryIn":
        if self.weight_ml is None and self.drop_count is None:
            raise ValueError("Telemetry packet must include at least one of weight_ml or drop_count.")
        return self


class TelemetryPointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: str
    weight_ml: float | None
    drop_count: int | None
    interval_ms: int
    computed_rate_ml_hr: float
    computed_drops_per_min: float
    timestamp: datetime


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    bed_pk: int
    bed_id: str
    patient_name: str
    alert_type: str
    severity: str
    message: str
    acknowledged: bool
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    created_at: datetime


class AlertAcknowledgeIn(BaseModel):
    acknowledged_by: str = Field(default="Charge Nurse", min_length=1, max_length=80)


class BedCreate(BaseModel):
    bed_id: str = Field(..., min_length=1, max_length=32)
    device_id: str | None = Field(default=None, max_length=64)
    patient_name: str = Field(..., min_length=1, max_length=120)
    medication: str = Field(default="0.9% Normal Saline", min_length=1, max_length=120)
    bag_volume_ml: float = Field(default=500.0, gt=0.0, le=5000.0)
    remaining_volume_ml: float | None = Field(default=None, ge=0.0, le=5000.0)
    drop_factor: int = Field(default=20, ge=1, le=120)
    target_rate_ml_hr: float | None = Field(default=None, gt=0.0, le=2000.0)
    target_duration_min: float | None = Field(default=None, gt=0.0, le=10080.0)
    status: DesiredBedStatus = "Active"


class BedUpdate(BaseModel):
    device_id: str | None = Field(default=None, max_length=64)
    patient_name: str | None = Field(default=None, min_length=1, max_length=120)
    medication: str | None = Field(default=None, min_length=1, max_length=120)
    bag_volume_ml: float | None = Field(default=None, gt=0.0, le=5000.0)
    remaining_volume_ml: float | None = Field(default=None, ge=0.0, le=5000.0)
    drop_factor: int | None = Field(default=None, ge=1, le=120)
    target_rate_ml_hr: float | None = Field(default=None, gt=0.0, le=2000.0)
    target_duration_min: float | None = Field(default=None, gt=0.0, le=10080.0)
    status: DesiredBedStatus | None = None
    refill_bag: bool = False


class BedOut(BaseModel):
    id: int
    bed_id: str
    device_id: str | None
    patient_name: str
    medication: str
    status: str
    desired_status: str
    bag_volume_ml: float
    remaining_volume_ml: float
    remaining_percent: float
    drop_factor: int
    target_rate_ml_hr: float
    target_drops_per_min: float
    target_duration_min: float
    current_rate_ml_hr: float
    smoothed_rate_ml_hr: float
    current_drops_per_min: float
    flow_deviation_pct: float
    eta_minutes: float | None
    eta_formatted: str
    total_drops: int
    sensor_mode: str
    no_flow_duration_ms: int
    last_telemetry_at: datetime | None
    updated_at: datetime
    active_alerts: list[AlertOut] = Field(default_factory=list)
    recent_rates: list[float] = Field(default_factory=list)


class TelemetryResponse(BaseModel):
    bed: BedOut
    triggered_alerts: list[AlertOut] = Field(default_factory=list)


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    occlusion_timeout_sec: int
    low_bag_warning_ml: float
    low_bag_warning_pct: float
    critical_bag_ml: float
    flow_deviation_pct: float
    ema_alpha: float
    updated_at: datetime


class SettingsUpdate(BaseModel):
    occlusion_timeout_sec: int | None = Field(default=None, ge=2, le=120)
    low_bag_warning_ml: float | None = Field(default=None, ge=1.0, le=1000.0)
    low_bag_warning_pct: float | None = Field(default=None, ge=1.0, le=50.0)
    critical_bag_ml: float | None = Field(default=None, ge=0.0, le=500.0)
    flow_deviation_pct: float | None = Field(default=None, ge=1.0, le=100.0)
    ema_alpha: float | None = Field(default=None, ge=0.05, le=1.0)


class DripCalculationIn(BaseModel):
    volume_ml: float = Field(..., gt=0.0, le=10000.0)
    drop_factor: int = Field(default=20, ge=1, le=120)
    time_minutes: float | None = Field(default=None, gt=0.0, le=20000.0)
    target_rate_ml_hr: float | None = Field(default=None, gt=0.0, le=5000.0)

    @model_validator(mode="after")
    def validate_time_or_rate(self) -> "DripCalculationIn":
        if self.time_minutes is None and self.target_rate_ml_hr is None:
            raise ValueError("Provide either time_minutes or target_rate_ml_hr.")
        return self


class DripCalculationOut(BaseModel):
    volume_ml: float
    drop_factor: int
    time_minutes: float
    rate_ml_hr: float
    drops_per_min: float
    seconds_per_drop: float | None
    eta_formatted: str
