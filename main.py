"""
main.py - Entrypoint, 1080p 4x MSAA Split-Compute Setup, 6-State Machine,
First-Person Camera Feel & Non-Blocking AI Polling for "Namma Cop: Junction Duty"
(Maxed-Out Split-Compute Edition).

Split-Compute Architecture (100% Offline):
  - dGPU (RTX 3050 6GB) : 1080p 4x MSAA, CommonFilters Bloom/HDR, 2048x2048 Shadows,
                          GLSL Wet-Asphalt Shaders, 3D Rain & Bullet Ragdoll Physics
  - Intel CPU (i5-12450HX): OpenVINO GenAI LLMPipeline(device="CPU") in background
                            ThreadPoolExecutor so 3D simulation stays locked at 60 FPS
"""

from __future__ import annotations

import math
import os
import random
import sys
from concurrent.futures import Future
from pathlib import Path
from typing import Optional

# Configure Panda3D BEFORE Ursina() instantiation
from panda3d.core import ConfigVariableInt, loadPrcFileData

loadPrcFileData("", "framebuffer-multisample 1")
loadPrcFileData("", "multisamples 4")
loadPrcFileData("", "sync-video 1")
loadPrcFileData("", "textures-auto-power-2 0")
loadPrcFileData("", "textures-power-2 none")
loadPrcFileData("", "window-title Namma Cop: Junction Duty")

_win_size = ConfigVariableInt("win-size")
if _win_size.getNumWords() < 2 or (_win_size.getWord(0) == 800 and _win_size.getWord(1) == 600):
    loadPrcFileData("", "win-size 1920 1080")

from ursina import (
    Audio,
    Entity,
    Ursina,
    Vec3,
    application,
    camera,
    held_keys,
    mouse,
    time as ursina_time,
    window,
)

from ai_engine import CommuterAIEngine
from procedural_assets import ensure_all_assets
from ragdoll_npc import ArticulatedNPC, ConstableViewmodel, PhysicsWorldManager
from traffic_system import IntersectionWorld
from ui_hud import COL_CALM, COL_WARN, INTEL_CYAN, TONE_PRESETS, GameHUD


SHIFT_DURATION_SECONDS = 180.0


def _angle_lerp(current: float, target: float, t: float) -> float:
    """Shortest-path angular interpolation in degrees."""
    diff = (target - current + 180.0) % 360.0 - 180.0
    return current + diff * max(0.0, min(1.0, t))


class SoundBank:
    """Crash-safe Ursina audio wrapper for whistle, traffic horn, rain ambience, and challan stamp."""

    def __init__(self, sfx_paths: dict[str, Path]) -> None:
        self.whistle_sfx = self._load_audio(sfx_paths.get("whistle"), loop=False, volume=0.72)
        self.horn_sfx = self._load_audio(sfx_paths.get("horn"), loop=False, volume=0.68)
        self.rain_sfx = self._load_audio(sfx_paths.get("rain_ambient"), loop=True, volume=0.18)
        self.challan_sfx = self._load_audio(sfx_paths.get("challan_stamp"), loop=False, volume=0.74)

        if self.rain_sfx is not None:
            try:
                self.rain_sfx.play()
            except Exception:
                pass

    @staticmethod
    def _load_audio(path: Optional[Path], loop: bool, volume: float) -> Optional[Audio]:
        if path is None or not Path(path).is_file():
            return None
        try:
            base_dir = Path(__file__).resolve().parent
            try:
                audio_ref = os.path.relpath(str(path), str(base_dir)).replace("\\", "/")
            except ValueError:
                audio_ref = str(path)
            return Audio(audio_ref, autoplay=False, loop=loop, volume=volume)
        except Exception:
            return None

    def play_whistle(self) -> None:
        if self.whistle_sfx is not None:
            try:
                self.whistle_sfx.play()
            except Exception:
                pass

    def play_horn(self) -> None:
        if self.horn_sfx is not None:
            try:
                self.horn_sfx.play()
            except Exception:
                pass

    def play_challan_stamp(self) -> None:
        if self.challan_sfx is not None:
            try:
                self.challan_sfx.play()
            except Exception:
                pass


class NammaCopGame(Entity):
    """
    Coordinates the Silk Board 3D world, Bullet physics, Constable viewmodel,
    non-blocking Intel OpenVINO GenAI dialogue engine, and 6-state HUD loop.
    """

    def __init__(self) -> None:
        super().__init__()

        assets = ensure_all_assets()
        self.sfx = SoundBank(assets.get("sfx", {}))

        self.physics = PhysicsWorldManager()
        self.world = IntersectionWorld(physics_world=self.physics, assets=assets)
        self.viewmodel = ConstableViewmodel()
        self.ai = CommuterAIEngine(device="CPU")

        self.hud = GameHUD(
            camera_ui=camera.ui,
            assets=assets,
            on_start_shift=self.start_shift,
            on_resume=self.resume_from_pause,
            on_sensitivity_changed=self.set_mouse_sensitivity,
            on_tone_selected=self.handle_player_reply,
            on_custom_submit=self.handle_player_reply,
            on_issue_challan=self.issue_challan,
            on_let_go_warning=self.let_go_with_warning,
            on_continue_patrol=self.continue_patrol_after_escalation,
            on_restart_shift=self.restart_shift,
            on_quit_game=self.quit_game,
        )

        # Constable post & first-person camera state
        self.post_origin = Vec3(self.world.constable_post_pos) + Vec3(0.0, 1.72, 0.0)
        self.player_pos = Vec3(self.post_origin)
        self.yaw: float = 45.0
        self.pitch: float = 4.0
        self._focus_yaw: Optional[float] = None
        self._focus_pitch: Optional[float] = None
        self.mouse_sensitivity: float = 1.0
        self._cam_time: float = 0.0
        self._shake_intensity: float = 0.0
        self._rng = random.Random(3050)
        camera.fov = 78

        # Shift metrics & 6-state machine
        self.state: str = "START"
        self._pre_pause_state: str = "PATROL"
        self.shift_remaining: float = SHIFT_DURATION_SECONDS
        self.discipline: int = 50
        self.empathy: int = 50
        self.challans_count: int = 0
        self.challans_rupees: int = 0
        self.warnings: int = 0
        self.de_escalations: int = 0
        self.brawls: int = 0

        # Active encounter & non-blocking AI future
        self.pending_encounter: Optional[dict] = None
        self.pending_timer: float = 0.0
        self.active_encounter: Optional[dict] = None
        self.active_npc: Optional[ArticulatedNPC] = None
        self.current_anger: int = 60
        self.is_genuine_emergency: bool = False
        self.dialogue_history: list[dict] = []
        self._resolve_timer: float = 0.0
        self._ai_future: Optional[Future] = None

        self._apply_camera_transform(is_moving=False)
        self._lock_mouse(False)
        self.hud.set_state("START")
        self._sync_hud_all()

    # ------------------------------------------------------------------
    # Mouse, Camera Feel & Score Helpers
    # ------------------------------------------------------------------

    def _lock_mouse(self, locked: bool) -> None:
        try:
            mouse.locked = bool(locked)
            mouse.visible = not bool(locked)
        except Exception:
            pass

    def set_mouse_sensitivity(self, value: float) -> None:
        self.mouse_sensitivity = max(0.4, min(2.0, float(value)))

    def _compute_shift_score_and_grade(self) -> tuple[int, str]:
        score = (
            (self.discipline * 5)
            + (self.empathy * 5)
            + (self.challans_count * 120)
            + (self.de_escalations * 100)
            + (self.warnings * 40)
            - (self.brawls * 180)
        )
        if score >= 1100 and self.brawls == 0 and self.discipline >= 70 and self.empathy >= 65:
            grade = "S"
        elif score >= 850 and self.brawls <= 1:
            grade = "A"
        elif score >= 600:
            grade = "B"
        else:
            grade = "C"
        return int(score), grade

    def _apply_camera_transform(self, is_moving: bool = False) -> None:
        # Subtle breathing sway (+ gentle stride cadence when moving)
        sway_y = math.sin(self._cam_time * 1.9) * 0.015
        sway_x = math.cos(self._cam_time * 0.95) * 0.007
        if is_moving:
            sway_y += abs(math.sin(self._cam_time * 8.4)) * 0.022

        shake_x = 0.0
        shake_y = 0.0
        shake_roll = 0.0
        shake_pitch = 0.0
        if self._shake_intensity > 0.001:
            amp = self._shake_intensity
            shake_x = self._rng.uniform(-0.08, 0.08) * amp
            shake_y = self._rng.uniform(-0.08, 0.08) * amp
            shake_roll = self._rng.uniform(-3.6, 3.6) * amp
            shake_pitch = self._rng.uniform(-2.2, 2.2) * amp

        camera.position = self.player_pos + Vec3(sway_x + shake_x, sway_y + shake_y, 0.0)
        camera.rotation = Vec3(self.pitch + shake_pitch, self.yaw, shake_roll)

    def _compute_look_angles(self, target: Vec3) -> tuple[float, float]:
        delta = Vec3(target) - self.player_pos
        horiz = math.hypot(delta.x, delta.z)
        if horiz < 1e-4:
            return self.yaw, self.pitch
        yaw = math.degrees(math.atan2(delta.x, delta.z))
        pitch = max(-35.0, min(40.0, -math.degrees(math.atan2(delta.y, horiz))))
        return yaw, pitch

    def _sync_stats_hud(self) -> None:
        score, _ = self._compute_shift_score_and_grade()
        self.hud.update_stats(
            discipline=self.discipline,
            empathy=self.empathy,
            challans_count=self.challans_count,
            challans_rupees=self.challans_rupees,
            warnings=self.warnings,
            de_escalations=self.de_escalations,
            brawls=self.brawls,
            shift_score=score,
        )

    def _sync_hud_all(self) -> None:
        self.hud.update_telemetry(
            latency_ms=0.0,
            device=self.ai.device,
            using_openvino=self.ai.using_openvino,
            backend_label=self.ai.backend_label,
        )
        self._sync_stats_hud()
        self.hud.update_shift_and_signals(
            remaining_seconds=self.shift_remaining,
            ns_signal=self.world.get_signal_for_axis("NS"),
            ew_signal=self.world.get_signal_for_axis("EW"),
        )

    # ------------------------------------------------------------------
    # Cleanup & State Transitions
    # ------------------------------------------------------------------

    def _cleanup_active_encounter(self) -> None:
        if self._ai_future is not None:
            try:
                self._ai_future.cancel()
            except Exception:
                pass
            self._ai_future = None
        self.hud.set_ai_thinking(False)

        if self.active_npc is not None:
            try:
                self.active_npc.destroy()
            except Exception:
                pass
            self.active_npc = None

        try:
            self.world.release_pulled_over_vehicle()
        except Exception:
            pass

        self.active_encounter = None
        self.pending_encounter = None
        self.pending_timer = 0.0
        self.dialogue_history.clear()
        self.is_genuine_emergency = False
        self._resolve_timer = 0.0
        self._focus_yaw = None
        self._focus_pitch = None

    def start_shift(self) -> None:
        self.restart_shift()

    def restart_shift(self) -> None:
        self._cleanup_active_encounter()
        self.player_pos = Vec3(self.post_origin)
        self.yaw = 45.0
        self.pitch = 4.0
        self._shake_intensity = 0.0
        camera.fov = 78
        self._apply_camera_transform(is_moving=False)

        self.shift_remaining = SHIFT_DURATION_SECONDS
        self.discipline = 50
        self.empathy = 50
        self.challans_count = 0
        self.challans_rupees = 0
        self.warnings = 0
        self.de_escalations = 0
        self.brawls = 0

        self.state = "PATROL"
        self._pre_pause_state = "PATROL"
        self._lock_mouse(True)
        self.hud.set_state("PATROL")
        self._sync_hud_all()
        self.hud.show_toast("Shift started — spot violators at Silk Board Crossing!", tone_color=INTEL_CYAN, duration=2.5)

    def toggle_pause(self) -> None:
        if self.state in ("PATROL", "CONFRONTATION"):
            self._pre_pause_state = self.state
            self.state = "PAUSED"
            self._lock_mouse(False)
            self.hud.set_state("PAUSED")
        elif self.state == "PAUSED":
            self.resume_from_pause()

    def resume_from_pause(self) -> None:
        if self.state != "PAUSED":
            return
        self.state = self._pre_pause_state
        self.hud.set_state(self.state)
        self._lock_mouse(self.state == "PATROL")

    def _begin_confrontation(self, enc: dict) -> None:
        self.pending_encounter = None
        self.pending_timer = 0.0
        self.active_encounter = enc
        self.dialogue_history.clear()
        self.is_genuine_emergency = False
        self._resolve_timer = 0.0
        self._ai_future = None

        veh = enc.get("vehicle")
        has_helmet = bool(getattr(veh, "has_helmet", False)) if veh is not None else False
        persona = str(enc.get("persona", "Commuter"))
        violation = str(enc.get("violation", "Traffic violation"))

        npc_pos = Vec3(enc.get("npc_spawn_pos", Vec3(-10.2, 0.0, -14.4)))
        look_pos = Vec3(self.player_pos.x, 0.0, self.player_pos.z)
        self.active_npc = ArticulatedNPC(
            physics_manager=self.physics,
            position=npc_pos,
            look_at_pos=look_pos,
            persona=persona,
            has_helmet=has_helmet,
        )

        p_low = persona.lower()
        if "emergency" in p_low or "doctor" in p_low or "hospital" in p_low:
            self.current_anger = 56
        elif "it" in p_low or "cab" in p_low:
            self.current_anger = 64
        else:
            self.current_anger = 60

        self.active_npc.set_anger(self.current_anger)
        self.active_npc.set_state("ARGUING")

        self._focus_yaw, self._focus_pitch = self._compute_look_angles(npc_pos + Vec3(0.0, 1.32, 0.0))
        self.state = "CONFRONTATION"
        self._lock_mouse(False)
        self.hud.set_state("CONFRONTATION")
        self.hud.set_ai_thinking(False)

        opening_line = self.ai.get_opening_line(persona=persona, violation=violation)
        self.dialogue_history.append({"role": "commuter", "text": opening_line})

        self.hud.update_confrontation(
            persona=persona,
            violation=violation,
            anger=self.current_anger,
            dialogue=opening_line,
            anger_delta=None,
            is_genuine_emergency=False,
        )
        self.hud.update_shift_and_signals(
            remaining_seconds=self.shift_remaining,
            ns_signal=self.world.get_signal_for_axis("NS"),
            ew_signal=self.world.get_signal_for_axis("EW"),
            active_violation=violation,
        )

    def _trigger_escalation(
        self,
        reason: str,
        impulse_dir: Optional[Vec3] = None,
        force: float = 18.0,
    ) -> None:
        if self.state == "ESCALATED":
            return

        if self._ai_future is not None:
            try:
                self._ai_future.cancel()
            except Exception:
                pass
            self._ai_future = None
        self.hud.set_ai_thinking(False)

        self.state = "ESCALATED"
        self._resolve_timer = 0.0
        self.brawls += 1
        self.discipline = max(0, min(100, self.discipline - 10))
        self._shake_intensity = max(self._shake_intensity, 0.90)
        self.sfx.play_horn()

        if self.active_npc is not None:
            self.active_npc.set_anger(100)
            self.active_npc.trigger_ragdoll(impulse_dir=impulse_dir, force=force)

        persona = str((self.active_encounter or {}).get("persona", "Commuter"))
        self._lock_mouse(False)
        self._sync_stats_hud()
        self.hud.show_escalated(reason=reason, persona=persona)

    def continue_patrol_after_escalation(self) -> None:
        if self.state != "ESCALATED":
            return
        self._cleanup_active_encounter()
        self.state = "PATROL"
        self._lock_mouse(True)
        self.hud.set_state("PATROL")

    def _finish_shift(self) -> None:
        self._cleanup_active_encounter()
        self.state = "SHIFT_OVER"
        self._lock_mouse(False)
        score, grade = self._compute_shift_score_and_grade()
        self.hud.show_shift_over(
            discipline=self.discipline,
            empathy=self.empathy,
            challans_count=self.challans_count,
            challans_rupees=self.challans_rupees,
            warnings=self.warnings,
            de_escalations=self.de_escalations,
            brawls=self.brawls,
            shift_score=score,
            grade=grade,
        )

    def quit_game(self) -> None:
        self._cleanup_active_encounter()
        for obj in (self.ai, self.world, self.viewmodel, self.physics):
            try:
                obj.destroy() if hasattr(obj, "destroy") else obj.shutdown(wait=False)
            except Exception:
                pass
        try:
            application.quit()
        except Exception:
            sys.exit(0)

    # ------------------------------------------------------------------
    # Player Actions: Whistle, Non-Blocking AI Reply & Direct Resolution
    # ------------------------------------------------------------------

    def blow_whistle(self) -> None:
        if self.state != "PATROL":
            return
        self.viewmodel.play_whistle_anim()
        self.sfx.play_whistle()
        self._shake_intensity = max(self._shake_intensity, 0.24)

        if self.pending_encounter is not None:
            return

        enc = self.world.try_pull_over(
            player_pos=self.player_pos,
            camera_forward=camera.forward,
            max_distance=55.0,
        )
        if enc is not None:
            self.pending_encounter = enc
            self.pending_timer = 0.0
            vtype = str(enc.get("vehicle_type", "vehicle")).title()
            self.hud.update_targeting_info(
                {"targeted_hint": None, "is_violator_aimed": False},
                pullover_status=f"WHISTLE BLOWN! Pulling over {vtype}...",
            )
        else:
            self.hud.show_toast(
                "No violator in crosshair — aim at red-light, wrong-side, or no-helmet riders!",
                tone_color=COL_WARN,
                duration=2.4,
            )

    def handle_player_reply(self, reply_text: str) -> None:
        if (
            self.state != "CONFRONTATION"
            or self.active_encounter is None
            or self._ai_future is not None
            or self._resolve_timer > 0.0
        ):
            return

        cleaned = (reply_text or "").strip()
        if not cleaned:
            return

        persona = str(self.active_encounter.get("persona", "Commuter"))
        violation = str(self.active_encounter.get("violation", "Traffic violation"))
        self.dialogue_history.append({"role": "constable", "text": cleaned})

        self.hud.set_ai_thinking(True, speaker=persona)
        self._ai_future = self.ai.respond_async(
            persona=persona,
            violation=violation,
            current_anger=self.current_anger,
            player_reply=cleaned,
            history=self.dialogue_history,
        )

    def _poll_ai_future(self) -> None:
        if self._ai_future is None or not self._ai_future.done():
            return

        fut = self._ai_future
        self._ai_future = None
        self.hud.set_ai_thinking(False)

        if self.state != "CONFRONTATION" or self.active_encounter is None:
            return

        persona = str(self.active_encounter.get("persona", "Commuter"))
        violation = str(self.active_encounter.get("violation", "Traffic violation"))

        try:
            result = fut.result()
        except Exception:
            result = {
                "dialogue": "Saar please one minute, listen to me!",
                "anger_delta": 0,
                "is_genuine_emergency": False,
                "latency_ms": 0.0,
                "backend": self.ai.backend_label,
                "device": self.ai.device,
            }

        dialogue = str(result.get("dialogue", "Saar please listen to me!"))
        delta = int(result.get("anger_delta", 0))
        emergency = bool(result.get("is_genuine_emergency", False))
        latency_ms = float(result.get("latency_ms", 0.0))
        backend = str(result.get("backend", self.ai.backend_label))
        device = str(result.get("device", self.ai.device))

        self.dialogue_history.append({"role": "commuter", "text": dialogue})
        self.current_anger = max(0, min(100, self.current_anger + delta))
        self.is_genuine_emergency = self.is_genuine_emergency or emergency

        if self.active_npc is not None:
            self.active_npc.set_anger(self.current_anger)

        self.hud.update_telemetry(
            latency_ms=latency_ms,
            device=device,
            using_openvino=self.ai.using_openvino,
            backend_label=backend,
        )
        self.hud.update_confrontation(
            persona=persona,
            violation=violation,
            anger=self.current_anger,
            dialogue=dialogue,
            anger_delta=delta,
            is_genuine_emergency=self.is_genuine_emergency,
        )

        if self.current_anger >= 100:
            self._trigger_escalation(
                reason="Anger hit 100% — the commuter lost control and started a street brawl!",
                impulse_dir=None,
                force=18.0,
            )
            return

        if self.current_anger <= 30:
            self.hud.show_toast(
                "Driver calmed! Click [ISSUE CHALLAN Rs.500] or [LET GO WITH WARNING].",
                tone_color=COL_CALM,
                duration=3.2,
            )

    def issue_challan(self) -> None:
        if (
            self.state != "CONFRONTATION"
            or self.active_encounter is None
            or self._ai_future is not None
            or self._resolve_timer > 0.0
        ):
            return

        if self.current_anger >= 85:
            self._trigger_escalation(
                reason="Furious driver resisted the Rs.500 challan and started a street brawl!",
                impulse_dir=None,
                force=20.0,
            )
            return

        self.sfx.play_challan_stamp()
        self.viewmodel.play_challan_anim()
        if self.active_npc is not None:
            self.active_npc.set_state("CALMED")

        self.challans_count += 1
        self.challans_rupees += 500
        self.de_escalations += 1

        if self.current_anger <= 30:
            self.discipline = max(0, min(100, self.discipline + 16))
            self.empathy = max(0, min(100, self.empathy + 10))
            self.hud.show_toast(
                "CHALLAN ISSUED Rs.500 (Calm De-escalation) | +16% Discipline, +10% Empathy",
                tone_color=COL_CALM,
                duration=3.8,
            )
        else:
            self.discipline = max(0, min(100, self.discipline + 8))
            self.empathy = max(0, min(100, self.empathy - 2))
            self.hud.show_toast(
                "CHALLAN ISSUED Rs.500 (Driver Still Tense) | +8% Discipline, -2% Empathy",
                tone_color=INTEL_CYAN,
                duration=3.8,
            )

        self._sync_stats_hud()
        self._resolve_timer = 0.85

    def let_go_with_warning(self) -> None:
        if (
            self.state != "CONFRONTATION"
            or self.active_encounter is None
            or self._ai_future is not None
            or self._resolve_timer > 0.0
        ):
            return

        self.sfx.play_challan_stamp()
        self.viewmodel.play_challan_anim()
        if self.active_npc is not None:
            self.active_npc.set_state("CALMED")

        self.warnings += 1

        if self.is_genuine_emergency:
            self.empathy = max(0, min(100, self.empathy + 22))
            self.discipline = max(0, min(100, self.discipline + 10))
            self.de_escalations += 1
            self.hud.show_toast(
                "VERIFIED MEDICAL EMERGENCY — LET GO | +22% Empathy, +10% Discipline",
                tone_color=COL_CALM,
                duration=3.8,
            )
        else:
            self.discipline = max(0, min(100, self.discipline - 14))
            self.empathy = max(0, min(100, self.empathy + 2))
            self.hud.show_toast(
                "FAKE EXCUSE SLIPPED THROUGH — WARNING | -14% Discipline, +2% Empathy",
                tone_color=COL_WARN,
                duration=3.8,
            )

        self._sync_stats_hud()
        self._resolve_timer = 0.85

    # ------------------------------------------------------------------
    # Ursina Per-Frame Update & Input Hooks
    # ------------------------------------------------------------------

    def update(self) -> None:
        dt = min(float(ursina_time.dt), 0.05)
        if dt <= 0.0:
            return

        self._cam_time += dt
        self._shake_intensity = max(0.0, self._shake_intensity - dt * 2.4)
        self.hud.update(dt)

        # Smooth FOV zoom-in during confrontation
        target_fov = 62.0 if self.state == "CONFRONTATION" else (70.0 if self.state == "ESCALATED" else 78.0)
        camera.fov = float(camera.fov) + (target_fov - float(camera.fov)) * min(1.0, dt * 7.5)

        if self.state == "PAUSED":
            return

        # Advance Bullet physics, traffic, rain & wet-asphalt shader
        self.physics.step(dt)
        self.world.update(dt, player_pos=self.player_pos)

        if self.active_npc is not None:
            self.active_npc.update(dt)

        is_moving = False

        if self.state == "START":
            # Gentle live showcase pan over Silk Board junction
            self.yaw = 45.0 + math.sin(self._cam_time * 0.18) * 14.0
            self.pitch = 5.0
            self._apply_camera_transform(is_moving=False)

        elif self.state == "PATROL":
            self.shift_remaining = max(0.0, self.shift_remaining - dt)

            if getattr(mouse, "locked", False):
                sens = 145.0 * self.mouse_sensitivity
                self.yaw += float(mouse.velocity[0]) * sens
                self.pitch = max(-45.0, min(55.0, self.pitch - float(mouse.velocity[1]) * sens))

            move = Vec3(0.0, 0.0, 0.0)
            fwd = Vec3(camera.forward.x, 0.0, camera.forward.z)
            if fwd.length() > 1e-4:
                fwd = fwd.normalized()
            rgt = Vec3(camera.right.x, 0.0, camera.right.z)
            if rgt.length() > 1e-4:
                rgt = rgt.normalized()

            if held_keys.get("w"):
                move += fwd
            if held_keys.get("s"):
                move -= fwd
            if held_keys.get("d"):
                move += rgt
            if held_keys.get("a"):
                move -= rgt

            if move.length() > 1e-4:
                is_moving = True
                candidate = self.player_pos + move.normalized() * (4.4 * dt)
                offset = candidate - self.post_origin
                offset.y = 0.0
                if offset.length() > 4.2:
                    offset = offset.normalized() * 4.2
                candidate.x = min(-10.6, self.post_origin.x + offset.x)
                candidate.z = min(-10.6, self.post_origin.z + offset.z)
                candidate.y = self.post_origin.y
                self.player_pos = candidate

            self._apply_camera_transform(is_moving=is_moving)

            if self.pending_encounter is not None:
                self.pending_timer += dt
                veh = self.pending_encounter.get("vehicle")
                arrived = bool(getattr(veh, "pullover_arrived", False)) if veh is not None else True
                if arrived or self.pending_timer >= 1.25:
                    self._begin_confrontation(self.pending_encounter)
            else:
                t_info = self.world.get_targeting_info(self.player_pos, camera.forward, max_distance=55.0)
                self.hud.update_targeting_info(t_info)

                if self.shift_remaining <= 0.0:
                    self._finish_shift()
                    return

        elif self.state == "CONFRONTATION":
            # Smooth camera focus onto the confronted driver
            if self._focus_yaw is not None and self._focus_pitch is not None:
                self.yaw = _angle_lerp(self.yaw, self._focus_yaw, dt * 8.0)
                self.pitch = self.pitch + (self._focus_pitch - self.pitch) * min(1.0, dt * 8.0)
            self._apply_camera_transform(is_moving=False)

            # Poll non-blocking OpenVINO AI thread
            self._poll_ai_future()

            # Check if passing traffic collides with the arguing NPC on the kerb
            if self.active_npc is not None and self._resolve_timer <= 0.0:
                impact = self.world.check_vehicle_npc_collision(
                    self.active_npc.get_world_position(),
                    radius=1.4,
                )
                if impact is not None:
                    self._trigger_escalation(
                        reason="An oncoming vehicle clipped the commuter during the argument!",
                        impulse_dir=impact,
                        force=24.0,
                    )

            if self._resolve_timer > 0.0:
                self._resolve_timer -= dt
                if self._resolve_timer <= 0.0:
                    self._cleanup_active_encounter()
                    if self.shift_remaining <= 0.0:
                        self._finish_shift()
                        return
                    self.state = "PATROL"
                    self._lock_mouse(True)
                    self.hud.set_state("PATROL")

        elif self.state == "ESCALATED":
            self._apply_camera_transform(is_moving=False)

        self.viewmodel.update(dt, is_moving=is_moving)

        active_viol = str((self.active_encounter or {}).get("violation", ""))
        self.hud.update_shift_and_signals(
            remaining_seconds=self.shift_remaining,
            ns_signal=self.world.get_signal_for_axis("NS"),
            ew_signal=self.world.get_signal_for_axis("EW"),
            active_violation=active_viol,
        )

    def input(self, key: str) -> None:
        # While typing inside custom InputField, only handle Enter / Escape
        if self.hud.is_typing():
            if key == "enter":
                self.hud.submit_custom_input()
            elif key == "escape":
                self.hud.clear_input()
            return

        if self.state == "START":
            if key in ("enter", "space"):
                self.start_shift()
            elif key == "escape":
                self.quit_game()

        elif self.state == "PAUSED":
            if key == "escape":
                self.resume_from_pause()
            elif key == "r":
                self.restart_shift()

        elif self.state == "PATROL":
            if key == "e":
                self.blow_whistle()
            elif key == "left mouse down":
                if getattr(mouse, "locked", False):
                    self.blow_whistle()
                else:
                    self._lock_mouse(True)
            elif key == "escape":
                self.toggle_pause()

        elif self.state == "CONFRONTATION":
            if key in TONE_PRESETS:
                self.handle_player_reply(TONE_PRESETS[key])
            elif key == "4":
                self.issue_challan()
            elif key == "5":
                self.let_go_with_warning()
            elif key == "enter":
                self.hud.submit_custom_input()
            elif key == "escape":
                self.toggle_pause()

        elif self.state == "ESCALATED":
            if key in ("enter", "space"):
                self.continue_patrol_after_escalation()
            elif key == "r":
                self.restart_shift()

        elif self.state == "SHIFT_OVER":
            if key == "r":
                self.restart_shift()
            elif key == "escape":
                self.quit_game()


def main() -> None:
    try:
        window.vsync = True
    except Exception:
        pass

    app = Ursina(
        title="Namma Cop: Junction Duty",
        borderless=False,
        fullscreen=False,
        development_mode=False,
    )
    NammaCopGame()
    app.run()


if __name__ == "__main__":
    main()
