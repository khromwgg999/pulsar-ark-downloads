extends SceneTree
var ui
func _init():call_deferred("run")
func rectangle(control):
    var r=control.get_global_rect()
    return [r.position.x,r.position.y,r.size.x,r.size.y]
func run():
    ui=load("res://addons/pulsarark_visuals/operation_preview.gd").new()
    root.add_child(ui)
    ui.set_process(false)
    ui.connected=true
    ui.receive(HTTPRequest.RESULT_SUCCESS,200,PackedStringArray(),FileAccess.get_file_as_string("res://snapshot.json").to_utf8_buffer())
    var results=[]
    for extent in [Vector2(390,844),Vector2(844,390),Vector2(1280,720)]:
        ui.size=extent
        for i in range(6):await process_frame
        var side=ui.selection_label.get_parent().get_parent()
        var item={"viewport":[extent.x,extent.y],"ui":rectangle(ui),"board":rectangle(ui.board),"tactical":rectangle(ui.tactical),"scroll":rectangle(side),"resources":rectangle(ui.resources_label),"state_source":"public prepared ControlsValidationSession fixture"}
        item["horizontal_overflow"]=maxf(0.0,side.get_global_rect().end.x-extent.x)
        results.append(item)
    var file=FileAccess.open("res://../baseline-geometry.json",FileAccess.WRITE)
    file.store_string(JSON.stringify({"cycle":25,"display":DisplayServer.get_name(),"measurements":results},"  "))
    print("PULSAR_HUD_BASELINE "+JSON.stringify(results))
    quit()
