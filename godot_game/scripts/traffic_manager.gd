class_name TrafficManager
extends Node3D

## Manages Silk Board / Indiranagar left-hand traffic, traffic violators,
## emergency Golden Hour ambulance escort, whistle pull-overs, and collision checks.

signal vehicle_pulled_over(info: Dictionary)
signal character_struck(body: Node3D, impulse: Vector3)
signal ambulance_cleared()

const MAX_AMBIENT_VEHICLES := 14
const SPAWN_INTERVAL := 1.45

var world_builder: WorldBuilder
var asset_loader: AssetLoader

var _lanes: Array[Dictionary] = []
var _vehicles: Array[Dictionary] = []
var _spawn_timer: float = 0.0
var _rng := RandomNumberGenerator.new()
var _hit_cooldowns: Dictionary = {} # instance_id -> timestamp_sec
var _plate_counter: int = 101

var _ambulance_entry: Dictionary = {}
var _blocking_entry: Dictionary = {}
var _ambulance_cleared_emitted: bool = false


func _ready() -> void:
	_rng.randomize()
	_init_lanes()


func setup(wb: WorldBuilder, loader: AssetLoader) -> void:
	world_builder = wb
	asset_loader = loader
	if _lanes.is_empty():
		_init_lanes()
	_seed_initial_traffic()


func _init_lanes() -> void:
	# Authentic Bengaluru left-hand drive lane definitions
	_lanes = [
		{"id": "NS_N_INNER", "axis": "NS", "dir": Vector3(0, 0, -1), "rot_y": 0.0, "fixed": -3.8, "spawn": 96.0, "despawn": -102.0, "stop": 17.5},
		{"id": "NS_N_OUTER", "axis": "NS", "dir": Vector3(0, 0, -1), "rot_y": 0.0, "fixed": -7.6, "spawn": 96.0, "despawn": -102.0, "stop": 17.5},
		{"id": "NS_S_INNER", "axis": "NS", "dir": Vector3(0, 0, 1), "rot_y": PI, "fixed": 3.8, "spawn": -96.0, "despawn": 102.0, "stop": -17.5},
		{"id": "NS_S_OUTER", "axis": "NS", "dir": Vector3(0, 0, 1), "rot_y": PI, "fixed": 7.6, "spawn": -96.0, "despawn": 102.0, "stop": -17.5},
		{"id": "EW_E_INNER", "axis": "EW", "dir": Vector3(1, 0, 0), "rot_y": -PI * 0.5, "fixed": -3.8, "spawn": -96.0, "despawn": 102.0, "stop": -17.5},
		{"id": "EW_E_OUTER", "axis": "EW", "dir": Vector3(1, 0, 0), "rot_y": -PI * 0.5, "fixed": -7.6, "spawn": -96.0, "despawn": 102.0, "stop": -17.5},
		{"id": "EW_W_INNER", "axis": "EW", "dir": Vector3(-1, 0, 0), "rot_y": PI * 0.5, "fixed": 3.8, "spawn": 96.0, "despawn": -102.0, "stop": 17.5},
		{"id": "EW_W_OUTER", "axis": "EW", "dir": Vector3(-1, 0, 0), "rot_y": PI * 0.5, "fixed": 7.6, "spawn": 96.0, "despawn": -102.0, "stop": 17.5},
	]


func _seed_initial_traffic() -> void:
	for i in range(8):
		var lane: Dictionary = _lanes[i % _lanes.size()]
		var vtype := _pick_ambient_vehicle_type()
		var offset := _rng.randf_range(26.0, 84.0)
		var pos := _lane_pos(lane, lane["spawn"] - _forward_coord(lane) * offset)
		if not _is_spot_crowded(pos, 10.5):
			_spawn_vehicle_internal(vtype, lane, pos, "", "", false, false)


func _process(delta: float) -> void:
	if world_builder == null or asset_loader == null:
		return

	_spawn_timer += delta
	if _spawn_timer >= SPAWN_INTERVAL:
		_spawn_timer = 0.0
		if _count_ambient_vehicles() < MAX_AMBIENT_VEHICLES:
			_try_spawn_ambient()

	var to_remove: Array[int] = []
	var siren_flash_red := (int(Time.get_ticks_msec() / 180) % 2) == 0

	for i in range(_vehicles.size()):
		var v: Dictionary = _vehicles[i]
		var node: Node3D = v["node"]
		if not is_instance_valid(node):
			to_remove.append(i)
			continue

		_update_vehicle(v, delta, siren_flash_red)

		# Check despawn bounds for non-quest ambient vehicles
		if not v["is_quest"] and v["state"] == "DRIVING":
			var p := node.global_position
			if absf(p.x) > 105.0 or absf(p.z) > 105.0:
				to_remove.append(i)

	for idx in range(to_remove.size() - 1, -1, -1):
		var rem_idx: int = to_remove[idx]
		var dead: Node3D = _vehicles[rem_idx]["node"]
		if is_instance_valid(dead):
			dead.queue_free()
		_vehicles.remove_at(rem_idx)


func _update_vehicle(v: Dictionary, delta: float, siren_flash_red: bool) -> void:
	var node: Node3D = v["node"]
	var lane: Dictionary = v["lane"]
	var dir: Vector3 = v["dir"]
	var state: String = v["state"]

	# Flash ambulance sirens continuously
	if v["type"] == "ambulance":
		_update_sirens(v["sirens"], siren_flash_red)
		if not _ambulance_cleared_emitted and node.global_position.z < -18.0:
			_ambulance_cleared_emitted = true
			ambulance_cleared.emit()

	if state == "PULLED_OVER" or state == "BLOCKING":
		v["speed"] = move_toward(v["speed"], 0.0, 18.0 * delta)
		_set_brake_lights(v["taillights"], true)
		return

	# Check if ambulance is waiting on signal or blocking vehicle
	if v["type"] == "ambulance":
		var blocking_still_there := false
		if not _blocking_entry.is_empty() and is_instance_valid(_blocking_entry.get("node")):
			var bstate: String = _blocking_entry.get("state", "")
			if bstate == "BLOCKING" or bstate == "PULLED_OVER":
				blocking_still_there = true
		var ns_green := world_builder.get_signal_state("NS") == "GREEN"
		var before_junction := node.global_position.z > 14.0
		if before_junction and (blocking_still_there or not ns_green):
			# Creep right up behind blocking driver / stop line and wait
			var target_speed := 0.0
			if _has_obstacle_ahead(v, 9.0):
				target_speed = 0.0
			elif node.global_position.z > 30.0:
				target_speed = 8.0
			v["speed"] = move_toward(v["speed"], target_speed, 16.0 * delta)
			_move_and_spin(v, dir, delta)
			_set_brake_lights(v["taillights"], target_speed < 0.5)
			return

	# Normal driving or clearing
	var desired_speed: float = v["base_speed"]
	var must_stop := false

	# Obey traffic lights unless red-light violator or already past stop line
	if state == "DRIVING" and v["violation"] != "Red light jump":
		if _should_stop_at_signal(v):
			must_stop = true

	# Maintain safe spacing behind vehicle ahead in lane
	if _has_obstacle_ahead(v, v["length"] * 0.75 + 4.8):
		must_stop = true

	# If quest vehicle is clearing after release, steer slightly aside then go
	if state == "CLEARING":
		desired_speed = v["base_speed"] * 1.15
		if v.get("is_blocking", false):
			# Pull out of inner lane smoothly toward outer kerb while advancing
			var target_x: float = -7.8
			node.global_position.x = move_toward(node.global_position.x, target_x, 4.5 * delta)

	if must_stop:
		desired_speed = 0.0

	var accel := 18.0 if desired_speed < v["speed"] else 8.5
	v["speed"] = move_toward(v["speed"], desired_speed, accel * delta)
	_move_and_spin(v, dir, delta)
	_set_brake_lights(v["taillights"], v["speed"] < 1.5 or must_stop)


func _move_and_spin(v: Dictionary, dir: Vector3, delta: float) -> void:
	var node: Node3D = v["node"]
	var dist: float = v["speed"] * delta
	if dist <= 0.0001:
		return
	node.global_position += dir * dist
	var wheel_r: float = v["wheel_radius"]
	for w in v["wheels"]:
		if is_instance_valid(w):
			(w as Node3D).rotate_x(-dist / maxf(wheel_r, 0.15))


func _should_stop_at_signal(v: Dictionary) -> bool:
	var lane: Dictionary = v["lane"]
	var axis: String = lane["axis"]
	var sig := world_builder.get_signal_state(axis)
	if sig == "GREEN":
		return false

	var pos: Vector3 = (v["node"] as Node3D).global_position
	var coord := pos.z if axis == "NS" else pos.x
	var stop_coord: float = lane["stop"]
	var forward_sign := 1.0 if (lane["dir"].z > 0.5 or lane["dir"].x > 0.5) else -1.0

	# Distance from vehicle nose to stop line (positive = approaching before line)
	var dist_to_stop := (stop_coord - coord) * forward_sign
	var half_len: float = v["length"] * 0.5
	return dist_to_stop >= (half_len - 0.5) and dist_to_stop <= (half_len + 9.5)


func _has_obstacle_ahead(self_v: Dictionary, check_dist: float) -> bool:
	var self_node: Node3D = self_v["node"]
	var self_pos := self_node.global_position
	var self_dir: Vector3 = self_v["dir"]

	for other in _vehicles:
		if other["node"] == self_node or not is_instance_valid(other["node"]):
			continue
		var other_pos: Vector3 = (other["node"] as Node3D).global_position
		var delta_vec := other_pos - self_pos
		var forward_proj := delta_vec.dot(self_dir)
		if forward_proj <= 0.2 or forward_proj > check_dist + other["length"] * 0.5:
			continue
		var lateral := (delta_vec - self_dir * forward_proj).length()
		if lateral < 2.2:
			return true
	return false


func _set_brake_lights(taillights: Array, braking: bool) -> void:
	for tl in taillights:
		if is_instance_valid(tl) and tl is MeshInstance3D:
			var mat := (tl as MeshInstance3D).material_override
			if mat is StandardMaterial3D:
				(mat as StandardMaterial3D).emission_energy_multiplier = 4.2 if braking else 1.4


func _update_sirens(sirens: Array, flash_red: bool) -> void:
	for s in sirens:
		if not is_instance_valid(s):
			continue
		if s is OmniLight3D:
			var omni := s as OmniLight3D
			omni.light_color = Color(1.0, 0.12, 0.12) if flash_red else Color(0.15, 0.42, 1.0)
			omni.light_energy = 5.5
		elif s is MeshInstance3D:
			var mi := s as MeshInstance3D
			var mat := mi.material_override
			if mat is StandardMaterial3D:
				var is_red_pod := mi.name.contains("Red")
				var active := (is_red_pod and flash_red) or ((not is_red_pod) and (not flash_red))
				(mat as StandardMaterial3D).emission_energy_multiplier = 6.0 if active else 0.5


# ------------------------------------------------------------------------------
# SPAWNING HELPERS
# ------------------------------------------------------------------------------

func _try_spawn_ambient() -> void:
	var lane: Dictionary = _lanes[_rng.randi_range(0, _lanes.size() - 1)]
	var vtype := _pick_ambient_vehicle_type()
	var pos := _lane_pos(lane, lane["spawn"])
	if _is_spot_crowded(pos, 11.5):
		return

	var is_violator := _rng.randf() < 0.24
	var violation := ""
	var persona := _default_persona_for_vehicle(vtype)
	var wrong_side := false

	if is_violator:
		if vtype == "scooter":
			var roll := _rng.randf()
			if roll < 0.55:
				violation = "No helmet on two-wheeler"
			else:
				violation = "Wrong-side driving"
				wrong_side = true
		elif vtype == "auto_rickshaw":
			violation = "Red light jump"
		else:
			violation = "Red light jump"

	var spawn_dir: Vector3 = lane["dir"]
	var spawn_rot: float = lane["rot_y"]
	if wrong_side:
		# Spawn on outer lane heading the OPPOSITE direction!
		spawn_dir = -spawn_dir
		spawn_rot = fmod(spawn_rot + PI, TAU)
		pos = _lane_pos(lane, -lane["spawn"] * 0.72)
		if _is_spot_crowded(pos, 10.0):
			return

	_spawn_vehicle_internal(vtype, lane, pos, persona, violation, is_violator, false, spawn_dir, spawn_rot)


func spawn_quest_violator(persona: String, violation: String, vtype: String) -> Node3D:
	var lane: Dictionary = _lanes[1] # NS_N_OUTER
	if vtype == "scooter":
		lane = _lanes[5] # EW_E_OUTER
	elif vtype == "auto_rickshaw":
		lane = _lanes[3] # NS_S_OUTER

	var spawn_dir: Vector3 = lane["dir"]
	var spawn_rot: float = lane["rot_y"]
	var dist_from_center := 34.0
	var pos: Vector3

	if violation.to_lower().contains("wrong"):
		# Spawn on outer lane driving against traffic toward the junction
		spawn_dir = -lane["dir"]
		spawn_rot = fmod(lane["rot_y"] + PI, TAU)

	var drive_axis_coord: float = (-spawn_dir.z if lane["axis"] == "NS" else -spawn_dir.x) * dist_from_center
	pos = _lane_pos(lane, drive_axis_coord)

	# Ensure clear spot around quest violator
	if _is_spot_crowded(pos, 6.5):
		pos -= spawn_dir * 8.0

	var entry := _spawn_vehicle_internal(vtype, lane, pos, persona, violation, true, true, spawn_dir, spawn_rot)
	return entry["node"]


func spawn_emergency_ambulance() -> Dictionary:
	_ambulance_cleared_emitted = false
	var lane: Dictionary = _lanes[0] # NS_N_INNER (X = -3.8, heading -Z North)

	# 1. Stubborn blocking vehicle right ahead of ambulance near stop line
	var block_pos := Vector3(-3.8, 0.0, 22.0)
	_blocking_entry = _spawn_vehicle_internal(
		"sedan",
		lane,
		block_pos,
		"stubborn_suv_driver",
		"Blocking emergency ambulance lane",
		true,
		true,
		lane["dir"],
		lane["rot_y"]
	)
	_blocking_entry["state"] = "BLOCKING"
	_blocking_entry["is_blocking"] = true
	_blocking_entry["speed"] = 0.0

	# 2. Emergency Ambulance queued right behind the blocking car
	var amb_pos := Vector3(-3.8, 0.0, 32.0)
	_ambulance_entry = _spawn_vehicle_internal(
		"ambulance",
		lane,
		amb_pos,
		"ambulance_paramedic",
		"Golden Hour Emergency",
		false,
		true,
		lane["dir"],
		lane["rot_y"]
	)

	return {
		"ambulance": _ambulance_entry["node"],
		"blocking_vehicle": _blocking_entry["node"],
		"axis": "NS",
		"position": amb_pos,
		"blocking_info": _build_vehicle_info(_blocking_entry),
	}


func _spawn_vehicle_internal(
	vtype: String,
	lane: Dictionary,
	pos: Vector3,
	persona: String,
	violation: String,
	is_violator: bool,
	is_quest: bool,
	override_dir: Vector3 = Vector3.ZERO,
	override_rot: float = -999.0
) -> Dictionary:
	var palette := _pick_vehicle_palette(vtype)
	var vis := asset_loader.load_vehicle_visual(vtype, palette)
	var root: Node3D = vis["root"]
	root.name = "%s_%d" % [vtype.capitalize(), _plate_counter]
	root.position = pos
	root.rotation.y = lane["rot_y"] if override_rot < -100.0 else override_rot

	# Attach StaticBody3D hull collider so players collide cleanly with vehicles
	var dims := _vehicle_dimensions(vtype)
	var sb := StaticBody3D.new()
	sb.name = "VehicleCollider"
	var col := CollisionShape3D.new()
	var bshape := BoxShape3D.new()
	bshape.size = dims["size"]
	col.shape = bshape
	col.position = Vector3(0.0, dims["size"].y * 0.5 + 0.12, 0.0)
	sb.add_child(col)
	root.add_child(sb)

	# Add visible driver/rider on scooters & autos so violations like No Helmet read clearly
	_attach_vehicle_rider(root, vtype, persona, violation)

	# Subtle floating quest marker beacon above quest vehicles
	if is_quest and vtype != "ambulance":
		var beacon := MeshInstance3D.new()
		beacon.name = "QuestIndicator"
		var bmesh := SphereMesh.new()
		bmesh.radius = 0.22
		bmesh.height = 0.44
		beacon.mesh = bmesh
		var bmat := StandardMaterial3D.new()
		bmat.albedo_color = Color(1.0, 0.35, 0.12)
		bmat.emission_enabled = true
		bmat.emission = Color(1.0, 0.32, 0.1)
		bmat.emission_energy_multiplier = 3.5
		beacon.material_override = bmat
		beacon.position = Vector3(0.0, dims["size"].y + 0.85, 0.0)
		root.add_child(beacon)

	add_child(root)

	_plate_counter += 1
	var plate := "KA-01-MG-%04d" % (1000 + (_plate_counter * 37) % 8999)
	var dir_vec: Vector3 = lane["dir"] if override_dir == Vector3.ZERO else override_dir

	var entry := {
		"node": root,
		"type": vtype,
		"lane": lane,
		"dir": dir_vec,
		"state": "DRIVING",
		"speed": dims["speed"],
		"base_speed": dims["speed"],
		"length": dims["size"].z,
		"width": dims["size"].x,
		"wheel_radius": dims["wheel_r"],
		"wheels": vis["wheels"],
		"taillights": vis["taillights"],
		"headlights": vis["headlights"],
		"sirens": vis["sirens"],
		"persona": persona if not persona.is_empty() else _default_persona_for_vehicle(vtype),
		"violation": violation,
		"is_violator": is_violator,
		"is_quest": is_quest,
		"is_blocking": false,
		"plate": plate,
	}
	_vehicles.append(entry)
	return entry


func _attach_vehicle_rider(root: Node3D, vtype: String, persona: String, violation: String) -> void:
	if vtype != "scooter" and vtype != "auto_rickshaw":
		return
	var has_helmet := not violation.to_lower().contains("helmet")
	var role := "delivery" if persona.to_lower().contains("delivery") else "npc_driver"
	var rider_palette := {
		"role": role,
		"helmet": has_helmet if vtype == "scooter" else false,
		"shirt": Color(0.90, 0.28, 0.14) if role == "delivery" else Color(0.65, 0.58, 0.42),
	}
	var rider := asset_loader.load_character_visual("npc_driver", rider_palette)
	rider.name = "VehicleRider"
	if vtype == "scooter":
		rider.position = Vector3(0.0, 0.40, 0.20)
		rider.scale = Vector3(0.88, 0.88, 0.88)
	else:
		rider.position = Vector3(0.0, 0.25, -0.22)
		rider.scale = Vector3(0.84, 0.84, 0.84)
	root.add_child(rider)


# ------------------------------------------------------------------------------
# PUBLIC GAMEPLAY API (WHISTLE PULL-OVER, PHONE SCAN, RELEASE, COLLISIONS, MINIMAP)
# ------------------------------------------------------------------------------

func try_pull_over_in_view(origin: Vector3, forward: Vector3, max_dist: float = 55.0) -> Dictionary:
	var best_idx := _find_best_vehicle_index(origin, forward, max_dist, false)
	if best_idx < 0:
		return {}

	var v: Dictionary = _vehicles[best_idx]
	v["state"] = "PULLED_OVER"
	v["speed"] = 0.0
	var info := _build_vehicle_info(v)
	vehicle_pulled_over.emit(info)
	return info


func find_violator_in_view(origin: Vector3, forward: Vector3, max_dist: float = 55.0) -> Dictionary:
	var best_idx := _find_best_vehicle_index(origin, forward, max_dist, true)
	if best_idx < 0:
		return {}
	return _build_vehicle_info(_vehicles[best_idx])


func release_vehicle(vehicle: Node3D) -> void:
	if not is_instance_valid(vehicle):
		return
	for v in _vehicles:
		if v["node"] == vehicle:
			v["state"] = "CLEARING"
			v["is_violator"] = false
			v["is_blocking"] = false
			var marker := vehicle.get_node_or_null("QuestIndicator")
			if marker != null:
				marker.visible = false
			return


func check_character_hits(characters: Array) -> void:
	var now := Time.get_ticks_msec() * 0.001
	for ch in characters:
		if not is_instance_valid(ch) or not (ch is Node3D):
			continue
		var cnode := ch as Node3D
		var cid := cnode.get_instance_id()
		if _hit_cooldowns.has(cid) and now - float(_hit_cooldowns[cid]) < 2.2:
			continue

		var cpos := cnode.global_position
		for v in _vehicles:
			if not is_instance_valid(v["node"]) or v["speed"] < 3.6:
				continue
			var vnode: Node3D = v["node"]
			var vpos := vnode.global_position
			if absf(cpos.y - vpos.y) > 2.2:
				continue

			var local_delta := vnode.global_transform.basis.inverse() * (cpos - vpos)
			var half_w: float = v["width"] * 0.5 + 0.35
			var half_l: float = v["length"] * 0.5 + 0.35
			if absf(local_delta.x) <= half_w and absf(local_delta.z) <= half_l:
				_hit_cooldowns[cid] = now
				var impulse: Vector3 = (v["dir"] * float(v["speed"]) * 1.15) + Vector3(0.0, 4.2, 0.0)
				character_struck.emit(cnode, impulse)
				break


func get_minimap_blips() -> Array[Dictionary]:
	var blips: Array[Dictionary] = []
	for v in _vehicles:
		var node: Node3D = v["node"]
		if not is_instance_valid(node):
			continue
		var btype := "vehicle"
		if v["type"] == "ambulance":
			btype = "ambulance"
		elif v["is_violator"]:
			btype = "violator"
		blips.append({
			"position": node.global_position,
			"type": btype,
			"is_violator": v["is_violator"],
			"is_quest": v["is_quest"],
		})
	return blips


# ------------------------------------------------------------------------------
# INTERNAL UTILITIES
# ------------------------------------------------------------------------------

func _find_best_vehicle_index(origin: Vector3, forward: Vector3, max_dist: float, violators_only: bool) -> int:
	var flat_fwd := Vector3(forward.x, 0.0, forward.z).normalized()
	if flat_fwd.length_squared() < 0.01:
		flat_fwd = Vector3(0.0, 0.0, -1.0)

	var best_idx := -1
	var best_score := -99999.0

	for i in range(_vehicles.size()):
		var v: Dictionary = _vehicles[i]
		var node: Node3D = v["node"]
		if not is_instance_valid(node):
			continue
		if v["type"] == "ambulance":
			continue
		if violators_only and not v["is_violator"]:
			continue

		var to_v := node.global_position - origin
		to_v.y = 0.0
		var dist := to_v.length()
		if dist > max_dist:
			continue

		var dot := 1.0 if dist < 2.0 else flat_fwd.dot(to_v.normalized())
		if dot < 0.38 and dist > 10.5:
			continue

		var score := (60.0 - dist) + dot * 25.0
		if v["is_quest"]:
			score += 55.0
		if v["is_violator"]:
			score += 30.0
		if v["state"] == "BLOCKING":
			score += 40.0

		if score > best_score:
			best_score = score
			best_idx = i

	return best_idx


func _build_vehicle_info(v: Dictionary) -> Dictionary:
	var node: Node3D = v["node"]
	return {
		"vehicle": node,
		"vehicle_type": v["type"],
		"persona": v["persona"],
		"violation": v["violation"] if not v["violation"].is_empty() else "Routine traffic check",
		"is_violator": v["is_violator"],
		"is_quest": v["is_quest"],
		"plate": v["plate"],
		"position": node.global_position if is_instance_valid(node) else Vector3.ZERO,
	}


func _count_ambient_vehicles() -> int:
	var c := 0
	for v in _vehicles:
		if not v["is_quest"]:
			c += 1
	return c


func _pick_ambient_vehicle_type() -> String:
	var r := _rng.randf()
	if r < 0.34:
		return "auto_rickshaw"
	elif r < 0.62:
		return "scooter"
	elif r < 0.88:
		return "sedan"
	return "bmtc_bus"


func _default_persona_for_vehicle(vtype: String) -> String:
	match vtype:
		"auto_rickshaw":
			return "auto_driver"
		"scooter":
			return "delivery_rider"
		"bmtc_bus":
			return "bmtc_driver"
		"ambulance":
			return "ambulance_paramedic"
		_:
			return "it_commuter"


func _pick_vehicle_palette(vtype: String) -> Dictionary:
	match vtype:
		"auto_rickshaw":
			return {"primary": Color(0.06, 0.42, 0.18), "secondary": Color(0.95, 0.74, 0.08)}
		"scooter":
			var cols: Array[Color] = [Color(0.14, 0.30, 0.62), Color(0.76, 0.16, 0.18), Color(0.24, 0.26, 0.30), Color(0.90, 0.42, 0.12)]
			return {"primary": cols[_rng.randi_range(0, cols.size() - 1)]}
		"bmtc_bus":
			return {"primary": Color(0.06, 0.34, 0.72)}
		_:
			var sedan_cols: Array[Color] = [Color(0.75, 0.78, 0.82), Color(0.16, 0.22, 0.34), Color(0.58, 0.12, 0.14), Color(0.22, 0.24, 0.26), Color(0.88, 0.88, 0.90)]
			return {"primary": sedan_cols[_rng.randi_range(0, sedan_cols.size() - 1)]}


func _vehicle_dimensions(vtype: String) -> Dictionary:
	match vtype:
		"scooter":
			return {"size": Vector3(0.75, 1.15, 1.75), "speed": 12.5, "wheel_r": 0.22}
		"auto_rickshaw":
			return {"size": Vector3(1.36, 1.65, 2.55), "speed": 11.0, "wheel_r": 0.22}
		"bmtc_bus":
			return {"size": Vector3(2.55, 3.05, 9.30), "speed": 9.2, "wheel_r": 0.48}
		"ambulance":
			return {"size": Vector3(2.15, 2.40, 5.20), "speed": 15.5, "wheel_r": 0.38}
		_:
			return {"size": Vector3(1.85, 1.45, 4.20), "speed": 13.5, "wheel_r": 0.33}


func _lane_pos(lane: Dictionary, forward_coord: float) -> Vector3:
	if lane["axis"] == "NS":
		return Vector3(lane["fixed"], 0.0, forward_coord)
	return Vector3(forward_coord, 0.0, lane["fixed"])


func _forward_coord(lane: Dictionary) -> float:
	if lane["axis"] == "NS":
		return -lane["dir"].z # spawn is at +96 when dir is -1, -96 when dir is +1
	return -lane["dir"].x


func _is_spot_crowded(pos: Vector3, min_dist: float) -> bool:
	for v in _vehicles:
		var node: Node3D = v["node"]
		if is_instance_valid(node) and node.global_position.distance_to(pos) < min_dist:
			return true
	return false
