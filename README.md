# 🚔 Namma Cop: Bengaluru Streets

**Game for Good 2026 – CMRIT × Intel** | **Track 1: Gaming for Social Impact (PS01: Rebuild India – Intelligent Cities)**

A 3D open-district Bengaluru traffic & civic-empathy game powered by **100% offline Intel® OpenVINO™ GenAI**. Play as both a traffic constable and an everyday commuter to de-escalate road rage, manage junction chaos, and navigate real-world civic dilemmas without triggering street violence.

---

## 🎯 Social Impact
Bengaluru's traffic crisis isn't just about signals—it's about human stress and road rage at busy junctions. *Namma Cop* turns conflict de-escalation, road-safety awareness, and two-way civic empathy into an interactive 3D experience while demonstrating how **privacy-first, on-device AI** can power real-time behavioral simulations with zero cloud dependency.

## ✨ Key Features
* **Free-Roam Bengaluru District:** Explore a realistic 3D Silk Board–inspired intersection with wet-monsoon lighting, ambient traffic, pedestrians, and interactive props (Chai stall, Signal Control Box, BMTC bus stop).
* **GTA-Style Character Switching (`TAB`):** Seamlessly switch between **Constable Vikram** (stop violators, issue challans, clear ambulance corridors) and **Aarav** (civilian explorer, Public Eye violation reporter, Good Samaritan mediator).
* **100% Offline AI Conversations:** Dynamic, unscripted commuter arguments and anger-meter mechanics driven locally by **`OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov`** via `openvino-genai` on Intel hardware—zero internet required.
* **Quests & Ragdoll Escalation:** Complete interconnected cop and civilian quests; let a commuter's anger hit 100% and watch the confrontation spill into a physics-driven street scuffle.

---

## 🛠️ Tech Stack
* **3D Engine:** Godot 4 (Forward+ PBR, SSR, Volumetric Fog, Bullet/PhysicalBone Ragdolls)
* **On-Device AI Backend:** Python, FastAPI, `openvino-genai` (`LLMPipeline` on Intel CPU/iGPU/NPU)
* **Local LLM:** `OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov` (INT4 quantized)

---

## 🚀 Quick Start (Windows / Intel PC)

### 1. Install AI Backend Dependencies
```bash
cd ai_backend
pip install fastapi uvicorn openvino-genai huggingface_hub
