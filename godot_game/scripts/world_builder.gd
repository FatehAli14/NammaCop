class_name WorldBuilder
extends Node3D

## Builds the 220m x 220m Bengaluru Silk Board / Indiranagar Forward+ PBR district,
## interactive landmarks, overhead Kannada/English gantries, and 4-way traffic signals.

signal signal_changed(ns_state: String, ew_state: String)

const DISTRICT_HALF := 110.0
const MAIN_ROAD_HALF := 11.0
const SIDE_ROAD_OFFSET := 68.0
const SIDE_ROAD_HALF := 6.0
const FOOTPATH_HEIGHT := 0.14

const CHAI_STALL_POS := Vector3(-19.0, 0.0, -18.5)
const BUS_STOP_POS := Vector3(18.0, 0.0, -17.5)
const SIGNAL_BOX_POS := Vector3(-13.5, 0.0, -13.5)

const GREEN_DURATION := 14.0
const AMBER_DURATION := 3.0

var asset_loader: AssetLoader
var _built: bool = false

var _cycle_state: String = "NS_GREEN" # NS_GREEN, NS_AMBER, EW_GREEN, EW_AMBER
var _state_timer: float = 0.0
var _emergency_timer: float = 0.0
var _emergency_axis: String = ""

# Signal visual references
var _ns_red_mats: Array[StandardMaterial3D] = []
var _ns_amber_mats: Array[StandardMaterial3D] = []
var _ns_green_mats: Array[StandardMaterial3D] = []
var _ew_red_mats: Array[StandardMaterial3D] = []
var _ew_amber_mats: Array[StandardMaterial3D] = []
var _ew_green_mats: Array[StandardMaterial3D] = []
var _ped_ns_mats: Array[StandardMaterial3D] = []
var _ped_ew_mats: Array[StandardMaterial3D] = []
var _signal_box_led_mat: StandardMaterial3D
var _rain_particles: GPUParticles3D
var _sign_font: SystemFont


func _ready() -> void:
	if not _built:
		var loader := AssetLoader.new()
		loader.name = "LocalAssetLoader"
		add_child(loader)
		build_world(loader)


func setup(loader: AssetLoader) -> void:
	build_world(loader)


func build_world(loader: AssetLoader) -> void:
	if _built:
		return
	_built = true
	asset_loader = loader

	_sign_font = SystemFont.new()
	_sign_font.font_names = PackedStringArray(["Nirmala UI", "Tunga", "Segoe UI", "Arial"])

	_build_atmosphere_and_rain()
	_build_ground_and_roads()
	_build_footpaths_and_kerbs()
	_build_flyover()
	_build_gantries_and_signs()
	_build_traffic_signals()
	_build_streetlamps()
	_build_interactive_landmarks()
	_build_trees_and_city_blocks()
	_update_signal_visuals()


func _process(delta: float) -> void:
	if not _built:
		return

	if _emergency_timer > 0.0:
		_emergency_timer = maxf(0.0, _emergency_timer - delta)
		if _signal_box_led_mat != null:
			var pulse := 0.5 + 0.5 * sin(Time.get_ticks_msec() * 0.012)
			_signal_box_led_mat.albedo_color = Color(0.1, 0.95, 0.55)
			_signal_box_led_mat.emission = Color(0.1, 1.0, 0.6)
			_signal_box_led_mat.emission_energy_multiplier = 2.0 + pulse * 3.5
		if _emergency_timer <= 0.0:
			_emergency_axis = ""
			_state_timer = 0.0
			_update_signal_visuals()
			signal_changed.emit(get_signal_state("NS"), get_signal_state("EW"))
		return

	_state_timer += delta
	var advanced := false
	match _cycle_state:
		"NS_GREEN":
			if _state_timer >= GREEN_DURATION:
				_cycle_state = "NS_AMBER"
				_state_timer = 0.0
				advanced = true
		"NS_AMBER":
			if _state_timer >= AMBER_DURATION:
				_cycle_state = "EW_GREEN"
				_state_timer = 0.0
				advanced = true
		"EW_GREEN":
			if _state_timer >= GREEN_DURATION:
				_cycle_state = "EW_AMBER"
				_state_timer = 0.0
				advanced = true
		"EW_AMBER":
			if _state_timer >= AMBER_DURATION:
				_cycle_state = "NS_GREEN"
				_state_timer = 0.0
				advanced = true

	if _signal_box_led_mat != null:
		_signal_box_led_mat.albedo_color = Color(0.95, 0.68, 0.12)
		_signal_box_led_mat.emission = Color(1.0, 0.65, 0.1)
		_signal_box_led_mat.emission_energy_multiplier = 1.8

	if advanced:
		_update_signal_visuals()
		signal_changed.emit(get_signal_state("NS"), get_signal_state("EW"))


func get_signal_state(axis: String) -> String:
	var ax := axis.to_upper()
	if _emergency_timer > 0.0 and not _emergency_axis.is_empty():
		return "GREEN" if ax == _emergency_axis else "RED"
	if ax == "NS":
		if _cycle_state == "NS_GREEN":
			return "GREEN"
		elif _cycle_state == "NS_AMBER":
			return "AMBER"
		return "RED"
	else:
		if _cycle_state == "EW_GREEN":
			return "GREEN"
		elif _cycle_state == "EW_AMBER":
			return "AMBER"
		return "RED"


func is_pedestrian_crossing_green(axis: String) -> bool:
	# Crossing across NS carriageway (moving EW) is safe when NS vehicle traffic is RED.
	# Crossing across EW carriageway (moving NS) is safe when EW vehicle traffic is RED.
	var ax := axis.to_upper()
	if _emergency_timer > 0.0:
		return ax != _emergency_axis
	if ax == "NS":
		return _cycle_state == "EW_GREEN"
	return _cycle_state == "NS_GREEN"


func trigger_emergency_green_corridor(axis: String, duration: float = 20.0) -> void:
	var ax := axis.to_upper()
	if ax != "NS" and ax != "EW":
		ax = "NS"
	_emergency_axis = ax
	_emergency_timer = duration
	_cycle_state = "NS_GREEN" if ax == "NS" else "EW_GREEN"
	_state_timer = 0.0
	_update_signal_visuals()
	signal_changed.emit(get_signal_state("NS"), get_signal_state("EW"))


func get_chai_stall_position() -> Vector3:
	return CHAI_STALL_POS


func get_bus_stop_position() -> Vector3:
	return BUS_STOP_POS


func get_signal_box_position() -> Vector3:
	return SIGNAL_BOX_POS


func update_rain_center(world_pos: Vector3) -> void:
	if _rain_particles != null:
		_rain_particles.global_position = Vector3(world_pos.x, 19.0, world_pos.z)


# ------------------------------------------------------------------------------
# ATMOSPHERE & MONSOON RAIN
# ------------------------------------------------------------------------------

func _build_atmosphere_and_rain() -> void:
	var world_env := WorldEnvironment.new()
	world_env.name = "WorldEnvironment"
	world_env.environment = asset_loader.create_overcast_environment()
	add_child(world_env)

	var sun := DirectionalLight3D.new()
	sun.name = "MonsoonSun"
	sun.light_color = Color(0.84, 0.89, 0.97)
	sun.light_energy = 1.25
	sun.rotation_degrees = Vector3(-52.0, 34.0, 0.0)
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
	sun.directional_shadow_max_distance = 135.0
	sun.shadow_bias = 0.04
	add_child(sun)

	# Subtle monsoon rain streaks via GPUParticles3D
	var rain := GPUParticles3D.new()
	rain.name = "MonsoonRain"
	rain.position = Vector3(0.0, 19.0, 0.0)
	rain.amount = 1400
	rain.lifetime = 1.35
	rain.preprocess = 1.0
	rain.visibility_aabb = AABB(Vector3(-60.0, -24.0, -60.0), Vector3(120.0, 30.0, 120.0))

	var pmat := ParticleProcessMaterial.new()
	pmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pmat.emission_box_extents = Vector3(52.0, 2.0, 52.0)
	pmat.direction = Vector3(-0.08, -1.0, 0.04)
	pmat.spread = 3.0
	pmat.initial_velocity_min = 18.0
	pmat.initial_velocity_max = 24.0
	pmat.gravity = Vector3(0.0, -9.8, 0.0)
	rain.process_material = pmat

	var streak := QuadMesh.new()
	streak.size = Vector2(0.018, 0.65)
	var streak_mat := StandardMaterial3D.new()
	streak_mat.albedo_color = Color(0.72, 0.80, 0.90, 0.28)
	streak_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	streak_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	streak_mat.billboard_mode = BaseMaterial3D.BILLBOARD_FIXED_Y
	streak.material = streak_mat
	rain.draw_pass_1 = streak

	add_child(rain)
	_rain_particles = rain


# ------------------------------------------------------------------------------
# GROUND, WET ASPHALT ROADS & MARKINGS
# ------------------------------------------------------------------------------

func _build_ground_and_roads() -> void:
	var asphalt_mat := asset_loader.get_wet_asphalt_material()

	# Base 220m x 220m roadbed with solid static floor collider at Y = 0
	var ground_body := StaticBody3D.new()
	ground_body.name = "RoadbedGround"
	add_child(ground_body)

	var ground_mesh := MeshInstance3D.new()
	ground_mesh.name = "AsphaltPlane"
	var plane := PlaneMesh.new()
	plane.size = Vector2(DISTRICT_HALF * 2.0, DISTRICT_HALF * 2.0)
	ground_mesh.mesh = plane
	ground_mesh.material_override = asphalt_mat
	ground_body.add_child(ground_mesh)

	var col := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = Vector3(DISTRICT_HALF * 2.0, 1.0, DISTRICT_HALF * 2.0)
	col.shape = shape
	col.position = Vector3(0.0, -0.5, 0.0)
	ground_body.add_child(col)

	var markings_root := Node3D.new()
	markings_root.name = "RoadMarkings"
	add_child(markings_root)

	var white_paint := _flat_paint_mat(Color(0.90, 0.91, 0.93), 0.45)
	var yellow_paint := _flat_paint_mat(Color(0.94, 0.72, 0.08), 0.45)

	# Zebra Crossings on all 4 Silk Board main arms (12.2m to 15.4m)
	for arm_dir: Vector3 in [Vector3(0, 0, -1), Vector3(0, 0, 1), Vector3(-1, 0, 0), Vector3(1, 0, 0)]:
		var is_ns: bool = absf(arm_dir.z) > 0.5
		var center_offset: float = 13.8
		for idx: int in range(-4, 5):
			var lateral: float = idx * 2.15
			var pos: Vector3 = arm_dir * center_offset
			var stripe_size: Vector3 = Vector3(1.05, 0.02, 3.2) if is_ns else Vector3(3.2, 0.02, 1.05)
			if is_ns:
				pos.x = lateral
			else:
				pos.z = lateral
			_add_marking(markings_root, pos, stripe_size, white_paint)

		# Solid white stop line at 16.2m
		var stop_pos: Vector3 = arm_dir * 16.2
		var stop_size: Vector3 = Vector3(9.6, 0.02, 0.36) if is_ns else Vector3(0.36, 0.02, 9.6)
		if is_ns:
			stop_pos.x = -5.2 if arm_dir.z > 0.0 else 5.2
		else:
			stop_pos.z = 5.2 if arm_dir.x > 0.0 else -5.2
		# Actually put stop line across approaching left-hand half of road
		if is_ns:
			# North arm (Z = -16.2): Southbound (+Z) approaches on +X
			# South arm (Z = +16.2): Northbound (-Z) approaches on -X
			stop_pos.x = 5.5 if arm_dir.z < 0.0 else -5.5
		else:
			# West arm (X = -16.2): Eastbound (+X) approaches on -Z
			# East arm (X = +16.2): Westbound (-X) approaches on +Z
			stop_pos.z = -5.5 if arm_dir.x < 0.0 else 5.5
		_add_marking(markings_root, stop_pos, stop_size, white_paint)

	# Yellow Junction Box Grid at Silk Board Center
	for r: float in [-9.2, 9.2]:
		_add_marking(markings_root, Vector3(0.0, 0.012, r), Vector3(18.4, 0.02, 0.25), yellow_paint)
		_add_marking(markings_root, Vector3(r, 0.012, 0.0), Vector3(0.25, 0.02, 18.4), yellow_paint)

	# Dashed White Lane Dividers along NS and EW avenues
	for d in range(18, 106, 7):
		if absi(d - int(SIDE_ROAD_OFFSET)) < 8:
			continue
		for sign_v: float in [-1.0, 1.0]:
			for lane_x: float in [-5.6, 5.6]:
				_add_marking(markings_root, Vector3(lane_x, 0.012, sign_v * float(d)), Vector3(0.18, 0.02, 3.0), white_paint)
			for lane_z: float in [-5.6, 5.6]:
				_add_marking(markings_root, Vector3(sign_v * float(d), 0.012, lane_z), Vector3(3.0, 0.02, 0.18), white_paint)

	# Central Raised Medians (yellow-black kerbs) on all 4 arms
	var kerb_mat := asset_loader.get_kerb_material()
	var median_segments := [
		[Vector3(0.0, 0.14, -39.0), Vector3(1.1, 0.28, 44.0)],
		[Vector3(0.0, 0.14, -91.0), Vector3(1.1, 0.28, 32.0)],
		[Vector3(0.0, 0.14, 39.0), Vector3(1.1, 0.28, 44.0)],
		[Vector3(0.0, 0.14, 91.0), Vector3(1.1, 0.28, 32.0)],
		[Vector3(-39.0, 0.14, 0.0), Vector3(44.0, 0.28, 1.1)],
		[Vector3(-91.0, 0.14, 0.0), Vector3(32.0, 0.28, 1.1)],
		[Vector3(39.0, 0.14, 0.0), Vector3(44.0, 0.28, 1.1)],
		[Vector3(91.0, 0.14, 0.0), Vector3(32.0, 0.28, 1.1)],
	]
	for seg: Array in median_segments:
		_add_static_box(markings_root, "Median", seg[0], seg[1], kerb_mat, true)

	# Outer district side-road centre lines
	for sx: float in [-SIDE_ROAD_OFFSET, SIDE_ROAD_OFFSET]:
		for d in range(-102, 103, 8):
			if absf(float(d)) < MAIN_ROAD_HALF + 2.0 or absf(absf(float(d)) - SIDE_ROAD_OFFSET) < 8.0:
				continue
			_add_marking(markings_root, Vector3(sx, 0.012, float(d)), Vector3(0.16, 0.02, 3.2), yellow_paint)
	for sz: float in [-SIDE_ROAD_OFFSET, SIDE_ROAD_OFFSET]:
		for d in range(-102, 103, 8):
			if absf(float(d)) < MAIN_ROAD_HALF + 2.0 or absf(absf(float(d)) - SIDE_ROAD_OFFSET) < 8.0:
				continue
			_add_marking(markings_root, Vector3(float(d), 0.012, sz), Vector3(3.2, 0.02, 0.16), yellow_paint)


func _add_marking(parent: Node3D, pos: Vector3, size: Vector3, mat: Material) -> void:
	var mi := MeshInstance3D.new()
	var b := BoxMesh.new()
	b.size = size
	mi.mesh = b
	mi.material_override = mat
	mi.position = pos
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)


func _flat_paint_mat(color: Color, roughness: float) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.roughness = roughness
	return mat


# ------------------------------------------------------------------------------
# RAISED FOOTPATHS & KERBS
# ------------------------------------------------------------------------------

func _build_footpaths_and_kerbs() -> void:
	var fp_root := Node3D.new()
	fp_root.name = "Footpaths"
	add_child(fp_root)

	var fp_mat := asset_loader.get_footpath_material()
	var kerb_mat := asset_loader.get_kerb_material()

	# Inner block boundaries: [11..62] in X and Z (51m x 51m blocks)
	# Outer block boundaries: [74..110] in X and Z (36m x 36m blocks)
	var bands := [
		[MAIN_ROAD_HALF, SIDE_ROAD_OFFSET - SIDE_ROAD_HALF], # 11 .. 62
		[SIDE_ROAD_OFFSET + SIDE_ROAD_HALF, DISTRICT_HALF],   # 74 .. 110
	]

	for bx: Array in bands:
		for bz: Array in bands:
			var x_min: float = bx[0]
			var x_max: float = bx[1]
			var z_min: float = bz[0]
			var z_max: float = bz[1]
			var w: float = x_max - x_min
			var d: float = z_max - z_min
			var cx: float = (x_min + x_max) * 0.5
			var cz: float = (z_min + z_max) * 0.5
			for sx: float in [-1.0, 1.0]:
				for sz: float in [-1.0, 1.0]:
					var center: Vector3 = Vector3(sx * cx, FOOTPATH_HEIGHT * 0.5, sz * cz)
					_add_static_box(fp_root, "FootpathSlab", center, Vector3(w, FOOTPATH_HEIGHT, d), fp_mat, true)
					# Yellow-black kerb trim along the main avenue edges of inner blocks
					if is_equal_approx(x_min, MAIN_ROAD_HALF):
						var kerb_x: float = sx * (x_min + 0.16)
						_add_static_box(fp_root, "KerbNS", Vector3(kerb_x, FOOTPATH_HEIGHT * 0.52, sz * cz), Vector3(0.32, FOOTPATH_HEIGHT + 0.02, d), kerb_mat, false)
						var kerb_z: float = sz * (z_min + 0.16)
						_add_static_box(fp_root, "KerbEW", Vector3(sx * cx, FOOTPATH_HEIGHT * 0.52, kerb_z), Vector3(w, FOOTPATH_HEIGHT + 0.02, 0.32), kerb_mat, false)


func _add_static_box(parent: Node3D, node_name: String, pos: Vector3, size: Vector3, mat: Material, with_collider: bool) -> Node3D:
	var host: Node3D
	if with_collider:
		var sb := StaticBody3D.new()
		sb.name = node_name
		sb.position = pos
		var col := CollisionShape3D.new()
		var shape := BoxShape3D.new()
		shape.size = size
		col.shape = shape
		sb.add_child(col)
		host = sb
	else:
		host = Node3D.new()
		host.name = node_name
		host.position = pos

	var mi := MeshInstance3D.new()
	var b := BoxMesh.new()
	b.size = size
	mi.mesh = b
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	host.add_child(mi)
	parent.add_child(host)
	return host


# ------------------------------------------------------------------------------
# SILK BOARD FLYOVER
# ------------------------------------------------------------------------------

func _build_flyover() -> void:
	var fly_root := Node3D.new()
	fly_root.name = "SilkBoardFlyover"
	add_child(fly_root)

	var concrete_mat := StandardMaterial3D.new()
	concrete_mat.albedo_color = Color(0.46, 0.47, 0.49)
	concrete_mat.roughness = 0.78

	var dark_concrete := StandardMaterial3D.new()
	dark_concrete.albedo_color = Color(0.30, 0.31, 0.34)
	dark_concrete.roughness = 0.82

	var lamp_glow := StandardMaterial3D.new()
	lamp_glow.albedo_color = Color(1.0, 0.9, 0.7)
	lamp_glow.emission_enabled = true
	lamp_glow.emission = Color(1.0, 0.85, 0.58)
	lamp_glow.emission_energy_multiplier = 3.2

	# Elevated Concrete Deck along X = 0 (clearance 6.8m underneath so buses pass cleanly)
	_add_static_box(fly_root, "FlyoverDeck", Vector3(0.0, 7.15, 0.0), Vector3(9.6, 0.72, 214.0), concrete_mat, true)
	# Side Parapet Crash Barriers
	_add_static_box(fly_root, "ParapetL", Vector3(-4.55, 7.88, 0.0), Vector3(0.45, 0.85, 214.0), dark_concrete, false)
	_add_static_box(fly_root, "ParapetR", Vector3(4.55, 7.88, 0.0), Vector3(0.45, 0.85, 214.0), dark_concrete, false)
	# Top road surface strip
	_add_static_box(fly_root, "FlyoverTopRoad", Vector3(0.0, 7.53, 0.0), Vector3(8.5, 0.04, 214.0), asset_loader.get_wet_asphalt_material(), false)

	# Concrete Piers sitting cleanly inside the central median (X = 0)
	for pz: float in [-86.0, -54.0, -25.0, 25.0, 54.0, 86.0]:
		var pier := StaticBody3D.new()
		pier.name = "FlyoverPier_%d" % int(pz)
		pier.position = Vector3(0.0, 3.4, pz)

		var col := CollisionShape3D.new()
		var cyl_shape := CylinderShape3D.new()
		cyl_shape.radius = 0.65
		cyl_shape.height = 6.8
		col.shape = cyl_shape
		pier.add_child(col)

		var shaft := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 0.68
		cyl.bottom_radius = 0.76
		cyl.height = 6.8
		cyl.radial_segments = 20
		shaft.mesh = cyl
		shaft.material_override = concrete_mat
		shaft.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		pier.add_child(shaft)

		# Hammerhead Pier Cap
		var cap := MeshInstance3D.new()
		var cap_box := BoxMesh.new()
		cap_box.size = Vector3(7.4, 0.65, 1.55)
		cap.mesh = cap_box
		cap.position = Vector3(0.0, 3.1, 0.0)
		cap.material_override = dark_concrete
		cap.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		pier.add_child(cap)

		fly_root.add_child(pier)

	# Flyover deck overhead streetlamps
	var steel_mat := StandardMaterial3D.new()
	steel_mat.albedo_color = Color(0.24, 0.26, 0.29)
	steel_mat.metallic = 0.75
	steel_mat.roughness = 0.35

	for lz in range(-90, 91, 30):
		var pole := MeshInstance3D.new()
		var pcyl := CylinderMesh.new()
		pcyl.top_radius = 0.07
		pcyl.bottom_radius = 0.10
		pcyl.height = 4.2
		pole.mesh = pcyl
		pole.position = Vector3(0.0, 9.6, float(lz))
		pole.material_override = steel_mat
		fly_root.add_child(pole)

		var arm := MeshInstance3D.new()
		var abox := BoxMesh.new()
		abox.size = Vector3(3.4, 0.09, 0.12)
		arm.mesh = abox
		arm.position = Vector3(0.0, 11.65, float(lz))
		arm.material_override = steel_mat
		fly_root.add_child(arm)

		for sx: float in [-1.55, 1.55]:
			var bulb := MeshInstance3D.new()
			var bmesh := BoxMesh.new()
			bmesh.size = Vector3(0.55, 0.08, 0.24)
			bulb.mesh = bmesh
			bulb.position = Vector3(sx, 11.58, float(lz))
			bulb.material_override = lamp_glow
			fly_root.add_child(bulb)


# ------------------------------------------------------------------------------
# OVERHEAD KANNADA/ENGLISH HIGHWAY GANTRY SIGNBOARDS
# ------------------------------------------------------------------------------

func _build_gantries_and_signs() -> void:
	var root := Node3D.new()
	root.name = "OverheadSignboards"
	add_child(root)

	var steel_mat := StandardMaterial3D.new()
	steel_mat.albedo_color = Color(0.22, 0.25, 0.28)
	steel_mat.metallic = 0.80
	steel_mat.roughness = 0.35

	# East & West gantries span full EW road cleanly; North & South boards flank beside flyover
	_create_gantry_sign(root, Vector3(21.5, 0.0, 0.0), 90.0, "INDIRANAGAR ->", "ಇಂದಿರಾನಗರ  |  DOMLUR 4 KM", steel_mat, true)
	_create_gantry_sign(root, Vector3(-21.5, 0.0, 0.0), -90.0, "HSR LAYOUT", "ಎಚ್.ಎಸ್.ಆರ್ ಲೇಔಟ್  |  ORR", steel_mat, true)
	_create_gantry_sign(root, Vector3(0.0, 0.0, -21.5), 0.0, "SILK BOARD JN", "ಸಿಲ್ಕ್ ಬೋರ್ಡ್ ಜಂಕ್ಷನ್", steel_mat, false)
	_create_gantry_sign(root, Vector3(0.0, 0.0, 21.5), 180.0, "ELECTRONIC CITY", "ಎಲೆಕ್ಟ್ರಾನಿಕ್ ಸಿಟಿ  |  HOSUR RD", steel_mat, false)


func _create_gantry_sign(parent: Node3D, pos: Vector3, rot_y: float, title: String, subtitle: String, steel_mat: Material, full_span: bool) -> void:
	var g := Node3D.new()
	g.name = "Gantry_" + title.replace(" ", "_")
	g.position = pos
	g.rotation_degrees.y = rot_y
	parent.add_child(g)

	if full_span:
		for sx: float in [-11.4, 11.4]:
			_add_static_box(g, "Pillar", Vector3(sx, 3.0, 0.0), Vector3(0.28, 6.0, 0.28), steel_mat, true)
		_add_static_box(g, "CrossBeam", Vector3(0.0, 5.85, 0.0), Vector3(23.2, 0.32, 0.32), steel_mat, false)
		_attach_sign_board(g, Vector3(0.0, 5.15, 0.0), title, subtitle)
	else:
		# Cantilevered onto the left/right lanes at Y = 5.1m (below 6.8m flyover deck)
		_add_static_box(g, "PillarL", Vector3(-11.4, 3.0, 0.0), Vector3(0.28, 6.0, 0.28), steel_mat, true)
		_add_static_box(g, "CantileverL", Vector3(-8.2, 5.75, 0.0), Vector3(6.6, 0.28, 0.28), steel_mat, false)
		_attach_sign_board(g, Vector3(-7.6, 5.05, 0.0), title, subtitle)


func _attach_sign_board(parent: Node3D, local_pos: Vector3, title: String, subtitle: String) -> void:
	var board_tex := asset_loader.create_sign_texture(title, subtitle)
	var board_mat := StandardMaterial3D.new()
	board_mat.albedo_texture = board_tex
	board_mat.roughness = 0.28
	board_mat.metallic = 0.15
	board_mat.emission_enabled = true
	board_mat.emission = Color(0.04, 0.24, 0.12)
	board_mat.emission_energy_multiplier = 0.45

	var board := MeshInstance3D.new()
	var bmesh := BoxMesh.new()
	bmesh.size = Vector3(5.8, 1.85, 0.14)
	board.mesh = bmesh
	board.position = local_pos
	board.material_override = board_mat
	board.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	parent.add_child(board)

	# Dual-sided crisp Kannada + English Label3D typography
	for face: float in [1.0, -1.0]:
		var lbl := Label3D.new()
		lbl.text = "%s\n%s" % [title, subtitle]
		lbl.font = _sign_font
		lbl.font_size = 56
		lbl.pixel_size = 0.0068
		lbl.outline_size = 6
		lbl.outline_modulate = Color(0.02, 0.18, 0.08)
		lbl.modulate = Color(0.98, 0.99, 0.97)
		lbl.position = local_pos + Vector3(0.0, 0.02, face * 0.085)
		if face < 0.0:
			lbl.rotation_degrees.y = 180.0
		parent.add_child(lbl)


# ------------------------------------------------------------------------------
# 4-WAY TRAFFIC SIGNALS & PEDESTRIAN WALK LIGHTS
# ------------------------------------------------------------------------------

func _build_traffic_signals() -> void:
	var sig_root := Node3D.new()
	sig_root.name = "TrafficSignals"
	add_child(sig_root)

	var pole_mat := StandardMaterial3D.new()
	pole_mat.albedo_color = Color(0.18, 0.20, 0.22)
	pole_mat.metallic = 0.72
	pole_mat.roughness = 0.35

	var housing_mat := StandardMaterial3D.new()
	housing_mat.albedo_color = Color(0.08, 0.08, 0.09)
	housing_mat.roughness = 0.45

	# 4 corner signal posts controlling NS and EW approaches
	var corners := [
		{"pos": Vector3(-11.8, 0.0, 11.8), "rot_y": 0.0, "axis": "NS"},
		{"pos": Vector3(11.8, 0.0, -11.8), "rot_y": 180.0, "axis": "NS"},
		{"pos": Vector3(-11.8, 0.0, -11.8), "rot_y": -90.0, "axis": "EW"},
		{"pos": Vector3(11.8, 0.0, 11.8), "rot_y": 90.0, "axis": "EW"},
	]

	for c: Dictionary in corners:
		var post := Node3D.new()
		post.position = c["pos"]
		post.rotation_degrees.y = c["rot_y"]
		sig_root.add_child(post)

		_add_static_box(post, "Pole", Vector3(0.0, 2.75, 0.0), Vector3(0.22, 5.5, 0.22), pole_mat, true)
		_add_static_box(post, "Arm", Vector3(1.8, 5.15, 0.0), Vector3(3.8, 0.16, 0.16), pole_mat, false)
		_add_static_box(post, "HeadHousing", Vector3(3.1, 4.75, 0.0), Vector3(0.54, 1.38, 0.42), housing_mat, false)

		var is_ns: bool = (c["axis"] == "NS")
		var r_mat := _make_signal_lens_mat(Color(0.35, 0.04, 0.04))
		var a_mat := _make_signal_lens_mat(Color(0.35, 0.25, 0.02))
		var g_mat := _make_signal_lens_mat(Color(0.04, 0.35, 0.12))

		_add_lens(post, Vector3(3.1, 5.15, 0.22), r_mat)
		_add_lens(post, Vector3(3.1, 4.75, 0.22), a_mat)
		_add_lens(post, Vector3(3.1, 4.35, 0.22), g_mat)
		# Back-facing repeaters too
		_add_lens(post, Vector3(3.1, 5.15, -0.22), r_mat)
		_add_lens(post, Vector3(3.1, 4.75, -0.22), a_mat)
		_add_lens(post, Vector3(3.1, 4.35, -0.22), g_mat)

		if is_ns:
			_ns_red_mats.append(r_mat)
			_ns_amber_mats.append(a_mat)
			_ns_green_mats.append(g_mat)
		else:
			_ew_red_mats.append(r_mat)
			_ew_amber_mats.append(a_mat)
			_ew_green_mats.append(g_mat)

		# Pedestrian Walk Light on Pole at Y = 2.4m
		_add_static_box(post, "PedHousing", Vector3(0.0, 2.45, 0.22), Vector3(0.36, 0.48, 0.22), housing_mat, false)
		var ped_mat := _make_signal_lens_mat(Color(0.1, 0.8, 0.3))
		_add_lens(post, Vector3(0.0, 2.45, 0.34), ped_mat, 0.11)
		if is_ns:
			_ped_ns_mats.append(ped_mat)
		else:
			_ped_ew_mats.append(ped_mat)


func _make_signal_lens_mat(base: Color) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = base
	mat.roughness = 0.2
	mat.emission_enabled = true
	mat.emission = base
	mat.emission_energy_multiplier = 0.1
	return mat


func _add_lens(parent: Node3D, pos: Vector3, mat: Material, radius: float = 0.13) -> void:
	var mi := MeshInstance3D.new()
	var s := SphereMesh.new()
	s.radius = radius
	s.height = radius * 2.0
	mi.mesh = s
	mi.material_override = mat
	mi.position = pos
	parent.add_child(mi)


func _update_signal_visuals() -> void:
	var ns := get_signal_state("NS")
	var ew := get_signal_state("EW")
	_apply_lens_group(_ns_red_mats, ns == "RED", Color(1.0, 0.12, 0.10))
	_apply_lens_group(_ns_amber_mats, ns == "AMBER", Color(1.0, 0.72, 0.08))
	_apply_lens_group(_ns_green_mats, ns == "GREEN", Color(0.12, 1.0, 0.38))

	_apply_lens_group(_ew_red_mats, ew == "RED", Color(1.0, 0.12, 0.10))
	_apply_lens_group(_ew_amber_mats, ew == "AMBER", Color(1.0, 0.72, 0.08))
	_apply_lens_group(_ew_green_mats, ew == "GREEN", Color(0.12, 1.0, 0.38))

	var ped_ns_green := is_pedestrian_crossing_green("NS")
	var ped_ew_green := is_pedestrian_crossing_green("EW")
	for mat in _ped_ns_mats:
		mat.albedo_color = Color(0.15, 0.95, 0.4) if ped_ns_green else Color(0.95, 0.18, 0.12)
		mat.emission = mat.albedo_color
		mat.emission_energy_multiplier = 3.2
	for mat in _ped_ew_mats:
		mat.albedo_color = Color(0.15, 0.95, 0.4) if ped_ew_green else Color(0.95, 0.18, 0.12)
		mat.emission = mat.albedo_color
		mat.emission_energy_multiplier = 3.2


func _apply_lens_group(mats: Array[StandardMaterial3D], lit: bool, col: Color) -> void:
	for mat in mats:
		mat.albedo_color = col if lit else col * 0.18
		mat.emission = col
		mat.emission_energy_multiplier = 4.2 if lit else 0.08


# ------------------------------------------------------------------------------
# STREETLAMPS (WARM POOLS ON WET ASPHALT)
# ------------------------------------------------------------------------------

func _build_streetlamps() -> void:
	var lamps_root := Node3D.new()
	lamps_root.name = "Streetlamps"
	add_child(lamps_root)

	var pole_mat := StandardMaterial3D.new()
	pole_mat.albedo_color = Color(0.19, 0.21, 0.24)
	pole_mat.metallic = 0.75
	pole_mat.roughness = 0.35

	var bulb_mat := StandardMaterial3D.new()
	bulb_mat.albedo_color = Color(1.0, 0.92, 0.75)
	bulb_mat.emission_enabled = true
	bulb_mat.emission = Color(1.0, 0.84, 0.56)
	bulb_mat.emission_energy_multiplier = 3.6

	var positions := [
		Vector3(-12.2, 0.14, -34.0), Vector3(12.2, 0.14, -34.0),
		Vector3(-12.2, 0.14, 34.0), Vector3(12.2, 0.14, 34.0),
		Vector3(-34.0, 0.14, -12.2), Vector3(-34.0, 0.14, 12.2),
		Vector3(34.0, 0.14, -12.2), Vector3(34.0, 0.14, 12.2),
		Vector3(-12.2, 0.14, -84.0), Vector3(12.2, 0.14, 84.0),
		Vector3(-84.0, 0.14, -12.2), Vector3(84.0, 0.14, 12.2),
	]

	for i in range(positions.size()):
		var p: Vector3 = positions[i]
		var lamp := Node3D.new()
		lamp.position = p
		lamps_root.add_child(lamp)

		var pole := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 0.06
		cyl.bottom_radius = 0.10
		cyl.height = 5.6
		pole.mesh = cyl
		pole.position = Vector3(0.0, 2.8, 0.0)
		pole.material_override = pole_mat
		lamp.add_child(pole)

		# Point arm inward toward road
		var inward := Vector3(-signf(p.x) if absf(p.x) < 20.0 else 0.0, 0.0, -signf(p.z) if absf(p.z) < 20.0 else 0.0)
		if inward == Vector3.ZERO:
			inward = Vector3(-signf(p.x), 0.0, 0.0)
		var arm := MeshInstance3D.new()
		var ab := BoxMesh.new()
		ab.size = Vector3(1.5, 0.08, 0.10) if absf(inward.x) > 0.5 else Vector3(0.10, 0.08, 1.5)
		arm.mesh = ab
		arm.position = Vector3(0.0, 5.55, 0.0) + inward * 0.72
		arm.material_override = pole_mat
		lamp.add_child(arm)

		var bulb := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(0.42, 0.09, 0.24)
		bulb.mesh = bm
		bulb.position = Vector3(0.0, 5.48, 0.0) + inward * 1.35
		bulb.material_override = bulb_mat
		lamp.add_child(bulb)

		var light := OmniLight3D.new()
		light.position = Vector3(0.0, 5.15, 0.0) + inward * 1.35
		light.light_color = Color(1.0, 0.85, 0.62)
		light.light_energy = 2.4
		light.omni_range = 17.5
		light.shadow_enabled = false
		lamp.add_child(light)


# ------------------------------------------------------------------------------
# INTERACTIVE LANDMARKS: DARSHINI CHAI STALL, BMTC BUS STOP, SIGNAL CONTROL BOX
# ------------------------------------------------------------------------------

func _build_interactive_landmarks() -> void:
	_build_chai_stall()
	_build_bmtc_bus_stop()
	_build_signal_control_box()


func _build_chai_stall() -> void:
	# Darshini Chai & Filter Coffee Stall at Vector3(-19.0, 0.0, -18.5)
	var stall := StaticBody3D.new()
	stall.name = "DarshiniChaiStall"
	stall.position = CHAI_STALL_POS
	stall.add_to_group("interactable_chai")
	stall.set_meta("interact_type", "chai")
	add_child(stall)

	var col := CollisionShape3D.new()
	var bshape := BoxShape3D.new()
	bshape.size = Vector3(3.4, 2.5, 2.2)
	col.shape = bshape
	col.position = Vector3(0.0, 1.25, 0.0)
	stall.add_child(col)

	var wood_mat := _flat_paint_mat(Color(0.32, 0.20, 0.11), 0.65)
	var steel_mat := StandardMaterial3D.new()
	steel_mat.albedo_color = Color(0.80, 0.82, 0.85)
	steel_mat.metallic = 0.85
	steel_mat.roughness = 0.22
	var brass_mat := StandardMaterial3D.new()
	brass_mat.albedo_color = Color(0.88, 0.68, 0.22)
	brass_mat.metallic = 0.88
	brass_mat.roughness = 0.25
	var awning_mat := _flat_paint_mat(Color(0.84, 0.24, 0.10), 0.55)
	var glow_sign_mat := StandardMaterial3D.new()
	glow_sign_mat.albedo_color = Color(1.0, 0.85, 0.35)
	glow_sign_mat.emission_enabled = true
	glow_sign_mat.emission = Color(1.0, 0.72, 0.2)
	glow_sign_mat.emission_energy_multiplier = 1.6

	# Counter Base, Stainless Top, Back Wall & Slanted Awning
	_add_static_box(stall, "CounterBase", Vector3(0.0, 0.55, 0.0), Vector3(3.2, 0.92, 1.9), wood_mat, false)
	_add_static_box(stall, "CounterTop", Vector3(0.0, 1.04, 0.0), Vector3(3.3, 0.08, 2.0), steel_mat, false)
	_add_static_box(stall, "BackPanel", Vector3(0.0, 1.68, -0.82), Vector3(3.2, 1.35, 0.14), wood_mat, false)
	for px: float in [-1.5, 1.5]:
		_add_static_box(stall, "Post", Vector3(px, 1.75, 0.85), Vector3(0.10, 1.5, 0.10), steel_mat, false)

	var roof := MeshInstance3D.new()
	var rbox := BoxMesh.new()
	rbox.size = Vector3(3.6, 0.12, 2.5)
	roof.mesh = rbox
	roof.position = Vector3(0.0, 2.52, 0.12)
	roof.rotation_degrees.x = 12.0
	roof.material_override = awning_mat
	stall.add_child(roof)

	# Brass Chai Samovar / Filter Coffee Boiler + Glass Cups
	var samovar := MeshInstance3D.new()
	var scyl := CylinderMesh.new()
	scyl.top_radius = 0.22
	scyl.bottom_radius = 0.26
	scyl.height = 0.56
	samovar.mesh = scyl
	samovar.position = Vector3(-0.75, 1.36, 0.18)
	samovar.material_override = brass_mat
	stall.add_child(samovar)

	for cx: float in [0.25, 0.48, 0.72]:
		var cup := MeshInstance3D.new()
		var cc := CylinderMesh.new()
		cc.top_radius = 0.045
		cc.bottom_radius = 0.032
		cc.height = 0.11
		cup.mesh = cc
		cup.position = Vector3(cx, 1.14, 0.45)
		cup.material_override = steel_mat
		stall.add_child(cup)

	# Warm hanging lantern + Darshini Signboard
	_add_static_box(stall, "SignHeader", Vector3(0.0, 2.38, -0.74), Vector3(2.9, 0.44, 0.10), glow_sign_mat, false)
	var sign_lbl := Label3D.new()
	sign_lbl.text = "NAMMA DARSHINI CHAI"
	sign_lbl.font = _sign_font
	sign_lbl.font_size = 38
	sign_lbl.pixel_size = 0.0055
	sign_lbl.modulate = Color(0.15, 0.06, 0.02)
	sign_lbl.position = Vector3(0.0, 2.38, -0.66)
	stall.add_child(sign_lbl)

	var warm_light := OmniLight3D.new()
	warm_light.position = Vector3(0.0, 2.15, 0.45)
	warm_light.light_color = Color(1.0, 0.78, 0.42)
	warm_light.light_energy = 2.6
	warm_light.omni_range = 9.0
	stall.add_child(warm_light)

	# Interaction Area3D
	var area := Area3D.new()
	area.name = "ChaiInteractArea"
	area.add_to_group("interactable_chai")
	area.set_meta("interact_type", "chai")
	var acol := CollisionShape3D.new()
	var asphere := SphereShape3D.new()
	asphere.radius = 3.2
	acol.shape = asphere
	acol.position = Vector3(0.0, 1.0, 0.6)
	area.add_child(acol)
	stall.add_child(area)


func _build_bmtc_bus_stop() -> void:
	# BMTC Bus Shelter at Vector3(18.0, 0.0, -17.5)
	var stop := StaticBody3D.new()
	stop.name = "BMTCBusStop"
	stop.position = BUS_STOP_POS
	stop.add_to_group("bus_stop")
	add_child(stop)

	var bmtc_blue := _flat_paint_mat(Color(0.08, 0.36, 0.74), 0.35)
	var steel_mat := StandardMaterial3D.new()
	steel_mat.albedo_color = Color(0.76, 0.79, 0.82)
	steel_mat.metallic = 0.8
	steel_mat.roughness = 0.25
	var glass_mat := StandardMaterial3D.new()
	glass_mat.albedo_color = Color(0.55, 0.75, 0.90, 0.35)
	glass_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glass_mat.roughness = 0.08

	var col := CollisionShape3D.new()
	var bshape := BoxShape3D.new()
	bshape.size = Vector3(4.8, 2.6, 1.8)
	col.shape = bshape
	col.position = Vector3(0.0, 1.3, 0.0)
	stop.add_child(col)

	_add_static_box(stop, "ShelterBackGlass", Vector3(0.0, 1.35, -0.72), Vector3(4.6, 2.2, 0.06), glass_mat, false)
	_add_static_box(stop, "ShelterRoof", Vector3(0.0, 2.65, 0.10), Vector3(5.0, 0.14, 2.1), bmtc_blue, false)
	for px: float in [-2.2, 0.0, 2.2]:
		_add_static_box(stop, "ShelterPost", Vector3(px, 1.35, -0.75), Vector3(0.12, 2.5, 0.12), steel_mat, false)
	_add_static_box(stop, "Bench", Vector3(0.0, 0.54, -0.20), Vector3(3.4, 0.09, 0.55), steel_mat, false)
	_add_static_box(stop, "BenchLegL", Vector3(-1.3, 0.32, -0.20), Vector3(0.10, 0.42, 0.45), steel_mat, false)
	_add_static_box(stop, "BenchLegR", Vector3(1.3, 0.32, -0.20), Vector3(0.10, 0.42, 0.45), steel_mat, false)

	var sign_lbl := Label3D.new()
	sign_lbl.text = "BMTC BUS STOP\nSILK BOARD  |  335E"
	sign_lbl.font = _sign_font
	sign_lbl.font_size = 34
	sign_lbl.pixel_size = 0.0055
	sign_lbl.modulate = Color(0.95, 0.98, 1.0)
	sign_lbl.position = Vector3(0.0, 2.30, 1.05)
	stop.add_child(sign_lbl)

	var stop_light := OmniLight3D.new()
	stop_light.position = Vector3(0.0, 2.45, 0.35)
	stop_light.light_color = Color(0.75, 0.88, 1.0)
	stop_light.light_energy = 1.8
	stop_light.omni_range = 8.0
	stop.add_child(stop_light)


func _build_signal_control_box() -> void:
	# Traffic Signal Control Box at Vector3(-13.5, 0.0, -13.5)
	var box_node := StaticBody3D.new()
	box_node.name = "TrafficSignalControlBox"
	box_node.position = SIGNAL_BOX_POS
	box_node.add_to_group("interactable_signal_box")
	box_node.set_meta("interact_type", "signal_box")
	add_child(box_node)

	var col := CollisionShape3D.new()
	var bshape := BoxShape3D.new()
	bshape.size = Vector3(0.95, 1.65, 0.72)
	col.shape = bshape
	col.position = Vector3(0.0, 0.82, 0.0)
	box_node.add_child(col)

	var cabinet_mat := StandardMaterial3D.new()
	cabinet_mat.albedo_color = Color(0.38, 0.41, 0.45)
	cabinet_mat.metallic = 0.65
	cabinet_mat.roughness = 0.35

	var stripe_mat := _flat_paint_mat(Color(0.95, 0.72, 0.08), 0.45)

	_add_static_box(box_node, "Cabinet", Vector3(0.0, 0.88, 0.0), Vector3(0.88, 1.52, 0.62), cabinet_mat, false)
	_add_static_box(box_node, "WarnBand", Vector3(0.0, 0.48, 0.0), Vector3(0.90, 0.14, 0.64), stripe_mat, false)

	_signal_box_led_mat = StandardMaterial3D.new()
	_signal_box_led_mat.albedo_color = Color(0.95, 0.68, 0.12)
	_signal_box_led_mat.emission_enabled = true
	_signal_box_led_mat.emission = Color(1.0, 0.65, 0.1)
	_signal_box_led_mat.emission_energy_multiplier = 2.0

	var beacon := MeshInstance3D.new()
	var bs := SphereMesh.new()
	bs.radius = 0.10
	bs.height = 0.20
	beacon.mesh = bs
	beacon.position = Vector3(0.0, 1.72, 0.0)
	beacon.material_override = _signal_box_led_mat
	box_node.add_child(beacon)

	var area := Area3D.new()
	area.name = "SignalBoxInteractArea"
	area.add_to_group("interactable_signal_box")
	area.set_meta("interact_type", "signal_box")
	var acol := CollisionShape3D.new()
	var asphere := SphereShape3D.new()
	asphere.radius = 3.0
	acol.shape = asphere
	acol.position = Vector3(0.0, 0.9, 0.0)
	area.add_child(acol)
	box_node.add_child(area)


# ------------------------------------------------------------------------------
# BENGALURU TREES & COMMERCIAL CITY BLOCKS
# ------------------------------------------------------------------------------

func _build_trees_and_city_blocks() -> void:
	var city_root := Node3D.new()
	city_root.name = "BengaluruCityBlocks"
	add_child(city_root)

	# Avenue trees along the inner block sidewalks (avoiding landmarks & corners)
	var tree_coords: Array[Vector3] = [
		Vector3(-13.8, FOOTPATH_HEIGHT, -30.0), Vector3(-13.8, FOOTPATH_HEIGHT, -48.0),
		Vector3(13.8, FOOTPATH_HEIGHT, -30.0), Vector3(13.8, FOOTPATH_HEIGHT, -48.0),
		Vector3(-13.8, FOOTPATH_HEIGHT, 30.0), Vector3(-13.8, FOOTPATH_HEIGHT, 48.0),
		Vector3(13.8, FOOTPATH_HEIGHT, 30.0), Vector3(13.8, FOOTPATH_HEIGHT, 48.0),
		Vector3(-30.0, FOOTPATH_HEIGHT, -13.8), Vector3(-48.0, FOOTPATH_HEIGHT, -13.8),
		Vector3(30.0, FOOTPATH_HEIGHT, -13.8), Vector3(48.0, FOOTPATH_HEIGHT, -13.8),
		Vector3(-30.0, FOOTPATH_HEIGHT, 13.8), Vector3(-48.0, FOOTPATH_HEIGHT, 13.8),
		Vector3(30.0, FOOTPATH_HEIGHT, 13.8), Vector3(48.0, FOOTPATH_HEIGHT, 13.8),
	]
	for tp: Vector3 in tree_coords:
		_add_avenue_tree(city_root, tp)

	# Modern Bengaluru commercial towers & Indiranagar storefronts (plazas near junction left open!)
	var buildings := [
		# NW Inner Block (leaves [-28..-11, -28..-11] plaza open for Darshini Chai Stall)
		{"pos": Vector3(-42.0, 0.0, -24.0), "size": Vector3(18.0, 16.0, 14.0), "col": Color(0.22, 0.25, 0.30), "glass": Color(0.18, 0.45, 0.65)},
		{"pos": Vector3(-26.0, 0.0, -44.0), "size": Vector3(16.0, 22.0, 18.0), "col": Color(0.28, 0.29, 0.32), "glass": Color(0.95, 0.78, 0.42)},
		{"pos": Vector3(-48.0, 0.0, -48.0), "size": Vector3(20.0, 28.0, 18.0), "col": Color(0.16, 0.20, 0.26), "glass": Color(0.32, 0.68, 0.92)},
		# NE Inner Block (leaves [11..28, -28..-11] plaza open for BMTC Bus Stop)
		{"pos": Vector3(42.0, 0.0, -24.0), "size": Vector3(18.0, 18.0, 14.0), "col": Color(0.26, 0.27, 0.30), "glass": Color(0.35, 0.72, 0.88)},
		{"pos": Vector3(26.0, 0.0, -44.0), "size": Vector3(16.0, 25.0, 18.0), "col": Color(0.20, 0.23, 0.28), "glass": Color(0.96, 0.80, 0.45)},
		{"pos": Vector3(48.0, 0.0, -48.0), "size": Vector3(18.0, 32.0, 18.0), "col": Color(0.14, 0.18, 0.24), "glass": Color(0.25, 0.62, 0.90)},
		# SW Inner Block (leaves [-26..-11, 11..26] open)
		{"pos": Vector3(-42.0, 0.0, 24.0), "size": Vector3(18.0, 15.0, 14.0), "col": Color(0.32, 0.28, 0.24), "glass": Color(0.95, 0.76, 0.40)},
		{"pos": Vector3(-26.0, 0.0, 44.0), "size": Vector3(16.0, 20.0, 18.0), "col": Color(0.22, 0.24, 0.28), "glass": Color(0.28, 0.60, 0.85)},
		{"pos": Vector3(-48.0, 0.0, 48.0), "size": Vector3(20.0, 26.0, 18.0), "col": Color(0.18, 0.20, 0.24), "glass": Color(0.85, 0.68, 0.38)},
		# SE Inner Block (leaves [11..26, 11..26] plaza open for Roadside Argument Pair)
		{"pos": Vector3(42.0, 0.0, 24.0), "size": Vector3(18.0, 17.0, 14.0), "col": Color(0.26, 0.24, 0.23), "glass": Color(0.98, 0.82, 0.46)},
		{"pos": Vector3(26.0, 0.0, 44.0), "size": Vector3(16.0, 24.0, 18.0), "col": Color(0.18, 0.22, 0.27), "glass": Color(0.32, 0.66, 0.90)},
		{"pos": Vector3(48.0, 0.0, 48.0), "size": Vector3(18.0, 30.0, 18.0), "col": Color(0.15, 0.19, 0.24), "glass": Color(0.28, 0.65, 0.92)},
		# Outer District Silhouette Towers (74..106)
		{"pos": Vector3(-88.0, 0.0, -34.0), "size": Vector3(20.0, 34.0, 22.0), "col": Color(0.16, 0.19, 0.24), "glass": Color(0.30, 0.64, 0.88)},
		{"pos": Vector3(88.0, 0.0, -34.0), "size": Vector3(20.0, 38.0, 22.0), "col": Color(0.15, 0.18, 0.23), "glass": Color(0.92, 0.76, 0.42)},
		{"pos": Vector3(-88.0, 0.0, 34.0), "size": Vector3(20.0, 30.0, 22.0), "col": Color(0.20, 0.21, 0.25), "glass": Color(0.35, 0.68, 0.90)},
		{"pos": Vector3(88.0, 0.0, 34.0), "size": Vector3(20.0, 36.0, 22.0), "col": Color(0.17, 0.20, 0.25), "glass": Color(0.90, 0.72, 0.40)},
		{"pos": Vector3(-34.0, 0.0, -88.0), "size": Vector3(22.0, 32.0, 20.0), "col": Color(0.18, 0.20, 0.25), "glass": Color(0.32, 0.66, 0.88)},
		{"pos": Vector3(34.0, 0.0, -88.0), "size": Vector3(22.0, 35.0, 20.0), "col": Color(0.16, 0.19, 0.24), "glass": Color(0.94, 0.78, 0.44)},
		{"pos": Vector3(-34.0, 0.0, 88.0), "size": Vector3(22.0, 28.0, 20.0), "col": Color(0.21, 0.22, 0.26), "glass": Color(0.30, 0.60, 0.85)},
		{"pos": Vector3(34.0, 0.0, 88.0), "size": Vector3(22.0, 33.0, 20.0), "col": Color(0.17, 0.21, 0.26), "glass": Color(0.90, 0.75, 0.42)},
	]

	for b: Dictionary in buildings:
		_add_commercial_building(city_root, b["pos"], b["size"], b["col"], b["glass"])


func _add_avenue_tree(parent: Node3D, pos: Vector3) -> void:
	var tree := StaticBody3D.new()
	tree.position = pos
	parent.add_child(tree)

	var col := CollisionShape3D.new()
	var cs := CylinderShape3D.new()
	cs.radius = 0.35
	cs.height = 3.2
	col.shape = cs
	col.position = Vector3(0.0, 1.6, 0.0)
	tree.add_child(col)

	var bark_mat := _flat_paint_mat(Color(0.24, 0.17, 0.11), 0.85)
	var leaf_mat := _flat_paint_mat(Color(0.11, 0.32, 0.14), 0.72)

	var trunk := MeshInstance3D.new()
	var tc := CylinderMesh.new()
	tc.top_radius = 0.18
	tc.bottom_radius = 0.28
	tc.height = 3.2
	trunk.mesh = tc
	trunk.position = Vector3(0.0, 1.6, 0.0)
	trunk.material_override = bark_mat
	trunk.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	tree.add_child(trunk)

	for offset: Vector3 in [Vector3(0.0, 3.8, 0.0), Vector3(-0.75, 3.4, 0.5), Vector3(0.75, 3.5, -0.4)]:
		var crown := MeshInstance3D.new()
		var sm := SphereMesh.new()
		sm.radius = 1.45 if offset.x == 0.0 else 1.05
		sm.height = sm.radius * 1.7
		crown.mesh = sm
		crown.position = offset
		crown.material_override = leaf_mat
		crown.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		tree.add_child(crown)


func _add_commercial_building(parent: Node3D, pos: Vector3, size: Vector3, wall_col: Color, glass_col: Color) -> void:
	var body_pos := Vector3(pos.x, FOOTPATH_HEIGHT + size.y * 0.5, pos.z)
	var wall_mat := _flat_paint_mat(wall_col, 0.68)
	var host := _add_static_box(parent, "Building", body_pos, size, wall_mat, true)

	# Glowing horizontal window bands for Bengaluru tech-city night/monsoon ambiance
	var win_mat := StandardMaterial3D.new()
	win_mat.albedo_color = glass_col * 0.45
	win_mat.roughness = 0.12
	win_mat.metallic = 0.65
	win_mat.emission_enabled = true
	win_mat.emission = glass_col
	win_mat.emission_energy_multiplier = 0.65

	var floors := int(size.y / 3.8)
	for f in range(1, floors):
		var wy := -size.y * 0.5 + float(f) * 3.6
		var band := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(size.x + 0.14, 1.35, size.z + 0.14)
		band.mesh = bm
		band.position = Vector3(0.0, wy, 0.0)
		band.material_override = win_mat
		host.add_child(band)
