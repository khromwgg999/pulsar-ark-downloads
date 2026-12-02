extends "res://addons/pulsarark_visuals/operation_preview.gd"
var commands: Array=[]
func send(method: int, _endpoint: String, payload: Dictionary={}) -> void:
    if method==HTTPClient.METHOD_POST:commands.append(payload.duplicate(true))
