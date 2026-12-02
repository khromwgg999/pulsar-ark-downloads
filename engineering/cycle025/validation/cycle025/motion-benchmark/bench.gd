extends SceneTree
const ORIGINAL = preload("res://original_motion.gd")
const SKIP = preload("res://skip_motion.gd")

func _init() -> void:
    call_deferred("run")

func exercise(script: GDScript, count: int) -> Dictionary:
    var motion = script.new()
    var nodes: Dictionary = {}
    var entities: Array = []
    for index in range(count):
        var node := Node3D.new()
        root.add_child(node)
        var id_value: String="owned-%d" % index
        nodes[id_value]=node
        entities.append({"id":id_value,"side":"human","kind":"rover","pos":[index%32,index/32],"footprint":[1,1]})
    var snapshot := {"tick":10,"size":192,"side":"human","ruleset":10,"surface":{"version":1,"digest":"synthetic"},"entities":entities}
    motion.sync(snapshot,nodes)
    for index in range(100):motion.advance(1.0/60.0,nodes)
    var samples: Array[float] = []
    for sample in range(5):
        var started := Time.get_ticks_usec()
        for frame in range(1000):motion.advance(1.0/60.0,nodes)
        samples.append(float(Time.get_ticks_usec()-started)/1000.0)
    samples.sort()
    var median: float=samples[2]
    var intact: bool=motion.active_count()==0 and nodes.size()==count
    for entity in entities:
        var expected := Vector3(float(entity["pos"][0])+0.5,0,float(entity["pos"][1])+0.5)
        intact=intact and nodes[entity["id"]].position.is_equal_approx(expected)
    for node in nodes.values():node.free()
    return {"units":count,"settled_frames_per_sample":1000,"sample_count":5,
        "median_us_per_advance":median,"sorted_samples_us":samples,"positions_intact":intact}

func run() -> void:
    var results: Array = []
    for count in [128,512]:
        results.append({"original":exercise(ORIGINAL,count),"skip_settled":exercise(SKIP,count)})
    var report := {"scope":"Synthetic Node3D helper CPU only; no actual rendering, full scene, Android or network.","engine":Engine.get_version_info(),"results":results}
    var file := FileAccess.open("res://results.json",FileAccess.WRITE)
    file.store_string(JSON.stringify(report,"  ")+"\n")
    print("PULSAR_MOTION_CPU "+JSON.stringify(report))
    quit(0)
