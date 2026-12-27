"""Özgün VR varlıkları; Blender 5.3, harici paket gerektirmez.

Çalıştırma: blender --background --factory-startup --python blender/build_models.py --
  --quality final [--only guns|hands|enemies] [--verify]
--verify tek başına mevcut üç dosyayı yeniden içe aktarır; üretim yapmaz.
--round 0|1|2 önizleme iyileştirmelerini yeniden üretir (varsayılan 2).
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
from mathutils import Vector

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


def fuse_glove(budget=1800):
    # Parmak ve avuç kesişimleri tek sürekli deri yüzeyine dönüştürülür.
    global PARTS
    select(PARTS); bpy.ops.object.join(); o=bpy.context.object
    bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
    remesh=o.modifiers.new('Kesintisiz eldiven','REMESH')
    remesh.mode='VOXEL'; remesh.voxel_size=.0017; remesh.use_smooth_shade=True
    bpy.ops.object.modifier_apply(modifier=remesh.name)
    smooth=o.modifiers.new('Deri yumuşatma','SMOOTH'); smooth.factor=.8; smooth.iterations=3
    bpy.ops.object.modifier_apply(modifier=smooth.name)
    dec=o.modifiers.new('Oyun topolojisi','DECIMATE'); dec.ratio=min(1,budget/max(1,triangles(o)))
    bpy.ops.object.modifier_apply(modifier=dec.name)
    o.data.materials.clear(); o.data.materials.append(MATS['cloth'])
    PARTS=[o]


def stock(fold=False):
    if fold:
        for y in [.012, -.037]:
            box((0,y,.155), (.016,.013,.25))
        tube((0,-.01,.035), .024,.028,'edge')
    else:
        tube((0,0,.13),.014,.22)
        box((0,-.02,.20),(.045,.075,.16),'polymer')
        box((0,.025,.18),(.046,.025,.13),'polymer')
    box((0,-.025,.28),(.051,.12,.022),'rubber')
    for y in [-.065,-.04,-.015,.01]:
        box((0,y,.292),(.04,.005,.003),'polymer',0)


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


def guns(round_no):
    roots=[]
    for i in range(6):
        root=empty('gun'+str(i)); roots.append(root)
        grip='wood' if i==2 else 'polymer'
        box((0,-.035,.008),(.032,.09,.046),grip,rx=-.22)
        # Açık tetik korkuluğu ve çerçeveye bağlı tetik.
        box((0,-.065,-.05),(.012,.008,.064))
        box((0,-.043,-.081),(.012,.045,.008),rx=.15)
        box((0,-.04,-.045),(.009,.025,.008),rx=-.2)
        if i==0:
            box((0,-.016,-.067),(.031,.028,.21),'polymer')
            tube((0,0,-.115),.009,.14,bore=.005)
        elif i in [1,3]:
            smg=i==3; front=-.25 if smg else -.46
            box((0,0,-.07),(.046,.065,.22 if smg else .26))
            box((0,-.006,-.2 if smg else -.31),(.047,.054,.1 if smg else .24),'polymer')
            tube((0,0,-.29 if smg else -.51),.01,.1 if smg else .2,bore=.005)
            tube((0,0,-.34 if smg else -.62),.016,.04,bore=.009)
            for x in [-.024,.024]:
                for j in range(3 if smg else 10):
                    box((x,.005,front+j*.025),(.002,.013,.016),'dark',.0005)
            length=.18 if smg else .42; z=-.095 if smg else -.22
            box((0,.044,z),(.023,.012,length))
            for j in range(int(length/.016)):
                box((0,.052,z-length/2+j*.016),(.027,.005,.007),'edge',.0006)
            stock(smg)
            box((0,.064,-.08),(.038,.018,.048))
            for x in [-.02,.02]:
                box((x,.09,-.08),(.006,.045,.014))
            box((0,.112,-.08),(.044,.005,.014))
            if smg: box((0,-.071,-.225),(.027,.09,.033),'polymer')
        elif i==2:
            box((0,-.005,-.08),(.05,.063,.25))
            tube((0,0,-.43),.013,.66,bore=.009)
            box((0,-.035,.16),(.047,.09,.31),'wood',rx=-.1)
            box((0,-.05,.32),(.052,.12,.018),'rubber')
            box((0,.015,-.727),(.005,.008,.007),'edge')
        elif i==4:
            tube((0,0,-.08),.024,.26)
            tube((0,0,-.52),.012,.68,bore=.006)
            tube((0,0,-.87),.023,.06,bore=.012)
            box((0,-.032,-.14),(.055,.047,.42),'polymer'); stock()
            box((0,.039,.18),(.052,.03,.15),'polymer')
            for z in [-.04,-.21]:
                box((0,.046,z),(.03,.055,.022))
                tube((0,.08,z),.023,.022,'edge',.021)
            tube((0,.08,-.135),.021,.29,bore=.018,sides=20)
            for z in [.035,-.295]: tube((0,.08,z),.03,.055,bore=.025,sides=20)
            tube((.024,.08,-.13),.012,.024,axis=(1,0,0))
            for x in [-.031,.031]:
                box((x,-.057,-.37),(.009,.011,.22))
                tube((x,-.057,-.48),.009,.018,'edge',axis=(1,0,0))
        else:
            box((0,0,-.05),(.055,.058,.17)); stock(True)
            tube((0,0,-.32),.037,.22,bore=.028,sides=20)
            tube((0,0,-.418),.04,.024,'edge',.028,sides=20)
            for x in [-.024,.024]: box((x,.085,-.26),(.006,.16,.008))
            for j in range(6): box((0,.025+j*.025,-.26),(.048,.004,.008),'edge')
        if round_no>=1:
            # İkinci geçiş: ejection açıklığı koyu yuva ve ince çerçeveyle okunur.
            if i!=0:
                box((.024,.012,-.075),(.002,.019,.047),'dark',.0005)
                box((.026,.024,-.075),(.004,.004,.052),'edge',.0005)
            for z in [-.015,.025]: bolt((.018,-.014,z))
            box((.019,-.025,-.01),(.005,.006,.024),'edge')
        if round_no>=2:
            for y in [-.06,-.049,-.038,-.027]:
                for x in [-.0165,.0165]: box((x,y,.013),(.002,.003,.028),'rubber',.0005)
            bolt((-.018,-.065,.019))
        join_node(root,'body')
        if i==0:
            box((0,.018,-.07),(.031,.034,.205))
            # Üstteki boşaltma penceresi.
            box((0,.0355,-.068),(.019,.001,.037),'dark',.0003)
            for x in [-.016,.016]:
                for j in range(7): box((x,.02,-.015+j*.006),(.0015,.025,.002),'edge',.0003)
            box((0,.038,-.157),(.004,.008,.005))
            for x in [-.01,.01]: box((x,.038,.016),(.006,.008,.008))
        elif i==2:
            tube((0,-.033,-.34),.028,.18,'wood',.013,sides=16)
            for j in range(11): tube((0,-.033,-.42+j*.016),.029,.004,'polymer',.027)
        elif i==4:
            tube((0,0,-.06),.018,.13,'edge')
            rod((.012,0,-.008),(.061,-.025,-.008),.005)
            ellipsoid((.063,-.026,-.008),(.024,.024,.024),'polymer',10,6)
        else:
            box((.027,.016,-.03),(.008,.009,.037),'edge')
        join_node(root,'action')
        if i==0:
            box((0,-.043,.012),(.024,.08,.031),rx=-.22)
            box((0,-.087,.021),(.037,.009,.046),'polymer')
        elif i==1:
            for j in range(6):
                box((0,-.045-j*.023,-.117-j*j*.0013),(.031,.03,.067),rx=j*.075)
            if round_no>=1:
                for x in [-.016,.016]:
                    for j in range(5): box((x,-.09-j*.016,-.125-j*.004),(.002,.007,.047),'edge',.0005)
        elif i==2:
            tube((0,-.033,-.35),.012,.48)
            tube((0,-.033,-.59),.013,.025,'edge')
        elif i==3:
            box((0,-.105,-.115),(.028,.17,.038))
            for j in range(8): box((0,-.06-j*.017,-.135),(.023,.004,.003),'edge',.0005)
        elif i==4:
            box((0,-.067,-.1),(.035,.065,.065))
        else:
            tube((0,-.045,-.16),.079,.14,sides=24)
            for j in range(6):
                a=j*math.pi/3
                tube((math.sin(a)*.054,-.045+math.cos(a)*.054,-.232),.024,.008,'edge',.019)
        join_node(root,'magazine')
        if i in [1,3]: lens(root,-.072,.09,.034,.036)
        if i==4: lens(root,[.063,-.323],.08,.048,.048)
        root['muzzleZ']=MUZZLES[i]
    return roots


def hands(round_no):
    roots=[]
    for support in [False,True]:
        root=empty('gloveSupport' if support else 'gloveGrip'); roots.append(root)
        # El sırtı ve avuç farklı malzeme; markolatın çevresinde boşluk kalır.
        ellipsoid((.024,-.047,.012),(.031,.078,.053),'cloth')
        ellipsoid((.012,-.048,.02),(.018,.068,.041),'rubber')
        for j in range(1,4):
            y=-.025-j*.017
            for p,s in [((.022,y,-.014),(.022,.015,.03)),
                        ((.01,y,-.032),(.026,.014,.018)),
                        ((-.008,y,-.025),(.018,.013,.023))]:
                ellipsoid(p,s,'cloth',12,6)
            if round_no>=1:
                ellipsoid((.029,y,-.005),(.014,.012,.017),'polymer',10,6)
                tube((.01,y,-.034),.006,.002,'rubber',axis=(1,0,0),sides=8)
        # Hüvelykujj keresztezi a markolat hátsó részét.
        rod((.018,-.018,.033),(-.018,-.028,.023),.011,'cloth',12)
        ellipsoid((-.019,-.039,.014),(.02,.033,.025),'cloth')
        if round_no>=1:
            ellipsoid((.038,-.045,.016),(.009,.045,.037),'polymer')
        if round_no>=2:
            fuse_glove()
            ellipsoid((.038,-.045,.016),(.01,.047,.037),'polymer')
            for j in range(1,4):
                ellipsoid((.029,-.025-j*.017,-.005),(.014,.012,.017),'polymer',10,6)
            # Varrás a kézhát peremén, csomók nélkül.
            for j in range(8):
                y=-.031-j*.005
                rod((.033,y,.03),(.0335,y-.0018,.031),.00065,'stitch',4)
        palm=join_node(root,'palm')
        # A mutatóujj saját csuklóponttal mozog a ravaszhoz.
        for p,s in [((.023,-.025,-.019),(.018,.016,.038)),
                    ((.012,-.025,-.043),(.027,.014,.018)),
                    ((-.004,-.026,-.046),(.019,.013,.019))]:
            ellipsoid(p,s,'cloth',12,6)
        if round_no>=2: fuse_glove(480)
        ellipsoid((.031,-.025,-.008),(.012,.016,.016),'polymer',10,6)
        finger=join_node(root,'finger',(.025,-.025,0))
        if round_no>=2:
            a,b=Vector((.026,-.084,.045)),Vector((.026,-.235,.27))
            tube((a+b)/2,.032,(b-a).length,'cloth',.026,axis=b-a,sides=16)
            for t in [.23,.5,.78]:
                tube(a.lerp(b,t),.033,.006,'cloth',.031,axis=b-a,sides=16)
        else:
            sleeve=ellipsoid((.026,-.14,.12),(.059,.065,.28),'cloth')
            if round_no>=1: sleeve.rotation_euler.x=.65
        box((.025,-.093,.049),(.056,.025,.049),'rubber',.008)
        box((.026,-.093,.075),(.032,.017,.009),'polymer',.003)
        for j in range(5): box((.026,-.105-j*.012,.067+j*.02),(.042,.004,.008),'cloth',.001)
        fore=join_node(root,'forearm')
        if support:
            # Destek elinin yerel şekli sol el; oyun konumlandırması dışarıdadır.
            for o in [palm,finger,fore]:
                world=o.matrix_world.copy()
                target=world.copy(); target.translation.x=-target.translation.x
                for v in o.data.vertices:
                    p=world@v.co; p.x=-p.x
                    v.co=target.inverted()@p
                o.matrix_world=target
                select([o]); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
                bpy.ops.mesh.normals_make_consistent(inside=False); bpy.ops.object.mode_set(mode='OBJECT')
            finger.location.x=-.025
            finger['gamePivot']=[-.025,-.025,0]
    return roots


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
    # Tek bir kopyada UV açılır; döngü sırası korunarak özgün düğümlere geri yazılır.
    copies=[]
    parents=list(dict.fromkeys(o.parent for o in meshes))
    for o in meshes:
        c=o.copy(); c.data=o.data.copy(); c.parent=None; c.matrix_world=o.matrix_world.copy()
        # Farklı varlıklar aynı kökende durur; bake ışınlarının diğerine çarpmasını önle.
        c.location.x+=parents.index(o.parent)*10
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
                    combine.inputs[1].default_value=m['rough']; combine.inputs[2].default_value=m['metal']
                    l.new(combine.outputs[0],emit.inputs[0])
                else:
                    p=n.get('Principled BSDF')
                    emit.inputs[0].default_value=p.inputs['Emission Color'].default_value if m['glow'] else (0,0,0,1)
                l.new(emit.outputs[0],out.inputs['Surface'])
        for m in originals:
            for node in m.node_tree.nodes:
                if node.type=='TEX_IMAGE' and node.image==im: m.node_tree.nodes.active=node
        select([low,high]); bpy.context.view_layer.objects.active=low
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


def preview(category,roots,round_no):
    scene=bpy.context.scene; scene.render.engine='CYCLES'; scene.cycles.samples=12
    scene.cycles.use_denoising=True
    scene.render.resolution_x=512; scene.render.resolution_y=512; scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.world.color=(.22,.22,.22)
    scene.view_settings.view_transform='AgX'
    bpy.ops.object.camera_add(); cam=bpy.context.object; scene.camera=cam
    lights=[]
    for p,power,size in [((3,4,5),700,4),((-3,1,2),500,3),((1,-4,3),900,3)]:
        bpy.ops.object.light_add(type='AREA',location=p); light=bpy.context.object
        light.data.energy=power; light.data.shape='DISK'; light.data.size=size; lights.append(light)
    for root in roots:
        for r in roots:
            for c in r.children: c.hide_render=r!=root
        pts=[o.matrix_world@Vector(v) for o in root.children if o.type=='MESH' for v in o.bound_box]
        lo=Vector(tuple(min(p[k] for p in pts) for k in range(3)))
        hi=Vector(tuple(max(p[k] for p in pts) for k in range(3)))
        center=(lo+hi)/2; span=max(hi-lo)
        for view,direction in [('quarter',(1.2,1.6,.85)),('side',(1,0,.12)),('firstperson',(.12,-1,.22))]:
            if category=='enemies' and view=='quarter': direction=(1.2,-1.6,.85)
            cam.data.type='ORTHO'; cam.data.ortho_scale=span*1.28
            if view=='firstperson': cam.data.type='PERSP'; cam.data.lens=45
            cam.location=center+Vector(direction).normalized()*max(span*2,1)
            cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler()
            if category=='guns' and view=='firstperson':
                y=.08 if root.name=='gun4' else .09 if root.name in ['gun1','gun3'] else .045
                cam.location=xyz((.045,y+.025,.48))
                cam.rotation_euler=(xyz((0,y,-.35))-cam.location).to_track_quat('-Z','Y').to_euler()
            for light in lights:
                direction=light.location.normalized(); light.location=center+direction*max(span*3,1)
                light.data.energy=140*max(span, .3)**2
                light.data.size=max(span*2,.5)
                light.rotation_euler=(center-light.location).to_track_quat('-Z','Y').to_euler()
            path=TEMP/('round'+str(round_no))/category/(root.name+'_'+view+'.png')
            path.parent.mkdir(parents=True,exist_ok=True); scene.render.filepath=str(path)
            bpy.ops.render.render(write_still=True)
        print('PREVIEW',root.name,flush=True)
    for root in roots:
        for c in root.children: c.hide_render=False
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
                assert .02<dims[0]<.2 and .08<dims[1]<.4 and .19<dims[2]<1.4,(name,dims)
                if i in [1,3,4]:
                    assert 'lens' in child
                    o=child['lens']; g=[o.matrix_world@v.co for v in o.data.vertices]
                    assert abs(sum(p.z for p in g)/len(g)-(.08 if i==4 else .09))<.001
                    uv=o.data.uv_layers.active.data
                    for k in range(2): assert min(u.uv[k] for u in uv)<.001 and max(u.uv[k] for u in uv)>.999
            elif category=='hands':
                assert {'palm','finger','forearm'}<=child.keys()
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
