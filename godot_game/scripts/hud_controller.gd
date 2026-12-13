class_name HUDController
extends CanvasLayer

## Glassmorphic GTA-inspired HUD for Namma Cop: Bengaluru Streets (Godot 4 Forward+).
## Built completely programmatically in _ready() so main.tscn needs zero pre-wired child nodes.

signal tone_selected(tone_id: String)
signal reply_submitted(text: String)
signal action_selected(action_id: String)
signal dialogue_closed()
signal resume_requested()

const GLASS_BG := Color(0.043, 0.071, 0.118, 0.84)        # #0B121ED6
const GLASS_BG_DEEP := Color(0.027, 0.047, 0.086, 0.92)
const CYAN_ACCENT := Color(0.22, 0.82, 0.96, 1.0)
const GOLD_ACCENT := Color(0.98, 0.77, 0.20, 1.0)
const EMERALD_ACCENT := Color(0.18, 0.86, 0.52, 1.0)
const CRIMSON_ACCENT := Color(0.95, 0.24, 0.26, 1.0)
const ORANGE_ACCENT := Color(0.98, 0.54, 0.16, 1.0)
const TEXT_PRIMARY := Color(0.94, 0.96, 0.99, 1.0)
const TEXT_MUTED := Color(0.66, 0.74, 0.84, 1.0)

const DEFAULT_TONES := [
	{"id": "calm", "label": "[1] Calm"},
	{"id": "empathy", "label": "[2] Empathy"},
	{"id": "firm", "label": "[3] Firm"},
]

var _root: Control

# Top-Left: Quest Tracker
var _quest_panel: PanelContainer
var _quest_title_label: Label
var _quest_obj_label: Label
var _quest_steps_label: Label
var _quest_progress_badge: Label
var _quest_timer_label: Label

# Center Crosshair & Context Interaction Prompt
var _crosshair_container: Control
var _crosshair_h: ColorRect
var _crosshair_v: ColorRect
var _crosshair_dot: ColorRect
var _prompt_panel: PanelContainer
var _prompt_label: Label

# Top-Right: Intel Telemetry Pill & Character Badge
var _telemetry_panel: PanelContainer
var _telemetry_dot: ColorRect
var _telemetry_label: Label
var _telemetry_sub_label: Label
var _char_panel: PanelContainer
var _char_badge_label: Label
var _char_stats_label: Label
var _stamina_bar: ProgressBar
var _controls_hint_label: Label

# Bottom-Left: Circular GTA Minimap
var _minimap: _MinimapControl

# Bottom-Center: Dialogue Box
var _dialogue_panel: PanelContainer
var _dlg_persona_label: Label
var _dlg_role_tag: Label
var _dlg_violation_label: Label
var _dlg_emergency_badge: Label
var _dlg_anger_bar: ProgressBar
var _dlg_anger_fill: StyleBoxFlat
var _dlg_anger_value_label: Label
var _dlg_delta_label: Label
var _dlg_speech_label: Label
var _dlg_waiting_label: Label
var _dlg_backend_label: Label
var _tones_row: HBoxContainer
var _tone_buttons: Array[Button] = []
var _custom_input: LineEdit
var _btn_send: Button
var _actions_row: HBoxContainer
var _action_buttons: Array[Button] = []

# Public Eye Phone Camera Viewfinder Overlay
var _phone_overlay: Control
var _phone_hint_label: Label
var _phone_rec_dot: ColorRect
var _shutter_flash: ColorRect

# Toast Notification Pill
var _toast_panel: PanelContainer
var _toast_label: Label
var _toast_tween: Tween

# Pause Overlay
var _pause_overlay: Control

# Runtime State
var _dialogue_open: bool = false
var _dialogue_role: String = "cop"
var _waiting_for_ai: bool = false
var _paused: bool = false
var _phone_active: bool = false
var _current_anger: float = 55.0
var _target_anger: float = 55.0
var _wait_anim_accum: float = 0.0
var _timer_pulse_accum: float = 0.0


func _ready() -> void:
	layer = 10
	process_mode = Node.PROCESS_MODE_ALWAYS
	_build_ui()
	set_telemetry({
		"fps": 60,
		"backend": "Intel OpenVINO GenAI",
		"device": "i5-12450HX",
		"using_openvino": false,
		"latency_ms": 0,
		"ns_signal": "GREEN",
		"ew_signal": "RED",
		"online": false,
	})
	set_character_info({
		"role": "cop",
		"name": "Constable Vikram",
		"stamina": 100.0,
		"karma": 50,
		"challans": 0,
		"reports": 0,
		"chai_count": 0,
		"camera_mode": "1st Person",
	})
	set_quest_info({
		"quest_id": "silk_board_rush",
		"title": "Silk Board Rush",
		"role": "cop",
		"description": "Pull over and peacefully de-escalate 2 traffic violators.",
		"steps": [],
		"timer": 0.0,
		"completed_count": 0,
		"total_quests": 3,
	})
	set_interaction_prompt("")
	set_phone_camera_mode(false)
	hide_dialogue()
	set_paused_visible(false)


func _process(delta: float) -> void:
	if _waiting_for_ai and _dlg_waiting_label != null and _dlg_waiting_label.visible:
		_wait_anim_accum += delta
		var dot_count := int(floor(_wait_anim_accum * 3.0)) % 4
		var dots := ".".repeat(dot_count)
		var speaker := "Citizen" if _dialogue_role == "civilian" else "Driver"
		_dlg_waiting_label.text = "%s is responding%s" % [speaker, dots]

	if _dialogue_open and absf(_current_anger - _target_anger) > 0.1:
		_current_anger = lerpf(_current_anger, _target_anger, clampf(delta * 9.0, 0.0, 1.0))
		_apply_anger_visual(_current_anger)

	if _phone_active and _phone_rec_dot != null:
		_timer_pulse_accum += delta
		_phone_rec_dot.modulate.a = 0.4 + 0.6 * absf(sin(_timer_pulse_accum * 3.5))


# ------------------------------------------------------------------------------
# PUBLIC API CONTRACT (main.gd)
# ------------------------------------------------------------------------------

func set_character_info(info: Dictionary) -> void:
	var role_raw: String = str(info.get("role", "cop")).strip_edges().to_lower()
	var is_civ := role_raw in ["civilian", "citizen", "aarav"]
	var raw_name: String = str(info.get("name", "Aarav" if is_civ else "Constable Vikram")).strip_edges()
	var short_name := raw_name.replace("Constable ", "").to_upper()
	if short_name.is_empty():
		short_name = "AARAV" if is_civ else "VIKRAM"

	var badge_role := "CIVILIAN" if is_civ else "COP"
	_char_badge_label.text = "%s [%s]" % [short_name, badge_role]
	_char_badge_label.add_theme_color_override("font_color", GOLD_ACCENT if is_civ else CYAN_ACCENT)

	var karma: int = int(info.get("karma", 50))
	var challans: int = int(info.get("challans", 0))
	var reports: int = int(info.get("reports", 0))
	var chai_count: int = int(info.get("chai_count", 0))
	var cam_mode: String = str(info.get("camera_mode", "1st Person"))

	if is_civ:
		_char_stats_label.text = "Karma: %d  •  Public Eye: %d  •  Chai: %d" % [karma, reports, chai_count]
		_controls_hint_label.text = "[TAB] Switch  [V] Cam (%s)  [P] Public Eye  [E] Interact" % cam_mode
	else:
		_char_stats_label.text = "Karma: %d  •  Challans: %d (Rs.%d)" % [karma, challans, challans * 500]
		_controls_hint_label.text = "[TAB] Switch  [V] Cam (%s)  [F] Whistle  [E] Interact" % cam_mode

	_stamina_bar.value = clampf(float(info.get("stamina", 100.0)), 0.0, 100.0)

	var char_style := _char_panel.get_theme_stylebox("panel") as StyleBoxFlat
	if char_style != null:
		char_style.border_color = Color(GOLD_ACCENT.r, GOLD_ACCENT.g, GOLD_ACCENT.b, 0.72) if is_civ else Color(CYAN_ACCENT.r, CYAN_ACCENT.g, CYAN_ACCENT.b, 0.72)


func set_telemetry(info: Dictionary) -> void:
	var fps: int = int(round(float(info.get("fps", Engine.get_frames_per_second()))))
	var latency_ms: int = maxi(0, int(round(float(info.get("latency_ms", 0.0)))))
	var is_online: bool = bool(info.get("online", false))
	var using_ov: bool = bool(info.get("using_openvino", false))
	var raw_dev: String = str(info.get("device", "i5-12450HX")).strip_edges()
	var dev_str := "CPU: i5-12450HX" if (raw_dev.is_empty() or raw_dev.to_upper() == "CPU") else ("CPU: " + raw_dev if not raw_dev.to_upper().begins_with("CPU") else raw_dev)

	var status_label := "Offline" if is_online else "Fallback"
	var backend_str: String = "Intel OpenVINO GenAI" if (using_ov or not is_online) else str(info.get("backend", "Intel OpenVINO GenAI"))
	if backend_str.is_empty():
		backend_str = "Intel OpenVINO GenAI"

	_telemetry_label.text = "%s | %s | %dms | %s" % [backend_str, dev_str, latency_ms, status_label]
	_telemetry_dot.color = EMERALD_ACCENT if (is_online and using_ov) else (CYAN_ACCENT if is_online else GOLD_ACCENT)

	var ns_sig: String = str(info.get("ns_signal", "GREEN")).to_upper()
	var ew_sig: String = str(info.get("ew_signal", "RED")).to_upper()
	_telemetry_sub_label.text = "RTX 3050 Forward+ • %d FPS   |   Signals  NS: %s  •  EW: %s" % [fps, ns_sig, ew_sig]


func set_quest_info(info: Dictionary) -> void:
	var title: String = str(info.get("title", "Bengaluru Beat Patrol"))
	var desc: String = str(info.get("description", "Patrol Silk Board Junction."))
	var completed: int = int(info.get("completed_count", 0))
	var total_q: int = maxi(1, int(info.get("total_quests", 3)))
	var timer_sec: float = float(info.get("timer", 0.0))
	var quest_role: String = str(info.get("role", "cop")).to_upper()

	_quest_title_label.text = "[%s] %s" % [quest_role, title]
	_quest_obj_label.text = desc
	_quest_progress_badge.text = "QUEST %d / %d" % [mini(completed + 1, total_q) if completed < total_q else total_q, total_q]

	var steps_val: Variant = info.get("steps", [])
	if steps_val is Array and (steps_val as Array).size() > 0:
		var lines: PackedStringArray = []
		for s in (steps_val as Array):
			lines.append("• " + str(s))
		_quest_steps_label.text = "\n".join(lines)
		_quest_steps_label.visible = true
	else:
		_quest_steps_label.visible = false

	if timer_sec > 0.0:
		_quest_timer_label.visible = true
		var total := ceili(timer_sec)
		var mins := total / 60
		var secs := total % 60
		_quest_timer_label.text = "TIME %02d:%02d" % [mins, secs]
		_quest_timer_label.add_theme_color_override("font_color", CRIMSON_ACCENT if timer_sec <= 20.0 else GOLD_ACCENT)
	else:
		_quest_timer_label.visible = false


func set_interaction_prompt(text: String) -> void:
	var clean := text.strip_edges()
	if clean.is_empty():
		_prompt_panel.visible = false
		_set_crosshair_color(Color(0.88, 0.94, 0.98, 0.78))
		return

	_prompt_panel.visible = true
	_prompt_label.text = clean
	var low := clean.to_lower()
	var is_urgent := low.contains("violator") or low.contains("whistle") or low.contains("override")
	var accent := GOLD_ACCENT if is_urgent else CYAN_ACCENT
	_prompt_label.add_theme_color_override("font_color", GOLD_ACCENT if is_urgent else TEXT_PRIMARY)
	var style := _prompt_panel.get_theme_stylebox("panel") as StyleBoxFlat
	if style != null:
		style.border_color = Color(accent.r, accent.g, accent.b, 0.88)
	_set_crosshair_color(GOLD_ACCENT if is_urgent else CYAN_ACCENT)


func set_phone_camera_mode(active: bool) -> void:
	_phone_active = active
	_phone_overlay.visible = active
	if _crosshair_container != null:
		_crosshair_container.visible = not active and not _dialogue_open and not _paused
	if active and _phone_hint_label != null:
		_phone_hint_label.text = "Aim at traffic violator • Click or press [E] to SNAP & REPORT"


func flash_phone_shutter() -> void:
	if _shutter_flash == null:
		return
	_shutter_flash.visible = true
	_shutter_flash.color = Color(1.0, 1.0, 1.0, 0.88)
	var tw := create_tween()
	tw.tween_property(_shutter_flash, "color:a", 0.0, 0.28).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	tw.tween_callback(func(): _shutter_flash.visible = false)


func show_dialogue(data: Dictionary) -> void:
	_dialogue_open = true
	var role_raw: String = str(data.get("role", "cop")).strip_edges().to_lower()
	_dialogue_role = "civilian" if role_raw in ["civilian", "citizen", "aarav"] else "cop"
	_dialogue_panel.visible = true
	_crosshair_container.visible = false
	_prompt_panel.visible = false

	var speaker: String = str(data.get("speaker_name", data.get("persona", "Bengaluru Commuter")))
	var plate: String = str(data.get("plate", ""))
	var violation: String = str(data.get("violation", "Silk Board Junction Inquiry"))
	_dlg_persona_label.text = speaker
	_dlg_violation_label.text = "%s  •  %s" % [violation, plate] if not plate.is_empty() else violation

	if _dialogue_role == "civilian":
		_dlg_role_tag.text = "MEDIATION"
		_dlg_role_tag.add_theme_color_override("font_color", GOLD_ACCENT)
	else:
		_dlg_role_tag.text = "TRAFFIC STOP"
		_dlg_role_tag.add_theme_color_override("font_color", CYAN_ACCENT)

	var opening: String = str(data.get("opening_line", "..."))
	_dlg_speech_label.text = "\"%s\"" % opening
	_dlg_emergency_badge.visible = false
	_dlg_delta_label.visible = false
	_dlg_backend_label.text = ""

	_current_anger = float(clampi(int(data.get("anger", 55)), 0, 100))
	_target_anger = _current_anger
	_apply_anger_visual(_current_anger)

	# Build dynamic tone buttons
	var tones_val: Variant = data.get("tones", DEFAULT_TONES)
	var tones: Array = tones_val if (tones_val is Array and (tones_val as Array).size() > 0) else DEFAULT_TONES
	_rebuild_tone_buttons(tones)

	# Build dynamic action buttons from data["actions"]
	var actions_val: Variant = data.get("actions", [])
	var actions: Array = actions_val if actions_val is Array else []
	_rebuild_action_buttons(actions)

	_custom_input.text = ""
	set_dialogue_waiting(false)


func set_dialogue_waiting(waiting: bool) -> void:
	_waiting_for_ai = waiting
	_wait_anim_accum = 0.0
	_dlg_waiting_label.visible = waiting
	var speaker := "Citizen" if _dialogue_role == "civilian" else "Driver"
	_dlg_waiting_label.text = "%s is responding..." % speaker

	for b in _tone_buttons:
		if is_instance_valid(b):
			b.disabled = waiting
	_btn_send.disabled = waiting
	_custom_input.editable = not waiting
	for ab in _action_buttons:
		if is_instance_valid(ab):
			ab.disabled = waiting


func update_dialogue_turn(data: Dictionary) -> void:
	set_dialogue_waiting(false)
	var speaker: String = str(data.get("speaker", ""))
	if not speaker.is_empty():
		_dlg_persona_label.text = speaker

	var line: String = str(data.get("dialogue", "..."))
	_dlg_speech_label.text = "\"%s\"" % line
	_target_anger = float(clampi(int(data.get("anger", int(_target_anger))), 0, 100))

	var anger_delta: int = int(data.get("anger_delta", 0))
	_dlg_delta_label.visible = true
	if anger_delta > 0:
		_dlg_delta_label.text = "+%d%%" % anger_delta
		_dlg_delta_label.add_theme_color_override("font_color", CRIMSON_ACCENT)
	elif anger_delta < 0:
		_dlg_delta_label.text = "%d%%" % anger_delta
		_dlg_delta_label.add_theme_color_override("font_color", EMERALD_ACCENT)
	else:
		_dlg_delta_label.text = "0%"
		_dlg_delta_label.add_theme_color_override("font_color", TEXT_MUTED)

	_dlg_emergency_badge.visible = bool(data.get("is_genuine_emergency", false))

	var lat: int = int(round(float(data.get("latency_ms", 0.0))))
	var backend: String = str(data.get("backend", ""))
	if not backend.is_empty():
		_dlg_backend_label.text = "%s • %dms" % [backend, lat]


func hide_dialogue() -> void:
	_dialogue_open = false
	_waiting_for_ai = false
	if _custom_input != null and _custom_input.has_focus():
		_custom_input.release_focus()
	if _dialogue_panel != null:
		_dialogue_panel.visible = false
	if _crosshair_container != null:
		_crosshair_container.visible = not _phone_active and not _paused


func show_toast(message: String, kind: String = "info") -> void:
	if _toast_panel == null or message.strip_edges().is_empty():
		return
	var accent := CYAN_ACCENT
	match kind.strip_edges().to_lower():
		"success":
			accent = EMERALD_ACCENT
		"warn", "warning":
			accent = GOLD_ACCENT
		"danger", "error":
			accent = CRIMSON_ACCENT
		_:
			accent = CYAN_ACCENT

	_toast_label.text = message
	var style := _toast_panel.get_theme_stylebox("panel") as StyleBoxFlat
	if style != null:
		style.border_color = Color(accent.r, accent.g, accent.b, 0.92)

	if _toast_tween != null and _toast_tween.is_valid():
		_toast_tween.kill()

	_toast_panel.visible = true
	_toast_panel.modulate = Color(1.0, 1.0, 1.0, 0.0)
	_toast_tween = create_tween()
	_toast_tween.tween_property(_toast_panel, "modulate:a", 1.0, 0.18)
	_toast_tween.tween_interval(3.2)
	_toast_tween.tween_property(_toast_panel, "modulate:a", 0.0, 0.35)
	_toast_tween.tween_callback(func(): _toast_panel.visible = false)


func update_minimap(data: Dictionary) -> void:
	if _minimap == null:
		return
	var player_pos: Vector3 = data.get("player_pos", Vector3.ZERO)
	var player_yaw: float = float(data.get("player_yaw", 0.0))
	var blips_val: Variant = data.get("blips", [])
	var blips: Array = blips_val if blips_val is Array else []
	var waypoint: Vector3 = data.get("waypoint", Vector3.ZERO)
	var has_waypoint: bool = bool(data.get("has_waypoint", false))
	_minimap.set_radar_data(player_pos, player_yaw, blips, waypoint, has_waypoint)


func is_dialogue_open() -> bool:
	return _dialogue_open


func is_typing() -> bool:
	return _dialogue_open and _custom_input != null and _custom_input.has_focus()


func set_paused_visible(visible_state: bool) -> void:
	_paused = visible_state
	if _pause_overlay != null:
		_pause_overlay.visible = visible_state
	if _crosshair_container != null:
		_crosshair_container.visible = not visible_state and not _dialogue_open and not _phone_active


# ------------------------------------------------------------------------------
# INTERNAL UI CONSTRUCTION
# ------------------------------------------------------------------------------

func _build_ui() -> void:
	_root = Control.new()
	_root.name = "HUDRoot"
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_root)

	_build_crosshair_and_prompt()
	_build_top_left_quest()
	_build_top_right_telemetry()
	_build_bottom_left_minimap()
	_build_bottom_center_dialogue()
	_build_phone_camera_overlay()
	_build_toast_pill()
	_build_pause_overlay()


func _make_glass_style(border_color: Color = Color(0.22, 0.82, 0.96, 0.55), radius: int = 12, pad: int = 14, bg: Color = GLASS_BG) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border_color
	sb.set_border_width_all(2)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.45)
	sb.shadow_size = 8
	return sb


func _make_button_style(fill: Color, border: Color, radius: int = 8) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = fill
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(8)
	return sb


func _style_button(btn: Button, base_fill: Color, border: Color, text_color: Color = TEXT_PRIMARY) -> void:
	btn.add_theme_stylebox_override("normal", _make_button_style(base_fill, border))
	btn.add_theme_stylebox_override("hover", _make_button_style(base_fill.lightened(0.14), border.lightened(0.2)))
	btn.add_theme_stylebox_override("pressed", _make_button_style(base_fill.darkened(0.15), border))
	btn.add_theme_stylebox_override("disabled", _make_button_style(Color(0.09, 0.11, 0.15, 0.55), Color(0.25, 0.30, 0.38, 0.35)))
	btn.add_theme_color_override("font_color", text_color)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	btn.add_theme_color_override("font_disabled_color", Color(0.48, 0.54, 0.62, 0.6))
	btn.focus_mode = Control.FOCUS_NONE


func _build_top_left_quest() -> void:
	_quest_panel = PanelContainer.new()
	_quest_panel.name = "QuestTracker"
	_quest_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_quest_panel.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_quest_panel.offset_left = 24
	_quest_panel.offset_top = 24
	_quest_panel.offset_right = 445
	_quest_panel.add_theme_stylebox_override("panel", _make_glass_style(Color(GOLD_ACCENT.r, GOLD_ACCENT.g, GOLD_ACCENT.b, 0.68), 12, 14))
	_root.add_child(_quest_panel)

	var vbox := VBoxContainer.new()
	vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vbox.add_theme_constant_override("separation", 5)
	_quest_panel.add_child(vbox)

	var header := HBoxContainer.new()
	header.mouse_filter = Control.MOUSE_FILTER_IGNORE
	header.add_theme_constant_override("separation", 8)
	vbox.add_child(header)

	var tag := Label.new()
	tag.text = "ACTIVE QUEST"
	tag.add_theme_font_size_override("font_size", 11)
	tag.add_theme_color_override("font_color", CYAN_ACCENT)
	header.add_child(tag)

	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	header.add_child(spacer)

	_quest_timer_label = Label.new()
	_quest_timer_label.text = "TIME 01:00"
	_quest_timer_label.add_theme_font_size_override("font_size", 12)
	_quest_timer_label.add_theme_color_override("font_color", GOLD_ACCENT)
	_quest_timer_label.visible = false
	header.add_child(_quest_timer_label)

	_quest_progress_badge = Label.new()
	_quest_progress_badge.text = "QUEST 1 / 3"
	_quest_progress_badge.add_theme_font_size_override("font_size", 12)
	_quest_progress_badge.add_theme_color_override("font_color", EMERALD_ACCENT)
	header.add_child(_quest_progress_badge)

	_quest_title_label = Label.new()
	_quest_title_label.text = "[COP] Silk Board Rush"
	_quest_title_label.add_theme_font_size_override("font_size", 16)
	_quest_title_label.add_theme_color_override("font_color", GOLD_ACCENT)
	vbox.add_child(_quest_title_label)

	_quest_obj_label = Label.new()
	_quest_obj_label.text = "Pull over and de-escalate 2 traffic violators."
	_quest_obj_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_quest_obj_label.add_theme_font_size_override("font_size", 13)
	_quest_obj_label.add_theme_color_override("font_color", TEXT_PRIMARY)
	vbox.add_child(_quest_obj_label)

	_quest_steps_label = Label.new()
	_quest_steps_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_quest_steps_label.add_theme_font_size_override("font_size", 12)
	_quest_steps_label.add_theme_color_override("font_color", TEXT_MUTED)
	_quest_steps_label.visible = false
	vbox.add_child(_quest_steps_label)


func _build_top_right_telemetry() -> void:
	var stack := VBoxContainer.new()
	stack.name = "TopRightStack"
	stack.mouse_filter = Control.MOUSE_FILTER_IGNORE
	stack.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	stack.anchor_left = 1.0
	stack.anchor_right = 1.0
	stack.offset_left = -560
	stack.offset_right = -24
	stack.offset_top = 24
	stack.add_theme_constant_override("separation", 10)
	_root.add_child(stack)

	# Intel OpenVINO Telemetry Pill
	_telemetry_panel = PanelContainer.new()
	_telemetry_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_telemetry_panel.size_flags_horizontal = Control.SIZE_SHRINK_END
	_telemetry_panel.add_theme_stylebox_override("panel", _make_glass_style(Color(CYAN_ACCENT.r, CYAN_ACCENT.g, CYAN_ACCENT.b, 0.72), 16, 10))
	stack.add_child(_telemetry_panel)

	var tel_vbox := VBoxContainer.new()
	tel_vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tel_vbox.add_theme_constant_override("separation", 3)
	_telemetry_panel.add_child(tel_vbox)

	var tel_row := HBoxContainer.new()
	tel_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tel_row.add_theme_constant_override("separation", 8)
	tel_vbox.add_child(tel_row)

	_telemetry_dot = ColorRect.new()
	_telemetry_dot.custom_minimum_size = Vector2(10, 10)
	_telemetry_dot.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_telemetry_dot.color = EMERALD_ACCENT
	_telemetry_dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tel_row.add_child(_telemetry_dot)

	_telemetry_label = Label.new()
	_telemetry_label.text = "Intel OpenVINO GenAI | CPU: i5-12450HX | 0ms | Offline"
	_telemetry_label.add_theme_font_size_override("font_size", 12)
	_telemetry_label.add_theme_color_override("font_color", TEXT_PRIMARY)
	tel_row.add_child(_telemetry_label)

	_telemetry_sub_label = Label.new()
	_telemetry_sub_label.text = "RTX 3050 Forward+ • 60 FPS   |   Signals  NS: GREEN  •  EW: RED"
	_telemetry_sub_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_telemetry_sub_label.add_theme_font_size_override("font_size", 11)
	_telemetry_sub_label.add_theme_color_override("font_color", TEXT_MUTED)
	tel_vbox.add_child(_telemetry_sub_label)

	# Character Badge & Stamina Card
	_char_panel = PanelContainer.new()
	_char_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_char_panel.size_flags_horizontal = Control.SIZE_SHRINK_END
	_char_panel.custom_minimum_size = Vector2(390, 0)
	_char_panel.add_theme_stylebox_override("panel", _make_glass_style(Color(CYAN_ACCENT.r, CYAN_ACCENT.g, CYAN_ACCENT.b, 0.72), 12, 12))
	stack.add_child(_char_panel)

	var char_vbox := VBoxContainer.new()
	char_vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	char_vbox.add_theme_constant_override("separation", 5)
	_char_panel.add_child(char_vbox)

	var char_top := HBoxContainer.new()
	char_top.mouse_filter = Control.MOUSE_FILTER_IGNORE
	char_top.add_theme_constant_override("separation", 10)
	char_vbox.add_child(char_top)

	_char_badge_label = Label.new()
	_char_badge_label.text = "VIKRAM [COP]"
	_char_badge_label.add_theme_font_size_override("font_size", 16)
	_char_badge_label.add_theme_color_override("font_color", CYAN_ACCENT)
	char_top.add_child(_char_badge_label)

	var sp := Control.new()
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sp.mouse_filter = Control.MOUSE_FILTER_IGNORE
	char_top.add_child(sp)

	var stam_lbl := Label.new()
	stam_lbl.text = "STAMINA"
	stam_lbl.add_theme_font_size_override("font_size", 11)
	stam_lbl.add_theme_color_override("font_color", TEXT_MUTED)
	char_top.add_child(stam_lbl)

	_stamina_bar = ProgressBar.new()
	_stamina_bar.min_value = 0.0
	_stamina_bar.max_value = 100.0
	_stamina_bar.value = 100.0
	_stamina_bar.show_percentage = false
	_stamina_bar.custom_minimum_size = Vector2(0, 8)
	_stamina_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var stam_bg := StyleBoxFlat.new()
	stam_bg.bg_color = Color(0.12, 0.16, 0.24, 0.9)
	stam_bg.set_corner_radius_all(4)
	var stam_fg := StyleBoxFlat.new()
	stam_fg.bg_color = EMERALD_ACCENT
	stam_fg.set_corner_radius_all(4)
	_stamina_bar.add_theme_stylebox_override("background", stam_bg)
	_stamina_bar.add_theme_stylebox_override("fill", stam_fg)
	char_vbox.add_child(_stamina_bar)

	_char_stats_label = Label.new()
	_char_stats_label.text = "Karma: 50  •  Challans: 0 (Rs.0)"
	_char_stats_label.add_theme_font_size_override("font_size", 12)
	_char_stats_label.add_theme_color_override("font_color", TEXT_PRIMARY)
	char_vbox.add_child(_char_stats_label)

	_controls_hint_label = Label.new()
	_controls_hint_label.text = "[TAB] Switch  [V] Cam (1st Person)  [F] Whistle  [E] Interact"
	_controls_hint_label.add_theme_font_size_override("font_size", 11)
	_controls_hint_label.add_theme_color_override("font_color", TEXT_MUTED)
	char_vbox.add_child(_controls_hint_label)


func _build_crosshair_and_prompt() -> void:
	_crosshair_container = Control.new()
	_crosshair_container.name = "Crosshair"
	_crosshair_container.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_crosshair_container.set_anchors_preset(Control.PRESET_CENTER)
	_crosshair_container.offset_left = -16
	_crosshair_container.offset_top = -16
	_crosshair_container.offset_right = 16
	_crosshair_container.offset_bottom = 16
	_root.add_child(_crosshair_container)

	_crosshair_h = ColorRect.new()
	_crosshair_h.position = Vector2(7, 15)
	_crosshair_h.size = Vector2(18, 2)
	_crosshair_h.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_crosshair_container.add_child(_crosshair_h)

	_crosshair_v = ColorRect.new()
	_crosshair_v.position = Vector2(15, 7)
	_crosshair_v.size = Vector2(2, 18)
	_crosshair_v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_crosshair_container.add_child(_crosshair_v)

	_crosshair_dot = ColorRect.new()
	_crosshair_dot.position = Vector2(14, 14)
	_crosshair_dot.size = Vector2(4, 4)
	_crosshair_dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_crosshair_container.add_child(_crosshair_dot)

	_prompt_panel = PanelContainer.new()
	_prompt_panel.name = "InteractionPrompt"
	_prompt_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_prompt_panel.anchor_left = 0.5
	_prompt_panel.anchor_right = 0.5
	_prompt_panel.anchor_top = 0.5
	_prompt_panel.anchor_bottom = 0.5
	_prompt_panel.offset_left = -260
	_prompt_panel.offset_right = 260
	_prompt_panel.offset_top = 34
	_prompt_panel.offset_bottom = 76
	_prompt_panel.grow_horizontal = Control.GROW_DIRECTION_BOTH
	_prompt_panel.add_theme_stylebox_override("panel", _make_glass_style(Color(CYAN_ACCENT.r, CYAN_ACCENT.g, CYAN_ACCENT.b, 0.85), 18, 10))
	_prompt_panel.visible = false
	_root.add_child(_prompt_panel)

	_prompt_label = Label.new()
	_prompt_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_prompt_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_prompt_label.add_theme_font_size_override("font_size", 13)
	_prompt_label.add_theme_color_override("font_color", TEXT_PRIMARY)
	_prompt_panel.add_child(_prompt_label)


func _set_crosshair_color(c: Color) -> void:
	if _crosshair_h != null:
		_crosshair_h.color = c
	if _crosshair_v != null:
		_crosshair_v.color = c
	if _crosshair_dot != null:
		_crosshair_dot.color = c


func _build_bottom_left_minimap() -> void:
	_minimap = _MinimapControl.new()
	_minimap.name = "CircularMinimap"
	_minimap.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_minimap.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_minimap.anchor_top = 1.0
	_minimap.anchor_bottom = 1.0
	_minimap.offset_left = 26
	_minimap.offset_right = 236
	_minimap.offset_top = -236
	_minimap.offset_bottom = -26
	_minimap.custom_minimum_size = Vector2(210, 210)
	_root.add_child(_minimap)


func _build_bottom_center_dialogue() -> void:
	_dialogue_panel = PanelContainer.new()
	_dialogue_panel.name = "DialogueBox"
	_dialogue_panel.mouse_filter = Control.MOUSE_FILTER_STOP
	_dialogue_panel.anchor_left = 0.5
	_dialogue_panel.anchor_right = 0.5
	_dialogue_panel.anchor_top = 1.0
	_dialogue_panel.anchor_bottom = 1.0
	_dialogue_panel.offset_left = -430
	_dialogue_panel.offset_right = 430
	_dialogue_panel.offset_top = -365
	_dialogue_panel.offset_bottom = -24
	_dialogue_panel.add_theme_stylebox_override("panel", _make_glass_style(Color(CYAN_ACCENT.r, CYAN_ACCENT.g, CYAN_ACCENT.b, 0.78), 14, 16, GLASS_BG_DEEP))
	_dialogue_panel.visible = false
	_root.add_child(_dialogue_panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 10)
	_dialogue_panel.add_child(vbox)

	# Header Row: Persona, Role Tag, Emergency Badge, Anger Readout, Close button
	var top_row := HBoxContainer.new()
	top_row.add_theme_constant_override("separation", 10)
	vbox.add_child(top_row)

	var persona_col := VBoxContainer.new()
	persona_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	persona_col.add_theme_constant_override("separation", 2)
	top_row.add_child(persona_col)

	var title_row := HBoxContainer.new()
	title_row.add_theme_constant_override("separation", 8)
	persona_col.add_child(title_row)

	_dlg_persona_label = Label.new()
	_dlg_persona_label.text = "Ramesh (Auto Driver)"
	_dlg_persona_label.add_theme_font_size_override("font_size", 18)
	_dlg_persona_label.add_theme_color_override("font_color", TEXT_PRIMARY)
	title_row.add_child(_dlg_persona_label)

	_dlg_role_tag = Label.new()
	_dlg_role_tag.text = "TRAFFIC STOP"
	_dlg_role_tag.add_theme_font_size_override("font_size", 11)
	_dlg_role_tag.add_theme_color_override("font_color", CYAN_ACCENT)
	title_row.add_child(_dlg_role_tag)

	_dlg_emergency_badge = Label.new()
	_dlg_emergency_badge.text = "GENUINE EMERGENCY"
	_dlg_emergency_badge.add_theme_font_size_override("font_size", 11)
	_dlg_emergency_badge.add_theme_color_override("font_color", EMERALD_ACCENT)
	_dlg_emergency_badge.visible = false
	title_row.add_child(_dlg_emergency_badge)

	_dlg_violation_label = Label.new()
	_dlg_violation_label.text = "Signal Jump at Silk Board"
	_dlg_violation_label.add_theme_font_size_override("font_size", 12)
	_dlg_violation_label.add_theme_color_override("font_color", GOLD_ACCENT)
	persona_col.add_child(_dlg_violation_label)

	# Anger Meter Column
	var anger_col := VBoxContainer.new()
	anger_col.custom_minimum_size = Vector2(230, 0)
	anger_col.add_theme_constant_override("separation", 4)
	top_row.add_child(anger_col)

	var anger_hdr := HBoxContainer.new()
	anger_hdr.add_theme_constant_override("separation", 6)
	anger_col.add_child(anger_hdr)

	var anger_lbl := Label.new()
	anger_lbl.text = "ANGER METER"
	anger_lbl.add_theme_font_size_override("font_size", 11)
	anger_lbl.add_theme_color_override("font_color", TEXT_MUTED)
	anger_hdr.add_child(anger_lbl)

	var sp := Control.new()
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	anger_hdr.add_child(sp)

	_dlg_delta_label = Label.new()
	_dlg_delta_label.text = "-15%"
	_dlg_delta_label.add_theme_font_size_override("font_size", 12)
	_dlg_delta_label.visible = false
	anger_hdr.add_child(_dlg_delta_label)

	_dlg_anger_value_label = Label.new()
	_dlg_anger_value_label.text = "55%"
	_dlg_anger_value_label.add_theme_font_size_override("font_size", 13)
	_dlg_anger_value_label.add_theme_color_override("font_color", GOLD_ACCENT)
	anger_hdr.add_child(_dlg_anger_value_label)

	_dlg_anger_bar = ProgressBar.new()
	_dlg_anger_bar.min_value = 0.0
	_dlg_anger_bar.max_value = 100.0
	_dlg_anger_bar.value = 55.0
	_dlg_anger_bar.show_percentage = false
	_dlg_anger_bar.custom_minimum_size = Vector2(230, 12)
	var anger_bg := StyleBoxFlat.new()
	anger_bg.bg_color = Color(0.11, 0.14, 0.20, 0.95)
	anger_bg.set_corner_radius_all(5)
	_dlg_anger_fill = StyleBoxFlat.new()
	_dlg_anger_fill.bg_color = GOLD_ACCENT
	_dlg_anger_fill.set_corner_radius_all(5)
	_dlg_anger_bar.add_theme_stylebox_override("background", anger_bg)
	_dlg_anger_bar.add_theme_stylebox_override("fill", _dlg_anger_fill)
	anger_col.add_child(_dlg_anger_bar)

	var btn_close := Button.new()
	btn_close.text = "X"
	btn_close.custom_minimum_size = Vector2(30, 30)
	btn_close.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	_style_button(btn_close, Color(0.16, 0.19, 0.26, 0.9), Color(0.45, 0.55, 0.68, 0.7))
	btn_close.pressed.connect(func(): dialogue_closed.emit())
	top_row.add_child(btn_close)

	# Spoken Dialogue Card
	var speech_box := PanelContainer.new()
	speech_box.add_theme_stylebox_override("panel", _make_button_style(Color(0.08, 0.12, 0.19, 0.88), Color(0.24, 0.34, 0.48, 0.65), 10))
	vbox.add_child(speech_box)

	var speech_vbox := VBoxContainer.new()
	speech_vbox.add_theme_constant_override("separation", 4)
	speech_box.add_child(speech_vbox)

	_dlg_speech_label = Label.new()
	_dlg_speech_label.text = "\"...\""
	_dlg_speech_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_dlg_speech_label.custom_minimum_size = Vector2(0, 50)
	_dlg_speech_label.add_theme_font_size_override("font_size", 15)
	_dlg_speech_label.add_theme_color_override("font_color", TEXT_PRIMARY)
	speech_vbox.add_child(_dlg_speech_label)

	var status_row := HBoxContainer.new()
	speech_vbox.add_child(status_row)

	_dlg_waiting_label = Label.new()
	_dlg_waiting_label.text = "Driver is responding..."
	_dlg_waiting_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_dlg_waiting_label.add_theme_font_size_override("font_size", 12)
	_dlg_waiting_label.add_theme_color_override("font_color", CYAN_ACCENT)
	_dlg_waiting_label.visible = false
	status_row.add_child(_dlg_waiting_label)

	_dlg_backend_label = Label.new()
	_dlg_backend_label.text = ""
	_dlg_backend_label.add_theme_font_size_override("font_size", 11)
	_dlg_backend_label.add_theme_color_override("font_color", TEXT_MUTED)
	status_row.add_child(_dlg_backend_label)

	# Dynamic Tone Buttons Row
	_tones_row = HBoxContainer.new()
	_tones_row.add_theme_constant_override("separation", 8)
	vbox.add_child(_tones_row)

	# Custom Reply LineEdit + Send
	var input_row := HBoxContainer.new()
	input_row.add_theme_constant_override("separation", 8)
	vbox.add_child(input_row)

	_custom_input = LineEdit.new()
	_custom_input.placeholder_text = "Type your own response in English or Bengaluru slang..."
	_custom_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_custom_input.add_theme_stylebox_override("normal", _make_button_style(Color(0.06, 0.09, 0.15, 0.95), Color(0.30, 0.44, 0.62, 0.8), 8))
	_custom_input.add_theme_stylebox_override("focus", _make_button_style(Color(0.07, 0.11, 0.18, 0.98), CYAN_ACCENT, 8))
	_custom_input.add_theme_color_override("font_color", TEXT_PRIMARY)
	_custom_input.add_theme_color_override("font_placeholder_color", TEXT_MUTED)
	_custom_input.text_submitted.connect(_on_custom_submitted)
	input_row.add_child(_custom_input)

	_btn_send = Button.new()
	_btn_send.text = "Send"
	_btn_send.custom_minimum_size = Vector2(96, 0)
	_style_button(_btn_send, Color(0.11, 0.26, 0.38, 0.95), CYAN_ACCENT)
	_btn_send.pressed.connect(func(): _on_custom_submitted(_custom_input.text))
	input_row.add_child(_btn_send)

	# Dynamic Action Buttons Row
	_actions_row = HBoxContainer.new()
	_actions_row.add_theme_constant_override("separation", 10)
	vbox.add_child(_actions_row)


func _rebuild_tone_buttons(tones: Array) -> void:
	for child in _tones_row.get_children():
		child.queue_free()
	_tone_buttons.clear()

	for item: Variant in tones:
		var td: Dictionary = item if item is Dictionary else {"id": str(item), "label": str(item)}
		var tid: String = str(td.get("id", "calm"))
		var tlabel: String = str(td.get("label", tid.capitalize()))

		var btn := Button.new()
		btn.text = tlabel
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		if tid == "calm":
			_style_button(btn, Color(0.08, 0.25, 0.22, 0.9), EMERALD_ACCENT)
		elif tid == "firm" or tid == "strict":
			_style_button(btn, Color(0.30, 0.14, 0.14, 0.9), CRIMSON_ACCENT)
		else:
			_style_button(btn, Color(0.08, 0.21, 0.30, 0.9), CYAN_ACCENT)
		btn.pressed.connect(_on_tone_pressed.bind(tid))
		_tones_row.add_child(btn)
		_tone_buttons.append(btn)


func _rebuild_action_buttons(actions: Array) -> void:
	for child in _actions_row.get_children():
		child.queue_free()
	_action_buttons.clear()

	var list: Array = actions
	if list.is_empty():
		list = [{"id": "walk_away", "label": "Step Back"}]

	for item: Variant in list:
		var ad: Dictionary = item if item is Dictionary else {"id": str(item), "label": str(item)}
		var aid: String = str(ad.get("id", "walk_away"))
		var alabel: String = str(ad.get("label", aid.capitalize()))

		var btn := Button.new()
		btn.text = alabel
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		if aid == "challan":
			_style_button(btn, Color(0.28, 0.20, 0.06, 0.95), GOLD_ACCENT, GOLD_ACCENT)
		elif aid in ["warn_release", "clear_lane", "mediate_complete", "apologize_leave"]:
			_style_button(btn, Color(0.10, 0.24, 0.18, 0.95), EMERALD_ACCENT)
		else:
			_style_button(btn, Color(0.14, 0.17, 0.24, 0.95), Color(0.48, 0.56, 0.68, 0.8))
		btn.pressed.connect(_on_action_pressed.bind(aid))
		_actions_row.add_child(btn)
		_action_buttons.append(btn)


func _apply_anger_visual(value: float) -> void:
	var v := clampf(value, 0.0, 100.0)
	_dlg_anger_bar.value = v
	_dlg_anger_value_label.text = "%d%%" % int(round(v))

	var col: Color
	if v < 40.0:
		col = EMERALD_ACCENT.lerp(GOLD_ACCENT, v / 40.0)
	elif v < 75.0:
		col = GOLD_ACCENT.lerp(CRIMSON_ACCENT, (v - 40.0) / 35.0)
	else:
		col = CRIMSON_ACCENT

	_dlg_anger_fill.bg_color = col
	_dlg_anger_value_label.add_theme_color_override("font_color", col)


func _on_tone_pressed(tone_id: String) -> void:
	if _waiting_for_ai:
		return
	if _custom_input != null and _custom_input.has_focus():
		_custom_input.release_focus()
	tone_selected.emit(tone_id)


func _on_action_pressed(action_id: String) -> void:
	if _waiting_for_ai and action_id != "walk_away":
		return
	if _custom_input != null and _custom_input.has_focus():
		_custom_input.release_focus()
	action_selected.emit(action_id)


func _on_custom_submitted(raw_text: String) -> void:
	if _waiting_for_ai:
		return
	var clean := raw_text.strip_edges()
	if clean.is_empty():
		return
	_custom_input.text = ""
	reply_submitted.emit(clean)


func _build_phone_camera_overlay() -> void:
	_phone_overlay = Control.new()
	_phone_overlay.name = "PhoneViewfinder"
	_phone_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_phone_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_phone_overlay.visible = false
	_root.add_child(_phone_overlay)

	var frame := PanelContainer.new()
	frame.anchor_left = 0.5
	frame.anchor_right = 0.5
	frame.anchor_top = 0.5
	frame.anchor_bottom = 0.5
	frame.offset_left = -460
	frame.offset_right = 460
	frame.offset_top = -280
	frame.offset_bottom = 280
	frame.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var frame_style := StyleBoxFlat.new()
	frame_style.bg_color = Color(0.02, 0.05, 0.09, 0.14)
	frame_style.border_color = Color(CYAN_ACCENT.r, CYAN_ACCENT.g, CYAN_ACCENT.b, 0.85)
	frame_style.set_border_width_all(3)
	frame_style.set_corner_radius_all(22)
	frame_style.set_content_margin_all(18)
	frame.add_theme_stylebox_override("panel", frame_style)
	_phone_overlay.add_child(frame)

	var inner := VBoxContainer.new()
	inner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	frame.add_child(inner)

	var top := HBoxContainer.new()
	top.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top.add_theme_constant_override("separation", 10)
	inner.add_child(top)

	_phone_rec_dot = ColorRect.new()
	_phone_rec_dot.custom_minimum_size = Vector2(12, 12)
	_phone_rec_dot.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_phone_rec_dot.color = CRIMSON_ACCENT
	_phone_rec_dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top.add_child(_phone_rec_dot)

	var brand := Label.new()
	brand.text = "PUBLIC EYE - BTP  |  BENGALURU TRAFFIC CITIZEN CAM"
	brand.add_theme_font_size_override("font_size", 14)
	brand.add_theme_color_override("font_color", TEXT_PRIMARY)
	top.add_child(brand)

	var sp := Control.new()
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sp.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top.add_child(sp)

	var loc := Label.new()
	loc.text = "SILK BOARD JCT • GPS LOCKED"
	loc.add_theme_font_size_override("font_size", 12)
	loc.add_theme_color_override("font_color", EMERALD_ACCENT)
	top.add_child(loc)

	var mid := CenterContainer.new()
	mid.size_flags_vertical = Control.SIZE_EXPAND_FILL
	mid.mouse_filter = Control.MOUSE_FILTER_IGNORE
	inner.add_child(mid)

	var reticle := _ViewfinderBrackets.new()
	reticle.custom_minimum_size = Vector2(260, 170)
	reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	mid.add_child(reticle)

	var bot := HBoxContainer.new()
	bot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bot.add_theme_constant_override("separation", 12)
	inner.add_child(bot)

	_phone_hint_label = Label.new()
	_phone_hint_label.text = "Aim at traffic violator • Click or press [E] to SNAP & REPORT"
	_phone_hint_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_phone_hint_label.add_theme_font_size_override("font_size", 14)
	_phone_hint_label.add_theme_color_override("font_color", GOLD_ACCENT)
	bot.add_child(_phone_hint_label)

	var snap_pill := PanelContainer.new()
	snap_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	snap_pill.add_theme_stylebox_override("panel", _make_button_style(Color(0.08, 0.25, 0.34, 0.92), CYAN_ACCENT, 12))
	bot.add_child(snap_pill)

	var snap_lbl := Label.new()
	snap_lbl.text = "SNAP & REPORT [Click / E]"
	snap_lbl.add_theme_font_size_override("font_size", 13)
	snap_lbl.add_theme_color_override("font_color", TEXT_PRIMARY)
	snap_pill.add_child(snap_lbl)

	_shutter_flash = ColorRect.new()
	_shutter_flash.set_anchors_preset(Control.PRESET_FULL_RECT)
	_shutter_flash.color = Color(1.0, 1.0, 1.0, 0.0)
	_shutter_flash.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_shutter_flash.visible = false
	_phone_overlay.add_child(_shutter_flash)


func _build_toast_pill() -> void:
	_toast_panel = PanelContainer.new()
	_toast_panel.name = "ToastPill"
	_toast_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_toast_panel.anchor_left = 0.5
	_toast_panel.anchor_right = 0.5
	_toast_panel.anchor_top = 0.0
	_toast_panel.offset_left = -300
	_toast_panel.offset_right = 300
	_toast_panel.offset_top = 26
	_toast_panel.offset_bottom = 72
	_toast_panel.grow_horizontal = Control.GROW_DIRECTION_BOTH
	_toast_panel.add_theme_stylebox_override("panel", _make_glass_style(CYAN_ACCENT, 20, 12, GLASS_BG_DEEP))
	_toast_panel.visible = false
	_root.add_child(_toast_panel)

	_toast_label = Label.new()
	_toast_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_toast_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_toast_label.add_theme_font_size_override("font_size", 14)
	_toast_label.add_theme_color_override("font_color", TEXT_PRIMARY)
	_toast_panel.add_child(_toast_label)


func _build_pause_overlay() -> void:
	_pause_overlay = Control.new()
	_pause_overlay.name = "PauseOverlay"
	_pause_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pause_overlay.mouse_filter = Control.MOUSE_FILTER_STOP
	_pause_overlay.visible = false
	_root.add_child(_pause_overlay)

	var dim := ColorRect.new()
	dim.set_anchors_preset(Control.PRESET_FULL_RECT)
	dim.color = Color(0.02, 0.04, 0.07, 0.68)
	dim.mouse_filter = Control.MOUSE_FILTER_STOP
	_pause_overlay.add_child(dim)

	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pause_overlay.add_child(center)

	var card := PanelContainer.new()
	card.custom_minimum_size = Vector2(420, 0)
	card.add_theme_stylebox_override("panel", _make_glass_style(CYAN_ACCENT, 16, 24, GLASS_BG_DEEP))
	center.add_child(card)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 14)
	card.add_child(vbox)

	var title := Label.new()
	title.text = "NAMMA COP — PAUSED"
	title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	title.add_theme_font_size_override("font_size", 22)
	title.add_theme_color_override("font_color", GOLD_ACCENT)
	vbox.add_child(title)

	var sub := Label.new()
	sub.text = "Silk Board / Indiranagar District  •  100% Offline OpenVINO"
	sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	sub.add_theme_font_size_override("font_size", 12)
	sub.add_theme_color_override("font_color", TEXT_MUTED)
	vbox.add_child(sub)

	var btn_resume := Button.new()
	btn_resume.text = "Resume Duty"
	btn_resume.custom_minimum_size = Vector2(0, 44)
	_style_button(btn_resume, Color(0.08, 0.26, 0.22, 0.95), EMERALD_ACCENT)
	btn_resume.pressed.connect(func(): resume_requested.emit())
	vbox.add_child(btn_resume)

	var btn_quit := Button.new()
	btn_quit.text = "Quit Game"
	btn_quit.custom_minimum_size = Vector2(0, 44)
	_style_button(btn_quit, Color(0.28, 0.11, 0.13, 0.95), CRIMSON_ACCENT)
	btn_quit.pressed.connect(func(): get_tree().quit())
	vbox.add_child(btn_quit)


# ------------------------------------------------------------------------------
# CUSTOM _draw() CONTROLS: VIEWFINDER BRACKETS & CIRCULAR GTA MINIMAP
# ------------------------------------------------------------------------------

class _ViewfinderBrackets extends Control:
	func _draw() -> void:
		var w := size.x
		var h := size.y
		var arm := 26.0
		var col := Color(0.22, 0.88, 0.98, 0.92)
		var lw := 3.0

		draw_line(Vector2(0, 0), Vector2(arm, 0), col, lw, true)
		draw_line(Vector2(0, 0), Vector2(0, arm), col, lw, true)
		draw_line(Vector2(w, 0), Vector2(w - arm, 0), col, lw, true)
		draw_line(Vector2(w, 0), Vector2(w, arm), col, lw, true)
		draw_line(Vector2(0, h), Vector2(arm, h), col, lw, true)
		draw_line(Vector2(0, h), Vector2(0, h - arm), col, lw, true)
		draw_line(Vector2(w, h), Vector2(w - arm, h), col, lw, true)
		draw_line(Vector2(w, h), Vector2(w, h - arm), col, lw, true)

		var cx := w * 0.5
		var cy := h * 0.5
		draw_line(Vector2(cx - 10, cy), Vector2(cx + 10, cy), Color(0.98, 0.77, 0.20, 0.85), 1.5, true)
		draw_line(Vector2(cx, cy - 10), Vector2(cx, cy + 10), Color(0.98, 0.77, 0.20, 0.85), 1.5, true)


class _MinimapControl extends Control:
	const RADAR_WORLD_RADIUS := 78.0
	const ROAD_SEGMENTS := [
		[Vector2(0.0, -110.0), Vector2(0.0, 110.0), 22.0],
		[Vector2(-110.0, 0.0), Vector2(110.0, 0.0), 22.0],
		[Vector2(-68.0, -110.0), Vector2(-68.0, 110.0), 12.0],
		[Vector2(68.0, -110.0), Vector2(68.0, 110.0), 12.0],
		[Vector2(-110.0, -68.0), Vector2(110.0, -68.0), 12.0],
		[Vector2(-110.0, 68.0), Vector2(110.0, 68.0), 12.0],
	]

	var _player_pos: Vector3 = Vector3.ZERO
	var _player_yaw: float = 0.0
	var _blips: Array = []
	var _quest_waypoint: Vector3 = Vector3.ZERO
	var _has_waypoint: bool = false

	func set_radar_data(
		player_pos: Vector3,
		player_yaw: float,
		blips: Array,
		waypoint: Vector3,
		has_waypoint: bool
	) -> void:
		_player_pos = player_pos
		_player_yaw = player_yaw
		_blips = blips
		_quest_waypoint = waypoint
		_has_waypoint = has_waypoint
		queue_redraw()

	func _world_to_radar(world_pos: Vector3, center: Vector2, px_radius: float) -> Vector2:
		var dx := world_pos.x - _player_pos.x
		var dz := world_pos.z - _player_pos.z
		var c := cos(_player_yaw)
		var s := sin(_player_yaw)
		var rx := dx * c - dz * s
		var rz := dx * s + dz * c
		var scale_px := px_radius / RADAR_WORLD_RADIUS
		return center + Vector2(rx * scale_px, rz * scale_px)

	func _clip_segment_to_circle(p0: Vector2, p1: Vector2, center: Vector2, r: float) -> Array:
		var d := p1 - p0
		var f := p0 - center
		var a := d.dot(d)
		if a < 0.0001:
			return []
		var b := 2.0 * f.dot(d)
		var c := f.dot(f) - r * r
		var disc := b * b - 4.0 * a * c
		if disc < 0.0:
			return []
		var sqrt_disc := sqrt(disc)
		var t1 := (-b - sqrt_disc) / (2.0 * a)
		var t2 := (-b + sqrt_disc) / (2.0 * a)
		var ta := clampf(t1, 0.0, 1.0)
		var tb := clampf(t2, 0.0, 1.0)
		if t2 < 0.0 or t1 > 1.0 or tb <= ta:
			return []
		return [p0 + d * ta, p0 + d * tb]

	func _extract_pos(entry: Variant) -> Vector3:
		if entry is Vector3:
			return entry as Vector3
		if entry is Dictionary:
			var d := entry as Dictionary
			var v: Variant = d.get("position", d.get("pos", Vector3.ZERO))
			if v is Vector3:
				return v as Vector3
			if v is Vector2:
				var v2 := v as Vector2
				return Vector3(v2.x, 0.0, v2.y)
		return Vector3.ZERO

	func _draw() -> void:
		var center := size * 0.5
		var radius := minf(size.x, size.y) * 0.5 - 8.0
		var scale_px := radius / RADAR_WORLD_RADIUS
		var pulse := 0.5 + 0.5 * sin(Time.get_ticks_msec() * 0.01)

		# Circular Radar Base
		draw_circle(center, radius + 3.0, Color(0.02, 0.04, 0.07, 0.92))
		draw_circle(center, radius, Color(0.043, 0.071, 0.118, 0.88))

		# Radar range rings
		draw_arc(center, radius * 0.45, 0.0, TAU, 48, Color(0.22, 0.82, 0.96, 0.14), 1.0, true)
		draw_arc(center, radius * 0.80, 0.0, TAU, 48, Color(0.22, 0.82, 0.96, 0.14), 1.0, true)

		# Clipped Roads (matching Silk Board / Indiranagar layout)
		for seg: Array in ROAD_SEGMENTS:
			var seg_a: Vector2 = seg[0]
			var seg_b: Vector2 = seg[1]
			var w0 := Vector3(seg_a.x, 0.0, seg_a.y)
			var w1 := Vector3(seg_b.x, 0.0, seg_b.y)
			var width_px: float = float(seg[2]) * scale_px
			var p0 := _world_to_radar(w0, center, radius)
			var p1 := _world_to_radar(w1, center, radius)
			var clipped := _clip_segment_to_circle(p0, p1, center, radius - 3.0)
			if clipped.size() == 2:
				draw_line(clipped[0], clipped[1], Color(0.18, 0.24, 0.34, 0.92), width_px, false)
				draw_line(clipped[0], clipped[1], Color(0.55, 0.65, 0.78, 0.22), 1.2, true)

		# Silk Board central junction highlight
		var junc_pt := _world_to_radar(Vector3.ZERO, center, radius)
		if junc_pt.distance_to(center) < radius - 10.0:
			draw_circle(junc_pt, 10.0 * scale_px, Color(0.24, 0.31, 0.42, 0.85))

		# Unified Blips ("vehicle", "violator", "ambulance", "civilian", "argument", "partner")
		for entry in _blips:
			var pos := _extract_pos(entry)
			var btype := "vehicle"
			if entry is Dictionary:
				btype = str((entry as Dictionary).get("type", "vehicle")).to_lower()

			var pt := _world_to_radar(pos, center, radius)
			var dist := pt.distance_to(center)

			match btype:
				"ambulance":
					var clamped_amb := center + (pt - center).normalized() * minf(dist, radius - 7.0) if dist > 0.01 else pt
					var amb_col := Color(0.20, 0.65, 1.0) if pulse > 0.5 else Color(1.0, 1.0, 1.0)
					draw_circle(clamped_amb, 6.5, Color(amb_col.r, amb_col.g, amb_col.b, 0.32))
					draw_circle(clamped_amb, 4.2, amb_col)
				"violator":
					var clamped_v := center + (pt - center).normalized() * minf(dist, radius - 7.0) if dist > 0.01 else pt
					draw_arc(clamped_v, 6.0 + pulse * 2.0, 0.0, TAU, 18, Color(0.95, 0.22, 0.24, 0.75), 1.5, true)
					draw_circle(clamped_v, 4.0, Color(0.96, 0.24, 0.26, 1.0))
				"partner":
					var clamped_p := center + (pt - center).normalized() * minf(dist, radius - 7.0) if dist > 0.01 else pt
					draw_circle(clamped_p, 5.5, Color(0.18, 0.88, 0.98, 0.35))
					draw_circle(clamped_p, 3.6, Color(0.22, 0.92, 1.0, 1.0))
				"argument":
					var clamped_a := center + (pt - center).normalized() * minf(dist, radius - 7.0) if dist > 0.01 else pt
					draw_arc(clamped_a, 5.5 + pulse * 1.8, 0.0, TAU, 18, Color(0.98, 0.54, 0.16, 0.85), 1.6, true)
					draw_circle(clamped_a, 3.4, Color(0.98, 0.68, 0.20, 1.0))
				"civilian":
					if dist <= radius - 5.0:
						draw_circle(pt, 2.4, Color(0.92, 0.95, 1.0, 0.82))
				_:
					if dist <= radius - 5.0:
						draw_circle(pt, 3.0, Color(0.45, 0.56, 0.70, 0.85))

		# Active Quest Waypoint (Yellow ring)
		if _has_waypoint and _quest_waypoint.is_finite():
			var wp_pt := _world_to_radar(_quest_waypoint, center, radius)
			var wd := wp_pt.distance_to(center)
			var clamped_wp := center + (wp_pt - center).normalized() * minf(wd, radius - 8.0) if wd > 0.01 else wp_pt
			draw_arc(clamped_wp, 6.5 + pulse * 1.5, 0.0, TAU, 24, Color(0.98, 0.78, 0.18, 0.95), 2.2, true)
			draw_circle(clamped_wp, 2.5, Color(0.98, 0.86, 0.35, 1.0))

		# Player Heading Arrow at Radar Center
		var tri := PackedVector2Array([
			center + Vector2(0.0, -8.0),
			center + Vector2(-5.5, 6.0),
			center + Vector2(0.0, 3.0),
			center + Vector2(5.5, 6.0),
		])
		draw_colored_polygon(tri, Color(0.22, 0.90, 1.0, 1.0))
		draw_polyline(PackedVector2Array([tri[0], tri[1], tri[2], tri[3], tri[0]]), Color(1.0, 1.0, 1.0, 0.9), 1.2, true)

		# Outer Glassmorphic Ring & Rotating North Indicator
		draw_arc(center, radius, 0.0, TAU, 72, Color(0.22, 0.82, 0.96, 0.78), 2.4, true)
		var north_dir := Vector2(sin(_player_yaw), -cos(_player_yaw))
		var north_pos := center + north_dir * (radius + 1.0)
		draw_circle(north_pos, 9.0, Color(0.04, 0.07, 0.12, 0.96))
		draw_arc(north_pos, 9.0, 0.0, TAU, 20, Color(0.98, 0.77, 0.20, 0.95), 1.5, true)
		var font := ThemeDB.fallback_font
		if font != null:
			draw_string(font, north_pos + Vector2(-4.0, 4.0), "N", HORIZONTAL_ALIGNMENT_CENTER, -1, 11, Color(0.98, 0.77, 0.20, 1.0))
