# FlowSight — Smart IV Drip Monitoring & Prediction IoT System

> **Real-time hospital IV infusion monitoring, completion-time prediction, and automated clinical safety alerting for multi-bed wards.**

> [!NOTE]
> This document is a **public showcase overview**. The full source code, firmware, and internal clinical algorithms are maintained in a private repository.

---

## Project Overview

Intravenous (IV) therapy is one of the most frequent clinical procedures in hospital wards and ICUs, yet gravity-fed infusions still rely heavily on manual visual checks. Delayed detection of empty IV bags, silent tubing occlusions, or unintended flow-rate drift increases nursing workload and introduces avoidable patient safety risks.

**FlowSight** is an end-to-end IoT monitoring platform designed for nursing stations to continuously supervise multiple bedside IV infusions from a single live dashboard. It combines non-invasive bedside sensing, real-time telemetry streaming, predictive time-remaining estimation, and actionable visual/audio safety alerts.

---

## System Architecture

```mermaid
flowchart LR
    subgraph Bedside["Bedside IoT Unit (Per Patient Bed)"]
        S1["Gravimetric Load Cell (Primary)"]
        S2["Optical Drop Counter (Optional)"]
        MCU["ESP32 Microcontroller"]
        S1 --> MCU
        S2 -.-> MCU
    end

    subgraph DevSim["Hardware-Free Testing"]
        SIM["Multi-Bed Telemetry Simulator"]
    end

    subgraph Platform["FlowSight Clinical Backend"]
        API["Telemetry Ingestion & Ward API"]
        ENGINE["Prediction & Safety Alert Engine"]
        DB["Ward State & Audit Log Store"]
        WS["Real-Time WebSocket Hub"]
        API --> ENGINE
        ENGINE --> DB
        ENGINE --> WS
    end

    subgraph Station["Central Nurse Station"]
        UI["Live Multi-Bed Ward Dashboard"]
        CALC["Clinical Drip Calculator"]
        LOG["Alert History & Threshold Controls"]
    end

    MCU -->|"Wi-Fi Telemetry"| API
    SIM -.->|"Simulated Telemetry"| API
    WS -->|"Live Push Updates"| UI
    UI --- CALC
    UI --- LOG
```

---

## Key Capabilities

- **Centralized Multi-Bed Monitoring**: Real-time visibility across ward beds (`ICU-01`, `ICU-02`, etc.) displaying patient details, prescribed fluid, live flow rate, remaining bag volume, and infusion status (`Active`, `Paused`, `Idle`, `Alert`).
- **Modular Bedside Sensing**: Engineered with a gravimetric load cell as the primary non-invasive sensor, plus an optional optical drop counter for dual-sensor setups.
- **Predictive Time-Remaining (ETA)**: Continuously estimates when each IV bag will require replacement so nurses can plan rounds proactively instead of reacting to empty bags.
- **Automated Clinical Safety Alerts**:
  - **Occlusion Detection**: Flags silent tube blockages when fluid flow stops unexpectedly during an active infusion.
  - **Low & Critical Bag Warnings**: Escalating warnings as bag volume approaches empty.
  - **Flow Rate Deviation Alerts**: Identifies both rapid overdose conditions and slow underdose drift relative to the prescribed target.
- **Nurse-Centric Workflow Tools**:
  - One-click alert acknowledgment with optional synthesized audio chime.
  - Quick bed actions to pause, resume, configure prescriptions, or log a fresh bag replacement.
  - Built-in interactive clinical drip calculator supporting standard macro-drip and micro-drip tubing sets.
  - Timestamped alert audit history and ward-wide threshold configuration.
- **Hardware-Free End-to-End Simulation**: Includes a multi-bed virtual device simulator capable of reproducing normal infusions, sudden occlusions, flow surges, and low-bag events locally without physical hardware.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Bedside Hardware / Firmware** | ESP32 (C++ / Arduino & PlatformIO), HX711 Load Cell (Primary), IR Optical Sensor (Optional) |
| **Backend & Real-Time Streaming** | Python, FastAPI, SQLite, SQLAlchemy, WebSockets |
| **Nurse Station Web App** | React, Vite, Tailwind CSS, Web Audio API |
| **Testing & Simulation** | Python Multi-Bed Hardware Simulator, Pytest Automated Verification |

---

## Demo & Visuals

### Live Ward Dashboard
![FlowSight Multi-Bed Ward Dashboard Placeholder](docs/assets/dashboard-preview.png)
*Placeholder: Add a screenshot of the multi-bed ICU dashboard showing active infusions, live flow trends, and ETA readouts.*

### Real-Time Safety Alert Banner & Audio Chime
![FlowSight Safety Alert Banner Placeholder](docs/assets/alerts-preview.png)
*Placeholder: Add a screenshot demonstrating live Occlusion, Overdose, and Low Bag alert banners with acknowledgment controls.*

### Interactive Clinical Drip Calculator
![FlowSight Drip Calculator Placeholder](docs/assets/calculator-preview.png)
*Placeholder: Add a screenshot of the built-in drip calculator tab with live drip animation.*

### End-to-End Demo Video
> **Video Walkthrough Placeholder**: `[Watch the FlowSight Demo Video](https://your-video-link-here)`  
> *Record a 60–90 second clip showing live telemetry updates, triggering an occlusion and low-bag alert via the simulator, acknowledging alerts, and refilling a bag.*

---

## Project Status

- Full-stack platform, real-time WebSocket dashboard, automated safety alerting, multi-bed hardware simulator, and ESP32 firmware completed and verified end-to-end.
- Hardware prototyping with physical ESP32 + HX711 load-cell stand planned for the next phase.

---

## Contact

Interested in collaborating, reviewing the architecture, or requesting a live demo? Reach out via GitHub or email.
