extends Node3D
## Isolated visual gallery: original procedural meshes and per-body profiles.
## Copy pulsarark_visuals under res://addons/; no production game changes.
const TERRAIN = preload("res://addons/pulsarark_visuals/celestial_terrain.gdshader")
const GAS = preload("res://addons/pulsarark_visuals/gas_bands.gdshader")
const STAR = preload("res://addons/pulsarark_visuals/stellar_plasma.gdshader")
const DISC = preload("res://addons/pulsarark_visuals/accretion_disc.gdshader")
const ATM = preload("res://addons/pulsarark_visuals/atmosphere_rim.gdshader")
const PROFILES = "res://addons/pulsarark_visuals/celestial_examples.json"
var bodies: Array[Node3D] = []
var camera: Camera3D
var yaw: float = 0.0
var zoom: float = 15.0
var focus: Vector3 = Vector3.ZERO
var mode_names := {"rocky":0,"ice":1,"ocean":2,"volcanic":3,"asteroid":4,"moon":4,"comet":1}

func rgb(values: Array) -> Color:
    return Color(float(values[0]),float(values[1]),float(values[2]),1.0)

func surface(shader: Shader) -> ShaderMaterial:
    var m := ShaderMaterial.new()
    m.shader = shader
    return m

func mesh_node(parent: Node3D, mesh: Mesh, m: Material, p: Vector3 = Vector3.ZERO) -> MeshInstance3D:
    var n := MeshInstance3D.new()
    n.mesh = mesh
    n.material_override = m
    parent.add_child(n)
    n.position = p
    return n

func sphere(radius: float) -> SphereMesh:
    var s := SphereMesh.new()
    s.radius = radius
    s.height = radius*2.0
    s.radial_segments = 48
    s.rings = 24
    return s

func create_body(data: Dictionary, pos: Vector3) -> void:
    var kind := str(data["family"])
    var profile: Dictionary = data["material"]
    var anchor := Node3D.new()
    add_child(anchor)
    anchor.position = pos
    var root := Node3D.new()
    anchor.add_child(root)
    bodies.append(root)
    var m: ShaderMaterial
    var seed_value := float(int(profile["noise_seed"]) % 100003)*0.013
    var body_radius := 0.70
    if kind == "black_hole":
        var dark := StandardMaterial3D.new()
        dark.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        dark.albedo_color = Color.BLACK
        mesh_node(root,sphere(0.48),dark)
        var disk := PlaneMesh.new()
        disk.size = Vector2(3.24,3.24)
        m=surface(DISC)
        m.set_shader_parameter("body_seed",seed_value)
        var ring := mesh_node(root,disk,m)
        ring.rotation.z = 0.24
    else:
        if kind == "gas":
            m=surface(GAS)
            m.set_shader_parameter("band_count",float(profile["bands"]))
            body_radius=0.86
        elif kind in ["star","pulsar","magnetar"]:
            m=surface(STAR)
            m.set_shader_parameter("compact_mode",1 if kind=="pulsar" else (2 if kind=="magnetar" else 0))
            body_radius=0.43 if kind!="star" else 0.9
            m.set_shader_parameter("brightness",minf(1.65,float(profile["emission"])))
        else:
            m=surface(TERRAIN)
            m.set_shader_parameter("surface_mode",int(mode_names.get(kind,0)))
            m.set_shader_parameter("roughness_value",float(profile["roughness"]))
        m.set_shader_parameter("base_color",rgb(profile["base"]))
        m.set_shader_parameter("detail_color",rgb(profile["accent"]))
        m.set_shader_parameter("body_seed",seed_value)
        var body := mesh_node(root,sphere(body_radius),m)
        if kind in ["asteroid","comet","moon"]:
            body.scale = Vector3(1.0,0.84,0.72) if kind != "moon" else Vector3.ONE
        if kind in ["gas","ocean","rocky"]:
            var atmo := surface(ATM)
            atmo.set_shader_parameter("star_direction_world",Vector3(1,1,0.5).normalized())
            mesh_node(root,sphere(body_radius*1.04),atmo)
        # Beam geometry is an artistic visible representation, not a physical
        # optical laser; no rapid flashing in this preview.
        if kind == "pulsar":
            var beam := StandardMaterial3D.new()
            beam.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
            beam.albedo_color=Color(0.45,0.75,1.0)
            for sign_value in [-1,1]:
                var cone := CylinderMesh.new()
                cone.top_radius=0.02
                cone.bottom_radius=0.13
                cone.height=1.15
                cone.radial_segments=12
                var b := mesh_node(root,cone,beam,Vector3(0.24*sign_value,0.94*sign_value,0))
                b.rotation.z=-0.25 if sign_value==1 else PI-0.25
    var label := Label3D.new()
    label.text = kind.to_upper()+"\n"+str(data["operations"]).to_upper()
    label.font_size=42
    label.pixel_size=0.006
    label.modulate=Color(0.66,0.87,1.0)
    label.billboard=BaseMaterial3D.BILLBOARD_ENABLED
    anchor.add_child(label)
    label.position=Vector3(0,-1.18,0)

func _ready() -> void:
    var env := Environment.new()
    env.background_mode=Environment.BG_COLOR
    env.background_color=Color(0.008,0.013,0.032)
    env.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color=Color(0.25,0.31,0.43)
    env.ambient_light_energy=0.28
    var world_env := WorldEnvironment.new()
    world_env.environment=env
    add_child(world_env)
    var sun := DirectionalLight3D.new()
    add_child(sun)
    sun.rotation_degrees=Vector3(-35,-35,0)
    sun.light_energy=2.1
    var file := FileAccess.open(PROFILES,FileAccess.READ)
    if file==null:
        push_error("Missing celestial examples")
        return
    var parsed: Variant = JSON.parse_string(file.get_as_text())
    if not parsed is Array:
        push_error("Invalid celestial examples")
        return
    for i in range(parsed.size()):
        if parsed[i] is Dictionary:
            create_body(parsed[i],Vector3((i%4-1.5)*3.45,(1.0-floorf(float(i)/4.0))*3.05,0))
    camera=Camera3D.new()
    camera.projection=Camera3D.PROJECTION_ORTHOGONAL
    camera.size=11.2
    add_child(camera)
    camera.make_current()
    update_camera()

func update_camera() -> void:
    if camera==null:return
    camera.position=focus+Vector3(sin(yaw)*zoom,0,cos(yaw)*zoom)
    camera.look_at(focus)

func _process(delta: float) -> void:
    for i in range(bodies.size()):
        bodies[i].rotation.y=fposmod(bodies[i].rotation.y+delta*(0.08+float(i%3)*0.03),TAU)

func _unhandled_input(event: InputEvent) -> void:
    if camera==null:return
    if event is InputEventMouseMotion and (event.button_mask & MOUSE_BUTTON_MASK_LEFT)!=0:
        yaw=clampf(yaw-event.relative.x*0.004,-0.5,0.5)
    elif event is InputEventScreenDrag:
        yaw=clampf(yaw-event.relative.x*0.004,-0.5,0.5)
    elif event is InputEventMouseButton and event.pressed:
        if event.button_index==MOUSE_BUTTON_WHEEL_UP:camera.size=maxf(5.0,camera.size*0.92)
        elif event.button_index==MOUSE_BUTTON_WHEEL_DOWN:camera.size=minf(19.0,camera.size*1.08)
    update_camera()
