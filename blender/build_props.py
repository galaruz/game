"""Street props, metres/Y-up; no external dependencies.

blender --background --factory-startup --python blender/build_props.py --
  [--verify | --preview-only] [--round 1|2|3|4] [--clay-only]
The existing GLB supplies the seven accepted meshes and their atlas region.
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

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets' / 'props.glb'
TEMP = Path(tempfile.gettempdir()) / 'wt-props-previews' / 'v2'
MATS, PARTS = {}, []
TAU = math.tau
SPEC = {'car_sedan': (10000, (2.12, 1.48, 4.12)),
        'car_taxi': (10000, (2.12, 1.62, 4.12)),
        'car_wreck': (10000, (2.12, 1.48, 4.12)),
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
    # Dedicated car finishes leave the seven accepted prop materials unchanged.
    for args in [('car_paint',(.12,.19,.24),.22,.55),('car_yellow',(.58,.43,.16),.27,.35),
                 ('car_rubber',(.034,.036,.038),.86,0),('car_glass',(.032,.052,.065),.12,.25),
                 ('car_rust',(.19,.075,.028),.87,.25),('car_lens',(.35,.40,.42),.10,.3,True),('car_alloy',(.64,.67,.69),.34,.72),('amber',(.62,.23,.025),.25,.2,True)]:
        material(*args)
    for name,color in [('car_paint',(.12,.19,.24)),('car_yellow',(.58,.43,.16)),
                       ('car_rubber',(.034,.036,.038)),('car_glass',(.032,.052,.065)),('car_alloy',(.64,.67,.69)),('car_lens',(.35,.40,.42))]:
        m=MATS[name]; n=m.node_tree.nodes; l=m.node_tree.links; p=n.get('Principled BSDF')
        for link in list(p.inputs['Base Color'].links): l.remove(link)
        p.inputs['Base Color'].default_value=(*color,1)
        bump=next(v for v in n if v.type=='BUMP'); bump.inputs['Distance'].default_value=.00008
        bump.inputs['Strength'].default_value=.12
        if name in ['car_paint','car_yellow']:
            p.inputs['Coat Weight'].default_value=.35; p.inputs['Coat Roughness'].default_value=.18
    m=MATS['car_rust']; n=m.node_tree.nodes; l=m.node_tree.links
    coord=n.new('ShaderNodeNewGeometry'); sep=n.new('ShaderNodeSeparateXYZ'); l.new(coord.outputs['Position'],sep.inputs[0])
    noise=n.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value=11; noise.inputs['Detail'].default_value=4
    l.new(coord.outputs['Position'],noise.inputs[0])
    burnt=n.new('ShaderNodeValToRGB'); burnt.color_ramp.elements[0].color=(.043,.040,.035,1); burnt.color_ramp.elements[1].color=(.22,.16,.10,1)
    l.new(noise.outputs['Fac'],burnt.inputs[0])
    ash=n.new('ShaderNodeValToRGB'); ash.color_ramp.elements[0].position=.28; ash.color_ramp.elements[0].color=(.12,.13,.12,1)
    ash.color_ramp.elements[1].position=.73; ash.color_ramp.elements[1].color=(.42,.43,.40,1); l.new(noise.outputs['Fac'],ash.inputs[0])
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
    soot=n.new('ShaderNodeMixRGB'); l.new(fire.outputs[0],soot.inputs[0]); l.new(paint.outputs[0],soot.inputs[1]); soot.inputs[2].default_value=(.034,.032,.029,1)
    l.new(soot.outputs[0],n.get('Principled BSDF').inputs['Base Color'])


def wheel(x,z,flat=False,wreck=False,taxi=False):
    cy=.32; sign=1 if x>0 else -1; sides=24
    profile=[(-.11,.19),(-.115,.25),(-.085,.303),(-.045,.32),(.045,.32),(.085,.303),(.115,.25),(.11,.19)]
    verts=[]
    for dx,r in profile:
        for j in range(sides):
            a=j*TAU/sides; y=cy+r*math.sin(a)
            if flat: y=max(0,cy+(y-cy)*.80-.064)
            verts.append((x+dx,y,z+r*math.cos(a)))
    mesh(verts,[(k*sides+j,(k+1)*sides+j,(k+1)*sides+(j+1)%sides,k*sides+(j+1)%sides)
                for k in range(len(profile)-1) for j in range(sides)],'car_rubber',True)
    face=x+sign*.108
    rod((face-sign*.035,cy,z),(face-sign*.018,cy,z),.178,'steel',24)
    line([(face,cy+.202*math.sin(j*TAU/32),z+.202*math.cos(j*TAU/32)) for j in range(33)],.012,'rust' if wreck else 'car_alloy',4)
    rod((face-sign*.02,cy,z),(face,cy,z),.063,'rust' if wreck else 'car_alloy',12)
    for j in range(8):
        a=j*TAU/8
        rod((face,cy+.065*math.sin(a),z+.065*math.cos(a)),(face,cy+.192*math.sin(a+.10),z+.192*math.cos(a+.10)),.019,'rust' if wreck else 'steel' if taxi else 'car_alloy',4)
    if taxi: rod((face,cy,z),(face+sign*.009,cy,z),.133,'car_alloy',24)
    for j in range(5):
        a=j*TAU/5; rod((face,cy+.045*math.sin(a),z+.045*math.cos(a)),(face+sign*.012,cy+.045*math.sin(a),z+.045*math.cos(a)),.009,'dark',5)
    for j in range(24):
        a=j*TAU/24
        line([(x-.06,cy+.321*math.sin(a),z+.321*math.cos(a)),(x+.06,cy+.321*math.sin(a+.05),z+.321*math.cos(a+.05))],.002,'car_rubber',3)


def car(name):
    wreck=name=='car_wreck'; taxi=name=='car_taxi'
    paint='car_rust' if wreck else 'car_yellow' if taxi else 'car_paint'
    zs=sorted(set([-2.04,-2.02,-1.96,-1.82,-1.72,-1.02,-.78,-.4,0,.4,.8,1.0,1.64,1.72,1.82,1.96,2.02,2.04,-1.07,1.09]+
        [c+.365*math.cos(j*math.pi/12) for c in [-1.28,1.28] for j in range(13)]))
    if wreck: zs=sorted(set(zs+[1.65,1.90]))
    verts=[]
    for z in zs:
        w=.95 if abs(z)<1.96 else .92 if abs(z)<2.02 else .88
        arch=.18
        for c in [-1.28,1.28]:
            d=abs(z-c)
            if d<=.365001: arch=max(arch,.32+math.sqrt(max(0,.365**2-d*d)))
        # Straight side and shoulder; broad crowned deck and near-vertical ends.
        drop=(.025 if taxi or wreck else .06)*max(0,(abs(z)-1.82)/.22)
        half=[(0,.18),(.86,.18),(.925,arch),(.95,max(.39,arch)),(.95,.79),(.95,.86),(.925,.918-drop*.5),(.85,.954-drop),(.59,.964-drop),(0,.97-drop)]
        ring=[(x*w/.95,y) for x,y in ([(-x,y) for x,y in half[:0:-1]]+half)]
        for x,y in ring:
            if wreck and abs(x)>.9 and abs(z)<.65: x-=math.copysign(.035*math.exp(-((z+.25)/.22)**2),x)
            verts.append((x,y,z))
    n=len(ring)
    faces=[(i*n+j,(i+1)*n+j,(i+1)*n+j+1,i*n+j+1) for i in range(len(zs)-1) for j in range(n-1)
           if not (wreck and -1.07<=(zs[i]+zs[i+1])/2<=1.90 and j in [0,1,16,17])]
    faces += [tuple(range(n-1,-1,-1)),tuple((len(zs)-1)*n+j for j in range(n))]
    shell=mesh(verts,faces,paint,True)
    import bmesh
    bm=bmesh.new(); bm.from_mesh(shell.data)
    bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces)); bm.to_mesh(shell.data); bm.free()
    for f in list(shell.data.polygons)[-2:]: f.use_smooth=False
    fbase=-1.07; ftop=-.81 if taxi else -.64
    rbase=1.90 if wreck else 1.09; rtop=1.65 if wreck else .84 if taxi else .66
    topx=.73 if taxi else .69; basey=.975; topy=1.415
    rv=[]
    for z in [ftop-.015,ftop+.055,rtop-.055,rtop+.015]:
        for x,y in [(-topx,topy),(-topx+.045,1.462),(0,1.48),(topx-.045,1.462),(topx,topy)]: rv.append((x,y,z))
    roof=mesh(rv,[(i*5+j,(i+1)*5+j,(i+1)*5+j+1,i*5+j+1) for i in range(3) for j in range(4)],paint,True)
    if wreck:
        roof.data.materials.append(MATS['soot'])
        for face in roof.data.polygons:
            if face.index%4 in [0,3]: face.material_index=1
    for za,direction in [(ftop,1),(rtop,-1)]:
        header=[]
        for z,ys in [(za,[1.415,1.425,1.427,1.425,1.415]),(za-direction*.015,[1.415,1.462,1.48,1.462,1.415])]:
            header.extend((x,y,z) for x,y in zip([-topx,-topx+.045,0,topx-.045,topx],ys))
        mesh(header,[(j+5,j+6,j+1,j) if direction>0 else (j,j+1,j+6,j+5) for j in range(4)],paint,True)
    def pane(points,broken=False):
        a,b,c=map(Vector,points[:3]); centre=sum(map(Vector,points),Vector())/4
        if (b-a).cross(c-a).dot(Vector((centre.x,0,centre.z)))<0: points=list(reversed(points))
        if not broken: mesh(points,[(0,1,2,3)],'car_glass')
        else:
            a,b,c,d=map(Vector,points)
            mesh([a,tuple(a*.85+b*.15),tuple(a*.60+b*.12+d*.28),tuple(a*.78+d*.22),
                  b,tuple(b*.87+a*.13),tuple(b*.80+c*.20)],[(0,1,2,3),(4,5,6)],'car_glass')
        line(points+[points[0]],.012,'car_rubber',6)
    for za,zb in [(fbase,ftop),(rbase,rtop)]:
        pts=[(-.79,basey+.012,za),(.79,basey+.012,za),(topx-.045,topy+.009,zb),(-topx+.045,topy+.009,zb)]
        pane(pts,wreck)
        for side in [-1,1]: line([(side*.817,basey,za),(side*topx,topy,zb)],.032,'soot' if wreck else paint,6)
    for side in [-1,1]:
        for za,zb,ta,tb in [(fbase+.05,-.035,ftop+.04,-.035),(.035,rbase-.05,.035,rtop-.04)]:
            pane([(side*.82,basey,za),(side*.82,basey,zb),(side*topx,topy,tb),(side*topx,topy,ta)],wreck)
        line([(side*.823,.973,0),(side*topx,1.433,0)],.032,'soot' if wreck else paint,6)
        line([(side*.823,.966,fbase),(side*.823,.966,rbase)],.014,'car_rubber',6)
        for za,zb in [(fbase,.005),(.005,1.07 if not wreck else 1.36)]:
            outline=[(za,.93),(za,.77)]
            if za<-.9:
                outline.extend((z,.334+math.sqrt(max(0,.365**2-(z+1.28)**2))) for z in [-1.05,-1.01,-.97,-.92])
                outline.append((-.86,.29))
            else: outline.append((za+.04,.29))
            if zb>.9:
                outline.append((.86,.29))
                outline.extend((z,.334+math.sqrt(max(0,.365**2-(z-1.28)**2))) for z in [.92,.97,1.01,1.05])
            else: outline.append((zb-.04,.29))
            outline.extend([(zb,.77),(zb,.93)])
            line([(side*(.927+.025*min(1,max(0,(y-.18)/.21))),y,z) for z,y in outline],.0028,'car_rubber',4)
            box((side*.957,.832,zb-.20),(.022,.025,.15),'car_alloy' if taxi else 'steel',.007)
        box((side*.95,.36,0),(.016,.035,1.65),'dark',.008)
        box((side*.94,.21,0),(.025,.055,1.75),'soot',.008)
        rod((side*.81,1.025,-.88),(side*1.005,1.035,-.92),.018,paint,8)
        box((side*1.025,1.065,-.91),(.07,.115,.20),paint,.018)
        box((side*1.063,1.067,-.88),(.004,.075,.13),'car_glass',.005)
        line([(side*.952,.73,1.58),(side*.952,.87,1.58),(side*.952,.87,1.77),(side*.952,.73,1.77),(side*.952,.73,1.58)],.0028,'car_rubber',4)
        for c in [-1.28,1.28]:
            av=[(side*x,.32+.365*math.sin(j*math.pi/20),c+.365*math.cos(j*math.pi/20)) for j in range(21) for x in [.949,.69]]
            mesh(av,[(j*2,j*2+1,j*2+3,j*2+2) for j in range(20)],'car_rubber',True)
            line([(side*.952,.32+.369*math.sin(j*math.pi/20),c+.369*math.cos(j*math.pi/20)) for j in range(21)],.009,'rust' if wreck else paint,4)
    box((0,.225,0),(1.5,.20,3.85),'soot',.025)
    def deck(x,z):
        return .973-.019*abs(x)-(.025 if taxi or wreck else .06)*max(0,(abs(z)-1.82)/.22)
    for za,zb in [(-1.94,-1.09),(1.13,1.94)] if not wreck else [(-1.94,-1.09)]:
        points=[(-.75,za),(-.75,zb),(0,zb),(.75,zb),(.75,za),(0,za),(-.75,za)]
        line([(x,deck(x,z),z) for x,z in points],.0028,'car_rubber',4)
    for side in [-1,1]:
        line([(side*x,deck(x,z),z) for x,z in [(.50,-1.90),(.53,-1.45),(.55,-1.10)]],.003,paint,5)
    for z in [-2.035,2.035]:
        sg=1 if z>0 else -1
        box((0,.39,z),(1.85,.15,.07),'car_alloy' if taxi else paint,.022)
        line([(-.86,.52,z+sg*.006),(0,.52,z+sg*.006),(.86,.52,z+sg*.006)],.003,'car_rubber',4)
        box((0,.385,z+sg*.039),(.43,.105,.008),'deadlamp' if wreck else 'white',.004)
        if z<0:
            box((0,.725 if taxi else .67,-2.048),(.65 if taxi else .86,.22 if taxi else .16,.018),'car_rubber',.009)
            for y in ([.65,.70,.75,.80] if taxi else [.62,.67,.72]): box((0,y,-2.063),(.60 if taxi else .80,.009,.008),'car_alloy' if taxi else 'steel')
            box((0,.27,-2.052),(1.05,.065,.015),'car_rubber',.006)
        for side in [-1,1]:
            cx=side*.65; width=.44; height=.19 if taxi else .145
            box((cx,.76,z+sg*.006),(width,height,.027),'car_rubber',.018)
            if z<0:
                for dx in [-.105,.085]:
                    x=cx+dx; r=.070 if taxi else .057
                    bowl=[(x,.76,z+sg*.007)]+[(x+r*math.cos(j*TAU/12),.76+r*math.sin(j*TAU/12),z+sg*.026) for j in range(12)]
                    mesh(bowl,[(0,(j+1)%12+1,j+1) for j in range(12)],'deadlamp' if wreck else 'car_alloy',True)
                    lens=[]
                    for radius,depth in [(.035,.026),(.033,.031),(.020,.038)]:
                        lens.extend((x+radius*math.cos(j*TAU/12),.76+radius*math.sin(j*TAU/12),z+sg*depth) for j in range(12))
                    lens.append((x,.76,z+sg*.040))
                    faces=[(k*12+j,k*12+(j+1)%12,(k+1)*12+(j+1)%12,(k+1)*12+j) for k in range(2) for j in range(12)]
                    faces.extend((24+j,24+(j+1)%12,36) for j in range(12))
                    mesh(lens,[tuple(reversed(f)) for f in faces],'deadlamp' if wreck else 'car_lens',True)
                line([(cx-width*.44,.76-height*.42,z+sg*.029),(cx+width*.44,.76-height*.42,z+sg*.029),(cx+width*.44,.76+height*.42,z+sg*.029),(cx-width*.44,.76+height*.42,z+sg*.029),(cx-width*.44,.76-height*.42,z+sg*.029)],.007,'deadlamp' if wreck else 'glass',5)
                box((side*.856,.76,z+sg*.028),(.037,height*.72,.005),'deadlamp' if wreck else 'amber',.004)
            else:
                for dx,mat in [(-.13,'taillight'),(0,'amber'),(.13,'headlight')]: box((cx+dx,.76,z+sg*.027),(.119,.115,.009),'deadlamp' if wreck else mat,.009)
                for y,mat in [(.735,'taillight'),(.785,'amber')]:
                    mesh([(side*.88,y-.022,2.061),(side*.944,y-.022,1.97),(side*.951,y-.022,1.79),(side*.951,y+.022,1.79),(side*.944,y+.022,1.97),(side*.88,y+.022,2.061)],[(0,1,4,5),(1,2,3,4)],'deadlamp' if wreck else mat)
    for x in [-.39,.25]:
        line([(x,1.002,fbase+.006),(x+.14,1.069,fbase+(ftop-fbase)*.16-.006)],.008,'car_rubber',5)
        line([(x+.04,1.060,fbase+(ftop-fbase)*.14-.009),(x+.36,1.112,fbase+(ftop-fbase)*.26-.009)],.009,'car_rubber',4)
    if wreck:
        box((0,.978,-1.49),(1.38,.022,.72),'soot')
        mesh([(-.73,1.015,-1.92),(.73,1.02,-1.92),(.72,1.105,-1.10),(-.72,1.075,-1.10)],[(3,2,1,0)],paint)
        for x in [-.39,.39]:
            for z in [-.35,.65]:
                box((x,.62,z),(.48,.17,.45),'soot',.04); box((x,.94,z+.17),(.46,.54,.13),'soot',.04)
        box((0,.82,-.84),(1.4,.16,.28),'soot',.025)
        for side in [-1,1]:
            for z in [-.65,.48,1.7]: rod((side*.952,.66,z),(side*.955,.66,z),.018,'soot',9)
        line([(-.78,.978,1.62),(-.73,1.42,1.13),(.73,1.42,1.13),(.78,.978,1.62)],.003,'soot',4)
    if taxi: box((0,1.55,.06),(.51,.14,.26),'white',.014)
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


def accepted_props():
    # Preserve accepted mesh/UV data and the lower 40% of every atlas channel.
    d,blob=read_glb(); m=d['materials'][0]; p=m['pbrMetallicRoughness']
    slots=[p['baseColorTexture'],m['normalTexture'],p['metallicRoughnessTexture'],m['emissiveTexture']]
    images={}
    for channel,slot in zip(['base','normal','orm','emissive'],slots):
        im=d['images'][d['textures'][slot['index']]['source']]; v=d['bufferViews'][im['bufferView']]
        path=TEMP/('accepted_'+channel+('.png' if im['mimeType']=='image/png' else '.jpg'))
        path.write_bytes(blob[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])
        image=bpy.data.images.load(str(path),check_existing=False)
        image.colorspace_settings.name='sRGB' if channel in ['base','emissive'] else 'Non-Color'
        import numpy as np
        pixels=np.empty(2048*2048*4,dtype=np.float32); image.pixels.foreach_get(pixels)
        images[channel]=pixels[:820*2048*4].copy()
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    group=bpy.data.node_groups.get('glTF Material Output')
    if group: group.name='Accepted atlas settings'
    objects=[]
    for name in SPEC:
        o=bpy.data.objects.get(name)
        if name.startswith('car_'): bpy.data.objects.remove(o,do_unlink=True)
        else: o.hide_render=True; objects.append(o)
    return objects,images


def bake(objects, accepted, old_pixels):
    # Explicit rectangles reserve 60% for cars, 40% for seven smaller props.
    for i,o in enumerate(objects):
        select([o]); bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=math.radians(67),island_margin=.008,area_weight=.5)
        bpy.ops.object.mode_set(mode='OBJECT')
        x,y,w,h=(i/3,.4,1/3,.6) if i<3 else (((i-3)%4)/4,((i-3)//4)*.2,.25,.2)
        for uv in o.data.uv_layers.active.data: uv.uv=(x+.003+uv.uv.x*(w-.006),y+.003+uv.uv.y*(h-.006))
        o.location.x=i*12
    select(objects); bpy.ops.object.join(); low=bpy.context.object
    materials=list(set(low.data.materials)); device()
    scene=bpy.context.scene; scene.render.bake.margin=5; scene.render.bake.use_selected_to_active=False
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
        scene.render.bake.use_selected_to_active=False
        scene.render.bake.cage_extrusion=.012; scene.render.bake.max_ray_distance=.025
        select([low]); bpy.context.view_layer.objects.active=low
        print('BAKE',channel,flush=True)
        bpy.ops.object.bake(type={'base':'DIFFUSE','normal':'NORMAL','orm':'EMIT','emissive':'EMIT'}[channel],pass_filter={'COLOR'})
        for m,old in saved: m.node_tree.links.new(old,m.node_tree.nodes.get('Material Output').inputs['Surface'])
        import numpy as np
        pixels=np.empty(2048*2048*4,dtype=np.float32); im.pixels.foreach_get(pixels)
        if channel=='normal':
            # Geometry carries the car curvature; packed tiny trim islands must not pollute paint normals.
            pixels.reshape(2048,2048,4)[820:]=(.5,.5,1,1)
        pixels[:820*2048*4]=old_pixels[channel]; im.pixels.foreach_set(pixels)
        if channel=='orm':
            # JPEG chroma subsampling couples AO into roughness and makes clean paint look dented.
            # shortcut: 4-bit roughness/metallic, increase precision if the atlas budget grows.
            pixels.reshape(2048,2048,4)[:,:,0]=np.round(pixels.reshape(2048,2048,4)[:,:,0]*7)/7
            pixels.reshape(2048,2048,4)[:,:,1:3]=np.round(pixels.reshape(2048,2048,4)[:,:,1:3]*15)/15
            im.pixels.foreach_set(pixels); im.file_format='PNG'; suffix='.png'
        else: im.file_format='JPEG'; suffix='.jpg'
        im.filepath_raw=str(TEMP/('props_'+channel+suffix)); im.save(quality=70 if channel in ['base','emissive'] else 80)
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
    for i,name in enumerate(list(SPEC)[:3]):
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
    for o in accepted:
        o.data.materials.clear(); o.data.materials.append(atlas)
        for f in o.data.polygons: f.material_index=0
        o.hide_render=False
    return objects+accepted


def read_glb():
    raw=OUT.read_bytes(); assert raw[:4]==b'glTF' and struct.unpack_from('<I',raw,4)[0]==2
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


def verify():
    assert OUT.stat().st_size<=5_000_000,('file size',OUT.stat().st_size)
    d,blob=read_glb(); assert not d.get('extensionsUsed'),d.get('extensionsUsed')
    assert len(d['nodes'])==10 and len(d['meshes'])==10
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
        assert all(-.0001<=c<=1.0001 for uv in uvs for c in uv)
        report[name]={'tris':tris,'dimensions':[round(v,3) for v in dims]}
    print('VERIFY PASS',OUT.stat().st_size,json.dumps(report),flush=True)
    (TEMP/'verification.json').write_text(json.dumps(report,indent=2))


def previews(round_number,clay=False):
    if not clay:
        bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
        group=bpy.data.node_groups.get('glTF Material Output')
        if group: group.name='Bake AO output'
        bpy.ops.import_scene.gltf(filepath=str(OUT))
    objects=[bpy.data.objects[name] for name in list(SPEC)[:3 if clay or round_number!=3 else 10]]
    for o in bpy.context.scene.objects:
        if o.type=='MESH': o.hide_render=o not in objects
    scene=bpy.context.scene; device(); scene.cycles.samples=12 if clay else 24; scene.cycles.use_denoising=True
    scene.render.resolution_x=1600; scene.render.resolution_y=1000; scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.world.use_nodes=True
    background=scene.world.node_tree.nodes.get('Background')
    background.inputs['Color'].default_value=(.22,.25,.30,1); background.inputs['Strength'].default_value=.5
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
        for j,pos in enumerate(views):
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
    for group,names in [('cars',list(SPEC)[:3])]+([] if clay or round_number!=3 else [('props',list(SPEC)[3:])]):
        w,h=1600,1000; sheet=bpy.data.images.new('sheet',w*2,h*len(names)*2,alpha=False)
        import numpy as np  # Bundled with Blender, never installed by this script.
        pixels=np.ones((h*len(names)*2,w*2,4),dtype=np.float32)
        for name,j,path in files:
            if name not in names: continue
            im=bpy.data.images.load(path,check_existing=False); im.scale(w,h)
            arr=np.empty(w*h*4,dtype=np.float32); im.pixels.foreach_get(arr)
            row=len(names)*2-1-(names.index(name)*2+j//2); col=j%2; pixels[row*h:(row+1)*h,col*w:(col+1)*w]=arr.reshape(h,w,4)
            bpy.data.images.remove(im)
        sheet.pixels.foreach_set(pixels.ravel()); sheet.file_format='PNG'
        sheet.filepath_raw=str(TEMP/(('clay-' if clay else 'final-')+group+'.png')); sheet.save()
        sheet.filepath_raw=str(folder/('contact-'+group+'.png')); sheet.save()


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
        accepted,old_pixels=accepted_props() if not args.clay_only else ([],{})
        objects=[]
        for name in list(SPEC)[:3]: car(name); objects.append(join_prop(name))
        if args.clay_only: previews(args.round,clay=True); return
        objects=bake(objects,accepted,old_pixels); select(objects)
        bpy.ops.export_scene.gltf(filepath=str(OUT),export_format='GLB',use_selection=True,
            export_yup=True,export_apply=True,export_animations=False,export_cameras=False,
            export_lights=False,export_extras=False,export_tangents=True,export_image_format='AUTO',
            export_jpeg_quality=85,export_draco_mesh_compression_enable=False)
        verify()
    previews(args.round)


if __name__=='__main__': main()
