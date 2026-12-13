class_name AssetLoader
extends Node

## Loads external .glb/.gltf models and PBR textures from res://assets/,
## falling back seamlessly to smooth-shaded procedural PBR rigs and vehicles.

const MODELS_DIR := "res://assets/models/"
const TEXTURES_DIR := "res://assets/textures/"

const MODEL_FILES := {
	"cop": "cop",
	"civilian_player": "civilian_player",
	"npc_driver": "npc_driver",
	"npc_pedestrian": "npc_pedestrian",
	"auto_rickshaw": "auto_rickshaw",
	"scooter": "scooter",
	"sedan": "sedan",
	"bmtc_bus": "bmtc_bus",
	"ambulance": "ambulance",
}

var _cached_asphalt_mat: StandardMaterial3D
var _cached_footpath_mat: StandardMaterial3D
var _cached_kerb_mat: StandardMaterial3D
var _cached_glass_mat: StandardMaterial3D
var _cached_tire_mat: StandardMaterial3D
var _cached_alloy_mat: StandardMaterial3D
var _cached_chrome_mat: StandardMaterial3D


func _ready() -> void:
	_init_shared_materials()


func _init_shared_materials() -> void:
	if _cached_glass_mat != null:
		return
	_cached_glass_mat = StandardMaterial3D.new()
	_cached_glass_mat.albedo_color = Color(0.03, 0.05, 0.08, 0.92)
	_cached_glass_mat.roughness = 0.05
	_cached_glass_mat.metallic = 0.35
	_cached_glass_mat.clearcoat_enabled = true
	_cached_glass_mat.clearcoat = 0.9

	_cached_tire_mat = StandardMaterial3D.new()
	_cached_tire_mat.albedo_color = Color(0.07, 0.07, 0.08)
	_cached_tire_mat.roughness = 0.78
	_cached_tire_mat.metallic = 0.05

	_cached_alloy_mat = StandardMaterial3D.new()
	_cached_alloy_mat.albedo_color = Color(0.76, 0.79, 0.84)
	_cached_alloy_mat.roughness = 0.22
	_cached_alloy_mat.metallic = 0.88

	_cached_chrome_mat = StandardMaterial3D.new()
	_cached_chrome_mat.albedo_color = Color(0.85, 0.88, 0.92)
	_cached_chrome_mat.roughness = 0.14
	_cached_chrome_mat.metallic = 0.94


func _resolve_model_path(model_key: String) -> String:
	var base_name: String = MODEL_FILES.get(model_key, model_key)
	for ext: String in [".glb", ".gltf"]:
		var candidate: String = MODELS_DIR + base_name + ext
		if ResourceLoader.exists(candidate) or FileAccess.file_exists(candidate):
			return candidate
	return ""


func _load_gltf_scene(res_path: String) -> Node3D:
	if res_path.is_empty():
		return null
	if ResourceLoader.exists(res_path):
		var packed := ResourceLoader.load(res_path)
		if packed is PackedScene:
			var inst: Node = (packed as PackedScene).instantiate()
			if inst is Node3D:
				_enable_shadows_recursive(inst)
				return inst as Node3D
	if FileAccess.file_exists(res_path):
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		var global_path := ProjectSettings.globalize_path(res_path)
		if doc.append_from_file(global_path, state) == OK:
			var gen: Node = doc.generate_scene(state)
			if gen is Node3D:
				_enable_shadows_recursive(gen)
				return gen as Node3D
	return null


func _load_texture_file(filename: String) -> Texture2D:
	var path := TEXTURES_DIR + filename
	if ResourceLoader.exists(path):
		var res := ResourceLoader.load(path)
		if res is Texture2D:
			return res as Texture2D
	if FileAccess.file_exists(path):
		var img := Image.load_from_file(ProjectSettings.globalize_path(path))
		if img != null and not img.is_empty():
			return ImageTexture.create_from_image(img)
	return null


func _enable_shadows_recursive(node: Node) -> void:
	if node is MeshInstance3D:
		(node as MeshInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	for child in node.get_children():
		_enable_shadows_recursive(child)


func _make_pbr_mat(color: Color, roughness: float = 0.55, metallic: float = 0.0, clearcoat: float = 0.0) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.roughness = roughness
	mat.metallic = metallic
	if clearcoat > 0.0:
		mat.clearcoat_enabled = true
		mat.clearcoat = clearcoat
		mat.clearcoat_roughness = 0.15
	return mat


func _make_emissive_mat(albedo: Color, emission_color: Color, energy: float = 2.5) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = albedo
	mat.roughness = 0.2
	mat.emission_enabled = true
	mat.emission = emission_color
	mat.emission_energy_multiplier = energy
	return mat


func _add_mesh(parent: Node3D, mesh_name: String, mesh: Mesh, mat: Material, pos: Vector3, rot_deg: Vector3 = Vector3.ZERO) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = mesh_name
	mi.mesh = mesh
	mi.material_override = mat
	mi.position = pos
	mi.rotation_degrees = rot_deg
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	parent.add_child(mi)
	return mi


func _capsule(radius: float, height: float, rad_segs: int = 18, rings: int = 6) -> CapsuleMesh:
	var c := CapsuleMesh.new()
	c.radius = radius
	c.height = maxf(height, radius * 2.02)
	c.radial_segments = rad_segs
	c.rings = rings
	return c


func _sphere(radius: float, rad_segs: int = 20, rings: int = 10) -> SphereMesh:
	var s := SphereMesh.new()
	s.radius = radius
	s.height = radius * 2.0
	s.radial_segments = rad_segs
	s.rings = rings
	return s


func _cyl(top_r: float, bot_r: float, height: float, rad_segs: int = 20) -> CylinderMesh:
	var c := CylinderMesh.new()
	c.top_radius = top_r
	c.bottom_radius = bot_r
	c.height = height
	c.radial_segments = rad_segs
	return c


func _box(size: Vector3) -> BoxMesh:
	var b := BoxMesh.new()
	b.size = size
	return b


# ------------------------------------------------------------------------------
# CHARACTER VISUALS
# ------------------------------------------------------------------------------

func load_character_visual(model_key: String, palette: Dictionary = {}) -> Node3D:
	_init_shared_materials()
	var resolved := _resolve_model_path(model_key)
	var loaded := _load_gltf_scene(resolved)
	if loaded != null:
		loaded.name = "VisualRoot"
		loaded.set_meta("uses_skeleton", _find_skeleton(loaded) != null)
		loaded.set_meta("model_key", model_key)
		return loaded
	return _build_procedural_humanoid(model_key, palette)


func _find_skeleton(root: Node) -> Skeleton3D:
	if root is Skeleton3D:
		return root as Skeleton3D
	for child in root.get_children():
		var sk := _find_skeleton(child)
		if sk != null:
			return sk
	return null


func _build_procedural_humanoid(model_key: String, palette: Dictionary) -> Node3D:
	var root := Node3D.new()
	root.name = "VisualRoot"
	root.set_meta("uses_skeleton", false)
	root.set_meta("model_key", model_key)

	var role: String = str(palette.get("role", model_key))
	var skin_color: Color = palette.get("skin", Color(0.62, 0.43, 0.31))
	var shirt_color: Color = palette.get("shirt", _default_shirt_color(role))
	var pants_color: Color = palette.get("pants", _default_pants_color(role))
	var shoe_color: Color = palette.get("shoes", Color(0.11, 0.11, 0.13))
	var hair_color: Color = palette.get("hair", Color(0.08, 0.07, 0.07))

	var skin_mat := _make_pbr_mat(skin_color, 0.52)
	var shirt_mat := _make_pbr_mat(shirt_color, 0.68)
	var pants_mat := _make_pbr_mat(pants_color, 0.72)
	var shoe_mat := _make_pbr_mat(shoe_color, 0.35, 0.1)
	var hair_mat := _make_pbr_mat(hair_color, 0.65)
	var dark_mat := _make_pbr_mat(Color(0.08, 0.09, 0.11), 0.45)

	# Torso pivot at pelvis/waist (~0.92m)
	var torso := Node3D.new()
	torso.name = "Torso"
	torso.position = Vector3(0.0, 0.94, 0.0)
	root.add_child(torso)

	# Pelvis & Chest sculpted with tapered capsules
	_add_mesh(torso, "Pelvis", _capsule(0.145, 0.30, 20, 6), pants_mat, Vector3(0.0, 0.04, 0.0), Vector3(0.0, 0.0, 90.0))
	_add_mesh(torso, "LowerTorso", _cyl(0.165, 0.145, 0.28, 20), shirt_mat, Vector3(0.0, 0.22, 0.0))
	_add_mesh(torso, "UpperChest", _capsule(0.175, 0.42, 22, 8), shirt_mat, Vector3(0.0, 0.39, 0.0), Vector3(0.0, 0.0, 90.0))
	_add_mesh(torso, "Neck", _cyl(0.056, 0.064, 0.12, 16), skin_mat, Vector3(0.0, 0.56, 0.0))

	# Belt & metallic buckle
	var belt_mat := _make_pbr_mat(Color(0.09, 0.07, 0.06), 0.35, 0.2)
	_add_mesh(torso, "Belt", _cyl(0.162, 0.162, 0.055, 20), belt_mat, Vector3(0.0, 0.09, 0.0))
	_add_mesh(torso, "BeltBuckle", _box(Vector3(0.065, 0.045, 0.025)), _cached_alloy_mat, Vector3(0.0, 0.09, -0.16))

	# Head pivot (facing -Z forward in Godot standard)
	var head := Node3D.new()
	head.name = "Head"
	head.position = Vector3(0.0, 1.57, 0.0)
	root.add_child(head)

	var skull := _sphere(0.122, 22, 12)
	var skull_mi := _add_mesh(head, "Skull", skull, skin_mat, Vector3(0.0, 0.11, 0.0))
	skull_mi.scale = Vector3(0.92, 1.08, 0.98)

	# Hair crown + subtle nose & eyes for readable orientation
	var hair_cap := _add_mesh(head, "Hair", _sphere(0.125, 20, 10), hair_mat, Vector3(0.0, 0.145, 0.015))
	hair_cap.scale = Vector3(0.93, 0.82, 0.96)
	_add_mesh(head, "Nose", _capsule(0.016, 0.045, 10, 4), skin_mat, Vector3(0.0, 0.095, -0.115), Vector3(25.0, 0.0, 0.0))
	_add_mesh(head, "EyeL", _sphere(0.013, 10, 6), dark_mat, Vector3(-0.04, 0.125, -0.105))
	_add_mesh(head, "EyeR", _sphere(0.013, 10, 6), dark_mat, Vector3(0.04, 0.125, -0.105))

	# Arms pivoted at shoulders
	var arm_l := _build_arm("ArmL", Vector3(-0.235, 1.38, 0.0), shirt_mat, skin_mat, false)
	var arm_r := _build_arm("ArmR", Vector3(0.235, 1.38, 0.0), shirt_mat, skin_mat, true)
	root.add_child(arm_l)
	root.add_child(arm_r)

	# Legs pivoted at hips
	var leg_l := _build_leg("LegL", Vector3(-0.10, 0.90, 0.0), pants_mat, shoe_mat)
	var leg_r := _build_leg("LegR", Vector3(0.10, 0.90, 0.0), pants_mat, shoe_mat)
	root.add_child(leg_l)
	root.add_child(leg_r)

	# Persona-specific detailed props
	_attach_character_props(role, palette, torso, head, arm_r)

	return root


func _build_arm(arm_name: String, shoulder_pos: Vector3, sleeve_mat: Material, skin_mat: Material, with_phone: bool) -> Node3D:
	var arm := Node3D.new()
	arm.name = arm_name
	arm.position = shoulder_pos

	_add_mesh(arm, "ShoulderJoint", _sphere(0.062, 14, 8), sleeve_mat, Vector3.ZERO)
	_add_mesh(arm, "UpperArm", _capsule(0.052, 0.28, 14, 6), sleeve_mat, Vector3(0.0, -0.13, 0.0))
	_add_mesh(arm, "Forearm", _capsule(0.044, 0.26, 14, 6), skin_mat, Vector3(0.0, -0.36, -0.02), Vector3(8.0, 0.0, 0.0))
	_add_mesh(arm, "Hand", _sphere(0.042, 12, 8), skin_mat, Vector3(0.0, -0.50, -0.04))

	if with_phone:
		var phone := Node3D.new()
		phone.name = "PhoneProp"
		phone.position = Vector3(0.0, -0.52, -0.08)
		phone.visible = false
		var body_mat := _make_pbr_mat(Color(0.08, 0.09, 0.11), 0.2, 0.7)
		var screen_mat := _make_emissive_mat(Color(0.15, 0.45, 0.85), Color(0.35, 0.72, 1.0), 1.8)
		_add_mesh(phone, "PhoneChassis", _box(Vector3(0.075, 0.145, 0.012)), body_mat, Vector3.ZERO)
		_add_mesh(phone, "PhoneScreen", _box(Vector3(0.066, 0.128, 0.004)), screen_mat, Vector3(0.0, 0.0, -0.007))
		arm.add_child(phone)

	return arm


func _build_leg(leg_name: String, hip_pos: Vector3, pants_mat: Material, shoe_mat: Material) -> Node3D:
	var leg := Node3D.new()
	leg.name = leg_name
	leg.position = hip_pos

	_add_mesh(leg, "Thigh", _capsule(0.076, 0.42, 16, 6), pants_mat, Vector3(0.0, -0.21, 0.0))
	_add_mesh(leg, "Shin", _capsule(0.062, 0.40, 16, 6), pants_mat, Vector3(0.0, -0.58, 0.0))
	var shoe := _add_mesh(leg, "Shoe", _capsule(0.056, 0.18, 14, 6), shoe_mat, Vector3(0.0, -0.84, -0.045), Vector3(90.0, 0.0, 0.0))
	shoe.scale = Vector3(0.95, 1.0, 0.75)
	return leg


func _attach_character_props(role: String, palette: Dictionary, torso: Node3D, head: Node3D, _arm_r: Node3D) -> void:
	match role:
		"cop":
			var navy_mat := _make_pbr_mat(Color(0.08, 0.14, 0.28), 0.45)
			var gold_mat := _make_pbr_mat(Color(0.90, 0.72, 0.22), 0.22, 0.88)
			var visor_mat := _make_pbr_mat(Color(0.03, 0.03, 0.04), 0.12, 0.2, 0.8)
			var highvis_mat := _make_emissive_mat(Color(0.75, 0.92, 0.16), Color(0.65, 0.88, 0.15), 0.45)

			# Traffic Police Peak Cap
			_add_mesh(head, "CapCrown", _cyl(0.142, 0.126, 0.085, 22), navy_mat, Vector3(0.0, 0.225, 0.005))
			_add_mesh(head, "CapBand", _cyl(0.128, 0.128, 0.032, 22), _make_pbr_mat(Color(0.92, 0.92, 0.94), 0.3), Vector3(0.0, 0.185, 0.0))
			_add_mesh(head, "CapVisor", _cyl(0.12, 0.12, 0.016, 18), visor_mat, Vector3(0.0, 0.175, -0.095), Vector3(12.0, 0.0, 0.0))
			_add_mesh(head, "CapBadge", _sphere(0.022, 12, 8), gold_mat, Vector3(0.0, 0.22, -0.132))

			# Reflective Traffic Vest Straps & Epaulettes
			_add_mesh(torso, "EpauletteL", _capsule(0.024, 0.10, 10, 4), navy_mat, Vector3(-0.14, 0.51, 0.0), Vector3(0.0, 0.0, 90.0))
			_add_mesh(torso, "EpauletteR", _capsule(0.024, 0.10, 10, 4), navy_mat, Vector3(0.14, 0.51, 0.0), Vector3(0.0, 0.0, 90.0))
			_add_mesh(torso, "VestStripeFront", _box(Vector3(0.28, 0.04, 0.02)), highvis_mat, Vector3(0.0, 0.30, -0.17))
			_add_mesh(torso, "VestStripeBack", _box(Vector3(0.28, 0.04, 0.02)), highvis_mat, Vector3(0.0, 0.30, 0.17))
			_add_mesh(torso, "PoliceBadge", _cyl(0.026, 0.026, 0.012, 12), gold_mat, Vector3(-0.08, 0.41, -0.175), Vector3(90.0, 0.0, 0.0))

		"civilian_player":
			var pack_mat := _make_pbr_mat(Color(0.16, 0.20, 0.26), 0.65)
			var lanyard_mat := _make_pbr_mat(Color(0.12, 0.52, 0.88), 0.4)
			var card_mat := _make_pbr_mat(Color(0.95, 0.96, 0.98), 0.25)

			# Sleek Urban Backpack
			var pack := _add_mesh(torso, "Backpack", _capsule(0.135, 0.36, 18, 8), pack_mat, Vector3(0.0, 0.33, 0.18))
			pack.scale = Vector3(1.05, 1.0, 0.65)
			# Tech-city ID Lanyard
			_add_mesh(torso, "Lanyard", _cyl(0.095, 0.105, 0.22, 16), lanyard_mat, Vector3(0.0, 0.42, -0.05))
			_add_mesh(torso, "IDCard", _box(Vector3(0.055, 0.082, 0.01)), card_mat, Vector3(0.0, 0.27, -0.175))

		"delivery":
			var box_mat := _make_pbr_mat(Color(0.88, 0.26, 0.12), 0.42, 0.05)
			var strap_mat := _make_pbr_mat(Color(0.12, 0.12, 0.14), 0.6)
			# Delivery Insulated Bag
			_add_mesh(torso, "DeliveryBag", _box(Vector3(0.36, 0.40, 0.28)), box_mat, Vector3(0.0, 0.34, 0.24))
			_add_mesh(torso, "BagStripe", _box(Vector3(0.37, 0.05, 0.29)), _make_emissive_mat(Color(1.0, 0.85, 0.2), Color(1.0, 0.85, 0.2), 0.6), Vector3(0.0, 0.42, 0.24))
			_add_mesh(torso, "BagStrapL", _box(Vector3(0.04, 0.34, 0.04)), strap_mat, Vector3(-0.11, 0.34, -0.14))
			_add_mesh(torso, "BagStrapR", _box(Vector3(0.04, 0.34, 0.04)), strap_mat, Vector3(0.11, 0.34, -0.14))
			if palette.get("helmet", false):
				_attach_helmet(head, Color(0.85, 0.22, 0.15))

		"doctor", "ambulance_driver":
			var coat_mat := _make_pbr_mat(Color(0.94, 0.96, 0.98), 0.55)
			var tube_mat := _make_pbr_mat(Color(0.12, 0.14, 0.16), 0.4)
			_add_mesh(torso, "LabCoat", _cyl(0.176, 0.185, 0.46, 20), coat_mat, Vector3(0.0, 0.26, 0.0))
			_add_mesh(torso, "Stethoscope", _capsule(0.014, 0.28, 10, 4), tube_mat, Vector3(0.0, 0.48, -0.08), Vector3(0.0, 0.0, 90.0))
			_add_mesh(torso, "StethBell", _cyl(0.025, 0.025, 0.015, 12), _cached_alloy_mat, Vector3(0.08, 0.34, -0.18), Vector3(90.0, 0.0, 0.0))

		_:
			# Casual commuter shoulder bag or helmet option
			if palette.get("helmet", false):
				_attach_helmet(head, Color(0.18, 0.20, 0.24))
			elif palette.get("has_bag", false):
				var sling_mat := _make_pbr_mat(Color(0.28, 0.22, 0.16), 0.65)
				_add_mesh(torso, "SlingBag", _capsule(0.08, 0.16, 12, 6), sling_mat, Vector3(0.17, 0.06, 0.06))


func _attach_helmet(head: Node3D, color: Color) -> void:
	var shell_mat := _make_pbr_mat(color, 0.18, 0.2, 0.85)
	var shell := _add_mesh(head, "HelmetShell", _sphere(0.146, 22, 12), shell_mat, Vector3(0.0, 0.125, 0.008))
	shell.scale = Vector3(1.0, 1.05, 1.06)
	_add_mesh(head, "HelmetVisor", _cyl(0.138, 0.142, 0.075, 18), _cached_glass_mat, Vector3(0.0, 0.11, -0.025))


func _default_shirt_color(role: String) -> Color:
	match role:
		"cop":
			return Color(0.90, 0.91, 0.93) # Bengaluru Traffic Police white uniform shirt
		"civilian_player":
			return Color(0.16, 0.38, 0.62) # Urban indigo jacket
		"delivery":
			return Color(0.90, 0.28, 0.14)
		"doctor", "ambulance_driver":
			return Color(0.14, 0.56, 0.58)
		"npc_driver":
			return Color(0.68, 0.60, 0.42) # Khaki auto driver shirt
		_:
			return Color(0.28, 0.45, 0.58)


func _default_pants_color(role: String) -> Color:
	match role:
		"cop":
			return Color(0.10, 0.16, 0.30) # Navy traffic police trousers
		"civilian_player":
			return Color(0.14, 0.15, 0.18)
		_:
			return Color(0.16, 0.18, 0.22)


# ------------------------------------------------------------------------------
# VEHICLE VISUALS
# ------------------------------------------------------------------------------

func load_vehicle_visual(vehicle_type: String, palette: Dictionary = {}) -> Dictionary:
	_init_shared_materials()
	var resolved := _resolve_model_path(vehicle_type)
	var loaded := _load_gltf_scene(resolved)
	if loaded != null:
		loaded.name = "VehicleVisual"
		var result := {
			"root": loaded,
			"wheels": [],
			"taillights": [],
			"headlights": [],
			"sirens": [],
		}
		_collect_vehicle_parts(loaded, result)
		return result
	return _build_procedural_vehicle(vehicle_type, palette)


func _collect_vehicle_parts(node: Node, result: Dictionary) -> void:
	var lname := node.name.to_lower()
	if lname.contains("wheel") or lname.contains("tire"):
		result["wheels"].append(node)
	elif lname.contains("taillight") or lname.contains("brake"):
		result["taillights"].append(node)
	elif lname.contains("headlight"):
		result["headlights"].append(node)
	elif lname.contains("siren"):
		result["sirens"].append(node)
	for child in node.get_children():
		_collect_vehicle_parts(child, result)


func _build_procedural_vehicle(vehicle_type: String, palette: Dictionary) -> Dictionary:
	var root := Node3D.new()
	root.name = "VehicleVisual"
	var wheels: Array = []
	var taillights: Array = []
	var headlights: Array = []
	var sirens: Array = []

	match vehicle_type:
		"auto_rickshaw":
			_build_auto_rickshaw(root, palette, wheels, headlights, taillights)
		"scooter":
			_build_scooter(root, palette, wheels, headlights, taillights)
		"bmtc_bus":
			_build_bmtc_bus(root, palette, wheels, headlights, taillights)
		"ambulance":
			_build_ambulance(root, wheels, headlights, taillights, sirens)
		_:
			_build_sedan(root, palette, wheels, headlights, taillights)

	return {
		"root": root,
		"wheels": wheels,
		"taillights": taillights,
		"headlights": headlights,
		"sirens": sirens,
	}


func _make_wheel(radius: float, width: float) -> Node3D:
	var pivot := Node3D.new()
	pivot.name = "Wheel"
	# Cylinder oriented along X axis (axle)
	var tire := _add_mesh(pivot, "Tire", _cyl(radius, radius, width, 24), _cached_tire_mat, Vector3.ZERO, Vector3(0.0, 0.0, 90.0))
	tire.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	_add_mesh(pivot, "Rim", _cyl(radius * 0.58, radius * 0.58, width + 0.015, 16), _cached_alloy_mat, Vector3.ZERO, Vector3(0.0, 0.0, 90.0))
	_add_mesh(pivot, "HubCap", _cyl(radius * 0.22, radius * 0.22, width + 0.028, 12), _cached_chrome_mat, Vector3.ZERO, Vector3(0.0, 0.0, 90.0))
	return pivot


func _add_wheel_at(root: Node3D, wheels: Array, pos: Vector3, radius: float, width: float) -> void:
	var w := _make_wheel(radius, width)
	w.position = pos
	root.add_child(w)
	wheels.append(w)


func _add_light_pod(root: Node3D, bucket: Array, node_name: String, pos: Vector3, size: Vector3, albedo: Color, emission: Color, energy: float) -> MeshInstance3D:
	var mat := _make_emissive_mat(albedo, emission, energy)
	var mi := _add_mesh(root, node_name, _box(size), mat, pos)
	bucket.append(mi)
	return mi


func _build_auto_rickshaw(root: Node3D, palette: Dictionary, wheels: Array, headlights: Array, taillights: Array) -> void:
	# Iconic Bengaluru Green & Yellow Bajaj RE Auto-Rickshaw (Forward is -Z)
	var green_paint := _make_pbr_mat(palette.get("primary", Color(0.06, 0.42, 0.18)), 0.24, 0.25, 0.7)
	var yellow_paint := _make_pbr_mat(palette.get("secondary", Color(0.95, 0.74, 0.08)), 0.22, 0.2, 0.75)
	var canopy_mat := _make_pbr_mat(Color(0.11, 0.11, 0.13), 0.78)
	var seat_mat := _make_pbr_mat(Color(0.18, 0.12, 0.09), 0.65)

	# Tapered lower green tub + rear engine hood
	_add_mesh(root, "FloorPan", _box(Vector3(1.26, 0.14, 2.35)), green_paint, Vector3(0.0, 0.28, 0.05))
	_add_mesh(root, "FrontCowl", _capsule(0.46, 0.85, 18, 6), green_paint, Vector3(0.0, 0.56, -0.78), Vector3(14.0, 0.0, 0.0))
	_add_mesh(root, "FrontMudguard", _capsule(0.18, 0.34, 14, 6), yellow_paint, Vector3(0.0, 0.35, -1.16), Vector3(70.0, 0.0, 0.0))
	_add_mesh(root, "SideWallL", _box(Vector3(0.09, 0.52, 1.55)), green_paint, Vector3(-0.60, 0.58, 0.38))
	_add_mesh(root, "SideWallR", _box(Vector3(0.09, 0.52, 1.55)), green_paint, Vector3(0.60, 0.58, 0.38))
	_add_mesh(root, "RearEngine", _capsule(0.54, 0.58, 18, 6), green_paint, Vector3(0.0, 0.54, 1.02), Vector3(0.0, 0.0, 90.0))

	# Sloped front windshield with yellow frame
	_add_mesh(root, "Windshield", _box(Vector3(1.06, 0.62, 0.04)), _cached_glass_mat, Vector3(0.0, 1.12, -0.74), Vector3(-16.0, 0.0, 0.0))
	_add_mesh(root, "WindshieldFrameL", _cyl(0.025, 0.025, 0.72, 10), yellow_paint, Vector3(-0.56, 1.12, -0.72), Vector3(-16.0, 0.0, 0.0))
	_add_mesh(root, "WindshieldFrameR", _cyl(0.025, 0.025, 0.72, 10), yellow_paint, Vector3(0.56, 1.12, -0.72), Vector3(-16.0, 0.0, 0.0))

	# Curved yellow/black canopy roof
	var canopy := _add_mesh(root, "CanopyRoof", _cyl(0.64, 0.64, 1.92, 20), yellow_paint, Vector3(0.0, 1.46, 0.22), Vector3(90.0, 0.0, 0.0))
	canopy.scale = Vector3(1.02, 1.0, 0.42)
	var rear_flap := _add_mesh(root, "CanopyRear", _cyl(0.60, 0.60, 0.92, 18), canopy_mat, Vector3(0.0, 1.12, 1.10))
	rear_flap.scale = Vector3(1.0, 1.0, 0.36)

	# Seats & handlebar
	_add_mesh(root, "DriverSeat", _capsule(0.18, 0.26, 12, 4), seat_mat, Vector3(0.0, 0.56, -0.22), Vector3(0.0, 0.0, 90.0))
	_add_mesh(root, "PassengerBench", _capsule(0.20, 0.84, 12, 4), seat_mat, Vector3(0.0, 0.58, 0.68), Vector3(0.0, 0.0, 90.0))
	_add_mesh(root, "Handlebar", _cyl(0.02, 0.02, 0.56, 10), _cached_chrome_mat, Vector3(0.0, 0.90, -0.58), Vector3(0.0, 0.0, 90.0))

	# 3 Wheels (1 front, 2 rear)
	_add_wheel_at(root, wheels, Vector3(0.0, 0.22, -1.08), 0.22, 0.14)
	_add_wheel_at(root, wheels, Vector3(-0.62, 0.22, 0.82), 0.22, 0.14)
	_add_wheel_at(root, wheels, Vector3(0.62, 0.22, 0.82), 0.22, 0.14)

	# Headlight + Taillights
	_add_light_pod(root, headlights, "Headlight", Vector3(0.0, 0.66, -1.16), Vector3(0.22, 0.14, 0.06), Color(1.0, 0.98, 0.88), Color(1.0, 0.95, 0.78), 3.2)
	_add_light_pod(root, taillights, "TaillightL", Vector3(-0.48, 0.55, 1.24), Vector3(0.16, 0.10, 0.05), Color(0.7, 0.05, 0.05), Color(1.0, 0.1, 0.08), 2.2)
	_add_light_pod(root, taillights, "TaillightR", Vector3(0.48, 0.55, 1.24), Vector3(0.16, 0.10, 0.05), Color(0.7, 0.05, 0.05), Color(1.0, 0.1, 0.08), 2.2)


func _build_scooter(root: Node3D, palette: Dictionary, wheels: Array, headlights: Array, taillights: Array) -> void:
	var body_color: Color = palette.get("primary", Color(0.15, 0.28, 0.56))
	var body_mat := _make_pbr_mat(body_color, 0.20, 0.35, 0.85)
	var seat_mat := _make_pbr_mat(Color(0.10, 0.10, 0.12), 0.65)
	var deck_mat := _make_pbr_mat(Color(0.14, 0.15, 0.16), 0.75)

	# Sleek Scooter Frame
	_add_mesh(root, "Floorboard", _box(Vector3(0.36, 0.08, 0.76)), deck_mat, Vector3(0.0, 0.26, -0.05))
	_add_mesh(root, "FrontApron", _capsule(0.18, 0.58, 16, 6), body_mat, Vector3(0.0, 0.56, -0.48), Vector3(-16.0, 0.0, 0.0))
	_add_mesh(root, "RearBody", _capsule(0.21, 0.74, 18, 8), body_mat, Vector3(0.0, 0.54, 0.42), Vector3(84.0, 0.0, 0.0))
	_add_mesh(root, "Seat", _capsule(0.15, 0.54, 14, 6), seat_mat, Vector3(0.0, 0.74, 0.28), Vector3(86.0, 0.0, 0.0))
	_add_mesh(root, "HandleCowl", _capsule(0.12, 0.36, 14, 6), body_mat, Vector3(0.0, 0.98, -0.42), Vector3(0.0, 0.0, 90.0))
	_add_mesh(root, "MirrorsL", _cyl(0.045, 0.045, 0.02, 12), _cached_chrome_mat, Vector3(-0.26, 1.09, -0.42), Vector3(90.0, 0.0, 0.0))
	_add_mesh(root, "MirrorsR", _cyl(0.045, 0.045, 0.02, 12), _cached_chrome_mat, Vector3(0.26, 1.09, -0.42), Vector3(90.0, 0.0, 0.0))
	_add_mesh(root, "Exhaust", _cyl(0.048, 0.048, 0.56, 14), _cached_chrome_mat, Vector3(0.19, 0.30, 0.48), Vector3(82.0, 0.0, 0.0))

	_add_wheel_at(root, wheels, Vector3(0.0, 0.22, -0.64), 0.22, 0.11)
	_add_wheel_at(root, wheels, Vector3(0.0, 0.22, 0.64), 0.22, 0.12)

	_add_light_pod(root, headlights, "Headlight", Vector3(0.0, 0.96, -0.54), Vector3(0.16, 0.10, 0.05), Color(1.0, 0.98, 0.9), Color(1.0, 0.95, 0.8), 3.4)
	_add_light_pod(root, taillights, "Taillight", Vector3(0.0, 0.66, 0.82), Vector3(0.16, 0.08, 0.04), Color(0.75, 0.05, 0.05), Color(1.0, 0.1, 0.08), 2.4)


func _build_sedan(root: Node3D, palette: Dictionary, wheels: Array, headlights: Array, taillights: Array) -> void:
	var paint_color: Color = palette.get("primary", Color(0.68, 0.72, 0.77))
	var paint_mat := _make_pbr_mat(paint_color, 0.16, 0.55, 0.92)
	var trim_mat := _make_pbr_mat(Color(0.09, 0.09, 0.11), 0.55, 0.2)

	# Streamlined Lower Body + Sculpted Bumpers
	_add_mesh(root, "ChassisMain", _box(Vector3(1.78, 0.46, 4.15)), paint_mat, Vector3(0.0, 0.48, 0.0))
	_add_mesh(root, "FrontHood", _capsule(0.72, 1.35, 18, 6), paint_mat, Vector3(0.0, 0.56, -1.28), Vector3(0.0, 0.0, 90.0))
	_add_mesh(root, "FrontBumper", _capsule(0.22, 1.48, 16, 6), trim_mat, Vector3(0.0, 0.30, -2.02), Vector3(0.0, 0.0, 90.0))
	_add_mesh(root, "RearBumper", _capsule(0.22, 1.48, 16, 6), trim_mat, Vector3(0.0, 0.32, 2.02), Vector3(0.0, 0.0, 90.0))
	_add_mesh(root, "FrontGrille", _box(Vector3(0.95, 0.18, 0.06)), trim_mat, Vector3(0.0, 0.44, -2.08))

	# Aerodynamic Cabin & Dark Gloss Glass
	_add_mesh(root, "CabinRoof", _box(Vector3(1.42, 0.12, 1.65)), paint_mat, Vector3(0.0, 1.24, 0.12))
	_add_mesh(root, "CabinGlassCore", _box(Vector3(1.46, 0.44, 1.80)), _cached_glass_mat, Vector3(0.0, 0.98, 0.12))
	_add_mesh(root, "WindshieldSlope", _box(Vector3(1.40, 0.62, 0.06)), _cached_glass_mat, Vector3(0.0, 0.98, -0.82), Vector3(-48.0, 0.0, 0.0))
	_add_mesh(root, "RearGlassSlope", _box(Vector3(1.38, 0.58, 0.06)), _cached_glass_mat, Vector3(0.0, 0.98, 1.06), Vector3(46.0, 0.0, 0.0))
	_add_mesh(root, "MirrorL", _box(Vector3(0.16, 0.09, 0.12)), paint_mat, Vector3(-0.96, 0.78, -0.62))
	_add_mesh(root, "MirrorR", _box(Vector3(0.16, 0.09, 0.12)), paint_mat, Vector3(0.96, 0.78, -0.62))

	# 4 Wheels
	_add_wheel_at(root, wheels, Vector3(-0.86, 0.33, -1.32), 0.33, 0.22)
	_add_wheel_at(root, wheels, Vector3(0.86, 0.33, -1.32), 0.33, 0.22)
	_add_wheel_at(root, wheels, Vector3(-0.86, 0.33, 1.32), 0.33, 0.22)
	_add_wheel_at(root, wheels, Vector3(0.86, 0.33, 1.32), 0.33, 0.22)

	# Lights
	_add_light_pod(root, headlights, "HeadlightL", Vector3(-0.62, 0.56, -2.06), Vector3(0.32, 0.12, 0.08), Color(1.0, 0.98, 0.92), Color(1.0, 0.96, 0.85), 3.6)
	_add_light_pod(root, headlights, "HeadlightR", Vector3(0.62, 0.56, -2.06), Vector3(0.32, 0.12, 0.08), Color(1.0, 0.98, 0.92), Color(1.0, 0.96, 0.85), 3.6)
	_add_light_pod(root, taillights, "TaillightL", Vector3(-0.64, 0.60, 2.08), Vector3(0.34, 0.12, 0.07), Color(0.75, 0.04, 0.04), Color(1.0, 0.08, 0.08), 2.5)
	_add_light_pod(root, taillights, "TaillightR", Vector3(0.64, 0.60, 2.08), Vector3(0.34, 0.12, 0.07), Color(0.75, 0.04, 0.04), Color(1.0, 0.08, 0.08), 2.5)


func _build_bmtc_bus(root: Node3D, palette: Dictionary, wheels: Array, headlights: Array, taillights: Array) -> void:
	# Bengaluru BMTC Vajra / Volvo AC City Bus
	var bmtc_blue := _make_pbr_mat(palette.get("primary", Color(0.06, 0.34, 0.72)), 0.24, 0.25, 0.8)
	var bmtc_white := _make_pbr_mat(Color(0.92, 0.94, 0.96), 0.28, 0.1, 0.7)
	var accent_teal := _make_pbr_mat(Color(0.08, 0.62, 0.72), 0.25, 0.2)
	var ac_pod_mat := _make_pbr_mat(Color(0.84, 0.86, 0.88), 0.42)
	var led_board_mat := _make_emissive_mat(Color(0.95, 0.65, 0.1), Color(1.0, 0.62, 0.08), 2.8)

	_add_mesh(root, "LowerBody", _box(Vector3(2.48, 1.15, 9.2)), bmtc_blue, Vector3(0.0, 0.98, 0.0))
	_add_mesh(root, "AccentStripe", _box(Vector3(2.50, 0.22, 9.22)), accent_teal, Vector3(0.0, 1.38, 0.0))
	_add_mesh(root, "GlassBelt", _box(Vector3(2.44, 1.12, 9.05)), _cached_glass_mat, Vector3(0.0, 2.08, 0.0))
	_add_mesh(root, "RoofShell", _box(Vector3(2.42, 0.28, 9.10)), bmtc_white, Vector3(0.0, 2.74, 0.0))
	_add_mesh(root, "RoofACPod", _capsule(0.55, 2.6, 16, 6), ac_pod_mat, Vector3(0.0, 2.94, -0.4), Vector3(90.0, 0.0, 0.0))
	_add_mesh(root, "FrontWindshield", _box(Vector3(2.26, 1.42, 0.08)), _cached_glass_mat, Vector3(0.0, 1.88, -4.58))
	_add_mesh(root, "RouteLED", _box(Vector3(1.55, 0.24, 0.08)), led_board_mat, Vector3(0.0, 2.66, -4.59))

	# 4 Heavy Bus Wheels
	_add_wheel_at(root, wheels, Vector3(-1.18, 0.48, -2.75), 0.48, 0.30)
	_add_wheel_at(root, wheels, Vector3(1.18, 0.48, -2.75), 0.48, 0.30)
	_add_wheel_at(root, wheels, Vector3(-1.18, 0.48, 2.75), 0.48, 0.30)
	_add_wheel_at(root, wheels, Vector3(1.18, 0.48, 2.75), 0.48, 0.30)

	_add_light_pod(root, headlights, "HeadlightL", Vector3(-0.88, 0.72, -4.62), Vector3(0.38, 0.16, 0.06), Color(1.0, 0.98, 0.9), Color(1.0, 0.96, 0.84), 3.8)
	_add_light_pod(root, headlights, "HeadlightR", Vector3(0.88, 0.72, -4.62), Vector3(0.38, 0.16, 0.06), Color(1.0, 0.98, 0.9), Color(1.0, 0.96, 0.84), 3.8)
	_add_light_pod(root, taillights, "TaillightL", Vector3(-0.92, 0.88, 4.62), Vector3(0.34, 0.26, 0.06), Color(0.8, 0.04, 0.04), Color(1.0, 0.08, 0.08), 2.5)
	_add_light_pod(root, taillights, "TaillightR", Vector3(0.92, 0.88, 4.62), Vector3(0.34, 0.26, 0.06), Color(0.8, 0.04, 0.04), Color(1.0, 0.08, 0.08), 2.5)


func _build_ambulance(root: Node3D, wheels: Array, headlights: Array, taillights: Array, sirens: Array) -> void:
	# Emergency High-Roof Force Traveller / Golden Hour Ambulance
	var white_paint := _make_pbr_mat(Color(0.95, 0.96, 0.98), 0.20, 0.15, 0.85)
	var red_stripe := _make_emissive_mat(Color(0.88, 0.10, 0.10), Color(0.9, 0.08, 0.08), 0.45)
	var trim_mat := _make_pbr_mat(Color(0.12, 0.13, 0.15), 0.55)

	# Cab + High-roof patient bay
	_add_mesh(root, "MainBox", _box(Vector3(2.06, 1.72, 4.25)), white_paint, Vector3(0.0, 1.32, 0.52))
	_add_mesh(root, "HoodNose", _capsule(0.82, 1.32, 18, 6), white_paint, Vector3(0.0, 0.72, -1.78), Vector3(0.0, 0.0, 90.0))
	_add_mesh(root, "CabBody", _box(Vector3(1.98, 1.48, 1.35)), white_paint, Vector3(0.0, 1.16, -1.50))
	_add_mesh(root, "FrontWindshield", _box(Vector3(1.80, 0.72, 0.06)), _cached_glass_mat, Vector3(0.0, 1.48, -2.14), Vector3(-24.0, 0.0, 0.0))
	_add_mesh(root, "FrontBumper", _box(Vector3(2.02, 0.24, 0.24)), trim_mat, Vector3(0.0, 0.38, -2.42))

	# Emergency Red Stripes + Red Cross Emblems on both sides
	_add_mesh(root, "RedStripe", _box(Vector3(2.09, 0.22, 4.27)), red_stripe, Vector3(0.0, 1.05, 0.52))
	for sx: float in [-1.05, 1.05]:
		_add_mesh(root, "CrossH_%s" % str(sx), _box(Vector3(0.03, 0.16, 0.48)), red_stripe, Vector3(sx, 1.65, 0.6))
		_add_mesh(root, "CrossV_%s" % str(sx), _box(Vector3(0.03, 0.48, 0.16)), red_stripe, Vector3(sx, 1.65, 0.6))

	# Roof Siren Lightbar (Blue + Red Emissive Pods + OmniLight3D)
	_add_mesh(root, "SirenBarBase", _box(Vector3(1.36, 0.08, 0.28)), trim_mat, Vector3(0.0, 2.22, -1.35))
	var red_pod := _add_mesh(root, "SirenRed", _capsule(0.10, 0.36, 14, 6), _make_emissive_mat(Color(1.0, 0.1, 0.1), Color(1.0, 0.08, 0.08), 5.0), Vector3(-0.38, 2.28, -1.35), Vector3(0.0, 0.0, 90.0))
	var blue_pod := _add_mesh(root, "SirenBlue", _capsule(0.10, 0.36, 14, 6), _make_emissive_mat(Color(0.1, 0.35, 1.0), Color(0.12, 0.45, 1.0), 5.0), Vector3(0.38, 2.28, -1.35), Vector3(0.0, 0.0, 90.0))
	var siren_light := OmniLight3D.new()
	siren_light.name = "SirenOmni"
	siren_light.position = Vector3(0.0, 2.55, -1.35)
	siren_light.light_color = Color(1.0, 0.15, 0.15)
	siren_light.light_energy = 4.5
	siren_light.omni_range = 14.0
	root.add_child(siren_light)
	sirens.append(red_pod)
	sirens.append(blue_pod)
	sirens.append(siren_light)

	_add_wheel_at(root, wheels, Vector3(-0.94, 0.38, -1.58), 0.38, 0.24)
	_add_wheel_at(root, wheels, Vector3(0.94, 0.38, -1.58), 0.38, 0.24)
	_add_wheel_at(root, wheels, Vector3(-0.94, 0.38, 1.68), 0.38, 0.24)
	_add_wheel_at(root, wheels, Vector3(0.94, 0.38, 1.68), 0.38, 0.24)

	_add_light_pod(root, headlights, "HeadlightL", Vector3(-0.72, 0.66, -2.42), Vector3(0.32, 0.14, 0.06), Color(1.0, 0.98, 0.92), Color(1.0, 0.96, 0.85), 4.0)
	_add_light_pod(root, headlights, "HeadlightR", Vector3(0.72, 0.66, -2.42), Vector3(0.32, 0.14, 0.06), Color(1.0, 0.98, 0.92), Color(1.0, 0.96, 0.84), 4.0)
	_add_light_pod(root, taillights, "TaillightL", Vector3(-0.82, 0.82, 2.66), Vector3(0.28, 0.22, 0.06), Color(0.8, 0.05, 0.05), Color(1.0, 0.1, 0.1), 2.8)
	_add_light_pod(root, taillights, "TaillightR", Vector3(0.82, 0.82, 2.66), Vector3(0.28, 0.22, 0.06), Color(0.8, 0.05, 0.05), Color(1.0, 0.1, 0.1), 2.8)


# ------------------------------------------------------------------------------
# PBR MATERIALS, SIGNBOARDS & FORWARD+ ENVIRONMENT
# ------------------------------------------------------------------------------

func get_wet_asphalt_material() -> StandardMaterial3D:
	if _cached_asphalt_mat != null:
		return _cached_asphalt_mat

	var mat := StandardMaterial3D.new()
	var albedo_tex := _load_texture_file("wet_asphalt_albedo.png")
	var normal_tex := _load_texture_file("wet_asphalt_normal.png")
	var rough_tex := _load_texture_file("wet_asphalt_roughness.png")

	if albedo_tex != null:
		mat.albedo_texture = albedo_tex
	else:
		mat.albedo_color = Color(0.08, 0.085, 0.095)

	if normal_tex != null:
		mat.normal_enabled = true
		mat.normal_texture = normal_tex
	else:
		var norm_noise := FastNoiseLite.new()
		norm_noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
		norm_noise.frequency = 0.065
		norm_noise.fractal_octaves = 4
		var gen_normal := NoiseTexture2D.new()
		gen_normal.width = 512
		gen_normal.height = 512
		gen_normal.seamless = true
		gen_normal.as_normal_map = true
		gen_normal.bump_strength = 3.2
		gen_normal.noise = norm_noise
		mat.normal_enabled = true
		mat.normal_texture = gen_normal
		mat.normal_scale = 0.55

	if rough_tex != null:
		mat.roughness_texture = rough_tex
		mat.roughness = 0.26
	else:
		var puddle_noise := FastNoiseLite.new()
		puddle_noise.noise_type = FastNoiseLite.TYPE_CELLULAR
		puddle_noise.frequency = 0.028
		var gen_rough := NoiseTexture2D.new()
		gen_rough.width = 512
		gen_rough.height = 512
		gen_rough.seamless = true
		gen_rough.noise = puddle_noise
		mat.roughness_texture = gen_rough
		mat.roughness = 0.20

	mat.metallic = 0.08
	mat.clearcoat_enabled = true
	mat.clearcoat = 0.78
	mat.clearcoat_roughness = 0.14
	mat.uv1_triplanar = true
	mat.uv1_scale = Vector3(0.08, 0.08, 0.08)

	_cached_asphalt_mat = mat
	return mat


func get_footpath_material() -> StandardMaterial3D:
	if _cached_footpath_mat != null:
		return _cached_footpath_mat
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.32, 0.33, 0.35)
	mat.roughness = 0.62
	mat.metallic = 0.04
	mat.clearcoat_enabled = true
	mat.clearcoat = 0.25
	var n := FastNoiseLite.new()
	n.frequency = 0.14
	var nt := NoiseTexture2D.new()
	nt.width = 256
	nt.height = 256
	nt.seamless = true
	nt.as_normal_map = true
	nt.bump_strength = 2.5
	nt.noise = n
	mat.normal_enabled = true
	mat.normal_texture = nt
	mat.uv1_triplanar = true
	mat.uv1_scale = Vector3(0.25, 0.25, 0.25)
	_cached_footpath_mat = mat
	return mat


func get_kerb_material() -> StandardMaterial3D:
	if _cached_kerb_mat != null:
		return _cached_kerb_mat
	# Procedural alternating Bengaluru yellow-black kerb stripe texture
	var img := Image.create(256, 32, false, Image.FORMAT_RGBA8)
	for x in range(256):
		var col := Color(0.95, 0.75, 0.08) if ((x / 64) % 2 == 0) else Color(0.08, 0.08, 0.09)
		for y in range(32):
			img.set_pixel(x, y, col)
	var tex := ImageTexture.create_from_image(img)
	var mat := StandardMaterial3D.new()
	mat.albedo_texture = tex
	mat.roughness = 0.55
	mat.uv1_triplanar = true
	mat.uv1_scale = Vector3(0.25, 0.25, 0.25)
	_cached_kerb_mat = mat
	return mat


func create_sign_texture(title: String, subtitle: String) -> Texture2D:
	# Generates a crisp reflective Indian NHAI/BBMP green highway board texture
	var safe_key := title.to_lower().replace(" ", "_").replace("->", "").strip_edges()
	var custom_tex := _load_texture_file("sign_" + safe_key + ".png")
	if custom_tex != null:
		return custom_tex

	var w := 512
	var h := 192
	var img := Image.create(w, h, false, Image.FORMAT_RGBA8)
	var bg_green := Color(0.03, 0.36, 0.18)
	var border_white := Color(0.94, 0.96, 0.94)
	var accent_yellow := Color(0.95, 0.78, 0.14)

	img.fill(bg_green)
	# Crisp white reflective outer border
	for x in range(w):
		for y in range(h):
			var on_border := (x >= 8 and x < w - 8 and (y >= 8 and y < 16 or y >= h - 16 and y < h - 8)) or \
				(y >= 8 and y < h - 8 and (x >= 8 and x < 16 or x >= w - 16 and x < w - 8))
			if on_border:
				img.set_pixel(x, y, border_white)
			elif y >= h - 34 and y < h - 28 and x >= 28 and x < w - 28:
				img.set_pixel(x, y, accent_yellow)

	# Subtle highway shield accent if subtitle is present
	if not subtitle.is_empty():
		for x in range(28, 84):
			for y in range(28, 72):
				if x == 28 or x == 83 or y == 28 or y == 71:
					img.set_pixel(x, y, accent_yellow)
				else:
					img.set_pixel(x, y, Color(0.06, 0.45, 0.22))

	return ImageTexture.create_from_image(img)


func create_overcast_environment() -> Environment:
	var env := Environment.new()
	env.background_mode = Environment.BG_SKY

	var sky := Sky.new()
	var hdr := _load_texture_file("overcast_bengaluru.hdr")
	if hdr != null:
		var pano := PanoramaSkyMaterial.new()
		pano.panorama = hdr
		sky.sky_material = pano
	else:
		var proc := ProceduralSkyMaterial.new()
		proc.sky_top_color = Color(0.24, 0.30, 0.39)
		proc.sky_horizon_color = Color(0.50, 0.55, 0.62)
		proc.ground_bottom_color = Color(0.10, 0.11, 0.13)
		proc.ground_horizon_color = Color(0.36, 0.40, 0.45)
		proc.sun_angle_max = 26.0
		proc.sun_curve = 0.25
		sky.sky_material = proc

	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_sky_contribution = 0.78
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 1.06

	# Forward+ PBR post-processing features
	env.ssr_enabled = true
	env.ssr_max_steps = 64
	env.ssr_fade_in = 0.15
	env.ssr_fade_out = 2.0
	env.ssr_depth_tolerance = 0.25

	env.ssao_enabled = true
	env.ssao_radius = 1.15
	env.ssao_intensity = 1.35

	env.glow_enabled = true
	env.glow_intensity = 0.65
	env.glow_bloom = 0.22
	env.glow_hdr_threshold = 0.92

	env.volumetric_fog_enabled = true
	env.volumetric_fog_density = 0.011
	env.volumetric_fog_albedo = Color(0.62, 0.68, 0.75)

	return env
