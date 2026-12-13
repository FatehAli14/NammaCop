# Namma Cop: Bengaluru Streets (Godot 4 + OpenVINO Sidecar)

**Intel AI PC Hackathon — Track 1: Intelligent Cities**

An open-district 3D Bengaluru traffic policing and civic mediation simulation set at a rain-slicked **Silk Board / Indiranagar** intersection. Patrol the multi-block junction as **Constable Vikram**, switch dynamically GTA-style (`TAB`) to civilian **Aarav**, photograph violators with the **Public Eye Phone App (`P`)**, and de-escalate heated roadside arguments using **100% offline Intel OpenVINO GenAI** while **Godot 4 Forward+ PBR** renders wet monsoon reflections, volumetric fog, and articulated ragdoll physics at 60 FPS.

---

## Split-Compute Architecture (RTX 3050 6GB + Intel Core i5-12450HX)

Designed to keep both processors on an Intel + NVIDIA AI PC working in parallel without frame drops:

| Compute Plane | Hardware Target | Stack & Responsibilities |
| :--- | :--- | :--- |
| **3D Graphics & Physics** | **NVIDIA RTX 3050 6GB Laptop GPU** | **Godot 4.3+ Forward+ PBR** (`1920x1080`, 4x MSAA, Screen-Space Reflections on wet asphalt, SSAO, ACES Filmic Tonemap, Glow/Bloom, Volumetric Fog, soft directional shadows, articulated ragdoll physics, and non-blocking `HTTPRequest` HUD). |
| **Local GenAI Sidecar** | **12th Gen Intel Core i5-12450HX (CPU)** | **100% Offline FastAPI + Uvicorn (`127.0.0.1:8765`)** running `openvino_genai.LLMPipeline(..., device="CPU")` with `Qwen2.5-1.5B-Instruct-int4-ov` (AVX2/VNNI). Zero cloud LLM or vision APIs anywhere at runtime. |

### Sidecar API Endpoints (`http://127.0.0.1:8765`)
- `GET /health` — Reports OpenVINO CPU status, active backend label, and resolved model path.
- `POST /opening` — Generates an authentic Bengaluru English / Tanglish opening line for `cop` or `civilian` encounters.
- `POST /respond` — Evaluates player dialogue and returns strict JSON:
  ```json
  {"dialogue": "...", "anger_delta": -15, "is_genuine_emergency": false, "latency_ms": 18}
  ```
  *(Clamps `anger_delta` to `[-25, +35]` and falls back deterministically to a rich offline Bengaluru persona engine if local OpenVINO IR weights are not downloaded yet.)*

---

## Setup Instructions (Windows 10/11)

### 1. Install Python Sidecar Dependencies
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r ai_backend\requirements.txt
```

### 2. Download Pre-Quantized INT4 OpenVINO Weights
Download `OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov` locally via `huggingface_hub.snapshot_download`:
```bat
python ai_backend\setup_model.py
```
*(Optional: run `python ai_backend\setup_model.py --dry-run` first to inspect the target directory. If weights are absent, the sidecar automatically uses its 100% offline deterministic Bengaluru persona engine.)*

### 3. Install Godot 4.3+ (Standard, Forward+)
1. Download **Godot 4.3+** (Standard build, not .NET needed) from [godotengine.org](https://godotengine.org/).
2. Either add `godot4` / `godot` to your Windows `PATH`, set `GODOT4_EXE=C:\Path\To\Godot_v4.3-stable_win64.exe`, or import `godot_game\project.godot` directly in the Godot 4 Project Manager.

### 4. Launch the Game
Double-click **`Launch_NammaCop.bat`** in the project root. It will:
1. Activate `.venv` (if present).
2. Launch `ai_backend\ai_server.py` on `http://127.0.0.1:8765` in a dedicated sidecar console window.
3. Poll `/health` until the OpenVINO sidecar responds.
4. Launch `godot_game\` automatically (or print quick editor launch instructions if Godot 4 is not on `PATH`).

To launch manually in two terminals:
```bat
:: Terminal 1 (Intel OpenVINO CPU Sidecar)
.venv\Scripts\python.exe ai_backend\ai_server.py

:: Terminal 2 (Godot 4 Editor / CLI)
godot4 --path godot_game
```

---

## Controls

| Key / Input | Action |
| :--- | :--- |
| **`W` `A` `S` `D`** | Move on foot across Silk Board / Indiranagar |
| **`Shift`** | Sprint (consumes Stamina; buy chai at Darshini Stall to restore) |
| **`Space`** | Jump |
| **`Mouse`** | Free-look camera |
| **`V`** | Toggle First-Person / GTA Over-the-Shoulder Third-Person camera |
| **`TAB`** | GTA sky-cam character switch (`Vikram [COP]` ↔ `Aarav [CIVILIAN]`) |
| **`F`** | Blow Constable Whistle (Cop mode — pulls over nearby violators) |
| **`E`** | Context Interact (Talk, Signal Control Box, Chai Stall, Snap Photo) |
| **`P`** | Open **Public Eye - BTP** Smartphone Viewfinder (Civilian mode) |
| **`1` / `2` / `3`** | Quick dialogue tones (`Calm`, `Empathetic`, `Strict`) or click HUD buttons |
| **`ESC`** | Pause / Resume Menu |

---

## 3 Interconnected Quests

1. **`[Cop Quest] Silk Board Rush`**
   Patrol the 4-way Silk Board junction as Constable Vikram, spot red-light jumpers and no-helmet delivery riders, blow your whistle (`F`), and peacefully de-escalate 2 traffic violators without letting Anger hit `100%`.
2. **`[Cop Quest] Golden Hour Escort`**
   An emergency ambulance approaches the gridlocked junction. Sprint to the **Traffic Signal Control Box** (`E`) to activate a green corridor and calm the blocking driver before the countdown timer expires.
3. **`[Civilian Quest] Public Eye & Good Samaritan`**
   Switch to **Aarav (`TAB`)**, open the **Public Eye Phone Camera (`P`)** to snap and report a wrong-side rider, recharge stamina with hot filter chai at the **Darshini Stall (`E`)**, and mediate a roadside commuter argument before it erupts into a street brawl.

---

## Project Structure

```text
NammaCop/
├── Launch_NammaCop.bat               # One-click Windows launcher (OpenVINO sidecar + Godot 4)
├── README.md                         # Architecture, setup, controls, and quests
├── ASSET_DOWNLOAD_GUIDE.md           # Drop-in guide for Mixamo, Sketchfab & PolyHaven assets
├── ai_backend/
│   ├── ai_server.py                  # FastAPI + OpenVINO GenAI CPU sidecar (127.0.0.1:8765)
│   ├── setup_model.py                # Hugging Face INT4 OpenVINO IR downloader
│   └── requirements.txt              # fastapi, uvicorn, openvino, openvino-genai, pydantic
└── godot_game/
    ├── project.godot                 # Godot 4.3 Forward+ PBR config (1080p, MSAA 4x, SSR)
    ├── assets/
    │   ├── models/                   # Drop .glb/.gltf characters & vehicles here
    │   └── textures/                 # Drop PBR wet asphalt PNGs & .hdr skybox here
    ├── scenes/
    │   └── main.tscn                 # Main district scene
    └── scripts/
        ├── asset_loader.gd           # .glb/texture loader + smooth procedural PBR fallbacks
        ├── world_builder.gd          # Silk Board / Indiranagar district, flyover & signals
        ├── traffic_manager.gd        # Vehicles, violators & Golden Hour ambulance
        ├── civilian_manager.gd       # 15-20 living pedestrians with crowd reaction AI
        ├── player_controller.gd      # 1st/3rd-person free-roam movement & camera
        ├── character_switcher.gd     # GTA-style sky-cam TAB switcher (Vikram <-> Aarav)
        ├── quest_manager.gd          # 3 interconnected quests & 3D waypoints
        ├── ragdoll_controller.gd     # PhysicalBoneSimulator3D / rigid-body ragdoll physics
        ├── hud_controller.gd         # Glassmorphic GTA HUD, circular minimap & Public Eye UI
        └── main.gd                   # Async HTTP sidecar bridge & gameplay loop
```

---

## Upgrading Visuals with Custom 3D Assets

The game runs immediately out of the box using smooth procedural PBR rigs, vehicles, and wet-asphalt shaders. To drop in realistic **Mixamo** characters, **Sketchfab** Indian vehicles, and **PolyHaven** PBR textures with zero code edits, see [`ASSET_DOWNLOAD_GUIDE.md`](ASSET_DOWNLOAD_GUIDE.md).
