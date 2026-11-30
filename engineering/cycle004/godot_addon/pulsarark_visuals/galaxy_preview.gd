extends Node3D
## Offline synthetic star map, only for validating visual data import.
@export var catalog_path: String = "res://addons/pulsarark_visuals/demo_galaxy.json"
const MIN_GALAXY_SYSTEMS := 300
const COLORS := {"M":Color(1.0,0.42,0.25), "K":Color(1.0,0.67,0.36), "G":Color(1.0,0.91,0.65), "F":Color(0.83,0.92,1.0), "A":Color(0.47,0.72,1.0)}

func _ready() -> void:
    if not FileAccess.file_exists(catalog_path):
        push_error("Preview catalog is missing")
        return
    var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(catalog_path))
    if not parsed is Dictionary or parsed.get("version") != 1 or not parsed.get("systems") is Array:
        push_error("Unsupported preview catalog")
        return
    var records: Array = parsed["systems"]
    if records.size() < MIN_GALAXY_SYSTEMS or records.size() > 10000:
        push_error("Preview catalog requires 300–10000 systems")
        return
    var instances := MultiMesh.new()
    instances.transform_format = MultiMesh.TRANSFORM_3D
    instances.use_colors = true
    var star := SphereMesh.new()
    star.radius = 0.15
    star.height = 0.30
    star.radial_segments = 8
    star.rings = 4
    var surface := StandardMaterial3D.new()
    surface.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
    surface.vertex_color_use_as_albedo = true
    star.material = surface
    instances.mesh = star
    instances.instance_count = records.size()
    for i in range(records.size()):
        var record: Dictionary = records[i]
        var p: Array = record["position"]
        var at := Vector3(float(p[0]), float(p[1]), float(p[2])) * 0.003
        var size := clampf(float(record["star_mass_milli_solar"]) / 900.0, 0.6, 1.9)
        instances.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * size), at))
        instances.set_instance_color(i, COLORS.get(record["spectral_class"], Color.WHITE))
    var visual := MultiMeshInstance3D.new()
    visual.multimesh = instances
    add_child(visual)
    var env := Environment.new()
    env.background_mode = Environment.BG_COLOR
    env.background_color = Color(0.005,0.009,0.022)
    var w := WorldEnvironment.new()
    w.environment = env
    add_child(w)
    var camera := Camera3D.new()
    camera.projection = Camera3D.PROJECTION_ORTHOGONAL
    camera.size = 93.0
    camera.far = 300.0
    add_child(camera)
    camera.position = Vector3(75, 65, 75)
    camera.look_at(Vector3.ZERO)
    camera.make_current()
