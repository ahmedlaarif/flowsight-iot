"""Core clinical domain math, sensor fusion, ETA prediction, and safety alert rules."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Alert, Bed, SystemSettings, TelemetryLog


def calculate_drops_per_min(volume_ml: float, time_minutes: float, drop_factor: int = 20) -> float:
    """Standard IV drip formula: drops_per_min = (volume_ml * drop_factor) / time_minutes."""
    if volume_ml <= 0 or time_minutes <= 0 or drop_factor <= 0:
        return 0.0
    return (volume_ml * drop_factor) / time_minutes


def rate_ml_hr_to_drops_per_min(rate_ml_hr: float, drop_factor: int = 20) -> float:
    if rate_ml_hr <= 0 or drop_factor <= 0:
        return 0.0
    return (rate_ml_hr * drop_factor) / 60.0


def drops_per_min_to_rate_ml_hr(drops_per_min: float, drop_factor: int = 20) -> float:
    if drops_per_min <= 0 or drop_factor <= 0:
        return 0.0
    return (drops_per_min * 60.0) / drop_factor


def resolve_prescription(
    bag_volume_ml: float,
    target_rate_ml_hr: float | None,
    target_duration_min: float | None,
) -> tuple[float, float]:
    """Return (target_rate_ml_hr, target_duration_min) given either or both."""
    if target_rate_ml_hr is not None and target_rate_ml_hr > 0:
        rate = float(target_rate_ml_hr)
        duration = (bag_volume_ml / rate) * 60.0
        return round(rate, 2), round(duration, 2)
    if target_duration_min is not None and target_duration_min > 0:
        duration = float(target_duration_min)
        rate = (bag_volume_ml / duration) * 60.0
        return round(rate, 2), round(duration, 2)
    # Sensible clinical default: 125 ml/hr (standard 500 ml over 4 hours)
    default_rate = 125.0
    return default_rate, round((bag_volume_ml / default_rate) * 60.0, 2)


def compute_eta_minutes(remaining_volume_ml: float, flow_rate_ml_hr: float) -> float | None:
    if remaining_volume_ml <= 0:
        return 0.0
    if flow_rate_ml_hr < 0.5:
        return None
    return round((remaining_volume_ml / flow_rate_ml_hr) * 60.0, 1)


def format_eta(eta_minutes: float | None) -> str:
    if eta_minutes is None:
        return "--"
    if eta_minutes <= 0:
        return "Empty"
    total_mins = int(round(eta_minutes))
    hours, mins = divmod(total_mins, 60)
    if hours > 0:
        return f"{hours}h {mins:02d}m"
    return f"{mins}m"


def compute_flow_deviation_pct(actual_rate_ml_hr: float, target_rate_ml_hr: float) -> float:
    if target_rate_ml_hr <= 0:
        return 0.0
    return round(((actual_rate_ml_hr - target_rate_ml_hr) / target_rate_ml_hr) * 100.0, 1)


def get_or_create_settings(db: Session) -> SystemSettings:
    settings = db.get(SystemSettings, 1)
    if settings is None:
        settings = SystemSettings(id=1)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


@dataclass
class AlertCandidate:
    alert_type: str
    severity: str
    message: str


def _create_alert_if_not_active(db: Session, bed: Bed, candidate: AlertCandidate) -> Alert | None:
    """Avoid duplicate unacknowledged alerts of the same type for the same bed."""
    existing = db.scalar(
        select(Alert).where(
            Alert.bed_pk == bed.id,
            Alert.alert_type == candidate.alert_type,
            Alert.acknowledged.is_(False),
        )
    )
    if existing is not None:
        # Update message with latest numbers without spamming duplicate rows
        existing.message = candidate.message
        existing.severity = candidate.severity
        return None

    alert = Alert(
        bed_pk=bed.id,
        bed_id=bed.bed_id,
        patient_name=bed.patient_name,
        alert_type=candidate.alert_type,
        severity=candidate.severity,
        message=candidate.message,
    )
    db.add(alert)
    db.flush()
    return alert


def refresh_bed_status(db: Session, bed: Bed) -> None:
    """Sync bed.status from desired_status and any unacknowledged active alerts."""
    if bed.desired_status in ("Idle", "Paused"):
        bed.status = bed.desired_status
        return

    has_active_alert = (
        db.scalar(
            select(Alert.id).where(Alert.bed_pk == bed.id, Alert.acknowledged.is_(False)).limit(1)
        )
        is not None
    )
    bed.status = "Alert" if has_active_alert else "Active"


def _rolling_optical_rate(
    db: Session,
    bed: Bed,
    current_drop_count: int,
    current_interval_ms: int,
    window_ms: int = 10000,
) -> tuple[float, float, int]:
    """Compute rolling drops/min, ml/hr, and accumulated window_ms over recent optical samples."""
    total_drops = current_drop_count
    total_ms = current_interval_ms

    if total_ms < window_ms:
        recent_logs = db.scalars(
            select(TelemetryLog)
            .where(TelemetryLog.bed_pk == bed.id, TelemetryLog.drop_count.is_not(None))
            .order_by(TelemetryLog.id.desc())
            .limit(8)
        ).all()
        for log in recent_logs:
            if log.drop_count is None:
                continue
            total_drops += log.drop_count
            total_ms += log.interval_ms
            if total_ms >= window_ms:
                break

    if total_ms <= 0:
        return 0.0, 0.0, 0
    drops_per_min = total_drops / (total_ms / 60000.0)
    rate_ml_hr = drops_per_min_to_rate_ml_hr(drops_per_min, bed.drop_factor)
    return drops_per_min, rate_ml_hr, total_ms


def _rolling_gravimetric_rate(
    db: Session,
    bed: Bed,
    current_weight_ml: float,
    current_interval_ms: int,
    window_ms: int = 10000,
) -> tuple[float, int]:
    """Compute rolling gravimetric ml/hr over recent HX711 weight readings."""
    recent_logs = db.scalars(
        select(TelemetryLog)
        .where(TelemetryLog.bed_pk == bed.id, TelemetryLog.weight_ml.is_not(None))
        .order_by(TelemetryLog.id.desc())
        .limit(8)
    ).all()

    if not recent_logs:
        return 0.0, 0

    prev_w = current_weight_ml
    oldest_w = current_weight_ml
    accumulated_ms = 0
    step_ms = current_interval_ms

    for log in recent_logs:
        if log.weight_ml is None:
            continue
        # Stop window if a bag refill occurred (older weight is significantly lower than newer weight)
        if log.weight_ml < prev_w - 5.0:
            break
        oldest_w = log.weight_ml
        prev_w = log.weight_ml
        accumulated_ms += step_ms
        step_ms = log.interval_ms
        if accumulated_ms >= window_ms:
            break

    if accumulated_ms <= 0:
        return 0.0, 0

    delta_ml = max(0.0, oldest_w - current_weight_ml)
    rate_ml_hr = delta_ml / (accumulated_ms / 3600000.0)
    return rate_ml_hr, accumulated_ms


def process_telemetry(
    db: Session,
    bed: Bed,
    *,
    device_id: str,
    weight_ml: float | None,
    drop_count: int | None,
    interval_ms: int,
    timestamp: datetime | None,
) -> list[Alert]:
    """Ingest a telemetry packet, update flow & ETA predictions, and evaluate safety rules."""
    settings = get_or_create_settings(db)
    ts = timestamp or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    is_first_telemetry = bed.last_telemetry_at is None
    bed.device_id = device_id
    bed.last_telemetry_at = ts

    # Determine sensor mode
    if weight_ml is not None and drop_count is not None:
        bed.sensor_mode = "dual"
    elif weight_ml is not None:
        bed.sensor_mode = "gravimetric"
    else:
        bed.sensor_mode = "optical"

    # Gravimetric delta calculation
    prev_weight = bed.last_weight_ml if bed.last_weight_ml is not None else bed.remaining_volume_ml
    delta_weight_ml = 0.0
    if weight_ml is not None:
        raw_delta = prev_weight - weight_ml
        # Ignore negative jumps (bag refill) or sudden huge spikes > 50ml in a single packet
        if 0.0 <= raw_delta <= 50.0:
            delta_weight_ml = raw_delta
        bed.remaining_volume_ml = max(0.0, round(weight_ml, 3))
        bed.last_weight_ml = bed.remaining_volume_ml
    elif drop_count is not None and drop_count > 0:
        volume_infused_ml = drop_count / float(bed.drop_factor)
        bed.remaining_volume_ml = max(0.0, round(bed.remaining_volume_ml - volume_infused_ml, 3))

    # Instant optical and gravimetric rates
    instant_drops_per_min = 0.0
    instant_rate_ml_hr = 0.0
    gravimetric_rate_ml_hr = (
        delta_weight_ml / (interval_ms / 3600000.0) if (weight_ml is not None and delta_weight_ml > 0) else 0.0
    )

    if drop_count is not None:
        bed.total_drops += drop_count
        instant_drops_per_min = drop_count / (interval_ms / 60000.0)
        instant_rate_ml_hr = drops_per_min_to_rate_ml_hr(instant_drops_per_min, bed.drop_factor)
        if drop_count == 0 and gravimetric_rate_ml_hr > 1.0:
            instant_rate_ml_hr = gravimetric_rate_ml_hr
            instant_drops_per_min = rate_ml_hr_to_drops_per_min(instant_rate_ml_hr, bed.drop_factor)
    else:
        instant_rate_ml_hr = gravimetric_rate_ml_hr
        instant_drops_per_min = rate_ml_hr_to_drops_per_min(instant_rate_ml_hr, bed.drop_factor)

    # Detect whether fluid moved during this interval
    # In gravimetric-only mode, allow small deltas (>= 0.005 mL) so low-rate infusions (e.g. 20-45 mL/hr) don't false-occlude.
    weight_flow_threshold = 0.005 if drop_count is None else 0.05
    has_flow = (drop_count is not None and drop_count > 0) or (delta_weight_ml >= weight_flow_threshold)

    if bed.desired_status == "Active":
        if has_flow or is_first_telemetry:
            bed.no_flow_duration_ms = 0
            bed.last_flow_at = ts
        else:
            bed.no_flow_duration_ms += interval_ms
            if bed.last_flow_at is not None:
                last_flow_utc = (
                    bed.last_flow_at.replace(tzinfo=timezone.utc)
                    if bed.last_flow_at.tzinfo is None
                    else bed.last_flow_at
                )
                elapsed_ms = int((ts - last_flow_utc).total_seconds() * 1000)
                if elapsed_ms > bed.no_flow_duration_ms:
                    bed.no_flow_duration_ms = elapsed_ms
    else:
        # Paused or Idle infusions should not accumulate occlusion timers
        bed.no_flow_duration_ms = 0

    occlusion_threshold_ms = settings.occlusion_timeout_sec * 1000
    is_occluded = bed.desired_status == "Active" and bed.no_flow_duration_ms >= occlusion_threshold_ms

    # Compute smoothed flow rate
    optical_window_ms = interval_ms
    if bed.desired_status != "Active" or is_occluded:
        bed.current_rate_ml_hr = 0.0
        bed.smoothed_rate_ml_hr = 0.0
        bed.current_drops_per_min = 0.0
    else:
        if drop_count is not None:
            rolling_dpm, rolling_rate, optical_window_ms = _rolling_optical_rate(
                db, bed, drop_count, interval_ms
            )
            # Blend rolling window with EMA for responsive yet noise-free clinical readings
            alpha = settings.ema_alpha
            if bed.smoothed_rate_ml_hr <= 0.0:
                smoothed = rolling_rate
            else:
                smoothed = alpha * rolling_rate + (1.0 - alpha) * bed.smoothed_rate_ml_hr
            bed.current_rate_ml_hr = round(rolling_rate, 1)
            bed.smoothed_rate_ml_hr = round(smoothed, 1)
            bed.current_drops_per_min = round(
                rate_ml_hr_to_drops_per_min(bed.smoothed_rate_ml_hr, bed.drop_factor), 1
            )
        else:
            rolling_grav_rate, grav_window_ms = (
                _rolling_gravimetric_rate(db, bed, bed.remaining_volume_ml, interval_ms)
                if weight_ml is not None
                else (instant_rate_ml_hr, interval_ms)
            )
            if is_first_telemetry and grav_window_ms == 0 and delta_weight_ml <= 0.0:
                # First gravimetric reading establishes baseline weight; wait for next packet for dW/dt
                optical_window_ms = 0
            else:
                effective_grav_rate = rolling_grav_rate if grav_window_ms > 0 else instant_rate_ml_hr
                optical_window_ms = max(interval_ms, grav_window_ms)
                alpha = settings.ema_alpha
                if bed.smoothed_rate_ml_hr <= 0.0 and effective_grav_rate > 0.0:
                    smoothed = effective_grav_rate
                else:
                    smoothed = alpha * effective_grav_rate + (1.0 - alpha) * bed.smoothed_rate_ml_hr
                bed.current_rate_ml_hr = round(effective_grav_rate, 1)
                bed.smoothed_rate_ml_hr = round(smoothed, 1)
                bed.current_drops_per_min = round(
                    rate_ml_hr_to_drops_per_min(bed.smoothed_rate_ml_hr, bed.drop_factor), 1
                )

    # Smart Prediction (ETA)
    if bed.desired_status == "Active" and not is_occluded:
        bed.eta_minutes = compute_eta_minutes(bed.remaining_volume_ml, bed.smoothed_rate_ml_hr)
    else:
        bed.eta_minutes = None if bed.remaining_volume_ml > 0 else 0.0

    # Store telemetry record
    log_entry = TelemetryLog(
        bed_pk=bed.id,
        device_id=device_id,
        weight_ml=weight_ml,
        drop_count=drop_count,
        interval_ms=interval_ms,
        computed_rate_ml_hr=bed.smoothed_rate_ml_hr,
        computed_drops_per_min=bed.current_drops_per_min,
        timestamp=ts,
    )
    db.add(log_entry)

    # Evaluate safety alerts only for active infusions (or low/empty bag while active)
    triggered: list[Alert] = []
    if bed.desired_status == "Active":
        candidates: list[AlertCandidate] = []

        # 1. Occlusion detection (>= 5s without drops or weight drop)
        if is_occluded and bed.remaining_volume_ml > settings.critical_bag_ml:
            secs = round(bed.no_flow_duration_ms / 1000.0, 1)
            candidates.append(
                AlertCandidate(
                    alert_type="OCCLUSION",
                    severity="critical",
                    message=(
                        f"Possible tube occlusion on {bed.bed_id}: no drops or weight change "
                        f"detected for {secs}s (threshold {settings.occlusion_timeout_sec}s)."
                    ),
                )
            )

        # 2. Empty / Low Bag alerts
        pct_remaining = (bed.remaining_volume_ml / bed.bag_volume_ml * 100.0) if bed.bag_volume_ml > 0 else 0.0
        if bed.remaining_volume_ml <= settings.critical_bag_ml:
            candidates.append(
                AlertCandidate(
                    alert_type="EMPTY_BAG",
                    severity="critical",
                    message=(
                        f"Critical IV bag level on {bed.bed_id}: {bed.remaining_volume_ml:.1f} ml "
                        f"remaining (<= {settings.critical_bag_ml:.0f} ml). Replace bag immediately."
                    ),
                )
            )
        elif (
            bed.remaining_volume_ml <= settings.low_bag_warning_ml
            or pct_remaining <= settings.low_bag_warning_pct
        ):
            candidates.append(
                AlertCandidate(
                    alert_type="LOW_BAG",
                    severity="warning",
                    message=(
                        f"Low IV bag warning on {bed.bed_id}: {bed.remaining_volume_ml:.1f} ml "
                        f"({pct_remaining:.1f}%) remaining. Prepare replacement bag."
                    ),
                )
            )

        # 3. Abnormal flow rate (Overdose / Underdose beyond ±15%)
        # Wait for >= 6s of optical sampling to prevent ±1 integer drop quantization false alarms,
        # unless an extreme runaway surge (>= 4 drops in a short interval) is observed.
        rate_check_ready = (
            drop_count is None
            or optical_window_ms >= 6000
            or (drop_count >= 4 and compute_flow_deviation_pct(bed.smoothed_rate_ml_hr, bed.target_rate_ml_hr) > 50.0)
        )
        if (
            has_flow
            and rate_check_ready
            and not is_occluded
            and bed.target_rate_ml_hr > 0
            and bed.smoothed_rate_ml_hr > 0
        ):
            deviation = compute_flow_deviation_pct(bed.smoothed_rate_ml_hr, bed.target_rate_ml_hr)
            if deviation > settings.flow_deviation_pct:
                candidates.append(
                    AlertCandidate(
                        alert_type="OVERDOSE",
                        severity="critical",
                        message=(
                            f"Fast flow rate (Overdose risk) on {bed.bed_id}: "
                            f"{bed.smoothed_rate_ml_hr:.1f} ml/hr vs target {bed.target_rate_ml_hr:.1f} ml/hr "
                            f"(+{deviation:.1f}%)."
                        ),
                    )
                )
            elif deviation < -settings.flow_deviation_pct:
                candidates.append(
                    AlertCandidate(
                        alert_type="UNDERDOSE",
                        severity="warning",
                        message=(
                            f"Slow flow rate (Underdose risk) on {bed.bed_id}: "
                            f"{bed.smoothed_rate_ml_hr:.1f} ml/hr vs target {bed.target_rate_ml_hr:.1f} ml/hr "
                            f"({deviation:.1f}%)."
                        ),
                    )
                )

        for candidate in candidates:
            created = _create_alert_if_not_active(db, bed, candidate)
            if created is not None:
                triggered.append(created)

    refresh_bed_status(db, bed)
    db.commit()
    db.refresh(bed)
    for alert in triggered:
        db.refresh(alert)

    return triggered
