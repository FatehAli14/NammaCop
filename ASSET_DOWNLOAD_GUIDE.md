# Asset Download & Drop-In Guide (`godot_game/assets/`)

**Namma Cop: Bengaluru Streets** ships with a hybrid [`asset_loader.gd`](godot_game/scripts/asset_loader.gd) pipeline:
- Out of the box, it renders smooth-shaded procedural PBR humanoids, Indian vehicles, wet monsoon asphalt, and overcast Bengaluru lighting.
- Whenever you drop matching `.glb` / `.gltf` models into `godot_game/assets/models/` or `.png` / `.hdr` textures into `godot_game/assets/textures/`, **`asset_loader.gd` detects and loads them automatically** with zero code changes!

---

## Directory Layout

```text
godot_game/
└── assets/
    ├── models/
    │   ├── cop.glb
    │   ├── civilian_player.glb
    │   ├── npc_driver.glb
    │   ├── npc_pedestrian.glb
    │   ├── auto_rickshaw.glb
    │   ├── scooter.glb
    │   ├── sedan.glb
    │   ├── bmtc_bus.glb
    │   └── ambulance.glb
    └── textures/
        ├── wet_asphalt_albedo.png
        ├── wet_asphalt_normal.png
        ├── wet_asphalt_roughness.png
        └── overcast_bengaluru.hdr
```

*(Both `.glb` and `.gltf` extensions are supported for every model slot; `.glb` is recommended because textures are packed cleanly inside a single binary file.)*

---

## 1. Rigged Characters (`godot_game/assets/models/`) — Mixamo

Download free rigged characters from **[Mixamo](https://www.mixamo.com/)** (or Rigged Humanoid `.glb` packs) and export via Blender into `godot_game/assets/models/`:

| Required Filename | Role in Game | Suggested Mixamo / Character Style |
| :--- | :--- | :--- |
| **`cop.glb`** | **Constable Vikram** (Playable Traffic Police) | Police officer / uniformed guard with khaki or white/navy Bengaluru traffic cop recolor |
| **`civilian_player.glb`** | **Aarav** (Playable Civilian) | Casual Bengaluru techie / commuter (jacket or polo shirt, backpack) |
| **`npc_driver.glb`** | Commuter / Auto & Cab Driver NPCs | Everyday Indian commuter / collared shirt / driver outfit |
| **`npc_pedestrian.glb`** | Ambient Silk Board Pedestrians (15–20 NPCs) | Casual street clothes |

### Mixamo → Godot 4 Export Checklist (Blender)
1. Download FBX (`With Skin`, `T-Pose` or `Idle`) from Mixamo.
2. Import into Blender (`File -> Import -> FBX`).
3. Ensure character height is ~`1.75m`, feet resting at `Z = 0` (`Y = 0` in Godot), facing **`-Y` in Blender** (so it faces **`-Z` forward** when imported into Godot 4).
4. Keep the `Armature` / `Skeleton3D` intact so Godot 4's `PhysicalBoneSimulator3D` ragdoll controller (`ragdoll_controller.gd`) can activate realistic skeletal ragdoll physics when Anger hits `100%`.
5. Export via `File -> Export -> glTF 2.0 (.glb)` with `+Y Up` enabled and `Materials: Export` enabled.

---

## 2. Indian Vehicles (`godot_game/assets/models/`) — Sketchfab

Search **[Sketchfab](https://sketchfab.com/)** (filter by **Downloadable** + **CC-BY / Free** + **glTF**) for realistic Bengaluru street vehicles and place them in `godot_game/assets/models/`:

| Required Filename | Vehicle Type | Search Terms on Sketchfab | Target Dimensions (Approx.) |
| :--- | :--- | :--- | :--- |
| **`auto_rickshaw.glb`** | Bengaluru Auto-Rickshaw (Yellow/Green) | `auto rickshaw`, `tuk tuk`, `bajaj auto` | `~2.7m L x 1.35m W x 1.75m H` |
| **`scooter.glb`** | Delivery / Commuter Scooter | `scooter`, `honda activa`, `vespa`, `moped` | `~1.8m L x 0.70m W x 1.15m H` |
| **`sedan.glb`** | City Cab / Commuter Sedan | `compact sedan`, `taxi car`, `city car` | `~4.2m L x 1.80m W x 1.45m H` |
| **`bmtc_bus.glb`** | BMTC Vajra / City Bus | `city bus`, `volvo bus`, `transit bus` | `~9.2m L x 2.50m W x 3.00m H` |
| **`ambulance.glb`** | Golden Hour Emergency Ambulance | `ambulance`, `force traveller ambulance` | `~5.2m L x 2.05m W x 2.40m H` |

### Vehicle Orientation & Scale Tips
- Center the vehicle at `(0, 0, 0)` with the **bottom of the tires touching `Y = 0`**.
- Orient the front bumper toward **`-Z`** in Godot space (Blender `-Y` forward, `+Y` up on export).
- Keep triangle count reasonable (`10k–45k` tris per vehicle) so 15+ simultaneous vehicles stay locked at 60 FPS on the RTX 3050 6GB.

---

## 3. PBR Textures & HDRI Skybox (`godot_game/assets/textures/`) — PolyHaven

Download free **CC0** PBR surfaces and HDRIs from **[PolyHaven](https://polyhaven.com/)**:

| Required Filename | Source Asset Recommendation | Purpose in Forward+ Renderer |
| :--- | :--- | :--- |
| **`wet_asphalt_albedo.png`** | PolyHaven `Asphalt 02` / `Wet Asphalt` (2K PNG Diffuse/Albedo) | Road surface color across the 220m Silk Board district |
| **`wet_asphalt_normal.png`** | Same PolyHaven set (`nor_gl` OpenGL Normal Map, 2K PNG) | Crisp puddle micro-normals for Screen-Space Reflections (SSR) |
| **`wet_asphalt_roughness.png`** | Same PolyHaven set (`rough` Roughness Map, 2K PNG) | Wet vs. matte tire-track specular variation |
| **`overcast_bengaluru.hdr`** | PolyHaven `Overcast Soil` / `Cloudy Sky` / `Kloofendal Overcast` (2K `.hdr`) | Realistic monsoon skybox + ambient IBL reflections on vehicles & wet roads |

### Optional Custom Highway Signboard Textures
`asset_loader.gd` also checks `godot_game/assets/textures/` for `sign_<key>.png` before generating procedural green NHAI/BBMP highway boards.

---

## Verification After Dropping Assets
1. Open `godot_game/project.godot` in Godot 4.3+ once so Godot imports any newly added `.glb`, `.png`, and `.hdr` resources into `.godot/imported/`.
2. Run **`Launch_NammaCop.bat`** (or press **F5** in Godot 4).
3. All characters, vehicles, wet road puddles, and sky reflections will automatically use your dropped high-detail assets while preserving full AI dialogue, quests, ragdolls, and traffic behavior.
