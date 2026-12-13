"""
ui_hud.py - Sleek Dark-Slate Glassmorphic HUD, Telemetry, Start/Pause/Scorecard
and Confrontation UI for "Namma Cop: Junction Duty" (Maxed-Out Split-Compute Edition).
"""

from __future__ import annotations

import math
from typing import Any, Callable, Optional

from ursina import (
    Button,
    Entity,
    InputField,
    Slider,
    Text,
    Vec2,
    Vec3,
    color,
    window,
)

from procedural_assets import load_ursina_texture


TONE_PRESETS: dict[str, str] = {
    "1": "Sir, please understand the traffic rule—stay calm and let us resolve this properly.",
    "2": "I understand Bengaluru traffic is tough. Are you facing a genuine medical emergency? Please tell me honestly.",
    "3": "No excuses! You broke the law right at Silk Board Junction—hand over your license for maximum fine!",
}

# Sleek Dark-Slate Glassmorphic Palette (strictly 0-255 via rgb32/rgba32)
GLASS_BG = color.rgba32(11, 18, 30, 218)
GLASS_BG_DARK = color.rgba32(8, 13, 22, 236)
GLASS_BORDER = color.rgba32(64, 186, 255, 195)
PANEL_TEX_TINT = color.rgba32(255, 255, 255, 240)
PANEL_DANGER_TINT = color.rgba32(255, 138, 138, 244)
PANEL_GOLD_TINT = color.rgba32(255, 232, 184, 244)
INTEL_CYAN = color.rgb32(88, 198, 255)
BTP_GOLD = color.rgb32(245, 196, 62)
TEXT_PRIMARY = color.rgb32(238, 244, 250)
TEXT_MUTED = color.rgb32(168, 186, 206)
COL_CALM = color.rgb32(46, 212, 122)
COL_WARN = color.rgb32(248, 178, 38)
COL_DANGER = color.rgb32(246, 56, 56)
RETICLE_DEFAULT = color.rgba32(226, 242, 255, 215)
RETICLE_ALERT = color.rgb32(255, 42, 42)


def _format_mmss(seconds: float) -> str:
    secs = max(0, int(round(seconds)))
    return f"{secs // 60:02d}:{secs % 60:02d}"


def _signal_color(sig: str):
    s = (sig or "").upper()
    if s == "GREEN":
        return color.rgb32(56, 226, 122)
    if s == "AMBER":
        return color.rgb32(248, 190, 42)
    return color.rgb32(244, 72, 72)


def _anger_color(anger: int):
    val = max(0, min(100, int(anger)))
    if val <= 30:
        return COL_CALM
    if val <= 65:
        t = (val - 30) / 35.0
        return color.rgb32(
            int(46 + (248 - 46) * t),
            int(212 + (178 - 212) * t),
            int(122 + (38 - 122) * t),
        )
    t = (val - 65) / 35.0
    return color.rgb32(
        int(248 + (246 - 248) * t),
        int(178 + (56 - 178) * t),
        int(38 + (56 - 38) * t),
    )


def _safe_text(parent, text: str, **kwargs) -> Text:
    """Create an Ursina Text with tag parsing disabled so '<' and dynamic strings render cleanly."""
    kwargs.setdefault("start_tag", "\x00")
    kwargs.setdefault("end_tag", "\x00")
    return Text(parent=parent, text=text, **kwargs)


def _safe_button(
    parent,
    text: str,
    position: tuple[float, float, float],
    scale: tuple[float, float],
    bg_color,
    text_size: float = 0.72,
    on_click: Optional[Callable[[], None]] = None,
) -> Button:
    """Create an Ursina 8.3.0 Button using btn.text_size (never text_entity.scale)."""
    btn = Button(
        parent=parent,
        text=text,
        position=position,
        scale=scale,
        color=bg_color,
        highlight_color=bg_color.tint(0.18),
        pressed_color=bg_color.tint(-0.18),
        text_color=TEXT_PRIMARY,
    )
    try:
        btn.text_size = text_size
    except Exception:
        pass
    if on_click is not None:
        btn.on_click = on_click
    return btn


class GameHUD:
    """
    Full-screen Ursina `camera.ui` overlay managing all 6 game states:
      START, PATROL, CONFRONTATION, ESCALATED, PAUSED, SHIFT_OVER.
    """

    def __init__(
        self,
        camera_ui,
        assets: Optional[dict] = None,
        on_start_shift: Optional[Callable[[], None]] = None,
        on_resume: Optional[Callable[[], None]] = None,
        on_sensitivity_changed: Optional[Callable[[float], None]] = None,
        on_tone_selected: Optional[Callable[[str], None]] = None,
        on_custom_submit: Optional[Callable[[str], None]] = None,
        on_issue_challan: Optional[Callable[[], None]] = None,
        on_let_go_warning: Optional[Callable[[], None]] = None,
        on_continue_patrol: Optional[Callable[[], None]] = None,
        on_restart_shift: Optional[Callable[[], None]] = None,
        on_quit_game: Optional[Callable[[], None]] = None,
    ) -> None:
        self.ui_parent = camera_ui
        self.on_start_shift = on_start_shift
        self.on_resume = on_resume
        self.on_sensitivity_changed = on_sensitivity_changed
        self.on_tone_selected = on_tone_selected
        self.on_custom_submit = on_custom_submit
        self.on_issue_challan = on_issue_challan
        self.on_let_go_warning = on_let_go_warning
        self.on_continue_patrol = on_continue_patrol
        self.on_restart_shift = on_restart_shift
        self.on_quit_game = on_quit_game

        tex_map = (assets or {}).get("textures", {})
        self._glass_panel_tex = load_ursina_texture(tex_map.get("glass_panel"))
        self._glass_pill_tex = load_ursina_texture(tex_map.get("glass_pill"))

        self._toast_timer: float = 0.0
        self._anim_time: float = 0.0
        self._current_state: str = "START"
        self._anger_fill_max_w: float = 0.50
        self._current_anger: int = 60
        self._target_anger: int = 60
        self._displayed_anger: float = 60.0
        self._is_ai_thinking: bool = False
        self._thinking_speaker: str = "Driver"
        self._active_violator_count: int = 0
        self._is_violator_aimed: bool = False
        self._offscreen_left: bool = False
        self._offscreen_right: bool = False

        aspect = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
        self._half_w = 0.5 * aspect

        self._build_top_left()
        self._build_top_right()
        self._build_bottom_left()
        self._build_patrol_reticle()
        self._build_confrontation_top()
        self._build_confrontation_bottom()
        self._build_toast_banner()
        self._build_start_overlay()
        self._build_pause_overlay()
        self._build_escalated_overlay()
        self._build_shift_over_overlay()

        self.set_state("START")

    # ------------------------------------------------------------------
    # Glassmorphic Panel Builder (texture-backed with clean fallback)
    # ------------------------------------------------------------------

    def _make_panel(
        self,
        parent,
        pos: Vec2,
        size: Vec2,
        use_pill: bool = False,
        bg=GLASS_BG,
        border=GLASS_BORDER,
        tex_tint=PANEL_TEX_TINT,
    ) -> Entity:
        root = Entity(parent=parent, position=Vec3(pos.x, pos.y, 0.0), scale=1)
        tex = self._glass_pill_tex if use_pill else self._glass_panel_tex
        if tex is not None:
            Entity(
                parent=root,
                model="quad",
                texture=tex,
                color=tex_tint,
                scale=(size.x, size.y),
                position=(0, 0, 0.01),
            )
        else:
            Entity(
                parent=root,
                model="quad",
                color=border,
                scale=(size.x + 0.005, size.y + 0.005),
                position=(0, 0, 0.02),
            )
            Entity(
                parent=root,
                model="quad",
                color=bg,
                scale=(size.x, size.y),
                position=(0, 0, 0.01),
            )
        return root

    # ------------------------------------------------------------------
    # Persistent Gameplay HUD Corners (Top-Left, Top-Right, Bottom-Left)
    # ------------------------------------------------------------------

    def _build_top_left(self) -> None:
        w, h = 0.43, 0.188
        x = -self._half_w + w * 0.5 + 0.02
        y = 0.5 - h * 0.5 - 0.018
        self.top_left_panel = self._make_panel(self.ui_parent, Vec2(x, y), Vec2(w, h))

        self.tl_location = _safe_text(
            self.top_left_panel,
            "SILK BOARD CROSSING  |  BEAT #04",
            position=(-w * 0.5 + 0.016, h * 0.5 - 0.016, -0.01),
            origin=(-0.5, 0.5),
            scale=0.68,
            color=BTP_GOLD,
        )
        self.tl_timer = _safe_text(
            self.top_left_panel,
            "SHIFT: 03:00",
            position=(-w * 0.5 + 0.016, h * 0.5 - 0.044, -0.01),
            origin=(-0.5, 0.5),
            scale=0.90,
            color=TEXT_PRIMARY,
        )

        # NS / EW Signal Pills
        pill_y = h * 0.5 - 0.095
        self.tl_ns_pill = Entity(
            parent=self.top_left_panel,
            model="quad",
            color=color.rgba32(18, 54, 34, 225),
            scale=(0.175, 0.032),
            position=(-w * 0.5 + 0.105, pill_y, -0.004),
        )
        self.tl_ns_text = _safe_text(
            self.top_left_panel,
            "NS: GREEN",
            position=(-w * 0.5 + 0.105, pill_y, -0.01),
            origin=(0, 0),
            scale=0.60,
            color=COL_CALM,
        )

        self.tl_ew_pill = Entity(
            parent=self.top_left_panel,
            model="quad",
            color=color.rgba32(58, 18, 24, 225),
            scale=(0.175, 0.032),
            position=(-w * 0.5 + 0.295, pill_y, -0.004),
        )
        self.tl_ew_text = _safe_text(
            self.top_left_panel,
            "EW: RED",
            position=(-w * 0.5 + 0.295, pill_y, -0.01),
            origin=(0, 0),
            scale=0.60,
            color=COL_DANGER,
        )

        # Flashing Violation Alert Badge
        badge_y = h * 0.5 - 0.145
        self.tl_alert_bg = Entity(
            parent=self.top_left_panel,
            model="quad",
            color=color.rgba32(16, 42, 66, 210),
            scale=(w - 0.034, 0.034),
            position=(0.0, badge_y, -0.004),
        )
        self.tl_alert_text = _safe_text(
            self.top_left_panel,
            "PATROL: SCANNING SILK BOARD LANES",
            position=(0.0, badge_y, -0.01),
            origin=(0, 0),
            scale=0.58,
            color=INTEL_CYAN,
        )

    def _build_top_right(self) -> None:
        w, h = 0.66, 0.095
        x = self._half_w - w * 0.5 - 0.02
        y = 0.5 - h * 0.5 - 0.018
        self.top_right_panel = self._make_panel(
            self.ui_parent,
            Vec2(x, y),
            Vec2(w, h),
            use_pill=True,
            border=color.rgba32(72, 192, 255, 205),
        )

        self.tr_telemetry = _safe_text(
            self.top_right_panel,
            "Intel OpenVINO GenAI | CPU: i5-12450HX | 0.0ms | 100% Offline",
            position=(0.0, 0.016, -0.01),
            origin=(0, 0),
            scale=0.57,
            color=INTEL_CYAN,
        )
        self.tr_backend_sub = _safe_text(
            self.top_right_panel,
            "Backend: Offline Persona Engine (i5-12450HX) | Zero Cloud Calls",
            position=(0.0, -0.018, -0.01),
            origin=(0, 0),
            scale=0.53,
            color=TEXT_MUTED,
        )

    def _build_bottom_left(self) -> None:
        w, h = 0.36, 0.188
        x = -self._half_w + w * 0.5 + 0.02
        y = -0.5 + h * 0.5 + 0.018
        self.bottom_left_panel = self._make_panel(self.ui_parent, Vec2(x, y), Vec2(w, h))

        _safe_text(
            self.bottom_left_panel,
            "CONSTABLE METRICS",
            position=(-w * 0.5 + 0.016, h * 0.5 - 0.016, -0.01),
            origin=(-0.5, 0.5),
            scale=0.68,
            color=BTP_GOLD,
        )
        self.bl_stats = _safe_text(
            self.bottom_left_panel,
            (
                "Discipline : 50%\n"
                "Empathy    : 50%\n"
                "Challans   : Rs.0 (0)  |  Warn: 0\n"
                "Shift Score: 500  |  Brawls: 0"
            ),
            position=(-w * 0.5 + 0.016, h * 0.5 - 0.048, -0.01),
            origin=(-0.5, 0.5),
            scale=0.64,
            color=TEXT_PRIMARY,
        )

    # ------------------------------------------------------------------
    # Phase 1: Dynamic Crosshair & Off-Screen Directional Arrows (PATROL)
    # ------------------------------------------------------------------

    def _build_patrol_reticle(self) -> None:
        self.patrol_reticle_root = Entity(parent=self.ui_parent, position=(0, 0, 0), scale=1)

        # Center crosshair (4 ticks + center dot)
        self._reticle_parts = [
            Entity(parent=self.patrol_reticle_root, model="quad", color=RETICLE_DEFAULT, scale=(0.0045, 0.0045), position=(0, 0, 0)),
            Entity(parent=self.patrol_reticle_root, model="quad", color=RETICLE_DEFAULT, scale=(0.014, 0.0026), position=(-0.015, 0, 0)),
            Entity(parent=self.patrol_reticle_root, model="quad", color=RETICLE_DEFAULT, scale=(0.014, 0.0026), position=(0.015, 0, 0)),
            Entity(parent=self.patrol_reticle_root, model="quad", color=RETICLE_DEFAULT, scale=(0.0026, 0.014), position=(0, 0.015, 0)),
            Entity(parent=self.patrol_reticle_root, model="quad", color=RETICLE_DEFAULT, scale=(0.0026, 0.014), position=(0, -0.015, 0)),
        ]

        # Floating red whistle prompt when aimed at a violator
        self.hint_panel = self._make_panel(
            self.patrol_reticle_root,
            Vec2(0.0, -0.072),
            Vec2(0.68, 0.068),
            use_pill=True,
            bg=color.rgba32(42, 10, 14, 224),
            border=RETICLE_ALERT,
            tex_tint=PANEL_DANGER_TINT,
        )
        self.hint_title = _safe_text(
            self.hint_panel,
            "[CLICK / E] BLOW WHISTLE — VIOLATION DETECTED",
            position=(0.0, 0.012, -0.01),
            origin=(0, 0),
            scale=0.66,
            color=color.rgb32(255, 118, 118),
        )
        self.hint_sub = _safe_text(
            self.hint_panel,
            "",
            position=(0.0, -0.015, -0.01),
            origin=(0, 0),
            scale=0.56,
            color=TEXT_PRIMARY,
        )
        self.hint_panel.enabled = False

        # Off-screen directional violation warning pills
        edge_x = self._half_w - 0.145
        self.offscreen_left_pill = self._make_panel(
            self.patrol_reticle_root,
            Vec2(-edge_x, 0.0),
            Vec2(0.24, 0.056),
            use_pill=True,
            bg=color.rgba32(52, 14, 14, 226),
            border=COL_DANGER,
            tex_tint=PANEL_DANGER_TINT,
        )
        self.offscreen_left_text = _safe_text(
            self.offscreen_left_pill,
            "< VIOLATION",
            position=(0, 0, -0.01),
            origin=(0, 0),
            scale=0.70,
            color=color.rgb32(255, 120, 96),
        )
        self.offscreen_left_pill.enabled = False

        self.offscreen_right_pill = self._make_panel(
            self.patrol_reticle_root,
            Vec2(edge_x, 0.0),
            Vec2(0.24, 0.056),
            use_pill=True,
            bg=color.rgba32(52, 14, 14, 226),
            border=COL_DANGER,
            tex_tint=PANEL_DANGER_TINT,
        )
        self.offscreen_right_text = _safe_text(
            self.offscreen_right_pill,
            "VIOLATION >",
            position=(0, 0, -0.01),
            origin=(0, 0),
            scale=0.70,
            color=color.rgb32(255, 120, 96),
        )
        self.offscreen_right_pill.enabled = False

        # Subtle bottom patrol controls bar
        self.patrol_controls_bg = self._make_panel(
            self.patrol_reticle_root,
            Vec2(0.14, -0.455),
            Vec2(0.84, 0.046),
            use_pill=True,
        )
        self.patrol_controls_text = _safe_text(
            self.patrol_controls_bg,
            "[Mouse] Look   [WASD] Move Post   [Click / E] Blow Whistle   [ESC] Pause",
            position=(0, 0, -0.01),
            origin=(0, 0),
            scale=0.60,
            color=TEXT_MUTED,
        )

    # ------------------------------------------------------------------
    # Phase 2: Confrontation Top Card (Driver, Violation, Anger Meter)
    # ------------------------------------------------------------------

    def _build_confrontation_top(self) -> None:
        w, h = 0.58, 0.178
        y = 0.5 - h * 0.5 - 0.018
        # Centered at x = -0.115 so it sits cleanly between Top-Left and Top-Right
        self.confront_top_panel = self._make_panel(self.ui_parent, Vec2(-0.115, y), Vec2(w, h))

        self.ct_persona = _safe_text(
            self.confront_top_panel,
            "DRIVER: Ramesh (Auto Driver)",
            position=(-w * 0.5 + 0.018, h * 0.5 - 0.016, -0.01),
            origin=(-0.5, 0.5),
            scale=0.76,
            color=BTP_GOLD,
        )
        self.ct_emergency_badge = _safe_text(
            self.confront_top_panel,
            "",
            position=(w * 0.5 - 0.018, h * 0.5 - 0.016, -0.01),
            origin=(0.5, 0.5),
            scale=0.58,
            color=COL_CALM,
        )
        self.ct_violation = _safe_text(
            self.confront_top_panel,
            "VIOLATION: Red light jump",
            position=(-w * 0.5 + 0.018, h * 0.5 - 0.048, -0.01),
            origin=(-0.5, 0.5),
            scale=0.66,
            color=TEXT_PRIMARY,
        )

        self.ct_anger_label = _safe_text(
            self.confront_top_panel,
            "ANGER METER: 60%",
            position=(-w * 0.5 + 0.018, h * 0.5 - 0.086, -0.01),
            origin=(-0.5, 0.5),
            scale=0.70,
            color=COL_WARN,
        )
        _safe_text(
            self.confront_top_panel,
            "<=30% Calm  |  >=85% Challan Risk  |  100% Brawl",
            position=(w * 0.5 - 0.018, h * 0.5 - 0.088, -0.01),
            origin=(0.5, 0.5),
            scale=0.50,
            color=TEXT_MUTED,
        )

        bar_w = self._anger_fill_max_w
        bar_y = h * 0.5 - 0.134
        Entity(
            parent=self.confront_top_panel,
            model="quad",
            color=color.rgba32(22, 32, 46, 240),
            scale=(bar_w, 0.026),
            position=(0, bar_y, -0.005),
        )
        self.ct_anger_fill = Entity(
            parent=self.confront_top_panel,
            model="quad",
            origin=(-0.5, 0),
            color=COL_WARN,
            scale=(bar_w * 0.6, 0.020),
            position=(-bar_w * 0.5, bar_y, -0.01),
        )

    # ------------------------------------------------------------------
    # Phase 2: Confrontation Bottom Card (Dialogue, Tones, Input, Resolve)
    # ------------------------------------------------------------------

    def _build_confrontation_bottom(self) -> None:
        w, h = 0.86, 0.365
        y = -0.5 + h * 0.5 + 0.018
        self.confront_bottom_panel = self._make_panel(self.ui_parent, Vec2(0.0, y), Vec2(w, h))

        self.cb_speaker = _safe_text(
            self.confront_bottom_panel,
            "Ramesh (Auto Driver) says:",
            position=(-w * 0.5 + 0.022, h * 0.5 - 0.016, -0.01),
            origin=(-0.5, 0.5),
            scale=0.72,
            color=BTP_GOLD,
        )
        self.cb_thinking = _safe_text(
            self.confront_bottom_panel,
            "",
            position=(0.06, h * 0.5 - 0.016, -0.01),
            origin=(0, 0.5),
            scale=0.64,
            color=INTEL_CYAN,
        )
        self.cb_delta_badge = _safe_text(
            self.confront_bottom_panel,
            "",
            position=(w * 0.5 - 0.022, h * 0.5 - 0.016, -0.01),
            origin=(0.5, 0.5),
            scale=0.68,
            color=TEXT_MUTED,
        )
        self.cb_dialogue = _safe_text(
            self.confront_bottom_panel,
            "...",
            position=(-w * 0.5 + 0.022, h * 0.5 - 0.048, -0.01),
            origin=(-0.5, 0.5),
            scale=0.66,
            color=TEXT_PRIMARY,
            wordwrap=56,
        )

        # 3 quick tone buttons
        btn_y = -0.004
        btn_w = 0.264
        btn_h = 0.044
        btn_specs = [
            (-0.278, "[1] Calm & Firm", color.rgb32(28, 98, 152), "1"),
            (0.0, "[2] Empathetic", color.rgb32(30, 122, 86), "2"),
            (0.278, "[3] Strict / Aggressive", color.rgb32(152, 52, 48), "3"),
        ]
        self.tone_buttons: list[Button] = []
        for bx, label, bcol, tone_key in btn_specs:
            btn = _safe_button(
                self.confront_bottom_panel,
                text=label,
                position=(bx, btn_y, -0.01),
                scale=(btn_w, btn_h),
                bg_color=bcol,
                text_size=0.68,
                on_click=lambda k=tone_key: self._handle_tone_click(k),
            )
            self.tone_buttons.append(btn)

        # Custom free-text InputField + Send button
        input_y = -0.068
        self.input_field = InputField(
            parent=self.confront_bottom_panel,
            default_value="",
            max_lines=1,
            character_limit=120,
            position=(-0.095, input_y, -0.01),
            scale=(0.63, 0.044),
            color=color.rgba32(18, 28, 42, 242),
            text_color=TEXT_PRIMARY,
        )
        try:
            self.input_field.on_submit = self.submit_custom_input
        except Exception:
            pass

        self.send_button = _safe_button(
            self.confront_bottom_panel,
            text="Send [Enter]",
            position=(0.315, input_y, -0.01),
            scale=(0.175, 0.044),
            bg_color=color.rgb32(42, 132, 206),
            text_size=0.68,
            on_click=self.submit_custom_input,
        )

        # Direct Resolution Action Row: [ISSUE CHALLAN Rs.500] and [LET GO WITH WARNING]
        resolve_y = -0.136
        self.challan_button = _safe_button(
            self.confront_bottom_panel,
            text="[4] ISSUE CHALLAN Rs.500",
            position=(-0.205, resolve_y, -0.01),
            scale=(0.39, 0.050),
            bg_color=color.rgb32(184, 122, 24),
            text_size=0.72,
            on_click=self._handle_issue_challan,
        )
        self.warning_button = _safe_button(
            self.confront_bottom_panel,
            text="[5] LET GO WITH WARNING",
            position=(0.205, resolve_y, -0.01),
            scale=(0.39, 0.050),
            bg_color=color.rgb32(34, 136, 98),
            text_size=0.72,
            on_click=self._handle_let_go_warning,
        )

    # ------------------------------------------------------------------
    # Toast & Full-State Modal Screens (START, PAUSED, ESCALATED, SHIFT_OVER)
    # ------------------------------------------------------------------

    def _build_toast_banner(self) -> None:
        self.toast_panel = self._make_panel(
            self.ui_parent,
            Vec2(0.0, 0.19),
            Vec2(0.76, 0.068),
            use_pill=True,
            bg=color.rgba32(14, 24, 38, 236),
            border=BTP_GOLD,
            tex_tint=PANEL_GOLD_TINT,
        )
        self.toast_text = _safe_text(
            self.toast_panel,
            "",
            position=(0, 0, -0.01),
            origin=(0, 0),
            scale=0.72,
            color=TEXT_PRIMARY,
        )
        self.toast_panel.enabled = False

    def _build_start_overlay(self) -> None:
        self.start_root = Entity(parent=self.ui_parent, position=(0, 0, -0.02), scale=1)
        Entity(
            parent=self.start_root,
            model="quad",
            color=color.rgba32(6, 10, 18, 185),
            scale=(self._half_w * 2.2, 1.1),
            position=(0, 0, 0.04),
        )

        w, h = 0.94, 0.68
        card = self._make_panel(
            self.start_root,
            Vec2(0.0, 0.0),
            Vec2(w, h),
            bg=GLASS_BG_DARK,
            border=INTEL_CYAN,
        )

        _safe_text(
            card,
            "NAMMA COP: JUNCTION DUTY",
            position=(0, h * 0.5 - 0.058, -0.01),
            origin=(0, 0),
            scale=1.42,
            color=BTP_GOLD,
        )
        _safe_text(
            card,
            "Silk Board Monsoon  •  Maxed-Out Split-Compute Intel AI PC Edition",
            position=(0, h * 0.5 - 0.112, -0.01),
            origin=(0, 0),
            scale=0.76,
            color=INTEL_CYAN,
        )
        _safe_text(
            card,
            "dGPU RTX 3050 6GB: 1080p 4x MSAA, Bloom, Wet-Asphalt Shaders & Bullet Ragdoll\n"
            "Intel i5-12450HX: 100% Offline OpenVINO GenAI Asynchronous Dialogue Thread",
            position=(0, h * 0.5 - 0.168, -0.01),
            origin=(0, 0),
            scale=0.60,
            color=TEXT_MUTED,
        )

        _safe_text(
            card,
            "QUICK SHIFT CONTROLS (03:00 BEAT)",
            position=(0, 0.088, -0.01),
            origin=(0, 0),
            scale=0.76,
            color=BTP_GOLD,
        )
        _safe_text(
            card,
            "• Patrol        : [Mouse] Look  |  [WASD] Move Beat Post  |  [Click / E] Blow Whistle\n"
            "• Red Crosshair : Signals, No-Helmet Riders & Wrong-Side Violators in range\n"
            "• Confrontation : [1] Calm  [2] Empathetic  [3] Strict  or type your own reply\n"
            "• Resolution    : Calm anger <=30% before [Issue Challan Rs.500], or [Let Go] for\n"
            "                  verified medical emergencies (beware fake excuses & 100% brawls!)\n"
            "• Pause Menu    : Press [ESC] anytime to adjust Mouse Sensitivity or Restart",
            position=(-0.41, 0.045, -0.01),
            origin=(-0.5, 0.5),
            scale=0.62,
            color=TEXT_PRIMARY,
        )

        _safe_button(
            card,
            text="START SHIFT [Enter]",
            position=(-0.15, -h * 0.5 + 0.075, -0.01),
            scale=(0.30, 0.064),
            bg_color=color.rgb32(34, 146, 92),
            text_size=0.80,
            on_click=self._handle_start_shift,
        )
        _safe_button(
            card,
            text="QUIT",
            position=(0.18, -h * 0.5 + 0.075, -0.01),
            scale=(0.20, 0.064),
            bg_color=color.rgb32(138, 52, 54),
            text_size=0.80,
            on_click=self._handle_quit_game,
        )

    def _build_pause_overlay(self) -> None:
        self.pause_root = Entity(parent=self.ui_parent, position=(0, 0, -0.03), scale=1)
        Entity(
            parent=self.pause_root,
            model="quad",
            color=color.rgba32(6, 10, 18, 175),
            scale=(self._half_w * 2.2, 1.1),
            position=(0, 0, 0.04),
        )

        w, h = 0.56, 0.50
        card = self._make_panel(
            self.pause_root,
            Vec2(0.0, 0.0),
            Vec2(w, h),
            bg=GLASS_BG_DARK,
            border=INTEL_CYAN,
        )

        _safe_text(
            card,
            "SHIFT PAUSED",
            position=(0, h * 0.5 - 0.052, -0.01),
            origin=(0, 0),
            scale=1.18,
            color=BTP_GOLD,
        )

        _safe_text(
            card,
            "Mouse Sensitivity",
            position=(-0.21, 0.095, -0.01),
            origin=(-0.5, 0),
            scale=0.70,
            color=TEXT_PRIMARY,
        )
        self.pause_sens_val = _safe_text(
            card,
            "1.00x",
            position=(0.21, 0.095, -0.01),
            origin=(0.5, 0),
            scale=0.70,
            color=INTEL_CYAN,
        )

        self.sensitivity_slider = Slider(
            min=0.4,
            max=2.0,
            default=1.0,
            step=0.05,
            dynamic=True,
            text="",
            parent=card,
            position=(-0.21, 0.048, -0.01),
            scale=0.84,
            bar_color=color.rgba32(34, 52, 76, 235),
        )
        try:
            self.sensitivity_slider.on_value_changed = self._handle_sensitivity_change
        except Exception:
            pass

        _safe_button(
            card,
            text="RESUME [ESC]",
            position=(0.0, -0.042, -0.01),
            scale=(0.36, 0.056),
            bg_color=color.rgb32(36, 142, 92),
            text_size=0.76,
            on_click=self._handle_resume,
        )
        _safe_button(
            card,
            text="RESTART SHIFT [R]",
            position=(0.0, -0.112, -0.01),
            scale=(0.36, 0.054),
            bg_color=color.rgb32(42, 118, 186),
            text_size=0.74,
            on_click=self._handle_restart_shift,
        )
        _safe_button(
            card,
            text="QUIT TO DESKTOP",
            position=(0.0, -0.180, -0.01),
            scale=(0.36, 0.054),
            bg_color=color.rgb32(146, 52, 54),
            text_size=0.74,
            on_click=self._handle_quit_game,
        )
        self.pause_root.enabled = False

    def _build_escalated_overlay(self) -> None:
        w, h = 0.74, 0.36
        self.escalated_panel = self._make_panel(
            self.ui_parent,
            Vec2(0.0, 0.02),
            Vec2(w, h),
            bg=color.rgba32(36, 10, 14, 240),
            border=COL_DANGER,
            tex_tint=PANEL_DANGER_TINT,
        )
        _safe_text(
            self.escalated_panel,
            "STREET BRAWL / RAGDOLL ESCALATION!",
            position=(0, h * 0.5 - 0.048, -0.01),
            origin=(0, 0),
            scale=1.12,
            color=COL_DANGER,
        )
        self.esc_reason = _safe_text(
            self.escalated_panel,
            "Commuter anger reached 100% — argument turned into a scuffle!",
            position=(0, 0.032, -0.01),
            origin=(0, 0),
            scale=0.74,
            color=TEXT_PRIMARY,
            wordwrap=52,
        )
        _safe_text(
            self.escalated_panel,
            "Encounter Failed  |  Brawls +1  |  Discipline -10%",
            position=(0, -0.036, -0.01),
            origin=(0, 0),
            scale=0.72,
            color=COL_WARN,
        )

        _safe_button(
            self.escalated_panel,
            text="Continue Patrol [Enter]",
            position=(-0.16, -0.115, -0.01),
            scale=(0.28, 0.056),
            bg_color=color.rgb32(42, 128, 198),
            text_size=0.74,
            on_click=self._handle_continue_patrol,
        )
        _safe_button(
            self.escalated_panel,
            text="Restart Shift [R]",
            position=(0.16, -0.115, -0.01),
            scale=(0.25, 0.056),
            bg_color=color.rgb32(156, 54, 48),
            text_size=0.74,
            on_click=self._handle_restart_shift,
        )
        self.escalated_panel.enabled = False

    def _build_shift_over_overlay(self) -> None:
        self.shift_over_root = Entity(parent=self.ui_parent, position=(0, 0, -0.02), scale=1)
        Entity(
            parent=self.shift_over_root,
            model="quad",
            color=color.rgba32(6, 10, 18, 185),
            scale=(self._half_w * 2.2, 1.1),
            position=(0, 0, 0.04),
        )

        w, h = 0.80, 0.60
        card = self._make_panel(
            self.shift_over_root,
            Vec2(0.0, 0.0),
            Vec2(w, h),
            bg=GLASS_BG_DARK,
            border=BTP_GOLD,
            tex_tint=PANEL_GOLD_TINT,
        )
        _safe_text(
            card,
            "END-OF-SHIFT SCORECARD — SILK BOARD",
            position=(0, h * 0.5 - 0.048, -0.01),
            origin=(0, 0),
            scale=1.10,
            color=BTP_GOLD,
        )
        self.so_grade_badge = _safe_text(
            card,
            "GRADE: A",
            position=(0, h * 0.5 - 0.112, -0.01),
            origin=(0, 0),
            scale=1.42,
            color=COL_CALM,
        )
        self.so_rank_sub = _safe_text(
            card,
            "STEADY BENGALURU TRAFFIC OFFICER",
            position=(0, h * 0.5 - 0.164, -0.01),
            origin=(0, 0),
            scale=0.74,
            color=INTEL_CYAN,
        )
        self.so_summary = _safe_text(
            card,
            "",
            position=(0, -0.022, -0.01),
            origin=(0, 0),
            scale=0.76,
            color=TEXT_PRIMARY,
        )

        _safe_button(
            card,
            text="PLAY AGAIN [R]",
            position=(-0.16, -h * 0.5 + 0.068, -0.01),
            scale=(0.27, 0.058),
            bg_color=color.rgb32(36, 142, 88),
            text_size=0.76,
            on_click=self._handle_restart_shift,
        )
        _safe_button(
            card,
            text="QUIT [ESC]",
            position=(0.16, -h * 0.5 + 0.068, -0.01),
            scale=(0.24, 0.058),
            bg_color=color.rgb32(132, 50, 54),
            text_size=0.76,
            on_click=self._handle_quit_game,
        )
        self.shift_over_root.enabled = False

    # ------------------------------------------------------------------
    # Callbacks & Input Helpers
    # ------------------------------------------------------------------

    def _handle_start_shift(self) -> None:
        if self.on_start_shift is not None:
            self.on_start_shift()

    def _handle_resume(self) -> None:
        if self.on_resume is not None:
            self.on_resume()

    def _handle_sensitivity_change(self) -> None:
        try:
            val = float(self.sensitivity_slider.value)
        except Exception:
            val = 1.0
        self.pause_sens_val.text = f"{val:.2f}x"
        if self.on_sensitivity_changed is not None:
            self.on_sensitivity_changed(val)

    def _handle_tone_click(self, tone_key: str) -> None:
        if self._current_state != "CONFRONTATION" or self._is_ai_thinking:
            return
        reply = TONE_PRESETS.get(tone_key)
        if reply and self.on_tone_selected is not None:
            self.on_tone_selected(reply)

    def _handle_issue_challan(self) -> None:
        if self._current_state != "CONFRONTATION" or self._is_ai_thinking:
            return
        if self.on_issue_challan is not None:
            self.on_issue_challan()

    def _handle_let_go_warning(self) -> None:
        if self._current_state != "CONFRONTATION" or self._is_ai_thinking:
            return
        if self.on_let_go_warning is not None:
            self.on_let_go_warning()

    def submit_custom_input(self) -> None:
        """Submit the current custom InputField text if non-empty."""
        if self._current_state != "CONFRONTATION" or self._is_ai_thinking:
            return
        raw = getattr(self.input_field, "text", "") or ""
        cleaned = raw.replace("\n", " ").replace("\r", " ").strip()
        if not cleaned:
            return
        self.clear_input()
        if self.on_custom_submit is not None:
            self.on_custom_submit(cleaned)

    def clear_input(self) -> None:
        try:
            self.input_field.text = ""
            if hasattr(self.input_field, "text_field") and self.input_field.text_field is not None:
                self.input_field.text_field.text = ""
                if hasattr(self.input_field.text_field, "cursor"):
                    self.input_field.text_field.cursor.position = (0, 0)
            self.input_field.active = False
        except Exception:
            pass

    def is_typing(self) -> bool:
        """Return True while the player is actively typing inside the custom InputField."""
        if not self.confront_bottom_panel.enabled:
            return False
        try:
            if bool(getattr(self.input_field, "active", False)):
                return True
            tf = getattr(self.input_field, "text_field", None)
            if tf is not None and bool(getattr(tf, "active", False)):
                return True
        except Exception:
            pass
        return False

    def _handle_continue_patrol(self) -> None:
        if self.on_continue_patrol is not None:
            self.on_continue_patrol()

    def _handle_restart_shift(self) -> None:
        if self.on_restart_shift is not None:
            self.on_restart_shift()

    def _handle_quit_game(self) -> None:
        if self.on_quit_game is not None:
            self.on_quit_game()

    # ------------------------------------------------------------------
    # State & Data Updates
    # ------------------------------------------------------------------

    def set_state(self, state: str) -> None:
        """Show/hide HUD sections cleanly for all 6 game states."""
        self._current_state = state

        is_start = state == "START"
        is_patrol = state == "PATROL"
        is_confront = state == "CONFRONTATION"
        is_escalated = state == "ESCALATED"
        is_paused = state == "PAUSED"
        is_over = state == "SHIFT_OVER"

        show_gameplay_hud = not is_start and not is_over
        self.top_left_panel.enabled = show_gameplay_hud
        self.top_right_panel.enabled = True
        self.bottom_left_panel.enabled = show_gameplay_hud

        self.start_root.enabled = is_start
        self.pause_root.enabled = is_paused
        self.patrol_reticle_root.enabled = is_patrol
        self.confront_top_panel.enabled = is_confront or is_escalated
        self.confront_bottom_panel.enabled = is_confront
        self.escalated_panel.enabled = is_escalated
        self.shift_over_root.enabled = is_over

        if state in ("START", "PAUSED", "ESCALATED", "SHIFT_OVER"):
            self.toast_panel.enabled = False
            self._toast_timer = 0.0

        if not is_confront:
            self.clear_input()
            self.set_ai_thinking(False)

        if is_patrol:
            self.offscreen_left_pill.enabled = False
            self.offscreen_right_pill.enabled = False
            self.tl_alert_bg.color = color.rgba32(16, 42, 66, 210)
            self.tl_alert_text.text = "JUNCTION CLEAR — WATCH SIGNALS"
            self.tl_alert_text.color = INTEL_CYAN
        elif is_escalated:
            self.tl_alert_text.text = "ALERT: STREET BRAWL IN PROGRESS!"
            self.tl_alert_text.color = COL_DANGER
            self.tl_alert_bg.color = color.rgba32(72, 14, 18, 235)

    def set_ai_thinking(self, thinking: bool, speaker: str = "") -> None:
        """Toggle non-blocking 'Driver is responding...' indicator & lock inputs while running."""
        self._is_ai_thinking = bool(thinking)
        if speaker:
            self._thinking_speaker = speaker.split("(")[0].strip() or "Driver"
        if not self._is_ai_thinking:
            self.cb_thinking.text = ""
        for btn in self.tone_buttons + [self.send_button, self.challan_button, self.warning_button]:
            try:
                btn.disabled = self._is_ai_thinking
            except Exception:
                pass

    def update_shift_and_signals(
        self,
        remaining_seconds: float,
        ns_signal: str,
        ew_signal: str,
        active_violation: str = "",
        active_violator_count: Optional[int] = None,
    ) -> None:
        if active_violator_count is not None:
            self._active_violator_count = max(0, int(active_violator_count))

        self.tl_timer.text = f"SHIFT: {_format_mmss(remaining_seconds)}"
        if remaining_seconds <= 15.0:
            self.tl_timer.color = COL_DANGER
        elif remaining_seconds <= 40.0:
            self.tl_timer.color = COL_WARN
        else:
            self.tl_timer.color = TEXT_PRIMARY

        self.tl_ns_text.text = f"NS: {ns_signal}"
        self.tl_ns_text.color = _signal_color(ns_signal)
        self.tl_ew_text.text = f"EW: {ew_signal}"
        self.tl_ew_text.color = _signal_color(ew_signal)

        if self._current_state == "CONFRONTATION" and active_violation:
            self.tl_alert_text.text = f"VIOLATION: {active_violation.upper()}"
            self.tl_alert_text.color = BTP_GOLD
            self.tl_alert_bg.color = color.rgba32(58, 42, 12, 225)
        elif self._current_state == "PATROL":
            if self._active_violator_count > 0:
                self.tl_alert_text.text = f"VIOLATION ACTIVE ({self._active_violator_count})"
                self.tl_alert_text.color = color.rgb32(255, 112, 112)
            else:
                self.tl_alert_text.text = "JUNCTION CLEAR — WATCH SIGNALS"
                self.tl_alert_text.color = INTEL_CYAN
                self.tl_alert_bg.color = color.rgba32(16, 42, 66, 210)

    def update_targeting_info(self, info: dict[str, Any], pullover_status: Optional[str] = None) -> None:
        if self._current_state != "PATROL":
            return

        hint_text = info.get("targeted_hint")
        is_aimed = bool(info.get("is_violator_aimed", False))
        self._is_violator_aimed = is_aimed
        self._offscreen_left = bool(info.get("offscreen_left", False)) and not is_aimed and not pullover_status
        self._offscreen_right = bool(info.get("offscreen_right", False)) and not is_aimed and not pullover_status

        if "active_violator_count" in info:
            self._active_violator_count = max(0, int(info.get("active_violator_count", 0)))

        if pullover_status:
            self.hint_panel.enabled = True
            self.hint_title.text = pullover_status
            self.hint_title.color = COL_CALM
            self.hint_sub.text = "Vehicle pulling over to Beat Post #04..."
            for part in self._reticle_parts:
                part.color = COL_CALM
        elif is_aimed:
            self.hint_panel.enabled = True
            self.hint_title.text = "[CLICK / E] BLOW WHISTLE — VIOLATION DETECTED"
            self.hint_title.color = color.rgb32(255, 118, 118)
            self.hint_sub.text = str(hint_text or "")
            for part in self._reticle_parts:
                part.color = RETICLE_ALERT
        else:
            self.hint_panel.enabled = False
            for part in self._reticle_parts:
                part.color = RETICLE_DEFAULT

        self.offscreen_left_pill.enabled = self._offscreen_left
        self.offscreen_right_pill.enabled = self._offscreen_right

    def update_targeting_hint(self, hint_text: Optional[str], pullover_status: Optional[str] = None) -> None:
        """Legacy helper wrapper around `update_targeting_info`."""
        self.update_targeting_info(
            {
                "targeted_hint": hint_text,
                "is_violator_aimed": bool(hint_text),
                "offscreen_left": False,
                "offscreen_right": False,
                "active_violator_count": 1 if hint_text else 0,
            },
            pullover_status=pullover_status,
        )

    def update_telemetry(
        self,
        latency_ms: float,
        device: str = "CPU",
        using_openvino: bool = False,
        backend_label: str = "Intel OpenVINO GenAI",
    ) -> None:
        dev_str = (device or "CPU").upper()
        hw_tag = f"CPU: i5-12450HX" if dev_str == "CPU" else f"Device: {dev_str}"
        self.tr_telemetry.text = (
            f"Intel OpenVINO GenAI | {hw_tag} | {float(latency_ms):.1f}ms | 100% Offline"
        )
        if using_openvino:
            self.tr_backend_sub.text = "Backend: OpenVINO IR (Qwen2.5-1.5B INT4 | 100% On-Device)"
            self.tr_backend_sub.color = COL_CALM
        else:
            self.tr_backend_sub.text = f"Backend: Offline Persona Engine (i5-12450HX) | {backend_label}"
            self.tr_backend_sub.color = TEXT_MUTED

    def update_stats(
        self,
        discipline: int,
        empathy: int,
        challans_count: int = 0,
        challans_rupees: int = 0,
        warnings: int = 0,
        de_escalations: int = 0,
        brawls: int = 0,
        shift_score: int = 0,
    ) -> None:
        self.bl_stats.text = (
            f"Discipline : {discipline}%   |  Empathy : {empathy}%\n"
            f"Challans   : Rs.{challans_rupees} ({challans_count})  |  Warnings: {warnings}\n"
            f"De-esc/Brawl: {de_escalations} / {brawls}\n"
            f"Shift Score: {shift_score}"
        )

    def update_confrontation(
        self,
        persona: str,
        violation: str,
        anger: int,
        dialogue: str,
        anger_delta: Optional[int] = None,
        is_genuine_emergency: bool = False,
    ) -> None:
        clamped_anger = max(0, min(100, int(anger)))
        self._current_anger = clamped_anger
        self._target_anger = clamped_anger
        if anger_delta is None:
            self._displayed_anger = float(clamped_anger)

        self.ct_persona.text = f"DRIVER: {persona}"
        self.ct_violation.text = f"VIOLATION: {violation}"

        if is_genuine_emergency:
            self.ct_emergency_badge.text = "[!] EMERGENCY VERIFIED"
            self.ct_emergency_badge.color = COL_CALM
        else:
            self.ct_emergency_badge.text = ""

        a_col = _anger_color(clamped_anger)
        self.ct_anger_label.text = f"ANGER METER: {clamped_anger}%"
        self.ct_anger_label.color = a_col

        fill_w = max(0.004, self._anger_fill_max_w * (self._displayed_anger / 100.0))
        self.ct_anger_fill.scale_x = fill_w
        self.ct_anger_fill.color = a_col

        self.cb_speaker.text = f"{persona} says:"
        self.cb_dialogue.text = f'"{dialogue}"'

        if anger_delta is None:
            self.cb_delta_badge.text = "Initial Pull-Over"
            self.cb_delta_badge.color = TEXT_MUTED
        elif anger_delta < 0:
            self.cb_delta_badge.text = f"Anger {anger_delta:+d}%"
            self.cb_delta_badge.color = COL_CALM
        elif anger_delta > 0:
            self.cb_delta_badge.text = f"Anger {anger_delta:+d}%"
            self.cb_delta_badge.color = COL_DANGER
        else:
            self.cb_delta_badge.text = "Anger +0%"
            self.cb_delta_badge.color = COL_WARN

    def show_toast(self, message: str, tone_color=TEXT_PRIMARY, duration: float = 3.5) -> None:
        self.toast_text.text = message
        self.toast_text.color = tone_color
        self.toast_panel.enabled = True
        self._toast_timer = max(0.5, float(duration))

    def show_escalated(self, reason: str, persona: str) -> None:
        self.esc_reason.text = f"{persona}: {reason}"
        self.set_state("ESCALATED")

    def show_shift_over(
        self,
        discipline: int,
        empathy: int,
        challans_count: int,
        challans_rupees: int,
        warnings: int,
        de_escalations: int,
        brawls: int,
        shift_score: int,
        grade: str,
    ) -> None:
        grade_colors = {
            "S": BTP_GOLD,
            "A": COL_CALM,
            "B": INTEL_CYAN,
            "C": COL_WARN,
        }
        rank_titles = {
            "S": "EXEMPLARY SILK BOARD INSPECTOR",
            "A": "COMMENDED BENGALURU TRAFFIC OFFICER",
            "B": "STEADY JUNCTION CONSTABLE",
            "C": "NEEDS DE-ESCALATION TRAINING",
        }
        g = grade.upper()
        self.so_grade_badge.text = f"FINAL GRADE: {g}"
        self.so_grade_badge.color = grade_colors.get(g, INTEL_CYAN)
        self.so_rank_sub.text = f"{rank_titles.get(g, 'TRAFFIC OFFICER')}  •  Shift Score: {shift_score}"

        self.so_summary.text = (
            f"Discipline             : {discipline}%\n"
            f"Empathy                : {empathy}%\n"
            f"Challans Collected     : Rs.{challans_rupees} ({challans_count} issued)\n"
            f"Warnings Issued        : {warnings}\n"
            f"De-escalations / Brawls: {de_escalations}  vs.  {brawls}\n\n"
            f"100% Offline Split-Compute: RTX 3050 6GB + Intel i5-12450HX OpenVINO GenAI"
        )
        self.set_state("SHIFT_OVER")

    def update(self, dt: float) -> None:
        self._anim_time += dt

        if self._toast_timer > 0.0:
            self._toast_timer = max(0.0, self._toast_timer - dt)
            if self._toast_timer <= 0.0:
                self.toast_panel.enabled = False

        # Smooth Anger Meter bar animation + pulsing red above 75%
        if self.confront_top_panel.enabled:
            diff = float(self._target_anger) - self._displayed_anger
            self._displayed_anger += diff * min(1.0, dt * 10.0)
            fill_w = max(0.004, self._anger_fill_max_w * (self._displayed_anger / 100.0))
            self.ct_anger_fill.scale_x = fill_w
            if self._target_anger >= 75:
                pulse = 0.5 + 0.5 * math.sin(self._anim_time * 9.0)
                self.ct_anger_fill.color = color.rgb32(
                    255,
                    int(44 + 62 * pulse),
                    int(44 + 44 * pulse),
                )
            else:
                self.ct_anger_fill.color = _anger_color(int(round(self._displayed_anger)))

        # Non-blocking AI thinking indicator ("Driver is responding...")
        if self._current_state == "CONFRONTATION" and self._is_ai_thinking:
            dots = "." * (int(self._anim_time * 3.0) % 4)
            self.cb_thinking.text = f"{self._thinking_speaker} is responding{dots}"

        # Flashing Violation Alert badge in Top-Left during Patrol
        if self._current_state == "PATROL" and self._active_violator_count > 0:
            flash = 0.5 + 0.5 * math.sin(self._anim_time * 6.5)
            self.tl_alert_bg.color = color.rgba32(
                int(68 + 70 * flash),
                int(18 + 12 * flash),
                int(20 + 12 * flash),
                225,
            )

        # Off-screen arrow & aimed crosshair pulse
        if self._current_state == "PATROL":
            pulse = 0.5 + 0.5 * math.sin(self._anim_time * 7.5)
            if self._is_violator_aimed:
                red_col = color.rgb32(255, int(36 + 70 * pulse), int(36 + 50 * pulse))
                for part in self._reticle_parts:
                    part.color = red_col
            if self._offscreen_left:
                self.offscreen_left_text.color = color.rgb32(255, int(92 + 90 * pulse), 72)
            if self._offscreen_right:
                self.offscreen_right_text.color = color.rgb32(255, int(92 + 90 * pulse), 72)
