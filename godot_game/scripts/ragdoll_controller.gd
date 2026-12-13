class_name RagdollController
extends Node

## Activates realistic ragdoll physics on characters.
## Supports Mixamo-rigged Skeleton3D + PhysicalBoneSimulator3D (.glb assets)
## AND articulated RigidBody3D + ConeTwistJoint3D / PinJoint3D fallback rigs.

const MAX_ACTIVE_RAGDOLLS := 10

var _active_ragdolls: Array[Node3D] = []
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	_rng.randomize()


func activate_ragdoll(character_root: Node3D, impulse: Vector3) -> Node3D:
	if not is_instance_valid(character_root):
		return null

	var clamped_impulse := impulse
	if clamped_impulse.length() > 20.0:
		clamped_impulse = clamped_impulse.normalized() * 20.0

	# 1. Check for external rigged .glb Skeleton3D + PhysicalBoneSimulator3D
	var skeleton := _find_skeleton(character_root)
	if skeleton != null:
		var simulator := _find_physical_bone_simulator(skeleton)
		if simulator != null and _has_physical_bones(simulator):
			simulator.active = true
			simulator.physical_bones_start_simulation()
			_apply_impulse_to_physical_bones(simulator, clamped_impulse)
			return character_root
		if skeleton.has_method("physical_bones_start_simulation") and _has_physical_bones(skeleton):
			skeleton.call("physical_bones_start_simulation")
			_apply_impulse_to_physical_bones(skeleton, clamped_impulse)
			return character_root

	# 2. Procedural articulated RigidBody3D ragdoll rig
	var visual_root := character_root.find_child("VisualRoot", true, false) as Node3D
	if visual_root == null:
		visual_root = character_root

	var torso := visual_root.get_node_or_null("Torso") as Node3D
	var head := visual_root.get_node_or_null("Head") as Node3D
	var arm_l := visual_root.get_node_or_null("ArmL") as Node3D
	var arm_r := visual_root.get_node_or_null("ArmR") as Node3D
	var leg_l := visual_root.get_node_or_null("LegL") as Node3D
	var leg_r := visual_root.get_node_or_null("LegR") as Node3D

	if torso == null or head == null:
		# Unrigged external .glb fallback: hide visual and spawn generic articulated body
		visual_root.visible = false
		return _spawn_generic_fallback_ragdoll(character_root, clamped_impulse)

	# Hide original kinematic limbs (preserve metadata for player recovery)
	var hidden_nodes: Array[Node3D] = []
	for limb_var: Node3D in [torso, head, arm_l, arm_r, leg_l, leg_r]:
		var limb: Node3D = limb_var as Node3D
		if is_instance_valid(limb):
			limb.visible = false
			hidden_nodes.append(limb)

	var parent_host: Node = get_tree().current_scene
	if parent_host == null:
		parent_host = character_root.get_parent()
	if parent_host == null:
		parent_host = self

	var ragdoll_root := Node3D.new()
	ragdoll_root.name = "Ragdoll_%s_%d" % [character_root.name, Time.get_ticks_msec()]
	ragdoll_root.set_meta("source_character", character_root)
	ragdoll_root.set_meta("hidden_limbs", hidden_nodes)
	parent_host.add_child(ragdoll_root)

	# Build articulated RigidBody3D segments matching exact world transforms & materials
	var torso_rb := _create_limb_body(
		ragdoll_root, "RagTorso", torso,
		Vector3(0.0, 0.27, 0.0), _make_capsule_shape(0.16, 0.56), 28.0
	)
	var head_rb := _create_limb_body(
		ragdoll_root, "RagHead", head,
		Vector3(0.0, 0.11, 0.0), _make_sphere_shape(0.135), 5.5
	)
	var arm_l_rb := _create_limb_body(
		ragdoll_root, "RagArmL", arm_l,
		Vector3(0.0, -0.25, 0.0), _make_capsule_shape(0.055, 0.54), 4.0
	)
	var arm_r_rb := _create_limb_body(
		ragdoll_root, "RagArmR", arm_r,
		Vector3(0.0, -0.25, 0.0), _make_capsule_shape(0.055, 0.54), 4.0
	)
	var leg_l_rb := _create_limb_body(
		ragdoll_root, "RagLegL", leg_l,
		Vector3(0.0, -0.43, 0.0), _make_capsule_shape(0.078, 0.86), 9.0
	)
	var leg_r_rb := _create_limb_body(
		ragdoll_root, "RagLegR", leg_r,
		Vector3(0.0, -0.43, 0.0), _make_capsule_shape(0.078, 0.86), 9.0
	)

	# Connect joints after all RigidBody3D nodes are inside the SceneTree
	if head_rb != null:
		_add_cone_twist_joint(ragdoll_root, "NeckJoint", torso_rb, head_rb, head.global_position, 0.55, 0.45)
	if arm_l_rb != null and arm_l != null:
		_add_cone_twist_joint(ragdoll_root, "ShoulderLJoint", torso_rb, arm_l_rb, arm_l.global_position, 1.35, 0.85)
	if arm_r_rb != null and arm_r != null:
		_add_cone_twist_joint(ragdoll_root, "ShoulderRJoint", torso_rb, arm_r_rb, arm_r.global_position, 1.35, 0.85)
	if leg_l_rb != null and leg_l != null:
		_add_pin_joint(ragdoll_root, "HipLJoint", torso_rb, leg_l_rb, leg_l.global_position)
	if leg_r_rb != null and leg_r != null:
		_add_pin_joint(ragdoll_root, "HipRJoint", torso_rb, leg_r_rb, leg_r.global_position)

	# Apply realistic impact linear + angular impulse
	var hit_dir := clamped_impulse + Vector3(0.0, 1.6, 0.0)
	if torso_rb != null:
		torso_rb.apply_central_impulse(hit_dir * torso_rb.mass * 0.95)
		var spin := Vector3(
			_rng.randf_range(-4.5, 4.5),
			_rng.randf_range(-3.0, 3.0),
			_rng.randf_range(-4.5, 4.5)
		)
		torso_rb.apply_torque_impulse(spin * torso_rb.mass * 0.35)
	for limb_rb: RigidBody3D in [head_rb, arm_l_rb, arm_r_rb, leg_l_rb, leg_r_rb]:
		if limb_rb != null:
			var jitter := Vector3(_rng.randf_range(-1.2, 1.2), _rng.randf_range(0.0, 1.4), _rng.randf_range(-1.2, 1.2))
			limb_rb.apply_central_impulse((hit_dir * 0.72 + jitter) * limb_rb.mass)

	_register_ragdoll(ragdoll_root)
	return ragdoll_root


func restore_character(character_root: Node3D, ragdoll_node: Node3D = null) -> void:
	if is_instance_valid(ragdoll_node):
		if ragdoll_node.has_meta("hidden_limbs"):
			var limbs: Variant = ragdoll_node.get_meta("hidden_limbs")
			if limbs is Array:
				for limb in limbs:
					if is_instance_valid(limb):
						(limb as Node3D).visible = true
		_active_ragdolls.erase(ragdoll_node)
		ragdoll_node.queue_free()

	if is_instance_valid(character_root):
		var visual_root := character_root.find_child("VisualRoot", true, false) as Node3D
		if visual_root != null:
			visual_root.visible = true
			for part_name: String in ["Torso", "Head", "ArmL", "ArmR", "LegL", "LegR"]:
				var part := visual_root.get_node_or_null(part_name) as Node3D
				if part != null:
					part.visible = true


func _create_limb_body(
	ragdoll_root: Node3D,
	body_name: String,
	source_limb: Node3D,
	com_offset: Vector3,
	shape: Shape3D,
	mass_kg: float
) -> RigidBody3D:
	if not is_instance_valid(source_limb):
		return null

	var rb := RigidBody3D.new()
	rb.name = body_name
	rb.mass = mass_kg
	rb.collision_layer = 4
	rb.collision_mask = 1
	rb.linear_damp = 0.32
	rb.angular_damp = 0.65
	rb.continuous_cd = true

	var mat := PhysicsMaterial.new()
	mat.friction = 0.72
	mat.bounce = 0.08
	rb.physics_material_override = mat

	var world_tf := source_limb.global_transform
	rb.global_transform = Transform3D(world_tf.basis.orthonormalized(), world_tf * com_offset)

	var col := CollisionShape3D.new()
	col.shape = shape
	rb.add_child(col)

	# Clone visible meshes relative to center-of-mass so uniforms/caps/bags stay intact
	_clone_meshes_into_body(source_limb, rb, Transform3D(Basis.IDENTITY, -com_offset))

	ragdoll_root.add_child(rb)
	return rb


func _clone_meshes_into_body(node: Node, target_rb: RigidBody3D, rel_tf: Transform3D) -> void:
	for child in node.get_children():
		if not (child is Node3D):
			continue
		var c3d := child as Node3D
		if not c3d.visible:
			continue
		var next_tf := rel_tf * c3d.transform
		if c3d is MeshInstance3D:
			var src_mi := c3d as MeshInstance3D
			var dup_mi := MeshInstance3D.new()
			dup_mi.name = src_mi.name
			dup_mi.mesh = src_mi.mesh
			dup_mi.material_override = src_mi.material_override
			dup_mi.cast_shadow = src_mi.cast_shadow
			dup_mi.transform = next_tf
			target_rb.add_child(dup_mi)
		_clone_meshes_into_body(c3d, target_rb, next_tf)


func _add_cone_twist_joint(
	ragdoll_root: Node3D,
	joint_name: String,
	body_a: RigidBody3D,
	body_b: RigidBody3D,
	world_pos: Vector3,
	swing_span: float,
	twist_span: float
) -> void:
	if body_a == null or body_b == null:
		return
	var joint := ConeTwistJoint3D.new()
	joint.name = joint_name
	joint.global_position = world_pos
	joint.rotation_degrees = Vector3(0.0, 0.0, -90.0)
	joint.swing_span = swing_span
	joint.twist_span = twist_span
	joint.softness = 0.85
	joint.relaxation = 1.0
	joint.bias = 0.35
	joint.exclude_nodes_from_collision = true
	ragdoll_root.add_child(joint)
	joint.node_a = body_a.get_path()
	joint.node_b = body_b.get_path()


func _add_pin_joint(
	ragdoll_root: Node3D,
	joint_name: String,
	body_a: RigidBody3D,
	body_b: RigidBody3D,
	world_pos: Vector3
) -> void:
	if body_a == null or body_b == null:
		return
	var joint := PinJoint3D.new()
	joint.name = joint_name
	joint.global_position = world_pos
	joint.exclude_nodes_from_collision = true
	joint.set_param(PinJoint3D.PARAM_BIAS, 0.35)
	joint.set_param(PinJoint3D.PARAM_DAMPING, 1.0)
	joint.set_param(PinJoint3D.PARAM_IMPULSE_CLAMP, 0.0)
	ragdoll_root.add_child(joint)
	joint.node_a = body_a.get_path()
	joint.node_b = body_b.get_path()


func _spawn_generic_fallback_ragdoll(character_root: Node3D, impulse: Vector3) -> Node3D:
	var parent_host: Node = get_tree().current_scene
	if parent_host == null:
		parent_host = self

	var ragdoll_root := Node3D.new()
	ragdoll_root.name = "GenericRagdoll_%d" % Time.get_ticks_msec()
	ragdoll_root.set_meta("source_character", character_root)
	parent_host.add_child(ragdoll_root)

	var base_tf := character_root.global_transform
	var shirt_mat := StandardMaterial3D.new()
	shirt_mat.albedo_color = Color(0.28, 0.42, 0.58)
	var pants_mat := StandardMaterial3D.new()
	pants_mat.albedo_color = Color(0.14, 0.16, 0.20)
	var skin_mat := StandardMaterial3D.new()
	skin_mat.albedo_color = Color(0.62, 0.43, 0.31)

	var torso := _make_simple_body(ragdoll_root, "RagTorso", base_tf * Transform3D(Basis.IDENTITY, Vector3(0.0, 1.18, 0.0)), _make_capsule_shape(0.16, 0.54), _make_capsule_mesh(0.16, 0.54), shirt_mat, 28.0)
	var head := _make_simple_body(ragdoll_root, "RagHead", base_tf * Transform3D(Basis.IDENTITY, Vector3(0.0, 1.68, 0.0)), _make_sphere_shape(0.13), _make_sphere_mesh(0.13), skin_mat, 5.5)
	var leg_l := _make_simple_body(ragdoll_root, "RagLegL", base_tf * Transform3D(Basis.IDENTITY, Vector3(-0.10, 0.48, 0.0)), _make_capsule_shape(0.075, 0.84), _make_capsule_mesh(0.075, 0.84), pants_mat, 9.0)
	var leg_r := _make_simple_body(ragdoll_root, "RagLegR", base_tf * Transform3D(Basis.IDENTITY, Vector3(0.10, 0.48, 0.0)), _make_capsule_shape(0.075, 0.84), _make_capsule_mesh(0.075, 0.84), pants_mat, 9.0)

	_add_cone_twist_joint(ragdoll_root, "NeckJoint", torso, head, base_tf * Vector3(0.0, 1.54, 0.0), 0.55, 0.45)
	_add_pin_joint(ragdoll_root, "HipLJoint", torso, leg_l, base_tf * Vector3(-0.10, 0.90, 0.0))
	_add_pin_joint(ragdoll_root, "HipRJoint", torso, leg_r, base_tf * Vector3(0.10, 0.90, 0.0))

	torso.apply_central_impulse((impulse + Vector3(0.0, 1.5, 0.0)) * torso.mass)
	_register_ragdoll(ragdoll_root)
	return ragdoll_root


func _make_simple_body(
	parent: Node3D,
	bname: String,
	xform: Transform3D,
	shape: Shape3D,
	mesh: Mesh,
	mat: Material,
	mass_kg: float
) -> RigidBody3D:
	var rb := RigidBody3D.new()
	rb.name = bname
	rb.mass = mass_kg
	rb.collision_layer = 4
	rb.collision_mask = 1
	rb.continuous_cd = true
	rb.global_transform = xform
	var col := CollisionShape3D.new()
	col.shape = shape
	rb.add_child(col)
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = mat
	rb.add_child(mi)
	parent.add_child(rb)
	return rb


func _register_ragdoll(ragdoll_root: Node3D) -> void:
	_active_ragdolls.append(ragdoll_root)
	while _active_ragdolls.size() > MAX_ACTIVE_RAGDOLLS:
		var oldest := _active_ragdolls.pop_front() as Node3D
		if is_instance_valid(oldest):
			oldest.queue_free()


func _find_skeleton(node: Node) -> Skeleton3D:
	if node is Skeleton3D:
		return node as Skeleton3D
	for child in node.get_children():
		var sk := _find_skeleton(child)
		if sk != null:
			return sk
	return null


func _find_physical_bone_simulator(node: Node) -> PhysicalBoneSimulator3D:
	if node is PhysicalBoneSimulator3D:
		return node as PhysicalBoneSimulator3D
	for child in node.get_children():
		var sim := _find_physical_bone_simulator(child)
		if sim != null:
			return sim
	return null


func _has_physical_bones(node: Node) -> bool:
	for child in node.get_children():
		if child is PhysicalBone3D:
			return true
		if _has_physical_bones(child):
			return true
	return false


func _apply_impulse_to_physical_bones(node: Node, impulse: Vector3) -> void:
	for child in node.get_children():
		if child is PhysicalBone3D:
			var pb := child as PhysicalBone3D
			pb.apply_central_impulse((impulse + Vector3(0.0, 1.2, 0.0)) * maxf(pb.mass, 1.0) * 0.55)
		_apply_impulse_to_physical_bones(child, impulse)


func _make_capsule_shape(radius: float, height: float) -> CapsuleShape3D:
	var c := CapsuleShape3D.new()
	c.radius = radius
	c.height = maxf(height, radius * 2.04)
	return c


func _make_sphere_shape(radius: float) -> SphereShape3D:
	var s := SphereShape3D.new()
	s.radius = radius
	return s


func _make_capsule_mesh(radius: float, height: float) -> CapsuleMesh:
	var c := CapsuleMesh.new()
	c.radius = radius
	c.height = maxf(height, radius * 2.04)
	return c


func _make_sphere_mesh(radius: float) -> SphereMesh:
	var s := SphereMesh.new()
	s.radius = radius
	s.height = radius * 2.0
	return s
