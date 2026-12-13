"""
Physics World, Articulated Ragdoll Commuter NPCs, and First-Person Constable Viewmodel
for "Namma Cop: Junction Duty" (Maxed-Out Split-Compute Edition).

Uses Panda3D Bullet Physics (`panda3d.bullet`) synchronized 1:1 with Ursina's Y-up
coordinate space (`+X` right, `+Y` up, `+Z` forward, gravity `(0, -9.81, 0)`).
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from panda3d.bullet import (
    BulletBoxShape,
    BulletCapsuleShape,
    BulletConeTwistConstraint,
    BulletHingeConstraint,
    BulletPlaneShape,
    BulletRigidBodyNode,
    BulletSphereShape,
    BulletWorld,
    YUp,
)
from panda3d.core import NodePath, Point3, Quat as P3DQuat, TransformState, Vec3 as P3DVec3
from ursina import Entity, Vec3, camera, color, destroy, scene


def _to_p3d_vec3(v) -> P3DVec3:
    """Convert an Ursina/tuple/Panda3D vector into a Panda3D Vec3."""
    if isinstance(v, P3DVec3):
        return P3DVec3(v.x, v.y, v.z)
    return P3DVec3(float(v[0]), float(v[1]), float(v[2]))


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _lerp_angle(a: float, b: float, t: float) -> float:
    return a + (b - a) * _clamp(t, 0.0, 1.0)


def _quat_from_axis_angle(deg: float, axis: P3DVec3) -> P3DQuat:
    q = P3DQuat()
    q.setFromAxisAngle(float(deg), axis)
    return q


def _make_transform(pos: Point3, quat: P3DQuat) -> TransformState:
    return TransformState.makePosQuatScale(pos, quat, P3DVec3(1.0, 1.0, 1.0))


class PhysicsWorldManager:
    """Manages the Panda3D Bullet physics world in Ursina Y-up space."""

    def __init__(self) -> None:
        self.world = BulletWorld()
        self.world.setGravity(P3DVec3(0.0, -9.81, 0.0))

        self._rigid_bodies: Dict[BulletRigidBodyNode, NodePath] = {}
        self._constraints: List[object] = []

        # Static infinite ground plane at y = 0 with +Y normal
        ground_shape = BulletPlaneShape(P3DVec3(0.0, 1.0, 0.0), 0.0)
        self.ground_node = BulletRigidBodyNode("JunctionGround")
        self.ground_node.addShape(ground_shape)
        self.ground_node.setMass(0.0)
        self.ground_node.setFriction(0.85)
        self.ground_node.setRestitution(0.05)

        self.ground_np: NodePath = scene.attachNewNode(self.ground_node)
        self.ground_np.setPos(0.0, 0.0, 0.0)
        self.world.attachRigidBody(self.ground_node)
        self._rigid_bodies[self.ground_node] = self.ground_np

    def step(self, dt: float) -> None:
        """Advance Bullet physics safely with sub-stepping."""
        if dt <= 0.0:
            return
        self.world.doPhysics(min(float(dt), 0.05), 10, 1.0 / 120.0)

    def add_static_box(
        self,
        pos: Vec3,
        half_extents: Vec3,
        name: str = "StaticObstacle",
        friction: float = 0.75,
    ) -> NodePath:
        """Create and attach a static box rigid body under `scene`."""
        ext = _to_p3d_vec3(half_extents)
        p = _to_p3d_vec3(pos)

        shape = BulletBoxShape(ext)
        node = BulletRigidBodyNode(name)
        node.addShape(shape)
        node.setMass(0.0)
        node.setFriction(friction)
        node.setRestitution(0.08)

        np = scene.attachNewNode(node)
        np.setPos(p)
        self.world.attachRigidBody(node)
        self._rigid_bodies[node] = np
        return np

    def attach_rigid_body(self, node: BulletRigidBodyNode, body_np: NodePath) -> None:
        """Register and attach a rigid body node to the BulletWorld."""
        if node not in self._rigid_bodies:
            self._rigid_bodies[node] = body_np
        self.world.attachRigidBody(node)

    def attach_constraint(self, constraint: object, disable_linked_collisions: bool = True) -> None:
        """Attach a Bullet constraint to the world."""
        self.world.attachConstraint(constraint, bool(disable_linked_collisions))
        if constraint not in self._constraints:
            self._constraints.append(constraint)

    def remove_rigid_body(self, node: Optional[BulletRigidBodyNode]) -> None:
        """Safely detach and remove a BulletRigidBodyNode and its NodePath."""
        if node is None:
            return
        try:
            self.world.removeRigidBody(node)
        except Exception:
            pass
        np = self._rigid_bodies.pop(node, None)
        if np is not None:
            try:
                if not np.isEmpty():
                    np.removeNode()
            except Exception:
                pass

    def remove_constraint(self, constraint: Optional[object]) -> None:
        """Safely detach and remove a Bullet constraint."""
        if constraint is None:
            return
        try:
            self.world.removeConstraint(constraint)
        except Exception:
            pass
        if constraint in self._constraints:
            self._constraints.remove(constraint)

    def destroy(self) -> None:
        """Tear down all constraints, rigid bodies, and the ground plane."""
        for c in list(self._constraints):
            self.remove_constraint(c)
        self._constraints.clear()

        for node in list(self._rigid_bodies.keys()):
            self.remove_rigid_body(node)
        self._rigid_bodies.clear()


@dataclass(frozen=True)
class _PersonaStyle:
    archetype: str
    shirt_color: object
    pants_color: object
    shoe_color: object
    skin_color: object
    accent_color: object
    sleeve_color: Optional[object] = None
    forearm_sleeved: bool = False
    has_collar: bool = False
    has_badge: bool = False
    has_moustache: bool = False
    has_headband: bool = False
    has_lanyard: bool = False
    has_glasses: bool = False
    has_backpack: bool = False
    has_delivery_bag: bool = False
    has_medical_coat: bool = False
    has_hair_bun: bool = False


def _resolve_persona_style(persona: str) -> _PersonaStyle:
    """Map persona name/role string into one of the 4 Bengaluru commuter archetypes."""
    norm = re.sub(r"[^a-z0-9]+", " ", (persona or "Commuter").lower()).strip()
    tokens = set(norm.split())

    # 1. Hospital Emergency (check before IT so 'hospital'/'patient' never collides with 'it')
    if any(k in norm for k in ("ananya", "doctor", "hospital", "emergency", "medical", "patient")) or "dr" in tokens:
        return _PersonaStyle(
            archetype="hospital",
            shirt_color=color.rgb32(242, 246, 250),   # Crisp white doctor coat
            pants_color=color.rgb32(38, 52, 66),      # Dark clinical trousers
            shoe_color=color.rgb32(34, 38, 44),
            skin_color=color.rgb32(176, 130, 98),
            accent_color=color.rgb32(26, 152, 148),   # Teal hospital scrubs underneath
            sleeve_color=color.rgb32(242, 246, 250),
            forearm_sleeved=True,
            has_collar=True,
            has_medical_coat=True,
            has_hair_bun=("ananya" in norm),
        )

    # 2. Rushed Auto Driver
    if any(k in norm for k in ("ramesh", "auto", "rickshaw", "tuk")):
        return _PersonaStyle(
            archetype="auto",
            shirt_color=color.rgb32(186, 154, 92),    # Classic Bengaluru khaki uniform
            pants_color=color.rgb32(42, 46, 54),      # Dark trousers
            shoe_color=color.rgb32(28, 24, 22),
            skin_color=color.rgb32(160, 112, 80),
            accent_color=color.rgb32(228, 188, 72),   # Brass/gold pocket badge
            has_collar=True,
            has_badge=True,
            has_moustache=True,
            has_headband=True,
        )

    # 3. Late IT Commuter
    if "it" in tokens or any(k in norm for k in ("karthik", "tech", "software", "employee", "corp", "engineer")):
        return _PersonaStyle(
            archetype="it",
            shirt_color=color.rgb32(70, 140, 204),    # Crisp sky-blue collared tech shirt
            pants_color=color.rgb32(36, 48, 74),      # Navy chinos
            shoe_color=color.rgb32(58, 38, 26),
            skin_color=color.rgb32(180, 134, 100),
            accent_color=color.rgb32(236, 242, 248),
            has_collar=True,
            has_lanyard=True,
            has_glasses=True,
            has_backpack=True,
        )

    # 4. No-Helmet Delivery Rider
    if any(k in norm for k in ("imran", "delivery", "rider", "courier", "swiggy", "zomato", "zepto")):
        return _PersonaStyle(
            archetype="delivery",
            shirt_color=color.rgb32(236, 78, 26),     # High-vis orange-red delivery jacket
            pants_color=color.rgb32(34, 40, 52),      # Dark riding trousers
            shoe_color=color.rgb32(222, 226, 232),
            skin_color=color.rgb32(166, 118, 86),
            accent_color=color.rgb32(240, 244, 250),  # Reflective silver stripes
            sleeve_color=color.rgb32(236, 78, 26),
            forearm_sleeved=True,
            has_delivery_bag=True,
        )

    return _PersonaStyle(
        archetype="generic",
        shirt_color=color.rgb32(144, 64, 66),
        pants_color=color.rgb32(46, 50, 58),
        shoe_color=color.rgb32(34, 34, 38),
        skin_color=color.rgb32(168, 120, 88),
        accent_color=color.rgb32(214, 196, 170),
        has_collar=True,
    )


class ArticulatedNPC:
    """
    10-limb articulated Bengaluru commuter NPC with procedural kinematic animation
    and dynamic Panda3D Bullet ragdoll switching.

    Limbs:
      `torso`, `head`,
      `upper_arm_l`, `lower_arm_l`, `upper_arm_r`, `lower_arm_r`,
      `upper_leg_l`, `lower_leg_l`, `upper_leg_r`, `lower_leg_r`
    """

    # Segment dimensions (meters)
    TORSO_H = 0.56
    TORSO_W = 0.40
    TORSO_D = 0.22
    HEAD_R = 0.115
    UPPER_ARM_L = 0.28
    UPPER_ARM_R = 0.048
    LOWER_ARM_L = 0.27
    LOWER_ARM_R = 0.042
    UPPER_LEG_L = 0.42
    UPPER_LEG_R = 0.068
    LOWER_LEG_L = 0.42
    LOWER_LEG_R = 0.055

    LIMB_MASSES: Dict[str, float] = {
        "torso": 25.0,
        "head": 5.0,
        "upper_arm_l": 3.0,
        "lower_arm_l": 2.2,
        "upper_arm_r": 3.0,
        "lower_arm_r": 2.2,
        "upper_leg_l": 6.0,
        "lower_leg_l": 4.2,
        "upper_leg_r": 6.0,
        "lower_leg_r": 4.2,
    }

    def __init__(
        self,
        physics_manager: PhysicsWorldManager,
        position: Vec3,
        look_at_pos: Vec3,
        persona: str = "Commuter",
        has_helmet: bool = False,
    ) -> None:
        self.physics_manager = physics_manager
        self.persona = persona
        self.has_helmet = bool(has_helmet)
        self.style = _resolve_persona_style(persona)

        self.state: str = "ARGUING"
        self.anger: int = 45
        self.is_ragdoll: bool = False
        self._destroyed: bool = False
        self._anim_time: float = random.uniform(0.0, 6.28)
        self._bodies_attached: bool = False

        # Compute horizontal yaw so local +Z faces look_at_pos
        pos_v = _to_p3d_vec3(position)
        look_v = _to_p3d_vec3(look_at_pos)
        dx = look_v.x - pos_v.x
        dz = look_v.z - pos_v.z
        yaw_deg = math.degrees(math.atan2(dx, dz)) if (abs(dx) > 1e-4 or abs(dz) > 1e-4) else 0.0

        # Root entity (uniform scale 1 so child limb world transforms have zero shear)
        self.root = Entity(parent=scene, position=Vec3(pos_v.x, pos_v.y, pos_v.z), scale=1)
        self.root.setQuat(_quat_from_axis_angle(yaw_deg, P3DVec3(0.0, 1.0, 0.0)))

        # Build kinematic pivot hierarchy + 10 limb center entities
        self._all_entities: List[Entity] = [self.root]
        self._build_visual_rig()

        # Build Bullet rigid bodies & joint constraints (kept detached until ragdoll triggers)
        self._rigid_bodies: Dict[str, BulletRigidBodyNode] = {}
        self._body_nps: Dict[str, NodePath] = {}
        self._constraints: List[object] = []
        self._build_bullet_ragdoll()

        # Smoothed kinematic joint angles for fluid state transitions
        self._joint_angles: Dict[str, float] = {
            "torso_pitch": 0.0,
            "torso_yaw": 0.0,
            "torso_roll": 0.0,
            "head_pitch": 0.0,
            "head_yaw": 0.0,
            "sh_l_x": 0.0,
            "sh_l_z": 6.0,
            "el_l_x": 20.0,
            "sh_r_x": 0.0,
            "sh_r_z": -6.0,
            "el_r_x": 20.0,
            "hip_l_x": 0.0,
            "knee_l_x": 0.0,
            "hip_r_x": 0.0,
            "knee_r_x": 0.0,
        }

    # ------------------------------------------------------------------
    # Visual & Kinematic Rig Construction
    # ------------------------------------------------------------------
    def _reg(self, ent: Entity) -> Entity:
        self._all_entities.append(ent)
        return ent

    def _add_part(self, parent: Entity, model: str, col: object, pos: Vec3, scale: Vec3, rot: Vec3 = Vec3(0, 0, 0)) -> Entity:
        return self._reg(
            Entity(
                parent=parent,
                model=model,
                color=col,
                position=pos,
                rotation=rot,
                scale=scale,
            )
        )

    def _add_red_cross(self, parent: Entity, pos: Vec3, bar_len: float, bar_w: float, depth: float) -> None:
        """Attach a crisp red medical cross emblem onto a backing surface."""
        cross_red = color.rgb32(216, 32, 42)
        self._add_part(parent, "cube", cross_red, pos, Vec3(bar_w, bar_len, depth))
        self._add_part(parent, "cube", cross_red, pos, Vec3(bar_len, bar_w, depth))

    def _build_visual_rig(self) -> None:
        s = self.style

        # Pivot hierarchy (all scale=1)
        # Torso pivot sits near pelvis/waist (y = 0.84), torso center at y = 1.12
        self._torso_pivot = self._reg(Entity(parent=self.root, position=Vec3(0.0, 0.84, 0.0), scale=1))
        self.torso = self._reg(Entity(parent=self._torso_pivot, position=Vec3(0.0, 0.28, 0.0), scale=1))

        # Torso base mesh + belt/buckle
        self._add_part(self.torso, "cube", s.shirt_color, Vec3(0.0, 0.0, 0.0), Vec3(self.TORSO_W, self.TORSO_H, self.TORSO_D))
        self._add_part(
            self.torso,
            "cube",
            color.rgb32(28, 26, 26),
            Vec3(0.0, -self.TORSO_H * 0.44, 0.0),
            Vec3(self.TORSO_W * 1.02, 0.055, self.TORSO_D * 1.04),
        )
        self._add_part(
            self.torso,
            "cube",
            color.rgb32(195, 170, 90),
            Vec3(0.0, -self.TORSO_H * 0.44, self.TORSO_D * 0.53),
            Vec3(0.06, 0.045, 0.02),
        )

        if s.has_collar:
            collar_col = s.accent_color if not s.has_badge else color.rgb32(166, 134, 74)
            self._add_part(
                self.torso,
                "cube",
                collar_col,
                Vec3(0.0, self.TORSO_H * 0.46, self.TORSO_D * 0.12),
                Vec3(0.19, 0.055, 0.16),
            )

        # Archetype-specific torso details
        if s.has_badge:
            # Khaki auto-driver pocket, button placket, and brass union badge
            self._add_part(self.torso, "cube", color.rgb32(162, 130, 72), Vec3(0.0, 0.02, self.TORSO_D * 0.505), Vec3(0.032, 0.36, 0.01))
            self._add_part(self.torso, "cube", color.rgb32(166, 136, 76), Vec3(0.105, 0.09, self.TORSO_D * 0.51), Vec3(0.095, 0.10, 0.014))
            self._add_part(self.torso, "cube", s.accent_color, Vec3(0.105, 0.115, self.TORSO_D * 0.545), Vec3(0.072, 0.042, 0.014))

        if s.has_lanyard:
            # Blue corporate ID lanyard straps + smartcard badge on chest
            lanyard_blue = color.rgb32(22, 86, 186)
            self._add_part(self.torso, "cube", lanyard_blue, Vec3(-0.038, 0.165, self.TORSO_D * 0.515), Vec3(0.018, 0.21, 0.01), Vec3(0, 0, 17))
            self._add_part(self.torso, "cube", lanyard_blue, Vec3(0.038, 0.165, self.TORSO_D * 0.515), Vec3(0.018, 0.21, 0.01), Vec3(0, 0, -17))
            self._add_part(self.torso, "cube", color.rgb32(198, 204, 214), Vec3(0.0, 0.058, self.TORSO_D * 0.525), Vec3(0.024, 0.022, 0.012))
            self._add_part(self.torso, "cube", color.rgb32(246, 248, 252), Vec3(0.0, 0.002, self.TORSO_D * 0.53), Vec3(0.068, 0.094, 0.012))
            self._add_part(self.torso, "cube", lanyard_blue, Vec3(0.0, 0.034, self.TORSO_D * 0.542), Vec3(0.060, 0.020, 0.008))

        if s.has_backpack:
            # Dark-grey 3D laptop backpack attached to torso + front shoulder straps
            self._add_part(self.torso, "cube", color.rgb32(46, 50, 58), Vec3(0.0, 0.02, -0.185), Vec3(0.32, 0.40, 0.15))
            self._add_part(self.torso, "cube", color.rgb32(68, 74, 86), Vec3(0.0, -0.05, -0.265), Vec3(0.26, 0.22, 0.035))
            self._add_part(self.torso, "cube", color.rgb32(150, 158, 170), Vec3(0.0, 0.03, -0.285), Vec3(0.22, 0.012, 0.008))
            self._add_part(self.torso, "cube", color.rgb32(34, 38, 44), Vec3(0.0, 0.24, -0.175), Vec3(0.10, 0.035, 0.04))
            for sx in (-0.125, 0.125):
                self._add_part(self.torso, "cube", color.rgb32(40, 44, 52), Vec3(sx, 0.07, self.TORSO_D * 0.515), Vec3(0.044, 0.34, 0.014))

        if s.has_delivery_bag:
            # High-vis reflective silver stripes + oversized thermal delivery bag on back
            self._add_part(self.torso, "cube", s.accent_color, Vec3(0.0, -0.04, 0.0), Vec3(self.TORSO_W * 1.04, 0.048, self.TORSO_D * 1.06))
            self._add_part(self.torso, "cube", s.accent_color, Vec3(0.0, 0.14, 0.0), Vec3(self.TORSO_W * 1.03, 0.036, self.TORSO_D * 1.05))
            for sx in (-0.13, 0.13):
                self._add_part(self.torso, "cube", color.rgb32(32, 34, 40), Vec3(sx, 0.07, self.TORSO_D * 0.52), Vec3(0.042, 0.35, 0.014))
            self._add_part(self.torso, "cube", color.rgb32(218, 56, 22), Vec3(0.0, 0.03, -0.24), Vec3(0.38, 0.44, 0.26))
            self._add_part(self.torso, "cube", color.rgb32(30, 32, 38), Vec3(0.0, 0.255, -0.24), Vec3(0.39, 0.048, 0.27))
            self._add_part(self.torso, "cube", s.accent_color, Vec3(0.0, 0.02, -0.374), Vec3(0.34, 0.048, 0.012))

        if s.has_medical_coat:
            # Teal inner scrub strip, doctor coat lapels, stethoscope, red cross emblem & medical kit
            self._add_part(self.torso, "cube", s.accent_color, Vec3(0.0, 0.04, self.TORSO_D * 0.506), Vec3(0.095, 0.44, 0.012))
            self._add_part(self.torso, "cube", color.rgb32(228, 234, 242), Vec3(-0.072, 0.12, self.TORSO_D * 0.512), Vec3(0.048, 0.28, 0.012), Vec3(0, 0, -10))
            self._add_part(self.torso, "cube", color.rgb32(228, 234, 242), Vec3(0.072, 0.12, self.TORSO_D * 0.512), Vec3(0.048, 0.28, 0.012), Vec3(0, 0, 10))
            # Stethoscope around neck
            self._add_part(self.torso, "cube", color.rgb32(36, 40, 48), Vec3(-0.055, 0.20, self.TORSO_D * 0.522), Vec3(0.016, 0.16, 0.012), Vec3(0, 0, -8))
            self._add_part(self.torso, "cube", color.rgb32(36, 40, 48), Vec3(0.055, 0.20, self.TORSO_D * 0.522), Vec3(0.016, 0.16, 0.012), Vec3(0, 0, 8))
            self._add_part(self.torso, "sphere", color.rgb32(198, 204, 212), Vec3(-0.045, 0.10, self.TORSO_D * 0.532), Vec3(0.032, 0.032, 0.016))
            # Chest red medical cross badge
            self._add_part(self.torso, "cube", color.rgb32(252, 252, 252), Vec3(0.115, 0.11, self.TORSO_D * 0.522), Vec3(0.082, 0.082, 0.012))
            self._add_red_cross(self.torso, Vec3(0.115, 0.11, self.TORSO_D * 0.532), bar_len=0.058, bar_w=0.020, depth=0.010)
            # Compact emergency medical kit bag on back with red cross emblem
            self._add_part(self.torso, "cube", color.rgb32(236, 242, 248), Vec3(0.0, -0.02, -0.165), Vec3(0.28, 0.25, 0.11))
            self._add_part(self.torso, "cube", s.accent_color, Vec3(0.0, 0.115, -0.165), Vec3(0.285, 0.03, 0.115))
            self._add_red_cross(self.torso, Vec3(0.0, -0.02, -0.224), bar_len=0.11, bar_w=0.036, depth=0.012)

        # Neck & Head (neck pivot at torso top y = +0.29 relative to torso center -> world y = 1.41)
        self._neck_pivot = self._reg(Entity(parent=self.torso, position=Vec3(0.0, 0.29, 0.0), scale=1))
        self.head = self._reg(Entity(parent=self._neck_pivot, position=Vec3(0.0, 0.14, 0.0), scale=1))

        self._add_part(self.head, "cube", s.skin_color, Vec3(0.0, -0.12, 0.0), Vec3(0.09, 0.08, 0.09))
        self._add_part(self.head, "sphere", s.skin_color, Vec3(0.0, 0.0, 0.0), Vec3(0.21, 0.24, 0.22))

        # Eyes facing +Z
        for ex in (-0.042, 0.042):
            self._add_part(self.head, "sphere", color.rgb32(24, 22, 22), Vec3(ex, 0.02, 0.095), Vec3(0.024, 0.024, 0.02))

        if s.has_moustache:
            self._add_part(self.head, "cube", color.rgb32(26, 22, 20), Vec3(0.0, -0.030, 0.106), Vec3(0.086, 0.020, 0.020))

        if s.has_glasses:
            frame_col = color.rgb32(20, 24, 30)
            for ex in (-0.042, 0.042):
                self._add_part(self.head, "cube", frame_col, Vec3(ex, 0.02, 0.108), Vec3(0.052, 0.032, 0.012))
            self._add_part(self.head, "cube", frame_col, Vec3(0.0, 0.025, 0.108), Vec3(0.036, 0.01, 0.01))
            for tx in (-0.104, 0.104):
                self._add_part(self.head, "cube", frame_col, Vec3(tx, 0.022, 0.055), Vec3(0.010, 0.010, 0.10))

        if self.has_helmet:
            # Commuter helmet shell + reflective top stripe + dark visor
            self._add_part(self.head, "sphere", color.rgb32(34, 38, 46), Vec3(0.0, 0.025, -0.005), Vec3(0.265, 0.275, 0.275))
            self._add_part(self.head, "cube", color.rgb32(220, 226, 232), Vec3(0.0, 0.125, 0.0), Vec3(0.05, 0.03, 0.26))
            self._add_part(self.head, "cube", color.rgb32(18, 22, 30), Vec3(0.0, 0.02, 0.122), Vec3(0.18, 0.075, 0.045))
        else:
            # Bare head with dark hair cap (+ archetype headband or bun)
            self._add_part(self.head, "sphere", color.rgb32(26, 22, 20), Vec3(0.0, 0.048, -0.015), Vec3(0.215, 0.19, 0.22))
            if s.has_headband:
                self._add_part(self.head, "cube", color.rgb32(214, 168, 44), Vec3(0.0, 0.068, 0.0), Vec3(0.220, 0.030, 0.222))
                self._add_part(self.head, "cube", color.rgb32(198, 46, 42), Vec3(0.095, 0.068, 0.045), Vec3(0.035, 0.032, 0.045))
            if s.has_hair_bun:
                self._add_part(self.head, "sphere", color.rgb32(26, 22, 20), Vec3(0.0, 0.02, -0.115), Vec3(0.095, 0.095, 0.09))

        # Arms (Left at x = -0.26, Right at x = +0.26; shoulder y = +0.23 from torso center -> world y = 1.35)
        self._sh_l_pivot, self.upper_arm_l, self._el_l_pivot, self.lower_arm_l = self._build_arm(-0.26)
        self._sh_r_pivot, self.upper_arm_r, self._el_r_pivot, self.lower_arm_r = self._build_arm(+0.26)

        # Legs (Left at x = -0.11, Right at x = +0.11; hip y = -0.28 from torso center -> world y = 0.84)
        self._hip_l_pivot, self.upper_leg_l, self._knee_l_pivot, self.lower_leg_l = self._build_leg(-0.11)
        self._hip_r_pivot, self.upper_leg_r, self._knee_r_pivot, self.lower_leg_r = self._build_leg(+0.11)

        self._limb_entities: Dict[str, Entity] = {
            "torso": self.torso,
            "head": self.head,
            "upper_arm_l": self.upper_arm_l,
            "lower_arm_l": self.lower_arm_l,
            "upper_arm_r": self.upper_arm_r,
            "lower_arm_r": self.lower_arm_r,
            "upper_leg_l": self.upper_leg_l,
            "lower_leg_l": self.lower_leg_l,
            "upper_leg_r": self.upper_leg_r,
            "lower_leg_r": self.lower_leg_r,
        }

    def _build_arm(self, x_offset: float) -> Tuple[Entity, Entity, Entity, Entity]:
        s = self.style
        sh_pivot = self._reg(Entity(parent=self.torso, position=Vec3(x_offset, 0.23, 0.0), scale=1))
        upper_arm = self._reg(
            Entity(parent=sh_pivot, position=Vec3(0.0, -self.UPPER_ARM_L * 0.5, 0.0), scale=1)
        )
        sleeve_col = s.sleeve_color if s.sleeve_color is not None else s.shirt_color
        self._add_part(upper_arm, "cube", sleeve_col, Vec3(0.0, 0.0, 0.0), Vec3(0.105, self.UPPER_ARM_L, 0.105))
        self._add_part(upper_arm, "sphere", sleeve_col, Vec3(0.0, self.UPPER_ARM_L * 0.45, 0.0), Vec3(0.11, 0.11, 0.11))

        el_pivot = self._reg(
            Entity(parent=upper_arm, position=Vec3(0.0, -self.UPPER_ARM_L * 0.5, 0.0), scale=1)
        )
        lower_arm = self._reg(
            Entity(parent=el_pivot, position=Vec3(0.0, -self.LOWER_ARM_L * 0.5, 0.0), scale=1)
        )
        forearm_color = sleeve_col if s.forearm_sleeved else s.skin_color
        self._add_part(
            lower_arm,
            "cube",
            forearm_color,
            Vec3(0.0, 0.025, 0.0),
            Vec3(0.085, self.LOWER_ARM_L * 0.82, 0.085),
        )
        self._add_part(
            lower_arm,
            "sphere",
            s.skin_color,
            Vec3(0.0, -self.LOWER_ARM_L * 0.42, 0.01),
            Vec3(0.08, 0.09, 0.075),
        )
        return sh_pivot, upper_arm, el_pivot, lower_arm

    def _build_leg(self, x_offset: float) -> Tuple[Entity, Entity, Entity, Entity]:
        s = self.style
        hip_pivot = self._reg(Entity(parent=self.torso, position=Vec3(x_offset, -0.28, 0.0), scale=1))
        upper_leg = self._reg(
            Entity(parent=hip_pivot, position=Vec3(0.0, -self.UPPER_LEG_L * 0.5, 0.0), scale=1)
        )
        self._add_part(upper_leg, "cube", s.pants_color, Vec3(0.0, 0.0, 0.0), Vec3(0.145, self.UPPER_LEG_L, 0.15))

        knee_pivot = self._reg(
            Entity(parent=upper_leg, position=Vec3(0.0, -self.UPPER_LEG_L * 0.5, 0.0), scale=1)
        )
        lower_leg = self._reg(
            Entity(parent=knee_pivot, position=Vec3(0.0, -self.LOWER_LEG_L * 0.5, 0.0), scale=1)
        )
        self._add_part(
            lower_leg,
            "cube",
            s.pants_color,
            Vec3(0.0, 0.03, 0.0),
            Vec3(0.12, self.LOWER_LEG_L * 0.86, 0.125),
        )
        self._add_part(
            lower_leg,
            "cube",
            s.shoe_color,
            Vec3(0.0, -self.LOWER_LEG_L * 0.43, 0.045),
            Vec3(0.115, 0.07, 0.21),
        )
        return hip_pivot, upper_leg, knee_pivot, lower_leg

    # ------------------------------------------------------------------
    # Bullet Ragdoll Construction
    # ------------------------------------------------------------------
    def _make_limb_body(self, name: str, shape: object, mass: float) -> BulletRigidBodyNode:
        node = BulletRigidBodyNode(f"NPC_{name}_{id(self)}")
        node.addShape(shape)
        node.setMass(mass)
        node.setKinematic(True)
        node.setLinearDamping(0.18)
        node.setAngularDamping(0.50)
        node.setFriction(0.75)
        node.setRestitution(0.05)
        node.setDeactivationTime(0.8)
        node.setLinearSleepThreshold(0.35)
        node.setAngularSleepThreshold(0.45)

        np = scene.attachNewNode(node)
        self._rigid_bodies[name] = node
        self._body_nps[name] = np
        return node

    def _build_bullet_ragdoll(self) -> None:
        # 10 rigid bodies (shapes slightly inset for clean joint clearance)
        torso = self._make_limb_body(
            "torso",
            BulletBoxShape(P3DVec3(0.19, 0.26, 0.105)),
            self.LIMB_MASSES["torso"],
        )
        head = self._make_limb_body(
            "head",
            BulletSphereShape(self.HEAD_R),
            self.LIMB_MASSES["head"],
        )

        ua_l = self._make_limb_body(
            "upper_arm_l",
            BulletCapsuleShape(self.UPPER_ARM_R, 0.16, YUp),
            self.LIMB_MASSES["upper_arm_l"],
        )
        la_l = self._make_limb_body(
            "lower_arm_l",
            BulletCapsuleShape(self.LOWER_ARM_R, 0.16, YUp),
            self.LIMB_MASSES["lower_arm_l"],
        )
        ua_r = self._make_limb_body(
            "upper_arm_r",
            BulletCapsuleShape(self.UPPER_ARM_R, 0.16, YUp),
            self.LIMB_MASSES["upper_arm_r"],
        )
        la_r = self._make_limb_body(
            "lower_arm_r",
            BulletCapsuleShape(self.LOWER_ARM_R, 0.16, YUp),
            self.LIMB_MASSES["lower_arm_r"],
        )

        ul_l = self._make_limb_body(
            "upper_leg_l",
            BulletCapsuleShape(self.UPPER_LEG_R, 0.25, YUp),
            self.LIMB_MASSES["upper_leg_l"],
        )
        ll_l = self._make_limb_body(
            "lower_leg_l",
            BulletCapsuleShape(self.LOWER_LEG_R, 0.28, YUp),
            self.LIMB_MASSES["lower_leg_l"],
        )
        ul_r = self._make_limb_body(
            "upper_leg_r",
            BulletCapsuleShape(self.UPPER_LEG_R, 0.25, YUp),
            self.LIMB_MASSES["upper_leg_r"],
        )
        ll_r = self._make_limb_body(
            "lower_leg_r",
            BulletCapsuleShape(self.LOWER_LEG_R, 0.28, YUp),
            self.LIMB_MASSES["lower_leg_r"],
        )

        # Cone-twist twist axis in Bullet is local +X.
        q_up = _quat_from_axis_angle(90.0, P3DVec3(0.0, 0.0, 1.0))      # +X -> +Y
        q_down = _quat_from_axis_angle(-90.0, P3DVec3(0.0, 0.0, 1.0))   # +X -> -Y

        # Neck (torso -> head)
        neck = BulletConeTwistConstraint(
            torso,
            head,
            _make_transform(Point3(0.0, 0.29, 0.0), q_up),
            _make_transform(Point3(0.0, -0.14, 0.0), q_up),
        )
        neck.setLimit(35.0, 35.0, 45.0)
        self._constraints.append(neck)

        # Shoulders (torso -> upper arms)
        for x_off, ua in ((-0.26, ua_l), (0.26, ua_r)):
            sh = BulletConeTwistConstraint(
                torso,
                ua,
                _make_transform(Point3(x_off, 0.23, 0.0), q_down),
                _make_transform(Point3(0.0, self.UPPER_ARM_L * 0.5, 0.0), q_down),
            )
            sh.setLimit(85.0, 75.0, 50.0)
            self._constraints.append(sh)

        # Elbows (upper arm -> lower arm, bend forward toward +Z via axis -X)
        for ua, la in ((ua_l, la_l), (ua_r, la_r)):
            elbow = BulletHingeConstraint(
                ua,
                la,
                Point3(0.0, -self.UPPER_ARM_L * 0.5, 0.0),
                Point3(0.0, self.LOWER_ARM_L * 0.5, 0.0),
                P3DVec3(-1.0, 0.0, 0.0),
                P3DVec3(-1.0, 0.0, 0.0),
                True,
            )
            elbow.setLimit(0.0, 120.0, 0.9, 0.3, 1.0)
            self._constraints.append(elbow)

        # Hips (torso -> upper legs)
        for x_off, ul in ((-0.11, ul_l), (0.11, ul_r)):
            hip = BulletConeTwistConstraint(
                torso,
                ul,
                _make_transform(Point3(x_off, -0.28, 0.0), q_down),
                _make_transform(Point3(0.0, self.UPPER_LEG_L * 0.5, 0.0), q_down),
            )
            hip.setLimit(60.0, 40.0, 30.0)
            self._constraints.append(hip)

        # Knees (upper leg -> lower leg, bend backward toward -Z via axis +X)
        for ul, ll in ((ul_l, ll_l), (ul_r, ll_r)):
            knee = BulletHingeConstraint(
                ul,
                ll,
                Point3(0.0, -self.UPPER_LEG_L * 0.5, 0.0),
                Point3(0.0, self.LOWER_LEG_L * 0.5, 0.0),
                P3DVec3(1.0, 0.0, 0.0),
                P3DVec3(1.0, 0.0, 0.0),
                True,
            )
            knee.setLimit(0.0, 125.0, 0.9, 0.3, 1.0)
            self._constraints.append(knee)

    # ------------------------------------------------------------------
    # State & Ragdoll Controls
    # ------------------------------------------------------------------
    def set_anger(self, anger: int) -> None:
        """Update procedural agitation level (0..100)."""
        self.anger = int(_clamp(anger, 0, 100))

    def set_state(self, state: str) -> None:
        """Set kinematic animation state: 'WALKING', 'ARGUING', or 'CALMED'."""
        if state in ("WALKING", "ARGUING", "CALMED"):
            self.state = state

    def trigger_ragdoll(
        self,
        impulse_dir: Optional[Vec3] = None,
        force: float = 18.0,
    ) -> None:
        """
        Switch NPC from procedural kinematic mode to active Bullet ragdoll physics.
        Applies dynamic lunge/knockback impulse + torque without snapping to origin.
        """
        if self._destroyed or self.is_ragdoll:
            return
        self.is_ragdoll = True

        # Capture every limb's current world transform relative to `scene`,
        # reparent visual limb to `scene`, and initialize Bullet rigid body transforms.
        for name, limb in self._limb_entities.items():
            world_pos = limb.getPos(scene)
            world_quat = limb.getQuat(scene)

            limb.parent = scene
            limb.setPos(world_pos)
            limb.setQuat(world_quat)

            body_np = self._body_nps[name]
            node = self._rigid_bodies[name]

            p3d_pos = Point3(float(world_pos.x), float(world_pos.y), float(world_pos.z))
            p3d_quat = P3DQuat(world_quat)

            node.setKinematic(False)
            node.setMass(self.LIMB_MASSES[name])
            body_np.setPos(scene, p3d_pos)
            body_np.setQuat(scene, p3d_quat)
            node.setTransform(_make_transform(p3d_pos, p3d_quat))
            node.setTransformDirty()

            self.physics_manager.attach_rigid_body(node, body_np)
            node.setLinearVelocity(P3DVec3(0.0, 0.0, 0.0))
            node.setAngularVelocity(P3DVec3(0.0, 0.0, 0.0))
            node.setActive(True)

        for constraint in self._constraints:
            self.physics_manager.attach_constraint(constraint, True)
        self._bodies_attached = True

        root_quat = self.root.getQuat(scene)
        fwd = root_quat.xform(P3DVec3(0.0, 0.0, 1.0))
        right = root_quat.xform(P3DVec3(1.0, 0.0, 0.0))
        f = float(force)

        torso_node = self._rigid_bodies["torso"]
        head_node = self._rigid_bodies["head"]

        if impulse_dir is None:
            # 100% anger street scuffle: NPC lunges forward/sideways and tumbles
            side_jitter = random.uniform(-0.38, 0.38)
            dir_v = P3DVec3(
                fwd.x + right.x * side_jitter,
                0.44,
                fwd.z + right.z * side_jitter,
            )
            dir_v.normalize()
            torso_node.applyCentralImpulse(dir_v * (f * 3.8))
            head_node.applyCentralImpulse(dir_v * (f * 0.85))
            self._rigid_bodies["lower_arm_r"].applyCentralImpulse((dir_v + right * 0.5) * (f * 0.55))
            self._rigid_bodies["lower_arm_l"].applyCentralImpulse((dir_v - right * 0.5) * (f * 0.55))
            torso_node.applyTorqueImpulse(
                P3DVec3(random.uniform(-9.0, 9.0), random.uniform(-14.0, 14.0), random.uniform(-9.0, 9.0))
            )
        else:
            # Vehicle collision / directional knockback
            dir_v = _to_p3d_vec3(impulse_dir)
            if dir_v.lengthSquared() < 1e-6:
                dir_v = P3DVec3(-fwd.x, 0.35, -fwd.z)
            dir_v.normalize()
            dir_v.y = max(dir_v.y, 0.30)
            dir_v.normalize()
            torso_node.applyCentralImpulse(dir_v * (f * 4.8))
            head_node.applyCentralImpulse(dir_v * (f * 1.05))
            self._rigid_bodies["upper_leg_l"].applyCentralImpulse(dir_v * (f * 0.45))
            self._rigid_bodies["upper_leg_r"].applyCentralImpulse(dir_v * (f * 0.45))
            torso_node.applyTorqueImpulse(
                P3DVec3(random.uniform(-8.0, 8.0), random.uniform(-12.0, 12.0), random.uniform(-8.0, 8.0))
            )

    # ------------------------------------------------------------------
    # Frame Update
    # ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """Sync ragdoll transforms from Bullet or drive procedural kinematic animation."""
        if self._destroyed:
            return

        if self.is_ragdoll:
            for name, limb in self._limb_entities.items():
                body_np = self._body_nps[name]
                limb.setPos(body_np.getPos(scene))
                limb.setQuat(body_np.getQuat(scene))
            return

        dt = min(max(float(dt), 0.0), 0.05)
        self._anim_time += dt
        t = self._anim_time
        # Frame-rate independent exponential smoothing for 60 FPS fluidity
        blend = 1.0 - math.exp(-10.5 * dt) if dt > 0.0 else 0.0

        targets = {
            "torso_pitch": 0.0,
            "torso_yaw": 0.0,
            "torso_roll": 0.0,
            "head_pitch": 0.0,
            "head_yaw": 0.0,
            "sh_l_x": 0.0,
            "sh_l_z": 6.0,
            "el_l_x": 16.0,
            "sh_r_x": 0.0,
            "sh_r_z": -6.0,
            "el_r_x": 16.0,
            "hip_l_x": 0.0,
            "knee_l_x": 0.0,
            "hip_r_x": 0.0,
            "knee_r_x": 0.0,
        }
        bob_y = 0.0

        if self.state == "WALKING":
            stride = math.sin(t * 5.2)
            bob_y = abs(math.sin(t * 5.2)) * 0.035
            targets["torso_pitch"] = 5.0
            targets["hip_l_x"] = stride * 28.0
            targets["hip_r_x"] = -stride * 28.0
            targets["knee_l_x"] = max(0.0, -stride * 38.0)
            targets["knee_r_x"] = max(0.0, stride * 38.0)
            targets["sh_l_x"] = -stride * 22.0
            targets["sh_r_x"] = stride * 22.0
            targets["el_l_x"] = 22.0
            targets["el_r_x"] = 22.0

        elif self.state == "ARGUING":
            intensity = 0.25 + 0.75 * (self.anger / 100.0)
            freq = 3.4 + 4.8 * intensity
            wave_a = math.sin(t * freq)
            wave_b = math.sin(t * freq * 1.37 + 1.1)

            bob_y = math.sin(t * freq * 2.0) * 0.014 * intensity
            targets["torso_pitch"] = 5.5 + 11.5 * intensity
            targets["torso_yaw"] = wave_a * 13.0 * intensity
            targets["torso_roll"] = wave_b * 5.5 * intensity

            # Right arm points/jabs aggressively; left arm gestures palms-up
            targets["sh_r_x"] = -(44.0 + 44.0 * intensity) + wave_a * 24.0 * intensity
            targets["sh_r_z"] = -10.0 - 12.0 * intensity
            targets["el_r_x"] = 32.0 + 38.0 * abs(wave_a) * intensity

            targets["sh_l_x"] = -(20.0 + 30.0 * intensity) + wave_b * 22.0 * intensity
            targets["sh_l_z"] = 14.0 + 13.0 * intensity
            targets["el_l_x"] = 52.0 + 26.0 * wave_b * intensity

            targets["head_yaw"] = -wave_a * 20.0 * intensity
            targets["head_pitch"] = -5.0 + math.sin(t * freq * 1.5) * 9.0 * intensity

            targets["hip_l_x"] = -5.0 - 3.0 * intensity
            targets["hip_r_x"] = 6.0 + 3.0 * intensity
            targets["knee_l_x"] = 9.0
            targets["knee_r_x"] = 7.0

        else:  # "CALMED"
            breath = math.sin(t * 2.1)
            nod = math.sin(t * 1.7)
            bob_y = breath * 0.006
            targets["torso_pitch"] = 2.5 + breath * 1.5
            targets["head_pitch"] = 7.0 + nod * 5.0
            targets["head_yaw"] = math.sin(t * 0.9) * 3.5
            targets["sh_l_x"] = -6.0
            targets["sh_r_x"] = -6.0
            targets["el_l_x"] = 22.0
            targets["el_r_x"] = 22.0

        for k, target_val in targets.items():
            self._joint_angles[k] = _lerp_angle(self._joint_angles[k], target_val, blend)

        a = self._joint_angles
        self._torso_pivot.setPos(0.0, 0.84 + bob_y, 0.0)
        self._torso_pivot.setQuat(
            _quat_from_axis_angle(a["torso_yaw"], P3DVec3(0.0, 1.0, 0.0))
            * _quat_from_axis_angle(a["torso_pitch"], P3DVec3(1.0, 0.0, 0.0))
            * _quat_from_axis_angle(a["torso_roll"], P3DVec3(0.0, 0.0, 1.0))
        )

        self._neck_pivot.setQuat(
            _quat_from_axis_angle(a["head_yaw"], P3DVec3(0.0, 1.0, 0.0))
            * _quat_from_axis_angle(a["head_pitch"], P3DVec3(1.0, 0.0, 0.0))
        )

        self._sh_l_pivot.setQuat(
            _quat_from_axis_angle(a["sh_l_x"], P3DVec3(1.0, 0.0, 0.0))
            * _quat_from_axis_angle(a["sh_l_z"], P3DVec3(0.0, 0.0, 1.0))
        )
        self._el_l_pivot.setQuat(_quat_from_axis_angle(a["el_l_x"], P3DVec3(-1.0, 0.0, 0.0)))

        self._sh_r_pivot.setQuat(
            _quat_from_axis_angle(a["sh_r_x"], P3DVec3(1.0, 0.0, 0.0))
            * _quat_from_axis_angle(a["sh_r_z"], P3DVec3(0.0, 0.0, 1.0))
        )
        self._el_r_pivot.setQuat(_quat_from_axis_angle(a["el_r_x"], P3DVec3(-1.0, 0.0, 0.0)))

        self._hip_l_pivot.setQuat(_quat_from_axis_angle(a["hip_l_x"], P3DVec3(1.0, 0.0, 0.0)))
        self._knee_l_pivot.setQuat(_quat_from_axis_angle(a["knee_l_x"], P3DVec3(1.0, 0.0, 0.0)))

        self._hip_r_pivot.setQuat(_quat_from_axis_angle(a["hip_r_x"], P3DVec3(1.0, 0.0, 0.0)))
        self._knee_r_pivot.setQuat(_quat_from_axis_angle(a["knee_r_x"], P3DVec3(1.0, 0.0, 0.0)))

    def get_world_position(self) -> Vec3:
        """Return torso world position in Ursina `scene` space."""
        if self._destroyed:
            return Vec3(0.0, 0.0, 0.0)
        p = self.torso.getPos(scene)
        return Vec3(p.x, p.y, p.z)

    def destroy(self) -> None:
        """Remove all Bullet constraints, rigid bodies, and destroy visual Entities."""
        if self._destroyed:
            return
        self._destroyed = True

        if self._bodies_attached:
            for constraint in self._constraints:
                self.physics_manager.remove_constraint(constraint)
            for node in self._rigid_bodies.values():
                self.physics_manager.remove_rigid_body(node)
            self._bodies_attached = False
        else:
            for np in self._body_nps.values():
                try:
                    if not np.isEmpty():
                        np.removeNode()
                except Exception:
                    pass

        self._constraints.clear()
        self._rigid_bodies.clear()
        self._body_nps.clear()

        for ent in reversed(self._all_entities):
            try:
                destroy(ent)
            except Exception:
                pass
        self._all_entities.clear()
        self._limb_entities.clear()


class ConstableViewmodel:
    """
    First-person Bengaluru Traffic Constable viewmodel parented to `camera`.
    Displays a uniformed arm holding an e-challan clipboard + pen in the bottom-right,
    plus a metallic chrome traffic whistle that animates toward the mouth when blown.
    """

    BASE_POS = Vec3(0.46, -0.34, 0.74)

    def __init__(self) -> None:
        self._destroyed = False
        self._idle_time = 0.0
        self._whistle_timer = 0.0
        self._whistle_duration = 0.58
        self._challan_timer = 0.0
        self._challan_duration = 0.82

        self.root = Entity(parent=camera, position=self.BASE_POS, scale=1)
        self._all_entities: List[Entity] = [self.root]

        self._build_clipboard_rig()
        self._build_whistle_rig()

    def _reg(self, ent: Entity) -> Entity:
        self._all_entities.append(ent)
        return ent

    def _add_part(self, parent: Entity, model: str, col: object, pos: Vec3, scale: Vec3, rot: Vec3 = Vec3(0, 0, 0)) -> Entity:
        return self._reg(
            Entity(
                parent=parent,
                model=model,
                color=col,
                position=pos,
                rotation=rot,
                scale=scale,
            )
        )

    def _build_clipboard_rig(self) -> None:
        self._clipboard_rest_quat = (
            _quat_from_axis_angle(20.0, P3DVec3(0.0, 1.0, 0.0))
            * _quat_from_axis_angle(22.0, P3DVec3(1.0, 0.0, 0.0))
            * _quat_from_axis_angle(-6.0, P3DVec3(0.0, 0.0, 1.0))
        )
        self.clipboard_pivot = self._reg(
            Entity(parent=self.root, position=Vec3(0.0, 0.0, 0.0), scale=1)
        )
        self.clipboard_pivot.setQuat(self._clipboard_rest_quat)

        # Bengaluru Traffic Police crisp white forearm sleeve, navy cuff & wristwatch
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(236, 240, 246),
            Vec3(0.11, -0.17, -0.16),
            Vec3(0.078, 0.075, 0.28),
            Vec3(18, -12, 10),
        )
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(24, 48, 104),
            Vec3(0.08, -0.12, -0.04),
            Vec3(0.082, 0.079, 0.03),
            Vec3(18, -12, 10),
        )
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(214, 178, 68),
            Vec3(0.072, -0.105, -0.025),
            Vec3(0.084, 0.080, 0.012),
            Vec3(18, -12, 10),
        )
        # Hand gripping bottom-right of clipboard
        self._add_part(
            self.clipboard_pivot,
            "sphere",
            color.rgb32(166, 118, 86),
            Vec3(0.06, -0.09, 0.02),
            Vec3(0.068, 0.062, 0.078),
        )

        # Dark slate-brown clipboard backing
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(66, 44, 30),
            Vec3(0.0, 0.02, 0.03),
            Vec3(0.24, 0.31, 0.014),
        )
        # White official e-challan paper sheet
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(246, 246, 244),
            Vec3(0.0, 0.012, 0.020),
            Vec3(0.205, 0.265, 0.006),
        )
        # Printed BTP header bar + gold BTP emblem square
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(24, 68, 152),
            Vec3(0.0, 0.115, 0.016),
            Vec3(0.185, 0.028, 0.004),
        )
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(226, 184, 64),
            Vec3(-0.072, 0.115, 0.014),
            Vec3(0.020, 0.018, 0.003),
        )
        # Printed form lines + fine box accent
        for row_y in (0.074, 0.042, 0.010, -0.022, -0.054):
            self._add_part(
                self.clipboard_pivot,
                "cube",
                color.rgb32(146, 154, 166),
                Vec3(-0.01, row_y, 0.016),
                Vec3(0.16, 0.007, 0.003),
            )
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(224, 232, 244),
            Vec3(-0.045, -0.090, 0.016),
            Vec3(0.088, 0.028, 0.003),
        )
        # Brushed steel top spring clip + clamp lever
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(188, 194, 202),
            Vec3(0.0, 0.162, 0.018),
            Vec3(0.088, 0.028, 0.016),
        )
        self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(142, 148, 158),
            Vec3(0.0, 0.174, 0.012),
            Vec3(0.046, 0.014, 0.010),
        )

        # Pen resting / scribbling on clipboard
        self._pen_rest_pos = Vec3(0.065, -0.02, 0.008)
        self.pen = self._add_part(
            self.clipboard_pivot,
            "cube",
            color.rgb32(22, 68, 168),
            self._pen_rest_pos,
            Vec3(0.014, 0.14, 0.014),
            Vec3(12, 0, -28),
        )
        self._add_part(self.pen, "cube", color.rgb32(214, 218, 224), Vec3(0.0, -0.52, 0.0), Vec3(0.7, 0.18, 0.7))
        self._add_part(self.pen, "cube", color.rgb32(214, 218, 224), Vec3(0.32, 0.20, 0.0), Vec3(0.35, 0.42, 0.35))

    def _build_whistle_rig(self) -> None:
        # Whistle rests near inner-left side of viewmodel, sweeps up toward center-bottom on blow
        self._whistle_rest_pos = Vec3(-0.20, 0.07, -0.03)
        self.whistle_pivot = self._reg(
            Entity(parent=self.root, position=self._whistle_rest_pos, scale=1)
        )

        # Constable hand/sleeve holding whistle
        self._add_part(
            self.whistle_pivot,
            "cube",
            color.rgb32(236, 240, 246),
            Vec3(-0.08, -0.14, -0.12),
            Vec3(0.068, 0.066, 0.22),
            Vec3(20, 15, -8),
        )
        self._add_part(
            self.whistle_pivot,
            "sphere",
            color.rgb32(166, 118, 86),
            Vec3(-0.02, -0.04, -0.01),
            Vec3(0.058, 0.054, 0.066),
        )

        # Metallic chrome pea-whistle body + polished side cheeks
        self._add_part(
            self.whistle_pivot,
            "sphere",
            color.rgb32(216, 224, 234),
            Vec3(0.0, 0.0, 0.02),
            Vec3(0.046, 0.050, 0.058),
        )
        self._add_part(
            self.whistle_pivot,
            "cube",
            color.rgb32(166, 174, 186),
            Vec3(0.0, 0.0, 0.02),
            Vec3(0.050, 0.032, 0.038),
        )
        # Whistle mouthpiece + dark acoustic fipple slot
        self._add_part(
            self.whistle_pivot,
            "cube",
            color.rgb32(198, 206, 216),
            Vec3(0.0, 0.012, -0.025),
            Vec3(0.024, 0.018, 0.055),
            Vec3(-12, 0, 0),
        )
        self._add_part(
            self.whistle_pivot,
            "cube",
            color.rgb32(24, 28, 34),
            Vec3(0.0, 0.022, -0.004),
            Vec3(0.018, 0.006, 0.016),
        )
        # Brass/gold lanyard ring + braided navy police cord
        self._add_part(
            self.whistle_pivot,
            "sphere",
            color.rgb32(224, 190, 92),
            Vec3(0.0, -0.01, 0.05),
            Vec3(0.020, 0.020, 0.020),
        )
        self._add_part(
            self.whistle_pivot,
            "cube",
            color.rgb32(24, 62, 138),
            Vec3(-0.02, -0.085, 0.04),
            Vec3(0.009, 0.15, 0.009),
            Vec3(0, 0, 15),
        )

    def play_whistle_anim(self) -> None:
        """Trigger smooth metallic traffic whistle animation toward center-bottom."""
        if self._destroyed:
            return
        self._whistle_timer = self._whistle_duration

    def play_challan_anim(self) -> None:
        """Trigger challan clipboard raise + pen scribble animation."""
        if self._destroyed:
            return
        self._challan_timer = self._challan_duration

    def update(self, dt: float, is_moving: bool = False) -> None:
        """Update idle sway, walking bob, whistle blow, and challan writing animations."""
        if self._destroyed:
            return
        dt = min(max(float(dt), 0.0), 0.05)
        self._idle_time += dt

        sway_freq = 7.2 if is_moving else 2.0
        sway_amp_x = 0.014 if is_moving else 0.004
        sway_amp_y = 0.016 if is_moving else 0.005

        bob_x = math.sin(self._idle_time * sway_freq * 0.5) * sway_amp_x
        bob_y = (
            abs(math.sin(self._idle_time * sway_freq)) * sway_amp_y
            if is_moving
            else math.sin(self._idle_time * sway_freq) * sway_amp_y
        )

        # Challan clipboard raise & pen scribble
        challan_p = 0.0
        if self._challan_timer > 0.0:
            self._challan_timer = max(0.0, self._challan_timer - dt)
            progress = 1.0 - (self._challan_timer / self._challan_duration)
            challan_p = max(0.0, math.sin(progress * math.pi)) ** 0.85
            scribble_x = math.sin(progress * math.pi * 7.0) * 0.024
            scribble_y = math.cos(progress * math.pi * 3.5) * 0.018
            self.pen.setPos(0.032 + scribble_x, -0.015 + scribble_y, 0.006)
            self.pen.rotation = Vec3(14, 0, -24 + scribble_x * 320.0)
        else:
            self.pen.setPos(self._pen_rest_pos)
            self.pen.rotation = Vec3(12, 0, -28)

        # Whistle sweep toward center-bottom (mouth) + crisp trill tremor during blow
        whistle_lift = 0.0
        if self._whistle_timer > 0.0:
            self._whistle_timer = max(0.0, self._whistle_timer - dt)
            progress = 1.0 - (self._whistle_timer / self._whistle_duration)
            whistle_lift = max(0.0, math.sin(progress * math.pi)) ** 0.85
            tremor = math.sin(progress * math.pi * 14.0) * 0.0055 * whistle_lift
            self.whistle_pivot.setPos(
                self._whistle_rest_pos.x - whistle_lift * 0.25 + tremor,
                self._whistle_rest_pos.y + whistle_lift * 0.15 + abs(tremor) * 0.5,
                self._whistle_rest_pos.z - whistle_lift * 0.16,
            )
            self.whistle_pivot.setQuat(
                _quat_from_axis_angle(whistle_lift * 18.0, P3DVec3(0.0, 1.0, 0.0))
                * _quat_from_axis_angle(whistle_lift * 14.0, P3DVec3(1.0, 0.0, 0.0))
            )
        else:
            self.whistle_pivot.setPos(self._whistle_rest_pos)
            self.whistle_pivot.setQuat(P3DQuat.identQuat())

        self.root.setPos(
            self.BASE_POS.x + bob_x,
            self.BASE_POS.y + bob_y,
            self.BASE_POS.z,
        )
        self.clipboard_pivot.setPos(
            -challan_p * 0.16,
            challan_p * 0.11 - whistle_lift * 0.025,
            -challan_p * 0.08,
        )
        self.clipboard_pivot.setQuat(
            _quat_from_axis_angle(-challan_p * 10.0, P3DVec3(0.0, 1.0, 0.0))
            * _quat_from_axis_angle(-challan_p * 8.0, P3DVec3(1.0, 0.0, 0.0))
            * self._clipboard_rest_quat
        )

    def destroy(self) -> None:
        """Destroy all viewmodel Entities."""
        if self._destroyed:
            return
        self._destroyed = True
        for ent in reversed(self._all_entities):
            try:
                destroy(ent)
            except Exception:
                pass
        self._all_entities.clear()
