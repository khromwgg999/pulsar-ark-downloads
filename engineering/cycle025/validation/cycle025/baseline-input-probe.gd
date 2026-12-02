extends SceneTree
const TACTICAL = preload("res://addons/pulsarark_visuals/tactical_view.gd")
var events: Array = []

func _init() -> void:
    call_deferred("run")

func touch(index: int, point: Vector2, pressed: bool, canceled: bool = false) -> InputEventScreenTouch:
    var event := InputEventScreenTouch.new()
    event.index=index
    event.position=point
    event.pressed=pressed
    event.canceled=canceled
    return event

func run() -> void:
    var view = TACTICAL.new()
    root.add_child(view)
    view.size=Vector2(1100,760)
    var snapshot: Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://snapshot.json"))
    await process_frame
    view.sync(snapshot,"",[])
    await process_frame
    view.cell_clicked.connect(func(cell):events.append(cell))
    var pixel: Vector2=view.camera.unproject_position(Vector3(5.5,0,5.5))*view.size/Vector2(view.viewport3d.size)
    view._gui_input(touch(0,pixel,true))
    view._gui_input(touch(0,pixel,false,true))
    var canceled_count := events.size()
    events.clear()
    view._gui_input(touch(7,pixel,false))
    var unknown_release_count := events.size()
    print("PULSAR_INPUT_BASELINE "+JSON.stringify({"canceled_touch_commands":canceled_count,"unknown_release_commands":unknown_release_count,"fixture":"authorized ruleset10 training snapshot","graphical_render":false}))
    view.queue_free()
    await process_frame
    quit(0)
