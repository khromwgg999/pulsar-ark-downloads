extends SceneTree
var ui: Control

func _initialize() -> void:
    call_deferred("run")

func response() -> void:
    var start := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-start<4500:
        await create_timer(0.01).timeout
    assert(not ui.busy,"HTTP request must finish")
    assert(ui.pending.is_empty(),"No pending command after acknowledged response")

func run() -> void:
    ui=load("res://addons/pulsarark_visuals/space_combat_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    ui.token.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    ui.refresh()
    await response()
    assert(ui.state["roster"]["ships"].size()==3)
    assert(ui.ship_cards.size()==3)
    assert(ui.ship_selector.item_count==4)
    ui.select_card(1)
    var selected: String=ui.selected_ship
    ui.command("attack")
    await response()
    assert(ui.state["battle"]["enemy_hp"]==80)
    assert(ui.state["battle"]["ships"][1]["stance"]=="attack")
    assert(ui.order_hint.text.contains("other ships GUARD"))
    ui.automatic(1)
    await response()
    assert(ui.state["battle"]["revision"]==2)
    assert(ui.auto_trace.text.contains("Autopilot"))
    ui.ship_selector.select(0)
    ui.select_ship(0)
    ui.command("attack")
    await response()
    assert(ui.state["battle"]["state"]=="won")
    var history: Dictionary=ui.state["battle"].duplicate(true)
    var repair_index := -1
    for index in range(ui.roster_members().size()):
        var condition: Dictionary=ui.roster_members()[index]["condition"]
        if condition["hp"]<condition["max_hp"]:repair_index=index
    assert(repair_index>=0)
    ui.select_card(repair_index)
    assert(not ui.repair_button.disabled)
    ui.repair()
    await response()
    assert(ui.current_ship()["condition"]["hp"]==100)
    assert(ui.current_ship()["condition"]["temperature"]==0)
    assert(ui.state["battle"]==history)
    print("PULSAR_GODOT_SMOKE_OK "+JSON.stringify({"ships":ui.ship_cards.size(),"individual_orders":true,"auto_manual_switch":true,"selected_repair":true,"frozen_report":true,"revision":history["revision"]}))
    quit()
