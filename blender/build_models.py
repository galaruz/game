"""Özgün VR varlıkları; Blender 5.3, harici paket gerektirmez.

Çalıştırma: blender --background --factory-startup --python blender/build_models.py --
  --quality final [--only guns|hands|enemies] [--verify]
--verify tek başına mevcut üç dosyayı yeniden içe aktarır; üretim yapmaz.
--round 0|1|2 selects the preview review folder (default 2).
Oyun uzayı metre, Y yukarı; silah -Z, düşman +Z. Blender uzayı (x,-z,y).
Silah body/action/magazine pivotları (0,0,0); action +Z, şarjör -Y hareket eder.
El finger pivotu (0.025,-0.025,0), destek elinde X aynalanır.
Robot legL=(-.2,-.23,0), legR=(.2,-.23,0), arm=(.47,.375,.03).
Yeni kalça/omuz pivotları GLB extras.gamePivot içinde de bulunur. Eski oyun
kemikleri sıfırdadır: entegrasyonda yerel dönüşler bu pivotlara uygulanmalıdır.
Dev robot da aynı temel ölçekte, oyunun 2.22 ölçeği dışarıda uygulanır.
Yılan/örümcek bu index.html sürümünde bulunmuyor; istenen ölçülere göre üretilir.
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
import bmesh
from mathutils import Vector
from mathutils.geometry import tessellate_polygon
from bpy_extras.object_utils import world_to_camera_view

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets'
TEMP = Path(tempfile.gettempdir()) / 'wt-models-previews'
os.environ['OPTIX_CACHE_PATH'] = str(TEMP / 'optix-cache')
MUZZLES = [-.185, -.64, -.76, -.36, -.9, -.43]
ENEMIES = ['asker', 'kalkanli', 'kosucu', 'devrobot', 'anagemi', 'yilanhead',
           'yilansegment', 'orumcekbody', 'orumceklegupper', 'orumceklegLower',
           'drone0', 'drone1', 'drone2']
PIVOTS = {'legL': (-.2, -.23, 0), 'legR': (.2, -.23, 0), 'arm': (.47, .375, .03)}
MATS = {}
GROUP = None
PARTS = []


def xyz(p):
    return Vector((p[0], -p[2], p[1]))


def select(objects):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def material(name, color, rough=.6, metal=.0, grain=150, glow=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    p = n.get('Principled BSDF')
    p.inputs['Metallic'].default_value = metal
    p.inputs['Roughness'].default_value = rough
    tex = n.new('ShaderNodeTexNoise')
    coord=n.new('ShaderNodeTexCoord')
    l.new(coord.outputs['Object'],tex.inputs[0])
    tex.inputs['Scale'].default_value = grain
    tex.inputs['Detail'].default_value = 3
    ramp = n.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = .15
    ramp.color_ramp.elements[0].color = (*[v * .65 for v in color], 1)
    ramp.color_ramp.elements[1].position = .85
    ramp.color_ramp.elements[1].color = (*color, 1)
    l.new(tex.outputs['Fac'], ramp.inputs[0])
    l.new(ramp.outputs[0], p.inputs['Base Color'])
    bump = n.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .18
    bump.inputs['Distance'].default_value = .00015 if name != 'wood' else .0004
    l.new(tex.outputs['Fac'], bump.inputs['Height'])
    l.new(bump.outputs[0], p.inputs['Normal'])
    # Yuvarlatılmış yüksek modelin kenar eğriliği boya aşınmasını belirler.
    geo = n.new('ShaderNodeNewGeometry')
    edge = n.new('ShaderNodeValToRGB')
    edge.color_ramp.elements[0].position = .48
    edge.color_ramp.elements[0].color = (0, 0, 0, 1)
    edge.color_ramp.elements[1].position = .56
    edge.color_ramp.elements[1].color = (.5, .5, .5, 1)
    l.new(geo.outputs['Pointiness'], edge.inputs[0])
    mix = n.new('ShaderNodeMixRGB')
    l.new(edge.outputs[0], mix.inputs[0])
    l.new(ramp.outputs[0], mix.inputs[1])
    mix.inputs[2].default_value = (.38, .42, .45, 1) if metal else (*color, 1)
    l.new(mix.outputs[0], p.inputs['Base Color'])
    if name == 'wood':
        mapping = n.new('ShaderNodeVectorMath')
        mapping.operation = 'MULTIPLY'
        coord = n.new('ShaderNodeTexCoord')
        l.new(coord.outputs['Object'], mapping.inputs[0])
        mapping.inputs[1].default_value = (8, .35, 8)
        l.new(mapping.outputs[0], tex.inputs[0])
        tex.inputs['Scale'].default_value = 18
    if glow:
        p.inputs['Emission Color'].default_value = (*color, 1)
        p.inputs['Emission Strength'].default_value = 1
    m['rough'], m['metal'], m['glow'] = rough, metal, glow
    MATS[name] = m
    return m


def palette():
    material('steel', (.14, .19, .23), .44, .86)
    material('edge', (.38, .43, .46), .35, .95)
    material('polymer', (.105, .13, .145), .8, 0, 600)
    material('rubber', (.075, .09, .095), .93, 0, 700)
    material('wood', (.36, .18, .075), .61, 0)
    material('cloth', (.31, .255, .16), .9, 0, 850)
    material('stitch', (.55, .46, .29), .95)
    material('armor', (.22, .31, .32), .57, .65)
    material('ochre', (.43, .32, .11), .64, .5)
    material('rust', (.39, .14, .075), .69, .45)
    material('dark', (.045, .065, .075), .75, .5)
    material('glow', (.03, .65, .48), .45, .3, glow=True)


def empty(name, pivot=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(o)
    o.location = xyz(pivot)
    o['gamePivot'] = list(pivot)
    return o


def finish(o, mat, bevel=0, smooth=False):
    o.name = 'piece'
    o.data.materials.append(MATS[mat])
    select([o])
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new('Silüet pahı', 'BEVEL')
        mod.width, mod.segments = bevel, 1
        bpy.ops.object.modifier_apply(modifier=mod.name)
    for p in o.data.polygons:
        p.use_smooth = smooth
    PARTS.append(o)
    return o


def box(p, size, mat='steel', bevel=None, rx=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=xyz(p))
    o = bpy.context.object
    o.scale = (size[0], size[2], size[1])
    o.rotation_euler.x = rx
    return finish(o, mat, min(size) * .15 if bevel is None else bevel)


def tube(p, radius, length, mat='steel', bore=0, axis=(0, 0, 1), sides=12):
    if not bore:
        bpy.ops.mesh.primitive_cylinder_add(vertices=sides,radius=radius,depth=length,location=xyz(p))
        o=bpy.context.object; o.rotation_mode='QUATERNION'
        o.rotation_quaternion=Vector((0,0,1)).rotation_difference(xyz(axis).normalized())
        finish(o,mat,smooth=True)
        for face in o.data.polygons: face.use_smooth=len(face.vertices)==4
        return o
    # Gerçek açık ağız: dış ve iç duvar ile iki halka, kapalı disk değil.
    verts, faces = [], []
    for z, r in [(-length/2, radius), (length/2, radius),
                 (-length/2, bore), (length/2, bore)]:
        verts.extend((r*math.cos(i*2*math.pi/sides), r*math.sin(i*2*math.pi/sides), z)
                     for i in range(sides))
    for i in range(sides):
        j = (i+1) % sides
        faces.extend([(i, j, sides+j, sides+i),
                      (2*sides+j, 2*sides+i, 3*sides+i, 3*sides+j),
                      (j, i, 2*sides+i, 2*sides+j),
                      (sides+i, sides+j, 3*sides+j, 3*sides+i)])
    mesh = bpy.data.meshes.new('borulu')
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    o = bpy.data.objects.new('tube', mesh)
    bpy.context.collection.objects.link(o)
    o.location = xyz(p)
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(xyz(axis).normalized())
    finish(o, mat, smooth=True)
    for face in o.data.polygons: face.use_smooth=face.index%4<2
    return o


def ellipsoid(p, size, mat='cloth', segments=12, rings=8):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings, radius=1, location=xyz(p))
    o = bpy.context.object
    o.scale = (size[0]/2, size[2]/2, size[1]/2)
    return finish(o, mat, smooth=True)


def rod(a, b, r, mat='edge', sides=8):
    a, b = Vector(a), Vector(b)
    return tube((a+b)/2, r, (b-a).length, mat, axis=b-a, sides=sides)


def bolt(p, r=.003, axis=(1, 0, 0)):
    tube(p, r, r*.55, 'edge', r*.28, axis, 6)


def join_node(root, name, pivot=(0, 0, 0)):
    global PARTS
    assert PARTS, name
    select(PARTS)
    if len(PARTS)>1: bpy.ops.object.join()
    o = bpy.context.object
    o.name = root.name + '/' + name
    world = o.matrix_world.copy()
    o.data.transform(world)
    o.matrix_world.identity()
    o.data.transform(__import__('mathutils').Matrix.Translation(-xyz(pivot)))
    o.location = xyz(pivot)
    o.parent = root
    o['gamePivot'] = list(pivot)
    PARTS = []
    return o


def lens(root, z, y, width, height):
    # Yerel UV lensin tamamında 0..1; atlas dışında basit malzeme.
    if 'lens' not in MATS:
        m = bpy.data.materials.new('lens'); m.use_nodes=True; MATS['lens']=m
        p = m.node_tree.nodes.get('Principled BSDF')
        p.inputs['Base Color'].default_value=(.18,.35,.4,1)
        p.inputs['Roughness'].default_value=.18; p.inputs['Metallic'].default_value=.15
        p.inputs['Alpha'].default_value = .32
        m.surface_render_method = 'DITHERED'
    for depth in z if isinstance(z,list) else [z]:
        if isinstance(z,list):
            bpy.ops.mesh.primitive_circle_add(vertices=24,radius=.5,fill_type='NGON',location=xyz((0,y,depth)))
            o=bpy.context.object
            uv=o.data.uv_layers.new(name='UVMap')
            for face in o.data.polygons:
                for li in face.loop_indices:
                    v=o.data.vertices[o.data.loops[li].vertex_index].co
                    uv.data[li].uv=(v.x+.5,v.y+.5)
        else:
            bpy.ops.mesh.primitive_plane_add(size=1, location=xyz((0,y,depth)))
            o=bpy.context.object
        o.rotation_euler.x = math.pi/2
        o.scale = (width, height, 1)
        finish(o,'lens')
    return join_node(root,'lens')


def gun_surfaces():
    for name,color,rough,metal,grain in [
        ('gunmetal',(.055,.065,.075),.48,.88,700),
        ('gunedge',(.15,.17,.19),.4,.92,900),
        ('charcoal',(.012,.016,.01),.79,0,720),
        ('fde',(.07,.05,.026),.82,0,650),
        ('walnut',(.026,.009,.0035),.58,0,30),
        ('glovefabric',(.065,.038,.017),.94,0,1100),
        ('sleeve',(.022,.029,.017),.96,0,900),
        ('gloveleather',(.009,.011,.008),.73,0,800),
        ('seam',(.23,.17,.095),.95,0,450)]:
        m=material(name,color,rough,metal,grain)
        n,l=m.node_tree.nodes,m.node_tree.links
        p=n.get('Principled BSDF'); noise=n.get('Noise Texture')
        ramps=[node for node in n if node.type=='VALTORGB']
        ramps[0].color_ramp.elements[0].color=(*[v*.82 for v in color],1)
        ramps[1].color_ramp.elements[0].position=.515
        ramps[1].color_ramp.elements[1].position=.62
        ramps[1].color_ramp.elements[1].color=(.18,.18,.18,1)
        roughness=n.new('ShaderNodeMapRange')
        roughness.inputs['From Min'].default_value=0
        roughness.inputs['From Max'].default_value=1
        roughness.inputs['To Min'].default_value=rough*.65
        roughness.inputs['To Max'].default_value=min(1,rough*1.17)
        l.new(noise.outputs['Fac'],roughness.inputs[0]); l.new(roughness.outputs[0],p.inputs['Roughness'])
        base=p.inputs['Base Color'].links[0].from_socket
        ao=n.new('ShaderNodeAmbientOcclusion'); ao.inputs['Distance'].default_value=.012
        dirt=n.new('ShaderNodeMixRGB'); dirt.blend_type='MULTIPLY'; dirt.inputs[0].default_value=.65
        l.new(base,dirt.inputs[1]); l.new(ao.outputs['AO'],dirt.inputs[2]); l.new(dirt.outputs[0],p.inputs['Base Color'])
        if name=='walnut':
            mapping=n.new('ShaderNodeVectorMath'); mapping.operation='MULTIPLY'
            coord=n.new('ShaderNodeTexCoord'); l.new(coord.outputs['Object'],mapping.inputs[0])
            mapping.inputs[1].default_value=(14,.4,12)
            l.new(mapping.outputs[0],noise.inputs[0])
            noise.inputs['Scale'].default_value=22
            n.get('Bump').inputs['Distance'].default_value=.00035


def rounded(o, width=.002, segments=3):
    weight_name='__mod_weightednormals_faceweight'
    weights=o.data.attributes.get(weight_name) or o.data.attributes.new(weight_name,'INT','FACE')
    weights.data.foreach_set('value',[2]*len(o.data.polygons))
    select([o]); mod=o.modifiers.new('Machined radii','BEVEL')
    mod.width=width; mod.segments=segments; mod.harden_normals=True; mod.face_strength_mode='FSTR_NEW'
    bpy.ops.object.modifier_apply(modifier=mod.name)
    weights=o.data.attributes[weight_name].data
    for face in o.data.polygons: face.use_smooth=face.use_smooth or weights[face.index].value<2
    mod=o.modifiers.new('Face normals','WEIGHTED_NORMAL'); mod.keep_sharp=True
    mod.use_face_influence=True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return o


def profile(points, width, mat='gunmetal', bevel=.002, x=0):
    # Side outlines are in (muzzle-axis Z, height Y); widths may taper per station.
    widths=[width]*len(points) if isinstance(width,(float,int)) else width
    assert len(widths)==len(points) and len(points)>=3
    verts=[xyz((x+side*w/2,y,z)) for side in [-1,1] for (z,y),w in zip(points,widths)]
    count=len(points)
    outline=[Vector((z,y,0)) for z,y in points]
    cap=tessellate_polygon([outline])
    faces=[tuple(reversed(tri)) for tri in cap]+[tuple(i+count for i in tri) for tri in cap]
    faces += [(j,(j+1)%count,(j+1)%count+count,j+count) for j in range(count)]
    mesh=bpy.data.meshes.new('contour'); mesh.from_pydata(verts,[],faces); mesh.update()
    o=bpy.data.objects.new('contour',mesh); bpy.context.collection.objects.link(o)
    finish(o,mat)
    select([o]); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.normals_make_consistent(inside=False); bpy.ops.object.mode_set(mode='OBJECT')
    return rounded(o,bevel) if bevel else o


def cut(o, cutter):
    select([o]); mod=o.modifiers.new('Functional opening','BOOLEAN'); mod.operation='DIFFERENCE'
    mod.solver='EXACT'; mod.object=cutter
    bpy.ops.object.modifier_apply(modifier=mod.name)
    PARTS.remove(cutter); bpy.data.objects.remove(cutter,do_unlink=True)


def sweep(points, radius, mat='gunmetal'):
    curve=bpy.data.curves.new('formed contour','CURVE'); curve.dimensions='3D'
    curve.resolution_u=3; curve.bevel_depth=radius; curve.bevel_resolution=1
    spline=curve.splines.new('BEZIER'); spline.bezier_points.add(len(points)-1)
    for bp,p in zip(spline.bezier_points,points):
        bp.co=xyz(p); bp.handle_left_type='AUTO'; bp.handle_right_type='AUTO'
    o=bpy.data.objects.new('formed contour',curve); bpy.context.collection.objects.link(o)
    select([o]); bpy.ops.object.convert(target='MESH')
    return finish(bpy.context.object,mat,smooth=True)


def pin(p, r=.003, axis=(1,0,0)):
    tube(p,r,.002,'gunedge',r*.38,axis,sides=8)


def trigger_group(z=-.045, scale=1):
    sweep([(0,-.019,z+.023),(0,-.049,z+.025),(0,-.062,z+.009),
           (0,-.061,z-.025),(0,-.05,z-.039),(0,-.021,z-.036)],.0035*scale)
    sweep([(0,-.019,z+.002),(0,-.035,z-.006),(0,-.047,z-.003)],.0025,'gunedge')


def ergonomic_grip(mat='charcoal'):
    stations=[(-.017,.006,.03,.042),(-.03,.008,.031,.044),(-.047,.014,.029,.043),
              (-.064,.019,.028,.04),(-.082,.024,.029,.037),(-.09,.026,.027,.031)]
    verts=[]; faces=[]; sides=16
    for y,z,w,d in stations:
        for j in range(sides):
            c,s=math.cos(j*math.tau/sides),math.sin(j*math.tau/sides)
            verts.append(xyz((math.copysign(abs(c)**.65,c)*w/2,y,z+math.copysign(abs(s)**.8,s)*d/2)))
    faces=[tuple(reversed(range(sides))),tuple(range(len(verts)-sides,len(verts)))]
    for k in range(len(stations)-1):
        for j in range(sides):
            a=k*sides+j; b=k*sides+(j+1)%sides
            faces.append((a,b,b+sides,a+sides))
    mesh=bpy.data.meshes.new('Ergonomic backstrap'); mesh.from_pydata(verts,[],faces); mesh.update()
    o=bpy.data.objects.new('Grip shell',mesh); bpy.context.collection.objects.link(o); finish(o,mat,smooth=True)
    select([o]); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.normals_make_consistent(inside=False); bpy.ops.object.mode_set(mode='OBJECT')
    for x in [-.0148,.0148]:
        profile([(.027,-.037),(-.005,-.033),(.005,-.075),(.014,-.083),(.034,-.079)],
                .002,'gloveleather',.001,x)
        for j in range(5):
            sweep([(x,-.042-j*.007,.003+j*.0018),(x,-.045-j*.007,.025+j*.0018)],.00065,mat)
    profile([(.024,-.016),(.036,-.013),(.043,-.018),(.034,-.025)],.029,mat,.0015)


def tactical_stock(smg=False):
    tube((0,0,.09),.012,.17,'gunmetal',sides=12)
    if smg:
        for x in [-.018,.018]: rod((x,0,.02),(x,-.011,.24),.004,'gunedge')
    shell=profile([(.075,.012),(.12,.022),(.255,.007),(.277,-.008),(.276,-.087),
                   (.247,-.081),(.232,-.042),(.135,-.038),(.095,-.022)],
                  [.031,.039,.045,.046,.045,.045,.034,.031,.03],'charcoal',0)
    cut(shell,profile([(.145,-.009),(.236,-.015),(.245,-.051),(.23,-.035),(.147,-.027)],.08,bevel=0))
    rounded(shell,.003)
    profile([(.268,.004),(.287,-.006),(.288,-.09),(.276,-.092),(.265,-.077)],.047,'gloveleather',.003)
    profile([(.113,.022),(.241,.014),(.248,.002),(.13,.008)],.043,'fde',.002)
    for y in [-.072,-.054,-.036,-.018]: box((0,y,.288),(.038,.0025,.003),'charcoal',0)
    pin((.025,-.062,.259),.004)


def rail(z, length, y=.044):
    box((0,y,z),(.021,.008,length),'gunmetal',.001)
    for j in range(int(length/.017)):
        box((0,y+.006,z-length/2+.008+j*.017),(.027,.004,.008),'gunmetal',.0005)


def muzzle_brake(end, radius=.014, length=.04, bore=.006):
    o=tube((0,0,end+length/2),radius,length,'gunmetal',bore,sides=16)
    for z in [end+length*.3,end+length*.7]:
        cut(o,box((0,0,z),(radius*3,.01,.005),'dark',0))
    rounded(o,.0006,2)
    tube((0,0,end+length-.004),radius*1.04,.006,'gunedge',bore,sides=16)


def curved_magazine(smg=False):
    if smg:
        points=[(-.096,-.022),(-.132,-.022),(-.136,-.092),(-.151,-.157),
                (-.139,-.179),(-.11,-.17),(-.103,-.1)]
    else:
        points=[(-.093,-.025),(-.155,-.025),(-.163,-.082),(-.184,-.14),
                (-.204,-.179),(-.171,-.194),(-.14,-.16),(-.116,-.096)]
    profile(points,.028 if smg else .031,'gunmetal',.003)
    for x in [-.0155,.0155]:
        for j in range(5):
            y=-.064-j*.022; z=-.118-j*j*(.0006 if smg else .0026)
            sweep([(x,y,z-.019),(x,y-.005,z),(x,y-.009,z+.014)],.0015,'charcoal')
    for x in [-.016,.016]:
        for dz in [-.012,.006]:
            points=[(x,-.045,-.117+dz*.5),(x,-.095,-.12+dz*.5),(x,-.147,-.128+dz*.5)] if smg else [(x,-.045,-.122+dz),(x,-.095,-.131+dz),(x,-.147,-.15+dz)]
            sweep(points,.0008,'gunedge')


def walnut_stock():
    stations=[(.012,.013,-.035,.043),(.035,.009,-.078,.035),(.057,.004,-.084,.032),
              (.086,-.002,-.06,.031),(.12,-.007,-.063,.035),(.18,-.009,-.08,.045),
              (.25,-.017,-.11,.051),(.318,-.03,-.129,.052)]
    verts=[]; faces=[]; sides=16
    for z,top,bottom,width in stations:
        for j in range(sides):
            c,s=math.cos(j*math.tau/sides),math.sin(j*math.tau/sides)
            verts.append(xyz((math.copysign(abs(c)**.45,c)*width/2,
                              (top+bottom)/2+math.copysign(abs(s)**.55,s)*(top-bottom)/2,z)))
    faces=[tuple(reversed(range(sides))),tuple(range(len(verts)-sides,len(verts)))]
    for k in range(len(stations)-1):
        for j in range(sides):
            a=k*sides+j; b=k*sides+(j+1)%sides; faces.append((a,b,b+sides,a+sides))
    mesh=bpy.data.meshes.new('Walnut wrist and dropped comb'); mesh.from_pydata(verts,[],faces); mesh.update()
    o=bpy.data.objects.new('Shaped walnut',mesh); bpy.context.collection.objects.link(o); finish(o,'walnut',smooth=True)
    select([o]); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.normals_make_consistent(inside=False); bpy.ops.object.mode_set(mode='OBJECT')


def guns(round_no):
    gun_surfaces(); roots=[]
    for i in range(6):
        root=empty('gun'+str(i)); roots.append(root)
        if i!=2: ergonomic_grip('fde' if i==5 else 'charcoal')
        trigger_group()
        if i==0:
            frame=profile([(.03,-.009),(.017,-.022),(-.022,-.027),(-.075,-.025),
                           (-.096,-.019),(-.173,-.018),(-.177,-.006),(-.145,.001),(.025,.001)],
                          [.028,.029,.028,.026,.025,.024,.026,.028,.03],'charcoal',.0018)
            tube((0,.012,-.105),.008,.16,'gunmetal',.0048,sides=20)
            tube((0,-.009,-.127),.0035,.088,'gunedge',sides=12)
            for j in range(4): box((0,-.020,-.11-j*.014),(.027,.004,.006),'gunmetal',.0006)
            for x in [-.015,.015]:
                pin((x,-.014,-.005)); pin((x,-.012,-.031),.0023)
                profile([(.008,-.009),(-.026,-.009),(-.032,-.015),(.006,-.016)],.003,'gunmetal',.0006,x)
                profile([(-.04,-.012),(-.051,-.012),(-.05,-.018),(-.041,-.018)],.003,'gunedge',.0005,x)
        elif i in [1,3]:
            smg=i==3; front=-.26 if smg else -.48
            receiver=profile([(.042,.02),(.017,.034),(-.125,.034),(-.195,.026),
                              (-.195,-.02),(-.161,-.037),(-.097,-.04),(-.081,-.023),(.03,-.019)],
                             .043,bevel=0)
            cut(receiver,box((.022,.013,-.075),(.027,.02,.058),'dark',.002))
            cut(receiver,box((0,-.033,-.123),(.027,.026,.049),'dark',.001))
            rounded(receiver,.002)
            tube((.007,.007,-.076),.011,.062,'gunedge',sides=12)
            well=profile([(-.085,-.019),(-.157,-.019),(-.164,-.045),(-.091,-.049)],.042,'gunmetal',0)
            cut(well,box((0,-.034,-.115 if smg else -.124),(.031 if smg else .034,.08,.04 if smg else .065),'dark',.001))
            rounded(well,.0018)
            hg=profile([(-.179,.027),(front+.017,.025),(front,.012),(front,-.021),
                        (front+.021,-.03),(-.182,-.028)], [.045,.038,.035,.035,.038,.045],
                       'fde' if smg else 'charcoal',0)
            count=3 if smg else 7
            for j in range(count):
                z=front+.028+j*(abs(front+.18)-.03)/count
                cut(hg,box((0,.002,z),(.08,.012,.02),'dark',.002))
            rounded(hg,.0015,3)
            tube((0,0,(front+MUZZLES[i]+.04)/2),.0095,abs(front-MUZZLES[i]-.04),'gunmetal',.0048,sides=16)
            muzzle_brake(MUZZLES[i])
            tube((0,0,front-.009),.014,.02,'gunmetal',.009,sides=12)
            rod((0,.018,-.18),(0,.018,front),.0035,'gunedge')
            rail((front+.04)/2,abs(front)-.04)
            tactical_stock(smg)
            for x in [-.023,.023]:
                pin((x,-.009,.012)); pin((x,-.016,-.161))
                tube((x,-.008,-.023),.005,.003,'gunmetal',axis=(1,0,0),sides=12)
                rod((x,-.008,-.023),(x,-.018,-.01),.002,'gunedge')
            profile([(-.04,.005),(-.051,.006),(-.052,-.009),(-.042,-.008)],.005,'gunedge',.0007,-.025)
            box((0,.064,-.08),(.036,.018,.046),'gunmetal',.002)
            for x in [-.021,.021]: profile([(-.094,.064),(-.09,.112),(-.065,.112),(-.061,.064)],.006,'gunmetal',.001,x)
            box((0,.113,-.078),(.046,.005,.029),'gunmetal',.001)
            if smg:
                profile([(-.223,-.025),(-.249,-.026),(-.256,-.105),(-.239,-.116),(-.222,-.094)],.028,'charcoal',.003)
                for y in [-.05,-.064,-.078,-.092]: box((0,y,-.243),(.03,.003,.022),'gloveleather',.0007)
        elif i==2:
            receiver=profile([(.038,.025),(-.164,.025),(-.196,.006),(-.187,-.025),
                              (-.127,-.039),(-.025,-.027),(.029,-.018)],.046,bevel=0)
            cut(receiver,box((.023,.008,-.09),(.026,.021,.076),'dark',.002))
            cut(receiver,box((0,-.028,-.095),(.028,.025,.079),'dark',.003))
            rounded(receiver,.0025)
            tube((.005,.003,-.084),.012,.075,'gunedge',sides=12)
            tube((0,0,-.466),.0125,.588,'gunmetal',.009,sides=20)
            walnut_stock()
            profile([(.319,-.026),(.336,-.031),(.336,-.128),(.32,-.134)],.053,'gloveleather',.003)
            for x in [-.018,.018]:
                sweep([(x,-.03,.039),(x,-.047,.044),(x,-.069,.037)],.001,'gunmetal')
            tube((0,.014,-.73),.0025,.006,'gunedge',axis=(0,1,0),sides=10)
            box((0,.015,-.45),(.007,.004,.51),'gunmetal',.0005)
            for z in [-.25,-.36,-.47,-.58,-.69]: box((0,.009,z),(.006,.012,.009),'gunmetal',.0004)
            pin((.024,-.007,.004),.0035)
        elif i==4:
            tube((0,0,-.075),.022,.24,'gunmetal',sides=20)
            chassis=profile([(.039,-.014),(-.19,-.014),(-.23,-.025),(-.45,-.027),(-.47,-.04),
                             (-.446,-.056),(-.17,-.052),(-.145,-.062),(-.084,-.055),(-.064,-.029),(.034,-.031)],
                            [.049,.048,.043,.035,.031,.032,.043,.043,.041,.039,.047],'fde',0)
            for z in [-.24,-.29,-.34,-.39]: cut(chassis,box((0,-.04,z),(.08,.012,.025),'dark',.002))
            rounded(chassis,.002)
            tactical_stock()
            profile([(.105,.036),(.234,.031),(.25,.02),(.24,.004),(.119,.01)],.047,'charcoal',.003)
            barrel=tube((0,0,-.522),.012,.696,'gunmetal',.0055,sides=20)
            for j in range(8):
                a=j*math.tau/8
                cut(barrel,tube((math.cos(a)*.013,math.sin(a)*.013,-.53),.003,.48,'dark',sides=8))
            muzzle_brake(-.9,.02,.06,.007)
            rail(-.09,.2,.028)
            for z in [-.04,-.21]:
                box((0,.048,z),(.031,.028,.023),'gunmetal',.001)
                tube((0,.08,z),.024,.024,'gunmetal',.0195,sides=20)
                for x in [-.025,.025]: pin((x,.08,z),.0025)
            tube((0,.08,-.135),.02,.29,'gunmetal',.0175,sides=24)
            for z in [.024,-.25]:
                bpy.ops.mesh.primitive_cone_add(vertices=24,radius1=.021 if z>0 else .029,radius2=.029 if z>0 else .021,depth=.065,location=xyz((0,.08,z)))
                o=bpy.context.object; o.rotation_euler.x=math.pi/2; finish(o,'gunmetal',smooth=True)
            for z in [.048,-.308]: tube((0,.08,z),.029,.03,'gunmetal',.025,sides=24)
            for p,axis in [((0,.108,-.13),(0,1,0)),((.028,.08,-.13),(1,0,0))]:
                tube(p,.012,.024,'gunmetal',axis=axis,sides=16)
                for j in range(12):
                    a=j*math.tau/12
                    if axis[0]: rod((.033,.08+math.cos(a)*.012,-.13+math.sin(a)*.012),(.04,.08+math.cos(a)*.012,-.13+math.sin(a)*.012),.0007,'gunedge',4)
            for x in [-.026,.026]:
                rod((x,-.055,-.39),(x*1.7,-.073,-.57),.004,'gunmetal')
                tube((x*1.7,-.073,-.57),.007,.024,'gloveleather',axis=(0,0,1),sides=10)
        else:
            profile([(.037,.028),(-.103,.028),(-.12,.005),(-.104,-.025),(-.018,-.028),(.035,-.017)],.052,'gunmetal',.002)
            tactical_stock(True)
            tube((0,0,-.326),.035,.208,'gunmetal',.027,sides=24)
            tube((0,0,-.423),.038,.014,'gunedge',.027,sides=24)
            profile([(-.272,-.033),(-.307,-.033),(-.312,-.112),(-.295,-.124),(-.271,-.108)],.032,'fde',.004)
            for y in [-.055,-.071,-.087,-.103]: box((0,y,-.295),(.034,.004,.025),'charcoal',.001)
            for x in [-.015,.015]: rod((x,.032,-.254),(x,.098,-.254),.0018,'gunmetal',6)
            for j in range(4): box((0,.041+j*.016,-.254),(.032,.0025,.003),'gunedge',.0004)
            tube((0,.038,-.25),.006,.039,'gunmetal',axis=(1,0,0),sides=10)
        join_node(root,'body')
        if i==0:
            slide=profile([(.026,.005),(.026,.024),(.011,.03),(-.159,.03),(-.179,.023),
                           (-.181,.006),(-.168,.002),(.012,.002)],
                          [.027,.025,.019,.019,.025,.027,.027,.027],bevel=0)
            cut(slide,box((.008,.024,-.076),(.027,.024,.039),'dark',.0015))
            for x in [-.014,.014]:
                for j in range(7): cut(slide,box((x,.017,.011-j*.005),(.003,.019,.002),'dark',0))
            rounded(slide,.0008,3)
            box((0,.023,-.074),(.018,.008,.033),'gunedge',.001)
            box((0,.036,-.158),(.004,.012,.005),'gunmetal',.0007)
            for x in [-.009,.009]: box((x,.035,.016),(.005,.014,.008),'gunmetal',.0007)
            tube((0,-.003,.028),.004,.007,'gunedge',sides=10)
        elif i==2:
            pump=profile([(-.239,-.026),(-.26,-.013),(-.385,-.013),(-.42,-.024),
                          (-.412,-.05),(-.39,-.06),(-.26,-.057),(-.24,-.047)],
                         .048,'walnut',.005)
            cut(pump,tube((0,-.033,-.33),.013,.22,'dark',sides=16))
            for j in range(10):
                for x in [-.024,.024]: cut(pump,box((x,-.035,-.397+j*.014),(.009,.035,.004),'dark',.0006))
            rounded(pump,.0005,2)
            for x in [-.018,.018]: rod((x,-.026,-.2),(x,-.026,-.3),.003,'gunedge')
        elif i==4:
            tube((0,0,-.06),.017,.13,'gunedge',sides=16)
            rod((.014,0,-.008),(.052,-.029,-.008),.0045,'gunedge')
            ellipsoid((.057,-.034,-.008),(.026,.028,.026),'charcoal',16,10)
            for j in range(10):
                a=j*math.tau/10
                rod((.057+math.cos(a)*.012,-.043,-.008+math.sin(a)*.012),(.057+math.cos(a)*.012,-.027,-.008+math.sin(a)*.012),.0008,'gunedge',4)
        else:
            tube((.026,.013,-.032),.0035,.025,'gunedge',axis=(1,0,0),sides=10)
            box((.041,.013,-.032),(.007,.011,.018),'charcoal',.001)
        join_node(root,'action')
        if i==0:
            profile([(-.012,-.02),(.012,-.021),(.038,-.086),(.01,-.089)],.022,'gunmetal',.001)
            profile([(.008,-.086),(.039,-.085),(.04,-.09),(.011,-.093)],.029,'charcoal',.001)
        elif i in [1,3]: curved_magazine(i==3)
        elif i==2:
            tube((0,-.033,-.353),.0115,.48,'gunmetal',sides=16)
            tube((0,-.033,-.591),.0125,.022,'gunedge',sides=16)
        elif i==4:
            profile([(-.074,-.039),(-.137,-.039),(-.138,-.1),(-.126,-.108),(-.073,-.103)],.033,'gunmetal',.002)
            for x in [-.017,.017]:
                for z in [-.09,-.12]: box((x,-.075,z),(.002,.042,.003),'charcoal',.0005)
        else:
            drum=tube((0,-.052,-.163),.079,.135,'gunmetal',sides=36)
            for j in range(6):
                a=j*math.tau/6; x,y=math.sin(a)*.052,-.052+math.cos(a)*.052
                cut(drum,tube((x,y,-.163),.021,.16,'dark',sides=16))
                for z in [-.232,-.094]: tube((x,y,z),.023,.004,'gunedge',.021,sides=16)
            rounded(drum,.0008,2)
            tube((0,-.052,-.163),.014,.145,'gunmetal',.006,sides=12)
            for z in [-.235,-.09]: tube((0,-.052,z),.012,.003,'gunedge',.005,sides=12)
        join_node(root,'magazine')
        if i in [1,3]: lens(root,-.072,.09,.034,.036)
        if i==4: lens(root,[.063,-.323],.08,.048,.048)
        root['muzzleZ']=MUZZLES[i]
    return roots


def glove_segment(a,b,r1,r2):
    a,b=Vector(a),Vector(b)
    bpy.ops.mesh.primitive_cone_add(vertices=12,radius1=r1,radius2=r2,depth=(b-a).length,location=xyz((a+b)/2))
    o=bpy.context.object; o.rotation_mode='QUATERNION'; o.rotation_quaternion=Vector((0,0,1)).rotation_difference(xyz(b-a).normalized())
    finish(o,'glovefabric',smooth=True)
    ellipsoid(a,(r1*2,r1*2,r1*2),'glovefabric',12,8)
    ellipsoid(b,(r2*2,r2*2,r2*2),'glovefabric',12,8)


def glove_fuse(budget):
    global PARTS
    select(PARTS); bpy.ops.object.join(); o=bpy.context.object
    bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
    remesh=o.modifiers.new('Continuous glove surface','REMESH'); remesh.mode='VOXEL'
    remesh.voxel_size=.00135; remesh.use_smooth_shade=True
    bpy.ops.object.modifier_apply(modifier=remesh.name)
    # Remove isolated sub-voxel scraps left by the cloth fold union.
    bm=bmesh.new(); bm.from_mesh(o.data); unseen=set(bm.verts); components=[]
    while unseen:
        pending=[unseen.pop()]; component=set(pending)
        while pending:
            for edge in pending.pop().link_edges:
                for v in edge.verts:
                    if v in unseen: unseen.remove(v); component.add(v); pending.append(v)
        components.append(component)
    keep=max(components,key=len)
    assert len(keep)>.99*len(bm.verts),('Detached glove anatomy',len(keep),len(bm.verts))
    bmesh.ops.delete(bm,geom=[v for v in bm.verts if v not in keep],context='VERTS')
    bm.to_mesh(o.data); bm.free()
    smooth=o.modifiers.new('Anatomical blend','SMOOTH'); smooth.factor=.65; smooth.iterations=3
    bpy.ops.object.modifier_apply(modifier=smooth.name)
    dec=o.modifiers.new('Glove game topology','DECIMATE'); dec.ratio=min(1,budget/max(1,triangles(o)))
    bpy.ops.object.modifier_apply(modifier=dec.name)
    o.data.materials.clear(); o.data.materials.append(MATS['glovefabric'])
    for p in o.data.polygons: p.material_index=0; p.use_smooth=True
    PARTS=[o]
    return o


def hands(round_no):
    gun_surfaces(); roots=[]
    for support in [False,True]:
        root=empty('gloveSupport' if support else 'gloveGrip'); roots.append(root)
        if not support:
            ellipsoid((.025,-.052,.019),(.027,.076,.048),'glovefabric',20,12)
            ellipsoid((.016,-.072,.027),(.025,.036,.035),'glovefabric',16,10)
            ellipsoid((.005,-.019,.025),(.032,.019,.026),'glovefabric',16,10)
            paths=[]
            for j in range(3):
                y=-.042-j*.017; z=-.012+j*.005
                paths.append([(.029,y,.003),(.025,y-.003,z-.01),(.005,y-.004,z-.02),(-.016+j*.003,y-.004,z-.009)])
            thumb=[(.018,-.018,.032),(-.003,-.021,.034),(-.021,-.03,.017),(-.019,-.038,-.004)]
            index=[(.025,-.025,0),(.025,-.026,-.023),(.019,-.031,-.041),(.006,-.038,-.052)]
            wrist=(.025,-.096,.045); elbow=(.037,-.224,.224)
        else:
            # The game places this root at (-.025,-.018,-.34), under a 5 cm handguard.
            ellipsoid((.025,-.022,.005),(.06,.027,.07),'glovefabric',20,12)
            ellipsoid((.055,-.012,.016),(.027,.036,.045),'glovefabric',16,10)
            paths=[]
            for j in range(3):
                z=.02-j*.019
                paths.append([(.005,-.02,z),(-.009,-.009,z-.002),(-.008,.011,z-.003),(.005,.022,z-.003)])
            thumb=[(.051,-.015,.035),(.06,.002,.028),(.055,.022,.014),(.043,.027,.007)]
            index=[(.007,-.019,-.036),(-.01,-.008,-.04),(-.009,.011,-.043),(.006,.022,-.043)]
            wrist=(.028,-.035,.047); elbow=(.008,-.148,.238)
        for j,path in enumerate(paths):
            for k in range(3): glove_segment(path[k],path[k+1],.0082-j*.0006-k*.00055,.0076-j*.0006-k*.00055)
        for k in range(3): glove_segment(thumb[k],thumb[k+1],.010-k*.0013,.009-k*.0013)
        glove_segment(wrist,tuple(Vector(wrist).lerp(Vector(elbow),.13)),.022,.023)
        glove_fuse(2150)
        if not support:
            profile([(.027,-.03),(.038,-.043),(.035,-.067),(.02,-.077),(.003,-.063),(.002,-.04)],
                    .006,'gloveleather',.002,.038)
            for j in range(3):
                ellipsoid((.037,-.043-j*.017,-.003+j*.005),(.009,.013,.015),'charcoal',12,6)
            sweep([(.037,-.026,.028),(.04,-.049,.037),(.036,-.079,.036)],.0011,'gloveleather')
            for j in range(8):
                y=-.03-j*.006
                rod((.039,y,.033),(.039,y-.002,.034),.00045,'seam',4)
        else:
            ellipsoid((.024,-.035,.004),(.04,.008,.041),'gloveleather',16,8)
            for j in range(3): ellipsoid((-.014,-.001,.019-j*.019),(.009,.013,.015),'charcoal',12,6)
            sweep([(.005,-.033,.036),(.033,-.039,.026),(.049,-.027,.007)],.001,'seam')
        join_node(root,'palm')
        for k in range(3): glove_segment(index[k],index[k+1],.0075-k*.0008,.0068-k*.0008)
        glove_fuse(480)
        if not support: ellipsoid((.03,-.025,-.008),(.009,.012,.016),'gloveleather',12,6)
        join_node(root,'finger',(-.025,-.025,0) if support else (.025,-.025,0))
        # Solid overlapping sleeve/cuff: the animation node boundary is inside the cuff.
        folded_sleeve(wrist,elbow)
        axis=Vector(elbow)-Vector(wrist)
        tube(Vector(wrist).lerp(Vector(elbow),.04),.027,.028,'gloveleather',.022,axis=axis,sides=20)
        p=Vector(wrist).lerp(Vector(elbow),.06)
        box((p.x+.024,p.y,p.z),(.006,.021,.026),'charcoal',.002)
        join_node(root,'forearm')
    return roots

def folded_sleeve(wrist,elbow):
    a,b=xyz(wrist),xyz(elbow); axis=(b-a).normalized()
    u=axis.cross(Vector((0,0,1))).normalized(); v=axis.cross(u)
    verts=[]; faces=[]; rings=25; sides=20
    for k in range(rings):
        t=k/(rings-1)
        for j in range(sides):
            angle=j*math.tau/sides
            fold=.0024*math.sin(t*math.tau*6+.7*math.sin(angle*2))*math.sin(math.pi*t)
            radius=.024+.011*t+fold
            verts.append(a.lerp(b,t)+(u*math.cos(angle)+v*math.sin(angle))*radius)
    faces=[tuple(reversed(range(sides))),tuple(range(len(verts)-sides,len(verts)))]
    for k in range(rings-1):
        for j in range(sides):
            p=k*sides+j; q=k*sides+(j+1)%sides
            faces.append((p,q,q+sides,p+sides))
    mesh=bpy.data.meshes.new('Solid folded sleeve'); mesh.from_pydata(verts,[],faces); mesh.update()
    o=bpy.data.objects.new('Sleeve',mesh); bpy.context.collection.objects.link(o); finish(o,'sleeve',smooth=True)
    select([o]); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.normals_make_consistent(inside=False); bpy.ops.object.mode_set(mode='OBJECT')
    for face in o.data.polygons[:2]: face.use_smooth=False


def panel(p,s,mat='armor'):
    box(p,s,mat)
    x,y,z=p; w,h,d=s
    for dx in [-w*.34,w*.34]:
        bolt((x+dx,y+h*.28,z+d*.51),min(w,h)*.045,(0,0,1))


def enemies():
    roots=[]
    for name in ENEMIES:
        root=empty(name); roots.append(root)
        if name in ENEMIES[:4]:
            paint='ochre' if name=='kalkanli' else 'rust' if name=='kosucu' else 'armor'
            box((0,.13,-.02),(.56,.58,.3),'dark')
            panel((0,.24,.16),(.61,.33,.08),paint)
            panel((0,-.04,.15),(.42,.15,.09),paint)
            tube((0,.48,.0),.095,.12,'edge',axis=(0,1,0))
            # Ortadaki göz yuvası açık: oyun gözü (0,.67,.25).
            box((0,.79,.02),(.42,.08,.4),paint)
            box((0,.55,.02),(.36,.08,.36),paint)
            for x in [-.18,.18]: box((x,.67,.02),(.07,.22,.4),paint)
            box((0,.67,-.13),(.3,.18,.08),'dark')
            panel((-.45,.08,0),(.2,.56,.22),paint)
            for x in [-.23,.23]:
                rod((x,.4,-.18),(x,-.11,-.18),.028,'edge')
            box((0,.18,-.24),(.38,.4,.16),'dark')
            for j in range(7): box((0,.32-j*.045,-.327),(.31,.014,.014),'edge',.002)
            for x in [-.28,.28]: box((x,.29,.207),(.026,.14,.009),'glow',.002)
            if name=='kalkanli':
                panel((0,.06,.34),(.9,.92,.12),'ochre')
                for x in [-.4,.4]: box((x,.06,.412),(.035,.8,.025),'edge')
            if name=='devrobot':
                for x in [-.37,.37]:
                    panel((x,.39,0),(.3,.22,.42),'ochre')
                    for j in range(3): tube((x,.41,-.16+j*.15),.04,.12,'dark',.025,axis=(0,1,0))
            join_node(root,'body')
            for node,x in [('legL',-.2),('legR',.2)]:
                tube((x,-.25,0),.105,.24,'edge',.035,axis=(1,0,0))
                panel((x,-.48,.015),(.23,.35,.25),paint)
                tube((x,-.62,.06),.08,.25,'edge',.027,axis=(1,0,0))
                panel((x,-.75,0),(.22,.22,.24),paint)
                box((x,-.86,.09),(.28,.12,.43),'dark')
                box((x,-.81,.2),(.26,.035,.18),paint)
                for dx in [-.08,.08]: rod((x+dx,-.37,-.13),(x+dx,-.81,-.13),.014)
                join_node(root,node,PIVOTS[node])
            tube((.45,.34,.03),.115,.2,'edge',.035,axis=(1,0,0))
            panel((.47,.1,.15),(.21,.5,.24),paint)
            tube((.47,-.02,.36),.1,.56,'dark',.054)
            tube((.47,-.02,.7),.085,.12,'edge',.05)
            panel((.47,.09,.41),(.22,.09,.39),paint)
            rod((.56,.25,.04),(.56,-.02,.28),.018)
            join_node(root,'arm',PIVOTS['arm'])
        elif name=='anagemi':
            panel((0,0,0),(1.5,.35,2.5))
            box((0,-.18,.2),(3.5,.18,.7),'dark')
            for x in [-1.4,1.4]:
                panel((x,0,-.4),(.45,.55,1.3),'armor')
                tube((x,0,-1.1),.2,.15,'edge',.16,sides=16)
                tube((x,0,-1.16),.15,.02,'glow',.12,sides=16)
                for j in range(6): box((x,.285,-.9+j*.18),(.34,.018,.04),'dark')
            # Hangar duvarları; ön yüz ve gözün alt merkezi açık kalır.
            for x in [-.57,.57]: panel((x,-.19,.78),(.12,.32,.9),'ochre')
            box((0,-.32,.75),(1.2,.05,1.0),'dark')
            box((0,-.13,.35),(1.0,.16,.08),'dark')
            for x in [-.48,.48]: box((x,-.26,.8),(.025,.015,.7),'glow')
            for j in range(7): panel((0,.19,-.95+j*.32),(1.32,.025,.27))
            join_node(root,'body')
        elif name.startswith('yilan'):
            head=name=='yilanhead'
            tube((0,0,0),.43,.85,'dark',.29,sides=12)
            for a in range(6):
                theta=a*math.tau/6
                x,y=.4*math.sin(theta),.4*math.cos(theta)
                box((x,y,0),(.28,.18,.7),'armor')
            for x in [-.5,.5]:
                panel((x,0,.05),(.2,.14,.65),'ochre')
                rod((x,-.04,-.4),(x,-.04,.4),.025)
            tube((0,0,-.46),.32,.12,'edge',.25,sides=16)
            tube((0,0,.46),.32,.12,'edge',.25,sides=16)
            if head:
                panel((0,.28,.3),(.66,.16,.65),'armor')
                for x in [-.27,.27]: box((x,.12,.56),(.15,.07,.03),'glow')
                for x in [-.2,.2]: tube((x,-.16,.55),.07,.3,'edge',.035)
            join_node(root,'body')
        elif name=='orumcekbody':
            ellipsoid((0,0,0),(2.5,.65,2.1),'dark',16,8)
            panel((0,.2,0),(1.9,.4,1.6),'armor')
            for x in [-1.25,1.25]:
                panel((x,0,0),(.5,.35,1.5),'ochre')
                for z in [-.6,0,.6]: tube((x,0,z),.19,.35,'edge',.09,axis=(1,0,0))
            for x in [-.48,.48]: tube((x,.1,1),.17,.65,'dark',.09)
            box((0,.22,.82),(.6,.12,.025),'glow')
            for j in range(6): box((0,.415,-.6+j*.2),(1.25,.025,.05),'dark')
            join_node(root,'body')
        elif name.startswith('orumcekleg'):
            sign=1 if name.endswith('upper') else -1
            tube((0,0,0),.17,.38,'edge',.075,axis=(1,0,0))
            panel((0,sign*.75,0),(.28,1.35,.25),'armor')
            for x in [-.18,.18]: rod((x,sign*.12,0),(x,sign*1.4,0),.035)
            tube((0,sign*1.5,0),.14,.32,'edge',.065,axis=(1,0,0))
            join_node(root,'body')
        else:
            i=int(name[-1]); count=6 if i==2 else 4
            root['rotorCenters']=[[math.sin((j+.5)*math.tau/count)*.48,.12,math.cos((j+.5)*math.tau/count)*.48] for j in range(count)]
            panel((0,0,-.035),(.3 if i==1 else .38,.18,.43),'armor')
            # Kamera gözü (0,-.02,.29) için ön yuva.
            for x in [-.14,.14]: box((x,-.02,.22),(.07,.1,.1),'dark')
            for j in range(count):
                a=(j+.5)*math.tau/count; x,z=math.sin(a)*.48,math.cos(a)*.48
                rod((0,0,0),(x,0,z),.035,'armor')
                tube((x,.04,z),.075,.12,'dark',.025,axis=(0,1,0))
                tube((x,.085,z),.077,.02,'edge',.055,axis=(0,1,0))
                box((x*.6,.035,z*.6),(.025,.015,.025),'glow')
            if i==2:
                for x in [-.24,.24]: panel((x,.04,0),(.18,.16,.5),'ochre')
            join_node(root,'body')
    return roots


def triangles(o):
    return sum(len(p.vertices)-2 for p in o.data.polygons)


def device():
    scene=bpy.context.scene
    scene.render.engine='CYCLES'
    scene.cycles.samples=4 if ARGS.quality=='preview' else 12
    prefs=bpy.context.preferences.addons['cycles'].preferences
    for backend in ['OPTIX','CUDA']:
        try:
            prefs.compute_device_type=backend; prefs.get_devices()
            gpu=[d for d in prefs.devices if d.type==backend]
            if gpu:
                for d in prefs.devices: d.use=d in gpu
                scene.cycles.device='GPU'; print('BAKE DEVICE',backend,flush=True); return
        except Exception as exc:
            print('GPU unavailable',backend,str(exc),flush=True)
    scene.cycles.device='CPU'; print('BAKE DEVICE CPU',flush=True)


def bake_atlas(category, meshes, resolution):
    if category in ['guns','hands']:
        for o in meshes:
            select([o]); mod=o.modifiers.new('Stable bake triangles','TRIANGULATE'); mod.keep_custom_normals=True
            bpy.ops.object.modifier_apply(modifier=mod.name)
    # Tek bir kopyada UV açılır; döngü sırası korunarak özgün düğümlere geri yazılır.
    copies=[]; positions=[]
    parents=list(dict.fromkeys(o.parent for o in meshes))
    spans={}
    if category=='guns':
        for root in parents:
            points=[o.matrix_world@Vector(p) for o in meshes if o.parent==root for p in o.bound_box]
            spans[root]=max(max(p[k] for p in points)-min(p[k] for p in points) for k in range(3))
    for o in meshes:
        c=o.copy(); c.data=o.data.copy(); c.parent=None; c.matrix_world=o.matrix_world.copy()
        # Farklı varlıklar aynı kökende durur; bake ışınlarının diğerine çarpmasını önle.
        offset=Vector((parents.index(o.parent)*10,0,0))
        positions.extend(o.matrix_world@v.co+offset for v in o.data.vertices)
        if category=='guns': c.scale*=.75/spans[o.parent]
        c.location+=offset
        bpy.context.collection.objects.link(c); copies.append(c)
    select(copies); bpy.ops.object.join(); low=bpy.context.object; low.name='atlas_low'
    select([low]); bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66),island_margin=.006,area_weight=.3,correct_aspect=True)
    bpy.ops.object.mode_set(mode='OBJECT')
    uv=low.data.uv_layers.active.data; offset=0
    for o in meshes:
        while o.data.uv_layers: o.data.uv_layers.remove(o.data.uv_layers[0])
        layer=o.data.uv_layers.new(name='UVMap'); layer.active_render=True
        for j,v in enumerate(layer.data): v.uv=uv[offset+j].uv
        offset+=len(layer.data)
    assert offset==len(uv)
    # Equal atlas space per weapon; restore physical size before material/normal baking.
    assert len(positions)==len(low.data.vertices)
    for vertex,p in zip(low.data.vertices,positions): vertex.co=p
    low.data.update()
    high=low.copy(); high.data=low.data.copy(); bpy.context.collection.objects.link(high)
    high.name='atlas_high'
    select([high])
    bevel=high.modifiers.new('Yüksek çözünürlük pahları','BEVEL')
    bevel.width={'guns':.0008,'hands':.001,'enemies':.006}[category]
    bevel.segments=3
    bpy.ops.object.modifier_apply(modifier=bevel.name)
    # Normal bake yüksek modelin pürüzünü ve ilave pahlarını aktarır.
    for p in high.data.polygons: p.use_smooth=True
    weighted=high.modifiers.new('Düz yüzey normalleri','WEIGHTED_NORMAL')
    weighted.keep_sharp=True; weighted.weight=50
    bpy.ops.object.modifier_apply(modifier=weighted.name)
    for o in meshes: o.hide_render=True
    scene=bpy.context.scene; device()
    scene.render.bake.use_selected_to_active=True
    scene.render.bake.cage_extrusion={'guns':.003,'hands':.004,'enemies':.025}[category]
    scene.render.bake.max_ray_distance=scene.render.bake.cage_extrusion*2
    scene.render.bake.margin=8
    originals=list(low.data.materials)
    images={}
    for channel in ['base','normal','orm']+(['emissive'] if category=='enemies' else []):
        im=bpy.data.images.new(category+'_'+channel,resolution,resolution,alpha=False)
        im.colorspace_settings.name='sRGB' if channel in ['base','emissive'] else 'Non-Color'
        images[channel]=im
        for m in originals:
            n=m.node_tree.nodes
            target=n.new('ShaderNodeTexImage'); target.image=im; n.active=target
        # Emission geçişleri ORM kanallarını aydınlatmadan bağımsız paketler.
        saved=[]
        if channel in ['orm','emissive']:
            for m in set(high.data.materials):
                n,l=m.node_tree.nodes,m.node_tree.links
                out=n.get('Material Output'); old=out.inputs['Surface'].links[0].from_socket
                emit=n.new('ShaderNodeEmission')
                saved.append((m,old,emit))
                if channel=='orm':
                    ao=n.new('ShaderNodeAmbientOcclusion'); ao.samples=8
                    ao.inputs['Distance'].default_value=.035 if category!='enemies' else .25
                    combine=n.new('ShaderNodeCombineColor'); combine.mode='RGB'
                    l.new(ao.outputs['AO'],combine.inputs[0])
                    rough=m.node_tree.nodes.get('Principled BSDF').inputs['Roughness']
                    if rough.is_linked: l.new(rough.links[0].from_socket,combine.inputs[1])
                    else: combine.inputs[1].default_value=m['rough']
                    combine.inputs[2].default_value=m['metal']
                    l.new(combine.outputs[0],emit.inputs[0])
                else:
                    p=n.get('Principled BSDF')
                    emit.inputs[0].default_value=p.inputs['Emission Color'].default_value if m['glow'] else (0,0,0,1)
                l.new(emit.outputs[0],out.inputs['Surface'])
        for m in originals:
            for node in m.node_tree.nodes:
                if node.type=='TEX_IMAGE' and node.image==im: m.node_tree.nodes.active=node
        direct_normal=category in ['guns','hands'] and channel=='normal'
        scene.render.bake.use_selected_to_active=not direct_normal
        select([low] if direct_normal else [low,high]); bpy.context.view_layer.objects.active=low
        print('BAKE',category,channel,flush=True)
        try:
            bpy.ops.object.bake(type={'base':'DIFFUSE','normal':'NORMAL','orm':'EMIT','emissive':'EMIT'}[channel],
                                pass_filter={'COLOR'} if channel=='base' else {'COLOR','DIRECT','INDIRECT'})
        except RuntimeError:
            if scene.cycles.device=='CPU': raise
            scene.cycles.device='CPU'; bpy.ops.object.bake(type={'base':'DIFFUSE','normal':'NORMAL','orm':'EMIT','emissive':'EMIT'}[channel],pass_filter={'COLOR'})
        for m,old,emit in saved: m.node_tree.links.new(old,m.node_tree.nodes.get('Material Output').inputs['Surface'])
        im.filepath_raw=str(TEMP/(category+'_'+channel+'.jpg')); im.file_format='JPEG'
        scene.render.image_settings.quality=85; im.save()
    atlas=bpy.data.materials.new(category+'_atlas'); atlas.use_nodes=True
    n,l=atlas.node_tree.nodes,atlas.node_tree.links; p=n.get('Principled BSDF')
    for channel,im in images.items():
        tex=n.new('ShaderNodeTexImage'); tex.image=im
        if channel=='base': l.new(tex.outputs[0],p.inputs['Base Color'])
        elif channel=='normal':
            normal=n.new('ShaderNodeNormalMap'); l.new(tex.outputs[0],normal.inputs[1]); l.new(normal.outputs[0],p.inputs['Normal'])
        elif channel=='orm':
            sep=n.new('ShaderNodeSeparateColor'); l.new(tex.outputs[0],sep.inputs[0])
            l.new(sep.outputs[1],p.inputs['Roughness']); l.new(sep.outputs[2],p.inputs['Metallic'])
            group=bpy.data.node_groups.get('glTF Material Output') or bpy.data.node_groups.new('glTF Material Output','ShaderNodeTree')
            if not group.interface.items_tree: group.interface.new_socket(name='Occlusion',in_out='INPUT',socket_type='NodeSocketFloat')
            gn=n.new('ShaderNodeGroup'); gn.node_tree=group; l.new(sep.outputs[0],gn.inputs['Occlusion'])
        else:
            l.new(tex.outputs[0],p.inputs['Emission Color']); p.inputs['Emission Strength'].default_value=1
    for o in meshes:
        o.data.materials.clear(); o.data.materials.append(atlas)
        for face in o.data.polygons: face.material_index=0
        o.hide_render=False
    bpy.data.objects.remove(low,do_unlink=True); bpy.data.objects.remove(high,do_unlink=True)


def glb_read(path):
    data=path.read_bytes(); assert data[:4]==b'glTF'
    jlen,jtype=struct.unpack_from('<II',data,12); assert jtype==0x4e4f534a
    return json.loads(data[20:20+jlen]),data[20+jlen:]


def glb_write(path,doc,tail):
    raw=json.dumps(doc,separators=(',',':'),ensure_ascii=False).encode('utf8')
    raw+=b' '*((-len(raw))%4)
    path.write_bytes(struct.pack('<III',0x46546c67,2,20+len(raw)+len(tail))+struct.pack('<II',len(raw),0x4e4f534a)+raw+tail)


def export(category, roots):
    objects=roots+[c for r in roots for c in r.children]
    # glTF tangent üretimi n-gon kabul etmez; UV ve köşe normalleri korunur.
    for o in objects:
        if o.type!='MESH': continue
        select([o]); mod=o.modifiers.new('Dışa aktarma üçgenleri','TRIANGULATE')
        mod.keep_custom_normals=True
        bpy.ops.object.modifier_apply(modifier=mod.name)
    select(objects)
    path=OUT/(category+'.glb')
    bpy.ops.export_scene.gltf(filepath=str(path),export_format='GLB',use_selection=True,
        export_yup=True,export_apply=True,export_animations=False,export_cameras=False,
        export_lights=False,export_extras=True,export_tangents=True,export_image_format='WEBP',
        export_image_quality=85,export_jpeg_quality=85,export_draco_mesh_compression_enable=False)
    doc,tail=glb_read(path)
    for node in doc['nodes']: node['name']=node.get('name','').split('/')[-1]
    glb_write(path,doc,tail)
    print('EXPORTED',path.stat().st_size,category,flush=True)


def game_budget(roots, limit):
    for root in roots:
        meshes=[o for o in root.children if o.type=='MESH' and not o.name.endswith('/lens')]
        count=sum(triangles(o) for o in root.children if o.type=='MESH')
        if count>limit:
            ratio=(limit-100)/count
            for o in meshes:
                select([o]); mod=o.modifiers.new('Silhouette preserving reduction','DECIMATE')
                mod.ratio=ratio; mod.use_collapse_triangulate=True
                bpy.ops.object.modifier_apply(modifier=mod.name)
        assert sum(triangles(o) for o in root.children if o.type=='MESH')<=limit,root.name
        if root.name.startswith('gun'):
            # Lock the muzzle plane after reduction.
            vertices=[v for o in meshes for v in o.data.vertices]
            tip=max(v.co.y for v in vertices)
            for v in vertices:
                if abs(v.co.y-tip)<1e-5: v.co.y=-MUZZLES[int(root.name[3:])]
            for o in meshes: o.data.update()


def preview(category,roots,round_no):
    scene=bpy.context.scene; device(); scene.cycles.samples=8 if ARGS.quality=='preview' else 16
    scene.cycles.use_denoising=True
    scene.render.resolution_x=1600; scene.render.resolution_y=1000; scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'; scene.world.color=(.12,.12,.12)
    scene.view_settings.view_transform='AgX'
    bpy.ops.object.camera_add(); cam=bpy.context.object; scene.camera=cam
    lights=[]
    for direction,power in [((2,1,2),200),((-2,0,1),140),((0,-2,1.5),260)]:
        bpy.ops.object.light_add(type='AREA'); light=bpy.context.object
        light['direction']=direction; light['power']=power; lights.append(light)
    hand_roots=[]
    if category=='guns':
        # Assembly previews use the same meshes and transforms as the exported hand nodes.
        hand_roots=hands(round_no); game_budget(hand_roots,4900)
        for root in hand_roots:
            for c in root.children: c.hide_render=True
    all_roots=roots+hand_roots
    folder=TEMP/'v2'/('round'+str(round_no))/category; folder.mkdir(parents=True,exist_ok=True)
    for root in roots:
        for r in all_roots:
            for c in r.children: c.hide_render=r!=root
        bpy.context.view_layer.update()
        pts=[o.matrix_world@Vector(v) for o in root.children if o.type=='MESH' for v in o.bound_box]
        lo=Vector(tuple(min(p[k] for p in pts) for k in range(3)))
        hi=Vector(tuple(max(p[k] for p in pts) for k in range(3)))
        center=(lo+hi)/2; span=max(hi-lo)
        for light in lights:
            light.location=center+Vector(light['direction']).normalized()*max(span*2,1)
            light.data.energy=light['power']*max(span,.35)**2
            light.data.size=max(span*.9,.35)
            light.rotation_euler=(center-light.location).to_track_quat('-Z','Y').to_euler()
        views=[('side',(1,0,.035)),('quarter',(1,.8,.5)),('firstperson',(.12,-1,.22))]
        if category=='guns' and root.name in ['gun0','gun1','gun2']:
            views += [('gripfit',(1,.7,.45))]
        if category=='guns' and root.name=='gun1': views += [('supportfit',(1,.7,.45))]
        if category=='guns' and root.name=='gun5': views += [('chambersFront',(0,1,0)),('chambersBack',(0,-1,0))]
        for view,direction in views:
            for r in hand_roots:
                for c in r.children: c.hide_render=True
            cam.data.type='ORTHO'; cam.data.ortho_scale=span*1.13
            cam.location=center+Vector(direction).normalized()*max(span*2,1)
            cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler()
            local=[cam.rotation_euler.to_quaternion().inverted()@(p-center) for p in pts]
            width=max(p.x for p in local)-min(p.x for p in local)
            height=max(p.y for p in local)-min(p.y for p in local)
            cam.data.ortho_scale=max(width,height*1.6)*1.1
            if category=='guns' and view in ['firstperson','gripfit','supportfit']:
                for r in hand_roots:
                    support=r.name=='gloveSupport'
                    r.location=xyz((-.025,-.018,-.34 if root.name!='gun3' else -.225)) if support else Vector((0,0,0))
                    for c in r.children: c.hide_render=support and root.name=='gun0'
                if view=='firstperson':
                    cam.data.type='PERSP'; cam.data.lens=28
                    cam.location=xyz((-.22,.22,.4))
                    cam.rotation_euler=xyz((0,0,-1)).to_track_quat('-Z','Y').to_euler()
                    scene.render.resolution_x=3200; scene.render.resolution_y=2000
                else:
                    center_fit=xyz((0,-.04,-.34 if view=='supportfit' else -.02)); cam.data.ortho_scale=.35
                    cam.location=center_fit+Vector(direction).normalized()
                    cam.rotation_euler=(center_fit-cam.location).to_track_quat('-Z','Y').to_euler()
            if view.startswith('chambers'):
                for c in root.children: c.hide_render=c.name.split('/')[-1].split('.')[0]!='magazine'
                focus=xyz((0,-.052,-.163)); cam.data.ortho_scale=.29
                cam.location=focus+Vector(direction)
                cam.rotation_euler=(focus-cam.location).to_track_quat('-Z','Y').to_euler()
            bpy.context.view_layer.update()
            if category=='guns' and view in ['side','quarter','firstperson']:
                projected=[world_to_camera_view(scene,cam,p) for p in pts]
                extent=[max(0,min(1,max(p[k] for p in projected)))-max(0,min(1,min(p[k] for p in projected))) for k in [0,1]]
                pixels=max(extent[0]*scene.render.resolution_x,extent[1]*scene.render.resolution_y)
                if pixels<820:
                    ratio=820/max(1,pixels)
                    scene.render.resolution_x=math.ceil(scene.render.resolution_x*ratio)
                    scene.render.resolution_y=math.ceil(scene.render.resolution_y*ratio)
                pixels=max(extent[0]*scene.render.resolution_x,extent[1]*scene.render.resolution_y)
                assert pixels>=800,(root.name,view,pixels)
                print('FRAMING',root.name,view,round(pixels),flush=True)
            path=folder/(root.name+'_'+view+'.png'); scene.render.filepath=str(path)
            bpy.ops.render.render(write_still=True)
            scene.render.resolution_x=1600; scene.render.resolution_y=1000
        print('PREVIEW',root.name,flush=True)
    for root in roots:
        for c in root.children: c.hide_render=False
    for r in hand_roots:
        for c in list(r.children): bpy.data.objects.remove(c,do_unlink=True)
        bpy.data.objects.remove(r,do_unlink=True)
    for o in [cam]+lights: bpy.data.objects.remove(o,do_unlink=True)

def verify():
    """Gerçek GLB accessor verisi ve yeniden içe aktarılan mesh birlikte denetlenir."""
    total=0; report={}
    expected={'guns':['gun'+str(i) for i in range(6)],'hands':['gloveGrip','gloveSupport'],'enemies':ENEMIES}
    for category,names in expected.items():
        path=OUT/(category+'.glb'); assert path.is_file(),path
        total+=path.stat().st_size; doc,_=glb_read(path)
        assert not doc.get('animations') and not doc.get('cameras')
        assert not any(x in doc.get('extensionsUsed',[]) for x in ['KHR_draco_mesh_compression','EXT_meshopt_compression'])
        roots={n['name']:n for n in doc['nodes'] if n['name'] in names}
        assert set(roots)==set(names),(category,roots.keys())
        for mesh in doc['meshes']:
            for prim in mesh['primitives']:
                assert {'POSITION','NORMAL','TEXCOORD_0'}<=prim['attributes'].keys()
                if 'normalTexture' in doc['materials'][prim['material']]: assert 'TANGENT' in prim['attributes']
        textured=[m for m in doc['materials'] if 'baseColorTexture' in m.get('pbrMetallicRoughness',{})]
        assert len(textured)==1,(category,'one atlas material',len(textured))
        m=textured[0]; p=m['pbrMetallicRoughness']
        assert 'normalTexture' in m and 'metallicRoughnessTexture' in p and 'occlusionTexture' in m
        assert m['occlusionTexture']['index']==p['metallicRoughnessTexture']['index']
        if category=='enemies': assert 'emissiveTexture' in m
        bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
        bpy.ops.import_scene.gltf(filepath=str(path))
        bpy.context.view_layer.update()
        images={n.image for m in bpy.data.materials if m.use_nodes for n in m.node_tree.nodes if n.type=='TEX_IMAGE' and n.image and n.image.name.startswith(category+'_')}
        size=1024 if category=='hands' else 2048
        assert images and all(tuple(im.size)==(size,size) for im in images),(category,'atlas dimensions')
        counts={}
        for name in names:
            root=bpy.data.objects.get(name); assert root is not None,name
            meshes=[o for o in root.children_recursive if o.type=='MESH']
            count=sum(triangles(o) for o in meshes); counts[name]=count
            limit=7000 if category=='guns' else 5000 if category=='hands' else 2500 if name.startswith('drone') else 1500 if name=='yilansegment' else 4000 if name in ENEMIES[:3] else 8000
            assert 0<count<=limit,(name,count,limit)
            if name in ENEMIES[:3]: assert count>=2500,(name,'small robot minimum',count)
            for o in meshes:
                assert o.data.uv_layers.active is not None and len(o.data.corner_normals)>0
                assert all(math.isfinite(c) for v in o.data.vertices for c in v.co)
                assert all(-.0001<=x<=1.0001 for u in o.data.uv_layers.active.data for x in u.uv)
            pts=[o.matrix_world@v.co for o in meshes for v in o.data.vertices]
            game=[Vector((p.x,p.z,-p.y)) for p in pts]
            dims=[max(p[k] for p in game)-min(p[k] for p in game) for k in range(3)]
            child={o.name.split('.')[0]:o for o in root.children}
            if category=='guns':
                assert {'body','action','magazine'}<=child.keys(),(name,child.keys())
                assert all(child[k].location.length<1e-5 for k in ['body','action','magazine'])
                i=int(name[-1]); assert abs(min(p.z for p in game)-MUZZLES[i])<=.01,(name,min(p.z for p in game))
                if i==0: assert abs(max(p.y for p in game)-.042)<1e-5,(name,'iron sight height')
                assert .02<dims[0]<.2 and .08<dims[1]<.4 and .19<dims[2]<1.4,(name,dims)
                if i in [1,3,4]:
                    assert 'lens' in child
                    o=child['lens']; g=[o.matrix_world@v.co for v in o.data.vertices]
                    assert abs(sum(p.z for p in g)/len(g)-(.08 if i==4 else .09))<.001
                    uv=o.data.uv_layers.active.data
                    for k in range(2): assert min(u.uv[k] for u in uv)<.001 and max(u.uv[k] for u in uv)>.999
            elif category=='hands':
                assert {'palm','finger','forearm'}<=child.keys()
                pivot=(-.025,-.025,0) if name=='gloveSupport' else (.025,-.025,0)
                assert (child['finger'].location-xyz(pivot)).length<1e-5,(name,'finger pivot')
                assert .04<dims[0]<.14 and .1<dims[1]<.35 and .15<dims[2]<.5,(name,dims)
            elif name in ENEMIES[:4]:
                assert {'body','legL','legR','arm'}<=child.keys()
                for part,pivot in PIVOTS.items(): assert (child[part].location-xyz(pivot)).length<1e-4
                assert 1.65<dims[1]<1.9 and .7<dims[0]<1.3,(name,dims)
            elif name.startswith('drone'):
                count=6 if name=='drone2' else 4
                centers=[(math.sin((j+.5)*math.tau/count)*.48,math.cos((j+.5)*math.tau/count)*.48) for j in range(count)]
                for k in [0,2]:
                    expected=2*(max(abs(c[k//2]) for c in centers)+.077)
                    assert abs(dims[k]-expected)<.012,(name,dims,expected)
                for x,z in centers:
                    rim=[p for p in game if abs(p.y-.1)<.001 and abs(math.hypot(p.x-x,p.z-z)-.075)<.002]
                    assert len(rim)>=8,(name,'motor position',x,z)
            elif name=='yilansegment': assert 1.1<dims[0]<1.35 and .9<dims[2]<1.2
            elif name.startswith('orumcekleg'): assert 1.6<dims[1]<1.85
            elif name=='orumcekbody': assert 2.9<dims[0]<3.2
            elif name=='anagemi': assert 3.4<dims[0]<3.7 and 2.4<dims[2]<2.8
            elif name=='yilanhead': assert 1.1<dims[0]<1.35
        report[category]={'bytes':path.stat().st_size,'triangles':counts}
    assert total<=9_000_000,('total bytes',total)
    print('VERIFY PASS',json.dumps(report), 'TOTAL',total,flush=True)
    (TEMP/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf8')


def main():
    TEMP.mkdir(parents=True,exist_ok=True); OUT.mkdir(exist_ok=True)
    (TEMP/'optix-cache').mkdir(exist_ok=True)
    if ARGS.verify: verify(); return
    for category,builder,res in [('guns',guns,2048),('hands',hands,1024),('enemies',enemies,2048)]:
        if ARGS.only and category!=ARGS.only: continue
        bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
        MATS.clear(); palette()
        roots=builder() if category=='enemies' else builder(ARGS.round)
        if category in ['guns','hands']: game_budget(roots,6900 if category=='guns' else 4900)
        bpy.context.view_layer.update()
        meshes=[c for root in roots for c in root.children if c.type=='MESH' and not c.name.endswith('/lens')]
        print('TRIANGLES',category,{r.name:sum(triangles(c) for c in r.children if c.type=='MESH') for r in roots},flush=True)
        if not ARGS.preview_only:
            bake_atlas(category,meshes,res)
            export(category,roots)
        preview(category,roots,ARGS.round)


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--only',choices=['guns','hands','enemies'])
parser.add_argument('--quality',choices=['preview','final'],default='final')
parser.add_argument('--verify',action='store_true')
parser.add_argument('--round',type=int,choices=[0,1,2],default=2)
parser.add_argument('--preview-only',action='store_true')
ARGS=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
if __name__=='__main__': main()
