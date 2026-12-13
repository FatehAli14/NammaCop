# 🚔 Namma Cop: Bengaluru Streets

**Game for Good 2026 – CMRIT × Intel**  
**Track 1:** Gaming for Social Impact (`PS01: Rebuild India – Intelligent Cities`)

A GTA-inspired, 3D open-district Bengaluru traffic and civic-empathy game powered by **100% offline Intel® OpenVINO™ GenAI**. Switch freely between a traffic constable and an everyday commuter to de-escalate road rage, clear emergency corridors, and navigate real-world civic dilemmas without letting confrontations spill into street violence.

---

## 🎯 Social Impact
Bengaluru's traffic crisis isn't just about signals—it's about human stress and road rage at busy junctions. *Namma Cop: Bengaluru Streets* turns conflict de-escalation, road-safety awareness, and two-way civic empathy into an interactive 3D experience while demonstrating how **privacy-first, on-device Intel AI** can power real-time behavioral simulations with zero cloud dependency.

## ✨ Key Features
- **Free-Roam Bengaluru District:** Explore a Silk Board–inspired 3D intersection with wet-monsoon PBR lighting, Screen-Space Reflections (SSR), ambient traffic, pedestrians, and interactive props (Chai stall, BMTC bus stop, Signal Control Box).
- **GTA-Style Character Switching (`TAB`):** Smooth aerial camera transition between:
  - **Constable Vikram (Traffic Police):** Spot violators, blow the whistle (`F`), de-escalate arguments, issue digital challans, or trigger green corridors for ambulances.
  - **Aarav (Civilian):** Explore the streets, report violations with the **Public Eye Camera (`P`)**, grab chai, and mediate roadside disputes as a Good Samaritan.
- **100% Offline AI Conversations:** Dynamic commuter personas, excuses, and anger-meter mechanics driven locally by **`OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov`** via `openvino-genai` on Intel hardware—zero internet or cloud APIs required.
- **Quests & Ragdoll Escalation:** Complete 3 interconnected cop and civilian missions; push an argument to 100% anger and watch nearby crowds react as the encounter erupts into physics-driven ragdoll chaos.
- **Live Intel Telemetry HUD:** Displays real-time local inference latency, target device, and offline status directly on screen.

---

## 🛠️ Tech Stack & Split-Compute Architecture
- **3D Engine:** Godot 4 (Forward+ PBR renderer, SSR, Volumetric Fog, PhysicalBone3D ragdolls)
- **Local AI Sidecar:** Python, FastAPI, Uvicorn, `openvino-genai` (`LLMPipeline` running locally on Intel CPU/iGPU/NPU at `http://127.0.0.1:8765`)
- **Quantized Model:** `OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov` (with automatic offline rule-based fallback if weights are not downloaded)
- **Tested Hardware:** 12th Gen Intel® Core™ i5-12450HX, 16 GB RAM, NVIDIA GeForce RTX 3050 6GB (Windows 10/11)

---

## 📂 Project Structure
```text
├── ai_backend/
│   ├── ai_server.py          # Local FastAPI + OpenVINO GenAI server (port 8765)
│   ├── setup_model.py        # Downloads OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov
│   └── requirements.txt      # Python backend dependencies
├── godot_game/
│   ├── project.godot         # Godot 4 project entry point
│   ├── scenes/main.tscn      # Main Bengaluru junction scene
│   ├── scripts/              # World, traffic, civilians, quests, ragdoll, HUD
│   └── assets/models/        # Drop-in folder for realistic .glb/.fbx assets
├── Launch_NammaCop.bat       # One-click Windows launcher
└── README.md
