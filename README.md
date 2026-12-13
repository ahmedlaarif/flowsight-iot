# FlowSight IoT — IV Drip Monitoring Prototype

An engineering demonstration of an IV drip monitoring pipeline: ESP32 sensors (load cell + IR drop counter) → FastAPI backend → WebSocket → React nurse dashboard.

![FlowSight ward dashboard](docs/assets/ward.png)

> **Prototype for engineering demonstration only.** Not a medical device, not validated for clinical use, and the firmware has never been run on real hardware.

## What actually works today

- FastAPI backend with REST endpoints for beds, telemetry, alerts, settings and the drip calculator, plus a WebSocket dashboard feed
- Bed simulator (standard library only) with demo, occlusion, overdose, underdose and low-bag scenarios
- React dashboard: live flow trend, predicted ETA, alert engine and drip calculator
- 8 pytest tests covering the drip formula, bed CRUD, occlusion timing, low/empty bag, dose deviation and WebSocket broadcast

## Limits

- SQLite only
- No authentication: anyone who can reach the API can control beds
- Firmware untested on real hardware
- No clinical validation

## Run it locally

Setup and run commands for the backend, the simulator and the frontend are in [docs/PUBLIC_SHOWCASE_README.md](docs/PUBLIC_SHOWCASE_README.md).

## Licence

All rights reserved. See [LICENSE](LICENSE).
