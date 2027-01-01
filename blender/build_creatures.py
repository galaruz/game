"""Original skinned invasion cast, Blender 5.3; no external assets or packages.

blender --background --factory-startup --python-exit-code 1 --python
  blender/build_creatures.py -- [--verify | --review] [--round 0|1|2]
Only the script and assets/creatures.glb belong in the project. Bake intermediates,
renders and inspection reports are written to %TEMP%/wt-creatures.
Coordinates in modelling helpers are metres, Y up, facing +Z.
"""
import argparse
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Vector, Matrix

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets' / 'creatures.glb'
TEMP = Path(tempfile.gettempdir()) / 'wt-creatures'
NAMES = ['civA', 'civB', 'civC', 'zombieA', 'zombieB', 'stalker', 'lurker']
HEIGHTS = dict(zip(NAMES, [1.68, 1.80, 1.72, 1.79, 1.86, 2.30, .70]))
BUDGETS = {n: 8400 for n in NAMES}
CLIPS = {
    'civ': {'idle_scared': (2, True), 'run': (.6, True), 'cower': (2, True), 'fall': (1.4, False)},
    'zombie': {'idle': (2.4, True), 'walk': (1.6, True), 'run': (.8, True), 'attack': (.9, False), 'die': (1.6, False)},
    'stalker': {'idle': (2.4, True), 'walk': (1.6, True), 'run': (.8, True), 'attack': (1.2, False), 'die': (1.6, False)},
    'lurker': {'idle': (2, True), 'run': (.8, True), 'leap': (.6, False), 'attack': (.9, False), 'die': (1.2, False)},
}
FPS = 30
SPEED = {'civ': (1.2, 2.6), 'zombie': (.6, 1.8), 'stalker': (1.2, 4.2), 'lurker': (1, 1)}  # metres per second the walk/run clips are made for
DUTY = {'walk': .5, 'run': .36}  # share of a cycle one foot stays planted; running has a flight phase


def family(name):
    return 'civ' if name.startswith('civ') else 'zombie' if name.startswith('zombie') else name


def xyz(p):
    return Vector((p[0], -p[2], p[1]))


def game(p):
    return Vector((p[0], p[2], -p[1]))


def select(objects):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def apply(o, modifier):
    select([o])
    bpy.ops.object.modifier_apply(modifier=modifier.name)


def triangles(o):
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


def add_bone(bones, name, a, b, parent=None):
    bones[name] = (Vector(a), Vector(b), parent)


def make_rig(name, bones):
    data = bpy.data.armatures.new(name+'_skeleton')
    rig = bpy.data.objects.new(name+'_armature', data)
    bpy.context.collection.objects.link(rig)
    select([rig])
    bpy.ops.object.mode_set(mode='EDIT')
    for key, (a, b, parent) in bones.items():
        eb = data.edit_bones.new(name+'_'+key)
        eb.head, eb.tail = xyz(a), xyz(b)
        if parent:
            eb.parent = data.edit_bones[name+'_'+parent]
        eb.use_deform = True
    bpy.ops.object.mode_set(mode='OBJECT')
    rig.show_in_front = True
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'
    return rig


def device(samples=12):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    prefs = bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        gpu = [d for d in prefs.devices if d.type == 'OPTIX']
        if gpu:
            for d in prefs.devices:
                d.use = d in gpu
            scene.cycles.device = 'GPU'
            return
    except RuntimeError:
        pass
    scene.cycles.device = 'CPU'


# ---- People come from MPFB2 (MakeHuman, CC0 output and CC0 system assets), installed as a Blender extension.
ATLAS, TILES = (4096, 2048), (4, 2)
SPECS = {
    'civA': dict(gender=0, age=.42, weight=.45, muscle=.5, race='caucasian', skin='young_caucasian_female', hair='ponytail01',
                 clothes=['female_casualsuit01', 'shoes05'], eyes='green', tint=(.95, .30, .24), face='fear'),
    'civB': dict(gender=1, age=.58, weight=.72, muscle=.5, race='african', skin='middleage_african_male', hair='short04',
                 clothes=['male_casualsuit05', 'shoes02'], eyes='brown', face='fear'),
    'civC': dict(gender=1, age=.88, weight=.58, muscle=.35, race='asian', skin='old_asian_male', hair='short01', hair_tint=(3.2, 3.2, 3.3),
                 clothes=['male_casualsuit03', 'shoes01'], eyes='brown', face='fear'),
    'zombieA': dict(gender=1, age=.55, weight=.25, muscle=.5, race='caucasian', skin='middleage_caucasian_male', hair='short02',
                 clothes=['male_worksuit01', 'shoes03'], eyes='ice', face='snarl'),
    'zombieB': dict(gender=0, age=.60, weight=.22, muscle=.45, race='caucasian', skin='middleage_caucasian_female', hair='long01',
                 clothes=['female_elegantsuit01', 'shoes04'], eyes='ice', face='snarl'),
    'stalker': dict(gender=1, age=.80, weight=.0, muscle=.62, race='caucasian', skin='old_caucasian_male', face='maw'),
    'lurker': dict(gender=1, age=.85, weight=.0, muscle=.40, race='asian', skin='old_asian_male', hair='long01', hair_tint=(.25, .25, .28), face='maw'),
}
FACES = {
    'fear': {'mouth-open': .30, 'mouth-retraction': .5, 'eyebrows-left-inner-up': 1, 'eyebrows-right-inner-up': 1, 'eye-left-opened-up': .7, 'eye-right-opened-up': .7},
    'snarl': {'mouth-open': .55, 'mouth-upward-retraction': .9, 'mouth-depression-retraction': .6, 'nose-compression': .8, 'eyebrows-left-down': 1, 'eyebrows-right-down': 1},
    'maw': {'mouth-open': 1, 'mouth-upward-retraction': 1, 'mouth-depression-retraction': 1, 'mouth-retraction': 1, 'nose-compression': 1, 'eye-left-closure': 1, 'eye-right-closure': 1},
}
# game_engine bones (MakeHuman left is +X) merged into the game's small skeleton.
MERGE = {'Root': 'pelvis', 'pelvis': 'pelvis', 'spine_01': 'spine', 'spine_02': 'spine', 'spine_03': 'chest', 'neck_01': 'neck', 'head': 'head'}
for _side, _s in [('l', 'R'), ('r', 'L')]:
    MERGE.update({a+_side: b+_s for a, b in [('clavicle_', 'clav'), ('upperarm_', 'upper'), ('lowerarm_', 'fore'), ('hand_', 'hand'), ('thumb_01_', 'hand'),
        ('thumb_02_', 'hand'), ('thumb_03_', 'hand'), ('thigh_', 'thigh'), ('calf_', 'shin'), ('foot_', 'foot'), ('ball_', 'foot')]})
    for _finger, _n in [('index', '0'), ('middle', '0'), ('ring', '1'), ('pinky', '1')]:
        for _k in '123':
            MERGE[_finger+'_0'+_k+'_'+_side] = 'finger'+_s+_n


def mpfb(path):
    import importlib
    return importlib.import_module('bl_ext.user_default.mpfb.'+path)


def asset(*parts):
    path = Path(mpfb('services.locationservice').LocationService.get_user_data()).joinpath(*parts)
    assert path.exists(), path
    return str(path)


def texture_of(mhmat, key):
    for line in open(mhmat, encoding='utf8', errors='ignore'):
        words = line.split()
        if words and words[0]==key:
            path = Path(mhmat).parent/words[1]
            return str(path) if path.exists() else None


def surface(name, kind, style, mhmat, tint=(1, 1, 1), marks=None):
    """Emission sockets hold what is baked: colour and alpha; the principled node is only used for normals."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    p = n.get('Principled BSDF')
    def node(kind_, **inputs):
        x = n.new(kind_)
        for k, v in inputs.items():
            x.inputs[k.replace('_', ' ')].default_value = v
        return x
    uv = n.new('ShaderNodeUVMap')
    uv.uv_map = 'src'
    diffuse = n.new('ShaderNodeTexImage')
    diffuse.image = bpy.data.images.load(texture_of(mhmat, 'diffuseTexture'), check_existing=True)
    l.new(uv.outputs[0], diffuse.inputs[0])
    colour = diffuse.outputs[0]
    # Wounds are placed on the original human, before limbs are stretched or folded.
    origin = n.new('ShaderNodeAttribute')
    origin.attribute_name = 'origin'
    position = origin.outputs['Vector']
    def mix(a, b, factor, blend='MIX'):
        x = n.new('ShaderNodeMix')
        x.data_type, x.blend_type = 'RGBA', blend
        for socket, value in [(x.inputs[0], factor), (x.inputs[6], a), (x.inputs[7], b)]:
            if hasattr(value, 'is_output'):
                l.new(value, socket)
            else:
                socket.default_value = value if not isinstance(value, tuple) else (*value, 1)
        return x.outputs[2]
    def remap(value, lo, hi, top=1):
        x = n.new('ShaderNodeMapRange')
        l.new(value, x.inputs[0])
        x.inputs[1].default_value, x.inputs[2].default_value, x.inputs[4].default_value = lo, hi, top
        return x.outputs[0]
    def noise(scale, detail=5):
        x = node('ShaderNodeTexNoise', Scale=scale, Detail=detail)
        l.new(position, x.inputs[0])
        return x.outputs[0]
    def near(point, r0, r1, top=1):
        x = n.new('ShaderNodeVectorMath')
        x.operation = 'DISTANCE'
        l.new(position, x.inputs[0])
        x.inputs[1].default_value = point
        # Ragged border instead of a perfect ball.
        add = n.new('ShaderNodeMath')
        l.new(x.outputs['Value'], add.inputs[0])
        scaled = n.new('ShaderNodeMath')
        scaled.operation = 'MULTIPLY'
        l.new(noise(60), scaled.inputs[0])
        scaled.inputs[1].default_value = r0*.9
        l.new(scaled.outputs[0], add.inputs[1])
        return remap(add.outputs[0], r1+r0*.45, r0+r0*.45, top)
    def product(a, b):
        x = n.new('ShaderNodeMath')
        x.operation = 'MULTIPLY'
        l.new(a, x.inputs[0])
        l.new(b, x.inputs[1])
        return x.outputs[0]
    def veins(scale, width):
        x = node('ShaderNodeTexVoronoi', Scale=scale)
        x.feature = 'DISTANCE_TO_EDGE'
        warp = n.new('ShaderNodeMix')
        warp.data_type = 'VECTOR'
        warp.inputs[0].default_value = .10
        l.new(position, warp.inputs[4])
        wn = node('ShaderNodeTexNoise', Scale=9)
        l.new(position, wn.inputs[0])
        l.new(wn.outputs[1], warp.inputs[5])
        l.new(warp.outputs[1], x.inputs[0])
        return remap(x.outputs[0], width, 0)
    bump = None
    if tint!=(1, 1, 1):
        # Recolour through luminance so a printed blue shirt can become another colour.
        bw = n.new('ShaderNodeRGBToBW')
        l.new(colour, bw.inputs[0])
        if kind=='hair':
            colour = mix(colour, tint, 1, 'MULTIPLY')
        else:
            sep = n.new('ShaderNodeSeparateColor')
            l.new(colour, sep.inputs[0])
            shirt = n.new('ShaderNodeMath')
            shirt.operation = 'SUBTRACT'
            l.new(sep.outputs[2], shirt.inputs[0])
            l.new(sep.outputs[0], shirt.inputs[1])
            bright = mix((0, 0, 0), tint, remap(bw.outputs[0], 0, .16))
            colour = mix(colour, bright, remap(shirt.outputs[0], .16, .26))
    if style=='zombie' and kind=='skin':
        grey = node('ShaderNodeHueSaturation', Saturation=.38)
        l.new(colour, grey.inputs['Color'])
        colour = mix(grey.outputs[0], (.50, .60, .47), 1, 'MULTIPLY')
        colour = mix(colour, (.11, .045, .055), remap(noise(11), .52, .70, .8))
        colour = mix(colour, (.10, .075, .12), product(veins(34, .05), remap(noise(8), .46, .66, .7)))
        bump = noise(38)
    if style=='zombie' and kind in ['cloth', 'shoe']:
        colour = mix(colour, (.42, .36, .27), .75, 'MULTIPLY')
        colour = mix(colour, (.035, .028, .02), remap(noise(6), .48, .68, .75))
        colour = mix(colour, (.13, .006, .005), remap(noise(4.6, 9), .60, .64, .9))
    if style=='zombie' and kind=='hair':
        colour = mix(colour, (.35, .33, .28), .8, 'MULTIPLY')
    if style=='alien' and kind=='skin':
        grey = node('ShaderNodeHueSaturation', Saturation=.12)
        l.new(colour, grey.inputs['Color'])
        colour = mix(grey.outputs[0], (.085, .078, .095), 1, 'MULTIPLY')
        colour = mix(colour, (.095, .016, .020), remap(noise(7), .48, .66, .85))
        colour = mix(colour, (.21, .17, .15), remap(noise(3.1), .56, .74, .6))
        colour = mix(colour, (.14, .02, .035), product(veins(21, .05), remap(noise(6), .42, .6)))
        # Ribs and wet pores.
        ribs = node('ShaderNodeTexWave', Scale=7.5, Distortion=3.2, Detail=1)
        ribs.bands_direction = 'Z'
        l.new(position, ribs.inputs[0])
        xyz_ = n.new('ShaderNodeSeparateXYZ')
        l.new(position, xyz_.inputs[0])
        lower, upper = remap(xyz_.outputs[2], 1.02, 1.10), remap(xyz_.outputs[2], 1.36, 1.28)
        side = n.new('ShaderNodeMath')
        side.operation = 'ABSOLUTE'
        l.new(xyz_.outputs[0], side.inputs[0])
        cage = product(product(ribs.outputs[1], remap(side.outputs[0], .17, .13, .45)), product(lower, upper))
        add = n.new('ShaderNodeMath')
        l.new(noise(30), add.inputs[0])
        l.new(cage, add.inputs[1])
        bump = add.outputs[0]

    if style!='civ' and kind=='skin' and marks:
        for eye in marks['eyes']:
            colour = mix(colour, (.022, .012, .016), near(eye, .010, .034, .92))
        colour = mix(colour, (.10, .004, .004), near(marks['mouth'], .020, .066, .93))
    if style!='civ' and kind=='teeth':
        colour = mix(colour, (.44, .33, .17) if style=='zombie' else (.62, .55, .42), 1, 'MULTIPLY')
    l.new(colour, p.inputs['Base Color'])
    normal_file = texture_of(mhmat, 'normalmapTexture')
    if normal_file:
        nt = n.new('ShaderNodeTexImage')
        nt.image = bpy.data.images.load(normal_file, check_existing=True)
        nt.image.colorspace_settings.name = 'Non-Color'
        l.new(uv.outputs[0], nt.inputs[0])
        nm = n.new('ShaderNodeNormalMap')
        nm.uv_map = 'src'
        l.new(nt.outputs[0], nm.inputs['Color'])
        l.new(nm.outputs[0], p.inputs['Normal'])
    elif bump or kind in ['hair', 'skin']:
        b = node('ShaderNodeBump', Strength=.45 if bump else .25, Distance=(.014 if style=='alien' else .006) if bump else .002)
        if bump:
            l.new(bump, b.inputs['Height'])
        else:
            l.new(diffuse.outputs[0], b.inputs['Height'])
        l.new(b.outputs[0], p.inputs['Normal'])
    for label, socket in [('base', colour), ('alpha', diffuse.outputs[1] if kind in ['hair', 'brow'] else None)]:
        e = n.new('ShaderNodeEmission')
        e.name = 'OUT_'+label
        if socket:
            l.new(socket, e.inputs[0])
        else:
            e.inputs[0].default_value = (1, 1, 1, 1)
    m['rough'] = {'skin': .55 if style=='civ' else .38, 'cloth': .88, 'shoe': .6, 'hair': .62, 'brow': .8, 'eyes': .12, 'teeth': .3, 'tongue': .35}[kind]
    m['kind'] = kind
    return m


def person(name):
    """One clothed character: real anatomy, fitted garments, one mesh, small skeleton."""
    spec = SPECS[name]
    style = 'civ' if name.startswith('civ') else 'zombie' if name.startswith('zombie') else 'alien'
    Human = mpfb('services.humanservice').HumanService
    Target = mpfb('services.targetservice').TargetService
    data = Path(mpfb('services.locationservice').LocationService.get_mpfb_data('targets'))
    macro = Target.get_default_macro_info_dict()
    macro.update({k: spec[k] for k in ['gender', 'age', 'weight', 'muscle']})
    macro['race'] = {r: float(r==spec['race']) for r in ['asian', 'caucasian', 'african']}
    macro['height'], macro['proportions'] = .55, .75 if style!='alien' else .3
    base = Human.create_human(macro_detail_dict=macro)
    for target, value in FACES[spec['face']].items():
        Target.load_target(base, str(data/'expression'/'units'/'caucasian'/(target+'.target.gz')), weight=value)
    for target, value in spec.get('targets', {}).items():
        Target.load_target(base, str(data/(target+'.target.gz')), weight=value)
    Target.bake_targets(base)
    weights = json.loads((data.parent/'rigs'/'standard'/'weights.default.json').read_text())['weights']
    group = base.vertex_groups.new(name='JAW')
    for index, w in weights['jaw']:
        group.add([index], w, 'REPLACE')
    def centre(vertex_group):
        g = base.vertex_groups[vertex_group].index
        pts = [v.co for v in base.data.vertices if any(x.group==g and x.weight>.5 for x in v.groups)]
        return sum(pts, Vector())/len(pts)
    eyes = [centre(g) for g in ['helper-l-eye', 'helper-r-eye']]
    marks = {'eyes': [e+Vector((0, -.012, 0)) for e in eyes],
             'mouth': (centre('helper-upper-teeth')+centre('helper-lower-teeth'))/2+Vector((0, -.022, 0))}
    rig = Human.add_builtin_rig(base, 'game_engine')
    parts = [(base, 'skin', asset('skins', spec['skin'], spec['skin']+'.mhmat'))]
    def wear(kind, folder, item):
        mhclo = asset(folder, item, item+'.mhclo')
        o = Human.add_mhclo_asset(mhclo, base, asset_type=folder.capitalize(), subdiv_levels=0, material_type='NONE')
        material_file = next(Path(mhclo).parent.glob('*.mhmat'), None)  # eye materials live elsewhere
        parts.append((o, kind, str(material_file)))
    for item in spec.get('clothes', []):
        wear('shoe' if item.startswith('shoes') else 'cloth', 'clothes', item)
    if spec.get('hair'):
        wear('hair', 'hair', spec['hair'])
    if style!='alien':
        wear('eyes', 'eyes', 'low-poly')
        parts[-1] = (parts[-1][0], 'eyes', asset('eyes', 'materials', spec['eyes']+'.mhmat'))
        wear('brow', 'eyebrows', 'eyebrow001' if spec['gender'] else 'eyebrow009')
    wear('teeth', 'teeth', 'teeth_base')
    wear('tongue', 'tongue', 'tongue01')
    budget = {'skin': 3000 if style!='alien' else 5200, 'cloth': 2600, 'shoe': 620, 'hair': 1150, 'eyes': 180, 'brow': 90, 'teeth': 420, 'tongue': 80}
    joined = []
    teeth_z = marks['mouth'].z
    for o, kind, mhmat in parts:
        for mod in list(o.modifiers):
            select([o])
            if mod.type=='ARMATURE' or mod.type=='SUBSURF':
                o.modifiers.remove(mod)
            else:
                bpy.ops.object.modifier_apply(modifier=mod.name)
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        before = triangles(o)
        if before>budget[kind]:
            d = o.modifiers.new('Budget', 'DECIMATE')
            d.ratio = budget[kind]/before
            d.use_collapse_triangulate = True
            apply(o, d)
        print('PART', name, kind, before, '->', triangles(o), flush=True)
        names = {g.index: g.name for g in o.vertex_groups}
        rows = []
        for v in o.data.vertices:
            row, jaw = {}, 0
            for g in v.groups:
                key = names[g.group]
                if key=='JAW':
                    jaw = g.weight
                elif key in MERGE:
                    bone = MERGE[key]
                    row[bone] = row.get(bone, 0)+g.weight
            if kind in ['eyes', 'brow', 'teeth', 'tongue', 'hair'] and not row:
                row = {'head': 1}
            if kind=='tongue' or kind=='teeth' and v.co.z<teeth_z:
                row = {'jaw': 1}
            elif kind in ['eyes', 'brow', 'teeth']:
                row = {'head': 1}
            elif jaw and row.get('head'):
                moved = min(jaw, row['head'])
                row['head'] -= moved
                row['jaw'] = moved
            row = sorted(((w, b) for b, w in row.items() if w>1e-4), reverse=True)[:4]
            assert row, (name, kind, v.index, 'unweighted')
            total = sum(w for w, _ in row)
            rows.append([(b, w/total) for w, b in row])
        o.vertex_groups.clear()
        for index, row in enumerate(rows):
            for bone, w in row:
                g = o.vertex_groups.get(name+'_'+bone) or o.vertex_groups.new(name=name+'_'+bone)
                g.add([index], w, 'REPLACE')
        layers = o.data.uv_layers
        while len(layers)>1:
            layers.remove(layers[-1])
        layers[0].name = 'src'
        o.data.materials.clear()
        tint = spec.get('tint', (1, 1, 1)) if kind=='cloth' else spec.get('hair_tint', (1, 1, 1)) if kind=='hair' else (1, 1, 1)
        o.data.materials.append(surface(name+'_'+kind, kind, style, mhmat, tint, marks))
        for face in o.data.polygons:
            face.use_smooth, face.material_index = True, 0
        origin = o.data.attributes.new('origin', 'FLOAT_VECTOR', 'POINT')
        origin.data.foreach_set('vector', [x for v in o.data.vertices for x in v.co])
        joined.append(o)
    # Bones in game space, read from the fitted MakeHuman skeleton.
    eb = rig.data.bones
    head, tail = (lambda b: game(rig.matrix_world@eb[b].head_local)), (lambda b: game(rig.matrix_world@eb[b].tail_local))
    bones = {}
    add_bone(bones, 'pelvis', head('pelvis'), head('spine_01'))
    add_bone(bones, 'spine', head('spine_01'), head('spine_03'), 'pelvis')
    add_bone(bones, 'chest', head('spine_03'), head('neck_01'), 'spine')
    add_bone(bones, 'neck', head('neck_01'), head('head'), 'chest')
    add_bone(bones, 'head', head('head'), tail('head'), 'neck')
    mouth = game(marks['mouth'])
    add_bone(bones, 'jaw', Vector((0, mouth.y+.012, mouth.z-.075)), Vector((0, mouth.y-.035, mouth.z+.005)), 'head')
    for s, side in [('l', 'R'), ('r', 'L')]:
        add_bone(bones, 'thigh'+side, head('thigh_'+s), head('calf_'+s), 'pelvis')
        add_bone(bones, 'shin'+side, head('calf_'+s), head('foot_'+s), 'thigh'+side)
        add_bone(bones, 'foot'+side, head('foot_'+s), Vector((tail('ball_'+s).x, head('foot_'+s).y, tail('ball_'+s).z)), 'shin'+side)
        add_bone(bones, 'clav'+side, head('clavicle_'+s), head('upperarm_'+s), 'chest')
        add_bone(bones, 'upper'+side, head('upperarm_'+s), head('lowerarm_'+s), 'clav'+side)
        add_bone(bones, 'fore'+side, head('lowerarm_'+s), head('hand_'+s), 'upper'+side)
        add_bone(bones, 'hand'+side, head('hand_'+s), head('middle_01_'+s), 'fore'+side)
        for j, (a, b) in enumerate([('index', 'middle'), ('ring', 'pinky')]):
            add_bone(bones, 'finger'+side+str(j), (head(a+'_01_'+s)+head(b+'_01_'+s))/2, (tail(a+'_03_'+s)+tail(b+'_03_'+s))/2, 'hand'+side)
    bpy.data.objects.remove(rig, do_unlink=True)
    select(joined)
    bpy.ops.object.join()
    low = bpy.context.object
    low.name = name+'_mesh'
    t = low.modifiers.new('Stable bake triangles', 'TRIANGULATE')
    apply(low, t)
    if name in REBIND:
        low, bones = REBIND[name](name, low, bones)
    lo, hi = min(v.co.z for v in low.data.vertices), max(v.co.z for v in low.data.vertices)
    k = HEIGHTS[name]/(hi-lo)
    for v in low.data.vertices:
        v.co = Vector((v.co.x*k, v.co.y*k, (v.co.z-lo)*k))
    bones = {key: (Vector((a.x*k, (a.y-lo)*k, a.z*k)), Vector((b.x*k, (b.y-lo)*k, b.z*k)), parent) for key, (a, b, parent) in bones.items()}
    root = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(root)
    root['height'], root['forward'] = HEIGHTS[name], '+Z'
    final = make_rig(name, bones)
    final.parent = low.parent = root
    low.modifiers.new('Skin', 'ARMATURE').object = final
    print('MODEL', name, triangles(low), len(bones), flush=True)
    return {'name': name, 'root': root, 'mesh': low, 'rig': final, 'bones': bones}


def rebind(name, low, bones, place):
    """Deform the mesh with a temporary skeleton, then make that pose the new rest pose."""
    rig = make_rig(name, bones)
    low.modifiers.new('Rebind', 'ARMATURE').object = rig
    place(rig)
    bpy.context.view_layer.update()
    fresh = {}
    for key, (a, b, parent) in bones.items():
        m = rig.pose.bones[name+'_'+key].matrix
        fresh[key] = (game(m.translation), game(m@Vector((0, rig.data.bones[name+'_'+key].length, 0))), parent)
    apply(low, low.modifiers['Rebind'])
    bpy.data.objects.remove(rig, do_unlink=True)
    return low, fresh


def rebind_stalker(name, low, bones):
    """Too-long limbs and fingers on a starved human body."""
    def place(rig):
        stretch = {'thigh': 1.16, 'shin': 1.30, 'upper': 1.22, 'fore': 1.50, 'hand': 1.25, 'finger': 2.1, 'neck': 1.45}
        for pb in rig.pose.bones:
            pb.bone.inherit_scale = 'NONE'
            for key, k in stretch.items():
                if pb.name.startswith(name+'_'+key):
                    pb.scale = (.86 if key!='finger' else .8, k, .86 if key!='finger' else .8)
            if pb.name.endswith('_head') or pb.name.endswith('_jaw'):
                pb.scale = (.90, 1.10, 1.12)
            if pb.name.endswith('_jaw'):
                pb.scale = (.95, 1.45, 1.1)
                pb.rotation_quaternion = Matrix.Rotation(-.22, 3, 'X').to_quaternion()
    return rebind(name, low, bones, place)


def rebind_lurker(name, low, bones):
    """A human folded into a spider: belly low, knees and elbows above the back, a second pair of arms."""
    import bmesh
    copy = low.copy()
    copy.data = low.data.copy()
    bpy.context.collection.objects.link(copy)
    arms = {g.index: g.name for g in copy.vertex_groups if any(name+'_'+k in g.name for k in ['upper', 'fore', 'hand', 'finger'])}
    keep = {v.index for v in copy.data.vertices if sum(g.weight for g in v.groups if g.group in arms)>.6}
    bm = bmesh.new()
    bm.from_mesh(copy.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index not in keep], context='VERTS')
    bm.to_mesh(copy.data)
    bm.free()
    for g in copy.vertex_groups:
        for s in 'LR':
            for a, b in [('upper'+s, 'extra'+s+'0a'), ('fore'+s, 'extra'+s+'0b'), ('hand'+s, 'extra'+s+'0c'), ('finger'+s+'0', 'extra'+s+'0d'), ('finger'+s+'1', 'extra'+s+'0e')]:
                if g.name==name+'_'+a:
                    g.name = name+'_'+b
    down = bones['upperL'][0].y-(bones['spine'][0].y*.35+bones['spine'][1].y*.65)
    inward = .045
    shift = lambda p, s: p+Vector((-s*inward, -down, 0))
    for v in copy.data.vertices:
        v.co = xyz(shift(game(v.co), -1 if v.co.x<0 else 1))
    for s, side in [(-1, 'L'), (1, 'R')]:
        parent = 'spine'
        for old, new in [('upper'+side, 'a'), ('fore'+side, 'b'), ('hand'+side, 'c'), ('finger'+side+'0', 'd'), ('finger'+side+'1', 'e')]:
            a, b, _ = bones[old]
            add_bone(bones, 'extra'+side+'0'+new, shift(a, s), shift(b, s), parent)
            parent = 'extra'+side+'0'+('b' if new=='a' else 'c')
    select([low, copy])
    bpy.ops.object.join()
    def place(rig):
        length = {k: (b-a).length for k, (a, b, _) in bones.items()}
        at = Vector((0, .36, -.34))
        for key, d in [('pelvis', (0, .05, 1)), ('spine', (0, .16, 1)), ('chest', (0, -.04, 1)), ('neck', (0, .55, 1)), ('head', (0, 1, -.15))]:
            end = at+Vector(d).normalized()*length[key]
            set_world(rig, name, key, at, end)
            at = end
        bpy.context.view_layer.update()
        joint = lambda key: game(rig.pose.bones[name+'_'+key].matrix.translation)
        for s, side in [(-1, 'L'), (1, 'R')]:
            clav = joint('clav'+side)
            set_world(rig, name, 'clav'+side, clav, clav+Vector((s, .25, .1)).normalized()*length['clav'+side])
            for chain, target, bend, tip in [
                    (['thigh'+side, 'shin'+side, 'foot'+side], Vector((s*.50, .055, -.62)), (s*.8, 1.5, .1), Vector((s*.5, -.02, .6))),
                    (['upper'+side, 'fore'+side, 'hand'+side], Vector((s*.40, .035, .52)), (s*.8, 1.4, -.1), Vector((s*.25, -.02, 1))),
                    (['extra'+side+'0a', 'extra'+side+'0b', 'extra'+side+'0c'], Vector((s*.62, .035, .02)), (s*.5, 1.6, 0), Vector((s, -.02, .25)))]:
                a = joint(chain[0])
                mid = solve_limb(a, target, length[chain[0]], length[chain[1]], bend)
                set_world(rig, name, chain[0], a, mid)
                set_world(rig, name, chain[1], mid, target)
                set_world(rig, name, chain[2], target, target+tip)
    return rebind(name, low, bones, place)


REBIND = {'stalker': rebind_stalker, 'lurker': rebind_lurker}


def bake(cast):
    """Every character owns one atlas tile; its own source textures and procedural wounds are baked there."""
    scene = bpy.context.scene
    device(8)
    for i, c in enumerate(cast):
        mesh = c['mesh']
        select([mesh])
        layer = mesh.data.uv_layers.new(name='atlas')
        mesh.data.uv_layers.active = layer
        uv = mesh.data.uv_layers['atlas'].data
        # Same texel density for every material. Scaling single islands would push them onto each other.
        world, flat = {}, {}
        for face in mesh.data.polygons:
            a, b, d = (uv[k].uv for k in face.loop_indices)
            world[face.material_index] = world.get(face.material_index, 0)+face.area
            flat[face.material_index] = flat.get(face.material_index, 0)+abs((b-a).cross(d-a))/2
        gain = {'skin': 1.0 if family(c['name']) in ['stalker', 'lurker'] else 1.7, 'eyes': 2.2, 'brow': 1.6, 'hair': .8, 'shoe': .7, 'teeth': 1.0, 'tongue': .6, 'cloth': 1}
        for face in mesh.data.polygons:
            g = gain[mesh.data.materials[face.material_index]['kind']]*math.sqrt(world[face.material_index]/flat[face.material_index])
            # Mirrored halves of one garment may share texels; different garments must not.
            for k in face.loop_indices:
                uv[k].uv = uv[k].uv*g+Vector((face.material_index*8, 0))
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.select_all(action='SELECT')
        bpy.ops.uv.pack_islands(rotate=True, scale=True, merge_overlap=True, margin_method='FRACTION', margin=.004)
        bpy.ops.object.mode_set(mode='OBJECT')
        uv = mesh.data.uv_layers['atlas'].data
        for loop in uv:
            loop.uv = ((i%TILES[0]+.004+loop.uv.x*.992)/TILES[0], (i//TILES[0]+.004+loop.uv.y*.992)/TILES[1])
        c['root'].location.x = i*4
    bpy.context.view_layer.update()
    meshes = [c['mesh'] for c in cast]
    materials = list({m for o in meshes for m in o.data.materials})
    scene.render.bake.use_selected_to_active = False
    scene.render.bake.margin = 8
    images = {}
    for channel in ['base', 'alpha', 'normal', 'orm', 'emissive']:
        size = ATLAS if channel in ['base', 'alpha'] else (ATLAS[0]//2, ATLAS[1]//2) if channel!='emissive' else (64, 32)
        im = bpy.data.images.new('creatures_'+channel, *size, alpha=channel=='base')
        im.colorspace_settings.name = 'sRGB' if channel in ['base', 'emissive'] else 'Non-Color'
        images[channel] = im
        if channel=='emissive':
            continue
        for m in materials:
            n, l = m.node_tree.nodes, m.node_tree.links
            target = n.get('BAKE') or n.new('ShaderNodeTexImage')
            target.name, target.image = 'BAKE', im
            n.active = target
            out = n.get('Material Output')
            if channel=='normal':
                l.new(n.get('Principled BSDF').outputs[0], out.inputs['Surface'])
            elif channel=='orm':
                e = n.new('ShaderNodeEmission')
                ao = n.new('ShaderNodeAmbientOcclusion')
                ao.samples = 8
                ao.inputs['Distance'].default_value = .12
                combine = n.new('ShaderNodeCombineColor')
                l.new(ao.outputs['AO'], combine.inputs[0])
                combine.inputs[1].default_value = m['rough']
                l.new(combine.outputs[0], e.inputs[0])
                l.new(e.outputs[0], out.inputs['Surface'])
            else:
                l.new(n['OUT_'+channel].outputs[0], out.inputs['Surface'])
        select(meshes)
        print('BAKE', channel, flush=True)
        bpy.ops.object.bake(type='NORMAL' if channel=='normal' else 'EMIT', uv_layer='atlas')
    def pixels(im):
        a = np.empty(im.size[0]*im.size[1]*4, dtype=np.float32)
        im.pixels.foreach_get(a)
        return a.reshape(-1, 4)
    combined = pixels(images['base'])
    combined[:, 3] = pixels(images['alpha'])[:, 0]
    images['base'].pixels.foreach_set(combined.ravel())
    for channel, im in images.items():
        im.filepath_raw, im.file_format = str(TEMP/('creatures_'+channel+'.png')), 'PNG'
        im.save()
    atlas = bpy.data.materials.new('creatures_atlas')
    atlas.use_nodes = True
    n, l = atlas.node_tree.nodes, atlas.node_tree.links
    p = n.get('Principled BSDF')
    for channel in ['base', 'normal', 'orm', 'emissive']:
        tex = n.new('ShaderNodeTexImage')
        tex.image = images[channel]
        if channel=='base':
            l.new(tex.outputs[0], p.inputs['Base Color'])
            # alpha > .5 exports as glTF MASK: no sorting, cheap on the headset.
            cut = n.new('ShaderNodeMath')
            cut.operation = 'GREATER_THAN'
            cut.inputs[1].default_value = .5
            l.new(tex.outputs[1], cut.inputs[0])
            l.new(cut.outputs[0], p.inputs['Alpha'])
        elif channel=='normal':
            normal = n.new('ShaderNodeNormalMap')
            l.new(tex.outputs[0], normal.inputs['Color'])
            l.new(normal.outputs[0], p.inputs['Normal'])
        elif channel=='orm':
            sep = n.new('ShaderNodeSeparateColor')
            l.new(tex.outputs[0], sep.inputs[0])
            l.new(sep.outputs[1], p.inputs['Roughness'])
            l.new(sep.outputs[2], p.inputs['Metallic'])
            group = bpy.data.node_groups.new('glTF Material Output', 'ShaderNodeTree')
            group.interface.new_socket(name='Occlusion', in_out='INPUT', socket_type='NodeSocketFloat')
            gn = n.new('ShaderNodeGroup')
            gn.node_tree = group
            l.new(sep.outputs[0], gn.inputs['Occlusion'])
        else:
            l.new(tex.outputs[0], p.inputs['Emission Color'])
            p.inputs['Emission Strength'].default_value = 1
    for c in cast:
        data = c['mesh'].data
        data.uv_layers.remove(data.uv_layers['src'])
        data.attributes.remove(data.attributes['origin'])
        data.materials.clear()
        data.materials.append(atlas)
        for face in data.polygons:
            face.material_index = 0
        c['root'].location.x = 0


def solve_limb(a, target, l1, l2, bend):
    direction = target-a
    d = min(direction.length, (l1+l2)*.9999)
    axis = direction.normalized()
    bend = Vector(bend)-axis*Vector(bend).dot(axis)
    bend.normalize()
    along = (l1*l1-l2*l2+d*d)/(2*d)
    across = math.sqrt(max(0, l1*l1-along*along))
    return a+axis*along+bend*across


def set_world(rig, name, key, a, b, roll=0):
    pb = rig.pose.bones[name+'_'+key]
    rest = pb.bone.matrix_local.to_quaternion()
    direction = xyz(b-a).normalized()
    rotation = (rest @ Vector((0, 1, 0))).rotation_difference(direction) @ rest
    mat = rotation.to_matrix().to_4x4()
    mat.translation = xyz(a)
    pb.matrix = mat
    bpy.context.view_layer.update()


def pose_character(c, clip, time, duration):
    name, rig, bones = c['name'], c['rig'], c['bones']
    fam = family(name)
    crawl = name=='lurker'
    running, walking = clip=='run', clip=='walk'
    locomotion = running or walking
    phase = time/duration
    wave = math.sin(math.tau*phase)
    for pb in rig.pose.bones:
        pb.matrix_basis.identity()
    hip = bones['pelvis'][0].copy()
    crouch = clip=='cower'
    death = clip in ['fall', 'die']
    attack = clip=='attack'
    leap = clip=='leap'
    bob = .009*math.sin(math.tau*phase*2) if locomotion else .003*wave
    if crouch:
        hip.y -= .36
    if locomotion:
        # Lower the hips just enough for a planted foot to reach both ends of its stride.
        ground = bones['shinL'][1]
        leg = (bones['thighL'][1]-bones['thighL'][0]).length+(ground-bones['shinL'][0]).length
        half = c['root']['speed'][clip]*duration*DUTY[clip]/2+.05
        side_step = bones['thighL'][0].x-ground.x
        reach_y = math.sqrt((.985*leg)**2-half**2-side_step**2)
        if not crawl:
            hip.y -= max(.02, bones['thighL'][0].y-ground.y-reach_y+.012)
    if leap:
        hip.y += .38*math.sin(math.pi*phase)
    if death:
        hip.y -= (hip.y-.18)*min(1, phase*1.4)
    hip.y += bob
    tilt = .12 if running else .035
    if fam=='zombie':
        tilt += .12
    if name=='stalker':
        tilt += .16
    if crouch:
        tilt = .45
    if attack:
        tilt += .35*math.sin(math.pi*phase)
    if death:
        tilt = 1.45*min(1, phase*1.4)
    if crawl:
        tilt = .02
    # Rigid trunk transform, with animation carried by bones rather than object/root motion.
    rot = Matrix.Rotation(tilt, 3, 'X')
    rest_hip = bones['pelvis'][0]
    def body_point(p):
        return hip+rot@(p-rest_hip)
    for key in ['pelvis', 'spine', 'chest', 'neck', 'head', 'jaw']:
        a, b, _ = bones[key]
        a, b = body_point(a), body_point(b)
        if key=='head' and running and fam=='civ':
            b.x += .065
            b.z -= .045
        if key=='jaw' and (attack or leap):
            b.y -= (.065 if crawl else .045)*math.sin(math.pi*phase)
        set_world(rig, name, key, a, b)
    speed = c['root']['speed']['run' if running else 'walk'] if locomotion else 0
    # Stance occupies half a cycle: its local -speed motion cancels actor movement.
    # Swing feet are level; soles never rotate through the ground.
    for s, side in [(-1, 'L'), (1, 'R')]:
        thigh, shin, foot = 'thigh'+side, 'shin'+side, 'foot'+side
        a0, b0, _ = bones[thigh]
        _, c0, _ = bones[shin]
        foot_tail = bones[foot][1]
        a = body_point(a0)
        target = c0.copy()
        u = (phase+(0 if s<0 else .5))%1
        if locomotion:
            duty = DUTY[clip]
            stride = speed*duration*duty
            if u<=duty:
                target.z += stride*(.5-u/duty)
            else:
                q = (u-duty)/(1-duty)
                smooth = q*q*(3-2*q)
                target.z += stride*(-.5+smooth)
                target.y += (.20 if running else .07)*math.sin(math.pi*q)
            if fam=='zombie' and s>0:
                target.x += .025*math.sin(math.pi*u)**2
        if crouch:
            target.x *= 1.2
        if leap:
            target.y += .35*math.sin(math.pi*phase)
            target.z += .10*math.sin(math.pi*phase)
        if death:
            target.z -= .20*phase
        knee = solve_limb(a, target, (b0-a0).length, (c0-b0).length, (s*.8, 1.5, .1) if crawl else (s*.12, .2, 1))
        set_world(rig, name, thigh, a, knee)
        set_world(rig, name, shin, knee, target)
        set_world(rig, name, foot, target, target+(foot_tail-c0))
        upper, fore, hand = 'upper'+side, 'fore'+side, 'hand'+side
        a0, b0, _ = bones[upper]
        _, c0, _ = bones[fore]
        # The mesh is bound with open arms; the relaxed wrist hangs beside the hip.
        clav = 'clav'+side
        set_world(rig, name, clav, body_point(bones[clav][0]), body_point(bones[clav][1]))
        a = body_point(a0)
        reach = (b0-a0).length+(c0-b0).length
        if not crawl:
            c0 = a0+Vector((s*.13, -.975, .10)).normalized()*reach*.97
        hand_pos = body_point(c0)
        armwave = math.sin(math.tau*(phase+(.5 if s<0 else 0)))
        if locomotion:
            hand_pos.z += (.18 if running else .09)*armwave
            hand_pos.y += .08 if running else .015
            if fam=='civ':
                hand_pos.x += s*(.035+.02*math.cos(math.tau*phase*2))
                hand_pos.y += .035*math.sin(math.tau*phase*2+s)
            if fam=='zombie':
                lift = (.80 if s<0 else .66) if running else (.60 if s<0 else .26)
                hand_pos = a+Vector((s*.05, -1+lift*1.25, lift*1.3+.04*wave)).normalized()*reach*.9
        elif crouch:
            hc = body_point(bones['head'][1])
            hand_pos = hc+Vector((s*.085, -.01, .02))
        elif clip=='idle_scared':
            hand_pos.z += .15
            hand_pos.y += .15+.009*wave
        elif attack:
            punch = math.sin(math.pi*phase)**2
            hand_pos.z += .42*punch
            hand_pos.y += .28*punch
        if crawl:
            hand_pos = c0.copy()
            if running:
                hand_pos.z += .16*armwave
                hand_pos.y += .08*max(0, armwave)
            if leap:
                hand_pos.y += .30*math.sin(math.pi*phase)
                hand_pos.z += .12*math.sin(math.pi*phase)
            if attack:
                hand_pos.z += .16*math.sin(math.pi*phase)
            if death:
                hand_pos.x *= 1+.25*phase
        elbow = solve_limb(a, hand_pos, (b0-a0).length, (c0-b0).length, (s, 1.6, -.2) if crawl else (s*.35, 0, -1))
        set_world(rig, name, upper, a, elbow)
        set_world(rig, name, fore, elbow, hand_pos)
        hand_dir = bones[hand][1]-bones[hand][0] if crawl else (hand_pos-elbow).normalized()+Vector((-s*.12, 0, .12))
        if crouch:
            hand_dir = Vector((-s*.06, .035, -.015))
        set_world(rig, name, hand, hand_pos, hand_pos+hand_dir)
        for j in range(2):
            key = 'finger'+side+str(j)
            pb = rig.pose.bones[name+'_'+key]
            pb.rotation_quaternion = Matrix.Rotation(.10*wave if fam=='civ' else .12*math.sin(math.pi*phase), 3, 'X').to_quaternion()
        if crawl:
            for j in range(1):
                key1, key2 = 'extra'+side+str(j)+'a', 'extra'+side+str(j)+'b'
                a0, b0, _ = bones[key1]
                _, c0, _ = bones[key2]
                target = c0.copy()
                if running:
                    w = math.sin(math.tau*phase+j*math.pi+(math.pi if s>0 else 0))
                    target.z += .12*w
                    target.y += .06*max(0, w)
                if leap:
                    target.y += .30*math.sin(math.pi*phase)
                a = body_point(a0)
                b = solve_limb(a, target, (b0-a0).length, (c0-b0).length, (s*.5, 1.6, 0))
                set_world(rig, name, key1, a, b)
                set_world(rig, name, key2, b, target)
                key3 = 'extra'+side+str(j)+'c'
                set_world(rig, name, key3, target, target+bones[key3][1]-bones[key3][0])
    bpy.context.view_layer.update()


def animate(cast):
    scene = bpy.context.scene
    scene.render.fps = FPS
    for c in cast:
        rig, name = c['rig'], c['name']
        for clip, (duration, loop) in CLIPS[family(name)].items():
            action = bpy.data.actions.new(name+'_'+clip)
            action['loop'] = loop
            action['duration'] = duration
            rig.animation_data_create()
            rig.animation_data.action = action
            end = round(duration*FPS)
            # Six keys per second for breathing, fifteen for locomotion/impacts.
            step = 5 if clip in ['idle', 'idle_scared', 'cower'] else 1 if clip=='run' else 2
            frames = sorted(set(range(0, end+1, step)) | {end})
            for frame in frames:
                scene.frame_set(frame)
                pose_character(c, clip, frame/FPS, duration)
                for pb in rig.pose.bones:
                    pb.keyframe_insert(data_path='location', frame=frame, group=pb.name)
                    pb.keyframe_insert(data_path='rotation_quaternion', frame=frame, group=pb.name)
                    pb.keyframe_insert(data_path='scale', frame=frame, group=pb.name)
            rig.animation_data.action = None
            track = rig.animation_data.nla_tracks.new()
            track.name = name+'_'+clip
            strip = track.strips.new(action.name, 0, action)
            strip.action_frame_start, strip.action_frame_end = 0, end
            strip.frame_start, strip.frame_end = 0, end
            strip.extrapolation = 'NOTHING'
            track.mute = True
        for pb in rig.pose.bones:
            pb.matrix_basis.identity()
    scene.frame_set(0)


def glb_read(path=OUT):
    raw = path.read_bytes()
    assert raw[:4]==b'glTF' and struct.unpack_from('<I', raw, 4)[0]==2
    size, kind = struct.unpack_from('<II', raw, 12)
    assert kind==0x4e4f534a
    doc = json.loads(raw[20:20+size])
    tail = raw[20+size:]
    assert struct.unpack_from('<I', tail, 4)[0]==0x004e4942
    return doc, tail[8:]


def glb_write(path, doc, binary):
    raw = json.dumps(doc, separators=(',', ':')).encode()
    raw += b' '*((-len(raw))%4)
    binary += b'\0'*((-len(binary))%4)
    path.write_bytes(struct.pack('<III', 0x46546c67, 2, 28+len(raw)+len(binary)) + struct.pack('<II', len(raw), 0x4e4f534a) + raw + struct.pack('<II', len(binary), 0x004e4942) + binary)


def export(cast):
    select([o for c in cast for o in [c['root'], c['rig'], c['mesh']]])
    path = TEMP/'candidate.glb'
    # NLA track names are the public clip names. Sampling preserves solved limb poses.
    for c in cast:
        for track in c['rig'].animation_data.nla_tracks:
            track.mute = False
    bpy.ops.export_scene.gltf(filepath=str(path), export_format='GLB', use_selection=True,
        export_yup=True, export_apply=False, export_animations=True,
        export_animation_mode='NLA_TRACKS', export_nla_strips_merged_animation_name='unused',
        export_frame_range=False, export_force_sampling=True, export_frame_step=1,
        export_anim_single_armature=False, export_optimize_animation_size=True,
        export_skins=True, export_all_influences=False, export_def_bones=True,
        export_cameras=False, export_lights=False, export_extras=True,
        export_tangents=True, export_image_format='WEBP', export_image_quality=88, export_draco_mesh_compression_enable=False)
    for c in cast:
        for track in c['rig'].animation_data.nla_tracks:
            track.mute = True
        for pb in c['rig'].pose.bones:
            pb.matrix_basis.identity()
    doc, binary = glb_read(path)
    # Extension-free PNG/JPEG only. Keep loop/duration metadata with each glTF clip.
    for animation in doc.get('animations', []):
        name = animation['name']
        owner = next((n for n in NAMES if name.startswith(n+'_')), None)
        assert owner, ('unexpected animation', name)
        clip = name[len(owner)+1:]
        duration, loop = CLIPS[family(owner)][clip]
        animation['extras'] = {'loop': loop, 'duration': duration, 'fps': FPS}
    glb_write(path, doc, binary)
    assert path.stat().st_size<=8_000_000, ('file budget', path.stat().st_size)
    OUT.parent.mkdir(exist_ok=True)
    # Replace only after a complete GLB was written; retain the last complete version on failure.
    OUT.write_bytes(path.read_bytes())
    print('EXPORTED', OUT.stat().st_size, flush=True)


def accessor(doc, binary, index):
    a = doc['accessors'][index]
    assert 'sparse' not in a
    view = doc['bufferViews'][a['bufferView']]
    dtype = {5120:'i1', 5121:'u1', 5122:'<i2', 5123:'<u2', 5125:'<u4', 5126:'<f4'}[a['componentType']]
    width = {'SCALAR':1, 'VEC2':2, 'VEC3':3, 'VEC4':4, 'MAT4':16}[a['type']]
    dt = np.dtype(dtype)
    offset = view.get('byteOffset', 0)+a.get('byteOffset', 0)
    stride = view.get('byteStride', dt.itemsize*width)
    result = np.ndarray((a['count'], width), dtype=dt, buffer=binary, offset=offset, strides=(stride, dt.itemsize)).copy()
    if a.get('normalized'):
        result = result.astype(float)/np.iinfo(dt).max
    return result


def node_matrix(node):
    from mathutils import Quaternion
    if 'matrix' in node:
        return Matrix(np.array(node['matrix']).reshape((4, 4)).T.tolist())
    q = node.get('rotation', [0, 0, 0, 1])
    return Matrix.LocRotScale(Vector(node.get('translation', [0, 0, 0])), Quaternion((q[3], q[0], q[1], q[2])), Vector(node.get('scale', [1, 1, 1])))


def animation_sample(doc, binary, animation, t):
    nodes = [dict(n) for n in doc['nodes']]
    from mathutils import Quaternion
    for ch in animation['channels']:
        s = animation['samplers'][ch['sampler']]
        times = accessor(doc, binary, s['input'])[:, 0]
        values = accessor(doc, binary, s['output'])
        assert s.get('interpolation', 'LINEAR') in ['LINEAR', 'STEP']
        j = max(0, min(len(times)-2, int(np.searchsorted(times, t, side='right')-1)))
        f = float(np.clip((t-times[j])/max(1e-9, times[min(j+1, len(times)-1)]-times[j]), 0, 1))
        path = ch['target']['path']
        a, b = values[j], values[min(j+1, len(values)-1)]
        if path=='rotation':
            q = Quaternion((a[3], *a[:3])).slerp(Quaternion((b[3], *b[:3])), f)
            value = [q.x, q.y, q.z, q.w]
        else:
            value = (a*(1-f)+b*f).tolist()
        nodes[ch['target']['node']][path] = value
    parents = {child:i for i, n in enumerate(nodes) for child in n.get('children', [])}
    world = {}
    def resolve(i):
        if i not in world:
            world[i] = (resolve(parents[i]) if i in parents else Matrix.Identity(4)) @ node_matrix(nodes[i])
        return world[i]
    for i in range(len(nodes)):
        resolve(i)
    return world


def verify():
    doc, binary = glb_read()
    assert OUT.stat().st_size<=8_000_000
    assert not doc.get('cameras') and set(doc.get('extensionsRequired', []))<={'EXT_texture_webp'}
    assert not any('light' in json.dumps(n).lower() for n in doc['nodes'])
    assert len(doc['materials'])==1 and len(doc['skins'])==7 and len(doc['meshes'])==7
    assert not any(x in doc.get('extensionsUsed', []) for x in ['KHR_draco_mesh_compression', 'EXT_meshopt_compression', 'KHR_texture_basisu'])
    mat = doc['materials'][0]
    pbr = mat['pbrMetallicRoughness']
    assert {'baseColorTexture', 'metallicRoughnessTexture'}<=pbr.keys()
    assert {'normalTexture', 'occlusionTexture', 'emissiveTexture'}<=mat.keys()
    assert pbr['metallicRoughnessTexture']['index']==mat['occlusionTexture']['index']
    assert len(doc['images'])==4
    for im in doc['images']:
        assert im['mimeType']=='image/webp' and 'uri' not in im
    assert mat.get('alphaMode')=='MASK', mat.get('alphaMode')
    for i, a in enumerate(doc['accessors']):
        assert np.isfinite(accessor(doc, binary, i)).all(), ('nonfinite', i)
    nodes = doc['nodes']
    roots = doc['scenes'][doc.get('scene', 0)]['nodes']
    assert {nodes[i]['name'] for i in roots}==set(NAMES)
    expected = {n+'_'+clip for n in NAMES for clip in CLIPS[family(n)]}
    animations = {a['name']:a for a in doc['animations']}
    assert len(animations)==len(doc['animations']) and set(animations)==expected, ('clip names', sorted(animations), sorted(expected))
    report, sliding = {}, []
    def descendants(i):
        return [i]+[k for j in nodes[i].get('children', []) for k in descendants(j)]
    rest = animation_sample(doc, binary, {'channels':[]}, 0)
    for name in NAMES:
        ri = next(i for i in roots if nodes[i]['name']==name)
        rn = nodes[ri]
        assert np.allclose(np.array(rest[ri]), np.eye(4), atol=1e-6), (name, 'root origin/transform')
        sub = descendants(ri)
        meshes = [i for i in sub if 'mesh' in nodes[i]]
        assert len(meshes)==1 and 'skin' in nodes[meshes[0]], (name, 'one skinned mesh')
        mi = meshes[0]
        mesh = doc['meshes'][nodes[mi]['mesh']]
        assert len(mesh['primitives'])==1
        prim = mesh['primitives'][0]
        assert not prim.get('targets') and prim.get('mode', 4)==4 and 'indices' in prim
        attr = prim['attributes']
        assert {'POSITION', 'NORMAL', 'TANGENT', 'TEXCOORD_0', 'JOINTS_0', 'WEIGHTS_0'}<=attr.keys()
        assert 'JOINTS_1' not in attr and 'WEIGHTS_1' not in attr
        pos = accessor(doc, binary, attr['POSITION'])
        uv = accessor(doc, binary, attr['TEXCOORD_0'])
        weights = accessor(doc, binary, attr['WEIGHTS_0'])
        joints = accessor(doc, binary, attr['JOINTS_0']).astype(int)
        idx = accessor(doc, binary, prim['indices'])
        count = len(idx)//3
        assert idx.max()<len(pos) and len(idx)%3==0 and 0<count<=BUDGETS[name], (name, count)
        assert (uv>=-1e-5).all() and (uv<=1.00001).all()
        assert (weights>=0).all() and np.allclose(weights.sum(axis=1), 1, atol=1e-4)
        skin = doc['skins'][nodes[mi]['skin']]
        assert 0<len(skin['joints'])<=40 and joints.min()>=0 and joints.max()<len(skin['joints'])
        assert all(j in sub and nodes[j]['name'].startswith(name+'_') for j in skin['joints'])
        assert len(set(nodes[j]['name'] for j in skin['joints']))==len(skin['joints'])
        inverse = accessor(doc, binary, skin['inverseBindMatrices']).reshape((-1, 4, 4)).transpose(0, 2, 1)
        v4 = np.column_stack([pos, np.ones(len(pos))])
        def skin_points(world, indices=None):
            vv = v4 if indices is None else v4[indices]
            jj = joints if indices is None else joints[indices]
            ww = weights if indices is None else weights[indices]
            mats = np.array([np.array(world[j])@inv for j, inv in zip(skin['joints'], inverse)])
            return np.sum(np.einsum('nvij,nj->nvi', mats[jj], vv)*ww[:, :, None], axis=1)[:, :3]
        restpos = skin_points(rest)
        bounds = np.ptp(restpos, axis=0)
        assert abs(restpos[:, 1].min())<.003 and abs(bounds[1]-HEIGHTS[name])<.015, (name, 'height/ground', bounds, restpos[:, 1].min())
        speed = rn.get('extras', {}).get('speed')
        assert speed and speed['run']>0 and (speed['walk']>0 if 'walk' in CLIPS[family(name)] else True)
        feet = {}
        for side in ['L', 'R']:
            ji = next(i for i, j in enumerate(skin['joints']) if nodes[j]['name']==name+'_foot'+side)
            vertex_mask = np.any((joints==ji)&(weights>.5), axis=1)
            # Actual sole vertices, rather than bone heads, establish contact.
            foot_vertices = np.where(vertex_mask & (restpos[:, 1]<.018))[0]
            assert len(foot_vertices)>2, (name, side, 'sole vertices')
            feet[side] = foot_vertices
        for clip, (duration, loop) in CLIPS[family(name)].items():
            animation = animations[name+'_'+clip]
            starts, ends = [], []
            for s in animation['samplers']:
                times = accessor(doc, binary, s['input'])[:, 0]
                assert np.all(np.diff(times)>0)
                starts.append(times[0])
                ends.append(times[-1])
            assert abs(min(starts))<1e-5 and abs(max(ends)-duration)<.001, (name, clip, max(ends), duration)
            assert animation['extras']=={'loop':loop, 'duration':duration, 'fps':FPS}
            assert all(ch['target']['node'] in sub and ch['target']['node']!=ri for ch in animation['channels']), (name, clip, 'root motion or foreign rig')
            if loop:
                first = animation_sample(doc, binary, animation, 0)
                last = animation_sample(doc, binary, animation, duration)
                assert all(np.allclose(first[j], last[j], atol=.002) for j in skin['joints']), (name, clip, 'loop seam')
            if clip in ['walk', 'run']:
                # All 30 fps frames: planted foot contacts ground, neither sole sinks.
                previous = {}
                slip = []
                for frame in range(round(duration*FPS)+1):
                    t = frame/FPS
                    world = animation_sample(doc, binary, animation, t)
                    floor = []
                    for side, indices in feet.items():
                        pts = skin_points(world, indices)
                        floor.append(pts[:, 1].min())
                        assert pts[:, 1].min()>=-.03, (name, clip, frame, side, 'sink', pts[:, 1].min())
                        u = (t/duration+(0 if side=='L' else .5))%1
                        if 0.04<u<DUTY[clip]-.04:
                            center = pts.mean(axis=0)
                            if side in previous and previous[side][0]==frame-1:
                                delta = center-previous[side][1]
                                delta[2] += speed[clip]/FPS
                                slip.append(float(np.linalg.norm(delta)))
                            previous[side] = (frame, center)
                        else:
                            previous.pop(side, None)
                    assert clip=='run' or min(floor)<=.03, (name, clip, frame, 'no ground contact', floor)
                print('SLIP', name, clip, round(max(slip, default=0), 4), flush=True)
                sliding += [(name, clip, max(slip))] if slip and max(slip)>.03 else []
        report[name] = {'triangles':count, 'bones':len(skin['joints']), 'height':round(float(bounds[1]), 3)}
    assert not sliding, ('foot sliding', sliding)
    result = {'bytes':OUT.stat().st_size, 'clips':len(animations), 'models':report}
    TEMP.mkdir(parents=True, exist_ok=True)
    (TEMP/'verification.json').write_text(json.dumps(result, indent=2))
    print('VERIFY PASS', json.dumps(result), flush=True)
    return result


def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)


def setup_render():
    scene = bpy.context.scene
    device(2)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.world.color = (.22, .22, .22)
    scene.view_settings.view_transform = 'AgX'
    scene.render.film_transparent = False
    bpy.ops.object.camera_add()
    camera = bpy.context.object
    scene.camera = camera
    lights = []
    for loc, energy, size in [((2, -3, 4), 330, 3), ((-3, -1, 2.5), 230, 3), ((1, 2, 3.5), 380, 2.5)]:
        bpy.ops.object.light_add(type='AREA', location=loc)
        light = bpy.context.object
        light.data.energy, light.data.shape, light.data.size = energy, 'DISK', size
        light.rotation_euler = (Vector((0, 0, 1))-light.location).to_track_quat('-Z', 'Y').to_euler()
        lights.append(light)
    return camera, lights


def render_view(camera, mesh, path, view, size=1600, face=False):
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    evaluated = mesh.evaluated_get(deps)
    pts = [evaluated.matrix_world@v.co for v in evaluated.data.vertices]
    lo = Vector([min(p[k] for p in pts) for k in range(3)])
    hi = Vector([max(p[k] for p in pts) for k in range(3)])
    center = (lo+hi)/2
    span = hi-lo
    direction = {'front':(0, -1, 0), 'quarter':(.75, -1, .12), 'side':(1, 0, 0), 'face':(.10, -1, .03)}[view]
    camera.data.type = 'ORTHO'
    if face:
        h = hi.z
        center = Vector((0, -.03 if h>.8 else -.47, h-(.17 if h>.8 else .23)))
        camera.data.ortho_scale = .48 if h>.8 else .56
    else:
        local = [Vector(direction).to_track_quat('Z', 'Y').inverted()@(p-center) for p in pts]
        width = max(p.x for p in local)-min(p.x for p in local)
        camera.data.ortho_scale = max(span.z, width)*1.17
    camera.location = center+Vector(direction).normalized()*5
    if view=='front' and not face:
        # Front camera remains at the requested standing eye height.
        camera.location.z = 1.65
    camera.rotation_euler = (center-camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def sheet(paths, path, columns, tile=400):
    rows = math.ceil(len(paths)/columns)
    canvas = np.ones((rows*tile, columns*tile, 4), dtype=np.float32)
    canvas[:, :, :3] = .08
    for index, p in enumerate(paths):
        im = bpy.data.images.load(str(p), check_existing=False)
        w, h = im.size
        pix = np.empty(w*h*4, dtype=np.float32)
        im.pixels.foreach_get(pix)
        pix = pix.reshape((h, w, 4))
        # Image arrays are bottom up in Blender.
        small = pix[(np.arange(tile)*h//tile)[:, None], (np.arange(tile)*w//tile)[None, :]]
        row, col = index//columns, index%columns
        y = (rows-row-1)*tile
        canvas[y:y+tile, col*tile:(col+1)*tile] = small
        bpy.data.images.remove(im)
    im = bpy.data.images.new(path.stem, columns*tile, rows*tile, alpha=False)
    im.pixels.foreach_set(canvas.ravel())
    im.filepath_raw, im.file_format = str(path), 'PNG'
    im.save()
    bpy.data.images.remove(im)


def people_sheet(cast):
    folder = TEMP/'people'
    folder.mkdir(exist_ok=True)
    camera, lights = setup_render()
    paths = []
    for c in cast:
        for other in cast:
            other['mesh'].hide_render = other!=c
        for m in c['mesh'].data.materials:
            n, l = m.node_tree.nodes, m.node_tree.links
            alpha = n['OUT_alpha'].inputs[0]
            if alpha.is_linked:
                l.new(alpha.links[0].from_socket, n['Principled BSDF'].inputs['Alpha'])
            n['Principled BSDF'].inputs['Roughness'].default_value = m['rough']
        for view in ['front', 'quarter', 'side', 'face']:
            path = folder/(c['name']+'_'+view+'.png')
            render_view(camera, c['mesh'], path, view, size=500, face=view=='face')
            paths.append(path)
    sheet(paths, TEMP/'people.png', 4)


def imported_cast():
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    cast = []
    for name in NAMES:
        root = bpy.data.objects.get(name)
        assert root
        mesh = next(o for o in root.children_recursive if o.type=='MESH')
        rig = next(o for o in root.children_recursive if o.type=='ARMATURE')
        if rig.animation_data:
            rig.animation_data.action = None
            for track in rig.animation_data.nla_tracks:
                track.mute = True
        for pb in rig.pose.bones:
            pb.matrix_basis.identity()
        cast.append({'name':name, 'root':root, 'mesh':mesh, 'rig':rig})
    return cast


def reviews(round_number, poses=False):
    cast = imported_cast()
    shown = [c['mesh'] for c in cast]
    for o in bpy.data.objects:
        o.hide_render = o.type=='MESH' and o not in shown
    tag = '-'.join(NAMES) if len(NAMES)<7 else 'all'
    folder = TEMP/('round'+str(round_number))
    folder.mkdir(exist_ok=True)
    camera, lights = setup_render()
    paths = []
    for c in cast:
        for other in cast:
            other['mesh'].hide_render = other!=c
        for view in ['front', 'quarter', 'side', 'face']:
            path = folder/(c['name']+'_'+view+'.png')
            render_view(camera, c['mesh'], path, view, size=500, face=view=='face')
            paths.append(path)
    sheet(paths, TEMP/('final-'+tag+'.png'), 4)
    if poses:
        pose_paths, manifest = [], []
        for c in cast:
            for other in cast:
                other['mesh'].hide_render = other!=c
            rig = c['rig']
            for clip, (duration, loop) in CLIPS[family(c['name'])].items():
                name = c['name']+'_'+clip
                # Importer stores each glTF clip as an action/NLA strip.
                candidates = [s for track in rig.animation_data.nla_tracks for s in track.strips if name in s.action.name]
                assert candidates, ('imported action', name)
                strip = candidates[0]
                rig.animation_data.action = strip.action
                if hasattr(rig.animation_data, 'action_slot'):
                    rig.animation_data.action_slot = strip.action_slot
                for j, fraction in enumerate([0, .25, .5, .75] if loop else [0, 1/3, 2/3, 1]):
                    frame = strip.action_frame_start+fraction*(strip.action_frame_end-strip.action_frame_start)
                    bpy.context.scene.frame_set(int(frame), subframe=frame%1)
                    path = folder/(name+'_'+str(j)+'.png')
                    render_view(camera, c['mesh'], path, 'quarter', size=260)
                    pose_paths.append(path)
                manifest.append(name)
                rig.animation_data.action = None
                for pb in rig.pose.bones:
                    pb.matrix_basis.identity()
        sheet(pose_paths, TEMP/('poses-'+tag+'.png'), 4, 240)
        (TEMP/'pose-rows.json').write_text(json.dumps(manifest, indent=2))
    print('REVIEW ROUND', round_number, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--review', action='store_true')
    parser.add_argument('--round', type=int, choices=[0, 1, 2], default=2)
    parser.add_argument('--people', action='store_true', help='Only build and show the characters, no bake')
    parser.add_argument('--only', default='')
    parser.add_argument('--from-baked', action='store_true', help='Reuse the baked models, redo animation and export')
    parser.add_argument('--no-review', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    TEMP.mkdir(parents=True, exist_ok=True)
    os.environ['OPTIX_CACHE_PATH'] = str(TEMP/'optix-cache')
    if args.verify:
        verify()
        return
    if args.review:
        if args.only:
            NAMES[:] = args.only.split(',')
        reviews(args.round, poses=args.round==2)
        return
    if args.only:
        NAMES[:] = args.only.split(',')
    if args.from_baked:
        bpy.ops.wm.open_mainfile(filepath=str(TEMP/'baked.blend'))
        saved = json.loads((TEMP/'bones.json').read_text())
        cast = [{'name': n, 'root': bpy.data.objects[n], 'mesh': bpy.data.objects[n+'_mesh'], 'rig': bpy.data.objects[n+'_armature'],
                 'bones': {k: (Vector(a), Vector(b), p) for k, (a, b, p) in saved[n].items()}} for n in NAMES]
    else:
        clear_scene()
        cast = [person(n) for n in NAMES]
        if args.people:
            people_sheet(cast)
            return
        bake(cast)
        (TEMP/'bones.json').write_text(json.dumps({c['name']: {k: [list(a), list(b), p] for k, (a, b, p) in c['bones'].items()} for c in cast}))
        bpy.ops.wm.save_as_mainfile(filepath=str(TEMP/'baked.blend'))
    for c in cast:
        c['root']['speed'] = dict(zip(['walk', 'run'], SPEED[family(c['name'])]))
    animate(cast)
    export(cast)
    verify()
    if not args.no_review:
        reviews(2, poses=True)


if __name__=='__main__':
    main()
