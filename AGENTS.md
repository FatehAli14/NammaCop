# AGENTS.md — Namma Cop: Bengaluru Streets (Godot 4 + OpenVINO Sidecar)

This file enforces the split-compute architecture, gameplay, asset-pipeline, and disjoint worker-ownership rules for **"Namma Cop: Bengaluru Streets"** (Intel AI PC Hackathon — Track 1: Intelligent Cities).

---

## 0. Target Hardware & Split-Compute Architecture

- **Target PC:** 12th Gen Intel Core i5-12450HX, 16 GB RAM, NVIDIA RTX 3050 6GB Laptop GPU, Windows 10/11.
- **Godot 4 Frontend (`godot_game/`):**
  - Uses Godot 4 **Forward+ PBR renderer** (`rendering/renderer/rendering_method="forward_plus"`) at `1920x1080` target resolution, 60 FPS, MSAA 4x (`msaa_3d=2`), Screen-Space Reflections (SSR) on wet monsoon asphalt, SSAO, Glow/Bloom, Volumetric Fog, and real-time `DirectionalLight3D` shadows.
  - Communicates asynchronously via `HTTPRequest` with `http://127.0.0.1:8765/respond` so rendering and physics remain locked at 60 FPS while NPC dialogue is generated.
- **Python Intel OpenVINO Backend (`ai_backend/`):**
  - **100% Offline** — **NEVER** import or call any cloud LLM or vision APIs (no OpenAI, Gemini, Anthropic, or remote endpoints) anywhere in runtime code.
  - Runs `openvino_genai.LLMPipeline` loading `./models/Qwen2.5-1.5B-Instruct-int4-ov` strictly on Intel silicon (`device="CPU"` targeting AVX2/VNNI on the i5-12450HX) inside a FastAPI + Uvicorn local server at `http://127.0.0.1:8765`.
  - Enforces strict JSON output: `{"dialogue": "...", "anger_delta": -15, "is_genuine_emergency": false, "latency_ms": 18}` (`anger_delta` clamped to `[-25, +35]`) with a rich deterministic offline persona fallback whenever local model weights are absent.

---

## 1. Asset-Ready Visuals & Silk Board / Indiranagar District

- Provide `godot_game/assets/models/` and `godot_game/assets/textures/` directories (and `.gitkeep` / procedural fallback textures) plus `asset_loader.gd`:
  - Loads realistic `.glb`/`.gltf` assets if dropped into `assets/models/`:
    - Characters (Mixamo-compatible `Skeleton3D` + `PhysicalBoneSimulator3D`): `cop.glb`, `civilian_player.glb`, `npc_driver.glb`, `npc_pedestrian.glb`.
    - Vehicles: `auto_rickshaw.glb`, `scooter.glb`, `sedan.glb`, `bmtc_bus.glb`, `ambulance.glb`.
    - PBR textures & skybox in `assets/textures/`: `wet_asphalt_albedo.png`, `wet_asphalt_normal.png`, `wet_asphalt_roughness.png`, `overcast_bengaluru.hdr`.
  - When any `.glb` or texture is absent, `asset_loader.gd` generates smooth-shaded PBR fallback meshes (subdivided capsule humanoids with joints/props, streamlined vehicle hulls with windshields, rotating wheels, emissive headlights/taillights) and procedural wet-asphalt/signboard textures so the game runs immediately out of the box and upgrades seamlessly when `.glb` files are added.
- Multi-block Bengaluru Silk Board / Indiranagar District (`world_builder.gd`):
  - 4-way intersection with flyover pillars & elevated deck, green Kannada/English overhead highway signboards, zebra crossings, footpaths, streetlamps, roadside **Chai / Darshini Stall**, **BMTC Bus Stop**, and interactive **Traffic Signal Control Box**.

---

## 2. Free-Roam Movement, GTA Character Switching, Living City & Quests

1. **Free-Roam Controller (`player_controller.gd`)**:
   - Smooth WASD movement, `Shift` sprint, `Space` jump, Mouse-look, `V` toggle between First-Person and GTA-style Over-the-Shoulder Third-Person camera, and `E` context interact.
2. **GTA-Style Character Switching (`character_switcher.gd`, `TAB`)**:
   - Smooth aerial sky-cam zoom-out, pan across the district, and swoop-in transition between two live characters in the same world:
     - **Constable Vikram (`cop`)**: Whistle (`F`), digital challan tablet (`Rs.500`), stop violators, de-escalate road rage, override the Signal Control Box, escort emergency vehicles.
     - **Aarav (`civilian`)**: Explore district, buy chai at Darshini Stall (restores stamina/calm), use **Public Eye Phone App (`P`)** to photograph/report violators, mediate roadside fights, or be questioned by traffic cops if jaywalking.
3. **Living City & Ragdoll Physics (`civilian_manager.gd`, `ragdoll_controller.gd`)**:
   - 15–20 ambient AI civilians walking footpaths, waiting at the BMTC bus stop, and crossing zebra crossings on pedestrian green.
   - Crowd reactions: when an argument exceeds `80%` anger, nearby civilians stop, face the argument, hold up phones, and scatter in panic if a brawl (`100%`) erupts.
   - Ragdoll physics: `PhysicalBoneSimulator3D` on rigged `.glb` skeletons or articulated `RigidBody3D` limb ragdolls with `ConeTwistJoint3D`/`PinJoint3D` on fallback rigs when Anger hits `100%` or on vehicle collision.
4. **3 Interconnected Quests & Waypoints (`quest_manager.gd`)**:
   - `[Cop Quest] Silk Board Rush`: Pull over and peacefully de-escalate 2 traffic violators (Red-Light Auto Driver & No-Helmet Delivery Rider) without Anger hitting `100%`.
   - `[Cop Quest] Golden Hour Escort`: Stuck ambulance approaches the junction; sprint to Signal Control Box for green corridor and calm a blocking driver before timer expires.
   - `[Civilian Quest] Public Eye & Good Samaritan`: Switch to Aarav (`TAB`), photograph a wrong-side rider with Phone Camera (`P`), grab chai at the Darshini stall, and de-escalate a commuter argument before violence.

---

## 3. Disjoint Worker Assignments

| Worker | Owned Files | Responsibilities |
| :--- | :--- | :--- |
| `@backend` | `ai_backend/ai_server.py`, `ai_backend/setup_model.py`, `ai_backend/requirements.txt` | FastAPI local server on `127.0.0.1:8765` (`/respond`, `/health`), `openvino_genai.LLMPipeline` (`device="CPU"`), `Qwen2.5-1.5B-Instruct-int4-ov` HF downloader, strict JSON + offline persona fallback (Cop & Civilian roles). |
| `@world` | `godot_game/project.godot`, `godot_game/scripts/asset_loader.gd`, `godot_game/scripts/world_builder.gd`, `godot_game/scripts/traffic_manager.gd`, `godot_game/scripts/civilian_manager.gd` | Godot 4 Forward+ project config, `.glb`/texture asset loader + smooth PBR fallbacks, Silk Board / Indiranagar district, SSR/SSAO/Bloom/Volumetric Fog, traffic + violator + ambulance AI, and 15–20 reacting pedestrians. |
| `@gameplay` | `godot_game/scripts/player_controller.gd`, `godot_game/scripts/character_switcher.gd`, `godot_game/scripts/quest_manager.gd`, `godot_game/scripts/ragdoll_controller.gd`, `godot_game/scripts/main.gd`, `godot_game/scenes/main.tscn` | Free-roam 1st/3rd person movement, GTA sky-cam `TAB` switcher, 3 quests + 3D waypoints, Chai stall / Signal Box / Public Eye phone app / Whistle (`F`), and `PhysicalBoneSimulator3D` / rigid-body ragdoll controller. |
| `@ui` | `godot_game/scripts/hud_controller.gd`, `Launch_NammaCop.bat`, `README.md`, `ASSET_DOWNLOAD_GUIDE.md` | Glassmorphic GTA HUD (Top-Left quest tracker, Top-Right Intel telemetry + character badge, Bottom-Left circular minimap, Bottom-Center dialogue box + Anger Meter + tone buttons + custom input + contextual actions), Windows launcher starting sidecar + Godot, and guides. |
| `@verifier` | *(Verification only)* | Install Python backend dependencies (`fastapi`, `uvicorn`, `openvino`, `openvino-genai`, `huggingface_hub`), start `ai_server.py`, test `POST http://127.0.0.1:8765/respond`, and validate all GDScript files (and Godot headless check if Godot 4 binary is installed). |
