extends SubViewportContainer
## Read-only 3D view of the same authorized RTS snapshot as the 2D command map.
## Ground picking emits a grid cell; it never changes gameplay state locally.
signal cell_clicked(cell: Vector2i)
signal camera_changed(bounds: Rect2)
signal box_selected(screen_rect: Rect2, additive: bool)
const TERRAIN_VIEW = preload("res://addons/pulsarark_visuals/terrain_view.gd")
const UNIT_MOTION = preload("res://addons/pulsarark_visuals/unit_motion.gd")
const ORDER_VISUALS = preload("res://addons/pulsarark_visuals/order_visuals.gd")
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
var motion = UNIT_MOTION.new()
var order_visuals
var visual_selected: String = ""
var visual_group: Array = []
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
const POINTER_DRAG_THRESHOLD: float = 8.0
var touch_box_select_enabled: bool = false:
    set(value):
        if touch_box_select_enabled==value:return
        touch_box_select_enabled=value
        cancel_gestures()
var drag_selection_allowed: bool = true:
    set(value):
        if drag_selection_allowed==value:return
        drag_selection_allowed=value
        cancel_gestures()
var touch_primary: int = -1
var touch_multi: bool = false
var touch_suppressed: bool = false
var external_touch_count: int = 0
var touch_box_started: bool = false
var pinch_ids: Array[int] = []
var mouse_left_down: bool = false
var mouse_start := Vector2.ZERO
var mouse_current := Vector2.ZERO
var mouse_dragged: bool = false
var mouse_additive: bool = false
var selection_box := Rect2()
var selection_box_visible: bool = false
var selection_overlay: Control
var selection_snapshot: Dictionary = {}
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
    mouse_filter=Control.MOUSE_FILTER_STOP
    # Directional navigation between HUD controls must not enter the battlefield
    # and pan it with that same key. Mouse/touch selection explicitly grabs focus.
    focus_mode=Control.FOCUS_CLICK
    resized.connect(cancel_gestures)
    viewport3d=SubViewport.new()
    viewport3d.size=Vector2i(640,480)
    viewport3d.own_world_3d=true
    viewport3d.render_target_update_mode=SubViewport.UPDATE_WHEN_VISIBLE
    add_child(viewport3d)
    # Draw the rectangle above the viewport texture without intercepting input.
    selection_overlay=Control.new()
    selection_overlay.name="SelectionRectangle"
    selection_overlay.mouse_filter=Control.MOUSE_FILTER_IGNORE
    selection_overlay.clip_contents=true
    add_child(selection_overlay)
    selection_overlay.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    selection_overlay.draw.connect(draw_selection_box)
    world=Node3D.new()
    viewport3d.add_child(world)
    ground=Node3D.new()
    world.add_child(ground)
    dynamic=Node3D.new()
    world.add_child(dynamic)
    memory_layer=Node3D.new()
    memory_layer.name="LastObservedContacts"
    world.add_child(memory_layer)
    order_visuals=ORDER_VISUALS.new()
    order_visuals.name="AcceptedOrders"
    world.add_child(order_visuals)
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
    cancel_gestures()
    camera_focus=Vector2(cell)+Vector2(0.5,0.5)
    if span>0.0:camera_span=clampf(span,8.0,float(map_size)*1.2)
    update_camera()

func reset_view() -> void:
    if not detailed_map:return
    cancel_gestures()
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
    if is_visible_in_tree():
        motion.advance(delta,nodes)
        follow_selection_markers()
    if not detailed_map or not is_visible_in_tree() or not is_instance_valid(camera):return
    var focused := get_viewport().gui_get_focus_owner()
    # A focused HUD widget owns keyboard navigation, including SpinBox arrows,
    # button focus traversal and scrolling. A map click grabs this view's focus.
    if is_instance_valid(focused) and focused!=self:return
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
    cancel_gestures()
    motion.reset()
    if is_instance_valid(order_visuals):order_visuals.reset()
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
    root.set_meta("side",str(info.get("side","")))
    root.set_meta("observer",str(selection_snapshot.get("side","human")))
    var team:=cyan if info["side"]==selection_snapshot.get("side","human") else red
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
    selection_snapshot=snapshot
    visual_selected=selected
    visual_group=group.duplicate()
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
        if nodes.has(id_value) and (nodes[id_value].get_meta("kind","")!=str(info["kind"]) or nodes[id_value].get_meta("footprint",Vector2i.ONE)!=footprint_for(info) or nodes[id_value].get_meta("faction","ark")!=faction_for(info) or nodes[id_value].get_meta("world_model",false)!=detailed_map or nodes[id_value].get_meta("side","")!=str(info.get("side","")) or nodes[id_value].get_meta("observer","human")!=str(snapshot.get("side","human"))):
            nodes[id_value].hide()
            dynamic.remove_child(nodes[id_value])
            nodes[id_value].queue_free()
            nodes.erase(id_value)
        var node: Node3D
        if nodes.has(id_value):node=nodes[id_value]
        else:
            node=new_entity(info)
            nodes[id_value]=node
        if detailed_map and node.has_node("ReadinessIndicator"):
            var indicator: MeshInstance3D=node.get_node("ReadinessIndicator")
            var energy: Array=snapshot.get("energy",[1,0])
            var own_unpowered: bool=info.get("side")==snapshot.get("side","human") and energy.size()==2 and float(energy[0])<float(energy[1])
            indicator.material_override=gold if int(info.get("construction_remaining",0))>0 or own_unpowered else (cyan if info.get("side")==snapshot.get("side","human") else red)
    for id_value in nodes.keys():
        if not present.has(id_value):
            nodes[id_value].hide()
            dynamic.remove_child(nodes[id_value])
            nodes[id_value].queue_free()
            nodes.erase(id_value)
    motion.sync(snapshot,nodes)
    var feedback_ids: Array=group.duplicate()
    if feedback_ids.is_empty() and not selected.is_empty():feedback_ids.append(selected)
    order_visuals.sync(snapshot,feedback_ids)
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

func follow_selection_markers() -> void:
    if is_instance_valid(selected_marker) and selected_marker.visible and nodes.has(visual_selected):
        selected_marker.position=nodes[visual_selected].position+Vector3(0,0.055,0)
    for index in range(group_markers.size()):
        if index<visual_group.size() and nodes.has(visual_group[index]) and group_markers[index].visible:
            group_markers[index].position=nodes[visual_group[index]].position+Vector3(0,0.055,0)

func reset_presentation() -> void:
    cancel_gestures()
    motion.reset()
    if is_instance_valid(order_visuals):order_visuals.reset()

func suppress_pointer_tap() -> void:
    # A second finger may belong to a HUD Control. Keep pinch positions but
    # prevent the first finger from later becoming an unintended world tap.
    touch_multi=true
    touch_suppressed=true
    touch_moved=true
    touch_box_started=false
    mouse_left_down=false
    hide_selection_box()

func cancel_gestures() -> void:
    # A view/session change or a lost focus invalidates every pending click.
    dragging_camera=false
    mouse_left_down=false
    mouse_dragged=false
    mouse_additive=false
    touches.clear()
    touch_primary=-1
    touch_moved=false
    touch_multi=false
    touch_suppressed=false
    touch_box_started=false
    touch_distance=0.0
    pinch_ids.clear()
    hide_selection_box()

func _notification(what: int) -> void:
    if what in [NOTIFICATION_WM_WINDOW_FOCUS_OUT,NOTIFICATION_APPLICATION_FOCUS_OUT,NOTIFICATION_EXIT_TREE]:
        cancel_gestures()
    elif what==NOTIFICATION_VISIBILITY_CHANGED and not is_visible_in_tree():
        cancel_gestures()
        motion.advance(UNIT_MOTION.DURATION,nodes)

func hide_selection_box() -> void:
    selection_box_visible=false
    selection_box=Rect2()
    if is_instance_valid(selection_overlay):selection_overlay.queue_redraw()

func show_selection_box(start: Vector2, current: Vector2) -> void:
    selection_box=Rect2(start,current-start).abs().intersection(Rect2(Vector2.ZERO,size))
    selection_box_visible=selection_box.has_area()
    if is_instance_valid(selection_overlay):selection_overlay.queue_redraw()

func draw_selection_box() -> void:
    if not selection_box_visible or not is_instance_valid(selection_overlay):return
    selection_overlay.draw_rect(selection_box,Color(0.18,0.80,0.95,0.13))
    selection_overlay.draw_rect(selection_box,Color(0.40,0.92,1.0,0.95),false,1.5)

func mobile_ids_in_rect(rect: Rect2) -> Array[String]:
    # Candidate identities and ownership come exclusively from the authorized
    # snapshot. Project the current visible model position so selection follows
    # presentation interpolation without consulting hidden simulation state.
    var result: Array[String]=[]
    if not is_instance_valid(camera) or not is_instance_valid(viewport3d):return result
    if size.x<=0.0 or size.y<=0.0 or not rect.position.is_finite() or not rect.size.is_finite():return result
    var bounded := rect.abs().intersection(Rect2(Vector2.ZERO,size))
    if not bounded.has_area():return result
    var extent := Vector2(viewport3d.size)
    if extent.x<=0.0 or extent.y<=0.0:return result
    var candidates: Array[Dictionary]=[]
    var seen: Dictionary={}
    for info in selection_snapshot.get("entities",[]):
        if info.get("side")!=selection_snapshot.get("side","human") or not ASSETS.has(str(info.get("kind",""))):continue
        if int(info.get("hp",1))<=0:continue
        var id_value := str(info.get("id",""))
        if id_value.is_empty() or seen.has(id_value) or not nodes.has(id_value):continue
        var node: Node3D=nodes[id_value]
        if not is_instance_valid(node) or not node.is_visible_in_tree():continue
        if camera.is_position_behind(node.global_position):continue
        var point: Vector2=camera.unproject_position(node.global_position)*size/extent
        if not point.is_finite() or not bounded.has_point(point):continue
        seen[id_value]=true
        candidates.append({"id":id_value,"distance":point.distance_squared_to(bounded.get_center())})
    candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
        if a["distance"]==b["distance"]:return str(a["id"])<str(b["id"])
        return float(a["distance"])<float(b["distance"]))
    for candidate in candidates:result.append(str(candidate["id"]))
    return result

func reset_pinch_reference() -> void:
    pinch_ids.clear()
    touch_distance=0.0
    if touches.size()<2:return
    var indices: Array=touches.keys()
    indices.sort()
    pinch_ids.assign([int(indices[0]),int(indices[1])])
    var first: Vector2=touches[pinch_ids[0]]
    var second: Vector2=touches[pinch_ids[1]]
    touch_distance=first.distance_to(second)

func handle_touch(event: InputEventScreenTouch) -> void:
    if event.canceled:
        # Cancellation never becomes a release/tap, including an unknown index.
        touches.erase(event.index)
        touch_suppressed=true
        touch_moved=true
        touch_box_started=false
        hide_selection_box()
        reset_pinch_reference()
        if touches.is_empty():cancel_gestures()
        return
    if event.pressed:
        if event.index<0 or not event.position.is_finite() or not Rect2(Vector2.ZERO,size).has_point(event.position):return
        if touches.has(event.index):return
        if touches.is_empty():
            cancel_gestures()
            touch_start=event.position
            touch_primary=event.index
            touch_box_started=touch_box_select_enabled and drag_selection_allowed
        touches[event.index]=event.position
        if external_touch_count>1:
            touch_multi=true
            touch_suppressed=true
            touch_moved=true
            touch_box_started=false
        grab_focus()
        if touches.size()>1:
            # A pinch remains a multi-finger gesture even when one finger leaves.
            touch_multi=true
            touch_moved=true
            touch_box_started=false
            hide_selection_box()
        reset_pinch_reference()
        return
    if not touches.has(event.index):return
    if event.index==touch_primary and event.position.distance_to(touch_start)>=POINTER_DRAG_THRESHOLD:
        touch_moved=true
    var can_finish: bool=touches.size()==1 and event.index==touch_primary and not touch_multi and not touch_suppressed and event.position.is_finite()
    var rectangle := Rect2(touch_start,event.position-touch_start).abs().intersection(Rect2(Vector2.ZERO,size))
    var complete_box: bool=can_finish and touch_box_started and drag_selection_allowed and touch_moved and rectangle.has_area()
    var complete_tap: bool=can_finish and not touch_moved
    touches.erase(event.index)
    reset_pinch_reference()
    if not touches.is_empty():return
    cancel_gestures()
    if complete_box:box_selected.emit(rectangle,false)
    elif complete_tap:emit_cell_at(event.position)

func handle_touch_drag(event: InputEventScreenDrag) -> void:
    if not touches.has(event.index) or not event.position.is_finite():return
    var previous: Vector2=touches[event.index]
    touches[event.index]=event.position
    if event.index==touch_primary and event.position.distance_to(touch_start)>=POINTER_DRAG_THRESHOLD:
        touch_moved=true
    if touches.size()>1:
        if pinch_ids.size()!=2:reset_pinch_reference()
        var first: Vector2=touches[pinch_ids[0]]
        var second: Vector2=touches[pinch_ids[1]]
        var separation: float=first.distance_to(second)
        if detailed_map and separation>1.0 and touch_distance>1.0:zoom_by(touch_distance/separation)
        touch_distance=separation
    elif touch_box_started and not touch_suppressed and not touch_multi:
        if touch_moved:show_selection_box(touch_start,event.position)
    elif touch_moved and detailed_map:
        # _gui_input positions share the local Control coordinate system. Their
        # difference stays consistent with pan_pixels and content stretching.
        pan_pixels(event.position-previous)

func _gui_input(event: InputEvent) -> void:
    if not is_instance_valid(camera) or map_size==0:return
    # Godot can synthesize mouse from touch, or touch from mouse. Process only
    # the genuine source in either configuration so one gesture emits once.
    if event.device==InputEvent.DEVICE_ID_EMULATION and (event is InputEventMouse or event is InputEventScreenTouch or event is InputEventScreenDrag):
        accept_event()
        return
    if event is InputEventScreenTouch:
        handle_touch(event)
        accept_event()
        return
    if event is InputEventScreenDrag:
        handle_touch_drag(event)
        accept_event()
        return
    if event is InputEventMouseButton:
        if not touches.is_empty():
            accept_event()
            return
        if detailed_map and event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP,MOUSE_BUTTON_WHEEL_DOWN]:
            cancel_gestures()
            zoom_by(0.84 if event.button_index==MOUSE_BUTTON_WHEEL_UP else 1.19)
            accept_event()
            return
        if detailed_map and event.button_index==MOUSE_BUTTON_MIDDLE:
            if event.pressed:cancel_gestures()
            dragging_camera=event.pressed
            if event.pressed:grab_focus()
            accept_event()
            return
        if event.button_index!=MOUSE_BUTTON_LEFT:return
        if event.pressed:
            if dragging_camera or not event.position.is_finite() or not Rect2(Vector2.ZERO,size).has_point(event.position):return
            mouse_left_down=true
            mouse_start=event.position
            mouse_current=event.position
            mouse_dragged=false
            mouse_additive=event.shift_pressed
            grab_focus()
        elif mouse_left_down:
            mouse_left_down=false
            mouse_current=event.position
            if event.position.distance_to(mouse_start)>=POINTER_DRAG_THRESHOLD:mouse_dragged=true
            var rectangle := Rect2(mouse_start,mouse_current-mouse_start).abs().intersection(Rect2(Vector2.ZERO,size))
            var complete_box: bool=mouse_dragged and drag_selection_allowed and rectangle.has_area() and event.position.is_finite()
            var complete_tap: bool=not mouse_dragged and event.position.is_finite()
            hide_selection_box()
            if complete_box:box_selected.emit(rectangle,mouse_additive)
            elif complete_tap:emit_cell_at(event.position)
        accept_event()
        return
    if event is InputEventMouseMotion:
        if not touches.is_empty():return
        if dragging_camera:
            if (event.button_mask & MOUSE_BUTTON_MASK_MIDDLE)==0:
                dragging_camera=false
                return
            if detailed_map:pan_pixels(event.relative)
            accept_event()
        elif mouse_left_down:
            if (event.button_mask & MOUSE_BUTTON_MASK_LEFT)==0:
                mouse_left_down=false
                hide_selection_box()
                return
            mouse_current=event.position
            if event.position.distance_to(mouse_start)>=POINTER_DRAG_THRESHOLD:mouse_dragged=true
            if mouse_dragged and drag_selection_allowed:show_selection_box(mouse_start,mouse_current)
            accept_event()

func emit_cell_at(p: Vector2) -> void:
    if size.x<=0 or size.y<=0 or not p.is_finite() or not Rect2(Vector2.ZERO,size).has_point(p):return
    var vp_size:=Vector2(viewport3d.size)
    var screen:=p*vp_size/size
    var origin:=camera.project_ray_origin(screen)
    var ray:=camera.project_ray_normal(screen)
    if absf(ray.y)<0.00001:return
    var distance:=-origin.y/ray.y
    if distance<0:return
    var hit:=origin+ray*distance
    var cell:=Vector2i(floori(hit.x),floori(hit.z))
    if drag_selection_allowed:
        # A drawn own unit can still be between two received cells. Picking
        # that visible model selects its authoritative cell, never an old cell.
        var nearest: float=0.46*0.46
        for info in selection_snapshot.get("entities",[]):
            var id_value: String=str(info.get("id",""))
            if info.get("side")!=selection_snapshot.get("side","human") or str(info.get("kind","")) not in ASSETS or not nodes.has(id_value):continue
            var node: Node3D=nodes[id_value]
            var separation: float=Vector2(hit.x-node.position.x,hit.z-node.position.z).length_squared()
            if separation<nearest:
                nearest=separation
                var destination: Array=info.get("pos",[0,0])
                cell=Vector2i(int(destination[0]),int(destination[1]))
    if cell.x>=0 and cell.y>=0 and cell.x<map_size and cell.y<map_size:
        cell_clicked.emit(cell)
        accept_event()
