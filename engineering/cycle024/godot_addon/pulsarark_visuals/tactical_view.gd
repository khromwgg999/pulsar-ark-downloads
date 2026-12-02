extends SubViewportContainer
## Read-only 3D view of the same authorized RTS snapshot as the 2D command map.
## Ground picking emits a grid cell; it never changes gameplay state locally.
signal cell_clicked(cell: Vector2i)
signal camera_changed(bounds: Rect2)
const TERRAIN_VIEW = preload("res://addons/pulsarark_visuals/terrain_view.gd")
const FACTIONS := ["ark","meridian","concord","frontier","mycel"]
const WORLD_ROLES := ["hq","generator","refinery","factory","scout","rover","harvester","warden"]
const WORLD_ASSET_ROOT := "res://addons/pulsarark_visuals/assets/worlds/"
const ASSETS := {
    "scout":preload("res://addons/pulsarark_visuals/assets/pa_scout.glb"),
    "harvester":preload("res://addons/pulsarark_visuals/assets/pa_harvester.glb"),
    "warden":preload("res://addons/pulsarark_visuals/assets/pa_warden.glb"),
    "rover":preload("res://addons/pulsarark_visuals/assets/pa_scout.glb")
}
var viewport3d: SubViewport
var world: Node3D
var ground: Node3D
var dynamic: Node3D
var memory_layer: Node3D
var camera: Camera3D
var nodes: Dictionary = {}
var contact_nodes: Dictionary = {}
var map_size: int = 0
var map_key: String = ""
var selected_marker: MeshInstance3D
var selection_frame: Node3D
var rally_marker: MeshInstance3D
var rally_line: MeshInstance3D
var objective_marker: MeshInstance3D
var objective_tiles: Array[MeshInstance3D] = []
var capture_tiles: Array[MeshInstance3D] = []
var group_markers: Array[MeshInstance3D] = []
var cyan: StandardMaterial3D
var red: StandardMaterial3D
var dark: StandardMaterial3D
var gold: StandardMaterial3D
var memory_material: StandardMaterial3D
var detailed_map: bool = false
var surface_layer: Node3D
var surface_stats: Dictionary = {}
var camera_focus := Vector2.ZERO
var default_focus := Vector2.ZERO
var camera_span: float = 34.0
var dragging_camera: bool = false
var touches: Dictionary = {}
var touch_start := Vector2.ZERO
var touch_moved: bool = false
var touch_distance: float = 0.0
var world_assets: Dictionary = {}
var sun: DirectionalLight3D
var environment: Environment

func material(c: Color, emissive: bool=false) -> StandardMaterial3D:
    var m := StandardMaterial3D.new()
    m.albedo_color=c
    m.roughness=0.76
    if emissive:
        m.emission_enabled=true
        m.emission=c*0.68
    return m

func mesh_at(parent: Node3D, mesh: Mesh, m: Material, p: Vector3) -> MeshInstance3D:
    var n := MeshInstance3D.new()
    n.mesh=mesh
    n.material_override=m
    parent.add_child(n)
    n.position=p
    return n

func tile_mesh(s: Vector3) -> BoxMesh:
    var b := BoxMesh.new()
    b.size=s
    return b

func _ready() -> void:
    stretch=true
    viewport3d=SubViewport.new()
    viewport3d.size=Vector2i(640,480)
    viewport3d.own_world_3d=true
    viewport3d.render_target_update_mode=SubViewport.UPDATE_WHEN_VISIBLE
    add_child(viewport3d)
    world=Node3D.new()
    viewport3d.add_child(world)
    ground=Node3D.new()
    world.add_child(ground)
    dynamic=Node3D.new()
    world.add_child(dynamic)
    memory_layer=Node3D.new()
    memory_layer.name="LastObservedContacts"
    world.add_child(memory_layer)
    cyan=material(Color(0.13,0.73,0.94),true)
    red=material(Color(0.94,0.25,0.12),true)
    gold=material(Color(0.85,0.55,0.18),true)
    memory_material=material(Color(1.0,0.72,0.30),true)
    dark=material(Color(0.11,0.16,0.24))
    var env := Environment.new()
    environment=env
    env.background_mode=Environment.BG_COLOR
    env.background_color=Color(0.012,0.022,0.04)
    env.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color=Color(0.45,0.53,0.65)
    env.ambient_light_energy=0.48
    var e := WorldEnvironment.new()
    e.environment=env
    world.add_child(e)
    sun=DirectionalLight3D.new()
    world.add_child(sun)
    sun.rotation_degrees=Vector3(-53,-32,0)
    sun.light_energy=1.5
    camera=Camera3D.new()
    camera.projection=Camera3D.PROJECTION_ORTHOGONAL
    camera.far=150
    world.add_child(camera)
    camera.make_current()
    var sel := CylinderMesh.new()
    sel.top_radius=0.47
    sel.bottom_radius=0.47
    sel.height=0.04
    selected_marker=mesh_at(world,sel,cyan,Vector3.ZERO)
    selected_marker.hide()
    selection_frame=Node3D.new()
    world.add_child(selection_frame)
    for z in [-0.48,0.48]:
        mesh_at(selection_frame,tile_mesh(Vector3(0.96,0.035,0.025)),cyan,Vector3(0,0,z))
    for x in [-0.48,0.48]:
        mesh_at(selection_frame,tile_mesh(Vector3(0.025,0.035,0.96)),cyan,Vector3(x,0,0))
    selection_frame.hide()
    var rally_shape := CylinderMesh.new()
    rally_shape.top_radius=0.29
    rally_shape.bottom_radius=0.29
    rally_shape.height=0.06
    rally_marker=mesh_at(world,rally_shape,gold,Vector3.ZERO)
    rally_marker.hide()
    rally_line=mesh_at(world,tile_mesh(Vector3(0.025,0.025,1)),gold,Vector3.ZERO)
    rally_line.hide()
    for i in range(8):
        var mark := mesh_at(world,sel,cyan,Vector3.ZERO)
        mark.hide()
        group_markers.append(mark)

func faction_for(info: Dictionary) -> String:
    var value: String=str(info.get("faction","ark"))
    return value if value in FACTIONS else "ark"

func world_model_for(info: Dictionary) -> PackedScene:
    var kind: String=str(info.get("kind",""))
    var faction := faction_for(info)
    if kind not in WORLD_ROLES:return null
    var path := WORLD_ASSET_ROOT+faction+"/"+kind+".glb"
    if not world_assets.has(path):
        world_assets[path]=load(path) if ResourceLoader.exists(path) else null
    return world_assets[path]

func configure_world_light(profile: String) -> void:
    sun.shadow_enabled=true
    sun.directional_shadow_mode=DirectionalLight3D.SHADOW_ORTHOGONAL
    sun.directional_shadow_max_distance=65.0
    sun.light_energy=1.2
    sun.light_color=Color(1.0,0.94,0.82)
    sun.rotation_degrees=Vector3(-48,-32,0)
    environment.ambient_light_color=Color(0.56,0.66,0.77)
    environment.ambient_light_energy=0.62
    environment.background_color=Color(0.035,0.055,0.075)
    if profile=="volcanic_caldera":
        sun.light_color=Color(1.0,0.62,0.38)
        environment.ambient_light_color=Color(0.48,0.38,0.43)
    elif profile=="ice_shelf":
        sun.light_color=Color(0.87,0.95,1.0)
        environment.ambient_light_color=Color(0.65,0.76,0.88)
    elif profile=="lunar_crater":
        sun.light_color=Color(0.89,0.93,1.0)
        environment.ambient_light_energy=0.35

func update_camera() -> void:
    if not detailed_map or not is_instance_valid(camera):return
    camera_focus.x=clampf(camera_focus.x,0.0,float(map_size))
    camera_focus.y=clampf(camera_focus.y,0.0,float(map_size))
    var center := Vector3(camera_focus.x,0,camera_focus.y)
    camera.position=center+Vector3(camera_span*0.38,camera_span*0.85,camera_span*0.60)
    camera.look_at(center)
    camera.size=camera_span
    camera.far=maxf(400.0,float(map_size)*4.0)
    camera_changed.emit(camera_bounds())

func focus_on_cell(cell: Vector2i, span: float=-1.0) -> void:
    if not detailed_map:return
    camera_focus=Vector2(cell)+Vector2(0.5,0.5)
    if span>0.0:camera_span=clampf(span,8.0,float(map_size)*1.2)
    update_camera()

func reset_view() -> void:
    if not detailed_map:return
    camera_focus=default_focus
    camera_span=minf(34.0,float(map_size))
    update_camera()

func zoom_by(factor: float) -> void:
    if not detailed_map:return
    camera_span=clampf(camera_span*factor,8.0,float(map_size)*1.2)
    update_camera()

func ground_point_for(screen: Vector2) -> Vector3:
    var origin := camera.project_ray_origin(screen)
    var ray := camera.project_ray_normal(screen)
    if absf(ray.y)<0.00001:return Vector3.ZERO
    return origin+ray*(-origin.y/ray.y)

func camera_bounds() -> Rect2:
    if not is_instance_valid(camera) or not is_instance_valid(viewport3d):return Rect2()
    var extent := Vector2(viewport3d.size)
    var first := ground_point_for(Vector2.ZERO)
    var bounds := Rect2(Vector2(first.x,first.z),Vector2.ZERO)
    for point in [Vector2(extent.x,0),extent,Vector2(0,extent.y)]:
        var world_point := ground_point_for(point)
        bounds=bounds.expand(Vector2(world_point.x,world_point.z))
    return bounds.intersection(Rect2(Vector2.ZERO,Vector2.ONE*float(map_size)))

func pan_pixels(relative: Vector2) -> void:
    if not detailed_map or size.x<1.0 or size.y<1.0:return
    # Intersect both rays with the actual flat movement plane. This keeps a
    # dragged district under the pointer at every aspect ratio and zoom level.
    var extent := Vector2(viewport3d.size)
    var before := ground_point_for(extent*0.5)
    var after := ground_point_for(extent*0.5-relative*extent/size)
    camera_focus+=Vector2(after.x-before.x,after.z-before.z)
    update_camera()

func _process(delta: float) -> void:
    if not detailed_map or not is_visible_in_tree() or not is_instance_valid(camera):return
    var focused := get_viewport().gui_get_focus_owner()
    if focused is LineEdit or focused is TextEdit:return
    var input := Vector2.ZERO
    if Input.is_physical_key_pressed(KEY_A) or Input.is_physical_key_pressed(KEY_LEFT):input.x-=1
    if Input.is_physical_key_pressed(KEY_D) or Input.is_physical_key_pressed(KEY_RIGHT):input.x+=1
    if Input.is_physical_key_pressed(KEY_W) or Input.is_physical_key_pressed(KEY_UP):input.y-=1
    if Input.is_physical_key_pressed(KEY_S) or Input.is_physical_key_pressed(KEY_DOWN):input.y+=1
    if input.length_squared()>0.0:pan_pixels(-input.normalized()*delta*maxf(size.y,1.0)*0.65)

func position_for(p: Array) -> Vector3:
    return Vector3(float(p[0])+0.5,0.0,float(p[1])+0.5)

func footprint_for(info: Dictionary) -> Vector2i:
    var dimensions: Array=info.get("footprint",[1,1])
    if dimensions.size()!=2:return Vector2i.ONE
    return Vector2i(clampi(int(dimensions[0]),1,64),clampi(int(dimensions[1]),1,64))

func entity_position(info: Dictionary) -> Vector3:
    var point: Array=info.get("pos",[0,0])
    var dimensions := footprint_for(info)
    return Vector3(float(point[0])+float(dimensions.x)*0.5,0,float(point[1])+float(dimensions.y)*0.5)

func objective_position(snapshot: Dictionary) -> Vector3:
    var points: Array=snapshot.get("objective_cells",[]) if int(snapshot.get("ruleset",1))>=6 else []
    if points.is_empty():return position_for(snapshot.get("objective",[0,0]))
    var center := Vector3.ZERO
    for point in points:center+=position_for(point)
    return center/float(points.size())

func rebuild_map(snapshot: Dictionary) -> void:
    for child in ground.get_children():
        ground.remove_child(child)
        child.queue_free()
    objective_tiles.clear()
    capture_tiles.clear()
    objective_marker=null
    map_size=int(snapshot.get("size",24))
    detailed_map=snapshot.get("surface") is Dictionary
    surface_stats={}
    var center:=Vector3(float(map_size)*0.5,0,float(map_size)*0.5)
    var soil_color:=Color(0.16,0.20,0.26)
    var rock_color:=Color(0.11,0.16,0.24)
    match str(snapshot.get("biome","training")):
        "ice_ridges", "frozen_basin":
            soil_color=Color(0.28,0.43,0.51)
            rock_color=Color(0.45,0.68,0.79)
        "basalt_plateau":
            soil_color=Color(0.26,0.15,0.13)
            rock_color=Color(0.40,0.25,0.20)
        "dust_highlands":
            soil_color=Color(0.38,0.27,0.16)
            rock_color=Color(0.56,0.42,0.27)
    if detailed_map:
        surface_layer=TERRAIN_VIEW.new()
        surface_layer.name="PlanetSurface"
        ground.add_child(surface_layer)
        surface_stats=surface_layer.build(snapshot["surface"])
        configure_world_light(str(snapshot["surface"].get("profile_id","training_ground")))
    else:
        var soil:=material(soil_color)
        var rock:=material(rock_color)
        mesh_at(ground,tile_mesh(Vector3(map_size,0.20,map_size)),soil,center-Vector3(0,0.12,0))
        var line:=material(Color(0.23,0.30,0.36))
        for i in range(map_size+1):
            mesh_at(ground,tile_mesh(Vector3(map_size,0.008,0.015)),line,Vector3(center.x,0.001,i))
            mesh_at(ground,tile_mesh(Vector3(0.015,0.008,map_size)),line,Vector3(i,0.001,center.z))
        for p in snapshot.get("blocked",[]):
            mesh_at(ground,tile_mesh(Vector3(0.88,0.62,0.88)),rock,position_for(p)+Vector3(0,0.31,0))
        sun.shadow_enabled=false
        sun.light_energy=1.5
        sun.light_color=Color.WHITE
        sun.rotation_degrees=Vector3(-53,-32,0)
        environment.ambient_light_color=Color(0.45,0.53,0.65)
        environment.ambient_light_energy=0.48
        environment.background_color=Color(0.012,0.022,0.04)
    for p in snapshot.get("deposits",[]):
        var crystal:=PrismMesh.new()
        crystal.size=Vector3(0.58,0.73,0.58)
        mesh_at(ground,crystal,gold,position_for(p)+Vector3(0,0.35,0))
    if int(snapshot.get("ruleset",1))>=6:
        var zone_material := material(Color(0.13,0.73,0.94,0.18))
        zone_material.transparency=BaseMaterial3D.TRANSPARENCY_ALPHA
        var core_material := material(Color(0.13,0.73,0.94,0.38),true)
        core_material.transparency=BaseMaterial3D.TRANSPARENCY_ALPHA
        for point in snapshot.get("capture_cells",[]):
            var tile := mesh_at(ground,tile_mesh(Vector3(1.0,0.015,1.0)),zone_material,position_for(point)+Vector3(0,0.02,0))
            tile.name="CaptureCell_%d_%d" % [int(point[0]),int(point[1])]
            capture_tiles.append(tile)
        for point in snapshot.get("objective_cells",[]):
            var tile := mesh_at(ground,tile_mesh(Vector3(1.0,0.02,1.0)),core_material,position_for(point)+Vector3(0,0.04,0))
            tile.name="ObjectiveCell_%d_%d" % [int(point[0]),int(point[1])]
            objective_tiles.append(tile)
    if snapshot.has("objective"):
        var plate:=CylinderMesh.new()
        plate.top_radius=0.79
        plate.bottom_radius=0.79
        plate.height=0.08
        objective_marker=mesh_at(ground,plate,cyan,objective_position(snapshot))
        objective_marker.name="ObjectiveMarker"
    if detailed_map:
        default_focus=Vector2(center.x,center.z)
        for info in snapshot.get("entities",[]):
            if info.get("side")==snapshot.get("side","human") and info.get("kind")=="hq":
                var start := entity_position(info)
                var inward := (Vector2(center.x,center.z)-Vector2(start.x,start.z)).normalized()
                default_focus=Vector2(start.x,start.z)+inward*10.0
                break
        reset_view()
    else:
        camera.position=center+Vector3(0,map_size*1.17,map_size*0.86)
        camera.look_at(center)
        camera.size=float(map_size)*1.12

func new_entity(info: Dictionary) -> Node3D:
    var root:=Node3D.new()
    dynamic.add_child(root)
    var kind:=str(info["kind"])
    var dimensions := footprint_for(info)
    root.set_meta("kind",kind)
    root.set_meta("footprint",dimensions)
    root.set_meta("faction",faction_for(info))
    root.set_meta("world_model",detailed_map)
    var team:=cyan if info["side"]=="human" else red
    var world_packed: PackedScene=world_model_for(info) if detailed_map else null
    if world_packed!=null:
        var packed_model := world_packed.instantiate() as Node3D
        root.add_child(packed_model)
        packed_model.name="FactionModel"
        packed_model.scale=Vector3.ONE
        var base := mesh_at(root,tile_mesh(Vector3(dimensions.x-0.12,0.025,dimensions.y-0.12)),team,Vector3(0,0.015,0))
        base.name="TeamFootprint"
        if kind in ["hq","generator","refinery","factory"]:
            var indicator := CylinderMesh.new()
            indicator.top_radius=0.065
            indicator.bottom_radius=0.065
            indicator.height=0.055
            var light := mesh_at(root,indicator,team,Vector3(float(dimensions.x)*0.38,0.12,float(dimensions.y)*0.38))
            light.name="ReadinessIndicator"
    elif ASSETS.has(kind):
        var base:=CylinderMesh.new()
        base.top_radius=0.39
        base.bottom_radius=0.39
        base.height=0.045
        mesh_at(root,base,team,Vector3(0,0.028,0))
        var packed: PackedScene=ASSETS[kind]
        var model:=packed.instantiate() as Node3D
        root.add_child(model)
        model.scale=Vector3.ONE*0.23
        model.position.y=0.18
    else:
        var footprint_node := mesh_at(root,tile_mesh(Vector3(dimensions.x-0.22,0.045,dimensions.y-0.22)),team,Vector3(0,0.028,0))
        footprint_node.name="Footprint"
        var body := mesh_at(root,tile_mesh(Vector3(dimensions.x-0.28,0.53,dimensions.y-0.28)),dark,Vector3(0,0.30,0))
        body.name="BuildingBody"
        mesh_at(root,tile_mesh(Vector3(dimensions.x-0.50,0.11,dimensions.y-0.50)),team,Vector3(0,0.62,0))
        var tag:=Label3D.new()
        tag.text=kind.to_upper()
        tag.billboard=BaseMaterial3D.BILLBOARD_ENABLED
        tag.pixel_size=0.0038
        tag.font_size=24
        tag.position.y=0.96
        root.add_child(tag)
    return root

func new_contact(info: Dictionary) -> Node3D:
    # A flat annotation deliberately has no live unit model, health bar or
    # targeting collider. Picking still returns a map cell to the command HUD.
    var root := Node3D.new()
    memory_layer.add_child(root)
    var dimensions := footprint_for(info)
    root.set_meta("footprint",dimensions)
    var width: float=float(dimensions.x)-0.18
    var depth: float=float(dimensions.y)-0.18
    for z in [-depth*0.5,depth*0.5]:
        mesh_at(root,tile_mesh(Vector3(width,0.035,0.035)),memory_material,Vector3(0,0.06,z))
    for x in [-width*0.5,width*0.5]:
        mesh_at(root,tile_mesh(Vector3(0.035,0.035,depth)),memory_material,Vector3(x,0.06,0))
    var label := Label3D.new()
    label.name="ContactAge"
    label.billboard=BaseMaterial3D.BILLBOARD_ENABLED
    label.modulate=Color(1.0,0.72,0.30)
    label.pixel_size=0.005
    label.font_size=24
    label.position.y=0.72
    root.add_child(label)
    return root

func sync_contacts(snapshot: Dictionary, visible_ids: Dictionary) -> void:
    var remembered: Dictionary={}
    var contacts: Array=snapshot.get("contacts",[]) if int(snapshot.get("ruleset",1))>=8 else []
    for info in contacts:
        var id_value := str(info.get("id",""))
        if visible_ids.has(id_value):continue
        remembered[id_value]=true
        if contact_nodes.has(id_value) and contact_nodes[id_value].get_meta("footprint",Vector2i.ONE)!=footprint_for(info):
            memory_layer.remove_child(contact_nodes[id_value])
            contact_nodes[id_value].queue_free()
            contact_nodes.erase(id_value)
        var marker: Node3D
        if contact_nodes.has(id_value):marker=contact_nodes[id_value]
        else:
            marker=new_contact(info)
            contact_nodes[id_value]=marker
        marker.position=entity_position(info)
        var label: Label3D=marker.get_node("ContactAge")
        label.text="?\n%d такт. назад" % maxi(0,int(info.get("age_ticks",0)))
    for id_value in contact_nodes.keys():
        if not remembered.has(id_value):
            memory_layer.remove_child(contact_nodes[id_value])
            contact_nodes[id_value].queue_free()
            contact_nodes.erase(id_value)

func sync(snapshot: Dictionary, selected: String, group: Array = []) -> void:
    if not is_instance_valid(world) or snapshot.is_empty():return
    var key_fields: Array=[snapshot.get("size"),snapshot.get("blocked"),snapshot.get("deposits"),snapshot.get("objective"),snapshot.get("biome"),snapshot.get("ruleset"),snapshot.get("objective_cells"),snapshot.get("capture_cells")]
    if snapshot.get("surface") is Dictionary:
        key_fields.append([snapshot["surface"].get("version"),snapshot["surface"].get("digest"),snapshot["surface"].get("profile_id")])
    var key:=JSON.stringify(key_fields)
    if key!=map_key:
        map_key=key
        rebuild_map(snapshot)
    var present: Dictionary={}
    var info_by_id: Dictionary={}
    for info in snapshot.get("entities",[]):
        var id_value:=str(info["id"])
        present[id_value]=true
        info_by_id[id_value]=info
        if nodes.has(id_value) and (nodes[id_value].get_meta("kind","")!=str(info["kind"]) or nodes[id_value].get_meta("footprint",Vector2i.ONE)!=footprint_for(info) or nodes[id_value].get_meta("faction","ark")!=faction_for(info) or nodes[id_value].get_meta("world_model",false)!=detailed_map):
            nodes[id_value].queue_free()
            nodes.erase(id_value)
        var node: Node3D
        if nodes.has(id_value):node=nodes[id_value]
        else:
            node=new_entity(info)
            nodes[id_value]=node
        var destination:=entity_position(info)
        if node.position.distance_to(destination)>0.01 and node.position!=Vector3.ZERO:
            if ASSETS.has(str(info["kind"])):node.rotation.y=atan2(node.position.x-destination.x,node.position.z-destination.z)
        node.position=destination
        if detailed_map and node.has_node("ReadinessIndicator"):
            var indicator: MeshInstance3D=node.get_node("ReadinessIndicator")
            var energy: Array=snapshot.get("energy",[1,0])
            var own_unpowered: bool=info.get("side")==snapshot.get("side","human") and energy.size()==2 and float(energy[0])<float(energy[1])
            indicator.material_override=gold if int(info.get("construction_remaining",0))>0 or own_unpowered else (cyan if info.get("side")=="human" else red)
    for id_value in nodes.keys():
        if not present.has(id_value):
            nodes[id_value].queue_free()
            nodes.erase(id_value)
    sync_contacts(snapshot,present)
    selected_marker.hide()
    selection_frame.hide()
    rally_marker.hide()
    rally_line.hide()
    if nodes.has(selected):
        var selected_info: Dictionary=info_by_id[selected]
        if str(selected_info["kind"]) in ASSETS:
            selected_marker.position=nodes[selected].position+Vector3(0,0.055,0)
            selected_marker.show()
        else:
            var dimensions := footprint_for(selected_info)
            selection_frame.position=nodes[selected].position+Vector3(0,0.055,0)
            selection_frame.scale=Vector3(dimensions.x,1,dimensions.y)
            selection_frame.show()
        var rally: Variant=selected_info.get("rally")
        if selected_info.get("side","")==snapshot.get("side","human") and rally is Array and rally.size()==2:
            rally_marker.position=position_for(rally)+Vector3(0,0.08,0)
            rally_marker.show()
            var start: Vector3=nodes[selected].position+Vector3(0,0.08,0)
            var length: float=start.distance_to(rally_marker.position)
            if length>0.01:
                rally_line.mesh=tile_mesh(Vector3(0.025,0.025,length))
                rally_line.position=(start+rally_marker.position)*0.5
                rally_line.look_at(rally_marker.position,Vector3.UP)
                rally_line.show()
    for i in range(group_markers.size()):
        var mark: MeshInstance3D=group_markers[i]
        if i<group.size() and nodes.has(group[i]):
            mark.position=nodes[group[i]].position+Vector3(0,0.055,0)
            mark.show()
        else:mark.hide()

func _gui_input(event: InputEvent) -> void:
    if not is_instance_valid(camera) or map_size==0:return
    if detailed_map:
        if event is InputEventMouseButton:
            if event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP,MOUSE_BUTTON_WHEEL_DOWN]:
                zoom_by(0.84 if event.button_index==MOUSE_BUTTON_WHEEL_UP else 1.19)
                accept_event()
                return
            if event.button_index==MOUSE_BUTTON_MIDDLE:
                dragging_camera=event.pressed
                accept_event()
                return
        if event is InputEventMouseMotion and dragging_camera:
            pan_pixels(event.relative)
            accept_event()
            return
        if event is InputEventScreenTouch:
            if event.pressed:
                touches[event.index]=event.position
                if touches.size()==1:
                    touch_start=event.position
                    touch_moved=false
                if touches.size()>1:
                    var values: Array=touches.values()
                    touch_distance=values[0].distance_to(values[1])
                    touch_moved=true
            else:
                touches.erase(event.index)
                if touches.is_empty() and not touch_moved:emit_cell_at(event.position)
                if touches.size()<2:touch_distance=0
            accept_event()
            return
        if event is InputEventScreenDrag and touches.has(event.index):
            touches[event.index]=event.position
            if event.position.distance_to(touch_start)>6:touch_moved=true
            if touches.size()==1 and touch_moved:pan_pixels(event.relative)
            elif touches.size()>1:
                var values: Array=touches.values()
                var separation: float=values[0].distance_to(values[1])
                if separation>1 and touch_distance>1:zoom_by(touch_distance/separation)
                touch_distance=separation
            accept_event()
            return
    var p:=Vector2.ZERO
    if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT:p=event.position
    elif event is InputEventScreenTouch and event.pressed:p=event.position
    else:return
    emit_cell_at(p)

func emit_cell_at(p: Vector2) -> void:
    if size.x<=0 or size.y<=0:return
    var vp_size:=Vector2(viewport3d.size)
    var screen:=p*vp_size/size
    var origin:=camera.project_ray_origin(screen)
    var ray:=camera.project_ray_normal(screen)
    if absf(ray.y)<0.00001:return
    var distance:=-origin.y/ray.y
    if distance<0:return
    var hit:=origin+ray*distance
    var cell:=Vector2i(floori(hit.x),floori(hit.z))
    if cell.x>=0 and cell.y>=0 and cell.x<map_size and cell.y<map_size:
        cell_clicked.emit(cell)
        accept_event()
