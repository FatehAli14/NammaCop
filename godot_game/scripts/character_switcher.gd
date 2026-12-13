class_name CharacterSwitcher
extends Node3D

## GTA V-style aerial sky-cam character switcher between Constable Vikram (cop)
## and Aarav (civilian): zooms up to 42m sky-cam (~70 deg down), pans across
## the Bengaluru district, and swoops cleanly into the target character's camera.

signal switch_completed(new_active_player: PlayerController)

const SKY_CAM_HEIGHT := 42.0
const SKY_CAM_Z_OFFSET := 15.0 # atan2(42, 15) = 70.3 deg downward pitch

var is_switching: bool = false

var _switch_camera: Camera3D
var _tween: Tween


func _ready() -> void:
	_ensure_switch_camera()


func begin_switch(from_player: PlayerController, to_player: PlayerController) -> void:
	if is_switching:
		return
	if not is_instance_valid(from_player) or not is_instance_valid(to_player):
		return
	if from_player == to_player:
		return

	_ensure_switch_camera()
	is_switching = true

	var from_cam := from_player.get_camera()
	var start_tf := from_cam.global_transform if from_cam != null else from_player.get_target_camera_transform()
	var end_tf := to_player.get_target_camera_transform()

	from_player.set_active_control(false)
	to_player.set_active_control(false)

	var from_pos := from_player.global_position
	var to_pos := to_player.global_position

	var sky_up_pos := Vector3(from_pos.x, SKY_CAM_HEIGHT, from_pos.z + SKY_CAM_Z_OFFSET)
	var sky_up_dir := (from_pos + Vector3(0.0, 1.0, 0.0) - sky_up_pos).normalized()
	var sky_up_tf := Transform3D(Basis.looking_at(sky_up_dir, Vector3.UP), sky_up_pos)

	var sky_dest_pos := Vector3(to_pos.x, SKY_CAM_HEIGHT + 2.0, to_pos.z + SKY_CAM_Z_OFFSET)
	var sky_dest_dir := (to_pos + Vector3(0.0, 1.0, 0.0) - sky_dest_pos).normalized()
	var sky_dest_tf := Transform3D(Basis.looking_at(sky_dest_dir, Vector3.UP), sky_dest_pos)

	_switch_camera.global_transform = start_tf
	_switch_camera.fov = from_cam.fov if from_cam != null else 68.0
	_switch_camera.current = true

	if _tween != null and _tween.is_running():
		_tween.kill()

	_tween = create_tween()
	_tween.set_parallel(false)

	# 1. Zoom UP to aerial Bengaluru sky-cam
	_tween.tween_property(_switch_camera, "global_transform", sky_up_tf, 0.55) \
		.set_trans(Tween.TRANS_CUBIC) \
		.set_ease(Tween.EASE_IN_OUT)

	# 2. Pan smoothly across Silk Board / Indiranagar district
	var pan_dist := from_pos.distance_to(to_pos)
	var pan_dur := clampf(0.45 + pan_dist * 0.012, 0.50, 0.95)
	_tween.tween_property(_switch_camera, "global_transform", sky_dest_tf, pan_dur) \
		.set_trans(Tween.TRANS_SINE) \
		.set_ease(Tween.EASE_IN_OUT)

	# 3. Swoop down into target player's camera
	_tween.tween_property(_switch_camera, "global_transform", end_tf, 0.58) \
		.set_trans(Tween.TRANS_CUBIC) \
		.set_ease(Tween.EASE_OUT)

	_tween.finished.connect(_on_switch_tween_finished.bind(to_player), CONNECT_ONE_SHOT)


func _on_switch_tween_finished(to_player: PlayerController) -> void:
	if is_instance_valid(_switch_camera):
		_switch_camera.current = false
	is_switching = false
	if is_instance_valid(to_player):
		to_player.set_active_control(true)
		switch_completed.emit(to_player)


func _ensure_switch_camera() -> void:
	if is_instance_valid(_switch_camera):
		return
	var existing := get_node_or_null("SwitchCamera") as Camera3D
	if existing != null:
		_switch_camera = existing
		return
	_switch_camera = Camera3D.new()
	_switch_camera.name = "SwitchCamera"
	_switch_camera.fov = 68.0
	_switch_camera.near = 0.1
	_switch_camera.far = 420.0
	add_child(_switch_camera)
