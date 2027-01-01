"""Street props, metres/Y-up; no external dependencies.

blender --background --factory-startup --python blender/build_props.py --
  [--verify | --preview-only] [--round 1|2|3|4] [--clay-only]
Builds all ten props and their shared atlas from scratch.
Previews and intermediate textures live exclusively in the system temp directory.
"""
import argparse
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import zlib

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets' / 'props.glb'
TEMP = Path(tempfile.gettempdir()) / 'wt-props-previews' / 'v3'
MATS, PARTS, SOURCES, DETAILS = {}, [], [], []
TAU = math.tau
SPEC = {'car_sedan': (16000, (2.12, 1.55, 4.12)),
        'car_taxi': (16000, (2.12, 1.62, 4.12)),
        'car_wreck': (16000, (2.12, 1.48, 4.12)),
        'lamp': (900, (.9, 4.7, .56)), 'barrier': (700, (2.5, 1.2, .65)),
        'crate': (1200, (1.6, 2.5, 1.6)), 'bin': (900, (.84, 1.33, .84)),
        'bench': (1100, (2.1, 1.25, .7)), 'hydrant': (900, (.65, .9, .45)),
        'busstop': (1500, (4.4, 3.18, 1.8))}


def xyz(p):
    return Vector((p[0], -p[2], p[1]))


def select(obs):
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs: o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]


def mesh(verts, faces, mat, smooth=False):
    data = bpy.data.meshes.new(mat)
    data.from_pydata([xyz(v) for v in verts], [], faces)
    data.update()
    o = bpy.data.objects.new('piece', data)
    bpy.context.collection.objects.link(o)
    data.materials.append(MATS[mat])
    for f in data.polygons: f.use_smooth = smooth
    PARTS.append(o)
    return o


def finish(o, mat, bevel=0, smooth=False):
    select([o]); bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        m = o.modifiers.new('Rounded edges', 'BEVEL'); m.width = bevel; m.segments = 1
        bpy.ops.object.modifier_apply(modifier=m.name)
    o.data.materials.append(MATS[mat])
    for f in o.data.polygons: f.use_smooth = smooth
    PARTS.append(o)
    return o


def box(p, size, mat, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=xyz(p))
    o = bpy.context.object; o.scale = (size[0], size[2], size[1])
    return finish(o, mat, bevel)


def rod(a, b, radius, mat, sides=8, r2=None):
    delta = xyz(b)-xyz(a)
    bpy.ops.mesh.primitive_cone_add(vertices=sides, radius1=radius,
        radius2=radius if r2 is None else r2, depth=delta.length,
        location=(xyz(a)+xyz(b))/2)
    o = bpy.context.object
    o.rotation_mode='QUATERNION'; o.rotation_quaternion=Vector((0,0,1)).rotation_difference(delta.normalized())
    finish(o, mat, smooth=True)
    for f in o.data.polygons: f.use_smooth = len(f.vertices)==4
    return o


def line(points, radius, mat, sides=6):
    # Tube sweep without overlapping cylinder end caps.
    verts=[]
    for i,p in enumerate(points):
        tangent=(Vector(points[min(i+1,len(points)-1)])-Vector(points[max(0,i-1)])).normalized()
        u=tangent.cross(Vector((0,1,0)))
        if u.length<.01: u=tangent.cross(Vector((1,0,0)))
        u.normalize(); v=tangent.cross(u)
        verts.extend(tuple(Vector(p)+radius*(u*math.cos(j*TAU/sides)+v*math.sin(j*TAU/sides))) for j in range(sides))
    faces=[(i*sides+j,i*sides+(j+1)%sides,(i+1)*sides+(j+1)%sides,(i+1)*sides+j)
           for i in range(len(points)-1) for j in range(sides)]
    return mesh(verts,faces,mat,True)


def material(name, color, rough=.6, metal=0, glow=False, wood=False):
    m=bpy.data.materials.new(name); m.use_nodes=True
    n,l=m.node_tree.nodes,m.node_tree.links; p=n.get('Principled BSDF')
    p.inputs['Roughness'].default_value=rough; p.inputs['Metallic'].default_value=metal
    coord=n.new('ShaderNodeTexCoord'); scale=n.new('ShaderNodeVectorMath'); scale.operation='MULTIPLY'
    scale.inputs[1].default_value=(.3,22,28) if wood else (1,1,1)
    l.new(coord.outputs['Object'],scale.inputs[0])
    noise=n.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value=7 if wood else 35
    noise.inputs['Detail'].default_value=3; l.new(scale.outputs[0],noise.inputs[0])
    ramp=n.new('ShaderNodeValToRGB')
    clean=name in ['paint','yellow','glass','chrome','rubber']
    ramp.color_ramp.elements[0].position=.32; ramp.color_ramp.elements[0].color=(*[max(.04,c*(.86 if clean else .46)) for c in color],1)
    ramp.color_ramp.elements[1].position=.68; ramp.color_ramp.elements[1].color=(*color,1)
    l.new(noise.outputs['Fac'],ramp.inputs[0]); l.new(ramp.outputs[0],p.inputs['Base Color'])
    if name in ['paint','yellow','rust','red','green','concrete','wood','wood2','steel']:
        streak_scale=n.new('ShaderNodeVectorMath'); streak_scale.operation='MULTIPLY'
        streak_scale.inputs[1].default_value=(8,8,.55)
        l.new(coord.outputs['Object'],streak_scale.inputs[0])
        streak=n.new('ShaderNodeTexNoise'); streak.inputs['Scale'].default_value=2.8; streak.inputs['Detail'].default_value=4
        l.new(streak_scale.outputs[0],streak.inputs[0])
        stains=n.new('ShaderNodeValToRGB')
        stains.color_ramp.elements[0].position=.33; stains.color_ramp.elements[0].color=(.22,.20,.16,1)
        stains.color_ramp.elements[1].position=.62; stains.color_ramp.elements[1].color=(1,1,1,1)
        l.new(streak.outputs['Fac'],stains.inputs[0])
        mix=n.new('ShaderNodeMixRGB'); mix.blend_type='MULTIPLY'; mix.inputs[0].default_value=.24 if clean or wood else .58
        l.new(ramp.outputs[0],mix.inputs[1]); l.new(stains.outputs[0],mix.inputs[2])
        height=n.new('ShaderNodeSeparateXYZ'); l.new(coord.outputs['Object'],height.inputs[0])
        dirt=n.new('ShaderNodeMapRange'); dirt.inputs['From Min'].default_value=.12; dirt.inputs['From Max'].default_value=.75
        dirt.inputs['To Min'].default_value=.72 if clean else .46; dirt.inputs['To Max'].default_value=1
        l.new(height.outputs['Z'],dirt.inputs[0])
        bottom=n.new('ShaderNodeMixRGB'); bottom.blend_type='MULTIPLY'; bottom.inputs[0].default_value=1
        l.new(mix.outputs[0],bottom.inputs[1]); l.new(dirt.outputs[0],bottom.inputs[2]); l.new(bottom.outputs[0],p.inputs['Base Color'])
        if name=='rust':
            burnt=n.new('ShaderNodeTexNoise'); burnt.inputs['Scale'].default_value=3; burnt.inputs['Detail'].default_value=3
            l.new(coord.outputs['Object'],burnt.inputs[0])
            burn=n.new('ShaderNodeValToRGB'); burn.color_ramp.elements[0].position=.38
            burn.color_ramp.elements[0].color=(.06,.062,.06,1); burn.color_ramp.elements[1].position=.6
            burn.color_ramp.elements[1].color=(*color,1)
            l.new(burnt.outputs['Fac'],burn.inputs[0]); l.new(burn.outputs[0],p.inputs['Base Color'])
    bump=n.new('ShaderNodeBump'); bump.inputs['Strength'].default_value=.22
    bump.inputs['Distance'].default_value=.00015 if clean else .004 if wood or name=='concrete' else .0012
    l.new(noise.outputs['Fac'],bump.inputs['Height']); l.new(bump.outputs[0],p.inputs['Normal'])
    if glow:
        p.inputs['Emission Color'].default_value=(*color,1); p.inputs['Emission Strength'].default_value=.3
    m['rough']=rough; m['metal']=metal; m['glow']=glow
    MATS[name]=m


def palette():
    for args in [('paint',(.12,.19,.24),.22,.65),('yellow',(.55,.40,.13),.3,.45),
        ('rust',(.27,.12,.067),.82,.35),('soot',(.065,.065,.061),.9,.1),
        ('glass',(.075,.12,.145),.13,.45),('rubber',(.055,.059,.061),.83,.0),
        ('steel',(.22,.25,.26),.43,.85),('chrome',(.53,.56,.56),.23,.92),
        ('dark',(.075,.085,.09),.58,.5),('concrete',(.43,.43,.39),.94,0),
        ('wood',(.34,.21,.105),.72,0,False,True),('wood2',(.43,.28,.14),.73,0,False,True),
        ('red',(.40,.065,.045),.57,.45),('white',(.66,.65,.54),.63,.1),
        ('seat',(.11,.12,.12),.97,0),('headlight',(.68,.73,.65),.2,.35,True),
        ('taillight',(.5,.045,.025),.26,.35,True),('deadlamp',(.19,.17,.12),.45,.25),
        ('green',(.16,.25,.2),.56,.65),('poster',(.17,.39,.43),.65,0)]: material(*args)


def car_palette():
    # Dedicated car finishes keep the other seven props' materials unchanged.
    for args in [('car_paint',(.12,.19,.24),.22,.55),('car_yellow',(.82,.52,.045),.27,.35),
                 ('car_rubber',(.05,.052,.054),.86,0),('car_glass',(.052,.055,.057),.12,.25),
                 ('car_rust',(.19,.075,.028),.87,.25),('car_lens',(.35,.40,.42),.10,.3,True),('car_alloy',(.64,.67,.69),.34,.72),('amber',(.62,.23,.025),.25,.2,True)]:
        material(*args)
    for name,color in [('car_paint',(.12,.19,.24)),('car_yellow',(.82,.52,.045)),
                       ('car_rubber',(.05,.052,.054)),('car_glass',(.052,.055,.057)),('car_alloy',(.64,.67,.69)),('car_lens',(.35,.40,.42))]:
        m=MATS[name]; n=m.node_tree.nodes; l=m.node_tree.links; p=n.get('Principled BSDF')
        for link in list(p.inputs['Base Color'].links): l.remove(link)
        p.inputs['Base Color'].default_value=(*color,1)
        bump=next(v for v in n if v.type=='BUMP'); bump.inputs['Distance'].default_value=.00008
        bump.inputs['Strength'].default_value=.12
        if name in ['car_paint','car_yellow']:
            p.inputs['Coat Weight'].default_value=.35; p.inputs['Coat Roughness'].default_value=.18
    m=MATS['car_yellow']; n=m.node_tree.nodes; l=m.node_tree.links
    wear=n.new('ShaderNodeValToRGB'); wear.color_ramp.elements[0].color=(.55,.34,.035,1); wear.color_ramp.elements[1].color=(.82,.52,.045,1)
    noise=next(v for v in n if v.type=='TEX_NOISE'); noise.inputs['Scale'].default_value=120
    l.new(noise.outputs['Fac'],wear.inputs[0]); l.new(wear.outputs[0],n.get('Principled BSDF').inputs['Base Color'])
    material('window_interior',(.062,.064,.063),.12,.2)
    # A neutral top tint is baked into opaque glass.
    m=MATS['car_glass']; n=m.node_tree.nodes; l=m.node_tree.links; p=n.get('Principled BSDF')
    coord=n.new('ShaderNodeTexCoord'); sep=n.new('ShaderNodeSeparateXYZ'); l.new(coord.outputs['Object'],sep.inputs[0])
    tint=n.new('ShaderNodeMapRange'); tint.inputs['From Min'].default_value=.98; tint.inputs['From Max'].default_value=1.43
    l.new(sep.outputs['Z'],tint.inputs[0]); ramp=n.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color=(.095,.10,.10,1); ramp.color_ramp.elements[1].color=(.025,.028,.031,1)
    l.new(tint.outputs[0],ramp.inputs[0]); l.new(ramp.outputs[0],p.inputs['Base Color'])
    m=MATS['car_rust']; n=m.node_tree.nodes; l=m.node_tree.links
    coord=n.new('ShaderNodeNewGeometry'); sep=n.new('ShaderNodeSeparateXYZ'); l.new(coord.outputs['Position'],sep.inputs[0])
    noise=n.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value=85; noise.inputs['Detail'].default_value=4
    l.new(coord.outputs['Position'],noise.inputs[0])
    burnt=n.new('ShaderNodeValToRGB'); burnt.color_ramp.elements[0].color=(.043,.040,.035,1); burnt.color_ramp.elements[1].color=(.46,.17,.045,1)
    l.new(noise.outputs['Fac'],burnt.inputs[0])
    ash=n.new('ShaderNodeValToRGB'); ash.color_ramp.elements[0].position=.28; ash.color_ramp.elements[0].color=(.12,.13,.12,1)
    ash.color_ramp.elements[1].position=.73; ash.color_ramp.elements[1].color=(.65,.65,.59,1); l.new(noise.outputs['Fac'],ash.inputs[0])
    height=n.new('ShaderNodeMapRange'); height.inputs['From Min'].default_value=.84; height.inputs['From Max'].default_value=1.13
    l.new(sep.outputs['Z'],height.inputs[0])
    mix=n.new('ShaderNodeMixRGB'); l.new(height.outputs[0],mix.inputs[0]); l.new(burnt.outputs[0],mix.inputs[1]); l.new(ash.outputs[0],mix.inputs[2])
    low=n.new('ShaderNodeMapRange'); low.inputs['From Min'].default_value=.28; low.inputs['From Max'].default_value=.63
    low.inputs['To Min'].default_value=1; low.inputs['To Max'].default_value=0; l.new(sep.outputs['Z'],low.inputs[0])
    coarse=n.new('ShaderNodeTexNoise'); coarse.inputs['Scale'].default_value=5; coarse.inputs['Detail'].default_value=2; l.new(coord.outputs['Position'],coarse.inputs[0])
    patches=n.new('ShaderNodeMapRange'); patches.inputs['From Min'].default_value=.51; patches.inputs['From Max'].default_value=.66
    l.new(coarse.outputs['Fac'],patches.inputs[0])
    mask=n.new('ShaderNodeMath'); mask.operation='MULTIPLY'; l.new(low.outputs[0],mask.inputs[0]); l.new(patches.outputs[0],mask.inputs[1])
    paint=n.new('ShaderNodeMixRGB'); l.new(mask.outputs[0],paint.inputs[0]); l.new(mix.outputs[0],paint.inputs[1]); paint.inputs[2].default_value=(.11,.18,.14,1)
    centre=n.new('ShaderNodeMath'); centre.operation='SUBTRACT'; centre.inputs[1].default_value=24
    l.new(sep.outputs['X'],centre.inputs[0])
    edge=n.new('ShaderNodeMath'); edge.operation='ABSOLUTE'; l.new(centre.outputs[0],edge.inputs[0])
    rim=n.new('ShaderNodeMapRange'); rim.inputs['From Min'].default_value=.46; rim.inputs['From Max'].default_value=.68; l.new(edge.outputs[0],rim.inputs[0])
    up=n.new('ShaderNodeMapRange'); up.inputs['From Min'].default_value=.94; up.inputs['From Max'].default_value=1.20; l.new(sep.outputs['Z'],up.inputs[0])
    bloom=n.new('ShaderNodeMath'); bloom.operation='MULTIPLY'; l.new(rim.outputs[0],bloom.inputs[0]); l.new(up.outputs[0],bloom.inputs[1])
    distance=n.new('ShaderNodeMath'); distance.operation='SUBTRACT'; distance.inputs[1].default_value=1.20; l.new(sep.outputs['Y'],distance.inputs[0])
    absolute=n.new('ShaderNodeMath'); absolute.operation='ABSOLUTE'; l.new(distance.outputs[0],absolute.inputs[0])
    engine=n.new('ShaderNodeMapRange'); engine.inputs['From Min'].default_value=.08; engine.inputs['From Max'].default_value=.60
    engine.inputs['To Min'].default_value=1; engine.inputs['To Max'].default_value=0; l.new(absolute.outputs[0],engine.inputs[0])
    engine_height=n.new('ShaderNodeMath'); engine_height.operation='MULTIPLY'; l.new(engine.outputs[0],engine_height.inputs[0]); l.new(height.outputs[0],engine_height.inputs[1])
    fire=n.new('ShaderNodeMath'); fire.operation='MAXIMUM'; l.new(bloom.outputs[0],fire.inputs[0]); l.new(engine_height.outputs[0],fire.inputs[1])
    soot=n.new('ShaderNodeMixRGB'); l.new(fire.outputs[0],soot.inputs[0]); l.new(paint.outputs[0],soot.inputs[1]); soot.inputs[2].default_value=(.05,.05,.05,1)
    l.new(soot.outputs[0],n.get('Principled BSDF').inputs['Base Color'])


def wheel(x,z,flat=False,wreck=False,taxi=False):
    cy=.32; sign=1 if x>0 else -1; sides=24
    profile=[(-.11,.19),(-.12,.25),(-.095,.297),(-.055,.318),(0,.32),(.055,.318),(.095,.297),(.12,.25),(.11,.19)]
    verts=[]
    for dx,r in profile:
        for j in range(sides):
            a=j*TAU/sides; y=cy+r*math.sin(a)
            if flat: y=max(0,(y-.064)*.80)
            verts.append((x+dx,y,z+r*math.cos(a)))
    mesh(verts,[(k*sides+j,(k+1)*sides+j,(k+1)*sides+(j+1)%sides,k*sides+(j+1)%sides)
                for k in range(len(profile)-1) for j in range(sides)],'car_rubber',True)
    if flat: cy=.205
    face=x+sign*.119
    rod((face-sign*.065,cy,z),(face-sign*.045,cy,z),.177,'steel',24)
    box((face-sign*.025,cy+.09,z+.12),(.035,.12,.06),'car_rust' if wreck else 'red',.008)
    for r,depth in [(.203,0),(.184,-.035)]:
        line([(face+sign*depth,cy+r*math.sin(j*TAU/24),z+r*math.cos(j*TAU/24)) for j in range(25)],.012,'car_rust' if wreck else 'car_alloy',4)
    rod((face-sign*.025,cy,z),(face,cy,z),.058,'car_rust' if wreck else 'car_alloy',10)
    for j in range(5 if not wreck else 8):
        a=j*TAU/(5 if not wreck else 8)
        if not wreck:
            for da in [-.035,.035]:
                line([(face,cy+.055*math.sin(a),z+.055*math.cos(a)),(face-sign*.018,cy+.13*math.sin(a+da),z+.13*math.cos(a+da)),(face,cy+.192*math.sin(a+da),z+.192*math.cos(a+da))],.013,'car_alloy',4)
        else:
            rod((face,cy+.14*math.sin(a),z+.14*math.cos(a)),(face+sign*.002,cy+.14*math.sin(a),z+.14*math.cos(a)),.025,'soot',8)
    if taxi: rod((face,cy,z),(face+sign*.009,cy,z),.12,'car_alloy',24)
    for j in range(5):
        a=j*TAU/5; rod((face,cy+.044*math.sin(a),z+.044*math.cos(a)),(face+sign*.012,cy+.044*math.sin(a),z+.044*math.cos(a)),.009,'dark',5)
    for j in range(32):
        a=j*TAU/24
        for sg in [-1,1]:
            pts=[(x+sg*.012,cy+.321*math.sin(a),z+.321*math.cos(a)),(x+sg*.076,cy+.313*math.sin(a+.035),z+.313*math.cos(a+.035)),(x+sg*.076,cy+.313*math.sin(a+.10),z+.313*math.cos(a+.10)),(x+sg*.012,cy+.321*math.sin(a+.08),z+.321*math.cos(a+.08))]
            if flat: pts=[(px,max(0,(py-.064)*.8),pz) for px,py,pz in pts]
            decal=mesh(pts,[(0,1,2,3)],'dark'); decal['bake_only']=True


def car(name):
    wreck=name=='car_wreck'; taxi=name=='car_taxi'; sedan=not wreck and not taxi
    paint='car_rust' if wreck else 'car_yellow' if taxi else 'car_paint'
    # Designed longitudinal profiles: rounded ends, fender swell, pinched waist.
    stations=([-2.04,-1.85,-1.28,-.7,0,.7,1.28,1.85,2.04])
    widths=([.83,.93,.95,.925,.918,.933,.95,.92,.84] if sedan else
            [.88,.945,.95,.943,.94,.943,.95,.94,.88] if taxi else [.78,.91,.95,.93,.92,.94,.95,.94,.86])
    crowns=([.77,.88,.965,.978,.98,.98,.94,.88,.79] if sedan else
            [.86,.94,.97,.98,.98,.98,.97,.94,.87] if taxi else [.73,.87,.965,.98,.98,.98,.96,.90,.84])
    def interp(values,z):
        i=next((i for i in range(len(stations)-1) if z<=stations[i+1]),len(stations)-2)
        t=(z-stations[i])/(stations[i+1]-stations[i]); t=max(0,min(1,t))
        dz=stations[i+1]-stations[i]
        m0=(values[i+1]-values[max(0,i-1)])/(stations[i+1]-stations[max(0,i-1)])
        m1=(values[min(i+2,len(values)-1)]-values[i])/(stations[min(i+2,len(values)-1)]-stations[i])
        return (2*t**3-3*t*t+1)*values[i]+(t**3-2*t*t+t)*dz*m0+(-2*t**3+3*t*t)*values[i+1]+(t**3-t*t)*dz*m1
    def deck(x,z): return interp(crowns,z)-.045*(abs(x)/.95)**2
    zs=sorted(set([round(-2.04+i*4.08/40,6) for i in range(41)]+[c+.367*math.cos(j*math.pi/16) for c in [-1.28,1.28] for j in range(17)]))
    verts=[]; rings=[]
    for z in zs:
        w=interp(widths,z); top=interp(crowns,z)
        arch=.15
        for c in [-1.28,1.28]:
            if abs(z-c)<=.367001: arch=max(arch,.32+math.sqrt(max(0,.367**2-(z-c)**2)))
        half=[(0,.15),(.72,.15),(w-.035,arch),(w,max(.40,arch+.012)),(w-.016,max(.42,top-.40,arch+.026)),
              (w-.008,max(top-.24,arch+.040)),(w,top-.13),(w-.012,top-.065),(w-.065,top-.025),(w*.70,top-.01),(w*.36,top-.002),(0,top)]
        assert all(half[j][1]<=half[j+1][1] for j in range(2,len(half)-1)),(name,z,'folded body profile')
        ring=[(-x,y) for x,y in half[:0:-1]]+half
        rings.append(ring)
        for x,y in ring:
            if wreck and x>.45 and z<-.95:
                dent=math.exp(-((z+1.65)/.32)**2)*min(1,(x-.45)*3)
                x-=.19*dent; y+=.07*dent*math.sin(z*33)
            verts.append((x,y,z))
    n=len(ring)
    faces=[]
    for i in range(len(zs)-1):
        z=(zs[i]+zs[i+1])/2
        for j in range(n-1):
            # The wreck has genuine engine/cabin openings rather than a painted lid.
            if wreck and -1.96<z<1.83 and (j<=3 or j>=19): continue
            if wreck and -.85<z<.05 and 14<=j<=18: continue
            faces.append((i*n+j,(i+1)*n+j,(i+1)*n+j+1,i*n+j+1))
    faces.extend([tuple(range(n-1,-1,-1)),tuple((len(zs)-1)*n+j for j in range(n))])
    shell=mesh(verts,faces,paint,True); shell['bake_subdivision']=2
    import bmesh
    bm=bmesh.new(); bm.from_mesh(shell.data); bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=.00001); bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces)); bm.to_mesh(shell.data); bm.free()
    for f in list(shell.data.polygons)[-2:]: f.use_smooth=False
    def recess(p,size):
        bpy.ops.mesh.primitive_cube_add(size=1,location=xyz(p)); cutter=bpy.context.object; cutter.data.materials.append(MATS[paint])
        cutter.scale=(size[0],size[2],size[1]); select([cutter]); bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
        select([shell]); mod=shell.modifiers.new('Recessed fascia','BOOLEAN'); mod.operation='DIFFERENCE'; mod.object=cutter
        bpy.ops.object.modifier_apply(modifier=mod.name); bpy.data.objects.remove(cutter,do_unlink=True)
        assert min(-v.co.y for v in shell.data.vertices)>=-2.041,(name,'recess outside body')
    recess((0,.64 if sedan else .715,-2.04),(.85 if sedan else .65,.24 if sedan else .22,.24))
    for side in [-1,1]: recess((side*.65,.78 if sedan else .79,-2.04),(.37 if sedan else .42,.10 if sedan else .18,.13))
    fbase=-1.02; ftop=-.83 if taxi else -.54 if sedan else -.60
    rbase=1.04 if taxi else 1.28 if sedan else 1.89
    rtop=.86 if taxi else .53 if sedan else 1.20
    topx=.735 if taxi else .645 if sedan else .69; topy=1.42
    rv=[]
    for i in range(9):
        z=ftop+(rtop-ftop)*i/8
        for j in range(9):
            x=topx*(j/4-1); y=1.48-.06*(x/topx)**2-.012*math.sin(math.pi*i/8)**2
            rv.append((x,y,z))
    roof=mesh(rv,[(i*9+j,(i+1)*9+j,(i+1)*9+j+1,i*9+j+1) for i in range(8) for j in range(8)],paint,True)
    roof['bake_subdivision']=2
    if wreck:
        roof.data.materials.append(MATS['soot'])
        for face in roof.data.polygons:
            if face.index%8 in [0,1,6,7]: face.material_index=1
    def pane(points,broken=False):
        a,b,c=map(Vector,points[:3]); centre=sum(map(Vector,points),Vector())/4
        if (b-a).cross(c-a).dot(Vector((centre.x,0,centre.z)))<0: points=list(reversed(points))
        if not broken:
            # Dark headrests and a dash band stay visible through the glass tint.
            a,b,c,d=map(Vector,points)
            def patch(u,v):
                normal=(b-a).cross(d-a).normalized()
                return tuple(a*(1-u)*(1-v)+b*u*(1-v)+c*u*v+d*(1-u)*v+Vector((0,.009*math.sin(u*math.pi)*math.sin(v*math.pi),0))+normal*.002)
            for u,v,w,h in [(.24,.19,.12,.27),(.67,.19,.12,.27),(.04,.04,.92,.08)]:
                decal=mesh([patch(u,v),patch(u+w,v),patch(u+w,v+h),patch(u,v+h)],[(0,1,2,3)],'window_interior'); decal['bake_only']=True
            # A gently bowed pane prevents the glass reading as a flat painted card.
            a,b,c,d=map(Vector,points); verts=[]
            for j in range(7):
                v=j/6
                for k in range(7):
                    u=k/6
                    verts.append(tuple(a*(1-u)*(1-v)+b*u*(1-v)+c*u*v+d*(1-u)*v+Vector((0,.009*math.sin(u*math.pi)*math.sin(v*math.pi),0))))
            mesh(verts,[(j*7+k,j*7+k+1,(j+1)*7+k+1,(j+1)*7+k) for j in range(6) for k in range(6)],'car_glass',True)
        else:
            for j in range(4):
                a=Vector(points[j]); b=Vector(points[(j+1)%4]); c=Vector(points[(j+2)%4])
                mesh([tuple(a),tuple(a*.72+b*.28),tuple(a*.72+b*.12+c*.16),tuple(a*.85+c*.15)],[(0,1,2),(0,2,3)],'car_glass')
        line(points+[points[0]],.009,'car_rubber',5)
        if taxi: line(points+[points[0]],.014,'car_alloy',5)
    for za,zb in [(fbase,ftop),(rbase,rtop)]:
        pane([(-.79,.984,za),(.79,.984,za),(topx-.025,topy,zb),(-topx+.025,topy,zb)],wreck)
        for side in [-1,1]: line([(side*.816,.968,za),(side*topx,topy,zb)],.028,'soot' if wreck else paint,6)
        header=[]
        for j in range(13):
            x=topx*(j/6-1)
            header.extend([(x*(topx-.025)/topx,topy,zb),(x,1.48-.06*(x/topx)**2,zb)])
        mesh(header,[(j*2,j*2+1,j*2+3,j*2+2) for j in range(12)],paint,True)
    for side in [-1,1]:
        end=rbase-.06
        panes=[(fbase+.045,-.045,ftop+.04,-.045),(.045,.77 if sedan else end,.045,.40 if sedan else rtop-.04)]
        if sedan: panes.append((.82,rbase-.07,.435,rtop-.015))
        for za,zb,ta,tb in panes:
            pane([(side*.819,.98,za),(side*.819,.98,zb),(side*topx,topy,tb),(side*topx,topy,ta)],wreck)
        line([(side*.82,.97,0),(side*topx,1.425,0)],.027,'soot' if wreck else paint,6)
        line([(side*.821,.968,fbase),(side*.821,.968,rbase)],.014,'car_alloy' if taxi else 'car_rubber',6)
        for za,zb in [(fbase,.0),(.0,.99 if not wreck else 1.35)]:
            outline=[(za,.93),(za,.72),(max(za,-.87),.28),(min(zb,.87),.28),(zb,.72),(zb,.93)]
            decal=line([(side*(interp(widths,z)-.008),y,z) for z,y in outline],.003,'car_rubber',4); decal['bake_only']=True
            hx=side*(interp(widths,zb-.18)+.003)
            box((hx,.847,zb-.18),(.009,.044,.19),'car_rubber',.012)
            box((hx+side*.006,.852,zb-.18),(.015,.016,.13),'car_alloy' if taxi else paint,.006)
        # Sculpted shoulder, rocker crease, and a calm expanse of door skin between.
        for y,r in [(.785,.007),(.335,.009)]:
            decal=line([(side*(interp(widths,z)-.006),y+.018*math.sin(z*1.7),z) for z in [-.88,-.5,0,.5,.88]],r,paint,5); decal['bake_only']=True
        if taxi:
            box((side*.945,.57,0),(.018,.047,1.7),'car_rubber',.006)
            for j in range(18):
                for row in range(2):
                    decal=box((side*.947,.715+row*.043,-.84+j*.096),(.009,.042,.094),'soot' if (j+row)%2 else 'white'); decal['bake_only']=True
        box((side*.92,.22,0),(.04,.07,1.76),'soot',.009)
        rod((side*.80,1.02,-.85),(side*.994,1.04,-.91),.017,paint,8)
        box((side*1.025,1.065,-.91),(.07,.115,.20),paint,.025)
        box((side*1.063,1.067,-.86),(.004,.075,.13),'car_glass',.006)
        line([(side*.947,.72,1.57),(side*.947,.85,1.57),(side*.936,.85,1.75),(side*.936,.72,1.75),(side*.947,.72,1.57)],.003,'car_rubber',4)
        for c in [-1.28,1.28]:
            av=[(side*x,.32+.367*math.sin(j*math.pi/24),c+.367*math.cos(j*math.pi/24)) for j in range(25) for x in [.943,.69]]
            mesh(av,[(j*2,j*2+1,j*2+3,j*2+2) for j in range(24)],'car_rubber',True)
            decal=line([(side*interp(widths,c+.37*math.cos(j*math.pi/24)),.32+.37*math.sin(j*math.pi/24),c+.37*math.cos(j*math.pi/24)) for j in range(25)],.008,paint,5); decal['bake_only']=True
    box((0,.22,0),(1.5,.16,3.80),'soot',.02)
    for z in [-1.28,1.28]: rod((-.77,.32,z),(.77,.32,z),.045,'dark',8)
    for za,zb in [(-1.91,-1.06),(rbase+.03,1.92)] if not wreck else []:
        points=[(-.71,za),(-.73,zb),(0,zb),(.73,zb),(.71,za),(0,za),(-.71,za)]
        line([(x,deck(x,z)+.004,z) for x,z in points],.003,'car_rubber',4)
    if not wreck:
        for side in [-1,1]:
            line([(side*x,deck(x,z)+.006,z) for x,z in [(.46,-1.86),(.50,-1.5),(.56,-1.08)]],.007,paint,5)
    for z in [-2.035,2.035]:
        sg=1 if z>0 else -1
        if taxi:
            box((0,.40,z),(1.82,.13,.055),'car_alloy',.022)
            box((0,.40,z+sg*.031),(1.66,.025,.012),'car_rubber',.006)
        else:
            # Shaped integrated bumper lip follows the body around the corners.
            line([(-.85,.32,z-sg*.10),(-.70,.28,z),(-.35,.26,z+sg*.005),(0,.26,z+sg*.005),(.35,.26,z+sg*.005),(.70,.28,z),(.85,.32,z-sg*.10)],.035,paint,6)
        box((0,.405,z+sg*.026),(.48,.13,.012),'car_rubber',.005)
        box((0,.405,z+sg*.034),(.42,.093,.007),'deadlamp' if wreck else 'white',.004)
        if z<0:
            outline=[(-.44,.74,z),(.44,.74,z),(.38,.49,z),(-.38,.49,z)]
            if taxi: outline=[(-.34,.83,z),(.34,.83,z),(.34,.60,z),(-.34,.60,z)]
            mesh([(x,y,-1.918) for x,y,z in outline],[(0,1,2,3)],'car_rubber')
            line(outline+[outline[0]],.015,'car_alloy' if taxi else paint,6)
            if sedan:
                for y in [.53,.58,.63,.68]: line([(-.37,y,-1.98),(.37,y,-1.98)],.009,'steel',4)
            else:
                for j in range(7):
                    x=-.30+j*.10
                    rod((x,.62,z-.008),(x,.81,z-.008),.008,'steel',4)
            for side in [-1,1]:
                if sedan:
                    # Slim swept lens, dark recess, two projector cells, and an LED blade.
                    pts=[(side*.49,.76,-2.041),(side*.81,.75,-2.042),(side*.92,.81,-1.89),(side*.90,.85,-1.80),(side*.55,.80,-2.025)]
                    mesh(pts,[(0,1,2,3,4)],'car_rubber')
                    line([(side*.52,.794,-2.057),(side*.79,.785,-2.057),(side*.918,.824,-1.89)],.010,'car_lens',5)
                    for x in [.61,.75]:
                        box((side*x,.767,-2.052),(.095,.035,.019),'car_alloy',.008)
                        box((side*x,.771,-2.064),(.067,.016,.004),'car_lens',.004)
                    box((side*.70,.46,-2.025),(.25,.095,.02),'car_rubber',.022)
                    for y in [.435,.465,.495]: box((side*.70,y,-2.042),(.20,.008,.008),'steel')
                else:
                    box((side*.65,.79,-2.042),(.43,.19,.026),'car_rubber',.018)
                    for dx in [-.10,.10]:
                        x=side*.65+dx
                        rod((x,.79,-2.04),(x,.79,-2.057),.078,'car_alloy',16)
                        rod((x,.79,-2.058),(x,.79,-2.065),.061,'deadlamp' if wreck else 'car_lens',16)
                        for y in [.765,.79,.815]: line([(x-.045,y,-2.067),(x+.045,y,-2.067)],.002,'glass',3)
        else:
            for side in [-1,1]:
                line([(side*.49,.74,2.047),(side*.81,.74,2.047),(side*.915,.81,1.91),(side*.94,.86,1.75)],.027,'deadlamp' if wreck else 'taillight',6)
                line([(side*.51,.745,2.073),(side*.79,.745,2.073)],.006,'deadlamp' if wreck else 'taillight',4)
    # Small service details and actual exhaust opening.
    rod((-.61,.22,1.94),(-.61,.22,2.055),.036,'steel',12)
    rod((-.61,.22,2.056),(-.61,.22,2.059),.026,'soot',12)
    line([(.60,.44,-2.044),(.65,.44,-2.044),(.65,.49,-2.044),(.60,.49,-2.044),(.60,.44,-2.044)],.0025,'car_rubber',4)
    for x in [-.39,.22]:
        line([(x,.993,fbase),(x+.12,1.062,fbase+(ftop-fbase)*.16)],.006,'car_rubber',5)
        line([(x+.02,1.054,fbase+(ftop-fbase)*.14),(x+.34,1.102,fbase+(ftop-fbase)*.26)],.008,'car_rubber',4)
    if sedan:
        mesh([(-.025,1.48,.35),(.025,1.48,.35),(.019,1.48,.51),(-.019,1.48,.51),(0,1.55,.47)],[(0,1,4),(1,2,4),(2,3,4),(3,0,4)],paint,True)
    if taxi: box((0,1.55,.06),(.51,.14,.26),'white',.045)
    if wreck:
        # Buckled, lifted bonnet exposes an engine, manifold, radiator and hoses.
        bonnet=[(-.73,1.20,-1.85),(0,1.23,-1.92),(.60,1.34,-1.80),(-.65,1.23,-1.46),(0,1.20,-1.46),(.59,1.30,-1.46),(-.72,1.03,-1.07),(0,1.04,-1.07),(.72,1.04,-1.07)]
        mesh(bonnet,[(0,1,4,3),(1,2,5,4),(3,4,7,6),(4,5,8,7)],paint,True)
        box((0,.83,-1.43),(.65,.31,.57),'dark',.04)
        for i in range(4):
            box((-.23+i*.15,1.001,-1.43),(.06,.038,.43),'steel',.008)
            line([(-.26+i*.15,.91,-1.67),(-.26+i*.15,.80,-1.79),(-.26+i*.15,.65,-1.68)],.025,'car_rust',6)
        box((0,.62,-1.91),(1.15,.36,.08),'soot',.015)
        for i in range(12): box((-.52+i*.095,.62,-1.957),(.008,.30,.008),'steel')
        line([(.45,.84,-1.56),(.60,.83,-1.42),(.58,.65,-1.16)],.025,'car_rubber',6)
        # A sagged passenger door sits several centimetres outside its aperture.
        mesh([(.972,.29,-.84),(1.005,.27,-.03),(1.002,.955,-.03),(.955,.98,-.84)],[(0,1,2,3)],paint)
        line([(.98,.29,-.84),(1.01,.27,-.03),(1.007,.955,-.03)],.009,'soot',5)
        for x in [-.40,.40]:
            for z in [-.29,.75]:
                line([(x-.23,.53,z-.20),(x-.23,.69,z+.20),(x-.23,1.10,z+.24),(x+.23,1.10,z+.24),(x+.23,.69,z+.20),(x+.23,.53,z-.20)],.018,'steel',6)
                for j in range(4):
                    xx=x-.15+j*.10
                    line([(xx+.025*math.sin(t*TAU*2),.69+t*.35,z+.23+.015*math.cos(t*TAU*2)) for t in [k/12 for k in range(13)]],.004,'car_rust',3)
        box((0,.86,-.83),(1.40,.16,.23),'soot',.025)
        line([(-.38,1.02,-.66),(-.38,1.08,-.56)],.026,'steel',8)
        line([(-.38+.16*math.cos(j*TAU/24),1.08+.14*math.sin(j*TAU/24),-.56) for j in range(25)],.012,'soot',6)
        for side in [-1,1]:
            for z,y in [(-.62,.67),(-.49,.71),(.52,.73),(.69,.69),(1.62,.82)]:
                rod((side*.946,y,z),(side*.951,y,z),.022,'soot',10)
                line([(side*.953,y+.026*math.sin(j*TAU/10),z+.026*math.cos(j*TAU/10)) for j in range(11)],.003,'steel',3)
    for x in [-.805,.805]:
        for z in [-1.28,1.28]: wheel(x,z,wreck and x<0 and z>0,wreck,taxi)


def lamp():
    box((0,.04,0),(.40,.08,.40),'dark',.015)
    for x in [-.15,.15]:
        for z in [-.15,.15]: rod((x,.08,z),(x,.105,z),.025,'steel',6)
    rod((0,.08,0),(0,4.58,0),.09,'steel',10,r2=.046)
    box((0,.45,.087),(.09,.39,.018),'dark',.01)
    line([(.04,.12,.09),(.065,.33,.09),(.05,.54,.09)],.008,'rubber',4)
    box((0,4.67,0),(.90,.06,.56),'dark',.015)
    for x in [-.425,.425]: box((x,4.595,0),(.05,.11,.56),'steel')
    for z in [-.255,.255]: box((0,4.595,z),(.80,.11,.05),'steel')


def barrier():
    prof=[(-.325,0),(.325,0),(.325,.16),(.17,.59),(.12,1.2),(-.12,1.2),(-.17,.59),(-.325,.16)]
    vertices=[(x,y,z) for x in [-1.25,1.25] for z,y in prof]
    vertices[12]=(1.17,1.12,.12); vertices[13]=(1.25,1.14,-.12)
    mesh(vertices,
         [tuple(range(8)),tuple(range(15,7,-1))]+[(i,i+8,(i+1)%8+8,(i+1)%8) for i in range(8)],'concrete')
    for s in [-1,1]:
        for x in [-.82,.0,.82]:
            mesh([(x-.18,.26,s*.29),(x+.02,.26,s*.29),(x+.30,.53,s*.195),(x+.10,.53,s*.195)],[(0,1,2,3) if s>0 else (3,2,1,0)],'yellow')
        for x in [-.7,.7]: box((x,.105,s*.326),(.30,.11,.006),'dark')
    for x in [-.62,.62]: box((x,1.201,0),(.19,.002,.06),'dark')
    for i in range(3): line([(1.07+i*.045,1.16,0),(1.09+i*.04,1.19,0),(1.18+i*.02,1.15,.04)],.008,'rust',4)


def crate():
    box((0,1.25,0),(1.49,2.45,1.49),'dark')
    for s in [-1,1]:
        for i in range(8):
            y=.165+i*.305
            box((0,y,s*.775),(1.6,.292,.05),'wood' if i%3 else 'wood2')
            box((s*.775,y,0),(.05,.292,1.5),'wood' if i%2 else 'wood2')
        for x in [-.69,.69]: box((x,1.25,s*.802),(.10,2.5,.012),'steel')
        for z in [-.69,.69]: box((s*.802,1.25,z),(.012,2.5,.10),'steel')
        for i in range(7):
            for x in [-.69,.69]: rod((x,.22+i*.34,s*.808),(x,.22+i*.34,s*.817),.013,'dark',5)
    for i in range(6): box((-.665+i*.266,2.475,0),(.254,.05,1.6),'wood')
    for x in [-.32,.32]:
        mesh([(x-.04,1.1,.806),(x+.04,1.1,.806),(x+.04,1.62,.806),(x+.14,1.62,.806),
              (x,1.84,.806),(x-.14,1.62,.806),(x-.04,1.62,.806)],[(0,1,2,3,4,5,6)],'white')


def bin_prop():
    box((0,.06,0),(.77,.12,.77),'dark',.025)
    # Front opening faces +Z, lined with folded bag lip.
    box((0,.57,-.385),(.80,1.05,.07),'green',.03)
    for s in [-1,1]:
        verts=[(s*(.42-.035*math.exp(-((y-.65)**2+(z-.1)**2)/.025)),y,z)
               for y in [.07,.4,.65,.85,1.27] for z in [-.385,0,.16,.385]]
        faces=[(i*4+j,(i+1)*4+j,(i+1)*4+j+1,i*4+j+1) for i in range(4) for j in range(3)]
        mesh(verts,[tuple(reversed(f)) if s<0 else f for f in faces],'green',True)
    box((0,.435,.385),(.72,.75,.07),'green',.025)
    box((0,1.175,.39),(.70,.20,.06),'green',.02)
    box((0,1.29,0),(.84,.08,.84),'green',.035)
    box((0,.84,.15),(.65,.035,.42),'rubber',.015)
    line([(-.33,.85,.38),(-.24,.82,.39),(0,.86,.39),(.17,.83,.38),(.33,.85,.38)],.017,'dark',5)
    for x in [-.28,.28]: rod((x,.25,.426),(x,.27,.426),.02,'steel',6)


def bench():
    for x in [-.78,.78]:
        for z in [-.23,.23]: rod((x,0,z),(x,.70,z*.65),.045,'dark',6)
        line([(x,.71,.32),(x,.68,-.26),(x,1.22,-.29)],.043,'dark',6)
        line([(x,.78,.28),(x,.98,.28),(x,.99,-.22)],.025,'steel',6)
    for z in [-.29,-.145,0,.145,.29]: box((0,.715,z),(2.1,.07,.12),'wood',.012)
    for y in [.88,1.045,1.21]: box((0,y,-.29),(2.1,.08,.12),'wood2',.009)
    for x in [-.78,.78]:
        for y in [.88,1.045,1.21]: rod((x,y,-.219),(x,y,-.211),.012,'steel',6)


def hydrant():
    rod((0,0,0),(0,.075,0),.205,'dark',10)
    rod((0,.07,0),(0,.71,0),.13,'red',12)
    rod((0,.70,0),(0,.85,0),.15,'red',12,r2=.08)
    rod((0,.85,0),(0,.90,0),.055,'steel',6)
    for s in [-1,1]:
        rod((s*.1,.57,0),(s*.275,.57,0),.093,'red',10)
        rod((s*.275,.57,0),(s*.325,.57,0),.11,'red',10)
        rod((s*.315,.57,0),(s*.325,.57,0),.035,'steel',6)
    rod((0,.4,.1),(0,.4,.225),.10,'red',10)
    for j in range(6):
        a=j*TAU/6
        rod((.165*math.cos(a),.076,.165*math.sin(a)),(.165*math.cos(a),.10,.165*math.sin(a)),.018,'steel',6)
    for i in range(6):
        t=i/5; cx=-.28*(1-t); cy=.54-.22*math.sin(t*math.pi); cz=.04+t*.16
        line([(cx+.023*math.cos(j*TAU/8),cy+.033*math.sin(j*TAU/8),cz+(0 if i%2 else .012*math.cos(j*TAU/8))) for j in range(9)],.005,'steel',4)


def busstop():
    for x in [-2,2]:
        box((x,.04,0),(.25,.08,.3),'dark',.015)
        box((x,1.51,0),(.12,3.02,.12),'steel',.012)
    box((0,3.10,0),(4.4,.16,1.8),'steel',.025)
    box((0,2.99,0),(4.2,.055,1.58),'dark',.01)
    box((0,1.4,-.7),(4,2.6,.12),'glass',.008)
    for x in [-1.98,-.9,.9,1.98]: box((x,1.4,-.626),(.035,2.6,.025),'rubber')
    for y in [.12,2.68]: box((0,y,-.626),(4,.04,.025),'rubber')
    for x in [-1.23,1.23]: box((x,.35,-.2),(.08,.3,.45),'steel',.01)
    box((0,.56,-.2),(3.2,.12,.6),'wood',.015)
    box((0,.78,-.43),(3.2,.04,.12),'wood2',.008)
    box((-1.43,1.46,-.61),(.89,1.83,.03),'dark',.015)
    box((-1.43,1.46,-.588),(.79,1.73,.012),'poster')
    mesh([(-1.8,.72,-.578),(-1.06,.72,-.578),(-1.06,1.35,-.578),(-1.6,1.95,-.578)],[(0,1,2,3)],'yellow')
    rod((-1.39,1.98,-.575),(-1.39,1.98,-.568),.23,'white',24)


def join_prop(name):
    select(PARTS); bpy.ops.object.join(); o=bpy.context.object; o.name=name
    bpy.context.scene.cursor.location=(0,0,0); bpy.ops.object.origin_set(type='ORIGIN_CURSOR')
    bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
    m=o.modifiers.new('Export triangles','TRIANGULATE'); bpy.ops.object.modifier_apply(modifier=m.name)
    count=len(o.data.polygons)
    assert count<=SPEC[name][0],(name,count,SPEC[name][0])
    print('BUILT',name,count,flush=True)
    PARTS.clear(); return o


def device():
    scene=bpy.context.scene; scene.render.engine='CYCLES'; scene.cycles.samples=12
    prefs=bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type='OPTIX'; prefs.get_devices()
        gpu=[d for d in prefs.devices if d.type=='OPTIX']
        for d in prefs.devices: d.use=d in gpu
        scene.cycles.device='GPU' if gpu else 'CPU'
    except RuntimeError: scene.cycles.device='CPU'


def bake(objects):
    # Keep the seven prop regions unchanged; mirrored car sides share their 60%.
    for i,o in enumerate(objects):
        select([o]); mirrored=o.name in ['car_sedan','car_taxi']
        if mirrored:
            # A face crossing the centre line would fold onto itself and lose its UV area.
            import bmesh
            bm=bmesh.new(); bm.from_mesh(o.data)
            bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),dist=.0001,plane_co=(0,0,0),plane_no=(1,0,0))
            bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if len(f.verts)>3]); bm.to_mesh(o.data); bm.free()
        original_positions=[v.co.copy() for v in o.data.vertices]
        groups={}
        if mirrored:
            # Unwrap one representative of each mirrored face, then share its UVs.
            for v in o.data.vertices: v.co.x=abs(v.co.x)
            def position_key(v): return tuple(round(c,5) for c in o.data.vertices[v].co)
            for face in o.data.polygons:
                key=tuple(sorted(position_key(v) for v in face.vertices))
                groups.setdefault(key,[]).append(face)
            bpy.context.tool_settings.mesh_select_mode=(False,False,True)
            for v in o.data.vertices: v.select=False
            for edge in o.data.edges: edge.select=False
            for face in o.data.polygons: face.select=False
            for faces in groups.values():
                # Always the +X copy: mixed sides shred the unwrap into single-face islands.
                faces.sort(key=lambda f:-sum(original_positions[v].x for v in f.vertices)); faces[0].select=True
        bpy.ops.object.mode_set(mode='EDIT')
        if not mirrored: bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=math.radians(67),island_margin=.002 if i<3 else .008,area_weight=.5)
        bpy.ops.object.mode_set(mode='OBJECT')
        if mirrored:
            uvdata=o.data.uv_layers.active.data
            for faces in groups.values():
                source=faces[0]
                mapping={position_key(o.data.loops[k].vertex_index):uvdata[k].uv.copy() for k in source.loop_indices}
                for face in faces[1:]:
                    for k in face.loop_indices: uvdata[k].uv=mapping[position_key(o.data.loops[k].vertex_index)]
            for v,co in zip(o.data.vertices,original_positions): v.co=co
        x,y,w,h=(i/3,.4,1/3,.6) if i<3 else (((i-3)%4)/4,((i-3)//4)*.2,.25,.2)
        for uv in o.data.uv_layers.active.data: uv.uv=(x+.003+uv.uv.x*(w-.006),y+.003+uv.uv.y*(h-.006))
        o.location.x=i*12
    select(objects); bpy.ops.object.join(); low=bpy.context.object
    for source in SOURCES: source.hide_render=False
    select(SOURCES); bpy.ops.object.join(); high=bpy.context.object
    for source in DETAILS: source.hide_render=False
    select(DETAILS); bpy.ops.object.join(); detail=bpy.context.object
    select([high,low]); bpy.context.view_layer.objects.active=low
    materials=list(set(low.data.materials)); device()
    import numpy as np
    # Paint/glass masks come from the receiver UVs, independent of projection hits.
    smooth_masks={name:np.zeros((2048,2048),dtype=bool) for name in ['car_paint','car_yellow','car_glass']}
    uvdata=low.data.uv_layers.active.data
    for face in low.data.polygons:
        name=low.data.materials[face.material_index].name
        if name not in smooth_masks: continue
        a,b,c=[np.array(uvdata[k].uv)*2048 for k in list(face.loop_indices)[:3]]
        lo=np.maximum(0,np.floor(np.minimum(np.minimum(a,b),c)).astype(int)); hi=np.minimum(2047,np.ceil(np.maximum(np.maximum(a,b),c)).astype(int))
        if np.any(hi<lo): continue
        yy,xx=np.mgrid[lo[1]:hi[1]+1,lo[0]:hi[0]+1]; px=xx+.5-a[0]; py=yy+.5-a[1]
        v=b-a; w=c-a; det=v[0]*w[1]-v[1]*w[0]
        if abs(det)<1e-8: continue
        u=(px*w[1]-py*w[0])/det; t=(v[0]*py-v[1]*px)/det
        smooth_masks[name][lo[1]:hi[1]+1,lo[0]:hi[0]+1]|=(u>=-.01)&(t>=-.01)&(u+t<=1.01)
    for name,mask in smooth_masks.items():
        assert mask.sum()>1000,(name,'empty receiver UV mask')
        for _ in range(3): mask|=np.roll(mask,1,0)|np.roll(mask,-1,0)|np.roll(mask,1,1)|np.roll(mask,-1,1)
        mask[:820]=False
    scene=bpy.context.scene; scene.render.bake.margin=8; scene.render.bake.use_selected_to_active=True
    images={}
    for channel in ['base','normal','orm','emissive']:
        im=bpy.data.images.new('props_'+channel,2048,2048,alpha=False)
        im.colorspace_settings.name='sRGB' if channel in ['base','emissive'] else 'Non-Color'; images[channel]=im
        saved=[]
        for m in materials:
            n,l=m.node_tree.nodes,m.node_tree.links
            target=n.new('ShaderNodeTexImage'); target.image=im; n.active=target
            if channel in ['orm','emissive']:
                out=n.get('Material Output'); old=out.inputs['Surface'].links[0].from_socket
                emit=n.new('ShaderNodeEmission'); saved.append((m,old))
                if channel=='orm':
                    ao=n.new('ShaderNodeAmbientOcclusion'); ao.inputs['Distance'].default_value=.22; ao.samples=4
                    c=n.new('ShaderNodeCombineColor'); c.mode='RGB'; l.new(ao.outputs['AO'],c.inputs[0])
                    c.inputs[1].default_value=m['rough']; c.inputs[2].default_value=m['metal']; l.new(c.outputs[0],emit.inputs[0])
                else:
                    p=n.get('Principled BSDF'); emit.inputs[0].default_value=p.inputs['Emission Color'].default_value if m['glow'] else (0,0,0,1)
                    emit.inputs[1].default_value=.3
                l.new(emit.outputs[0],out.inputs['Surface'])
        scene.render.bake.use_selected_to_active=True
        high.hide_render=channel!='normal'; detail.hide_render=channel=='normal'
        scene.render.bake.cage_extrusion=.045 if channel=='normal' else .025
        scene.render.bake.max_ray_distance=.09 if channel=='normal' else .06
        select([high if channel=='normal' else detail,low]); bpy.context.view_layer.objects.active=low
        print('BAKE',channel,flush=True)
        bpy.ops.object.bake(type={'base':'DIFFUSE','normal':'NORMAL','orm':'EMIT','emissive':'EMIT'}[channel],pass_filter={'COLOR'})
        for m,old in saved: m.node_tree.links.new(old,m.node_tree.nodes.get('Material Output').inputs['Surface'])
        import numpy as np
        pixels=np.empty(2048*2048*4,dtype=np.float32); im.pixels.foreach_get(pixels)
        if channel=='normal':
            # Preserve the high-poly tangent normals without changing atlas alpha.
            pixels.reshape(2048,2048,4)[:,:,3]=1
        im.pixels.foreach_set(pixels)
        if channel=='orm':
            pairs=sorted(set((float(m['rough']),float(m['metal'])) for m in materials))
            assert len(pairs)*8<=256
            data=pixels.reshape(2048,2048,4); best=np.full((2048,2048),100,dtype=np.float32); ids=np.zeros((2048,2048),dtype=np.uint8)
            for i,(rough,metal) in enumerate(pairs):
                dist=(data[:,:,1]-rough)**2+(data[:,:,2]-metal)**2
                mask=dist<best; ids[mask]=i; best[mask]=dist[mask]
            ids=ids*8+np.rint(np.clip(data[:,:,0],0,1)*7).astype(np.uint8)
            # Subdivision detail is retained on trim; crowned panels use smooth geometry.
            normal=images['normal']; normal_pixels=np.empty(2048*2048*4,dtype=np.float32); normal.pixels.foreach_get(normal_pixels)
            for matname,smooth in smooth_masks.items():
                normal_pixels.reshape(2048,2048,4)[smooth]=(.5,.5,1,1)
                mat=MATS[matname]; pair=(float(mat['rough']),float(mat['metal']))
                ids[smooth]=pairs.index(pair)*8+np.rint(np.clip(data[:,:,0][smooth],0,1)*7).astype(np.uint8)
            normal.pixels.foreach_set(normal_pixels); normal.save(quality=85)
            palette=bytes(round(c*255) for rough,metal in pairs for ao in range(8) for c in (ao/7,rough,metal))
            palette+=bytes(768-len(palette))
            def chunk(kind,body): return struct.pack('>I',len(body))+kind+body+struct.pack('>I',zlib.crc32(kind+body)&0xffffffff)
            rows=b''.join(b'\0'+row.tobytes() for row in ids[::-1])
            path=TEMP/'props_orm.png'
            path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2048,2048,8,3,0,0,0))+chunk(b'PLTE',palette)+chunk(b'IDAT',zlib.compress(rows,9))+chunk(b'IEND',b''))
            images[channel]=bpy.data.images.load(str(path),check_existing=False); images[channel].colorspace_settings.name='Non-Color'
        else:
            # shortcut: high quality JPEG normals, use lossless normals if the file budget grows.
            im.file_format='JPEG'; im.filepath_raw=str(TEMP/('props_'+channel+'.jpg'))
            im.save(quality=85 if channel=='normal' else 75)
    bpy.data.objects.remove(high,do_unlink=True)
    SOURCES.clear()
    bpy.data.objects.remove(detail,do_unlink=True); DETAILS.clear()
    atlas=bpy.data.materials.new('street_atlas'); atlas.use_nodes=True
    n,l=atlas.node_tree.nodes,atlas.node_tree.links; p=n.get('Principled BSDF')
    for channel,im in images.items():
        tex=n.new('ShaderNodeTexImage'); tex.image=im
        if channel=='base': l.new(tex.outputs[0],p.inputs['Base Color'])
        elif channel=='normal':
            normal=n.new('ShaderNodeNormalMap'); l.new(tex.outputs[0],normal.inputs[1]); l.new(normal.outputs[0],p.inputs['Normal'])
        elif channel=='orm':
            sep=n.new('ShaderNodeSeparateColor'); l.new(tex.outputs[0],sep.inputs[0])
            l.new(sep.outputs[1],p.inputs['Roughness']); l.new(sep.outputs[2],p.inputs['Metallic'])
            group=bpy.data.node_groups.new('glTF Material Output','ShaderNodeTree')
            group.interface.new_socket(name='Occlusion',in_out='INPUT',socket_type='NodeSocketFloat')
            gn=n.new('ShaderNodeGroup'); gn.node_tree=group; l.new(sep.outputs[0],gn.inputs['Occlusion'])
        else: l.new(tex.outputs[0],p.inputs['Emission Color']); p.inputs['Emission Strength'].default_value=1
    # Split by the spatial build offsets, keeping a single atlas material per node.
    objects=[]
    for i,name in enumerate(SPEC):
        data=low.data.copy(); o=bpy.data.objects.new(name,data); bpy.context.collection.objects.link(o)
        import bmesh
        bm=bmesh.new(); bm.from_mesh(data)
        bmesh.ops.delete(bm,geom=[v for v in bm.verts if abs(v.co.x-i*12)>6],context='VERTS')
        for v in bm.verts: v.co.x-=i*12
        bm.to_mesh(data); bm.free()
        data.materials.clear(); data.materials.append(atlas)
        for f in data.polygons: f.material_index=0
        objects.append(o)
    bpy.data.objects.remove(low,do_unlink=True)
    # The joined object's name occupied one requested name while splitting.
    for o,name in zip(objects,SPEC): o.name=name
    return objects


def read_glb(path=OUT):
    raw=path.read_bytes(); assert raw[:4]==b'glTF' and struct.unpack_from('<I',raw,4)[0]==2
    assert struct.unpack_from('<I',raw,8)[0]==len(raw)
    length,kind=struct.unpack_from('<II',raw,12); assert kind==0x4e4f534a
    doc=json.loads(raw[20:20+length]); start=28+length
    return doc,raw[start:]


def accessor(doc,blob,index):
    a=doc['accessors'][index]; v=doc['bufferViews'][a['bufferView']]
    fmt={5126:'f',5125:'I',5123:'H',5121:'B'}[a['componentType']]
    size={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
    stride=v.get('byteStride',struct.calcsize('<'+fmt)*size)
    offset=v.get('byteOffset',0)+a.get('byteOffset',0)
    return [struct.unpack_from('<'+fmt*size,blob,offset+i*stride) for i in range(a['count'])]


def compact_candidate(path):
    if path.stat().st_size<=6_500_000: return
    d,blob=read_glb(path)
    index=d['materials'][0]['pbrMetallicRoughness']['baseColorTexture']['index']
    source=d['textures'][index]['source']; im=d['images'][source]; view=d['bufferViews'][im['bufferView']]
    start=view.get('byteOffset',0); length=view['byteLength']; end=start+(length+3)//4*4
    target=TEMP/'compact-base.jpg'; target.write_bytes(blob[start:start+length])
    image=bpy.data.images.load(str(target),check_existing=False); image.file_format='JPEG'; image.filepath_raw=str(target); image.save(quality=65)
    replacement=target.read_bytes(); bpy.data.images.remove(image)
    assert len(replacement)<length,('atlas compression did not shrink',length,len(replacement))
    padded=replacement+b'\0'*((-len(replacement))%4); delta=len(padded)-(end-start)
    blob=blob[:start]+padded+blob[end:]; view['byteLength']=len(replacement)
    for other in d['bufferViews']:
        if other.get('byteOffset',0)>start: other['byteOffset']+=delta
    d['buffers'][0]['byteLength']=len(blob)
    header=json.dumps(d,separators=(',',':')).encode(); header+=b' '*((-len(header))%4)
    raw=struct.pack('<III',0x46546c67,2,28+len(header)+len(blob))+struct.pack('<II',len(header),0x4e4f534a)+header+struct.pack('<II',len(blob),0x004e4942)+blob
    path.write_bytes(raw)


def verify(path=OUT):
    assert path.stat().st_size<=6_500_000,('file size',path.stat().st_size)
    d,blob=read_glb(path); assert not d.get('extensionsUsed'),d.get('extensionsUsed')
    assert len(d['nodes'])==10 and len(d['meshes'])==10
    assert not d.get('cameras') and not d.get('animations') and not d.get('skins')
    assert set(n['name'] for n in d['nodes'])==set(SPEC)
    assert len(d['scenes'])==1 and set(d['scenes'][0]['nodes'])==set(range(10))
    assert len(d['materials'])==1
    m=d['materials'][0]; p=m['pbrMetallicRoughness']
    slots=[p['baseColorTexture'],m['normalTexture'],p['metallicRoughnessTexture'],m['emissiveTexture']]
    assert m['occlusionTexture']['index']==slots[2]['index']
    assert len(d['images'])==4 and len(set(s['index'] for s in slots))==4
    for im in d['images']:
        assert im['mimeType'] in ['image/jpeg','image/png'] and 'uri' not in im
        v=d['bufferViews'][im['bufferView']]; image=bpy.data.images.new('verify_image',1,1)
        path=TEMP/('verify_'+str(im['bufferView'])+('.png' if im['mimeType']=='image/png' else '.jpg'))
        path.write_bytes(blob[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])
        bpy.data.images.remove(image); image=bpy.data.images.load(str(path),check_existing=False)
        assert tuple(image.size)==(2048,2048); bpy.data.images.remove(image)
    report={}
    for n in d['nodes']:
        name=n['name']; assert not n.get('children')
        assert n.get('translation',[0,0,0])==[0,0,0] and n.get('rotation',[0,0,0,1])==[0,0,0,1] and n.get('scale',[1,1,1])==[1,1,1]
        assert n.get('matrix',[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1])==[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]
        prims=d['meshes'][n['mesh']]['primitives']; assert len(prims)==1
        prim=prims[0]; assert prim.get('mode',4)==4 and prim['material']==0
        assert {'POSITION','NORMAL','TEXCOORD_0','TANGENT'}<=prim['attributes'].keys()
        indices=accessor(d,blob,prim['indices']); tris=len(indices)//3
        assert len(indices)%3==0 and 0<tris<=SPEC[name][0],(name,tris)
        pts=accessor(d,blob,prim['attributes']['POSITION'])
        assert all(math.isfinite(c) for pt in pts for c in pt)
        assert max(i[0] for i in indices)<len(pts)
        normals=accessor(d,blob,prim['attributes']['NORMAL'])
        assert all(all(math.isfinite(c) for c in v) and abs(sum(c*c for c in v)-1)<.005 for v in normals),(name,'invalid normals')
        lo=[min(v[k] for v in pts) for k in range(3)]; hi=[max(v[k] for v in pts) for k in range(3)]
        dims=[hi[k]-lo[k] for k in range(3)]
        assert all(abs(a-b)<=.04 for a,b in zip(dims,SPEC[name][1])),(name,dims,SPEC[name][1])
        assert abs(lo[1])<=.02 and abs(hi[0]+lo[0])<=.04 and abs(hi[2]+lo[2])<=.04,(name,lo,hi)
        if name.startswith('car_'):
            assert lo[0]>=-1.08 and hi[0]<=1.08 and lo[2]>=-2.08 and hi[2]<=2.08
        uvs=accessor(d,blob,prim['attributes']['TEXCOORD_0'])
        assert all(math.isfinite(c) and -.0001<=c<=1.0001 for uv in uvs for c in uv)
        tangents=accessor(d,blob,prim['attributes']['TANGENT'])
        assert all(all(math.isfinite(c) for c in t) and abs(sum(c*c for c in t[:3])-1)<.01 and abs(abs(t[3])-1)<.001 for t in tangents)
        if name.startswith('car_'):
            assert any(abs(v[1])<.003 and .65<abs(v[0])<.94 and 1.0<abs(v[2])<1.6 for v in pts),(name,'tyre contact')
            for sign in [-1,1]:
                assert any(sign*v[0]>.90 and .7<v[1]<.99 and abs(v[2])<.8 for v in pts),(name,'body collision coverage')
                assert any(sign*v[0]>.79 and .94<v[1]<1.04 and abs(v[2])<1.1 for v in pts),(name,'cabin base coverage')
        report[name]={'tris':tris,'dimensions':[round(v,3) for v in dims]}
    print('VERIFY PASS',path.stat().st_size,json.dumps(report),flush=True)
    (TEMP/'verification.json').write_text(json.dumps(report,indent=2))


def previews(round_number,clay=False):
    if not clay:
        bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
        group=bpy.data.node_groups.get('glTF Material Output')
        if group: group.name='Bake AO output'
        bpy.ops.import_scene.gltf(filepath=str(OUT))
    objects=[bpy.data.objects[name] for name in list(SPEC)[:10 if clay or round_number==3 else 3]]
    for o in bpy.context.scene.objects:
        if o.type=='MESH': o.hide_render=o not in objects
    scene=bpy.context.scene; device(); scene.cycles.samples=12 if clay else 24; scene.cycles.use_denoising=True
    scene.render.resolution_x=1600; scene.render.resolution_y=1000; scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.world.use_nodes=True
    background=scene.world.node_tree.nodes.get('Background')
    background.inputs['Color'].default_value=(.22,.25,.30,1); background.inputs['Strength'].default_value=.5
    if round_number==4:
        n=scene.world.node_tree.nodes; l=scene.world.node_tree.links
        coord=n.new('ShaderNodeTexCoord'); wave=n.new('ShaderNodeTexWave'); wave.bands_direction='X'
        wave.inputs['Scale'].default_value=5; l.new(coord.outputs['Normal'],wave.inputs['Vector'])
        ramp=n.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].position=.45; ramp.color_ramp.elements[1].position=.55
        ramp.color_ramp.elements[0].color=(.035,.035,.035,1)
        l.new(wave.outputs['Color'],ramp.inputs[0]); l.new(ramp.outputs[0],background.inputs['Color'])
        background.inputs['Strength'].default_value=1.2
    scene.view_settings.view_transform='AgX'; scene.view_settings.look='AgX - Medium High Contrast'
    scene.view_settings.exposure=-.1
    if clay:
        material('clay',(.32,.32,.32),.65)
        cp=MATS['clay'].node_tree.nodes.get('Principled BSDF')
        for socket in ['Base Color','Normal']:
            for link in list(cp.inputs[socket].links): MATS['clay'].node_tree.links.remove(link)
        cp.inputs['Base Color'].default_value=(.32,.32,.32,1)
        scene.view_layers[0].material_override=MATS['clay']
    material('studio_floor',(.22,.23,.24),.82)
    box((0,-.045,0),(2000,.08,2000),'studio_floor'); ground=PARTS.pop(); ground.name='preview_ground'
    for loc,energy,size in [((3,6,-4),1800,5),((-4,4,2),1300,4),((1,5,5),1800,3)]:
        bpy.ops.object.light_add(type='AREA',location=xyz(loc)); light=bpy.context.object
        light.data.energy=energy; light.data.shape='DISK'; light.data.size=size
        light.rotation_euler=(xyz((0,1,0))-light.location).to_track_quat('-Z','Y').to_euler()
    bpy.ops.object.camera_add(); camera=bpy.context.object; scene.camera=camera; camera.data.clip_end=5000
    folder=TEMP/('clay' if clay else 'round-'+str(round_number)); folder.mkdir(exist_ok=True)
    files=[]
    for o in objects:
        for other in objects: other.hide_render=other!=o
        dims=SPEC[o.name][1]; span=max(dims)
        front=-1 if o.name.startswith('car_') else 1
        views=[(span*1.08,span*.72,front*span*1.25),(-span*1.08,span*.65,-front*span*1.25),(span*1.8,dims[1]*.55,0),(0,1.65,front*(dims[2]/2+2))]
        for j in [3,0,2]:
            pos=views[j]
            if o.name=='car_wreck' and j==2: pos=(-pos[0],pos[1],pos[2])
            camera.location=xyz(pos); target=xyz((0,dims[1]*.47,0))
            camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
            camera.data.shift_x=0; camera.data.shift_y=0
            camera.data.type='ORTHO' if j<3 else 'PERSP'
            if j<3:
                camera.location+=(camera.location-target).normalized()*100
                # Fit projected corners with 8% margin on each side.
                inv=camera.rotation_euler.to_matrix().transposed()
                points=[inv@(o.matrix_world@v.co-target) for v in o.data.vertices]
                width=max(v.x for v in points)-min(v.x for v in points)
                height=max(v.y for v in points)-min(v.y for v in points)
                camera.data.ortho_scale=max(width/.84,height*1.6/.84)
            else:
                camera.data.lens=20 if o.name.startswith('car_') else 14 if span>2.4 else 22
                bpy.context.view_layer.update()
                from bpy_extras.object_utils import world_to_camera_view
                corners=[world_to_camera_view(scene,camera,o.matrix_world@v.co) for v in o.data.vertices]
                width=max(v.x for v in corners)-min(v.x for v in corners)
                height=max(v.y for v in corners)-min(v.y for v in corners)
                camera.data.lens*=min(.84/width,.92/height)
                bpy.context.view_layer.update()
                corners=[world_to_camera_view(scene,camera,o.matrix_world@v.co) for v in o.data.vertices]
                camera.data.shift_x=(max(v.x for v in corners)+min(v.x for v in corners))/2-.5
                camera.data.shift_y=((max(v.y for v in corners)+min(v.y for v in corners))/2-.5)/1.6
            scene.render.filepath=str(folder/(o.name+'-'+str(j)+'.png'))
            bpy.ops.render.render(write_still=True); files.append((o.name,j,scene.render.filepath))
    # Contact sheets use Blender image pixels; no imaging packages are needed.
    for group,names in [('cars',list(SPEC)[:3])]+([] if round_number!=3 else [('props',list(SPEC)[3:])]):
        w,h=1600,1000; sheet=bpy.data.images.new('sheet',w*3,h*len(names),alpha=False)
        import numpy as np  # Bundled with Blender, never installed by this script.
        pixels=np.ones((h*len(names),w*3,4),dtype=np.float32)
        for name,j,path in files:
            if name not in names: continue
            im=bpy.data.images.load(path,check_existing=False); im.scale(w,h)
            arr=np.empty(w*h*4,dtype=np.float32); im.pixels.foreach_get(arr)
            row=len(names)-1-names.index(name); col=[3,0,2].index(j); pixels[row*h:(row+1)*h,col*w:(col+1)*w]=arr.reshape(h,w,4)
            bpy.data.images.remove(im)
        sheet.pixels.foreach_set(pixels.ravel()); sheet.file_format='PNG'
        sheet.filepath_raw=str(TEMP/(('clay-' if clay else 'final-')+group+'.png')); sheet.save()
        sheet.filepath_raw=str(folder/('contact-'+group+'.png')); sheet.save()


def repair_tangents(path):
    # Sliver UV triangles export a zero tangent; any unit vector across the normal shades correctly.
    raw=bytearray(path.read_bytes()); d,_=read_glb(path); start=28+struct.unpack_from('<I',raw,12)[0]
    for m in d['meshes']:
        at=m['primitives'][0]['attributes']; n,t=[d['accessors'][at[k]] for k in ('NORMAL','TANGENT')]
        base=[start+d['bufferViews'][a['bufferView']].get('byteOffset',0)+a.get('byteOffset',0) for a in (n,t)]
        for i in range(t['count']):
            v=struct.unpack_from('<4f',raw,base[1]+i*16)
            if abs(sum(c*c for c in v[:3])-1)<.01: continue
            normal=Vector(struct.unpack_from('<3f',raw,base[0]+i*12))
            struct.pack_into('<4f',raw,base[1]+i*16,*normal.orthogonal().normalized(),1)
    path.write_bytes(raw)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify',action='store_true'); parser.add_argument('--preview-only',action='store_true')
    parser.add_argument('--clay-only',action='store_true')
    parser.add_argument('--round',type=int,choices=[1,2,3,4],default=3)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    TEMP.mkdir(parents=True,exist_ok=True); os.environ['OPTIX_CACHE_PATH']=str(TEMP/'optix-cache')
    if args.verify: verify(); return
    palette(); car_palette()
    if not args.preview_only:
        bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
        objects=[]
        builders={'lamp':lamp,'barrier':barrier,'crate':crate,'bin':bin_prop,'bench':bench,'hydrant':hydrant,'busstop':busstop}
        for name in list(SPEC):
            builders[name]() if name in builders else car(name)
            if not args.clay_only:
                raw=[]
                for part in PARTS:
                    copy=part.copy(); copy.data=part.data.copy(); bpy.context.collection.objects.link(copy); raw.append(copy)
                select(raw); bpy.ops.object.join(); detail=bpy.context.object; detail.location.x+=len(objects)*12
                DETAILS.append(detail); detail.hide_render=True
                sources=[]
                for part in PARTS:
                    source=part.copy(); source.data=part.data.copy(); bpy.context.collection.objects.link(source)
                    if part.get('bake_subdivision'):
                        mod=source.modifiers.new('High panel curvature','SUBSURF'); mod.levels=2
                    elif name.startswith('car_'):
                        mod=source.modifiers.new('High edge radii','BEVEL'); mod.width=.002; mod.segments=3
                    sources.append(source)
                select(sources); bpy.ops.object.convert(target='MESH'); bpy.ops.object.join()
                source=bpy.context.object; source.name='bake_source_'+name; source.location.x+=len(objects)*12
                SOURCES.append(source); source.hide_render=True
                for part in list(PARTS):
                    if part.get('bake_only'):
                        PARTS.remove(part); bpy.data.objects.remove(part,do_unlink=True)
            objects.append(join_prop(name))
        if args.clay_only: previews(args.round,clay=True); return
        objects=bake(objects); select(objects)
        candidate=TEMP/'candidate.glb'
        bpy.ops.export_scene.gltf(filepath=str(candidate),export_format='GLB',use_selection=True,
            export_yup=True,export_apply=True,export_animations=False,export_cameras=False,
            export_lights=False,export_extras=False,export_tangents=True,export_image_format='AUTO',
            export_jpeg_quality=85,export_draco_mesh_compression_enable=False)
        compact_candidate(candidate)
        repair_tangents(candidate)
        verify(candidate)
        candidate.replace(OUT)
    previews(args.round)


if __name__=='__main__': main()
