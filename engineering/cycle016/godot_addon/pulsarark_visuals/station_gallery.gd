extends Node3D
## Asset-only gallery; it is not connected to the production game world.
@onready var camera: Camera3D = $Camera
var rotation_rate: float = 0.1

func _ready() -> void:
    camera.position = Vector3(0, 15, 32)
    camera.look_at(Vector3.ZERO)

func _process(delta: float) -> void:
    $Observatory.rotate_y(delta * rotation_rate)
    $Logistics.rotate_y(delta * rotation_rate * 0.7)
    $Shipyard.rotate_y(delta * rotation_rate * 0.45)
