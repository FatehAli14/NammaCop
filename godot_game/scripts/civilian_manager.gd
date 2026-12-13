class_name CivilianManager
extends Node3D

## Manages 18 living Bengaluru pedestrians (footpath walkers, bus stop commuters,
## signal-obeying crosswalkers), crowd phone-recording & panic reactions,
## jaywalking detection, and the Indiranagar roadside argument quest pair.

signal argument_escalated(center: Vector3)

const FOOTPATH_Y := 0.14
const CROWD_REACT_RADIUS := 18.0

var world_builder: WorldBuilder
var asset_loader: AssetLoader

var _civilians: Array[Dictionary] = []
var _arguments: Array[Dictionary] = []
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	_rng.randomize()


func setup(wb: WorldBuilder, loader: AssetLoader) -> void:
	world_builder = wb
	asset_loader = loader
	_spawn_ambient_civilians()


func _spawn_ambient_civilians() -> void:
	if not _civilians.is_empty():
		return

	# 1. 10 Footpath Patrol Walkers around the 4 inner Silk Board / Indiranagar plazas
	var loops := [
		[Vector3(-25.0, FOOTPATH_Y, -13.5), Vector3(-13.5, FOOTPATH_Y, -13.5), Vector3(-13.5, FOOTPATH_Y, -26.0), Vector3(-25.0, FOOTPATH_Y, -26.0)],
		[Vector3(13.5, FOOTPATH_Y, -26.0), Vector3(26.0, FOOTPATH_Y, -26.0), Vector3(26.0, FOOTPATH_Y, -13.5), Vector3(13.5, FOOTPATH_Y, -13.5)],
		[Vector3(-25.0, FOOTPATH_Y, 13.5), Vector3(-13.5, FOOTPATH_Y, 13.5), Vector3(-13.5, FOOTPATH_Y, 26.0), Vector3(-25.0, FOOTPATH_Y, 26.0)],
		[Vector3(13.5, FOOTPATH_Y, 13.5), Vector3(26.0, FOOTPATH_Y, 13.5), Vector3(26.0, FOOTPATH_Y, 26.0), Vector3(13.5, FOOTPATH_Y, 26.0)],
		[Vector3(-13.5, FOOTPATH_Y, -34.0), Vector3(-13.5, FOOTPATH_Y, -54.0), Vector3(-19.0, FOOTPATH_Y, -54.0), Vector3(-19.0, FOOTPATH_Y, -34.0)],
	]
	for i in range(10):
		var loop: Array = loops[i % loops.size()]
		var start_idx: int = i % loop.size()
		var pos: Vector3 = loop[start_idx]
		_spawn_civilian("WALKER", pos, {
			"waypoints": loop,
			"wp_idx": (start_idx + 1) % loop.size(),
			"speed": _rng.randf_range(1.45, 2.05),
		})

	# 2. 4 Commuters waiting at the BMTC Bus Stop (Vector3(18.0, 0.14, -17.5))
	var bus_spots: Array[Vector3] = [
		Vector3(16.2, FOOTPATH_Y, -16.6),
		Vector3(17.4, FOOTPATH_Y, -16.4),
		Vector3(18.9, FOOTPATH_Y, -16.5),
		Vector3(20.1, FOOTPATH_Y, -16.8),
	]
	for bp: Vector3 in bus_spots:
		_spawn_civilian("BUS_WAIT", bp, {
			"home_pos": bp,
			"look_dir": Vector3(0.0, 0.0, 1.0),
			"speed": 0.0,
		})

	# 3. 4 Crosswalk Pedestrians obeying NS / EW pedestrian walk signals
	var cross_routes: Array[Dictionary] = [
		{"axis": "NS", "a": Vector3(-12.4, FOOTPATH_Y, -13.8), "b": Vector3(12.4, FOOTPATH_Y, -13.8)},
		{"axis": "NS", "a": Vector3(12.4, FOOTPATH_Y, 13.8), "b": Vector3(-12.4, FOOTPATH_Y, 13.8)},
		{"axis": "EW", "a": Vector3(-13.8, FOOTPATH_Y, -12.4), "b": Vector3(-13.8, FOOTPATH_Y, 12.4)},
		{"axis": "EW", "a": Vector3(13.8, FOOTPATH_Y, 12.4), "b": Vector3(13.8, FOOTPATH_Y, -12.4)},
	]
	for cr: Dictionary in cross_routes:
		_spawn_civilian("CROSSWALK", cr["a"], {
			"cross_axis": cr["axis"],
			"point_a": cr["a"],
			"point_b": cr["b"],
			"going_to_b": true,
			"speed": _rng.randf_range(1.65, 2.15),
		})


func _spawn_civilian(role_mode: String, pos: Vector3, extra: Dictionary) -> Dictionary:
	var shirt_choices: Array[Color] = [
		Color(0.22, 0.48, 0.68), Color(0.76, 0.34, 0.24), Color(0.24, 0.56, 0.42),
		Color(0.74, 0.58, 0.20), Color(0.46, 0.32, 0.62), Color(0.84, 0.85, 0.88),
	]
	var skin_choices: Array[Color] = [
		Color(0.64, 0.45, 0.33), Color(0.55, 0.37, 0.26), Color(0.72, 0.53, 0.40),
	]
	var palette := {
		"role": "npc_pedestrian",
		"shirt": shirt_choices[_rng.randi_range(0, shirt_choices.size() - 1)],
		"skin": skin_choices[_rng.randi_range(0, skin_choices.size() - 1)],
		"has_bag": _rng.randf() < 0.45,
	}
	var vis := asset_loader.load_character_visual("npc_pedestrian", palette)
	vis.name = "Civilian_%d" % _civilians.size()
	vis.position = pos
	add_child(vis)

	var c := {
		"node": vis,
		"mode": role_mode,
		"base_mode": role_mode,
		"phase": _rng.randf_range(0.0, TAU),
		"speed": extra.get("speed", 1.7),
		"base_speed": extra.get("speed", 1.7),
		"waypoints": extra.get("waypoints", []),
		"wp_idx": extra.get("wp_idx", 0),
		"home_pos": extra.get("home_pos", pos),
		"look_dir": extra.get("look_dir", Vector3(0, 0, -1)),
		"cross_axis": extra.get("cross_axis", "NS"),
		"point_a": extra.get("point_a", pos),
		"point_b": extra.get("point_b", pos),
		"going_to_b": extra.get("going_to_b", true),
		"react_target": Vector3.ZERO,
		"panic_timer": 0.0,
		"arm_l": vis.find_child("ArmL", true, false),
		"arm_r": vis.find_child("ArmR", true, false),
		"leg_l": vis.find_child("LegL", true, false),
		"leg_r": vis.find_child("LegR", true, false),
		"phone": vis.find_child("PhoneProp", true, false),
	}
	if role_mode == "BUS_WAIT":
		_face_direction(vis, c["look_dir"])
	_civilians.append(c)
	return c


func _process(delta: float) -> void:
	if world_builder == null:
		return

	for c in _civilians:
		var node: Node3D = c["node"]
		if not is_instance_valid(node):
			continue
		_update_civilian(c, delta)

	# Animate unresolved roadside arguments
	for arg in _arguments:
		if arg["resolved"]:
			continue
		_animate_arguing_pair(arg, delta)


func _update_civilian(c: Dictionary, delta: float) -> void:
	var node: Node3D = c["node"]
	var mode: String = c["mode"]

	if mode == "PANIC":
		c["panic_timer"] -= delta
		_set_phone_visible(c, false)
		var away: Vector3 = (node.global_position - c["react_target"])
		away.y = 0.0
		if away.length_squared() < 0.04:
			away = Vector3(1.0, 0.0, 1.0)
		away = away.normalized()
		node.global_position += away * 4.4 * delta
		node.global_position.x = clampf(node.global_position.x, -95.0, 95.0)
		node.global_position.z = clampf(node.global_position.z, -95.0, 95.0)
		node.global_position.y = _ground_y_at(node.global_position)
		_face_direction(node, away)
		_animate_walk(c, 4.4, delta, true)
		if c["panic_timer"] <= 0.0:
			c["mode"] = c["base_mode"]
		return

	if mode == "RECORDING":
		var look: Vector3 = (c["react_target"] - node.global_position)
		look.y = 0.0
		if look.length_squared() > 0.01:
			_face_direction(node, look.normalized())
		_reset_legs(c, delta)
		_set_phone_visible(c, true)
		if is_instance_valid(c["arm_r"]):
			(c["arm_r"] as Node3D).rotation_degrees = Vector3(84.0, -8.0, 0.0)
		if is_instance_valid(c["arm_l"]):
			(c["arm_l"] as Node3D).rotation_degrees = Vector3.ZERO
		return

	# Normal city modes
	_set_phone_visible(c, false)
	if mode == "BUS_WAIT":
		_reset_limbs(c, delta)
		return

	if mode == "WALKER":
		var wps: Array = c["waypoints"]
		if wps.is_empty():
			return
		var target: Vector3 = wps[c["wp_idx"]]
		var to_t := target - node.global_position
		to_t.y = 0.0
		if to_t.length() < 0.45:
			c["wp_idx"] = (int(c["wp_idx"]) + 1) % wps.size()
			return
		var dir := to_t.normalized()
		var spd: float = c["base_speed"]
		node.global_position += dir * spd * delta
		node.global_position.y = _ground_y_at(node.global_position)
		_face_direction(node, dir)
		_animate_walk(c, spd, delta, false)
		return

	if mode == "CROSSWALK":
		var target_pt: Vector3 = c["point_b"] if c["going_to_b"] else c["point_a"]
		var to_pt := target_pt - node.global_position
		to_pt.y = 0.0
		if to_pt.length() < 0.45:
			c["going_to_b"] = not c["going_to_b"]
			return

		# Check if currently standing on footpath waiting to step into road
		var in_road := absf(node.global_position.x) < 10.9 and absf(node.global_position.z) < 10.9
		var near_kerb := (absf(node.global_position.x) < 13.0 and absf(node.global_position.z) < 16.0)
		if not in_road and near_kerb and not world_builder.is_pedestrian_crossing_green(c["cross_axis"]):
			_face_direction(node, to_pt.normalized())
			_reset_limbs(c, delta)
			return

		var cdir := to_pt.normalized()
		var cspd: float = c["base_speed"]
		node.global_position += cdir * cspd * delta
		node.global_position.y = _ground_y_at(node.global_position)
		_face_direction(node, cdir)
		_animate_walk(c, cspd, delta, false)


func _animate_walk(c: Dictionary, speed: float, delta: float, arms_up: bool) -> void:
	c["phase"] += delta * speed * 3.6
	var s: float = sin(c["phase"])
	if is_instance_valid(c["leg_l"]):
		(c["leg_l"] as Node3D).rotation_degrees.x = s * 28.0
	if is_instance_valid(c["leg_r"]):
		(c["leg_r"] as Node3D).rotation_degrees.x = -s * 28.0
	if is_instance_valid(c["arm_l"]):
		(c["arm_l"] as Node3D).rotation_degrees.x = 135.0 if arms_up else (-s * 22.0)
	if is_instance_valid(c["arm_r"]):
		(c["arm_r"] as Node3D).rotation_degrees.x = 135.0 if arms_up else (s * 22.0)


func _reset_legs(c: Dictionary, delta: float) -> void:
	if is_instance_valid(c["leg_l"]):
		(c["leg_l"] as Node3D).rotation_degrees.x = move_toward((c["leg_l"] as Node3D).rotation_degrees.x, 0.0, 180.0 * delta)
	if is_instance_valid(c["leg_r"]):
		(c["leg_r"] as Node3D).rotation_degrees.x = move_toward((c["leg_r"] as Node3D).rotation_degrees.x, 0.0, 180.0 * delta)


func _reset_limbs(c: Dictionary, delta: float) -> void:
	_reset_legs(c, delta)
	if is_instance_valid(c["arm_l"]):
		(c["arm_l"] as Node3D).rotation_degrees = (c["arm_l"] as Node3D).rotation_degrees.move_toward(Vector3.ZERO, 220.0 * delta)
	if is_instance_valid(c["arm_r"]):
		(c["arm_r"] as Node3D).rotation_degrees = (c["arm_r"] as Node3D).rotation_degrees.move_toward(Vector3.ZERO, 220.0 * delta)


func _set_phone_visible(c: Dictionary, show_phone: bool) -> void:
	if is_instance_valid(c["phone"]):
		(c["phone"] as Node3D).visible = show_phone


func _face_direction(node: Node3D, dir: Vector3) -> void:
	if dir.length_squared() < 0.001:
		return
	var target_yaw := atan2(-dir.x, -dir.z)
	node.rotation.y = lerp_angle(node.rotation.y, target_yaw, 0.25)


func _ground_y_at(pos: Vector3) -> float:
	if absf(pos.x) >= 11.0 and absf(pos.z) >= 11.0:
		var in_side_x := absf(pos.x) > 62.0 and absf(pos.x) < 74.0
		var in_side_z := absf(pos.z) > 62.0 and absf(pos.z) < 74.0
		if not in_side_x and not in_side_z:
			return FOOTPATH_Y
	return 0.0


# ------------------------------------------------------------------------------
# ROADSIDE ARGUMENT PAIR & CROWD REACTIONS
# ------------------------------------------------------------------------------

func spawn_argument_pair() -> Dictionary:
	for existing in _arguments:
		if not existing["resolved"]:
			return {
				"pair_id": existing["pair_id"],
				"center": existing["center"],
				"npc_a": existing["npc_a"],
				"npc_b": existing["npc_b"],
				"persona": existing["persona"],
			}

	var center := Vector3(17.3, FOOTPATH_Y, 17.0)
	var pos_a := Vector3(16.4, FOOTPATH_Y, 17.0)
	var pos_b := Vector3(18.2, FOOTPATH_Y, 17.0)

	var npc_a := asset_loader.load_character_visual("npc_pedestrian", {
		"role": "npc_pedestrian",
		"shirt": Color(0.72, 0.22, 0.18),
		"skin": Color(0.62, 0.43, 0.31),
	})
	npc_a.name = "ArgumentCommuterA"
	npc_a.position = pos_a
	npc_a.rotation.y = -PI * 0.5 # Facing +X toward B
	add_child(npc_a)

	var npc_b := asset_loader.load_character_visual("npc_pedestrian", {
		"role": "npc_pedestrian",
		"shirt": Color(0.18, 0.38, 0.64),
		"skin": Color(0.56, 0.38, 0.27),
	})
	npc_b.name = "ArgumentCommuterB"
	npc_b.position = pos_b
	npc_b.rotation.y = PI * 0.5 # Facing -X toward A
	add_child(npc_b)

	# Glowing quest indicator sphere above the roadside argument
	var marker := MeshInstance3D.new()
	marker.name = "ArgumentMarker"
	var sm := SphereMesh.new()
	sm.radius = 0.20
	sm.height = 0.40
	marker.mesh = sm
	var mmat := StandardMaterial3D.new()
	mmat.albedo_color = Color(1.0, 0.58, 0.10)
	mmat.emission_enabled = true
	mmat.emission = Color(1.0, 0.52, 0.08)
	mmat.emission_energy_multiplier = 3.2
	marker.material_override = mmat
	marker.position = center + Vector3(0.0, 2.35, 0.0)
	add_child(marker)

	var entry := {
		"pair_id": "indiranagar_argument",
		"center": center,
		"npc_a": npc_a,
		"npc_b": npc_b,
		"marker": marker,
		"persona": "arguing_commuters",
		"resolved": false,
		"phase": 0.0,
		"a_arm_r": npc_a.find_child("ArmR", true, false),
		"b_arm_r": npc_b.find_child("ArmR", true, false),
		"a_arm_l": npc_a.find_child("ArmL", true, false),
		"b_arm_l": npc_b.find_child("ArmL", true, false),
	}
	_arguments.append(entry)

	return {
		"pair_id": entry["pair_id"],
		"center": center,
		"npc_a": npc_a,
		"npc_b": npc_b,
		"persona": entry["persona"],
	}


func _animate_arguing_pair(arg: Dictionary, delta: float) -> void:
	arg["phase"] += delta * 6.0
	var p: float = arg["phase"]
	if is_instance_valid(arg["a_arm_r"]):
		(arg["a_arm_r"] as Node3D).rotation_degrees.x = 58.0 + sin(p) * 28.0
	if is_instance_valid(arg["a_arm_l"]):
		(arg["a_arm_l"] as Node3D).rotation_degrees.x = 32.0 + cos(p * 1.3) * 18.0
	if is_instance_valid(arg["b_arm_r"]):
		(arg["b_arm_r"] as Node3D).rotation_degrees.x = 62.0 + cos(p * 1.1) * 26.0
	if is_instance_valid(arg["b_arm_l"]):
		(arg["b_arm_l"] as Node3D).rotation_degrees.x = 30.0 + sin(p * 0.9) * 20.0
	if is_instance_valid(arg["marker"]):
		(arg["marker"] as Node3D).position.y = arg["center"].y + 2.35 + sin(p * 0.6) * 0.15


func notify_argument_state(center: Vector3, anger: int, escalated: bool) -> void:
	for c in _civilians:
		var node: Node3D = c["node"]
		if not is_instance_valid(node):
			continue
		var dist := node.global_position.distance_to(center)
		if dist > CROWD_REACT_RADIUS:
			continue

		if escalated or anger >= 100:
			c["mode"] = "PANIC"
			c["react_target"] = center
			c["panic_timer"] = 6.0
		elif anger >= 80:
			c["mode"] = "RECORDING"
			c["react_target"] = center
		elif c["mode"] == "RECORDING" and anger < 65:
			c["mode"] = c["base_mode"]


func get_nearest_argument(pos: Vector3, max_dist: float = 5.5) -> Dictionary:
	for arg in _arguments:
		if arg["resolved"]:
			continue
		if pos.distance_to(arg["center"]) <= max_dist:
			return {
				"pair_id": arg["pair_id"],
				"center": arg["center"],
				"npc_a": arg["npc_a"],
				"npc_b": arg["npc_b"],
				"persona": arg["persona"],
			}
	return {}


func resolve_argument(pair_id: String, calm: bool) -> void:
	for arg in _arguments:
		if arg["pair_id"] != pair_id:
			continue
		arg["resolved"] = true
		if is_instance_valid(arg["marker"]):
			(arg["marker"] as Node3D).visible = false
		for arm_key: String in ["a_arm_r", "a_arm_l", "b_arm_r", "b_arm_l"]:
			if is_instance_valid(arg[arm_key]):
				(arg[arm_key] as Node3D).rotation_degrees = Vector3.ZERO
		if calm:
			notify_argument_state(arg["center"], 15, false)
		else:
			notify_argument_state(arg["center"], 100, true)
			argument_escalated.emit(arg["center"])
		return


# ------------------------------------------------------------------------------
# JAYWALKING DETECTION & MINIMAP BLIPS
# ------------------------------------------------------------------------------

func is_jaywalking(pos: Vector3) -> bool:
	if world_builder == null:
		return false

	var ax := absf(pos.x)
	var az := absf(pos.z)

	# Check central Silk Board 4-way road corridors
	var in_main_ns := ax < 10.5
	var in_main_ew := az < 10.5
	if in_main_ns or in_main_ew:
		# Allow safe passage on green zebra crossings
		if az >= 11.8 and az <= 15.8 and ax < 10.6:
			return not world_builder.is_pedestrian_crossing_green("NS")
		if ax >= 11.8 and ax <= 15.8 and az < 10.6:
			return not world_builder.is_pedestrian_crossing_green("EW")
		return true

	# Check outer district perimeter roads (62m..74m)
	var in_outer_ns := ax > 62.5 and ax < 73.5
	var in_outer_ew := az > 62.5 and az < 73.5
	return in_outer_ns or in_outer_ew


func get_minimap_blips() -> Array[Dictionary]:
	var blips: Array[Dictionary] = []
	for c in _civilians:
		var node: Node3D = c["node"]
		if not is_instance_valid(node):
			continue
		blips.append({
			"position": node.global_position,
			"type": "civilian",
			"recording": c["mode"] == "RECORDING",
		})
	for arg in _arguments:
		if not arg["resolved"]:
			blips.append({
				"position": arg["center"],
				"type": "argument",
				"is_quest": true,
			})
	return blips
