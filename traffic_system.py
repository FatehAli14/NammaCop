"""
traffic_system.py - 3D Silk Board / HSR Layout Intersection, Maxed-Out 1080p Lighting,
CommonFilters Bloom/HDR, Wet-Asphalt Shaders, 3D Rain & Traffic Simulation
for "Namma Cop: Junction Duty" (Ursina Engine / Panda3D).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ursina import (
    AmbientLight,
    DirectionalLight,
    Entity,
    Shader,
    Text,
    Vec2,
    Vec3,
    application,
    camera,
    color,
    destroy,
    scene,
    window,
)

from procedural_assets import ensure_all_assets, load_ursina_texture


# ---------------------------------------------------------------------------
# Wet-Asphalt GLSL Shader (Panda3D / GLSL #version 130 compatible)
# ---------------------------------------------------------------------------

WET_ASPHALT_VERTEX_SHADER = """
#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelMatrix;

in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec2 p3d_MultiTexCoord0;

out vec3 v_world_pos;
out vec3 v_world_normal;
out vec2 v_uv;

void main() {
    vec4 world_pos = p3d_ModelMatrix * p3d_Vertex;
    v_world_pos = world_pos.xyz;
    v_world_normal = normalize(mat3(p3d_ModelMatrix) * p3d_Normal);
    v_uv = p3d_MultiTexCoord0;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""

WET_ASPHALT_FRAGMENT_SHADER = """
#version 130
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform vec2 uv_scale;
uniform float use_tex;
uniform vec3 cam_pos;
uniform vec3 sun_dir;
uniform vec3 fog_color;
uniform float fog_density;
uniform float time_sec;

in vec3 v_world_pos;
in vec3 v_world_normal;
in vec2 v_uv;

out vec4 fragColor;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float value_noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

void main() {
    vec3 N = normalize(v_world_normal);
    vec3 V = normalize(cam_pos - v_world_pos);
    vec3 L = normalize(-sun_dir);

    // Sample procedural wet_asphalt.png texture (or fallback neutral tint)
    vec3 tex_sample = (use_tex > 0.5)
        ? texture(p3d_Texture0, v_uv * uv_scale).rgb
        : vec3(0.18, 0.20, 0.23);

    // Procedural asphalt micro-aggregate & monsoon puddle sheen mask
    float grain = value_noise(v_world_pos.xz * 3.8) * 0.5
                + value_noise(v_world_pos.xz * 14.0) * 0.25;
    float puddle_macro = value_noise(v_world_pos.xz * 0.14 + vec2(3.1, 7.4));
    float puddle_detail = value_noise(v_world_pos.xz * 0.45);
    float puddle = smoothstep(0.45, 0.68, puddle_macro * 0.78 + puddle_detail * 0.22);

    // Subtle rain ripple normal perturbation on puddles
    float ripple = sin(v_world_pos.x * 11.5 + time_sec * 3.4) * cos(v_world_pos.z * 11.5 - time_sec * 2.9);
    vec3 wet_normal = normalize(N + vec3(ripple * 0.014 * puddle, 0.0, -ripple * 0.014 * puddle));

    vec3 base_asphalt = tex_sample * p3d_ColorScale.rgb * (0.86 + 0.24 * grain);
    // Darker wet saturation in standing rainwater puddles
    base_asphalt = mix(base_asphalt, base_asphalt * 0.56, puddle * 0.78);

    // Diffuse overcast lighting
    float ndotl = max(dot(wet_normal, L), 0.0);
    vec3 diffuse = base_asphalt * (0.50 + 0.50 * ndotl);

    // Glossy wet-asphalt specular sheen (stronger in puddles + grazing Fresnel)
    vec3 H = normalize(L + V);
    float spec_power = mix(28.0, 128.0, puddle);
    float spec = pow(max(dot(wet_normal, H), 0.0), spec_power);
    float fresnel = pow(1.0 - max(dot(wet_normal, V), 0.0), 3.0);

    vec3 sky_reflection = vec3(0.50, 0.58, 0.66);
    vec3 specular_col = vec3(0.92, 0.96, 1.0) * spec * mix(0.24, 1.05, puddle);

    // Warm sodium streetlamp & signal reflections in wet junction puddles
    float dist_center = length(v_world_pos.xz);
    float lamp_glint = exp(-abs(dist_center - 16.0) * 0.11) * puddle * 0.16;
    vec3 warm_glint = vec3(1.0, 0.76, 0.40) * lamp_glint;

    vec3 lit_color = diffuse + specular_col + sky_reflection * fresnel * mix(0.14, 0.56, puddle) + warm_glint;

    // Exponential distance fog matching Ursina scene fog
    float cam_dist = length(cam_pos - v_world_pos);
    float fog_factor = 1.0 - exp(-cam_dist * fog_density);
    fog_factor = clamp(fog_factor, 0.0, 1.0);

    vec3 final_rgb = mix(lit_color, fog_color, fog_factor);
    fragColor = vec4(final_rgb, p3d_ColorScale.a);
}
"""


def _to_vec3(val) -> Vec3:
    """Safely convert a Vec3 or 3-element sequence into an Ursina Vec3."""
    if isinstance(val, Vec3):
        return Vec3(val.x, val.y, val.z)
    return Vec3(float(val[0]), float(val[1]), float(val[2]))


def create_wet_asphalt_shader() -> Optional[Shader]:
    """Compile and return the wet-asphalt GLSL shader, or None on unsupported GPUs."""
    try:
        return Shader(
            language=Shader.GLSL,
            vertex=WET_ASPHALT_VERTEX_SHADER,
            fragment=WET_ASPHALT_FRAGMENT_SHADER,
            default_input={
                "uv_scale": Vec2(4.0, 38.0),
                "use_tex": 0.0,
                "cam_pos": Vec3(-12.6, 2.0, -14.8),
                "sun_dir": Vec3(0.45, -0.82, 0.35),
                "fog_color": Vec3(120.0 / 255.0, 134.0 / 255.0, 148.0 / 255.0),
                "fog_density": 0.011,
                "time_sec": 0.0,
            },
        )
    except Exception:
        return None


wet_asphalt_shader: Optional[Shader] = None


# ---------------------------------------------------------------------------
# Persona & Violation Catalog (4 Core Bengaluru Commuter Archetypes)
# ---------------------------------------------------------------------------

ARCHETYPE_PERSONAS: Dict[str, str] = {
    "ramesh": "Ramesh (Auto Driver)",
    "karthik": "Karthik (IT Employee)",
    "imran": "Imran (Food Delivery Rider)",
    "ananya": "Dr. Ananya (Hospital Emergency)",
}

PERSONAS_BY_VEHICLE: Dict[str, List[str]] = {
    "auto": [
        "Ramesh (Auto Driver)",
        "Dr. Ananya (Hospital Emergency)",
    ],
    "bike": [
        "Imran (Food Delivery Rider)",
        "Karthik (IT Employee)",
    ],
    "car": [
        "Karthik (IT Employee)",
        "Dr. Ananya (Hospital Emergency)",
    ],
    "bus": [
        "Venkatesh (BMTC Driver)",
        "Suresh (BMTC Express Driver)",
    ],
}

VEHICLE_DISPLAY_NAMES: Dict[str, str] = {
    "auto": "Auto-rickshaw",
    "bike": "Two-wheeler",
    "car": "Car",
    "bus": "BMTC Bus",
}

SIGNAL_DURATIONS: List[Tuple[str, float]] = [
    ("NS_GREEN", 12.0),
    ("NS_AMBER", 3.0),
    ("EW_GREEN", 12.0),
    ("EW_AMBER", 3.0),
]


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

@dataclass
class TrafficVehicle:
    """Represents a simulated 3D vehicle on the Silk Board intersection."""

    entity: Entity
    vehicle_type: str
    axis: str  # 'NS' or 'EW'
    dir_vec: Vec3
    lane_coord: float  # X for NS vehicles, Z for EW vehicles
    base_speed: float
    current_speed: float
    half_len: float
    half_width: float
    headlights: List[Entity] = field(default_factory=list)
    taillights: List[Entity] = field(default_factory=list)
    hazard_lights: List[Entity] = field(default_factory=list)
    wheel_entities: List[Entity] = field(default_factory=list)
    wheel_radius: float = 0.32
    has_helmet: bool = True
    will_jump_red: bool = False
    is_wrong_side: bool = False
    is_violator: bool = False
    violation: str = ""
    persona: str = ""
    is_pulled_over: bool = False
    pullover_arrived: bool = False
    pullover_target: Vec3 = field(default_factory=lambda: Vec3(-8.2, 0.0, -14.8))
    released: bool = False
    braking: bool = False


# ---------------------------------------------------------------------------
# Animated 3D Monsoon Rain Particle System
# ---------------------------------------------------------------------------

class RainSystem:
    """Lightweight 3D raindrop streak volume (~220 quads) tracking the player."""

    def __init__(self, rain_texture: Any = None, count: int = 220, origin: Vec3 = Vec3(-12.6, 0.0, -14.8)) -> None:
        self.count = count
        self.origin = _to_vec3(origin)
        self.drops: List[Tuple[Entity, float, float, float]] = []

        use_tex = rain_texture is not None
        for _ in range(count):
            dx = random.uniform(-25.0, 25.0)
            dz = random.uniform(-25.0, 25.0)
            # Keep immediate camera center slightly clear so drops don't clip the near plane
            if abs(dx) < 1.4 and abs(dz) < 1.4:
                dx += 2.2 if dx >= 0 else -2.2
            dy = random.uniform(0.2, 20.0)

            alpha = random.randint(95, 165)
            streak = Entity(
                model="quad",
                texture=rain_texture if use_tex else None,
                color=color.rgba32(205, 228, 252, alpha) if use_tex else color.rgba32(190, 215, 240, 88),
                unlit=True,
                billboard=True,
                scale=(0.045 if use_tex else 0.022, random.uniform(0.68, 1.08), 1.0),
                position=Vec3(self.origin.x + dx, dy, self.origin.z + dz),
            )
            vx = random.uniform(-2.4, -1.6)
            vy = -random.uniform(19.5, 26.5)
            vz = random.uniform(-1.6, -1.0)
            self.drops.append((streak, vx, vy, vz))

    def update(self, dt: float, player_pos: Vec3) -> None:
        dt = min(max(dt, 0.0), 0.08)
        p = _to_vec3(player_pos)
        for streak, vx, vy, vz in self.drops:
            if streak.is_empty():
                continue
            pos = streak.position
            nx = pos.x + vx * dt
            ny = pos.y + vy * dt
            nz = pos.z + vz * dt

            if ny < 0.05 or abs(nx - p.x) > 26.0 or abs(nz - p.z) > 26.0:
                dx = random.uniform(-24.5, 24.5)
                dz = random.uniform(-24.5, 24.5)
                if abs(dx) < 1.4 and abs(dz) < 1.4:
                    dx += 2.2 if dx >= 0 else -2.2
                nx = p.x + dx
                nz = p.z + dz
                ny = random.uniform(15.5, 21.5)

            streak.position = Vec3(nx, ny, nz)

    def destroy(self) -> None:
        for streak, _, _, _ in self.drops:
            if not streak.is_empty():
                destroy(streak)
        self.drops.clear()


# ---------------------------------------------------------------------------
# Traffic Signal Pole & Cycle Controller
# ---------------------------------------------------------------------------

class SignalPole:
    """Corner traffic pole with dual signal heads (facing NS and EW traffic)."""

    def __init__(self, position: Vec3) -> None:
        self.root = Entity(position=position)
        # Main vertical galvanized pole
        Entity(
            parent=self.root,
            model="cube",
            color=color.rgb32(48, 52, 58),
            scale=(0.24, 5.4, 0.24),
            position=(0, 2.7, 0),
        )
        # Yellow-black base collar
        Entity(
            parent=self.root,
            model="cube",
            color=color.rgb32(235, 190, 20),
            scale=(0.34, 0.7, 0.34),
            position=(0, 0.35, 0),
        )

        # Dual signal heads so bulbs are clearly visible from the constable post & lanes
        self.ns_bulbs = self._build_head(offset=Vec3(0, 4.7, 0), rot_y=0)
        self.ns_bulbs_back = self._build_head(offset=Vec3(0, 4.7, 0), rot_y=180)
        self.ew_bulbs = self._build_head(offset=Vec3(0, 4.1, 0), rot_y=90)
        self.ew_bulbs_back = self._build_head(offset=Vec3(0, 4.1, 0), rot_y=-90)

    def _build_head(self, offset: Vec3, rot_y: float) -> Dict[str, Entity]:
        head = Entity(parent=self.root, position=offset, rotation_y=rot_y)
        # Signal box housing
        Entity(
            parent=head,
            model="cube",
            color=color.rgb32(24, 26, 30),
            scale=(0.56, 1.38, 0.42),
        )
        bulbs: Dict[str, Entity] = {}
        specs = [
            ("RED", 0.40, color.rgb32(70, 12, 12)),
            ("AMBER", 0.00, color.rgb32(70, 50, 10)),
            ("GREEN", -0.40, color.rgb32(10, 65, 25)),
        ]
        for state_name, y_off, dim_col in specs:
            # Hood visor above each bulb
            Entity(
                parent=head,
                model="cube",
                color=color.rgb32(18, 18, 22),
                scale=(0.36, 0.06, 0.24),
                position=(0, y_off + 0.17, -0.26),
            )
            bulb = Entity(
                parent=head,
                model="sphere",
                color=dim_col,
                unlit=True,
                scale=(0.27, 0.27, 0.16),
                position=(0, y_off, -0.21),
            )
            bulbs[state_name] = bulb
        return bulbs

    def set_states(self, ns_state: str, ew_state: str) -> None:
        """Update emissive bulb colors for both NS and EW signal heads."""
        active_colors = {
            "RED": color.rgb32(255, 42, 42),
            "AMBER": color.rgb32(255, 200, 22),
            "GREEN": color.rgb32(38, 255, 98),
        }
        dim_colors = {
            "RED": color.rgb32(52, 10, 10),
            "AMBER": color.rgb32(54, 40, 8),
            "GREEN": color.rgb32(8, 48, 18),
        }
        for bulb_set, active in (
            (self.ns_bulbs, ns_state),
            (self.ns_bulbs_back, ns_state),
            (self.ew_bulbs, ew_state),
            (self.ew_bulbs_back, ew_state),
        ):
            for key, bulb in bulb_set.items():
                if not bulb.is_empty():
                    bulb.color = active_colors[key] if key == active else dim_colors[key]


# ---------------------------------------------------------------------------
# Procedural 3D Bengaluru Vehicle Builders (with Rotating Wheel Entities)
# ---------------------------------------------------------------------------

def _build_wheel(parent: Entity, pos: Vec3, radius: float = 0.34, width: float = 0.22) -> Entity:
    wheel = Entity(
        parent=parent,
        model="sphere",
        color=color.rgb32(22, 24, 28),
        scale=(width, radius * 2.0, radius * 2.0),
        position=pos,
    )
    # Round metallic alloy rim + contrasting spoke cross spinning cleanly inside the tire
    Entity(
        parent=wheel,
        model="sphere",
        color=color.rgb32(168, 176, 184),
        scale=(1.04, 0.52, 0.52),
    )
    Entity(
        parent=wheel,
        model="cube",
        color=color.rgb32(36, 40, 46),
        scale=(1.08, 0.48, 0.11),
    )
    Entity(
        parent=wheel,
        model="cube",
        color=color.rgb32(36, 40, 46),
        scale=(1.08, 0.11, 0.48),
    )
    return wheel


def build_auto_rickshaw(
    parent_pos: Vec3,
) -> Tuple[Entity, List[Entity], List[Entity], List[Entity], List[Entity], float]:
    """Build a detailed yellow-and-green Bengaluru auto-rickshaw facing +Z."""
    root = Entity(position=parent_pos)
    green = color.rgb32(20, 128, 52)
    yellow = color.rgb32(248, 198, 18)
    black = color.rgb32(25, 27, 30)

    # Lower green chassis & rear body
    Entity(parent=root, model="cube", color=green, scale=(1.32, 0.62, 2.35), position=(0, 0.52, -0.05))
    # Front tapered cowl
    Entity(parent=root, model="cube", color=green, scale=(0.94, 0.66, 0.72), position=(0, 0.56, 1.05))
    # Front mudguard
    Entity(parent=root, model="cube", color=yellow, scale=(0.34, 0.14, 0.55), position=(0, 0.42, 1.24))

    # Yellow canopy roof & rear canvas back
    Entity(parent=root, model="cube", color=yellow, scale=(1.36, 0.16, 2.18), position=(0, 1.68, -0.10))
    Entity(parent=root, model="cube", color=yellow, scale=(1.32, 0.85, 0.18), position=(0, 1.22, -1.14))
    # Rear side canvas panels
    Entity(parent=root, model="cube", color=yellow, scale=(0.10, 0.85, 0.75), position=(-0.62, 1.22, -0.82))
    Entity(parent=root, model="cube", color=yellow, scale=(0.10, 0.85, 0.75), position=(0.62, 1.22, -0.82))

    # Windshield frame & glass
    Entity(parent=root, model="cube", color=black, scale=(1.06, 0.76, 0.08), position=(0, 1.24, 0.94), rotation_x=-14)
    Entity(parent=root, model="cube", color=color.rgba32(140, 175, 200, 190), scale=(0.88, 0.56, 0.10), position=(0, 1.24, 0.94), rotation_x=-14)
    # Canopy pillars
    for sx in (-0.60, 0.60):
        Entity(parent=root, model="cube", color=black, scale=(0.07, 0.82, 0.07), position=(sx, 1.25, 0.15))

    # 3 Wheels (1 front center, 2 rear)
    w_radius = 0.25
    wheels = [
        _build_wheel(root, Vec3(0, w_radius, 1.18), radius=w_radius, width=0.18),
        _build_wheel(root, Vec3(-0.62, w_radius, -0.82), radius=w_radius, width=0.18),
        _build_wheel(root, Vec3(0.62, w_radius, -0.82), radius=w_radius, width=0.18),
    ]

    # Headlights & Taillights
    hl = Entity(parent=root, model="sphere", color=color.rgb32(255, 245, 195), unlit=True, scale=(0.24, 0.20, 0.12), position=(0, 0.62, 1.42))
    tl_l = Entity(parent=root, model="cube", color=color.rgb32(220, 24, 24), unlit=True, scale=(0.18, 0.12, 0.06), position=(-0.48, 0.54, -1.24))
    tl_r = Entity(parent=root, model="cube", color=color.rgb32(220, 24, 24), unlit=True, scale=(0.18, 0.12, 0.06), position=(0.48, 0.54, -1.24))
    hz_l = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.12, 0.10, 0.06), position=(-0.56, 0.72, 1.05))
    hz_r = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.12, 0.10, 0.06), position=(0.56, 0.72, 1.05))

    return root, [hl], [tl_l, tl_r], [hz_l, hz_r], wheels, w_radius


def build_two_wheeler(
    parent_pos: Vec3,
    has_helmet: bool,
    is_delivery: bool = False,
) -> Tuple[Entity, List[Entity], List[Entity], List[Entity], List[Entity], float]:
    """Build a motorcycle/scooter with rider (helmeted or bare head) facing +Z."""
    root = Entity(position=parent_pos)
    bike_color = random.choice([
        color.rgb32(185, 34, 34),
        color.rgb32(34, 68, 145),
        color.rgb32(42, 46, 52),
        color.rgb32(195, 198, 204),
    ])

    # 2 Wheels
    w_radius = 0.29
    wheels = [
        _build_wheel(root, Vec3(0, w_radius, 0.70), radius=w_radius, width=0.14),
        _build_wheel(root, Vec3(0, w_radius, -0.70), radius=w_radius, width=0.14),
    ]

    # Frame, fuel tank, seat & front fork
    Entity(parent=root, model="cube", color=bike_color, scale=(0.34, 0.36, 1.24), position=(0, 0.56, 0))
    Entity(parent=root, model="cube", color=color.rgb32(28, 30, 34), scale=(0.32, 0.14, 0.72), position=(0, 0.78, -0.22))
    Entity(parent=root, model="cube", color=color.rgb32(50, 54, 60), scale=(0.14, 0.64, 0.14), position=(0, 0.68, 0.62), rotation_x=-18)
    # Handlebars
    Entity(parent=root, model="cube", color=color.rgb32(32, 34, 38), scale=(0.74, 0.06, 0.08), position=(0, 0.98, 0.54))

    # Rider body
    jacket_col = color.rgb32(235, 112, 24) if is_delivery else random.choice([
        color.rgb32(45, 78, 128),
        color.rgb32(55, 58, 66),
        color.rgb32(138, 48, 48),
        color.rgb32(44, 108, 78),
    ])
    for sx in (-0.18, 0.18):
        Entity(parent=root, model="cube", color=color.rgb32(34, 40, 56), scale=(0.14, 0.46, 0.16), position=(sx, 0.58, -0.05), rotation_x=18)
    Entity(parent=root, model="cube", color=jacket_col, scale=(0.42, 0.56, 0.26), position=(0, 1.06, -0.10), rotation_x=12)
    for sx in (-0.22, 0.22):
        Entity(parent=root, model="cube", color=jacket_col, scale=(0.11, 0.12, 0.48), position=(sx, 1.10, 0.20), rotation_x=22)

    # Delivery backpack if delivery rider
    if is_delivery:
        Entity(parent=root, model="cube", color=color.rgb32(228, 62, 32), scale=(0.42, 0.46, 0.36), position=(0, 1.14, -0.42))

    # Head: Helmet vs Bare Head
    if has_helmet:
        helmet_col = random.choice([color.rgb32(26, 28, 34), color.rgb32(215, 218, 224), color.rgb32(185, 32, 32)])
        Entity(parent=root, model="sphere", color=helmet_col, scale=(0.31, 0.31, 0.33), position=(0, 1.46, 0.02))
        Entity(parent=root, model="cube", color=color.rgb32(22, 26, 36), scale=(0.24, 0.12, 0.08), position=(0, 1.46, 0.17))
    else:
        Entity(parent=root, model="sphere", color=color.rgb32(198, 146, 108), scale=(0.25, 0.27, 0.26), position=(0, 1.45, 0.02))
        Entity(parent=root, model="sphere", color=color.rgb32(22, 18, 16), scale=(0.26, 0.16, 0.27), position=(0, 1.51, 0.00))

    # Headlight & Taillight
    hl = Entity(parent=root, model="sphere", color=color.rgb32(255, 246, 200), unlit=True, scale=(0.18, 0.18, 0.12), position=(0, 0.86, 0.72))
    tl = Entity(parent=root, model="cube", color=color.rgb32(220, 24, 24), unlit=True, scale=(0.16, 0.10, 0.06), position=(0, 0.70, -0.88))
    hz_l = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.08, 0.07, 0.06), position=(-0.22, 0.84, 0.64))
    hz_r = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.08, 0.07, 0.06), position=(0.22, 0.84, 0.64))

    return root, [hl], [tl], [hz_l, hz_r], wheels, w_radius


def build_car(
    parent_pos: Vec3,
    is_cab: bool = False,
    is_emergency: bool = False,
) -> Tuple[Entity, List[Entity], List[Entity], List[Entity], List[Entity], float]:
    """Build a compact Bengaluru hatchback/sedan, yellow-board cab, or doctor car facing +Z."""
    root = Entity(position=parent_pos)
    if is_emergency:
        body_col = color.rgb32(228, 236, 244)
    elif is_cab:
        body_col = color.rgb32(235, 238, 242)
    else:
        body_col = random.choice([
            color.rgb32(220, 224, 230),
            color.rgb32(168, 175, 184),
            color.rgb32(58, 66, 78),
            color.rgb32(165, 42, 46),
            color.rgb32(42, 82, 140),
        ])

    # Lower body & cabin
    Entity(parent=root, model="cube", color=body_col, scale=(1.74, 0.64, 3.95), position=(0, 0.56, 0))
    Entity(parent=root, model="cube", color=body_col, scale=(1.50, 0.56, 2.08), position=(0, 1.12, -0.15))
    # Glass band
    Entity(parent=root, model="cube", color=color.rgb32(34, 44, 56), scale=(1.53, 0.44, 1.90), position=(0, 1.12, -0.15))
    # Bumpers
    Entity(parent=root, model="cube", color=color.rgb32(30, 32, 36), scale=(1.76, 0.22, 0.16), position=(0, 0.36, 1.98))
    Entity(parent=root, model="cube", color=color.rgb32(30, 32, 36), scale=(1.76, 0.22, 0.16), position=(0, 0.36, -1.98))

    if is_emergency:
        # Subtle hospital on-duty red cross emblem on hood & roof beacon
        Entity(parent=root, model="cube", color=color.rgb32(215, 36, 36), scale=(0.46, 0.04, 0.14), position=(0, 0.90, 1.25))
        Entity(parent=root, model="cube", color=color.rgb32(215, 36, 36), scale=(0.14, 0.04, 0.46), position=(0, 0.90, 1.25))
    elif is_cab:
        # Yellow cab sign on roof & yellow commercial plate
        Entity(parent=root, model="cube", color=color.rgb32(250, 200, 18), scale=(0.48, 0.14, 0.22), position=(0, 1.46, 0.05))
        Entity(parent=root, model="cube", color=color.rgb32(250, 200, 18), scale=(0.46, 0.11, 0.04), position=(0, 0.42, 2.05))

    w_radius = 0.32
    wheels: List[Entity] = []
    for sx in (-0.82, 0.82):
        for sz in (1.22, -1.22):
            wheels.append(_build_wheel(root, Vec3(sx, w_radius, sz), radius=w_radius, width=0.22))

    hl_l = Entity(parent=root, model="cube", color=color.rgb32(255, 248, 210), unlit=True, scale=(0.30, 0.16, 0.08), position=(-0.60, 0.62, 1.98))
    hl_r = Entity(parent=root, model="cube", color=color.rgb32(255, 248, 210), unlit=True, scale=(0.30, 0.16, 0.08), position=(0.60, 0.62, 1.98))
    tl_l = Entity(parent=root, model="cube", color=color.rgb32(225, 24, 24), unlit=True, scale=(0.32, 0.16, 0.08), position=(-0.60, 0.66, -1.98))
    tl_r = Entity(parent=root, model="cube", color=color.rgb32(225, 24, 24), unlit=True, scale=(0.32, 0.16, 0.08), position=(0.60, 0.66, -1.98))
    hz_l = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.14, 0.12, 0.08), position=(-0.80, 0.62, 1.96))
    hz_r = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.14, 0.12, 0.08), position=(0.80, 0.62, 1.96))

    return root, [hl_l, hl_r], [tl_l, tl_r], [hz_l, hz_r], wheels, w_radius


def build_bmtc_bus(
    parent_pos: Vec3,
) -> Tuple[Entity, List[Entity], List[Entity], List[Entity], List[Entity], float]:
    """Build a white-and-blue BMTC city bus facing +Z."""
    root = Entity(position=parent_pos)
    bmtc_blue = color.rgb32(22, 92, 188)
    bmtc_white = color.rgb32(234, 238, 244)

    # Lower blue body & upper white body
    Entity(parent=root, model="cube", color=bmtc_blue, scale=(2.32, 1.05, 8.40), position=(0, 0.90, 0))
    Entity(parent=root, model="cube", color=bmtc_white, scale=(2.30, 1.48, 8.36), position=(0, 2.15, 0))
    # Roof AC pod
    Entity(parent=root, model="cube", color=color.rgb32(208, 214, 222), scale=(1.55, 0.24, 3.60), position=(0, 3.00, -0.30))
    # Blue accent stripe
    Entity(parent=root, model="cube", color=bmtc_blue, scale=(2.34, 0.16, 8.42), position=(0, 2.75, 0))

    # Tinted window band & front windshield
    Entity(parent=root, model="cube", color=color.rgb32(28, 38, 52), scale=(2.33, 0.86, 7.60), position=(0, 2.06, 0.10))
    Entity(parent=root, model="cube", color=color.rgb32(30, 42, 58), scale=(2.05, 1.15, 0.10), position=(0, 1.95, 4.18))
    # Glowing amber destination LED board
    Entity(parent=root, model="cube", color=color.rgb32(255, 175, 20), unlit=True, scale=(1.35, 0.24, 0.08), position=(0, 2.66, 4.21))

    w_radius = 0.44
    wheels: List[Entity] = []
    for sx in (-1.08, 1.08):
        for sz in (2.55, -2.35):
            wheels.append(_build_wheel(root, Vec3(sx, w_radius, sz), radius=w_radius, width=0.28))

    hl_l = Entity(parent=root, model="cube", color=color.rgb32(255, 246, 205), unlit=True, scale=(0.36, 0.20, 0.08), position=(-0.78, 0.68, 4.22))
    hl_r = Entity(parent=root, model="cube", color=color.rgb32(255, 246, 205), unlit=True, scale=(0.36, 0.20, 0.08), position=(0.78, 0.68, 4.22))
    tl_l = Entity(parent=root, model="cube", color=color.rgb32(225, 24, 24), unlit=True, scale=(0.34, 0.24, 0.08), position=(-0.82, 0.88, -4.22))
    tl_r = Entity(parent=root, model="cube", color=color.rgb32(225, 24, 24), unlit=True, scale=(0.34, 0.24, 0.08), position=(0.82, 0.88, -4.22))
    hz_l = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.18, 0.16, 0.08), position=(-1.04, 0.70, 4.20))
    hz_r = Entity(parent=root, model="cube", color=color.rgb32(90, 50, 8), unlit=True, scale=(0.18, 0.16, 0.08), position=(1.04, 0.70, 4.20))

    return root, [hl_l, hl_r], [tl_l, tl_r], [hz_l, hz_r], wheels, w_radius


# ---------------------------------------------------------------------------
# Traffic Manager (Signal Cycle, Spawning, Wheel Spin, AI & Targeting)
# ---------------------------------------------------------------------------

class TrafficManager:
    """Manages 4-way traffic signal phases, vehicle spawning, violations, and pull-overs."""

    STOP_LINE_DIST = 15.2
    DESPAWN_DIST = 98.0
    MAX_VEHICLES = 18

    def __init__(self, signal_poles: List[SignalPole], constable_post_pos: Vec3) -> None:
        self.signal_poles = signal_poles
        self.constable_post_pos = Vec3(constable_post_pos)
        self.pullover_bay_pos = Vec3(-8.2, 0.0, -14.8)

        self.phase_index: int = 0
        self.phase_timer: float = 0.0
        self.current_phase: str = SIGNAL_DURATIONS[0][0]

        self.vehicles: List[TrafficVehicle] = []
        self.pulled_over_vehicle: Optional[TrafficVehicle] = None

        self._spawn_timer: float = 0.0
        self._time_since_violator: float = 0.0
        self._hazard_blink_timer: float = 0.0
        self._hazard_on: bool = False
        self._archetype_deck: List[str] = []

        self._apply_signal_visuals()
        self._seed_initial_traffic()

    def get_signal_for_axis(self, axis: str) -> str:
        """Return 'GREEN', 'AMBER', or 'RED' for the requested road axis ('NS' or 'EW')."""
        norm = axis.strip().upper()
        is_ns = norm in ("NS", "N", "S", "NORTH", "SOUTH", "Z")
        if self.current_phase == "NS_GREEN":
            return "GREEN" if is_ns else "RED"
        if self.current_phase == "NS_AMBER":
            return "AMBER" if is_ns else "RED"
        if self.current_phase == "EW_GREEN":
            return "GREEN" if not is_ns else "RED"
        if self.current_phase == "EW_AMBER":
            return "AMBER" if not is_ns else "RED"
        return "RED"

    def _apply_signal_visuals(self) -> None:
        ns_state = self.get_signal_for_axis("NS")
        ew_state = self.get_signal_for_axis("EW")
        for pole in self.signal_poles:
            pole.set_states(ns_state, ew_state)

    def _seed_initial_traffic(self) -> None:
        """Spawn a handful of vehicles at varied distances so the junction is active at start."""
        for dist in (28.0, 48.0, 68.0, 42.0, 62.0):
            self._spawn_vehicle(initial_s=-dist)

    def _next_violator_archetype(self) -> str:
        """Cycle through all 4 Bengaluru commuter archetypes evenly."""
        if not self._archetype_deck:
            self._archetype_deck = ["ramesh", "karthik", "imran", "ananya"]
            random.shuffle(self._archetype_deck)
        return self._archetype_deck.pop()

    def _choose_normal_vehicle_type(self) -> str:
        r = random.random()
        if r < 0.30:
            return "auto"
        if r < 0.56:
            return "bike"
        if r < 0.84:
            return "car"
        return "bus"

    def _spawn_vehicle(self, initial_s: float = -90.0) -> Optional[TrafficVehicle]:
        if len(self.vehicles) >= self.MAX_VEHICLES:
            return None

        # Ensure lively violator availability (~42% base, or forced if none for 4.0s)
        active_violators = sum(1 for v in self.vehicles if v.is_violator and not v.is_pulled_over)
        make_violator = (
            self._time_since_violator >= 4.0
            or active_violators < 2
            or random.random() < 0.44
        )

        is_delivery = False
        is_cab = False
        is_emergency = False
        has_helmet = True
        violation_kind = ""

        if make_violator:
            archetype = self._next_violator_archetype()
            persona = ARCHETYPE_PERSONAS[archetype]

            if archetype == "ramesh":
                vtype = "auto"
                violation_kind = random.choice(["Red light jump", "Wrong-side driving"])
            elif archetype == "karthik":
                vtype = random.choice(["car", "bike"])
                violation_kind = random.choice(["Red light jump", "Wrong-side driving"])
                is_cab = False
            elif archetype == "imran":
                vtype = "bike"
                is_delivery = True
                has_helmet = False
                violation_kind = "No helmet on two-wheeler"
            else:  # ananya
                vtype = random.choice(["car", "auto"])
                is_emergency = (vtype == "car")
                violation_kind = random.choice(["Red light jump", "Wrong-side driving"])
        else:
            vtype = self._choose_normal_vehicle_type()
            if vtype == "bike":
                is_delivery = random.random() < 0.35
                persona = "Imran (Food Delivery Rider)" if is_delivery else "Karthik (IT Employee)"
            elif vtype == "car":
                is_cab = random.random() < 0.40
                persona = "Karthik (IT Employee)"
            elif vtype == "auto":
                persona = "Ramesh (Auto Driver)"
            else:
                persona = random.choice(PERSONAS_BY_VEHICLE["bus"])

        # Pick travel direction: NS (+Z / -Z) or EW (+X / -X)
        axis = random.choice(["NS", "EW"])
        dir_sign = random.choice([1, -1])

        if axis == "NS":
            dir_vec = Vec3(0, 0, float(dir_sign))
            # Indian Left-Hand Traffic: +Z keeps left (x < 0), -Z keeps left (x > 0)
            normal_sign = -1.0 if dir_sign > 0 else 1.0
        else:
            dir_vec = Vec3(float(dir_sign), 0, 0)
            # Indian Left-Hand Traffic: +X keeps left (z > 0), -X keeps left (z < 0)
            normal_sign = 1.0 if dir_sign > 0 else -1.0

        is_wrong_side = violation_kind == "Wrong-side driving"
        lane_mag = random.choice([2.7, 6.2])
        lane_coord = (-normal_sign if is_wrong_side else normal_sign) * lane_mag

        if axis == "NS":
            spawn_pos = Vec3(lane_coord, 0.0, dir_sign * initial_s)
        else:
            spawn_pos = Vec3(dir_sign * initial_s, 0.0, lane_coord)

        # Check clearance from existing vehicles near spawn point
        for existing in self.vehicles:
            if existing.entity is None or existing.entity.is_empty():
                continue
            if (existing.entity.position - spawn_pos).length() < 11.0:
                return None

        if vtype == "auto":
            ent, hl, tl, hz, wheels, w_rad = build_auto_rickshaw(spawn_pos)
            base_speed = random.uniform(9.5, 12.2)
            half_len, half_width = 1.45, 0.72
        elif vtype == "bike":
            ent, hl, tl, hz, wheels, w_rad = build_two_wheeler(
                spawn_pos, has_helmet=has_helmet, is_delivery=is_delivery
            )
            base_speed = random.uniform(11.5, 15.0)
            half_len, half_width = 1.05, 0.42
        elif vtype == "car":
            ent, hl, tl, hz, wheels, w_rad = build_car(
                spawn_pos, is_cab=is_cab, is_emergency=is_emergency
            )
            base_speed = random.uniform(11.0, 14.5)
            half_len, half_width = 2.05, 0.90
        else:
            ent, hl, tl, hz, wheels, w_rad = build_bmtc_bus(spawn_pos)
            base_speed = random.uniform(8.5, 10.5)
            half_len, half_width = 4.30, 1.20

        ent.rotation_y = math.degrees(math.atan2(dir_vec.x, dir_vec.z))

        will_jump_red = violation_kind == "Red light jump"
        is_immediate_violator = (not has_helmet) or is_wrong_side

        if will_jump_red:
            violation_str = "Red light jump"
        elif not has_helmet:
            violation_str = "No helmet on two-wheeler"
        elif is_wrong_side:
            violation_str = "Wrong-side driving"
        else:
            violation_str = ""

        if make_violator:
            self._time_since_violator = 0.0

        tv = TrafficVehicle(
            entity=ent,
            vehicle_type=vtype,
            axis=axis,
            dir_vec=dir_vec,
            lane_coord=lane_coord,
            base_speed=base_speed,
            current_speed=base_speed,
            half_len=half_len,
            half_width=half_width,
            headlights=hl,
            taillights=tl,
            hazard_lights=hz,
            wheel_entities=wheels,
            wheel_radius=w_rad,
            has_helmet=has_helmet,
            will_jump_red=will_jump_red,
            is_wrong_side=is_wrong_side,
            is_violator=is_immediate_violator,
            violation=violation_str,
            persona=persona,
        )
        self.vehicles.append(tv)
        return tv

    def update(self, dt: float) -> None:
        """Advance traffic signals, spawn queue, vehicle motion, wheels, and hazard blinkers."""
        dt = min(max(dt, 0.0), 0.1)

        # 1. Traffic signal cycle
        self.phase_timer += dt
        _, duration = SIGNAL_DURATIONS[self.phase_index]
        if self.phase_timer >= duration:
            self.phase_timer -= duration
            self.phase_index = (self.phase_index + 1) % len(SIGNAL_DURATIONS)
            self.current_phase = SIGNAL_DURATIONS[self.phase_index][0]
            self._apply_signal_visuals()

        # 2. Spawning cadence
        self._spawn_timer += dt
        self._time_since_violator += dt
        if self._spawn_timer >= 0.85:
            self._spawn_timer = 0.0
            self._spawn_vehicle()

        # 3. Hazard blinkers for pulled-over vehicle
        self._hazard_blink_timer += dt
        if self._hazard_blink_timer >= 0.35:
            self._hazard_blink_timer = 0.0
            self._hazard_on = not self._hazard_on

        # 4. Update all vehicles (defer destroy until after self.vehicles is updated)
        survivors: List[TrafficVehicle] = []
        to_despawn: List[TrafficVehicle] = []
        for v in self.vehicles:
            if v.entity is None or v.entity.is_empty():
                continue
            if v.is_pulled_over:
                self._update_pulled_over_vehicle(v, dt)
                survivors.append(v)
                continue

            self._update_driving_vehicle(v, dt)
            if v.entity.is_empty():
                continue
            s = v.entity.position.dot(v.dir_vec)
            if s > self.DESPAWN_DIST:
                to_despawn.append(v)
            else:
                survivors.append(v)

        self.vehicles = survivors
        for v in to_despawn:
            if v.entity is not None and not v.entity.is_empty():
                destroy(v.entity)

    @staticmethod
    def _spin_wheels(v: TrafficVehicle, dt: float) -> None:
        if v.current_speed <= 0.05 or not v.wheel_entities:
            return
        deg = math.degrees((v.current_speed * dt) / max(v.wheel_radius, 0.12))
        for wheel in v.wheel_entities:
            if wheel is not None and not wheel.is_empty():
                wheel.rotation_x = (wheel.rotation_x + deg) % 360.0

    def _update_pulled_over_vehicle(self, v: TrafficVehicle, dt: float) -> None:
        """Steer a whistled vehicle smoothly into the constable pull-over bay and flash hazards."""
        if v.entity is None or v.entity.is_empty():
            return
        hz_col = color.rgb32(255, 175, 18) if self._hazard_on else color.rgb32(65, 38, 8)
        for hz in v.hazard_lights:
            if not hz.is_empty():
                hz.color = hz_col
        for tl in v.taillights:
            if not tl.is_empty():
                tl.color = color.rgb32(255, 45, 45)

        if v.pullover_arrived:
            v.current_speed = 0.0
            return

        to_bay = v.pullover_target - v.entity.position
        to_bay.y = 0.0
        dist = to_bay.length()

        if dist <= 0.35:
            v.entity.position = Vec3(v.pullover_target.x, 0.0, v.pullover_target.z)
            v.entity.rotation_y = 18.0
            v.current_speed = 0.0
            v.pullover_arrived = True
            return

        move_dir = to_bay.normalized()
        pull_speed = min(max(dist * 2.4, 7.5), 18.0)
        step = min(pull_speed * dt, dist)
        v.entity.position += move_dir * step
        v.current_speed = pull_speed
        v.entity.rotation_y = math.degrees(math.atan2(move_dir.x, move_dir.z))
        self._spin_wheels(v, dt)

    def _update_driving_vehicle(self, v: TrafficVehicle, dt: float) -> None:
        if v.entity is None or v.entity.is_empty():
            return
        pos = v.entity.position
        s = pos.dot(v.dir_vec)
        axis_signal = self.get_signal_for_axis(v.axis)

        target_speed = v.base_speed
        v.braking = False

        # Trigger Red-light jump violation status as the vehicle runs the red zone
        if v.will_jump_red and not v.released:
            if axis_signal == "RED" and -22.0 <= s <= 16.0:
                v.is_violator = True
                target_speed = v.base_speed * 1.28

        # Stop-line yielding for law-abiding vehicles (and released vehicles)
        if (not v.will_jump_red or v.released) and not v.is_wrong_side:
            if axis_signal in ("RED", "AMBER"):
                stop_pos = -self.STOP_LINE_DIST - v.half_len
                dist_to_stop = stop_pos - s
                if -0.8 <= dist_to_stop <= 17.0:
                    if dist_to_stop <= 1.2:
                        target_speed = 0.0
                    else:
                        target_speed = min(target_speed, v.base_speed * (dist_to_stop / 17.0))
                    v.braking = True

        # Car-following separation check in same lane & direction
        lateral_offset = 0.0
        for other in self.vehicles:
            if other is v or other.is_pulled_over or other.entity is None or other.entity.is_empty():
                continue
            dot_dir = v.dir_vec.dot(other.dir_vec)
            delta = other.entity.position - pos
            perp = abs(delta.x * (-v.dir_vec.z) + delta.z * v.dir_vec.x)

            # Wrong-side drivers weave slightly around oncoming vehicles instead of clipping
            if v.is_wrong_side and dot_dir < -0.85:
                oncoming_gap = delta.dot(v.dir_vec) - (v.half_len + other.half_len)
                if 0.0 <= oncoming_gap < 14.0 and perp < (v.half_width + other.half_width + 1.2):
                    lateral_offset = 1.65 if (v.lane_coord > 0) else -1.65
                continue

            if dot_dir < 0.85:
                continue
            if perp > (v.half_width + other.half_width + 0.35):
                continue
            ahead_gap = delta.dot(v.dir_vec) - (v.half_len + other.half_len)
            if 0.0 <= ahead_gap < 7.5:
                if ahead_gap <= 2.2:
                    target_speed = 0.0
                else:
                    target_speed = min(target_speed, other.current_speed * 0.9, v.base_speed * (ahead_gap / 7.5))
                v.braking = True

        # Smooth acceleration / braking
        accel_rate = 14.0 if target_speed < v.current_speed else 7.5
        if v.current_speed < target_speed:
            v.current_speed = min(target_speed, v.current_speed + accel_rate * dt)
        else:
            v.current_speed = max(target_speed, v.current_speed - accel_rate * dt)

        new_pos = pos + v.dir_vec * (v.current_speed * dt)
        if v.is_wrong_side:
            desired_lane = v.lane_coord + lateral_offset
            if v.axis == "NS":
                new_pos.x += (desired_lane - new_pos.x) * min(1.0, 4.0 * dt)
            else:
                new_pos.z += (desired_lane - new_pos.z) * min(1.0, 4.0 * dt)

        v.entity.position = new_pos
        v.entity.rotation_y = math.degrees(math.atan2(v.dir_vec.x, v.dir_vec.z))
        self._spin_wheels(v, dt)

        # Taillight brightness reacts to braking
        tl_col = color.rgb32(255, 42, 42) if (v.braking or v.current_speed < 0.5) else color.rgb32(185, 18, 18)
        for tl in v.taillights:
            if not tl.is_empty():
                tl.color = tl_col

    def _find_best_violator(
        self,
        player_pos: Vec3,
        camera_forward: Vec3,
        max_distance: float,
        min_dot: float,
    ) -> Optional[TrafficVehicle]:
        p_pos = _to_vec3(player_pos)
        cam_fwd = _to_vec3(camera_forward)
        if cam_fwd.length() < 1e-4:
            cam_fwd = Vec3(0.7, 0.0, 0.7)
        cam_fwd = cam_fwd.normalized()

        best_vehicle: Optional[TrafficVehicle] = None
        best_score = float("inf")

        for v in self.vehicles:
            if (
                not v.is_violator
                or v.is_pulled_over
                or v.released
                or v.entity is None
                or v.entity.is_empty()
            ):
                continue
            target_pt = v.entity.position + Vec3(0, 0.9, 0)
            delta = target_pt - p_pos
            dist = delta.length()
            if dist < 0.5 or dist > max_distance:
                continue
            dot = delta.normalized().dot(cam_fwd)
            if dot < min_dot:
                continue
            score = (1.0 - dot) * 60.0 + (dist / max_distance) * 12.0
            if score < best_score:
                best_score = score
                best_vehicle = v

        return best_vehicle

    def get_targeted_violator_hint(
        self,
        player_pos: Vec3,
        camera_forward: Vec3,
        max_distance: float = 55.0,
    ) -> Optional[str]:
        """Return a short HUD targeting hint if aiming near an active violator."""
        v = self._find_best_violator(player_pos, camera_forward, max_distance=max_distance, min_dot=0.86)
        if v is None:
            return None
        label = VEHICLE_DISPLAY_NAMES.get(v.vehicle_type, v.vehicle_type.title())
        return f"{label} [{v.violation}] - Press E or Click to Whistle"

    def get_targeting_info(
        self,
        player_pos: Vec3,
        camera_forward: Vec3,
        max_distance: float = 55.0,
    ) -> Dict[str, Any]:
        """
        Return reticle targeting & off-screen directional violator indicator data:
          - targeted_hint: str | None
          - is_violator_aimed: bool
          - offscreen_left: bool
          - offscreen_right: bool
          - active_violator_count: int
        """
        p_pos = _to_vec3(player_pos)
        cam_fwd = _to_vec3(camera_forward)
        fwd_xz = Vec3(cam_fwd.x, 0.0, cam_fwd.z)
        if fwd_xz.length() < 1e-4:
            fwd_xz = Vec3(0.7, 0.0, 0.7)
        fwd_xz = fwd_xz.normalized()
        # In Ursina Y-up (+X right, +Z forward), horizontal right is (fwd.z, 0, -fwd.x)
        right_xz = Vec3(fwd_xz.z, 0.0, -fwd_xz.x)

        targeted_hint = self.get_targeted_violator_hint(p_pos, cam_fwd, max_distance=max_distance)
        is_violator_aimed = targeted_hint is not None

        offscreen_left = False
        offscreen_right = False
        active_violator_count = 0

        for v in self.vehicles:
            if (
                not v.is_violator
                or v.is_pulled_over
                or v.released
                or v.entity is None
                or v.entity.is_empty()
            ):
                continue
            active_violator_count += 1

            delta_xz = Vec3(v.entity.position.x - p_pos.x, 0.0, v.entity.position.z - p_pos.z)
            dist = delta_xz.length()
            if dist < 1.0 or dist > max_distance:
                continue

            dir_xz = delta_xz.normalized()
            signed_angle_deg = math.degrees(math.atan2(dir_xz.dot(right_xz), dir_xz.dot(fwd_xz)))
            if signed_angle_deg < -32.0:
                offscreen_left = True
            elif signed_angle_deg > 32.0:
                offscreen_right = True

        return {
            "targeted_hint": targeted_hint,
            "is_violator_aimed": is_violator_aimed,
            "offscreen_left": offscreen_left,
            "offscreen_right": offscreen_right,
            "active_violator_count": active_violator_count,
        }

    def try_pull_over(
        self,
        player_pos: Vec3,
        camera_forward: Vec3,
        max_distance: float = 55.0,
    ) -> Optional[dict]:
        """Pull over the targeted violator in front of the constable post and return encounter info."""
        if self.pulled_over_vehicle is not None:
            return None

        v = self._find_best_violator(player_pos, camera_forward, max_distance=max_distance, min_dot=0.86)
        if v is None:
            v = self._find_best_violator(player_pos, camera_forward, max_distance=max_distance, min_dot=0.70)
        if v is None:
            return None

        v.is_pulled_over = True
        v.pullover_arrived = False
        v.pullover_target = Vec3(self.pullover_bay_pos)
        self.pulled_over_vehicle = v

        dist_to_bay = (v.entity.position - v.pullover_target).length()
        if dist_to_bay > 16.0:
            approach_dir = v.entity.position - v.pullover_target
            approach_dir.y = 0.0
            if approach_dir.length() > 1e-4:
                approach_dir = approach_dir.normalized()
            else:
                approach_dir = Vec3(0.4, 0.0, 0.9).normalized()
            v.entity.position = v.pullover_target + approach_dir * 13.5

        p_vec = _to_vec3(player_pos)
        npc_spawn_pos = Vec3(-10.2, 0.0, -14.4)
        npc_look_pos = Vec3(p_vec.x, 0.0, p_vec.z)

        return {
            "vehicle": v,
            "persona": v.persona,
            "violation": v.violation,
            "vehicle_type": v.vehicle_type,
            "npc_spawn_pos": npc_spawn_pos,
            "npc_look_pos": npc_look_pos,
        }

    def release_pulled_over_vehicle(self) -> None:
        """Release the pulled-over vehicle so it turns off hazards and drives away."""
        v = self.pulled_over_vehicle
        if v is None:
            return
        if v.entity is None or v.entity.is_empty():
            self.pulled_over_vehicle = None
            return
        v.is_pulled_over = False
        v.pullover_arrived = False
        v.is_violator = False
        v.will_jump_red = False
        v.is_wrong_side = False
        v.released = True
        v.axis = "NS"
        v.dir_vec = Vec3(0, 0, 1)
        v.lane_coord = -6.5
        v.current_speed = 6.0
        for hz in v.hazard_lights:
            if not hz.is_empty():
                hz.color = color.rgb32(65, 38, 8)
        self.pulled_over_vehicle = None

    def check_vehicle_npc_collision(self, npc_pos: Vec3, radius: float = 1.4) -> Optional[Vec3]:
        """Return impact velocity Vec3 if any moving vehicle strikes npc_pos, else None."""
        pos = _to_vec3(npc_pos)

        for v in self.vehicles:
            if (
                v.is_pulled_over
                or v.current_speed < 1.5
                or v.entity is None
                or v.entity.is_empty()
            ):
                continue
            if abs(pos.y - v.entity.position.y) > 2.6:
                continue
            delta = pos - v.entity.position
            delta.y = 0.0
            fwd_proj = abs(delta.dot(v.dir_vec))
            right_vec = Vec3(v.dir_vec.z, 0.0, -v.dir_vec.x)
            right_proj = abs(delta.dot(right_vec))
            if fwd_proj <= (v.half_len + radius) and right_proj <= (v.half_width + radius):
                return v.dir_vec * max(v.current_speed, 6.5)

        return None


# ---------------------------------------------------------------------------
# 3D Intersection World Builder
# ---------------------------------------------------------------------------

class IntersectionWorld:
    """
    Constructs the 3D Silk Board / HSR Layout intersection, 1080p lighting & shadows,
    CommonFilters HDR/Bloom, wet-asphalt shader + textures, 3D monsoon rain,
    overhead Bengaluru signboards, flyover piers, and TrafficManager.
    """

    def __init__(self, physics_world=None, assets: Optional[dict] = None) -> None:
        self.physics_world = physics_world
        self.assets = assets if assets is not None else ensure_all_assets()
        self.constable_post_pos = Vec3(-12.6, 0.0, -14.8)
        self._road_surfaces: List[Tuple[Entity, Vec2, float]] = []
        self._shader_time: float = 0.0
        self.common_filters: Any = None
        self.rain_system: Optional[RainSystem] = None

        self._textures: Dict[str, Any] = {}
        self._load_world_textures()

        self._setup_atmosphere_and_lighting()
        self._build_roads_and_markings()
        self._build_sidewalks_and_kerbs()
        self._build_constable_post()
        self._build_overhead_signboards()
        self._build_flyover_viaduct()
        self._build_buildings_streetlamps_trees()
        signal_poles = self._build_signal_poles()

        self.rain_system = RainSystem(
            rain_texture=self._textures.get("rain_streak"),
            count=220,
            origin=self.constable_post_pos,
        )

        self.traffic_manager = TrafficManager(
            signal_poles=signal_poles,
            constable_post_pos=self.constable_post_pos,
        )

    def _load_world_textures(self) -> None:
        tex_paths = (self.assets or {}).get("textures", {})
        for key in (
            "wet_asphalt",
            "kerb_stripes",
            "sign_silk_board",
            "sign_hsr",
            "sign_ecity",
            "sign_koramangala",
            "rain_streak",
        ):
            self._textures[key] = load_ursina_texture(tex_paths.get(key))

    def _setup_atmosphere_and_lighting(self) -> None:
        monsoon_sky = color.rgb32(114, 128, 144)
        try:
            window.color = monsoon_sky
        except Exception:
            pass

        scene.fog_color = monsoon_sky
        scene.fog_density = 0.011

        # Directional sunlight through overcast clouds with dynamic 2048x2048 shadows
        try:
            self.sun_light = DirectionalLight(
                parent=scene,
                shadows=True,
                shadow_map_resolution=(2048, 2048),
                color=color.rgb32(216, 224, 232),
            )
            self.sun_light.look_at(Vec3(0.45, -0.82, 0.35))
            if hasattr(self.sun_light, "_light") and self.sun_light._light is not None:
                self.sun_light._light.setShadowCaster(True, 2048, 2048)
                lens = self.sun_light._light.getLens()
                if lens is not None:
                    lens.setFilmSize(115, 115)
                    lens.setNearFar(-80, 140)
        except Exception:
            self.sun_light = None

        # Sky hemisphere ambient fill for monsoon overcast diffusion
        try:
            self.ambient_light = AmbientLight(
                parent=scene,
                color=color.rgb32(126, 138, 154),
            )
        except Exception:
            self.ambient_light = None

        # Panda3D CommonFilters Bloom (tuned without HDR darkening; NEVER stacked with panda3d-simplepbr)
        try:
            from direct.filter.CommonFilters import CommonFilters

            if getattr(application, "base", None) is not None and application.base.win is not None:
                filters = CommonFilters(application.base.win, application.base.cam)
                filters.setBloom(
                    blend=(0.20, 0.30, 0.25, 0.0),
                    mintrigger=0.88,
                    maxtrigger=1.0,
                    desat=0.25,
                    intensity=0.65,
                    size="medium",
                )
                self.common_filters = filters
        except Exception:
            self.common_filters = None

    def _apply_wet_shader(self, entity: Entity, uv_scale: Vec2, use_tex: bool) -> None:
        global wet_asphalt_shader
        if wet_asphalt_shader is None:
            wet_asphalt_shader = create_wet_asphalt_shader()
        if wet_asphalt_shader is None:
            return
        try:
            entity.shader = wet_asphalt_shader
            entity.set_shader_input("uv_scale", uv_scale)
            entity.set_shader_input("use_tex", 1.0 if use_tex else 0.0)
        except Exception:
            pass

    def _build_roads_and_markings(self) -> None:
        # Sub-ground terrain base
        Entity(
            model="cube",
            color=color.rgb32(34, 38, 42),
            scale=(220, 0.4, 220),
            position=(0, -0.35, 0),
        )

        asphalt_tex = self._textures.get("wet_asphalt")
        has_tex = asphalt_tex is not None
        road_tint = color.rgb32(226, 232, 240) if has_tex else color.rgb32(42, 46, 52)

        # North-South road (x in [-10, 10], z in [-95, 95])
        ns_road = Entity(
            model="cube",
            texture=asphalt_tex,
            texture_scale=(4, 38),
            color=road_tint,
            scale=(20.0, 0.2, 190.0),
            position=(0, -0.10, 0),
        )
        # East-West road (z in [-10, 10], x in [-95, 95])
        ew_road = Entity(
            model="cube",
            texture=asphalt_tex,
            texture_scale=(38, 4),
            color=road_tint,
            scale=(190.0, 0.2, 20.0),
            position=(0, -0.105, 0),
        )
        self._apply_wet_shader(ns_road, Vec2(4.0, 38.0), has_tex)
        self._apply_wet_shader(ew_road, Vec2(38.0, 4.0), has_tex)
        self._road_surfaces.append((ns_road, Vec2(4.0, 38.0), 1.0 if has_tex else 0.0))
        self._road_surfaces.append((ew_road, Vec2(38.0, 4.0), 1.0 if has_tex else 0.0))

        yellow_line = color.rgb32(226, 178, 26)
        white_paint = color.rgb32(214, 220, 226)

        # Double yellow center dividers outside central junction box (|coord| >= 16)
        for sign in (-1, 1):
            center_dist = 55.5  # spans 16..95 (length 79)
            for offset in (-0.22, 0.22):
                Entity(model="cube", color=yellow_line, scale=(0.16, 0.02, 79.0), position=(offset, 0.01, sign * center_dist))
                Entity(model="cube", color=yellow_line, scale=(79.0, 0.02, 0.16), position=(sign * center_dist, 0.01, offset))

        # Dashed white lane dividers at ±4.8m on both arms
        for sign in (-1, 1):
            for lane_off in (-4.8, 4.8):
                for d in range(18, 92, 7):
                    Entity(model="cube", color=white_paint, scale=(0.16, 0.02, 3.2), position=(lane_off, 0.01, sign * d))
                    Entity(model="cube", color=white_paint, scale=(3.2, 0.02, 0.16), position=(sign * d, 0.01, lane_off))

        # Stop lines & Zebra crossings on all 4 approaches
        for sign in (-1, 1):
            stop_x = 5.0 if sign > 0 else -5.0
            Entity(model="cube", color=white_paint, scale=(9.2, 0.02, 0.48), position=(stop_x, 0.012, sign * 15.2))
            stop_z = -5.0 if sign > 0 else 5.0
            Entity(model="cube", color=white_paint, scale=(0.48, 0.02, 9.2), position=(sign * 15.2, 0.012, stop_z))

            # Zebra crossings across full road width at ±12.6m
            for stripe_pos in (-8.4, -6.0, -3.6, -1.2, 1.2, 3.6, 6.0, 8.4):
                Entity(model="cube", color=white_paint, scale=(0.78, 0.02, 3.1), position=(stripe_pos, 0.013, sign * 12.6))
                Entity(model="cube", color=white_paint, scale=(3.1, 0.02, 0.78), position=(sign * 12.6, 0.013, stripe_pos))

    def _build_sidewalks_and_kerbs(self) -> None:
        sidewalk_col = color.rgb32(108, 114, 120)
        kerb_tex = self._textures.get("kerb_stripes")
        kerb_yellow = color.rgb32(235, 190, 22)
        kerb_black = color.rgb32(28, 30, 34)

        # 4 corner sidewalk slabs spanning [10, 95] in each quadrant
        for sx in (-1, 1):
            for sz in (-1, 1):
                Entity(
                    model="cube",
                    color=sidewalk_col,
                    scale=(85.0, 0.16, 85.0),
                    position=(sx * 52.5, 0.02, sz * 52.5),
                )
                if kerb_tex is not None:
                    # Crisp textured Indian yellow-and-black painted kerb runs (8 entities total)
                    # Both runs use local X as long axis so kerb_stripes UV aligns cleanly on top + sides
                    Entity(
                        model="cube",
                        texture=kerb_tex,
                        texture_scale=(18, 1),
                        color=color.rgb32(236, 236, 236),
                        scale=(72.0, 0.22, 0.40),
                        rotation_y=90,
                        position=(sx * 10.18, 0.06, sz * 46.2),
                    )
                    Entity(
                        model="cube",
                        texture=kerb_tex,
                        texture_scale=(18, 1),
                        color=color.rgb32(236, 236, 236),
                        scale=(72.0, 0.22, 0.40),
                        position=(sx * 46.2, 0.06, sz * 10.18),
                    )
                else:
                    for idx, dist in enumerate(range(11, 75, 2)):
                        k_col = kerb_yellow if idx % 2 == 0 else kerb_black
                        Entity(model="cube", color=k_col, scale=(0.38, 0.20, 1.95), position=(sx * 10.18, 0.06, sz * dist))
                        Entity(model="cube", color=k_col, scale=(1.95, 0.20, 0.38), position=(sx * dist, 0.06, sz * 10.18))

    def _build_constable_post(self) -> None:
        """Build the Bengaluru Traffic Police (BTP) pedestal & corner canopy at (-12.6, 0, -14.8)."""
        post = Entity(position=self.constable_post_pos)
        # Low base pad so player view at y~1.72 is 100% unobstructed
        Entity(parent=post, model="cube", color=color.rgb32(235, 190, 22), scale=(2.3, 0.12, 2.3), position=(0, 0.06, 0))
        Entity(parent=post, model="cube", color=color.rgb32(34, 72, 148), scale=(2.0, 0.14, 2.0), position=(0, 0.08, 0))

        # BTP Police kiosk umbrella/shelter tucked cleanly behind at (-2.3, 0, -2.3) relative to post
        shelter = Entity(parent=post, position=(-2.3, 0, -2.3), rotation_y=45)
        Entity(parent=shelter, model="cube", color=color.rgb32(226, 230, 236), scale=(0.14, 3.1, 0.14), position=(0, 1.55, 0))
        Entity(parent=shelter, model="cube", color=color.rgb32(24, 78, 168), scale=(2.3, 0.22, 2.3), position=(0, 3.15, 0))
        Entity(parent=shelter, model="cube", color=color.rgb32(235, 190, 22), scale=(2.4, 0.10, 2.4), position=(0, 3.04, 0))

        btp_board = Entity(parent=shelter, position=(0, 2.78, 1.18))
        Entity(parent=btp_board, model="cube", color=color.rgb32(18, 62, 138), scale=(1.9, 0.42, 0.08))
        Text(
            parent=btp_board,
            text="BTP - SILK BOARD",
            position=(0, 0, -0.06),
            origin=(0, 0),
            scale=4.2,
            color=color.rgb32(235, 240, 245),
            start_tag="\x00",
            end_tag="\x00",
        )

        # Orange-and-white traffic cones flanking the corner kerb cleanly away from pullover bay
        for cone_pos in (Vec3(-11.2, 0.08, -16.8), Vec3(-15.0, 0.08, -13.2)):
            cone = Entity(position=cone_pos)
            Entity(parent=cone, model="cube", color=color.rgb32(242, 102, 24), scale=(0.44, 0.65, 0.44), position=(0, 0.32, 0))
            Entity(parent=cone, model="cube", color=color.rgb32(236, 240, 244), scale=(0.36, 0.16, 0.36), position=(0, 0.42, 0))

    def _build_overhead_signboards(self) -> None:
        """Build 4 overhead green Bengaluru road sign gantries using crisp Pillow textures."""
        gantry_specs = [
            # (position, rotation_y, left_key, left_label, right_key, right_label)
            (Vec3(0, 0, 25.0), 0.0, "sign_silk_board", "SILK BOARD JN", "sign_ecity", "ELECTRONIC CITY ^"),
            (Vec3(25.0, 0, 0), 90.0, "sign_hsr", "HSR LAYOUT ->", "sign_koramangala", "<- KORAMANGALA"),
            (Vec3(0, 0, -25.0), 180.0, "sign_koramangala", "<- KORAMANGALA", "sign_hsr", "HSR LAYOUT ->"),
            (Vec3(-25.0, 0, 0), -90.0, "sign_ecity", "ELECTRONIC CITY ^", "sign_silk_board", "SILK BOARD JN"),
        ]

        steel_col = color.rgb32(132, 140, 150)
        board_green = color.rgb32(14, 110, 56)

        for pos, rot_y, left_key, left_txt, right_key, right_txt in gantry_specs:
            gantry = Entity(position=pos, rotation_y=rot_y)
            Entity(parent=gantry, model="cube", color=steel_col, scale=(0.45, 7.6, 0.45), position=(-10.8, 3.8, 0))
            Entity(parent=gantry, model="cube", color=steel_col, scale=(0.45, 7.6, 0.45), position=(10.8, 3.8, 0))
            Entity(parent=gantry, model="cube", color=steel_col, scale=(22.2, 0.45, 0.45), position=(0, 7.2, 0))

            for board_x, tex_key, label_text in (
                (-4.6, left_key, left_txt),
                (4.6, right_key, right_txt),
            ):
                sign_pivot = Entity(parent=gantry, position=(board_x, 6.2, -0.26))
                sign_tex = self._textures.get(tex_key)

                if sign_tex is not None:
                    # Dark metallic backing frame + crisp 4:1 textured front/back quads
                    Entity(parent=sign_pivot, model="cube", color=color.rgb32(34, 42, 40), scale=(8.1, 2.08, 0.14), position=(0, 0, 0))
                    Entity(
                        parent=sign_pivot,
                        model="quad",
                        texture=sign_tex,
                        color=color.rgb32(218, 224, 222),
                        scale=(8.0, 2.0),
                        position=(0, 0, -0.085),
                    )
                    Entity(
                        parent=sign_pivot,
                        model="quad",
                        texture=sign_tex,
                        color=color.rgb32(218, 224, 222),
                        scale=(8.0, 2.0),
                        position=(0, 0, 0.085),
                        rotation_y=180,
                    )
                else:
                    Entity(parent=sign_pivot, model="cube", color=color.rgb32(226, 232, 236), scale=(8.0, 1.95, 0.14), position=(0, 0, 0.02))
                    Entity(parent=sign_pivot, model="cube", color=board_green, scale=(7.75, 1.72, 0.16), position=(0, 0, 0.0))
                    Text(
                        parent=sign_pivot,
                        text=label_text,
                        position=(0, 0, -0.10),
                        origin=(0, 0),
                        scale=16.5,
                        color=color.rgb32(236, 240, 244),
                        start_tag="\x00",
                        end_tag="\x00",
                    )
                    Text(
                        parent=sign_pivot,
                        text=label_text,
                        position=(0, 0, 0.11),
                        rotation_y=180,
                        origin=(0, 0),
                        scale=16.5,
                        color=color.rgb32(236, 240, 244),
                        start_tag="\x00",
                        end_tag="\x00",
                    )

    def _build_flyover_viaduct(self) -> None:
        """Build iconic distant Silk Board concrete flyover piers and elevated viaduct decks."""
        concrete_col = color.rgb32(120, 126, 134)
        dark_concrete = color.rgb32(90, 96, 104)

        # Distant East-West elevated flyover spanning across z = 52
        Entity(model="cube", color=concrete_col, scale=(180.0, 1.4, 9.5), position=(0, 9.8, 52.0))
        Entity(model="cube", color=dark_concrete, scale=(180.0, 0.9, 0.45), position=(0, 10.9, 47.4))
        Entity(model="cube", color=dark_concrete, scale=(180.0, 0.9, 0.45), position=(0, 10.9, 56.6))
        for px in (-64, -40, -18, 18, 40, 64):
            Entity(model="cube", color=dark_concrete, scale=(2.2, 9.2, 2.2), position=(px, 4.6, 52.0))
            Entity(model="cube", color=concrete_col, scale=(3.4, 1.1, 8.6), position=(px, 8.8, 52.0))

        # Distant North-South elevated Metro / flyover viaduct at x = 56
        Entity(model="cube", color=concrete_col, scale=(8.2, 1.3, 180.0), position=(56.0, 11.4, 0))
        for pz in (-68, -42, -18, 18, 42, 68):
            Entity(model="cube", color=dark_concrete, scale=(2.0, 10.8, 2.0), position=(56.0, 5.4, pz))
            Entity(model="cube", color=concrete_col, scale=(7.6, 1.0, 3.0), position=(56.0, 10.4, pz))

    def _build_buildings_streetlamps_trees(self) -> None:
        """Populate Bengaluru commercial buildings, shops, streetlamps, and monsoon trees."""
        building_specs = [
            (Vec3(-26, 8.5, 25), (14, 17, 14), color.rgb32(170, 156, 138), color.rgb32(122, 66, 48), False),
            (Vec3(27, 12.0, 26), (16, 24, 16), color.rgb32(72, 94, 116), color.rgb32(138, 168, 194), True),
            (Vec3(27, 7.5, -26), (15, 15, 14), color.rgb32(190, 176, 150), color.rgb32(42, 96, 142), False),
            (Vec3(-28, 6.5, -27), (14, 13, 15), color.rgb32(178, 142, 114), color.rgb32(34, 118, 72), False),
            (Vec3(-48, 10.5, 28), (18, 21, 16), color.rgb32(84, 100, 118), color.rgb32(150, 176, 198), True),
            (Vec3(48, 9.0, -30), (16, 18, 16), color.rgb32(162, 150, 136), color.rgb32(144, 82, 46), False),
            (Vec3(-48, 8.0, -32), (16, 16, 16), color.rgb32(152, 156, 162), color.rgb32(64, 84, 108), False),
        ]

        for pos, scl, wall_col, accent_col, is_glass in building_specs:
            bldg = Entity(position=pos)
            Entity(parent=bldg, model="cube", color=wall_col, scale=scl)
            Entity(parent=bldg, model="cube", color=accent_col, scale=(scl[0] + 0.6, 0.55, scl[2] + 0.6), position=(0, -scl[1] * 0.5 + 3.2, 0))
            Entity(parent=bldg, model="cube", color=color.rgb32(38, 108, 168), scale=(1.8, 1.8, 1.8), position=(-scl[0] * 0.25, scl[1] * 0.5 + 0.9, 0))

            win_col = color.rgb32(178, 206, 224) if is_glass else color.rgb32(250, 216, 144)
            floors = max(2, int(scl[1] // 4))
            for f in range(1, floors):
                wy = -scl[1] * 0.5 + 2.2 + f * 3.4
                Entity(parent=bldg, model="cube", color=win_col, unlit=True, scale=(scl[0] * 0.72, 1.15, scl[2] + 0.14), position=(0, wy, 0))
                Entity(parent=bldg, model="cube", color=win_col, unlit=True, scale=(scl[0] + 0.14, 1.15, scl[2] * 0.72), position=(0, wy, 0))

        # Streetlamps along the 4 road corridors
        lamp_positions = [
            Vec3(-11.2, 0, -32), Vec3(-11.2, 0, 32),
            Vec3(11.2, 0, -32), Vec3(11.2, 0, 32),
            Vec3(-32, 0, 11.2), Vec3(32, 0, 11.2),
            Vec3(-32, 0, -11.2), Vec3(32, 0, -11.2),
        ]
        for lp in lamp_positions:
            lamp = Entity(position=lp)
            Entity(parent=lamp, model="cube", color=color.rgb32(66, 72, 78), scale=(0.20, 6.4, 0.20), position=(0, 3.2, 0))
            arm_dir = Vec3(-1 if lp.x > 0 else 1, 0, 0) if abs(lp.x) < 15 else Vec3(0, 0, -1 if lp.z > 0 else 1)
            Entity(parent=lamp, model="cube", color=color.rgb32(66, 72, 78), scale=(0.16, 0.16, 2.0) if arm_dir.z != 0 else (2.0, 0.16, 0.16), position=arm_dir * 0.9 + Vec3(0, 6.3, 0))
            Entity(parent=lamp, model="sphere", color=color.rgb32(255, 228, 152), unlit=True, scale=(0.45, 0.22, 0.45), position=arm_dir * 1.7 + Vec3(0, 6.15, 0))

        # Monsoon rain-trees along sidewalks
        tree_positions = [
            Vec3(-16.0, 0, 18.0), Vec3(-16.0, 0, 38.0),
            Vec3(16.0, 0, 18.0), Vec3(16.0, 0, -19.0),
            Vec3(-19.5, 0, -17.5), Vec3(36.0, 0, 16.0),
            Vec3(-36.0, 0, -16.0), Vec3(17.0, 0, -38.0),
        ]
        for tp in tree_positions:
            tree = Entity(position=tp)
            Entity(parent=tree, model="cube", color=color.rgb32(78, 56, 38), scale=(0.55, 3.6, 0.55), position=(0, 1.8, 0))
            Entity(parent=tree, model="sphere", color=color.rgb32(32, 92, 44), scale=(3.8, 3.0, 3.8), position=(0, 4.4, 0))
            Entity(parent=tree, model="sphere", color=color.rgb32(42, 108, 52), scale=(2.8, 2.3, 2.8), position=(0.8, 5.1, -0.5))

    def _build_signal_poles(self) -> List[SignalPole]:
        corners = [
            Vec3(-10.8, 0.0, -10.8),
            Vec3(10.8, 0.0, -10.8),
            Vec3(10.8, 0.0, 10.8),
            Vec3(-10.8, 0.0, 10.8),
        ]
        return [SignalPole(pos) for pos in corners]

    # ------------------------------------------------------------------
    # Public API Contract
    # ------------------------------------------------------------------

    def get_signal_for_axis(self, axis: str) -> str:
        """Return 'GREEN', 'AMBER', or 'RED' for the given road axis ('NS' or 'EW')."""
        return self.traffic_manager.get_signal_for_axis(axis)

    def update(self, dt: float, player_pos: Optional[Vec3] = None) -> None:
        """Advance traffic signals, vehicles, 3D rain, and wet-asphalt shader uniforms."""
        self._shader_time += dt

        if player_pos is None:
            try:
                cam_p = camera.world_position
            except Exception:
                cam_p = Vec3(self.constable_post_pos) + Vec3(0.0, 1.72, 0.0)
        else:
            cam_p = _to_vec3(player_pos)

        if wet_asphalt_shader is not None:
            for road, uv_scale, use_tex in self._road_surfaces:
                try:
                    road.set_shader_input("cam_pos", cam_p)
                    road.set_shader_input("time_sec", self._shader_time)
                    road.set_shader_input("uv_scale", uv_scale)
                    road.set_shader_input("use_tex", use_tex)
                except Exception:
                    pass

        if self.rain_system is not None:
            self.rain_system.update(dt, cam_p)

        self.traffic_manager.update(dt)

    def try_pull_over(
        self,
        player_pos: Vec3,
        camera_forward: Vec3,
        max_distance: float = 55.0,
    ) -> Optional[dict]:
        """Pull over a targeted violator to the constable post and return encounter payload."""
        return self.traffic_manager.try_pull_over(
            player_pos=player_pos,
            camera_forward=camera_forward,
            max_distance=max_distance,
        )

    def release_pulled_over_vehicle(self) -> None:
        """Release the currently pulled-over vehicle so it resumes driving."""
        self.traffic_manager.release_pulled_over_vehicle()

    def check_vehicle_npc_collision(self, npc_pos: Vec3, radius: float = 1.4) -> Optional[Vec3]:
        """Return impact velocity Vec3 if a moving traffic vehicle strikes npc_pos, else None."""
        return self.traffic_manager.check_vehicle_npc_collision(npc_pos=npc_pos, radius=radius)

    def get_targeted_violator_hint(
        self,
        player_pos: Vec3,
        camera_forward: Vec3,
        max_distance: float = 55.0,
    ) -> Optional[str]:
        """Return short targeting hint text if aiming near a violator, else None."""
        return self.traffic_manager.get_targeted_violator_hint(
            player_pos=player_pos,
            camera_forward=camera_forward,
            max_distance=max_distance,
        )

    def get_targeting_info(
        self,
        player_pos: Vec3,
        camera_forward: Vec3,
        max_distance: float = 55.0,
    ) -> Dict[str, Any]:
        """Return full reticle + off-screen directional violator indicator state."""
        return self.traffic_manager.get_targeting_info(
            player_pos=player_pos,
            camera_forward=camera_forward,
            max_distance=max_distance,
        )

    def destroy(self) -> None:
        """Clean up CommonFilters and particle rain cleanly on shutdown."""
        if self.rain_system is not None:
            self.rain_system.destroy()
            self.rain_system = None
        if self.common_filters is not None:
            try:
                self.common_filters.cleanup()
            except Exception:
                pass
            self.common_filters = None
