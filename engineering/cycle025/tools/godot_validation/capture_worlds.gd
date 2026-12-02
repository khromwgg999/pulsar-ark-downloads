extends SceneTree
## Actual Godot renderer captures only. Refuses headless/dummy rendering.
const TACTICAL = preload("res://addons/pulsarark_visuals/tactical_view.gd")

func _init() -> void:
    call_deferred("run")

func run() -> void:
    if DisplayServer.get_name()=="headless":
        push_error("Rendered captures require an actual graphical DISPLAY; headless is a dummy renderer.")
        quit(2)
        return
    var path := OS.get_environment("PULSAR_WORLDS_FIXTURE")
    var output := OS.get_environment("PULSAR_WORLDS_OUTPUT")
    var data: Variant=JSON.parse_string(FileAccess.get_file_as_string(path))
    if not data is Dictionary:
        push_error("Missing public capture fixtures")
        quit(1)
        return
    var view=TACTICAL.new()
    root.add_child(view)
    view.size=Vector2(1200,800)
    view.viewport3d.render_target_update_mode=SubViewport.UPDATE_ALWAYS
    await process_frame
    var files: Array=[]
    for capture in data.get("captures",[]):
        var snapshot: Dictionary=data[str(capture["source"])][int(capture["index"])]
        view.sync(snapshot,"",[])
        var focus: Array=capture["focus"]
        view.focus_on_cell(Vector2i(int(focus[0]),int(focus[1])),float(capture.get("span",34.0)))
        for index in range(4):await process_frame
        await RenderingServer.frame_post_draw
        var image: Image=view.viewport3d.get_texture().get_image()
        if image.is_empty():
            push_error("Renderer did not produce a viewport image")
            quit(1)
            return
        var target := output.path_join(str(capture["name"])+".png")
        if image.save_png(target)!=OK:
            push_error("Unable to save rendered image")
            quit(1)
            return
        files.append({"name":capture["name"],"file":target,"width":image.get_width(),"height":image.get_height()})
    print("PULSAR_WORLDS_CAPTURE_OK "+JSON.stringify({"renderer":RenderingServer.get_current_rendering_method(),"adapter":RenderingServer.get_video_adapter_name(),"display":DisplayServer.get_name(),"files":files,"prepared_public_fixtures":true}))
    quit(0)
