"""Blender Cycles CPU review of original RTS assets and public map snapshots.

Run through capture_worlds.py, or blender --background --python this_file -- ...
This is explicitly an asset/material preview. It does not validate Godot's GPU
shaders, game UI, Android performance, or an ordinary paid match.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from time import monotonic

import bpy
import _cycles
from mathutils import Matrix, Vector


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixtures', type=Path, required=True)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--samples', type=int, default=24)
    parser.add_argument('--resolution', type=int, default=960)
    return parser.parse_args(sys.argv[sys.argv.index('--') + 1:])


def main():
    args = arguments()
    fixtures = json.loads(args.fixtures.read_text(encoding='utf-8'))
    args.output.mkdir(parents=True, exist_ok=True)
    asset_cache = {}
    ground_materials = {}
    source_hashes = {}
    font_path = Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
    font = bpy.data.fonts.load(str(font_path)) if font_path.is_file() else None

    def note(path):
        source_hashes[str(path.relative_to(args.assets))] = hashlib.sha256(path.read_bytes()).hexdigest()

    def image(path, color=True):
        note(path)
        value = bpy.data.images.load(str(path), check_existing=True)
        if not color:
            value.colorspace_settings.name = 'Non-Color'
        return value

    def surface_material(kind):
        if kind in ground_materials:
            return ground_materials[kind]
        mat = bpy.data.materials.new('Surface_' + kind)
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        bsdf = nodes.get('Principled BSDF')
        albedo = nodes.new('ShaderNodeTexImage')
        albedo.image = image(args.assets / 'materials' / (kind + '_albedo.png'))
        links.new(albedo.outputs['Color'], bsdf.inputs['Base Color'])
        normal_texture = nodes.new('ShaderNodeTexImage')
        normal_texture.image = image(args.assets / 'materials' / (kind + '_normal.png'), False)
        normal = nodes.new('ShaderNodeNormalMap')
        normal.inputs['Strength'].default_value = 0.48
        links.new(normal_texture.outputs['Color'], normal.inputs['Color'])
        links.new(normal.outputs['Normal'], bsdf.inputs['Normal'])
        orm = nodes.new('ShaderNodeTexImage')
        orm.image = image(args.assets / 'materials' / (kind + '_orm.png'), False)
        channels = nodes.new('ShaderNodeSeparateColor')
        links.new(orm.outputs['Color'], channels.inputs['Color'])
        links.new(channels.outputs['Green'], bsdf.inputs['Roughness'])
        links.new(channels.outputs['Blue'], bsdf.inputs['Metallic'])
        if kind == 'lava':
            links.new(albedo.outputs['Color'], bsdf.inputs['Emission Color'])
            bsdf.inputs['Emission Strength'].default_value = 0.8
        if kind == 'water':
            bsdf.inputs['Roughness'].default_value = 0.3
        ground_materials[kind] = mat
        return mat

    def simple_material(name, color, emission=0):
        existing = bpy.data.materials.get(name)
        if existing:
            return existing
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*color, 1)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get('Principled BSDF')
        bsdf.inputs['Base Color'].default_value = (*color, 1)
        bsdf.inputs['Roughness'].default_value = 0.75
        if emission:
            bsdf.inputs['Emission Color'].default_value = (*color, 1)
            bsdf.inputs['Emission Strength'].default_value = emission
        return mat

    def loaded_asset(relative):
        if relative in asset_cache:
            return asset_cache[relative]
        path = args.assets / relative
        if not path.is_file():
            raise RuntimeError('Missing actual source mesh: ' + str(path))
        note(path)
        previous = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(path))
        added = [obj for obj in bpy.data.objects if obj not in previous]
        meshes = []
        for obj in added:
            if obj.type == 'MESH':
                meshes.append((obj, obj.matrix_world.copy()))
            for collection in list(obj.users_collection):
                collection.objects.unlink(obj)
        if not meshes:
            raise RuntimeError('Source mesh has no geometry: ' + relative)
        asset_cache[relative] = meshes
        return meshes

    def instantiate(relative, x, z, scale=1.0, rotation=0.0):
        placement = Matrix.Translation((x, -z, 0)) @ Matrix.Rotation(rotation, 4, 'Z') @ Matrix.Scale(scale, 4)
        count = 0
        for source, source_transform in loaded_asset(relative):
            obj = source.copy()
            obj.data = source.data
            obj.parent = None
            bpy.context.scene.collection.objects.link(obj)
            obj.matrix_world = placement @ source_transform
            count += 1
        return count

    def ground(snapshot):
        surface = snapshot['surface']
        n = int(surface['size'])
        vertices = [(x, -z, 0) for z in range(n+1) for x in range(n+1)]
        faces = []
        for z in range(n):
            for x in range(n):
                i = z*(n+1)+x
                faces.append((i, i+n+1, i+n+2, i+1))
        mesh = bpy.data.meshes.new('Merged public terrain')
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        obj = bpy.data.objects.new('Merged public terrain', mesh)
        bpy.context.scene.collection.objects.link(obj)
        for kind in surface['palette']:
            mesh.materials.append(surface_material(kind))
        uv = mesh.uv_layers.new(name='WorldTiling')
        for polygon in mesh.polygons:
            x, z = polygon.index % n, polygon.index // n
            polygon.material_index = int(surface['tiles'][z][x])
            kind = surface['palette'][polygon.material_index]
            scale = 3.0 if kind in ('grass', 'soil', 'regolith', 'sand') else 2.0
            for loop_index in polygon.loop_indices:
                point = mesh.vertices[mesh.loops[loop_index].vertex_index].co
                uv.data[loop_index].uv = (point.x/scale, -point.y/scale)
        return len(faces)

    def road_markings(surface):
        vertices, faces = [], []
        seen = set()
        for link in surface.get('links', []):
            points = link.get('points', [])
            # Same display-only centreline as terrain_view.gd. The authoritative
            # four-neighbour corridor and blocked cells are not changed.
            if len(points) > 2:
                points = [points[0], points[-1]]
            for first, last in zip(points, points[1:]):
                key = tuple(sorted((tuple(first), tuple(last))))
                if key in seen:
                    continue
                seen.add(key)
                a = Vector((first[0]+0.5, -first[1]-0.5, 0.018))
                b = Vector((last[0]+0.5, -last[1]-0.5, 0.018))
                delta = b-a
                if delta.length < 0.01:
                    continue
                side = Vector((-delta.y, delta.x, 0)).normalized()*0.025
                start = len(vertices)
                vertices.extend((a-side, b-side, b+side, a+side))
                faces.append(tuple(range(start, start+4)))
        if not faces:
            return
        mesh = bpy.data.meshes.new('Infrastructure road markings')
        mesh.from_pydata(vertices, [], faces)
        mesh.materials.append(simple_material('Road paint', (0.67, 0.64, 0.45)))
        obj = bpy.data.objects.new('Infrastructure road markings', mesh)
        bpy.context.scene.collection.objects.link(obj)

    def setup_scene(profile, focus, span):
        for obj in list(bpy.context.scene.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        scene = bpy.context.scene
        scene.render.engine = 'CYCLES'
        scene.cycles.device = 'CPU'
        scene.cycles.samples = args.samples
        scene.cycles.use_denoising = bool(_cycles.with_openimagedenoise)
        scene.cycles.max_bounces = 4
        scene.cycles.diffuse_bounces = 2
        scene.cycles.glossy_bounces = 2
        scene.render.resolution_x = args.resolution
        scene.render.resolution_y = int(args.resolution*2/3)
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = 'PNG'
        scene.render.film_transparent = False
        scene.world.use_nodes = True
        background = scene.world.node_tree.nodes.get('Background')
        background.inputs['Color'].default_value = (0.33,0.43,0.55,1)
        background.inputs['Strength'].default_value = 0.65
        bpy.ops.object.light_add(type='SUN', location=(0,0,30))
        sun = bpy.context.object
        sun.rotation_euler = (math.radians(36),math.radians(-25),math.radians(-28))
        sun.data.energy = 2.4
        sun.data.angle = math.radians(6)
        if profile == 'volcanic_caldera':
            sun.data.color = (1.0,0.65,0.43)
            background.inputs['Color'].default_value = (0.25,0.21,0.26,1)
        elif profile == 'ice_shelf':
            sun.data.color = (0.84,0.94,1.0)
        elif profile == 'lunar_crater':
            background.inputs['Strength'].default_value = 0.28
        bpy.ops.object.camera_add()
        camera = bpy.context.object
        target = Vector((focus[0]+0.5,-focus[1]-0.5,0))
        camera.location = target + Vector((span*0.38,-span*0.6,span*0.85))
        camera.rotation_euler = (target-camera.location).to_track_quat('-Z','Y').to_euler()
        camera.data.type = 'ORTHO'
        camera.data.ortho_scale = span
        camera.data.clip_end = 1500
        scene.camera = camera
        scene.view_settings.view_transform = 'AgX'
        return scene

    def captions(scene, capture, snapshot):
        """Render provenance inside the raw PNG; it cannot be lost as a caption."""
        camera = scene.camera
        width = camera.data.ortho_scale
        height = width * scene.render.resolution_y / scene.render.resolution_x

        def ink(name, color):
            mat = bpy.data.materials.get(name)
            if mat:
                return mat
            mat = bpy.data.materials.new(name)
            mat.use_nodes = True
            nodes = mat.node_tree.nodes
            nodes.clear()
            emission = nodes.new('ShaderNodeEmission')
            emission.inputs['Color'].default_value = (*color, 1)
            output = nodes.new('ShaderNodeOutputMaterial')
            mat.node_tree.links.new(emission.outputs[0], output.inputs['Surface'])
            return mat

        def overlay(obj):
            bpy.context.scene.collection.objects.link(obj)
            obj.parent = camera
            obj.visible_shadow = False
            obj.visible_diffuse = False
            obj.visible_glossy = False

        for bottom, top in ((height/2-width*0.05, height/2),
                            (-height/2, -height/2+width*0.04)):
            mesh = bpy.data.meshes.new('Caption background')
            mesh.from_pydata([(-width/2,bottom,-1.1),(width/2,bottom,-1.1),
                              (width/2,top,-1.1),(-width/2,top,-1.1)], [], [(0,1,2,3)])
            mesh.materials.append(ink('Caption dark', (0.008,0.017,0.026)))
            overlay(bpy.data.objects.new('Caption background', mesh))
        title = capture['name'].replace('_', ' ').upper()
        if capture['source'] == 'factions':
            title += ' | 8 ORIGINAL ROLE MODELS'
        else:
            title += ' | ' + str(snapshot['size']) + ' x ' + str(snapshot['size'])
        for text, y, scale in (
                (title,height/2-width*0.033,0.022),
                ('ASSET / LAYOUT PREVIEW | BLENDER CYCLES CPU | NOT A GODOT CAPTURE',
                 -height/2+width*0.014,0.016)):
            curve = bpy.data.curves.new('Render provenance', 'FONT')
            curve.body = text
            curve.size = width*scale
            if font:
                curve.font = font
            curve.materials.append(ink('Caption text', (0.83,0.91,0.95)))
            obj = bpy.data.objects.new('Render provenance', curve)
            overlay(obj)
            obj.location = (-width*0.475,y,-1.0)

    files = []
    for capture in fixtures['captures']:
        start = monotonic()
        snapshot = fixtures[capture['source']][capture['index']]
        surface = snapshot['surface']
        focus = capture['focus']
        span = float(capture['span'])
        scene = setup_scene(surface['profile_id'], focus, span)
        ground_quads = ground(snapshot)
        road_markings(surface)
        props = 0
        for prop in surface.get('props', []):
            x, z = prop['pos']
            if abs(x-focus[0]) > span*1.1 or abs(z-focus[1]) > span*1.1:
                continue
            instantiate('props/' + prop['kind'] + '.glb', x+0.5, z+0.5,
                        float(prop.get('scale',1)), int(prop.get('rotation',0))*math.pi/2)
            props += 1
        entities = 0
        for entity in snapshot.get('entities', []):
            x, z = entity['pos']
            if abs(x-focus[0]) > span*1.1 or abs(z-focus[1]) > span*1.1:
                continue
            width, depth = entity.get('footprint',[1,1])
            instantiate(entity.get('faction','ark') + '/' + entity['kind'] + '.glb',
                        x+width/2,z+depth/2)
            entities += 1
            if capture['source'] == 'factions':
                bpy.ops.object.text_add(location=(x+width/2,-z-depth/2,2.1 if entity['kind'] in ('hq','factory','refinery','generator') else 1.1))
                label = bpy.context.object
                label.rotation_euler = scene.camera.rotation_euler
                label.data.body = entity.get('name',entity['kind'])
                label.data.align_x = 'CENTER'
                label.data.size = 0.27
                if font:
                    label.data.font = font
                label.data.materials.append(simple_material('Asset label',(0.9,0.95,1.0),0.5))
        captions(scene, capture, snapshot)
        target = args.output / (capture['name'] + '.png')
        if target.exists():
            raise RuntimeError('Refusing to replace prior render: ' + str(target))
        scene.render.filepath = str(target)
        bpy.ops.render.render(write_still=True)
        files.append({'name':capture['name'],'file':target.name,'seconds':round(monotonic()-start,3),
                      'ground_quads':ground_quads,'instanced_props':props,'public_entities':entities,
                      'width':scene.render.resolution_x,'height':scene.render.resolution_y,
                      'sha256':hashlib.sha256(target.read_bytes()).hexdigest()})
        print('PULSAR_BLENDER_FRAME '+json.dumps(files[-1]), flush=True)
    evidence = {'renderer':'Blender '+bpy.app.version_string+' / Cycles CPU',
                'samples':args.samples,'denoising':bool(_cycles.with_openimagedenoise),
                'prepared_public_fixtures':True,
                'source_models_replaced_with_primitives':False,
                'godot_gpu_verified':False,'android_performance_verified':False,
                'files':files,'source_sha256':source_hashes}
    (args.output/'blender-render-evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('PULSAR_BLENDER_WORLDS_OK '+json.dumps(evidence,ensure_ascii=False))


if __name__ == '__main__':
    main()
