"""FlowSight Hardware Simulator — simulates 4 ESP32 IV drip monitors over HTTP/JSON.

Primary local testing tool (no physical ESP32 hardware required).
Defaults to Load Cell (HX711) gravimetric-only telemetry to match the ESP32 firmware
default, with instant switching to dual (HX711 + IR) or optical-only modes.

Usage (Windows PowerShell):
    python simulator\\simulate.py
    python simulator\\simulate.py --sensor-mode dual
    python simulator\\simulate.py --scenario demo --duration 20
    python simulator\\simulate.py --scenario occlusion --bed ICU-02 --duration 12

Interactive commands while running:
    status                      Show all simulated devices and their current state
    normal <bed|all>            Restore normal flow rate on a bed (e.g. normal ICU-01)
    occlude <bed>               Simulate sudden tube occlusion / blockage (0 flow)
    overdose <bed>              Simulate fast overdose drip (+65% above target)
    underdose <bed>             Simulate slow underdose drip (-45% below target)
    lowbag <bed>                Drop remaining volume to 42 ml (low bag -> empty bag)
    empty <bed>                 Drop remaining volume to 12 ml (critical empty bag)
    refill <bed|all>            Refill bag to full volume and notify backend
    sensor <gravimetric|dual|optical>  Switch simulated ESP32 sensor mode live
    demo                        Run mixed clinical demo across all 4 ICU beds
    help                        Show commands
    quit                        Stop simulator
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _load_local_env(env_path: Path) -> None:
    """Load key=value pairs from simulator/.env without overriding existing env vars."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class SimulatedDevice:
    bed_id: str
    device_id: str
    bag_volume_ml: float
    remaining_ml: float
    drop_factor: int
    target_rate_ml_hr: float
    mode: str = "normal"  # normal, occlusion, overdose, underdose, paused
    drop_accumulator: float = 0.0
    last_http_status: str = "init"
    active_alerts: int = 0


DEFAULT_DEVICES = [
    SimulatedDevice("ICU-01", "ESP32-ICU-01", 500.0, 410.0, 20, 125.0),
    SimulatedDevice("ICU-02", "ESP32-ICU-02", 1000.0, 720.0, 20, 150.0),
    SimulatedDevice("ICU-03", "ESP32-ICU-03", 250.0, 185.0, 60, 45.0),
    SimulatedDevice("ICU-04", "ESP32-ICU-04", 250.0, 95.0, 20, 120.0),
]


def http_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 5.0) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else None


class FlowSightSimulator:
    def __init__(
        self,
        base_url: str,
        interval_sec: float = 2.0,
        sensor_mode: str = "gravimetric",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.interval_sec = max(0.5, interval_sec)
        self.sensor_mode = sensor_mode  # gravimetric (HX711 default), dual (HX711+IR), optical (IR only)
        self.devices: dict[str, SimulatedDevice] = {d.bed_id: d for d in DEFAULT_DEVICES}
        self.lock = threading.Lock()
        self.stop_event = threading.Event()

    def set_sensor_mode(self, mode: str) -> None:
        normalized = mode.lower()
        if normalized not in ("gravimetric", "dual", "optical"):
            print("[Simulator] Invalid sensor mode. Choose: gravimetric, dual, optical")
            return
        with self.lock:
            self.sensor_mode = normalized
        print(f"[Simulator] Sensor mode switched to: {normalized.upper()}")

    def sync_from_backend(self) -> bool:
        try:
            beds = http_json("GET", f"{self.base_url}/api/beds")
            if not isinstance(beds, list) or not beds:
                return False
            with self.lock:
                synced: dict[str, SimulatedDevice] = {}
                for bed in beds[:6]:
                    bid = bed["bed_id"]
                    existing = self.devices.get(bid)
                    synced[bid] = SimulatedDevice(
                        bed_id=bid,
                        device_id=bed.get("device_id") or f"ESP32-{bid}",
                        bag_volume_ml=float(bed["bag_volume_ml"]),
                        remaining_ml=float(bed["remaining_volume_ml"]),
                        drop_factor=int(bed["drop_factor"]),
                        target_rate_ml_hr=float(bed["target_rate_ml_hr"]),
                        mode=existing.mode if existing else ("paused" if bed["desired_status"] != "Active" else "normal"),
                    )
                self.devices = synced
            return True
        except Exception as exc:
            print(f"[Simulator] Could not sync from backend ({exc}); using default 4 ICU devices.")
            return False

    def set_mode(self, target: str, mode: str) -> None:
        with self.lock:
            beds = list(self.devices.values()) if target.lower() == "all" else [self.devices.get(target.upper())]
            matched = [b for b in beds if b is not None]
            if not matched:
                print(f"[Simulator] Unknown bed '{target}'. Available: {', '.join(self.devices.keys())}")
                return
            for dev in matched:
                if mode == "lowbag":
                    dev.remaining_ml = 42.0
                    dev.mode = "normal"
                    print(f"[Simulator] {dev.bed_id}: remaining volume set to 42.0 ml (low bag scenario)")
                elif mode == "empty":
                    dev.remaining_ml = 12.0
                    dev.mode = "normal"
                    print(f"[Simulator] {dev.bed_id}: remaining volume set to 12.0 ml (critical empty bag)")
                elif mode == "refill":
                    dev.remaining_ml = dev.bag_volume_ml
                    dev.mode = "normal"
                    try:
                        http_json("PATCH", f"{self.base_url}/api/beds/{dev.bed_id}", {"refill_bag": True, "status": "Active"})
                    except Exception as exc:
                        print(f"[Simulator] Refill API notice for {dev.bed_id}: {exc}")
                    print(f"[Simulator] {dev.bed_id}: bag refilled to {dev.bag_volume_ml:.0f} ml")
                else:
                    dev.mode = mode
                    print(f"[Simulator] {dev.bed_id}: mode -> {mode.upper()}")

    def apply_scenario(self, scenario: str, target_bed: str = "ICU-01") -> None:
        sc = scenario.lower()
        if sc == "normal":
            self.set_mode("all", "normal")
        elif sc == "occlusion":
            self.set_mode(target_bed, "occlusion")
        elif sc == "overdose":
            self.set_mode(target_bed, "overdose")
        elif sc == "underdose":
            self.set_mode(target_bed, "underdose")
        elif sc == "lowbag":
            self.set_mode(target_bed, "lowbag")
        elif sc == "demo":
            ids = list(self.devices.keys())
            if len(ids) >= 1:
                self.set_mode(ids[0], "normal")
            if len(ids) >= 2:
                self.set_mode(ids[1], "occlusion")
            if len(ids) >= 3:
                self.set_mode(ids[2], "overdose")
            if len(ids) >= 4:
                self.set_mode(ids[3], "lowbag")

    def step_once(self) -> None:
        interval_ms = int(self.interval_sec * 1000)
        now_iso = datetime.now(timezone.utc).isoformat()

        with self.lock:
            snapshot = list(self.devices.values())

        for dev in snapshot:
            with self.lock:
                if dev.mode == "paused":
                    continue

                if dev.mode == "occlusion" or dev.remaining_ml <= 0.0:
                    effective_rate = 0.0
                    drops = 0
                else:
                    if dev.mode == "overdose":
                        factor = random.uniform(1.55, 1.75)
                    elif dev.mode == "underdose":
                        factor = random.uniform(0.45, 0.60)
                    else:
                        factor = random.uniform(0.96, 1.04)

                    effective_rate = dev.target_rate_ml_hr * factor
                    expected_drops = (effective_rate * dev.drop_factor / 3600.0) * self.interval_sec
                    dev.drop_accumulator += expected_drops
                    drops = int(dev.drop_accumulator)
                    dev.drop_accumulator -= drops

                    if self.sensor_mode == "gravimetric":
                        infused_ml = effective_rate * (self.interval_sec / 3600.0)
                    else:
                        infused_ml = drops / float(dev.drop_factor)
                    dev.remaining_ml = max(0.0, round(dev.remaining_ml - infused_ml, 3))

                payload: dict[str, Any] = {
                    "device_id": dev.device_id,
                    "bed_id": dev.bed_id,
                    "interval_ms": interval_ms,
                    "timestamp": now_iso,
                }
                if self.sensor_mode in ("gravimetric", "dual"):
                    payload["weight_ml"] = round(dev.remaining_ml, 3)
                if self.sensor_mode in ("optical", "dual"):
                    payload["drop_count"] = drops

            try:
                resp = http_json("POST", f"{self.base_url}/api/telemetry", payload)
                bed_state = resp.get("bed", {})
                triggered = resp.get("triggered_alerts", [])
                with self.lock:
                    dev.last_http_status = "200 OK"
                    dev.active_alerts = len(bed_state.get("active_alerts", []))
                    # Keep target rate & drop factor synced if nurse updated prescription in UI
                    if "target_rate_ml_hr" in bed_state:
                        dev.target_rate_ml_hr = float(bed_state["target_rate_ml_hr"])
                    if "drop_factor" in bed_state:
                        dev.drop_factor = int(bed_state["drop_factor"])
                    if "bag_volume_ml" in bed_state:
                        dev.bag_volume_ml = float(bed_state["bag_volume_ml"])
                    # Sync bag refill triggered from the UI
                    server_rem = float(bed_state.get("remaining_volume_ml", dev.remaining_ml))
                    if server_rem - dev.remaining_ml > 20.0:
                        dev.remaining_ml = server_rem
                for alert in triggered:
                    print(
                        f"\n[ALERT TRIGGERED] {alert['severity'].upper()} | {alert['bed_id']} | "
                        f"{alert['alert_type']}: {alert['message']}"
                    )
            except urllib.error.URLError as exc:
                with self.lock:
                    dev.last_http_status = f"ERR ({exc.reason})"
            except Exception as exc:
                with self.lock:
                    dev.last_http_status = f"ERR ({exc})"

    def print_status(self) -> None:
        print(f"\n--- FlowSight Simulated ESP32 Devices (Sensor: {self.sensor_mode.upper()}) ---")
        print(f"{'BED':<8} {'DEVICE':<14} {'MODE':<11} {'REM (ml)':<10} {'TARGET':<12} {'ALERTS':<7} {'HTTP'}")
        with self.lock:
            for dev in self.devices.values():
                print(
                    f"{dev.bed_id:<8} {dev.device_id:<14} {dev.mode.upper():<11} "
                    f"{dev.remaining_ml:<10.1f} {dev.target_rate_ml_hr:<6.1f} ml/hr "
                    f"{dev.active_alerts:<7} {dev.last_http_status}"
                )
        print("-----------------------------------------")

    def run_loop(self, duration_sec: float = 0.0) -> None:
        start = time.monotonic()
        while not self.stop_event.is_set():
            tick_start = time.monotonic()
            self.step_once()
            if duration_sec > 0 and (time.monotonic() - start) >= duration_sec:
                self.stop_event.set()
                break
            elapsed = time.monotonic() - tick_start
            sleep_for = max(0.1, self.interval_sec - elapsed)
            self.stop_event.wait(timeout=sleep_for)


def interactive_shell(sim: FlowSightSimulator) -> None:
    print("\nFlowSight Hardware Simulator running. Type 'help' for commands, 'quit' to exit.")
    sim.print_status()
    while not sim.stop_event.is_set():
        try:
            raw = input("flowsight-sim> ").strip()
        except (EOFError, KeyboardInterrupt):
            sim.stop_event.set()
            break
        if not raw:
            continue
        parts = raw.split()
        cmd = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else "ICU-01"

        if cmd in ("quit", "exit", "q"):
            sim.stop_event.set()
            break
        elif cmd == "help":
            print(
                "Commands:\n"
                "  status                Show simulated ESP32 devices\n"
                "  normal <bed|all>      Normal drip flow\n"
                "  occlude <bed>         Simulate tube occlusion (0 drops)\n"
                "  overdose <bed>        Simulate fast overdose drip (+65%)\n"
                "  underdose <bed>       Simulate slow underdose drip (-45%)\n"
                "  lowbag <bed>          Drop volume to 42 ml (warning -> critical)\n"
                "  empty <bed>           Drop volume to 12 ml (critical)\n"
                "  refill <bed|all>      Refill bag to full volume\n"
                "  sensor <mode>         Switch sensor mode: gravimetric | dual | optical\n"
                "  demo                  Mixed clinical alerts across ICU-01..ICU-04\n"
                "  quit                  Exit simulator"
            )
        elif cmd == "status":
            sim.print_status()
        elif cmd == "sensor":
            sim.set_sensor_mode(arg)
        elif cmd == "demo":
            sim.apply_scenario("demo")
        elif cmd in ("normal", "occlude", "occlusion", "overdose", "underdose", "lowbag", "empty", "refill", "paused"):
            normalized = "occlusion" if cmd == "occlude" else cmd
            sim.set_mode(arg, normalized)
        else:
            print(f"Unknown command '{cmd}'. Type 'help' for available commands.")


def main() -> int:
    _load_local_env(Path(__file__).resolve().parent / ".env")

    default_url = os.getenv("FLOWSIGHT_API_URL", "http://127.0.0.1:8000")
    default_interval = float(os.getenv("FLOWSIGHT_SIM_INTERVAL", "2.0"))
    default_sensor = os.getenv("FLOWSIGHT_SIM_SENSOR_MODE", "gravimetric")

    parser = argparse.ArgumentParser(description="FlowSight ESP32 IV Drip Telemetry Simulator")
    parser.add_argument("--url", default=default_url, help="Backend API base URL")
    parser.add_argument(
        "--interval",
        type=float,
        default=default_interval,
        help="Telemetry interval in seconds (default from FLOWSIGHT_SIM_INTERVAL or 2.0)",
    )
    parser.add_argument(
        "--sensor-mode",
        choices=["gravimetric", "dual", "optical"],
        default=default_sensor if default_sensor in ("gravimetric", "dual", "optical") else "gravimetric",
        help="Simulated sensor hardware: gravimetric (HX711 default), dual (HX711+IR), or optical",
    )
    parser.add_argument(
        "--scenario",
        choices=["interactive", "normal", "occlusion", "overdose", "underdose", "lowbag", "demo"],
        default="interactive",
        help="Initial simulation scenario",
    )
    parser.add_argument("--bed", default="ICU-01", help="Target bed for single-bed scenarios")
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Run for N seconds then exit (0 = run indefinitely / interactive)",
    )
    args = parser.parse_args()

    sim = FlowSightSimulator(
        base_url=args.url,
        interval_sec=args.interval,
        sensor_mode=args.sensor_mode,
    )
    print(
        f"[Simulator] Connecting to FlowSight backend at {sim.base_url} "
        f"(interval={sim.interval_sec}s, sensor={sim.sensor_mode})"
    )
    sim.sync_from_backend()

    if args.scenario != "interactive":
        sim.apply_scenario(args.scenario, target_bed=args.bed)

    worker = threading.Thread(target=sim.run_loop, args=(args.duration,), daemon=True)
    worker.start()

    try:
        if args.scenario == "interactive" and args.duration == 0 and sys.stdin.isatty():
            interactive_shell(sim)
        else:
            while worker.is_alive():
                worker.join(timeout=0.5)
            sim.print_status()
    except KeyboardInterrupt:
        print("\n[Simulator] Shutting down...")
        sim.stop_event.set()
        worker.join(timeout=2.0)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
