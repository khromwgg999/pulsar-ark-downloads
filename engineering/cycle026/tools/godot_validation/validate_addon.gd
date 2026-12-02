extends SceneTree
const SCRIPTS = ["res://addons/pulsarark_visuals/hud_layout.gd", "res://addons/pulsarark_visuals/army_selection.gd", "res://addons/pulsarark_visuals/unit_motion.gd", "res://addons/pulsarark_visuals/order_feedback.gd", "res://addons/pulsarark_visuals/order_visuals.gd", "res://addons/pulsarark_visuals/celestial_gallery.gd", "res://addons/pulsarark_visuals/galaxy_preview.gd", "res://addons/pulsarark_visuals/operation_preview.gd", "res://addons/pulsarark_visuals/space_combat_preview.gd", "res://addons/pulsarark_visuals/station_gallery.gd", "res://addons/pulsarark_visuals/tactical_view.gd", "res://addons/pulsarark_visuals/terrain_view.gd", "res://addons/pulsarark_visuals/world_minimap.gd", "res://addons/pulsarark_visuals/visual_preview.gd"]
const SHADERS = ["res://addons/pulsarark_visuals/accretion_disc.gdshader", "res://addons/pulsarark_visuals/atmosphere_rim.gdshader", "res://addons/pulsarark_visuals/celestial_terrain.gdshader", "res://addons/pulsarark_visuals/gas_bands.gdshader", "res://addons/pulsarark_visuals/nebula_layers.gdshader", "res://addons/pulsarark_visuals/planet_surface.gdshader", "res://addons/pulsarark_visuals/planetary_ring.gdshader", "res://addons/pulsarark_visuals/pulsar_surface.gdshader", "res://addons/pulsarark_visuals/stellar_plasma.gdshader", "res://addons/pulsarark_visuals/shaders/ground_surface.gdshader", "res://addons/pulsarark_visuals/shaders/liquid_surface.gdshader", "res://addons/pulsarark_visuals/shaders/foliage_wind.gdshader"]
const SCENES = ["res://addons/pulsarark_visuals/celestial_gallery.tscn", "res://addons/pulsarark_visuals/galaxy_preview.tscn", "res://addons/pulsarark_visuals/operation_preview.tscn", "res://addons/pulsarark_visuals/space_combat_preview.tscn", "res://addons/pulsarark_visuals/station_gallery.tscn", "res://addons/pulsarark_visuals/visual_preview.tscn"]
func _initialize() -> void:
    call_deferred("run")
func run() -> void:
    for path in SCRIPTS:
        print("CHECK_SCRIPT "+path)
        var source: Script=load(path)
        if source==null or not source.can_instantiate():
            push_error("Script invalid: "+path)
            quit(1)
            return
    for path in SHADERS:
        print("CHECK_SHADER "+path)
        var shader: Shader=load(path)
        assert(shader!=null)
    for path in SCENES:
        print("CHECK_SCENE "+path)
        var packed: PackedScene=load(path)
        assert(packed!=null)
        var scene: Node=packed.instantiate()
        root.add_child(scene)
        await process_frame
        scene.queue_free()
        await process_frame
    print("PULSAR_ALL_ADDON_LOAD_OK "+JSON.stringify({"scripts":SCRIPTS.size(),"shader_resources":SHADERS.size(),"scenes":SCENES.size()}))
    quit()
