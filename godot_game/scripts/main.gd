extends Node3D

## Main gameplay coordinator for "Namma Cop: Bengaluru Streets".
## Wires WorldBuilder, TrafficManager, CivilianManager, PlayerCop, PlayerCivilian,
## CharacterSwitcher, QuestManager, RagdollController, HUDController, and the
## 100% offline Intel OpenVINO FastAPI sidecar (http://127.0.0.1:8765).

const AI_BASE_URL := "http://127.0.0.1:8765"

const TONE_MESSAGES := {
	"calm": "Sir, please stay calm and cooperate—let us resolve this traffic issue peacefully.",
	"empathy": "I understand Bengaluru traffic is stressful. Is there a genuine emergency? Please tell me honestly.",
	"firm": "No excuses! This violation at Silk Board puts lives at risk—follow the rules right now!",
}

@onready var asset_loader: AssetLoader = $AssetLoader
@onready var world_builder: WorldBuilder = $WorldBuilder
@onready var traffic_manager: TrafficManager = $TrafficManager
@onready var civilian_manager: CivilianManager = $CivilianManager
@onready var player_cop: PlayerController = $PlayerCop
@onready var player_civilian: PlayerController = $PlayerCivilian
@onready var character_switcher: CharacterSwitcher = $CharacterSwitcher
@onready var quest_manager: QuestManager = $QuestManager
@onready var ragdoll_controller: RagdollController = $RagdollController
@onready var ai_request: HTTPRequest = $AIRequest
@onready var hud: CanvasLayer = $HUDController

var _health_request: HTTPRequest
var _active_player: PlayerController
var _is_paused: bool = false

# Sidecar telemetry
var _sidecar_online: bool = false
var _backend_label: String = "Offline Fallback"
var _device_label: String = "CPU"
var _using_openvino: bool = false
var _last_latency_ms: float = 0.0
var _health_poll_timer: float = 0.0

# Player stats
var _karma: int = 50
var _challans_issued: int = 0
var _public_eye_reports: int = 0
var _chai_count: int = 0
var _reported_plates: Dictionary = {}

# Active encounter / dialogue state
var _ai_busy: bool = false
var _pending_req_kind: String = "" # "opening" or "respond"
var _encounter: Dictionary = {}
var _dialogue_history: Array[Dictionary] = []
var _current_anger: int = 55
var _is_genuine_emergency: bool = false
var _jaywalk_timer: float = 0.0
var _jaywalk_cooldown: float = 0.0
var _ui_sync_timer: float = 0.0


func _ready() -> void:
	# 1. Build Bengaluru world & living city systems
	world_builder.setup(asset_loader)
	traffic_manager.setup(world_builder, asset_loader)
	civilian_manager.setup(world_builder, asset_loader)

	# 2. Configure both playable characters
	player_cop.role = "cop"
	player_cop.display_name = "Constable Vikram"
	player_cop.setup_visual(asset_loader)

	player_civilian.role = "civilian"
	player_civilian.display_name = "Aarav"
	player_civilian.setup_visual(asset_loader)

	for p: PlayerController in [player_cop, player_civilian]:
		p.interact_requested.connect(_on_player_interact_requested)
		p.whistle_requested.connect(_on_player_whistle_requested)
		p.phone_toggled.connect(_on_player_phone_toggled)
		p.phone_photo_snapped.connect(_on_player_phone_photo_snapped)

	_active_player = player_cop
	player_cop.set_active_control(true)
	player_civilian.set_active_control(false)

	# 3. Connect switcher, traffic collisions, & quests
	character_switcher.switch_completed.connect(_on_character_switch_completed)
	traffic_manager.character_struck.connect(_on_character_struck)

	quest_manager.quest_updated.connect(_on_quest_updated)
	quest_manager.quest_completed.connect(_on_quest_completed)
	quest_manager.quest_message.connect(_on_quest_message)
	quest_manager.setup(world_builder, traffic_manager, civilian_manager)

	# 4. Async HTTPRequests for OpenVINO sidecar
	ai_request.timeout = 12.0
	ai_request.request_completed.connect(_on_ai_request_completed)

	_health_request = HTTPRequest.new()
	_health_request.name = "HealthRequest"
	_health_request.timeout = 2.5
	add_child(_health_request)
	_health_request.request_completed.connect(_on_health_request_completed)

	# 5. Connect HUDController signals & initialize HUD
	_connect_hud_signals()
	_hud_call("set_paused_visible", [false])
	_hud_call("set_phone_camera_mode", [false])
	_hud_call("set_quest_info", [quest_manager.get_quest_info()])
	_push_character_and_telemetry()
	_poll_sidecar_health()

	_hud_call("show_toast", ["Shift started at Silk Board! Press [F] to whistle violators or [TAB] to switch.", "info"])


func _process(delta: float) -> void:
	if is_instance_valid(_active_player):
		world_builder.update_rain_center(_active_player.global_position)

	if not _is_paused:
		traffic_manager.check_character_hits([player_cop, player_civilian])
		_check_civilian_jaywalking(delta)
		_update_interaction_prompt()

	# Poll sidecar /health every 4s
	_health_poll_timer += delta
	if _health_poll_timer >= 4.0:
		_health_poll_timer = 0.0
		_poll_sidecar_health()

	# Update HUD telemetry, stamina, and minimap at ~15 Hz
	_ui_sync_timer += delta
	if _ui_sync_timer >= 0.065:
		_ui_sync_timer = 0.0
		_push_character_and_telemetry()
		_push_minimap()


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("pause"):
		if _is_hud_dialogue_open():
			_close_dialogue("Dismissed")
		else:
			_toggle_pause()
		get_viewport().set_input_as_handled()
		return

	if _is_paused:
		return

	if event.is_action_pressed("switch_character"):
		if _is_hud_dialogue_open() or _is_hud_typing() or character_switcher.is_switching:
			return
		var target := player_civilian if _active_player == player_cop else player_cop
		_hud_call("set_phone_camera_mode", [false])
		_hud_call("set_interaction_prompt", [""])
		_hud_call("show_toast", ["Switching to %s..." % target.display_name, "info"])
		character_switcher.begin_switch(_active_player, target)
		get_viewport().set_input_as_handled()
		return

	# Keyboard shortcuts for dialogue tone presets when dialogue is open & user is not typing
	if _is_hud_dialogue_open() and not _is_hud_typing() and event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			if ke.keycode == KEY_1:
				_submit_player_reply(TONE_MESSAGES["calm"])
			elif ke.keycode == KEY_2:
				_submit_player_reply(TONE_MESSAGES["empathy"])
			elif ke.keycode == KEY_3:
				_submit_player_reply(TONE_MESSAGES["firm"])


# ------------------------------------------------------------------------------
# PLAYER ACTIONS & WORLD INTERACTIONS
# ------------------------------------------------------------------------------

func _on_character_switch_completed(new_active: PlayerController) -> void:
	_active_player = new_active
	_jaywalk_timer = 0.0
	_push_character_and_telemetry()
	_hud_call("show_toast", ["Now controlling: %s (%s)" % [new_active.display_name, new_active.role.capitalize()], "success"])


func _on_player_whistle_requested(player: PlayerController) -> void:
	if _is_paused or _is_hud_dialogue_open() or character_switcher.is_switching:
		return
	var pulled := traffic_manager.try_pull_over_in_view(player.get_eye_origin(), player.get_camera_basis_forward(), 55.0)
	if pulled.is_empty():
		_hud_call("show_toast", ["Whistle blown! Aim toward a vehicle within 55m to pull it over.", "info"])
		return

	var v_node: Node3D = pulled.get("vehicle")
	var persona: String = str(pulled.get("persona", "auto_driver"))
	var violation: String = str(pulled.get("violation", "Traffic violation"))
	var plate: String = str(pulled.get("plate", "KA-01-MG-0000"))

	_hud_call("show_toast", ["Pulled over %s (%s)!" % [plate, violation], "info"])
	var npc_node := _spawn_dialogue_npc(v_node, persona, violation)
	var is_blocking := persona == "stubborn_suv_driver" or violation.to_lower().contains("ambulance")
	var actions: Array = []
	if is_blocking:
		actions = [
			{"id": "clear_lane", "label": "Clear Ambulance Lane"},
			{"id": "challan", "label": "Issue Challan (Rs.500)"},
			{"id": "walk_away", "label": "Step Back"},
		]
	else:
		actions = [
			{"id": "challan", "label": "Issue Challan (Rs.500)"},
			{"id": "warn_release", "label": "Warn & Release"},
			{"id": "walk_away", "label": "Dismiss"},
		]

	_start_dialogue_encounter({
		"kind": "traffic_stop",
		"role": "cop",
		"persona": persona,
		"speaker_name": _format_speaker_name(persona),
		"violation": violation,
		"plate": plate,
		"vehicle": v_node,
		"npc": npc_node,
		"initial_anger": 62 if is_blocking else 54,
		"actions": actions,
	})


func _on_player_interact_requested(player: PlayerController) -> void:
	if _is_paused or _is_hud_dialogue_open() or character_switcher.is_switching:
		return

	var pos := player.global_position

	# 1. Traffic Signal Control Box
	if pos.distance_to(WorldBuilder.SIGNAL_BOX_POS) <= 3.8:
		if player.role == "cop":
			world_builder.trigger_emergency_green_corridor("NS", 22.0)
			quest_manager.on_signal_corridor_activated()
			_karma += 10
			_hud_call("show_toast", ["Green Corridor activated on North-South Silk Board axis (22s)!", "success"])
		else:
			_hud_call("show_toast", ["Traffic Signal Box locked to Bengaluru Traffic Police. Press [TAB] for Vikram.", "warn"])
		return

	# 2. Darshini Chai Stall
	if pos.distance_to(WorldBuilder.CHAI_STALL_POS) <= 4.2:
		player.restore_stamina(100.0)
		_chai_count += 1
		_karma += 5
		quest_manager.on_chai_bought()
		_hud_call("show_toast", ["Manjunath Anna: 'Bisi bisi Masala Chai!' (+100% Stamina)", "success"])
		_push_character_and_telemetry()
		return

	# 3. Roadside Commuter Argument Mediation
	var arg := civilian_manager.get_nearest_argument(pos, 5.5)
	if not arg.is_empty():
		var pair_id: String = str(arg.get("pair_id", "indiranagar_argument"))
		_start_dialogue_encounter({
			"kind": "argument",
			"role": player.role,
			"persona": "arguing_commuters",
			"speaker_name": "Rohan & Deepa (Commuters)",
			"violation": "Heated roadside bumper scrape argument",
			"plate": "Indiranagar Footpath",
			"pair_id": pair_id,
			"npc": arg.get("npc_a"),
			"npc_b": arg.get("npc_b"),
			"center": arg.get("center", pos),
			"initial_anger": 68,
			"actions": [
				{"id": "mediate_complete", "label": "Confirm Peace & Separate"},
				{"id": "walk_away", "label": "Step Back"},
			],
		})
		return

	# 4. Approach nearby pulled-over vehicle directly (if within 5.0m)
	var nearby := traffic_manager.try_pull_over_in_view(player.get_eye_origin(), player.get_camera_basis_forward(), 5.5)
	if not nearby.is_empty() and player.role == "cop":
		_on_player_whistle_requested(player)
		return


func _on_player_phone_toggled(player: PlayerController, active: bool) -> void:
	if player == _active_player:
		_hud_call("set_phone_camera_mode", [active])
		if active:
			_hud_call("show_toast", ["Public Eye Camera active! Aim at a violator & Click or press [E] to report.", "info"])


func _on_player_phone_photo_snapped(player: PlayerController) -> void:
	if _is_paused or _is_hud_dialogue_open() or character_switcher.is_switching:
		return
	_hud_call("flash_phone_shutter", [])

	var vinfo := traffic_manager.find_violator_in_view(player.get_eye_origin(), player.get_camera_basis_forward(), 55.0)
	if vinfo.is_empty():
		_hud_call("show_toast", ["No traffic violator detected in frame. Aim closer at a wrong-side or helmet violator.", "warn"])
		return

	var plate: String = str(vinfo.get("plate", ""))
	if _reported_plates.has(plate):
		_hud_call("show_toast", ["Plate %s already uploaded to BTP Public Eye!" % plate, "info"])
		return

	_reported_plates[plate] = true
	_public_eye_reports += 1
	_karma += 15
	quest_manager.on_public_eye_photo_snapped(vinfo)
	traffic_manager.release_vehicle(vinfo.get("vehicle"))
	player.set_phone_active(false)
	_hud_call("show_toast", ["BTP Public Eye Reported %s (%s) — +15 Karma!" % [plate, str(vinfo.get("violation", ""))], "success"])
	_push_character_and_telemetry()


func _check_civilian_jaywalking(delta: float) -> void:
	if _jaywalk_cooldown > 0.0:
		_jaywalk_cooldown = maxf(0.0, _jaywalk_cooldown - delta)

	if _active_player == null or _active_player.role != "civilian":
		_jaywalk_timer = 0.0
		return
	if _is_hud_dialogue_open() or character_switcher.is_switching or _active_player.knocked_down:
		return

	if civilian_manager.is_jaywalking(_active_player.global_position):
		_jaywalk_timer += delta
		if _jaywalk_timer >= 2.2 and _jaywalk_cooldown <= 0.0:
			_jaywalk_timer = 0.0
			_jaywalk_cooldown = 28.0
			_hud_call("show_toast", ["Traffic Cop spotted you jaywalking! Explain politely.", "warn"])
			_start_dialogue_encounter({
				"kind": "jaywalk",
				"role": "civilian",
				"persona": "traffic_cop",
				"speaker_name": "HC Nagaraj (Traffic Police)",
				"violation": "Jaywalking across Silk Board carriageway",
				"plate": "Pedestrian Warning",
				"npc": null,
				"initial_anger": 46,
				"actions": [
					{"id": "apologize_leave", "label": "Use Zebra Crossing & Leave"},
				],
			})
	else:
		_jaywalk_timer = maxf(0.0, _jaywalk_timer - delta * 2.0)


func _update_interaction_prompt() -> void:
	if _active_player == null or _is_hud_dialogue_open() or character_switcher.is_switching:
		_hud_call("set_interaction_prompt", [""])
		return

	var pos := _active_player.global_position
	if _active_player.phone_active:
		_hud_call("set_interaction_prompt", ["[Click / E] Snap Public Eye Photo   |   [P] Close Phone"])
		return

	if pos.distance_to(WorldBuilder.SIGNAL_BOX_POS) <= 3.8:
		if _active_player.role == "cop":
			_hud_call("set_interaction_prompt", ["[E] Override Signal Box (Emergency Green Corridor)"])
		else:
			_hud_call("set_interaction_prompt", ["Signal Control Box (Police Only — Press [TAB] for Vikram)"])
		return

	if pos.distance_to(WorldBuilder.CHAI_STALL_POS) <= 4.2:
		_hud_call("set_interaction_prompt", ["[E] Drink Masala Chai at Darshini Stall (+Stamina)"])
		return

	var arg := civilian_manager.get_nearest_argument(pos, 5.5)
	if not arg.is_empty():
		_hud_call("set_interaction_prompt", ["[E] Mediate Roadside Commuter Argument"])
		return

	if _active_player.role == "cop":
		_hud_call("set_interaction_prompt", ["[F] Blow Whistle at Violator   |   [TAB] Switch to Aarav"])
	else:
		_hud_call("set_interaction_prompt", ["[P] Open Public Eye Phone App   |   [TAB] Switch to Vikram"])


# ------------------------------------------------------------------------------
# DIALOGUE & ASYNC OPENVINO SIDECAR CLIENT
# ------------------------------------------------------------------------------

func _start_dialogue_encounter(enc: Dictionary) -> void:
	_encounter = enc
	_dialogue_history.clear()
	_current_anger = int(enc.get("initial_anger", 55))
	_is_genuine_emergency = false
	_active_player.set_input_locked(true)

	var opening_payload := {
		"persona": enc.get("persona", "auto_driver"),
		"role": enc.get("role", "cop"),
		"violation": enc.get("violation", ""),
	}

	_hud_call("show_dialogue", [{
		"persona": enc.get("persona", ""),
		"speaker_name": enc.get("speaker_name", "Commuter"),
		"role": enc.get("role", "cop"),
		"violation": enc.get("violation", ""),
		"plate": enc.get("plate", ""),
		"anger": _current_anger,
		"opening_line": "...",
		"actions": enc.get("actions", []),
		"tones": [
			{"id": "calm", "label": "[1] Calm"},
			{"id": "empathy", "label": "[2] Empathy"},
			{"id": "firm", "label": "[3] Firm"},
		],
	}])

	_send_ai_request("/opening", opening_payload, "opening")


func _submit_player_reply(reply_text: String) -> void:
	var trimmed := reply_text.strip_edges()
	if trimmed.is_empty() or _encounter.is_empty() or _ai_busy:
		return

	_dialogue_history.append({"speaker": "player", "text": trimmed})
	var payload := {
		"persona": _encounter.get("persona", "auto_driver"),
		"role": _encounter.get("role", "cop"),
		"violation": _encounter.get("violation", ""),
		"current_anger": _current_anger,
		"player_reply": trimmed,
		"history": _dialogue_history.slice(maxi(0, _dialogue_history.size() - 6)),
	}
	_send_ai_request("/respond", payload, "respond")


func _send_ai_request(endpoint: String, payload: Dictionary, kind: String) -> void:
	if _ai_busy:
		return
	_ai_busy = true
	_pending_req_kind = kind
	_hud_call("set_dialogue_waiting", [true])

	var url := AI_BASE_URL + endpoint
	var headers := PackedStringArray(["Content-Type: application/json"])
	var err := ai_request.request(url, headers, HTTPClient.METHOD_POST, JSON.stringify(payload))
	if err != OK:
		_ai_busy = false
		_hud_call("set_dialogue_waiting", [false])
		_apply_local_offline_fallback(kind, str(payload.get("player_reply", "")))


func _on_ai_request_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	_ai_busy = false
	_hud_call("set_dialogue_waiting", [false])

	if result != HTTPRequest.RESULT_SUCCESS or response_code != 200:
		_sidecar_online = false
		_apply_local_offline_fallback(_pending_req_kind, "")
		return

	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	if not (parsed is Dictionary):
		_apply_local_offline_fallback(_pending_req_kind, "")
		return

	var data: Dictionary = parsed
	_sidecar_online = true
	_last_latency_ms = float(data.get("latency_ms", 0.0))
	_backend_label = str(data.get("backend", "OpenVINO CPU"))
	_device_label = str(data.get("device", "CPU"))

	var npc_line: String = str(data.get("dialogue", "Ayyo saar, please listen for one minute!"))
	var delta: int = int(data.get("anger_delta", 0))
	var emergency: bool = bool(data.get("is_genuine_emergency", false))
	_handle_ai_turn_result(npc_line, delta, emergency)


func _apply_local_offline_fallback(kind: String, player_reply: String) -> void:
	var low := player_reply.to_lower()
	var line := "Ayyo saar, Silk Board traffic is already crazy—please adjust maadi!"
	var delta := 0

	if kind == "opening":
		var persona: String = str(_encounter.get("persona", ""))
		if persona == "arguing_commuters":
			line = "Look what you did to my bumper! Who will pay for this dent in Indiranagar traffic?"
		elif persona == "traffic_cop":
			line = "Hello! Use the zebra crossing when pedestrian signal is green—Silk Board junction is dangerous!"
		elif persona == "stubborn_suv_driver":
			line = "I know the ambulance is behind me saar, where can I move? Left lane is packed!"
		else:
			line = "Ayyo saar, signal jumped straight from yellow to red! Please hear me out once!"
	else:
		if low.contains("sorry") or low.contains("calm") or low.contains("understand") or low.contains("help") or low.contains("please"):
			delta = -18
			line = "Okay okay, thank you for speaking politely. I will calm down and cooperate."
		elif low.contains("fine") or low.contains("no excuses") or low.contains("license") or low.contains("shut"):
			delta = 24
			line = "Don't shout at me! Everyone breaks rules here—why target only me?!"
		else:
			delta = -8
			line = "Alright, I understand. Just tell me how we settle this quickly."

	_handle_ai_turn_result(line, delta, false)


func _handle_ai_turn_result(npc_line: String, anger_delta: int, emergency: bool) -> void:
	if _encounter.is_empty():
		return

	if _pending_req_kind == "respond":
		_current_anger = clampi(_current_anger + anger_delta, 0, 100)
	_is_genuine_emergency = _is_genuine_emergency or emergency
	_dialogue_history.append({"speaker": "npc", "text": npc_line})

	_hud_call("update_dialogue_turn", [{
		"speaker": _encounter.get("speaker_name", "Commuter"),
		"dialogue": npc_line,
		"anger": _current_anger,
		"anger_delta": anger_delta,
		"is_genuine_emergency": _is_genuine_emergency,
		"latency_ms": _last_latency_ms,
		"backend": _backend_label,
	}])

	# Update nearby crowd phone-recording / panic reactions
	var center := _encounter_world_pos()
	civilian_manager.notify_argument_state(center, _current_anger, _current_anger >= 100)

	# 100% Anger triggers Ragdoll Brawl & Encounter Failure!
	if _current_anger >= 100:
		_trigger_brawl_ragdoll()


func _trigger_brawl_ragdoll() -> void:
	var npc: Node3D = _encounter.get("npc")
	var npc_b: Node3D = _encounter.get("npc_b")
	var push_dir := Vector3(1.0, 0.45, 0.5).normalized()
	if is_instance_valid(_active_player) and is_instance_valid(npc):
		push_dir = (npc.global_position - _active_player.global_position).normalized()
		push_dir.y = 0.45

	if is_instance_valid(npc):
		ragdoll_controller.activate_ragdoll(npc, push_dir * 9.0)
	if is_instance_valid(npc_b):
		ragdoll_controller.activate_ragdoll(npc_b, -push_dir * 8.0 + Vector3(0.0, 3.0, 0.0))

	var kind: String = str(_encounter.get("kind", ""))
	if kind == "traffic_stop":
		var v: Node3D = _encounter.get("vehicle")
		traffic_manager.release_vehicle(v)
		quest_manager.on_violator_resolved(v, str(_encounter.get("persona", "")), str(_encounter.get("violation", "")), false)
	elif kind == "argument":
		civilian_manager.resolve_argument(str(_encounter.get("pair_id", "")), false)
		quest_manager.on_argument_resolved(str(_encounter.get("pair_id", "")), false)

	_karma = maxi(0, _karma - 10)
	_hud_call("show_toast", ["Anger hit 100%! Brawl erupted—crowd scattering in panic!", "danger"])
	_close_dialogue("Brawl Erupted")


func _on_hud_action_selected(action_id: String) -> void:
	if _encounter.is_empty():
		return

	var kind: String = str(_encounter.get("kind", ""))
	var v: Node3D = _encounter.get("vehicle")
	var persona: String = str(_encounter.get("persona", ""))
	var violation: String = str(_encounter.get("violation", ""))

	match action_id:
		"challan":
			if _current_anger >= 85:
				_current_anger = 100
				_trigger_brawl_ragdoll()
				return
			_challans_issued += 1
			_karma += 5 if not _is_genuine_emergency else -15
			_cleanup_dialogue_npc()
			traffic_manager.release_vehicle(v)
			quest_manager.on_violator_resolved(v, persona, violation, true)
			_hud_call("show_toast", ["E-Challan (Rs.500) issued to %s!" % str(_encounter.get("plate", "")), "success"])
			_close_dialogue("Challan Issued")

		"warn_release", "clear_lane":
			if action_id == "clear_lane" and _current_anger > 65:
				_hud_call("show_toast", ["Driver is still too agitated (%d%% Anger)! Calm them down below 65%% first!" % _current_anger, "warn"])
				return
			_karma += 12
			_cleanup_dialogue_npc()
			traffic_manager.release_vehicle(v)
			quest_manager.on_violator_resolved(v, persona, violation, true)
			_hud_call("show_toast", ["Resolved peacefully—vehicle cleared!", "success"])
			_close_dialogue("Released")

		"mediate_complete":
			if _current_anger > 60:
				_hud_call("show_toast", ["Tempers are still high (%d%%)! Use Calm/Empathy replies to cool them below 60%%." % _current_anger, "warn"])
				return
			var pair_id: String = str(_encounter.get("pair_id", ""))
			civilian_manager.resolve_argument(pair_id, true)
			quest_manager.on_argument_resolved(pair_id, true)
			_karma += 20
			_hud_call("show_toast", ["Commuters shook hands and dispersed peacefully! (+20 Karma)", "success"])
			_close_dialogue("Mediated")

		"apologize_leave":
			if _current_anger > 65:
				_hud_call("show_toast", ["Constable isn't satisfied yet—reply politely first!", "warn"])
				return
			_karma += 5
			_hud_call("show_toast", ["Lesson learned—stick to green zebra crossings!", "info"])
			_close_dialogue("Resolved")

		"walk_away":
			_cleanup_dialogue_npc()
			if kind == "traffic_stop" and is_instance_valid(v):
				traffic_manager.release_vehicle(v)
			_close_dialogue("Dismissed")


func _close_dialogue(_reason: String) -> void:
	_encounter.clear()
	_dialogue_history.clear()
	_ai_busy = false
	_hud_call("hide_dialogue", [])
	if is_instance_valid(_active_player) and not _is_paused:
		_active_player.set_input_locked(false)
	_push_character_and_telemetry()


func _spawn_dialogue_npc(vehicle: Node3D, persona: String, violation: String) -> Node3D:
	if not is_instance_valid(vehicle):
		return null
	var role_key := "npc_driver"
	if persona.contains("delivery"):
		role_key = "delivery"
	elif persona.contains("medical") or persona.contains("doctor"):
		role_key = "doctor"

	var npc := asset_loader.load_character_visual("npc_driver", {
		"role": role_key,
		"helmet": false,
	})
	npc.name = "EncounterDriverNPC"
	var offset := vehicle.global_transform.basis.x * 1.45
	npc.position = vehicle.global_position + offset
	npc.position.y = 0.0
	if is_instance_valid(_active_player):
		var look_dir := (_active_player.global_position - npc.position)
		look_dir.y = 0.0
		if look_dir.length_squared() > 0.01:
			npc.rotation.y = atan2(-look_dir.x, -look_dir.z)
	add_child(npc)
	# Hide vehicle rider if scooter/auto while talking outside
	var rider := vehicle.get_node_or_null("VehicleRider") as Node3D
	if rider != null:
		rider.visible = false
	return npc


func _cleanup_dialogue_npc() -> void:
	var v: Node3D = _encounter.get("vehicle")
	if is_instance_valid(v):
		var rider := v.get_node_or_null("VehicleRider") as Node3D
		if rider != null:
			rider.visible = true
	var npc: Node3D = _encounter.get("npc")
	if is_instance_valid(npc) and npc.name == "EncounterDriverNPC":
		npc.queue_free()


func _encounter_world_pos() -> Vector3:
	if _encounter.has("center"):
		return _encounter["center"]
	var npc: Node3D = _encounter.get("npc")
	if is_instance_valid(npc):
		return npc.global_position
	if is_instance_valid(_active_player):
		return _active_player.global_position
	return Vector3.ZERO


# ------------------------------------------------------------------------------
# VEHICLE COLLISION RAGDOLL RECOVERY
# ------------------------------------------------------------------------------

func _on_character_struck(body: Node3D, impulse: Vector3) -> void:
	if not is_instance_valid(body):
		return
	if body is PlayerController:
		var p := body as PlayerController
		if p.knocked_down:
			return
		p.set_knocked_down(true)
		var rag := ragdoll_controller.activate_ragdoll(p, impulse)
		_hud_call("show_toast", ["%s was hit by Bengaluru traffic! Recovering..." % p.display_name, "warn"])
		get_tree().create_timer(2.6).timeout.connect(func() -> void:
			if is_instance_valid(p):
				ragdoll_controller.restore_character(p, rag)
				p.global_position.y = 0.25
				p.set_knocked_down(false)
		)
	else:
		ragdoll_controller.activate_ragdoll(body, impulse)


# ------------------------------------------------------------------------------
# HEALTH POLLING, QUEST EVENTS & HUD BRIDGE
# ------------------------------------------------------------------------------

func _poll_sidecar_health() -> void:
	if _health_request == null or _health_request.get_http_client_status() != HTTPClient.STATUS_DISCONNECTED:
		return
	_health_request.request(AI_BASE_URL + "/health")


func _on_health_request_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	if result != HTTPRequest.RESULT_SUCCESS or response_code != 200:
		_sidecar_online = false
		_using_openvino = false
		_backend_label = "Local Fallback"
		return
	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	if parsed is Dictionary:
		var d: Dictionary = parsed
		_sidecar_online = true
		_using_openvino = bool(d.get("using_openvino", false))
		_backend_label = str(d.get("backend", "FastAPI Sidecar"))
		_device_label = str(d.get("device", "CPU"))


func _on_quest_updated(info: Dictionary) -> void:
	_hud_call("set_quest_info", [info])


func _on_quest_completed(_quest_id: String, title: String) -> void:
	_karma += 25
	_hud_call("show_toast", ["QUEST COMPLETED: %s (+25 Karma)!" % title, "success"])


func _on_quest_message(text: String, kind: String) -> void:
	_hud_call("show_toast", [text, kind])


func _toggle_pause() -> void:
	_is_paused = not _is_paused
	_hud_call("set_paused_visible", [_is_paused])
	if is_instance_valid(_active_player):
		_active_player.set_input_locked(_is_paused)


func _push_character_and_telemetry() -> void:
	if is_instance_valid(_active_player):
		_hud_call("set_character_info", [{
			"role": _active_player.role,
			"name": _active_player.display_name,
			"stamina": _active_player.stamina,
			"karma": _karma,
			"challans": _challans_issued,
			"reports": _public_eye_reports,
			"chai_count": _chai_count,
			"camera_mode": "3rd Person" if _active_player.is_third_person else "1st Person",
		}])

	_hud_call("set_telemetry", [{
		"fps": Engine.get_frames_per_second(),
		"backend": _backend_label,
		"device": _device_label,
		"using_openvino": _using_openvino,
		"latency_ms": _last_latency_ms,
		"ns_signal": world_builder.get_signal_state("NS"),
		"ew_signal": world_builder.get_signal_state("EW"),
		"online": _sidecar_online,
	}])


func _push_minimap() -> void:
	if not is_instance_valid(_active_player):
		return
	var blips: Array[Dictionary] = []
	blips.append_array(traffic_manager.get_minimap_blips())
	blips.append_array(civilian_manager.get_minimap_blips())
	var other_player := player_civilian if _active_player == player_cop else player_cop
	if is_instance_valid(other_player):
		blips.append({
			"position": other_player.global_position,
			"type": "partner",
		})
	var wp := quest_manager.get_active_waypoint()
	_hud_call("update_minimap", [{
		"player_pos": _active_player.global_position,
		"player_yaw": _active_player.get_yaw(),
		"blips": blips,
		"waypoint": wp,
		"has_waypoint": not quest_manager.all_completed,
	}])


func _connect_hud_signals() -> void:
	if hud == null:
		return
	if hud.has_signal("tone_selected"):
		hud.connect("tone_selected", Callable(self, "_on_hud_tone_selected"))
	if hud.has_signal("reply_submitted"):
		hud.connect("reply_submitted", Callable(self, "_submit_player_reply"))
	if hud.has_signal("action_selected"):
		hud.connect("action_selected", Callable(self, "_on_hud_action_selected"))
	if hud.has_signal("dialogue_closed"):
		hud.connect("dialogue_closed", Callable(self, "_close_dialogue").bind("Closed"))
	if hud.has_signal("resume_requested"):
		hud.connect("resume_requested", Callable(self, "_toggle_pause"))


func _on_hud_tone_selected(tone_id: String) -> void:
	var msg: String = TONE_MESSAGES.get(tone_id, tone_id)
	_submit_player_reply(msg)


func _hud_call(method_name: String, args: Array) -> Variant:
	if is_instance_valid(hud) and hud.has_method(method_name):
		return hud.callv(method_name, args)
	return null


func _is_hud_dialogue_open() -> bool:
	if is_instance_valid(hud) and hud.has_method("is_dialogue_open"):
		return bool(hud.call("is_dialogue_open"))
	return false


func _is_hud_typing() -> bool:
	if is_instance_valid(hud) and hud.has_method("is_typing"):
		return bool(hud.call("is_typing"))
	return false


func _format_speaker_name(persona: String) -> String:
	match persona:
		"ramesh_auto":
			return "Ramesh (Auto Driver)"
		"karthik_it":
			return "Karthik (IT Commuter)"
		"imran_delivery":
			return "Imran (Delivery Rider)"
		"stubborn_suv_driver":
			return "Prakash (SUV Driver)"
		"emergency_medical":
			return "Dr. Ananya (Emergency)"
		"arguing_commuters":
			return "Rohan & Deepa (Commuters)"
		"traffic_cop":
			return "HC Nagaraj (Traffic Police)"
		_:
			return persona.replace("_", " ").capitalize()
