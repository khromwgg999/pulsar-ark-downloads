extends Node3D
## Public static surface renderer. It never queries private units or changes collision rules.
const GROUND_SHADER = preload("res://addons/pulsarark_visuals/shaders/ground_surface.gdshader")
const LIQUID_SHADER = preload("res://addons/pulsarark_visuals/shaders/liquid_surface.gdshader")
const FOLIAGE_SHADER = preload("res://addons/pulsarark_visuals/shaders/foliage_wind.gdshader")
const ASSET_ROOT := "res://addons/pulsarark_visuals/assets/worlds/"
const CHUNK_SIZE := 16
const PROP_CHUNK_SIZE := 32
const MAX_PROPS := 8192
const PROP_KINDS := ["tree_broadleaf","tree_conifer","shrub","boulder","basalt_spire","ice_spire","container","antenna","ruin","habitat"]
const COLORS := {
    "grass":Color(0.24,0.35,0.17),"soil":Color(0.30,0.23,0.16),
    "sand":Color(0.65,0.49,0.27),"basalt":Color(0.16,0.15,0.17),
    "ice":Color(0.57,0.75,0.81),"concrete":Color(0.35,0.39,0.40),
    "metal":Color(0.29,0.35,0.40),"water":Color(0.04,0.22,0.29),
    "lava":Color(0.63,0.16,0.035),"regolith":Color(0.39,0.37,0.35)}
var material_cache: Dictionary = {}
var prop_mesh_cache: Dictionary = {}
var stats: Dictionary = {}
var surface_digest: String = ""

func surface_material(kind: String) -> ShaderMaterial:
    if material_cache.has(kind):return material_cache[kind]
    var mat := ShaderMaterial.new()
    var albedo := ASSET_ROOT+"materials/"+kind+"_albedo.png"
    if kind in ["water","lava"]:
        mat.shader=LIQUID_SHADER
        mat.set_shader_parameter("lava",kind=="lava")
        mat.set_shader_parameter("liquid_color",COLORS.get(kind,Color.GRAY))
        if ResourceLoader.exists(albedo):
            mat.set_shader_parameter("albedo_map",load(albedo))
            mat.set_shader_parameter("has_texture",true)
    else:
        mat.shader=GROUND_SHADER
        mat.set_shader_parameter("base_tint",COLORS.get(kind,Color.GRAY))
        mat.set_shader_parameter("texture_scale",3.0 if kind in ["grass","soil","regolith","sand"] else 2.0)
        var normal := ASSET_ROOT+"materials/"+kind+"_normal.png"
        var orm := ASSET_ROOT+"materials/"+kind+"_orm.png"
        if ResourceLoader.exists(albedo) and ResourceLoader.exists(normal) and ResourceLoader.exists(orm):
            mat.set_shader_parameter("albedo_map",load(albedo))
            mat.set_shader_parameter("normal_map",load(normal))
            mat.set_shader_parameter("orm_map",load(orm))
            mat.set_shader_parameter("has_textures",true)
            mat.set_shader_parameter("base_tint",Color.WHITE)
    material_cache[kind]=mat
    return mat

func add_quad(vertices: PackedVector3Array, normals: PackedVector3Array, uvs: PackedVector2Array, x: float, z: float, height: float) -> void:
    for point in [Vector3(x,height,z),Vector3(x,height,z+1),Vector3(x+1,height,z+1),
                  Vector3(x,height,z),Vector3(x+1,height,z+1),Vector3(x+1,height,z)]:
        vertices.append(point)
        normals.append(Vector3.UP)
        uvs.append(Vector2(point.x,point.z))

func build(surface: Dictionary) -> Dictionary:
    for child in get_children():
        remove_child(child)
        child.queue_free()
    surface_digest=str(surface.get("digest",""))
    stats={"ground_chunks":0,"ground_surfaces":0,"props":0,"prop_batches":0,"link_segments":0,"landmarks":0}
    var n: int=int(surface.get("size",0))
    var rows: Array=surface.get("tiles",[])
    var palette: Array=surface.get("palette",[])
    if n<12 or n>192 or rows.size()!=n or palette.is_empty():return stats
    for row in rows:
        if not row is Array or row.size()!=n:return stats
    for cz in range(0,n,CHUNK_SIZE):
        for cx in range(0,n,CHUNK_SIZE):
            var buckets: Dictionary={}
            for z in range(cz,mini(n,cz+CHUNK_SIZE)):
                for x in range(cx,mini(n,cx+CHUNK_SIZE)):
                    var index: int=clampi(int(rows[z][x]),0,palette.size()-1)
                    var kind: String=str(palette[index])
                    if not buckets.has(kind):buckets[kind]=[]
                    buckets[kind].append(Vector2i(x-cx,z-cz))
            var mesh := ArrayMesh.new()
            for kind in buckets:
                var vertices := PackedVector3Array()
                var normals := PackedVector3Array()
                var uvs := PackedVector2Array()
                var tangents := PackedFloat32Array()
                var height: float=-0.025 if kind in ["water","lava"] else 0.0
                for point in buckets[kind]:add_quad(vertices,normals,uvs,float(point.x),float(point.y),height)
                # World X/Z texture axes require a stable tangent basis for the
                # normal texture; importing no tangent silently flattens detail.
                for vertex in range(vertices.size()):tangents.append_array(PackedFloat32Array([1.0,0.0,0.0,-1.0]))
                var arrays: Array=[]
                arrays.resize(Mesh.ARRAY_MAX)
                arrays[Mesh.ARRAY_VERTEX]=vertices
                arrays[Mesh.ARRAY_NORMAL]=normals
                arrays[Mesh.ARRAY_TEX_UV]=uvs
                arrays[Mesh.ARRAY_TANGENT]=tangents
                mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,arrays)
                mesh.surface_set_material(mesh.get_surface_count()-1,surface_material(kind))
                stats["ground_surfaces"]+=1
            var instance := MeshInstance3D.new()
            instance.name="Ground_%d_%d" % [cx,cz]
            instance.mesh=mesh
            instance.cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
            instance.position=Vector3(cx,0,cz)
            add_child(instance)
            stats["ground_chunks"]+=1
    build_links(surface.get("links",[]))
    build_props(surface.get("props",[]))
    build_landmarks(surface.get("landmarks",[]))
    return stats.duplicate(true)

func gather_meshes(node: Node, parent_transform: Transform3D, result: Array) -> void:
    var transform := parent_transform
    if node is Node3D:transform=parent_transform*node.transform
    if node is MeshInstance3D and node.mesh!=null:
        var mesh: Mesh=node.mesh.duplicate()
        for index in range(mesh.get_surface_count()):
            var source: Material=node.get_active_material(index)
            if source is StandardMaterial3D and source.resource_name.begins_with("foliage_"):
                var leaves := ShaderMaterial.new()
                leaves.shader=FOLIAGE_SHADER
                leaves.set_shader_parameter("leaf_color",source.albedo_color)
                mesh.surface_set_material(index,leaves)
        result.append({"mesh":mesh,"transform":transform})
    for child in node.get_children():gather_meshes(child,transform,result)

func meshes_for_prop(kind: String) -> Array:
    if prop_mesh_cache.has(kind):return prop_mesh_cache[kind]
    var path := ASSET_ROOT+"props/"+kind+".glb"
    var result: Array=[]
    if kind in PROP_KINDS and ResourceLoader.exists(path):
        var packed: PackedScene=load(path)
        var scene := packed.instantiate()
        gather_meshes(scene,Transform3D.IDENTITY,result)
        scene.free()
    prop_mesh_cache[kind]=result
    return result

func build_props(props: Array) -> void:
    var groups: Dictionary={}
    for info in props.slice(0,MAX_PROPS):
        if not info is Dictionary:continue
        var kind: String=str(info.get("kind",""))
        var point: Array=info.get("pos",[])
        if kind not in PROP_KINDS or point.size()!=2:continue
        var cx: int=int(point[0])/PROP_CHUNK_SIZE
        var cz: int=int(point[1])/PROP_CHUNK_SIZE
        var key := "%d:%d:%s" % [cx,cz,kind]
        if not groups.has(key):groups[key]={"kind":kind,"cx":cx,"cz":cz,"entries":[]}
        var angle: float=float(int(info.get("rotation",0))%4)*PI*0.5
        var scale_value: float=clampf(float(info.get("scale",1.0)),0.2,2.5)
        var transform := Transform3D(Basis(Vector3.UP,angle).scaled(Vector3.ONE*scale_value),Vector3(float(point[0])+0.5,0,float(point[1])+0.5))
        groups[key]["entries"].append(transform)
        stats["props"]+=1
    for key in groups:
        var group: Dictionary=groups[key]
        var entries: Array=group["entries"]
        var origin := Vector3(int(group["cx"])*PROP_CHUNK_SIZE,0,int(group["cz"])*PROP_CHUNK_SIZE)
        var to_local := Transform3D(Basis.IDENTITY,-origin)
        for mesh_info in meshes_for_prop(group["kind"]):
            var multi := MultiMesh.new()
            multi.transform_format=MultiMesh.TRANSFORM_3D
            multi.mesh=mesh_info["mesh"]
            multi.instance_count=entries.size()
            multi.custom_aabb=AABB(Vector3(-4,-1,-4),Vector3(PROP_CHUNK_SIZE+8,14,PROP_CHUNK_SIZE+8))
            for index in range(entries.size()):multi.set_instance_transform(index,to_local*entries[index]*mesh_info["transform"])
            var instance := MultiMeshInstance3D.new()
            instance.name="Props_"+str(key).replace(":","_")+"_"+str(stats["prop_batches"])
            instance.multimesh=multi
            instance.position=origin
            instance.visibility_range_end=115.0
            instance.visibility_range_end_margin=10.0
            add_child(instance)
            stats["prop_batches"]+=1

func build_links(links: Array) -> void:
    var vertices := PackedVector3Array()
    var normals := PackedVector3Array()
    var seen: Dictionary={}
    for link in links:
        if not link is Dictionary:continue
        var points: Array=link.get("points",[])
        # Public link corridors are straight; their authoritative movement path
        # is a four-neighbour staircase. Paint the continuous centreline only.
        # Collision and the public list of drivable cells remain untouched.
        if points.size()>2:points=[points.front(),points.back()]
        for index in range(1,points.size()):
            var first_id: int=int(points[index-1][0])+int(points[index-1][1])*256
            var last_id: int=int(points[index][0])+int(points[index][1])*256
            var key := "%d:%d" % [mini(first_id,last_id),maxi(first_id,last_id)]
            if seen.has(key):continue
            seen[key]=true
            var a := Vector3(float(points[index-1][0])+0.5,0.018,float(points[index-1][1])+0.5)
            var b := Vector3(float(points[index][0])+0.5,0.018,float(points[index][1])+0.5)
            var delta := b-a
            if delta.length()<0.01:continue
            var side := Vector3(-delta.z,0,delta.x).normalized()*0.025
            for point in [a-side,b-side,b+side,a-side,b+side,a+side]:
                vertices.append(point)
                normals.append(Vector3.UP)
            stats["link_segments"]+=1
    if vertices.is_empty():return
    var arrays: Array=[]
    arrays.resize(Mesh.ARRAY_MAX)
    arrays[Mesh.ARRAY_VERTEX]=vertices
    arrays[Mesh.ARRAY_NORMAL]=normals
    var mesh := ArrayMesh.new()
    mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,arrays)
    var paint := StandardMaterial3D.new()
    paint.albedo_color=Color(0.67,0.64,0.45)
    paint.roughness=0.8
    paint.cull_mode=BaseMaterial3D.CULL_DISABLED
    var instance := MeshInstance3D.new()
    instance.name="InfrastructureRoadMarkings"
    instance.mesh=mesh
    instance.material_override=paint
    instance.cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    add_child(instance)

func build_landmarks(landmarks: Array) -> void:
    for info in landmarks.slice(0,48):
        if not info is Dictionary:continue
        var point: Array=info.get("pos",[])
        if point.size()!=2:continue
        var label := Label3D.new()
        label.name="Landmark_"+str(info.get("id",stats["landmarks"]))
        label.text=str(info.get("kind","site")).replace("_"," ").to_upper()
        label.position=Vector3(float(point[0])+0.5,1.8,float(point[1])+0.5)
        label.billboard=BaseMaterial3D.BILLBOARD_ENABLED
        label.modulate=Color(0.8,0.85,0.79,0.8)
        label.pixel_size=0.007
        label.font_size=24
        label.visibility_range_end=42
        add_child(label)
        stats["landmarks"]+=1
