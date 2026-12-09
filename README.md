# FlowSight — Smart IV Drip Monitoring & Prediction IoT System

**FlowSight** is a full-stack hospital IoT monitoring platform that enables nurses to track multiple patient IV infusions in real time, predict exact time remaining (ETA), and receive instant safety alerts for **tube occlusions**, **low/empty bags**, and **abnormal flow rates (overdose / underdose)**.

---

## Monorepo Architecture

```text
Smart IV Drip Monitoring & Prediction IoT system/
├── backend/                  # FastAPI + SQLite (SQLAlchemy 2) + WebSockets + Pytest
│   ├── app/
│   │   ├── main.py           # REST endpoints, WebSocket /ws/dashboard, seed data
│   │   ├── domain.py         # Clinical drip math, dual-sensor fusion, EMA, alert engine
│   │   ├── models.py         # SQLite ORM models (Bed, Alert, TelemetryLog, SystemSettings)
│   │   ├── schemas.py        # Pydantic v2 validation & response schemas
│   │   ├── database.py       # SQLAlchemy SQLite engine & session setup
│   │   └── websocket.py      # Live dashboard WebSocket connection manager
│   ├── tests/test_api.py     # Automated API, alert engine & WebSocket test suite
│   ├── pytest.ini
│   └── requirements.txt
├── frontend/                 # React 19 + Vite + Tailwind CSS v4 nurse station UI
│   ├── src/
│   │   ├── App.jsx           # Multi-bed ward monitor, WebSocket client, alert banners
│   │   ├── api.js            # REST & WebSocket API client
│   │   ├── sound.js          # Web Audio API clinical alert chime
│   │   └── components/
│   │       ├── BedCard.jsx           # Live bed monitor card with SVG IV bag & sparkline
│   │       ├── InfusionModal.jsx     # Add / configure infusion prescription modal
│   │       ├── DripCalculator.jsx    # Interactive clinical drip-rate calculator
│   │       ├── HistorySettings.jsx   # Alert audit log & threshold configuration
│   │       ├── IvBagVisual.jsx       # Animated IV bag fill SVG gauge
│   │       └── Sparkline.jsx         # Live flow-rate trend SVG sparkline
│   ├── package.json
│   └── vite.config.js
├── simulator/                # Zero-dependency Python ESP32 hardware simulator
│   └── simulate.py           # Interactive & scripted multi-bed telemetry generator
├── firmware/                 # ESP32 C++ firmware (Arduino IDE & PlatformIO ready)
│   ├── flowsight_esp32.ino   # HX711 load cell + IR drop interrupt + HTTP JSON telemetry
│   └── platformio.ini
└── README.md
```

---

## Clinical Features & Safety Rules

| Feature | Formula / Behavior |
| :--- | :--- |
| **IV Drip Rate Formula** | `drops_per_min = (volume_ml * drop_factor) / time_minutes` (default `20` gtt/mL, supports `10`, `15`, `20`, `60` micro-drip) |
| **Dual Sensor Fusion** | Supports **Gravimetric (HX711 Load Cell)** + **Optical (IR Drop Interrupt)** simultaneously, or either sensor independently |
| **Smart ETA Prediction** | Rolling optical window + Exponential Moving Average (EMA) flow smoothing -> `ETA = (remaining_ml / smoothed_ml_hr) * 60` |
| **Occlusion Alert (Critical)** | Triggers if no drops and no meaningful weight change occur for `>= 5 seconds` during an active infusion |
| **Low / Empty Bag Alerts** | **Warning** at `<= 50 mL` or `<= 10%` remaining; **Critical** at `<= 15 mL` |
| **Abnormal Flow Rate** | **Overdose (Critical)** above `+15%` of target rate; **Underdose (Warning)** below `-15%` of target rate |

All safety thresholds are configurable in real time from the **History & Settings** tab.

---

## Quick Start on Windows (PowerShell)

Open **3 PowerShell terminals** in the project root directory.

### 0. Copy Environment & Firmware Templates (First-Time Setup)

Secret and environment files (`.env`, `firmware/secrets.h`) are gitignored. Copy the provided templates before customizing settings:

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
Copy-Item simulator\.env.example simulator\.env
Copy-Item firmware\secrets.h.example firmware\secrets.h
```

### 1. Start the FastAPI Backend (Terminal 1)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API base URL: `http://127.0.0.1:8000`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`
- WebSocket endpoint: `ws://127.0.0.1:8000/ws/dashboard`
- On first boot, the backend automatically seeds 4 sample ICU beds (`ICU-01` through `ICU-04`) into `backend\flowsight.db`.

### 2. Start the React Nurse Dashboard (Terminal 2)

```powershell
cd frontend
npm install
npm run dev
```

- Open your browser to `http://127.0.0.1:5173`
- Vite automatically proxies `/api` and `/ws` requests to `http://127.0.0.1:8000`.

### 3. Start the Python Hardware Simulator (Terminal 3 — Recommended for Local Testing)

`simulator\simulate.py` requires **zero extra packages** (Python standard library only) and defaults to **Load Cell (HX711) gravimetric-only** telemetry to match the ESP32 firmware default, so you can test the entire platform locally without physical hardware:

```powershell
python simulator\simulate.py
```

#### Interactive Simulator Commands

While `simulate.py` is running, type commands directly at the `flowsight-sim>` prompt:

```text
status                         Show all 4 simulated ESP32 devices & active sensor mode
normal ICU-01                  Restore normal flow rate on ICU-01 (or 'normal all')
occlude ICU-02                 Simulate sudden tube blockage (triggers critical OCCLUSION in >=5s)
overdose ICU-03                Simulate fast runaway drip (+65% above target rate)
underdose ICU-01               Simulate slow flow rate (-45% below target rate)
lowbag ICU-04                  Drop bag volume to 42 mL (LOW_BAG warning -> EMPTY_BAG critical)
empty ICU-04                   Drop bag volume to 12 mL (immediate EMPTY_BAG critical)
refill ICU-04                  Refill bag to full volume and clear bag alerts
sensor gravimetric             Simulate HX711 Load Cell only (default)
sensor dual                    Simulate HX711 Load Cell + optional IR Drop Counter
sensor optical                 Simulate IR Drop Counter only
demo                           Run mixed clinical alert showcase across ICU-01..ICU-04
quit                           Stop simulator
```

You can also run automated non-interactive scenarios:

```powershell
python simulator\simulate.py --scenario demo --duration 20
python simulator\simulate.py --sensor-mode dual --scenario demo --duration 20
python simulator\simulate.py --scenario occlusion --bed ICU-02 --duration 12
```

---

## Running Backend Unit Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

---

## REST & WebSocket API Reference

| Method & Path | Description |
| :--- | :--- |
| `POST /api/telemetry` | Ingest ESP32/simulator JSON packet (`device_id`, `bed_id`, `weight_ml`, `drop_count`, `interval_ms`, `timestamp`) |
| `GET /api/beds` | List all monitored beds with live rates, ETA, sparkline history, and active alerts |
| `POST /api/beds` | Create a new patient bed infusion |
| `PATCH /api/beds/{id}` | Update prescription, pause/resume (`status`), or refill bag (`refill_bag: true`) |
| `DELETE /api/beds/{id}` | Remove a bed from monitoring |
| `GET /api/alerts` | Fetch timestamped alert history (supports `bed_id`, `acknowledged`, `severity`, `limit`) |
| `POST /api/alerts/{id}/acknowledge` | Acknowledge an active alert |
| `GET /api/settings` & `PATCH /api/settings` | Read or update clinical alert thresholds |
| `POST /api/calculator` | Calculate `drops_per_min`, `rate_ml_hr`, and `eta_formatted` |
| `WS /ws/dashboard` | Real-time broadcast of snapshots, telemetry updates, and triggered/acknowledged alerts |

---

## ESP32 Hardware Firmware (`firmware/`)

Flash `firmware/flowsight_esp32.ino` using **Arduino IDE** (install `HX711` by Bogdan Necula) or **PlatformIO** (`cd firmware; pio run --target upload`).

### Default ESP32 Pinout

| Sensor / Component | ESP32 GPIO |
| :--- | :--- |
| HX711 `DOUT` (DT) | `GPIO 16` |
| HX711 `SCK` | `GPIO 4` |
| IR Optical Drop Sensor `OUT` (Interrupt) | `GPIO 27` |
| Manual Tare Pushbutton | `GPIO 14` |
| Status LED | `GPIO 2` |
| Optional Local Alert Buzzer | `GPIO 25` |

Toggle sensors at compile time via flags at the top of `firmware/flowsight_esp32.ino` (**Load Cell HX711** is enabled as the primary default; **IR Drop Counter** is an optional toggle):

```cpp
#define ENABLE_LOAD_CELL    1   // Primary sensor: HX711 Load Cell (DEFAULT ON)
#define ENABLE_IR_SENSOR    0   // Optional toggle: IR Drop Counter (set to 1 to enable)
#define ENABLE_LOCAL_BUZZER 0
```
