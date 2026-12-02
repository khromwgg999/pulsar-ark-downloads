extends SceneTree
## Native scene contract over explicit public prepared fixtures; this is not a paid match.
const TACTICAL = preload("res://addons/pulsarark_visuals/tactical_view.gd")
var view
var failures: Array[String] = []

func check(condition: bool, message: String) -> bool:
    if not condition:
        failures.append(message)
        push_error(message)
    return condition

func _init() -> void:
    call_deferred("run")

func run() -> void:
    var path := OS.get_environment("PULSAR_WORLDS_FIXTURE")
    var data: Variant=JSON.parse_string(FileAccess.get_file_as_string(path))
    if not check(data is Dictionary and data.get("maps") is Array,"Missing public world fixtures"):
        quit(1)
        return
    view=TACTICAL.new()
    root.add_child(view)
    view.size=Vector2(1100,760)
    await process_frame
    var profiles: Array=[]
    var summaries: Array=[]
    var previous_layer: Node=null
    for snapshot in data["maps"]:
        view.sync(snapshot,"",[])
        await process_frame
        var surface: Dictionary=snapshot["surface"]
        var n: int=int(snapshot["size"])
        check(view.detailed_map,"Detailed map was not enabled")
        check(view.surface_layer.surface_digest==surface["digest"],"Surface identity mismatch")
        check(int(view.surface_stats.get("ground_chunks",0))==int(ceil(float(n)/16.0))*int(ceil(float(n)/16.0)),"Ground did not use bounded chunks")
        check(int(view.surface_stats.get("props",0))==surface["props"].size(),"Static props were dropped")
        if not surface["props"].is_empty():check(int(view.surface_stats.get("prop_batches",0))>0,"Instanced prop assets did not load")
        var ground_vertices: int=0
        for child in view.surface_layer.get_children():
            if child is MeshInstance3D and str(child.name).begins_with("Ground_"):
                for surface_index in range(child.mesh.get_surface_count()):
                    var arrays: Array=child.mesh.surface_get_arrays(surface_index)
                    ground_vertices+=arrays[Mesh.ARRAY_VERTEX].size()
                    check(arrays[Mesh.ARRAY_TANGENT].size()==arrays[Mesh.ARRAY_VERTEX].size()*4,"Terrain lacks the tangent basis for normal textures")
            if child is MultiMeshInstance3D:
                check(child.multimesh.custom_aabb.position==Vector3(-4,-1,-4),"Prop bounds are not local to their chunk")
                for instance_index in range(child.multimesh.instance_count):
                    var local_position: Vector3=child.multimesh.get_instance_transform(instance_index).origin
                    check(local_position.x>=0 and local_position.x<=32 and local_position.z>=0 and local_position.z<=32,"Prop transform escaped its local chunk")
        check(ground_vertices==n*n*6,"Terrain mesh omitted authoritative cells")
        if previous_layer!=null:check(not is_instance_valid(previous_layer),"Prior world layer survived replacement")
        previous_layer=view.surface_layer
        var source_ids: Array=[]
        for entity in snapshot.get("entities",[]):source_ids.append(str(entity["id"]))
        check(view.nodes.size()==source_ids.size(),"Dynamic model count diverged from public entities")
        for id in view.nodes:check(id in source_ids,"Renderer invented a hidden entity")
        var layer_id: int=view.surface_layer.get_instance_id()
        var later: Dictionary=snapshot.duplicate(true)
        later["tick"]=int(later.get("tick",0))+1
        view.sync(later,"",[])
        check(view.surface_layer.get_instance_id()==layer_id,"A tick-only update rebuilt static terrain")
        var focus := Vector2i(n/2,n/2)
        view.focus_on_cell(focus,24.0)
        check(view.camera_focus.distance_to(Vector2(focus)+Vector2(0.5,0.5))<0.01,"Cell focus failed")
        var before: float=view.camera_span
        view.zoom_by(0.8)
        check(view.camera_span<before,"Zoom did not change the camera span")
        view.pan_pixels(Vector2(120,30))
        check(view.camera_bounds().has_area(),"Camera bounds are empty")
        view.reset_view()
        check(view.camera_span<=34.0,"Large maps were framed as unreadable full-map miniatures")
        profiles.append(surface["profile_id"])
        summaries.append({"profile":surface["profile_id"],"size":n,"stats":view.surface_stats.duplicate(true)})
    var roles: Array=["hq","generator","refinery","factory","scout","rover","harvester","warden"]
    var loaded_models: int=0
    for snapshot in data.get("factions",[]):
        view.sync(snapshot,"",[])
        await process_frame
        for info in snapshot["entities"]:
            var node: Node=view.nodes[str(info["id"])]
            check(node.has_node("FactionModel"),"Missing distinct faction-role asset: "+str(info.get("faction"))+"/"+str(info["kind"]))
            check(node.get_meta("faction")==info["faction"],"Faction model identity differs")
            check(info["kind"] in roles,"Unknown role in faction fixture")
            loaded_models+=1
    if data.get("legacy") is Dictionary:
        view.sync(data["legacy"],"",[])
        await process_frame
        check(not view.detailed_map,"Legacy snapshot retained the new surface")
        check(is_equal_approx(view.camera.size,float(data["legacy"]["size"])*1.12),"Legacy camera framing changed")
    if not failures.is_empty():
        print("PULSAR_WORLDS_SMOKE_FAILED "+JSON.stringify(failures))
        quit(1)
        return
    print("PULSAR_WORLDS_SMOKE_OK "+JSON.stringify({"profiles":profiles,"maps":summaries,"faction_role_models_loaded":loaded_models,"camera_pan_zoom_focus":true,"terrain_normal_tangents":true,"local_multimesh_bounds":true,"static_cache_retained":true,"world_replacement_freed_previous_layer":true,"only_public_entities":true,"legacy_fallback":true,"rendered_pixels_verified":false}))
    quit(0)
