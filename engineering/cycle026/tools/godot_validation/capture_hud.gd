extends SceneTree
## Raw frames from the actual graphical Godot renderer; no headless mock images.
const HUD = preload("res://addons/pulsarark_visuals/operation_preview.gd")

func _init() -> void:
    call_deferred("run")

func fail(message: String) -> void:
    push_error(message)
    quit(1)

func control_rect(control: Control) -> Array:
    var rectangle := control.get_global_rect()
    return [rectangle.position.x, rectangle.position.y, rectangle.size.x, rectangle.size.y]

func sample_colors(image: Image) -> int:
    var colors: Dictionary={}
    for y in range(64):
        for x in range(64):
            var point:=Vector2i(mini(image.get_width()-1,x*image.get_width()/64),
                               mini(image.get_height()-1,y*image.get_height()/64))
            colors[image.get_pixelv(point).to_rgba32()]=true
    return colors.size()

func run() -> void:
    if DisplayServer.get_name().to_lower()=="headless":
        print("PULSAR_HUD_CAPTURE_REFUSED "+JSON.stringify({"reason":"headless_display", "images_created":false}))
        quit(2)
        return
    var renderer:=RenderingServer.get_current_rendering_method()
    var adapter:=RenderingServer.get_video_adapter_name()
    if renderer.is_empty() or renderer.to_lower().contains("dummy") or adapter.to_lower().contains("dummy"):
        print("PULSAR_HUD_CAPTURE_REFUSED "+JSON.stringify({"reason":"dummy_renderer", "images_created":false}))
        quit(2)
        return
    var fixture_path:=OS.get_environment("PULSAR_HUD_FIXTURE")
    var output:=OS.get_environment("PULSAR_HUD_OUTPUT")
    var data: Variant=JSON.parse_string(FileAccess.get_file_as_string(fixture_path))
    if not data is Dictionary or output.is_empty() or not data.get("captures") is Array:
        fail("Missing public HUD capture fixtures or output directory")
        return
    root.content_scale_mode=Window.CONTENT_SCALE_MODE_DISABLED
    root.content_scale_size=Vector2i.ZERO
    root.content_scale_factor=1.0
    var files: Array=[]
    for capture in data["captures"]:
        var dimensions: Array=capture["size"]
        var extent:=Vector2i(int(dimensions[0]),int(dimensions[1]))
        root.size=extent
        var ui=HUD.new()
        root.add_child(ui)
        ui.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
        # Offline public-state presentation: no polling, credentials or endpoints.
        ui.set_process(false)
        ui.connected=true
        var terminal: bool=bool(capture.get("terminal",false))
        var snapshot: Dictionary=data["terminal" if terminal else "active"]
        ui.receive(HTTPRequest.RESULT_SUCCESS,200,PackedStringArray(),JSON.stringify(snapshot).to_utf8_buffer())
        if not terminal:
            ui.apply_box_selection(data["selected_ids"],false)
            ui.save_army_group(1)
            ui.tactical.focus_on_cell(Vector2i(81,81),22.0)
        else:
            ui.tactical.focus_on_cell(Vector2i(3,3),24.0)
        ui.set_hud_text_scale(float(capture.get("text_scale",1.0)))
        if capture.has("safe_area"):
            var safe: Array=capture["safe_area"]
            ui.set_safe_area_override(Rect2(float(safe[0]),float(safe[1]),float(safe[2]),float(safe[3])))
        ui.set_hud_tab(str(capture["tab"]))
        ui.status_label.text="Подготовленный публичный снимок · проверка интерфейса"
        ui.update_hud_layout()
        ui.tactical.viewport3d.render_target_update_mode=SubViewport.UPDATE_ALWAYS
        for frame in range(12):await process_frame
        await RenderingServer.frame_post_draw
        var image: Image=root.get_texture().get_image()
        if image.is_empty() or image.get_size()!=extent:
            fail("Renderer did not produce the requested HUD viewport size")
            return
        var colors:=sample_colors(image)
        if colors<8:
            fail("Viewport image is blank or unexpectedly uniform")
            return
        var filename:=str(capture["name"])+".png"
        if image.save_png(output.path_join(filename))!=OK:
            fail("Unable to save raw HUD frame")
            return
        files.append({"name":capture["name"],"file":filename,
            "width":image.get_width(),"height":image.get_height(),"sampled_colors":colors,
            "tab":capture["tab"],"text_scale":capture.get("text_scale",1.0),
            "safe_area_override":capture.get("safe_area",null),"terminal":terminal,
            "map_rect":control_rect(ui.tactical),"deck_rect":control_rect(ui.hud_deck),
            "scroll_rect":control_rect(ui.hud_scroll),"prepared_public_fixture":true})
        ui.queue_free()
        await process_frame
    print("PULSAR_HUD_CAPTURE_OK "+JSON.stringify({"renderer":renderer,"adapter":adapter,
        "display":DisplayServer.get_name(),"files":files,"scope":data.get("scope",""),
        "real_viewport_frames":true,"android_verified":false,"visual_acceptance":false}))
    quit(0)
