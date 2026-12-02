extends Node3D
## Isolated visual test scene. It does not replace any gameplay or camera logic.
@export var planet_shader: Shader
@export var atmosphere_shader: Shader
@export var pulsar_shader: Shader
@export var ring_shader: Shader
@export var nebula_shader: Shader
@export var nebula_mask: Texture2D
@export var ark_high: PackedScene
@export var ark_low: PackedScene
var camera: Camera3D
var pulsar_material: ShaderMaterial
var lod0: Node3D
var lod1: Node3D
var angle: float = 0.3
var distance: float = 10.0
var phase: float = 0.0
var drag_active: bool = false
var ark_anchor: Node3D

func sphere(radius: float, segments: int) -> SphereMesh:
    var result := SphereMesh.new()
    result.radius = radius
    result.height = radius * 2.0
    result.radial_segments = segments
    result.rings = maxi(8, int(segments / 2.0))
    return result

func material_for(source: Shader) -> ShaderMaterial:
    var result := ShaderMaterial.new()
    result.shader = source
    return result

func display_mesh(mesh: Mesh, surface: Material, center: Vector3) -> MeshInstance3D:
    var node := MeshInstance3D.new()
    node.mesh = mesh
    node.material_override = surface
    add_child(node)
    node.position = center
    return node

func _ready() -> void:
    var star_direction := Vector3(1.0, 0.35, 0.5).normalized()
    var env := Environment.new()
    env.background_mode = Environment.BG_COLOR
    env.background_color = Color(0.008, 0.012, 0.03)
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color(0.12, 0.18, 0.30)
    env.ambient_light_energy = 0.2
    var world_env := WorldEnvironment.new()
    world_env.environment = env
    add_child(world_env)
    var sun := DirectionalLight3D.new()
    sun.light_energy = 2.0
    add_child(sun)
    sun.position = star_direction * 10.0
    sun.look_at(Vector3.ZERO)
    var body := material_for(planet_shader)
    display_mesh(sphere(1.0, 48), body, Vector3.ZERO)
    var atm := material_for(atmosphere_shader)
    atm.set_shader_parameter("star_direction_world", star_direction)
    display_mesh(sphere(1.035, 48), atm, Vector3.ZERO)
    var ring := PlaneMesh.new()
    ring.size = Vector2(4.2, 4.2)
    var rm := material_for(ring_shader)
    rm.set_shader_parameter("star_direction_local", star_direction)
    display_mesh(ring, rm, Vector3.ZERO)
    pulsar_material = material_for(pulsar_shader)
    display_mesh(sphere(0.42, 32), pulsar_material, Vector3(-3.1, 0.4, -1.6))
    if nebula_mask != null:
        var quad := QuadMesh.new()
        quad.size = Vector2(16.0, 16.0)
        var nm := material_for(nebula_shader)
        nm.set_shader_parameter("cloud_texture", nebula_mask)
        display_mesh(quad, nm, Vector3(0, 0, -6.0))
    ark_anchor = Node3D.new()
    add_child(ark_anchor)
    ark_anchor.position = Vector3(2.4, 0.6, 0.0)
    if ark_high != null and ark_low != null:
        lod0 = ark_high.instantiate() as Node3D
        lod1 = ark_low.instantiate() as Node3D
        ark_anchor.add_child(lod0)
        ark_anchor.add_child(lod1)
        lod0.scale = Vector3.ONE * 0.008
        lod1.scale = lod0.scale
        lod1.hide()
    camera = Camera3D.new()
    camera.far = 100.0
    camera.near = 0.05
    add_child(camera)
    camera.make_current()
    update_camera()

func update_camera() -> void:
    if camera == null:
        return
    camera.position = Vector3(sin(angle)*distance, distance*0.35, cos(angle)*distance)
    camera.look_at(Vector3.ZERO)
    if lod0 != null and lod1 != null:
        var d := camera.position.distance_to(ark_anchor.position)
        if d > 15.0:
            lod0.hide()
            lod1.show()
        elif d < 12.0:
            lod1.hide()
            lod0.show()

func _process(delta: float) -> void:
    phase = fposmod(phase + delta * 0.9, TAU)
    if pulsar_material != null:
        pulsar_material.set_shader_parameter("phase", phase)
    if ark_anchor != null:
        ark_anchor.rotation.y = fposmod(ark_anchor.rotation.y + delta * 0.45, TAU)

func _unhandled_input(event: InputEvent) -> void:
    if event is InputEventMouseButton:
        if event.button_index == MOUSE_BUTTON_LEFT:
            drag_active = event.pressed
        elif event.pressed and event.button_index == MOUSE_BUTTON_WHEEL_UP:
            distance = maxf(4.5, distance * 0.9)
        elif event.pressed and event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
            distance = minf(22.0, distance * 1.1)
    elif event is InputEventMouseMotion and drag_active:
        angle -= event.relative.x * 0.006
    elif event is InputEventScreenDrag and event.index == 0:
        angle -= event.relative.x * 0.006
    else:
        return
    update_camera()
