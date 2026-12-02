extends RefCounted
## Pixel safe areas must be converted before they meet logical Control geometry.
static func safe_rect_from_screen(screen_area: Rect2, local_to_screen: Transform2D, local_bounds: Rect2) -> Rect2:
    if not screen_area.has_area() or is_zero_approx(local_to_screen.determinant()):return local_bounds
    var converted: Rect2=local_to_screen.affine_inverse()*screen_area
    var clipped: Rect2=converted.intersection(local_bounds)
    return clipped if clipped.has_area() else local_bounds

static func rects(area: Rect2, text_scale: float, has_result: bool, metrics: Dictionary={}) -> Dictionary:
    var margin: float=8.0 if area.size.x<720.0 else 12.0
    var inside:=area.grow(-margin)
    var portrait: bool=inside.size.x<720.0 and inside.size.y>inside.size.x
    var gap: float=6.0
    var deck_width: float=minf(clampf(inside.size.x*0.32,260.0,340.0),inside.size.x*0.48)
    var field_width: float=inside.size.x if portrait else maxf(0.0,inside.size.x-deck_width-gap)
    var header_height: float=44.0
    var resources_height: float=float(metrics.get("resources",ceil(44.0*text_scale)))
    var status_height: float=0.0 if has_result else float(metrics.get("status",ceil(44.0*text_scale)))
    var header:=Rect2(inside.position,Vector2(field_width,header_height))
    var resources:=Rect2(Vector2(inside.position.x,header.end.y+gap),Vector2(field_width,resources_height))
    var status:=Rect2(Vector2(inside.position.x,resources.end.y+2.0),Vector2(field_width,status_height))
    var result_height: float=float(metrics.get("result",ceil(24.0*text_scale))) if has_result else 0.0
    var result:=Rect2(Vector2(inside.position.x,status.end.y+gap),Vector2(field_width,result_height))
    var content_y: float=result.end.y+gap if has_result else status.end.y+gap
    var content:=Rect2(Vector2(inside.position.x,content_y),Vector2(field_width,maxf(0.0,inside.end.y-content_y)))
    var world: Rect2
    var deck: Rect2
    if portrait:
        var deck_height: float=minf(maxf(220.0,content.size.y*0.46),maxf(0.0,content.size.y-150.0-gap))
        deck=Rect2(Vector2(content.position.x,content.end.y-deck_height),Vector2(content.size.x,deck_height))
        world=Rect2(content.position,Vector2(content.size.x,maxf(0.0,deck.position.y-content.position.y-gap)))
    else:
        # Commands use all available height. Battle notices occupy only the
        # map column, so a short landscape screen keeps a useful scroll area.
        deck=Rect2(Vector2(inside.end.x-deck_width,inside.position.y),Vector2(deck_width,inside.size.y))
        world=content
    return {"portrait":portrait,"header":header,"resources":resources,"status":status,"result":result,"world":world,"deck":deck}
