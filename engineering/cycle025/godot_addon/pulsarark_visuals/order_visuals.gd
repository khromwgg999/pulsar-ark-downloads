extends Node3D
## Bounded directions to accepted destinations, not a locally predicted path.
## Only the observer's selected mobile units can contribute an order.
const FEEDBACK = preload("res://addons/pulsarark_visuals/order_feedback.gd")
const LIMIT: int = 8
const HEIGHT: float = 0.13
const SHORT_LABELS := {"move":"ИДТИ", "attack_move":"БОЙ", "investigate":"РАЗВЕДКА",
    "attack":"ЦЕЛЬ", "harvest":"РУДА", "return":"ДОСТАВКА", "stop":"СТОП", "hold":"ДЕРЖАТЬ"}
var routes: Array[Dictionary] = []
var _key: String = ""
var _lines: Array[MeshInstance3D] = []
var _labels: Array[Label3D] = []

func _ready() -> void:
    var material := StandardMaterial3D.new()
    material.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
    material.vertex_color_use_as_albedo=true
    for index in range(LIMIT):
        var line := MeshInstance3D.new()
        line.name="AcceptedOrderDirection%d" % index
        line.material_override=material
        line.cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
        line.hide()
        add_child(line)
        _lines.append(line)
        var label := Label3D.new()
        label.name="AcceptedOrderLabel%d" % index
        label.font_size=24
        label.pixel_size=0.009
        label.outline_size=5
        label.no_depth_test=false
        label.billboard=BaseMaterial3D.BILLBOARD_ENABLED
        label.hide()
        add_child(label)
        _labels.append(label)

func reset() -> void:
    routes.clear()
    _key=""
    for line in _lines:
        line.hide()
        line.mesh=null
    for label in _labels:
        label.hide()
        label.text=""

func _point(cell: Array) -> Vector3:
    return Vector3(float(cell[0])+0.5,HEIGHT,float(cell[1])+0.5)

func _segment(mesh: ImmediateMesh, start: Vector3, finish: Vector3, tint: Color) -> void:
    mesh.surface_set_color(tint)
    mesh.surface_add_vertex(start)
    mesh.surface_set_color(tint)
    mesh.surface_add_vertex(finish)

func sync(snapshot: Dictionary, selected_ids: Array) -> void:
    var accepted: Array[Dictionary]=FEEDBACK.describe(snapshot,selected_ids)
    var key: String=JSON.stringify(accepted)
    if key==_key:return
    _key=key
    routes=accepted
    for index in range(_lines.size()):
        var line: MeshInstance3D=_lines[index]
        var label: Label3D=_labels[index]
        if index>=routes.size():
            line.hide()
            line.mesh=null
            label.hide()
            label.text=""
            continue
        var order: Dictionary=routes[index]
        var start := _point(order["pos"])
        var destination := _point(order["target"])
        var kind: String=str(order["kind"])
        var tint := Color("ffbc55") if kind=="investigate" else (Color("ff7063") if kind in ["attack","attack_move"] else Color("61e5f5"))
        var mesh := ImmediateMesh.new()
        mesh.surface_begin(Mesh.PRIMITIVE_LINES)
        var length: float=start.distance_to(destination)
        if length>0.01:
            var count: int=clampi(int(ceil(length/0.7)),1,48)
            for part in range(count):
                var a: float=float(part)/float(count)
                var b: float=minf(1.0,a+0.55/float(count))
                _segment(mesh,start.lerp(destination,a),start.lerp(destination,b),tint)
            var direction := (destination-start).normalized()
            var normal := Vector3(-direction.z,0,direction.x)
            _segment(mesh,destination,destination-direction*0.45+normal*0.22,tint)
            _segment(mesh,destination,destination-direction*0.45-normal*0.22,tint)
        var corners := [Vector3(-0.28,0,-0.28),Vector3(0.28,0,-0.28),Vector3(0.28,0,0.28),Vector3(-0.28,0,0.28)]
        for corner in range(4):
            _segment(mesh,destination+corners[corner],destination+corners[(corner+1)%4],tint)
        mesh.surface_end()
        line.mesh=mesh
        line.show()
        label.text=str(SHORT_LABELS.get(kind,"ЦЕЛЬ"))
        label.modulate=tint
        label.position=destination+Vector3(0,0.5,0)
        label.show()
