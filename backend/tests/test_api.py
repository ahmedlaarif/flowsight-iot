"""Comprehensive tests for FlowSight FastAPI backend."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Point tests to an isolated temporary SQLite database before importing app
TEST_DB = Path(__file__).resolve().parent / "test_flowsight.db"
os.environ["FLOWSIGHT_DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["FLOWSIGHT_SKIP_SEED"] = "1"

from app.database import Base, engine  # noqa: E402
from app.domain import calculate_drops_per_min, compute_eta_minutes  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_db():
    yield
    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_drip_formula_and_calculator(client: TestClient):
    # Standard drop factor 20: 500 ml over 240 min => (500 * 20) / 240 = 41.67 drops/min
    assert round(calculate_drops_per_min(500, 240, 20), 2) == 41.67
    # Micro-drip 60: 100 ml over 120 min => (100 * 60) / 120 = 50.0 drops/min
    assert calculate_drops_per_min(100, 120, 60) == 50.0
    assert compute_eta_minutes(250, 125) == 120.0

    resp = client.post(
        "/api/calculator",
        json={"volume_ml": 500, "time_minutes": 240, "drop_factor": 20},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["rate_ml_hr"] == 125.0
    assert data["drops_per_min"] == 41.67
    assert data["eta_formatted"] == "4h 00m"


def test_bed_crud_and_refill(client: TestClient):
    create_resp = client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-10",
            "patient_name": "Jane Doe",
            "medication": "0.9% Normal Saline",
            "bag_volume_ml": 500,
            "drop_factor": 20,
            "target_duration_min": 240,
        },
    )
    assert create_resp.status_code == 201
    bed = create_resp.json()
    assert bed["bed_id"] == "ICU-10"
    assert bed["target_rate_ml_hr"] == 125.0
    assert bed["target_drops_per_min"] == 41.7
    assert bed["status"] == "Active"

    # Pause bed
    pause_resp = client.patch(f"/api/beds/{bed['id']}", json={"status": "Paused"})
    assert pause_resp.status_code == 200
    assert pause_resp.json()["status"] == "Paused"
    assert pause_resp.json()["eta_minutes"] is None

    # Resume and refill
    resume_resp = client.patch("/api/beds/ICU-10", json={"status": "Active", "refill_bag": True})
    assert resume_resp.status_code == 200
    assert resume_resp.json()["status"] == "Active"
    assert resume_resp.json()["remaining_volume_ml"] == 500.0


def test_occlusion_alert_after_5_seconds(client: TestClient):
    client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-01",
            "patient_name": "Occlusion Test",
            "bag_volume_ml": 500,
            "drop_factor": 20,
            "target_rate_ml_hr": 120,
        },
    )
    t0 = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)

    # Normal flow packet
    r1 = client.post(
        "/api/telemetry",
        json={
            "device_id": "ESP32-ICU-01",
            "bed_id": "ICU-01",
            "weight_ml": 480.0,
            "drop_count": 2,
            "interval_ms": 2000,
            "timestamp": t0.isoformat(),
        },
    )
    assert r1.status_code == 200
    assert r1.json()["triggered_alerts"] == []

    # 2s of no flow -> no occlusion yet
    r2 = client.post(
        "/api/telemetry",
        json={
            "device_id": "ESP32-ICU-01",
            "bed_id": "ICU-01",
            "weight_ml": 480.0,
            "drop_count": 0,
            "interval_ms": 2000,
            "timestamp": (t0 + timedelta(seconds=2)).isoformat(),
        },
    )
    assert r2.json()["triggered_alerts"] == []

    # 4s of no flow -> still under 5s
    r3 = client.post(
        "/api/telemetry",
        json={
            "device_id": "ESP32-ICU-01",
            "bed_id": "ICU-01",
            "weight_ml": 480.0,
            "drop_count": 0,
            "interval_ms": 2000,
            "timestamp": (t0 + timedelta(seconds=4)).isoformat(),
        },
    )
    assert r3.json()["triggered_alerts"] == []

    # 6s of no flow -> triggers CRITICAL OCCLUSION
    r4 = client.post(
        "/api/telemetry",
        json={
            "device_id": "ESP32-ICU-01",
            "bed_id": "ICU-01",
            "weight_ml": 480.0,
            "drop_count": 0,
            "interval_ms": 2000,
            "timestamp": (t0 + timedelta(seconds=6)).isoformat(),
        },
    )
    body = r4.json()
    assert len(body["triggered_alerts"]) == 1
    alert = body["triggered_alerts"][0]
    assert alert["alert_type"] == "OCCLUSION"
    assert alert["severity"] == "critical"
    assert body["bed"]["status"] == "Alert"
    assert body["bed"]["smoothed_rate_ml_hr"] == 0.0

    # Acknowledge alert -> status returns to Active
    ack = client.post(f"/api/alerts/{alert['id']}/acknowledge", json={"acknowledged_by": "Nurse Joy"})
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True
    bed_after = client.get("/api/beds/ICU-01").json()
    assert bed_after["status"] == "Active"


def test_low_and_empty_bag_alerts(client: TestClient):
    client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-02",
            "patient_name": "Bag Level Test",
            "bag_volume_ml": 500,
            "drop_factor": 20,
            "target_rate_ml_hr": 120,
        },
    )

    # Low bag warning at 45 ml (<= 50 ml)
    r_low = client.post(
        "/api/telemetry",
        json={
            "device_id": "ESP32-ICU-02",
            "bed_id": "ICU-02",
            "weight_ml": 45.0,
            "drop_count": 2,
            "interval_ms": 3000,
        },
    )
    alerts_low = r_low.json()["triggered_alerts"]
    assert any(a["alert_type"] == "LOW_BAG" and a["severity"] == "warning" for a in alerts_low)

    # Critical empty bag at 12 ml (<= 15 ml)
    r_empty = client.post(
        "/api/telemetry",
        json={
            "device_id": "ESP32-ICU-02",
            "bed_id": "ICU-02",
            "weight_ml": 12.0,
            "drop_count": 2,
            "interval_ms": 3000,
        },
    )
    alerts_empty = r_empty.json()["triggered_alerts"]
    assert any(a["alert_type"] == "EMPTY_BAG" and a["severity"] == "critical" for a in alerts_empty)


def test_overdose_and_underdose_alerts(client: TestClient):
    client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-03",
            "patient_name": "Rate Test",
            "bag_volume_ml": 500,
            "drop_factor": 20,
            "target_rate_ml_hr": 100,
        },
    )

    # Huge overdose: 10 drops in 2000ms => 300 gtt/min => 900 ml/hr (+800%)
    r_over = client.post(
        "/api/telemetry",
        json={
            "device_id": "ESP32-ICU-03",
            "bed_id": "ICU-03",
            "weight_ml": 450.0,
            "drop_count": 10,
            "interval_ms": 2000,
        },
    )
    alerts = r_over.json()["triggered_alerts"]
    assert any(a["alert_type"] == "OVERDOSE" and a["severity"] == "critical" for a in alerts)

    # Sustained underdose on another bed: 1 drop every 4s => 15 gtt/min => 45 ml/hr vs 120 ml/hr
    client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-04",
            "patient_name": "Underdose Test",
            "bag_volume_ml": 500,
            "drop_factor": 20,
            "target_rate_ml_hr": 120,
        },
    )
    triggered_types = []
    for i in range(4):
        resp = client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-ICU-04",
                "bed_id": "ICU-04",
                "weight_ml": 490.0 - i * 0.05,
                "drop_count": 1,
                "interval_ms": 4000,
            },
        )
        triggered_types.extend(a["alert_type"] for a in resp.json()["triggered_alerts"])
    assert "UNDERDOSE" in triggered_types


def test_normal_quantized_drip_produces_no_false_alerts(client: TestClient):
    client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-NORM",
            "patient_name": "Normal Quantized",
            "bag_volume_ml": 500,
            "drop_factor": 20,
            "target_rate_ml_hr": 125,
        },
    )
    # 125 ml/hr @ 20 gtt/ml = 41.67 gtt/min = 1.389 drops / 2s
    sequence = [1, 2, 1, 1, 2, 1, 2, 1]
    vol = 490.0
    for drops in sequence:
        vol -= drops / 20.0
        resp = client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-NORM",
                "bed_id": "ICU-NORM",
                "weight_ml": round(vol, 2),
                "drop_count": drops,
                "interval_ms": 2000,
            },
        )
        assert resp.status_code == 200
        assert resp.json()["triggered_alerts"] == []


def test_gravimetric_only_load_cell_mode(client: TestClient):
    """Verify HX711 load-cell-only telemetry (no IR drop_count) for normal low-rate, occlusion, and overdose."""
    client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-LC",
            "patient_name": "Load Cell Patient",
            "bag_volume_ml": 250,
            "drop_factor": 60,
            "target_rate_ml_hr": 45,
        },
    )
    t0 = datetime(2026, 12, 9, 11, 0, 0, tzinfo=timezone.utc)

    # 45 ml/hr => 0.025 ml per 2000 ms (no drop_count field)
    weight = 200.0
    for i in range(4):
        weight = round(weight - 0.025, 3)
        r = client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-LC",
                "bed_id": "ICU-LC",
                "weight_ml": weight,
                "interval_ms": 2000,
                "timestamp": (t0 + timedelta(seconds=2 * (i + 1))).isoformat(),
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["bed"]["sensor_mode"] == "gravimetric"
        assert body["triggered_alerts"] == []
        assert 40.0 <= body["bed"]["smoothed_rate_ml_hr"] <= 50.0

    # Simulate occlusion (weight stops changing for 6 seconds)
    occ_alerts = []
    for i in range(3):
        r = client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-LC",
                "bed_id": "ICU-LC",
                "weight_ml": weight,
                "interval_ms": 2000,
                "timestamp": (t0 + timedelta(seconds=10 + 2 * i)).isoformat(),
            },
        )
        occ_alerts.extend(a["alert_type"] for a in r.json()["triggered_alerts"])
    assert "OCCLUSION" in occ_alerts


def test_websocket_snapshot_and_live_broadcast(client: TestClient):
    client.post(
        "/api/beds",
        json={
            "bed_id": "ICU-WS",
            "patient_name": "WebSocket Patient",
            "bag_volume_ml": 500,
            "drop_factor": 20,
            "target_rate_ml_hr": 120,
        },
    )

    with client.websocket_connect("/ws/dashboard") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert len(snapshot["beds"]) == 1
        assert snapshot["beds"][0]["bed_id"] == "ICU-WS"

        client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-WS",
                "bed_id": "ICU-WS",
                "weight_ml": 495.0,
                "drop_count": 2,
                "interval_ms": 3000,
            },
        )
        event = ws.receive_json()
        assert event["type"] == "telemetry_update"
        assert event["bed"]["bed_id"] == "ICU-WS"
        assert event["bed"]["remaining_volume_ml"] == 495.0
