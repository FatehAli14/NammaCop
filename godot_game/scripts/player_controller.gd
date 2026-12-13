class_name PlayerController
extends CharacterBody3D

## Free-roam GTA-style character controller supporting Constable Vikram ("cop")
## and Aarav ("civilian"), smooth 1st/3rd-person camera toggle (V), sprint stamina,
## Cop Whistle (F), Public Eye Phone Camera (P), and context interaction (E).

signal interact_requested(player: PlayerController)
signal whistle_requested(player: PlayerController)
signal phone_toggled(player: PlayerController, active: bool)
signal phone_photo_snapped(player: PlayerController)

@export var role: String = "cop"
@export var display_name: String = "Constable Vikram"
@export var walk_speed: float = 5.4
@export var sprint_speed: float = 9.2
@export var jump_velocity: float = 5.3
@export var gravity: float = 18.0
@export var mouse_sensitivity: float = 0.0022

var stamina: float = 100.0
var is_third_person: bool = true
var active_control: bool = false
var input_locked: bool = false
var phone_active: bool = false
var knocked_down: bool = false

var _pitch: float = -0.10
var _camera_blend: float = 1.0 # 0.0 = 1st-person, 1.0 = 3rd-person over-the-shoulder
var _walk_phase: float = 0.0
var _whistle_timer: float = 0.0
var _sprint_exhausted: bool = false

var _camera: Camera3D
var _visual_root: Node3D
var _head_node: Node3D
var _torso_node: Node3D
var _arm_l: Node3D
var _arm_r: Node3D
var _leg_l: Node3D
var _leg_r: Node3D
var _phone_prop: Node3D
var _whistle_prop: MeshInstance3D


func _ready() -> void:
	floor_max_angle = deg_to_rad(50.0)
	_ensure_collision_shape()
	_ensure_camera()
	_camera_blend = 1.0 if is_third_person else 0.0
	_update_camera_transform(0.016)


func setup_visual(loader: AssetLoader) -> void:
	if loader == null:
		return
	if is_instance_valid(_visual_root):
		_visual_root.queue_free()

	var model_key := "cop" if role == "cop" else "civilian_player"
	var palette := {
		"role": model_key,
	}
	_visual_root = loader.load_character_visual(model_key, palette)
	_visual_root.name = "VisualRoot"
	add_child(_visual_root)

	_head_node = _visual_root.find_child("Head", true, false) as Node3D
	_torso_node = _visual_root.find_child("Torso", true, false) as Node3D
	_arm_l = _visual_root.find_child("ArmL", true, false) as Node3D
	_arm_r = _visual_root.find_child("ArmR", true, false) as Node3D
	_leg_l = _visual_root.find_child("LegL", true, false) as Node3D
	_leg_r = _visual_root.find_child("LegR", true, false) as Node3D
	_phone_prop = _visual_root.find_child("PhoneProp", true, false) as Node3D

	if role == "cop" and is_instance_valid(_arm_r):
		var whistle_mi := MeshInstance3D.new()
		whistle_mi.name = "WhistleProp"
		var cyl := CylinderMesh.new()
		cyl.top_radius = 0.018
		cyl.bottom_radius = 0.022
		cyl.height = 0.065
		whistle_mi.mesh = cyl
		var wmat := StandardMaterial3D.new()
		wmat.albedo_color = Color(0.95, 0.80, 0.20)
		wmat.metallic = 0.9
		wmat.roughness = 0.2
		wmat.emission_enabled = true
		wmat.emission = Color(1.0, 0.85, 0.25)
		wmat.emission_energy_multiplier = 0.0
		whistle_mi.material_override = wmat
		whistle_mi.position = Vector3(0.0, -0.52, -0.06)
		whistle_mi.rotation_degrees = Vector3(90.0, 0.0, 0.0)
		whistle_mi.visible = false
		_arm_r.add_child(whistle_mi)
		_whistle_prop = whistle_mi

	_sync_first_person_visibility()


func set_active_control(active: bool) -> void:
	active_control = active
	if _camera != null:
		_camera.current = active
	if active and not input_locked:
		Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)
	elif not active and phone_active:
		set_phone_active(false)
	_sync_first_person_visibility()


func set_input_locked(locked: bool) -> void:
	input_locked = locked
	if active_control:
		if locked:
			Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
		else:
			Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)


func set_knocked_down(knocked: bool) -> void:
	knocked_down = knocked
	if knocked:
		velocity = Vector3.ZERO
		if phone_active:
			set_phone_active(false)


func set_phone_active(active: bool) -> void:
	if role != "civilian":
		phone_active = false
		return
	if phone_active == active:
		return
	phone_active = active
	if is_instance_valid(_phone_prop):
		_phone_prop.visible = active
	phone_toggled.emit(self, phone_active)


func restore_stamina(amount: float) -> void:
	stamina = clampf(stamina + amount, 0.0, 100.0)
	if stamina > 15.0:
		_sprint_exhausted = false


func get_camera() -> Camera3D:
	return _camera


func get_camera_basis_forward() -> Vector3:
	if _camera != null:
		return -_camera.global_transform.basis.z.normalized()
	return -global_transform.basis.z.normalized()


func get_eye_origin() -> Vector3:
	if _camera != null and not is_third_person:
		return _camera.global_position
	return global_position + Vector3(0.0, 1.62, 0.0)


func get_yaw() -> float:
	return rotation.y


func get_target_camera_transform() -> Transform3D:
	return _compute_camera_world_transform(1.0 if is_third_person else 0.0)


func _unhandled_input(event: InputEvent) -> void:
	if not active_control or input_locked or knocked_down:
		return

	if event is InputEventMouseMotion and Input.get_mouse_mode() == Input.MOUSE_MODE_CAPTURED:
		var mm := event as InputEventMouseMotion
		rotate_y(-mm.relative.x * mouse_sensitivity)
		_pitch = clampf(_pitch - mm.relative.y * mouse_sensitivity, -1.18, 1.10)
		return

	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			if Input.get_mouse_mode() != Input.MOUSE_MODE_CAPTURED:
				Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)
			elif phone_active:
				phone_photo_snapped.emit(self)
			return

	if event.is_action_pressed("toggle_camera"):
		is_third_person = not is_third_person
		_sync_first_person_visibility()
		return

	if event.is_action_pressed("interact"):
		if phone_active:
			phone_photo_snapped.emit(self)
		else:
			interact_requested.emit(self)
		return

	if event.is_action_pressed("whistle") and role == "cop":
		_trigger_whistle_fx()
		whistle_requested.emit(self)
		return

	if event.is_action_pressed("phone_app") and role == "civilian":
		set_phone_active(not phone_active)
		return


func _physics_process(delta: float) -> void:
	if _whistle_timer > 0.0:
		_whistle_timer = maxf(0.0, _whistle_timer - delta)
		_update_whistle_prop()

	if knocked_down:
		_update_camera_transform(delta)
		return

	# Gravity
	if not is_on_floor():
		velocity.y -= gravity * delta
	elif velocity.y < 0.0:
		velocity.y = -0.1

	var move_input := Vector2.ZERO
	var wants_sprint := false

	if active_control and not input_locked:
		move_input = Input.get_vector("move_left", "move_right", "move_forward", "move_backward")
		wants_sprint = Input.is_action_pressed("sprint") and move_input.length() > 0.1
		if Input.is_action_just_pressed("jump") and is_on_floor():
			velocity.y = jump_velocity

	var can_sprint := wants_sprint and not _sprint_exhausted and stamina > 0.5
	if can_sprint:
		stamina = maxf(0.0, stamina - 18.0 * delta)
		if stamina <= 0.1:
			_sprint_exhausted = true
	else:
		stamina = minf(100.0, stamina + 13.5 * delta)
		if _sprint_exhausted and stamina >= 18.0:
			_sprint_exhausted = false

	var current_speed := sprint_speed if can_sprint else walk_speed
	if phone_active:
		current_speed *= 0.72

	var basis_x := global_transform.basis.x
	var basis_z := global_transform.basis.z
	var wish_dir := (basis_x * move_input.x + basis_z * move_input.y)
	wish_dir.y = 0.0
	if wish_dir.length_squared() > 0.001:
		wish_dir = wish_dir.normalized()

	var horiz_vel := Vector3(velocity.x, 0.0, velocity.z)
	var target_vel := wish_dir * current_speed
	var accel := 14.0 if wish_dir.length_squared() > 0.01 else 16.0
	horiz_vel = horiz_vel.move_toward(target_vel, accel * delta * current_speed)
	velocity.x = horiz_vel.x
	velocity.z = horiz_vel.z

	move_and_slide()

	# Keep within 220m x 220m Bengaluru district perimeter
	global_position.x = clampf(global_position.x, -102.0, 102.0)
	global_position.z = clampf(global_position.z, -102.0, 102.0)

	_animate_limbs(horiz_vel.length(), delta)
	_update_camera_transform(delta)


func _animate_limbs(horiz_speed: float, delta: float) -> void:
	if not is_instance_valid(_visual_root):
		return

	if horiz_speed > 0.25 and is_on_floor():
		_walk_phase += delta * horiz_speed * 2.35
		var s := sin(_walk_phase)
		var amp := clampf(horiz_speed / sprint_speed, 0.25, 1.0)
		if is_instance_valid(_leg_l):
			_leg_l.rotation_degrees.x = s * 32.0 * amp
		if is_instance_valid(_leg_r):
			_leg_r.rotation_degrees.x = -s * 32.0 * amp
		if is_instance_valid(_arm_l):
			_arm_l.rotation_degrees.x = -s * 26.0 * amp
		if is_instance_valid(_arm_r) and _whistle_timer <= 0.0 and not phone_active:
			_arm_r.rotation_degrees = Vector3(s * 26.0 * amp, 0.0, 0.0)
	else:
		if is_instance_valid(_leg_l):
			_leg_l.rotation_degrees.x = move_toward(_leg_l.rotation_degrees.x, 0.0, 220.0 * delta)
		if is_instance_valid(_leg_r):
			_leg_r.rotation_degrees.x = move_toward(_leg_r.rotation_degrees.x, 0.0, 220.0 * delta)
		if is_instance_valid(_arm_l):
			_arm_l.rotation_degrees.x = move_toward(_arm_l.rotation_degrees.x, 0.0, 220.0 * delta)
		if is_instance_valid(_arm_r) and _whistle_timer <= 0.0 and not phone_active:
			_arm_r.rotation_degrees = _arm_r.rotation_degrees.move_toward(Vector3.ZERO, 220.0 * delta)

	# Contextual right-arm poses for Cop Whistle and Civilian Public Eye Phone
	if is_instance_valid(_arm_r):
		if _whistle_timer > 0.0:
			_arm_r.rotation_degrees = _arm_r.rotation_degrees.lerp(Vector3(105.0, 24.0, 12.0), minf(1.0, delta * 18.0))
		elif phone_active:
			_arm_r.rotation_degrees = _arm_r.rotation_degrees.lerp(Vector3(82.0, -8.0, 0.0), minf(1.0, delta * 14.0))


func _trigger_whistle_fx() -> void:
	_whistle_timer = 0.65
	_update_whistle_prop()


func _update_whistle_prop() -> void:
	if not is_instance_valid(_whistle_prop):
		return
	var active := _whistle_timer > 0.0
	_whistle_prop.visible = active
	var mat := _whistle_prop.material_override as StandardMaterial3D
	if mat != null:
		mat.emission_energy_multiplier = 3.2 if active else 0.0


func _update_camera_transform(delta: float) -> void:
	if _camera == null:
		return
	var target_blend := 1.0 if is_third_person else 0.0
	_camera_blend = move_toward(_camera_blend, target_blend, delta * 6.5)
	_sync_first_person_visibility()
	_camera.global_transform = _compute_camera_world_transform(_camera_blend)


func _compute_camera_world_transform(blend: float) -> Transform3D:
	var yaw_basis := Basis(Vector3.UP, rotation.y)
	var look_basis := yaw_basis * Basis(Vector3.RIGHT, _pitch)

	# 1st-person eye transform
	var fp_pos := global_position + yaw_basis * Vector3(0.0, 1.66, -0.16)
	var fp_tf := Transform3D(look_basis, fp_pos)

	if blend <= 0.001:
		return fp_tf

	# GTA-style over-the-right-shoulder 3rd-person transform with collision raycast
	var shoulder_pivot := global_position + yaw_basis * Vector3(0.48, 1.56, 0.0)
	var desired_tp_pos := shoulder_pivot + look_basis * Vector3(0.06, 0.14, 2.75)

	var space_state := get_world_3d().direct_space_state if is_inside_tree() else null
	if space_state != null:
		var exclude_rids: Array[RID] = [get_rid()]
		var query := PhysicsRayQueryParameters3D.create(shoulder_pivot, desired_tp_pos, 1, exclude_rids)
		var hit := space_state.intersect_ray(query)
		if not hit.is_empty():
			var hit_pos: Vector3 = hit["position"]
			var dir := (desired_tp_pos - shoulder_pivot).normalized()
			desired_tp_pos = hit_pos - dir * 0.28

	var tp_tf := Transform3D(look_basis, desired_tp_pos)
	if blend >= 0.999:
		return tp_tf
	return fp_tf.interpolate_with(tp_tf, blend)


func _sync_first_person_visibility() -> void:
	var show_head := _camera_blend >= 0.25 and not knocked_down
	if is_instance_valid(_head_node):
		_head_node.visible = show_head
	if is_instance_valid(_torso_node):
		# Hide torso only when tightly in 1st-person to avoid chest clipping when looking straight down
		_torso_node.visible = _camera_blend >= 0.12 and not knocked_down


func _ensure_collision_shape() -> void:
	if get_node_or_null("CollisionShape3D") != null:
		return
	var col := CollisionShape3D.new()
	col.name = "CollisionShape3D"
	var cap := CapsuleShape3D.new()
	cap.radius = 0.36
	cap.height = 1.78
	col.shape = cap
	col.position = Vector3(0.0, 0.89, 0.0)
	add_child(col)


func _ensure_camera() -> void:
	var existing := get_node_or_null("PlayerCamera") as Camera3D
	if existing != null:
		_camera = existing
		return
	_camera = Camera3D.new()
	_camera.name = "PlayerCamera"
	_camera.fov = 68.0
	_camera.near = 0.08
	_camera.far = 360.0
	add_child(_camera)
