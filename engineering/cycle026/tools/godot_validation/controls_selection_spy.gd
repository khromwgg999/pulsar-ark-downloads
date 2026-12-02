extends "res://addons/pulsarark_visuals/operation_preview.gd"
var commands: Array=[]
func send_action(payload: Dictionary) -> void:
    if not operation_finished():commands.append(payload.duplicate(true))
