class_name QuestManager
extends Node

## Manages the 3 interconnected Bengaluru quests (Cop & Civilian) and the
## glowing 3D world-space waypoint beacon + minimap objective coordinates.

signal quest_updated(info: Dictionary)
signal quest_completed(quest_id: String, title: String)
signal quest_message(text: String, kind: String)

const QUEST_ORDER := [
	"silk_board_rush",
	"golden_hour_escort",
	"public_eye_samaritan",
]

var world_builder: WorldBuilder
var traffic_manager: TrafficManager
var civilian_manager: CivilianManager

var active_quest_idx: int = 0
var active_quest_id: String = "silk_board_rush"
var all_completed: bool = false

# Quest 1 state: Silk Board Rush
var _q1_targets: Array[Node3D] = []
var _q1_resolved_count: int = 0
const Q1_REQUIRED := 2

# Quest 2 state: Golden Hour Escort
var _q2_ambulance: Node3D
var _q2_blocking_vehicle: Node3D
var _q2_corridor_active: bool = false
var _q2_blocker_cleared: bool = false
var _q2_timer: float = 65.0
var _q2_last_emitted_sec: int = -1

# Quest 3 state: Public Eye & Good Samaritan
var _q3_wrong_side_vehicle: Node3D
var _q3_argument_center: Vector3 = Vector3(17.3, 0.14, 17.0)
var _q3_pair_id: String = "indiranagar_argument"
var _q3_photo_snapped: bool = false
var _q3_chai_bought: bool = false
var _q3_argument_resolved: bool = false

# 3D Glowing Waypoint Beacon
var _beacon_root: Node3D
var _beacon_beam: MeshInstance3D
var _beacon_ring: MeshInstance3D
var _beacon_diamond: MeshInstance3D
var _beacon_mat: StandardMaterial3D
var _pulse_time: float = 0.0
var _respawn_check_timer: float = 0.0


func setup(wb: WorldBuilder, tm: TrafficManager, cm: CivilianManager) -> void:
	world_builder = wb
	traffic_manager = tm
	civilian_manager = cm

	if traffic_manager != null and not traffic_manager.ambulance_cleared.is_connected(_on_ambulance_cleared):
		traffic_manager.ambulance_cleared.connect(_on_ambulance_cleared)

	_build_waypoint_beacon()
	_start_quest(0)


func _process(delta: float) -> void:
	_pulse_time += delta
	_update_beacon(delta)

	if all_completed:
		return

	# Keep quest violators within the playable district so they never drift off-map
	_respawn_check_timer += delta
	if _respawn_check_timer >= 2.0:
		_respawn_check_timer = 0.0
		_ensure_quest_vehicles_in_bounds()

	if active_quest_id == "golden_hour_escort":
		_q2_timer = maxf(0.0, _q2_timer - delta)
		var whole_sec := ceili(_q2_timer)
		if whole_sec != _q2_last_emitted_sec:
			_q2_last_emitted_sec = whole_sec
			_emit_quest_update()
		if _q2_timer <= 0.0:
			_q2_timer = 65.0
			_q2_last_emitted_sec = 65
			quest_message.emit("Golden Hour timer reset! Clear the blocking SUV & activate the Signal Box!", "warn")
			_emit_quest_update()


func get_active_waypoint() -> Vector3:
	if all_completed:
		return Vector3.ZERO

	match active_quest_id:
		"silk_board_rush":
			var best_pos := Vector3.ZERO
			var best_dist := INF
			for v in _q1_targets:
				if is_instance_valid(v):
					var d := v.global_position.length()
					if d < best_dist:
						best_dist = d
						best_pos = v.global_position
			return best_pos

		"golden_hour_escort":
			if not _q2_corridor_active:
				return WorldBuilder.SIGNAL_BOX_POS
			if not _q2_blocker_cleared and is_instance_valid(_q2_blocking_vehicle):
				return _q2_blocking_vehicle.global_position
			if is_instance_valid(_q2_ambulance):
				return _q2_ambulance.global_position
			return Vector3(-3.8, 0.0, 22.0)

		"public_eye_samaritan":
			if not _q3_photo_snapped and is_instance_valid(_q3_wrong_side_vehicle):
				return _q3_wrong_side_vehicle.global_position
			if not _q3_chai_bought:
				return WorldBuilder.CHAI_STALL_POS
			if not _q3_argument_resolved:
				return _q3_argument_center

	return Vector3.ZERO


func get_quest_info() -> Dictionary:
	if all_completed:
		return {
			"quest_id": "free_roam",
			"title": "Bengaluru Streets: Free Roam",
			"role": "any",
			"description": "All 3 Silk Board & Indiranagar quests complete! Patrol or explore freely.",
			"steps": [
				"[x] Silk Board Rush",
				"[x] Golden Hour Escort",
				"[x] Public Eye & Good Samaritan",
			],
			"timer": -1.0,
			"completed_count": 3,
			"total_quests": 3,
			"waypoint": Vector3.ZERO,
			"has_waypoint": false,
		}

	var wp := get_active_waypoint()
	match active_quest_id:
		"silk_board_rush":
			return {
				"quest_id": "silk_board_rush",
				"title": "[Cop Quest] Silk Board Rush",
				"role": "cop",
				"description": "Pull over (F) & calmly resolve 2 traffic violators without Anger hitting 100%.",
				"steps": [
					"[%s] Violators resolved calmly (%d/%d)" % ["x" if _q1_resolved_count >= Q1_REQUIRED else " ", _q1_resolved_count, Q1_REQUIRED],
					"[ ] Whistle (F) at Red-Light Auto / No-Helmet Rider",
				],
				"timer": -1.0,
				"completed_count": active_quest_idx,
				"total_quests": 3,
				"waypoint": wp,
				"has_waypoint": true,
			}

		"golden_hour_escort":
			return {
				"quest_id": "golden_hour_escort",
				"title": "[Cop Quest] Golden Hour Escort",
				"role": "cop",
				"description": "Trigger Signal Box (E) for Green Corridor & clear the SUV blocking the Ambulance!",
				"steps": [
					"[%s] Activate Signal Control Box (E)" % ("x" if _q2_corridor_active else " "),
					"[%s] Calm & clear blocking SUV driver (F)" % ("x" if _q2_blocker_cleared else " "),
					"[ ] Escort Ambulance across Silk Board",
				],
				"timer": _q2_timer,
				"completed_count": active_quest_idx,
				"total_quests": 3,
				"waypoint": wp,
				"has_waypoint": true,
			}

		"public_eye_samaritan":
			return {
				"quest_id": "public_eye_samaritan",
				"title": "[Civilian Quest] Public Eye & Good Samaritan",
				"role": "civilian",
				"description": "Switch to Aarav (TAB), snap wrong-side rider (P), grab chai (E), & mediate argument.",
				"steps": [
					"[%s] Snap wrong-side rider with Public Eye (P + Click)" % ("x" if _q3_photo_snapped else " "),
					"[%s] Drink Masala Chai at Darshini Stall (E)" % ("x" if _q3_chai_bought else " "),
					"[%s] Verbally calm roadside commuter fight (E)" % ("x" if _q3_argument_resolved else " "),
				],
				"timer": -1.0,
				"completed_count": active_quest_idx,
				"total_quests": 3,
				"waypoint": wp,
				"has_waypoint": true,
			}

	return {}


# ------------------------------------------------------------------------------
# QUEST EVENT HOOKS CALLED BY MAIN
# ------------------------------------------------------------------------------

func on_violator_resolved(vehicle: Node3D, _persona: String, _violation: String, peaceful: bool) -> void:
	if active_quest_id == "silk_board_rush":
		var was_target := false
		for i in range(_q1_targets.size() - 1, -1, -1):
			if _q1_targets[i] == vehicle:
				_q1_targets.remove_at(i)
				was_target = true

		if peaceful:
			_q1_resolved_count = mini(Q1_REQUIRED, _q1_resolved_count + 1)
			quest_message.emit("Violator resolved peacefully! (%d/%d)" % [_q1_resolved_count, Q1_REQUIRED], "success")
			if _q1_resolved_count >= Q1_REQUIRED:
				_complete_active_quest()
				return
			elif _q1_targets.is_empty() and traffic_manager != null:
				var extra := traffic_manager.spawn_quest_violator("imran_delivery", "No helmet on two-wheeler", "scooter")
				_q1_targets.append(extra)
		else:
			quest_message.emit("Brawl erupted! Pull over another violator without reaching 100% Anger.", "warn")
			if was_target and traffic_manager != null:
				var replacement := traffic_manager.spawn_quest_violator("karthik_it", "Red light jump", "auto_rickshaw")
				_q1_targets.append(replacement)

		_emit_quest_update()

	elif active_quest_id == "golden_hour_escort":
		if vehicle == _q2_blocking_vehicle:
			_q2_blocker_cleared = true
			if peaceful:
				quest_message.emit("Blocking SUV cleared the emergency lane!", "success")
			else:
				quest_message.emit("Driver panicked! Lane cleared—hurry to the Signal Box!", "warn")
			_emit_quest_update()


func on_signal_corridor_activated() -> void:
	if active_quest_id == "golden_hour_escort" and not _q2_corridor_active:
		_q2_corridor_active = true
		quest_message.emit("Green Corridor active on NS axis! Clear the blocking SUV if still stopped.", "success")
		_emit_quest_update()


func on_public_eye_photo_snapped(_violator_info: Dictionary) -> void:
	if active_quest_id != "public_eye_samaritan":
		return
	if not _q3_photo_snapped:
		_q3_photo_snapped = true
		quest_message.emit("BTP Public Eye violation uploaded! Next: grab Chai or mediate the dispute.", "success")
		_check_q3_complete()


func on_chai_bought() -> void:
	if active_quest_id != "public_eye_samaritan":
		return
	if not _q3_chai_bought:
		_q3_chai_bought = true
		quest_message.emit("Hot Masala Chai restored stamina! Head to the Indiranagar argument.", "success")
		_check_q3_complete()


func on_argument_resolved(_pair_id: String, calm: bool) -> void:
	if active_quest_id != "public_eye_samaritan":
		return
	if calm:
		_q3_argument_resolved = true
		quest_message.emit("Commuters calmed down peacefully—no street brawl!", "success")
		_check_q3_complete()
	else:
		quest_message.emit("Argument escalated into a fight! Another dispute broke out nearby—try again calmly.", "warn")
		if civilian_manager != null:
			var arg := civilian_manager.spawn_argument_pair()
			_q3_argument_center = arg.get("center", Vector3(17.3, 0.14, 17.0))
			_q3_pair_id = arg.get("pair_id", "indiranagar_argument")
		_emit_quest_update()


func _on_ambulance_cleared() -> void:
	if active_quest_id == "golden_hour_escort":
		quest_message.emit("Ambulance cleared Silk Board Junction in time! Golden Hour saved!", "success")
		_complete_active_quest()


func _check_q3_complete() -> void:
	if _q3_photo_snapped and _q3_chai_bought and _q3_argument_resolved:
		_complete_active_quest()
	else:
		_emit_quest_update()


# ------------------------------------------------------------------------------
# INTERNAL QUEST LIFECYCLE & 3D WAYPOINT BEACON
# ------------------------------------------------------------------------------

func _start_quest(idx: int) -> void:
	if idx >= QUEST_ORDER.size():
		all_completed = true
		active_quest_id = "free_roam"
		if is_instance_valid(_beacon_root):
			_beacon_root.visible = false
		_emit_quest_update()
		return

	active_quest_idx = idx
	active_quest_id = QUEST_ORDER[idx]

	match active_quest_id:
		"silk_board_rush":
			_q1_resolved_count = 0
			_q1_targets.clear()
			if traffic_manager != null:
				_q1_targets.append(traffic_manager.spawn_quest_violator("ramesh_auto", "Red light jump", "auto_rickshaw"))
				_q1_targets.append(traffic_manager.spawn_quest_violator("imran_delivery", "No helmet on two-wheeler", "scooter"))

		"golden_hour_escort":
			_q2_corridor_active = false
			_q2_blocker_cleared = false
			_q2_timer = 65.0
			_q2_last_emitted_sec = 65
			if traffic_manager != null:
				var esc := traffic_manager.spawn_emergency_ambulance()
				_q2_ambulance = esc.get("ambulance")
				_q2_blocking_vehicle = esc.get("blocking_vehicle")

		"public_eye_samaritan":
			_q3_photo_snapped = false
			_q3_chai_bought = false
			_q3_argument_resolved = false
			if traffic_manager != null:
				_q3_wrong_side_vehicle = traffic_manager.spawn_quest_violator("karthik_it", "Wrong-side driving", "scooter")
			if civilian_manager != null:
				var arg := civilian_manager.spawn_argument_pair()
				_q3_argument_center = arg.get("center", Vector3(17.3, 0.14, 17.0))
				_q3_pair_id = arg.get("pair_id", "indiranagar_argument")

	if is_instance_valid(_beacon_root):
		_beacon_root.visible = true
	_emit_quest_update()


func _complete_active_quest() -> void:
	var finished_id := active_quest_id
	var info := get_quest_info()
	var title: String = str(info.get("title", finished_id))
	quest_completed.emit(finished_id, title)
	_start_quest(active_quest_idx + 1)


func _emit_quest_update() -> void:
	quest_updated.emit(get_quest_info())


func _ensure_quest_vehicles_in_bounds() -> void:
	if traffic_manager == null:
		return
	if active_quest_id == "silk_board_rush":
		for i in range(_q1_targets.size()):
			var v: Node3D = _q1_targets[i]
			if not is_instance_valid(v) or v.global_position.length() > 68.0:
				if is_instance_valid(v):
					traffic_manager.release_vehicle(v)
				if i == 0:
					_q1_targets[i] = traffic_manager.spawn_quest_violator("ramesh_auto", "Red light jump", "auto_rickshaw")
				else:
					_q1_targets[i] = traffic_manager.spawn_quest_violator("imran_delivery", "No helmet on two-wheeler", "scooter")
	elif active_quest_id == "public_eye_samaritan" and not _q3_photo_snapped:
		if not is_instance_valid(_q3_wrong_side_vehicle) or _q3_wrong_side_vehicle.global_position.length() > 68.0:
			if is_instance_valid(_q3_wrong_side_vehicle):
				traffic_manager.release_vehicle(_q3_wrong_side_vehicle)
			_q3_wrong_side_vehicle = traffic_manager.spawn_quest_violator("karthik_it", "Wrong-side driving", "scooter")


func _build_waypoint_beacon() -> void:
	if is_instance_valid(_beacon_root):
		return

	_beacon_root = Node3D.new()
	_beacon_root.name = "QuestWaypointBeacon"

	_beacon_mat = StandardMaterial3D.new()
	_beacon_mat.albedo_color = Color(0.22, 0.85, 1.0, 0.34)
	_beacon_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_beacon_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_beacon_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_beacon_mat.emission_enabled = true
	_beacon_mat.emission = Color(0.25, 0.86, 1.0)
	_beacon_mat.emission_energy_multiplier = 2.4

	# Vertical translucent beacon pillar
	_beacon_beam = MeshInstance3D.new()
	_beacon_beam.name = "BeaconBeam"
	var beam_cyl := CylinderMesh.new()
	beam_cyl.top_radius = 0.28
	beam_cyl.bottom_radius = 0.52
	beam_cyl.height = 18.0
	_beacon_beam.mesh = beam_cyl
	_beacon_beam.material_override = _beacon_mat
	_beacon_beam.position = Vector3(0.0, 9.0, 0.0)
	_beacon_beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_beacon_root.add_child(_beacon_beam)

	# Glowing ground ring
	_beacon_ring = MeshInstance3D.new()
	_beacon_ring.name = "BeaconRing"
	var ring_torus := TorusMesh.new()
	ring_torus.inner_radius = 1.05
	ring_torus.outer_radius = 1.35
	_beacon_ring.mesh = ring_torus
	var ring_mat := StandardMaterial3D.new()
	ring_mat.albedo_color = Color(0.28, 0.92, 1.0, 0.88)
	ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ring_mat.emission_enabled = true
	ring_mat.emission = Color(0.30, 0.92, 1.0)
	ring_mat.emission_energy_multiplier = 3.2
	_beacon_ring.material_override = ring_mat
	_beacon_ring.position = Vector3(0.0, 0.22, 0.0)
	_beacon_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_beacon_root.add_child(_beacon_ring)

	# Rotating floating chevron/diamond
	_beacon_diamond = MeshInstance3D.new()
	_beacon_diamond.name = "BeaconDiamond"
	var dbox := BoxMesh.new()
	dbox.size = Vector3(0.55, 0.55, 0.55)
	_beacon_diamond.mesh = dbox
	_beacon_diamond.material_override = ring_mat
	_beacon_diamond.position = Vector3(0.0, 3.4, 0.0)
	_beacon_diamond.rotation_degrees = Vector3(45.0, 0.0, 45.0)
	_beacon_diamond.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_beacon_root.add_child(_beacon_diamond)

	var host := get_parent()
	if host != null:
		host.call_deferred("add_child", _beacon_root)
	else:
		add_child(_beacon_root)


func _update_beacon(delta: float) -> void:
	if not is_instance_valid(_beacon_root):
		return
	if all_completed:
		_beacon_root.visible = false
		return

	var wp := get_active_waypoint()
	_beacon_root.visible = true
	_beacon_root.global_position = _beacon_root.global_position.lerp(wp, minf(1.0, delta * 12.0))

	var pulse := 0.88 + 0.16 * sin(_pulse_time * 3.8)
	if is_instance_valid(_beacon_ring):
		_beacon_ring.scale = Vector3(pulse, 1.0, pulse)
	if is_instance_valid(_beacon_diamond):
		_beacon_diamond.position.y = 3.4 + 0.28 * sin(_pulse_time * 3.0)
		_beacon_diamond.rotate_y(delta * 1.8)

	# Color-code beacon: Cyan for Cop quests, Amber-Gold for Civilian quest
	if _beacon_mat != null:
		var col := Color(1.0, 0.68, 0.18) if active_quest_id == "public_eye_samaritan" else Color(0.24, 0.86, 1.0)
		_beacon_mat.albedo_color = Color(col.r, col.g, col.b, 0.28 + 0.08 * sin(_pulse_time * 3.8))
		_beacon_mat.emission = col
