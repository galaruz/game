"""Street props, metres/Y-up; no external dependencies.

blender --background --factory-startup --python blender/build_props.py --
  [--verify | --preview-only] [--round 1|2|3]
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
TEMP = Path(tempfile.gettempdir()) / 'wt-props-previews'
MATS, PARTS = {}, []
TAU = math.tau
SPEC = {'car_sedan': (7000, (2.12, 1.48, 4.12)),
        'car_taxi': (7000, (2.12, 1.62, 4.12)),
        'car_wreck': (7500, (2.12, 1.48, 4.12)),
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


def wheel(x,z,flat=False,wreck=False):
    cy=.32
    # Axial ring profile gives rounded shoulder, sidewall, tread, and rim recess.
    profile=[(-.13,.205),(-.14,.26),(-.10,.314),(-.055,.32),(.065,.32),(.12,.29),(.14,.22)]
    verts=[]; sides=24
    for dx,r in profile:
        for j in range(sides):
            a=j*TAU/sides; y=cy+r*math.sin(a)
            if flat: y=max(.015,cy+(y-cy)*.78-.064)
            verts.append((x+dx,y,z+r*math.cos(a)))
    mesh(verts,[(k*sides+j,(k+1)*sides+j,(k+1)*sides+(j+1)%sides,k*sides+(j+1)%sides)
                for k in range(len(profile)-1) for j in range(sides)],'rubber',True)
    sign=1 if x>0 else -1; face=x+sign*.135
    rod((face-sign*.025,cy,z),(face,cy,z),.202,'dark',24)
    line([(face+sign*.012,cy+.204*math.sin(j*TAU/24),z+.204*math.cos(j*TAU/24)) for j in range(25)],.012,'steel' if wreck else 'chrome',4)
    rod((face,cy,z),(face+sign*.007,cy,z),.062,'rust' if wreck else 'chrome',10)
    for j in range(8):
        a=j*TAU/8; b=a+.15
        rod((face+sign*.01,cy+.063*math.sin(a),z+.063*math.cos(a)),
            (face+sign*.01,cy+.193*math.sin(b),z+.193*math.cos(b)),.022,'steel' if wreck else 'chrome',4)
    # Raised tread sipes wrap over the crown.
    for j in range(24):
        a=j*TAU/24
        line([(x-.065,cy+.321*math.sin(a),z+.321*math.cos(a)),
              (x+.065,cy+.321*math.sin(a+.055),z+.321*math.cos(a+.055))],.005,'dark',3)


def car(name):
    wreck=name=='car_wreck'; taxi=name=='car_taxi'; paint='rust' if wreck else 'yellow' if taxi else 'paint'
    # Longitudinal curved body rings. Lower side boundary follows real wheel openings.
    zs=sorted(set([-2.06,-1.98,-1.80,-.85,0,.8,1.8,1.98,2.06]+([-.55,-.40,-.28,-.15,.15,.3,.55] if wreck else [])+
        [c+v for c in [-1.28,1.28] for v in [-.39,-.34,-.23,0,.23,.34,.39]]))
    verts=[]
    for z in zs:
        width=.95-(.095 if abs(z)>1.98 else .025 if abs(z)>1.8 else 0)
        top=.965 if abs(z)<1.7 else .90 if abs(z)<1.98 else .82
        arch=.19
        for c in [-1.28,1.28]:
            d=abs(z-c)
            if d<.39: arch=max(arch,.32+math.sqrt(max(0,.39**2-d*d)))
        ring=[(-width*.92,arch),(-width, max(.70,arch+.015)),(-width*.97,top-.055),
              (-width*.73,top+.005),(0,top+.035),(width*.73,top+.005),
              (width*.97,top-.055),(width,max(.70,arch+.015)),(width*.92,arch)]
        for x,y in ring:
            if wreck:
                y+=.013*math.sin(z*13+x*8)
                if abs(x)>.8: x-=math.copysign(.055*math.exp(-((z+.28)/.16)**2),x)
            verts.append((x,y,z))
    faces=[(i*9+j,(i+1)*9+j,(i+1)*9+j+1,i*9+j+1) for i in range(len(zs)-1) for j in range(8)]
    faces.extend([tuple(range(9)),tuple((len(zs)-1)*9+j for j in range(8,-1,-1))])
    shell=mesh(verts,faces,paint,True)
    for f in list(shell.data.polygons)[-2:]: f.use_smooth=False
    box((0,.25,0),(1.54,.26,3.9),'soot' if wreck else 'dark',.025)
    # Sculpted roof/cabin: cross-sections crown both the roof and the shoulder.
    rings=[(-1.03,.79,.94),(-.62,.69,1.38),(-.48,.68,1.45),(.52,.68,1.45),(.70,.72,1.38),(1.10,.8,.95)]
    if wreck: rings=[(-1.03,.79,.94),(-.62,.69,1.38),(-.48,.68,1.45),(.52,.68,1.45),(1.22,.72,1.38),(1.63,.8,.95)]
    if taxi: rings=[(-1.03,.79,.94),(-.72,.70,1.40),(-.58,.69,1.45),(.68,.69,1.45),(.83,.72,1.39),(1.11,.8,.95)]
    roofverts=[]
    for z,w,h in rings:
        roofverts.extend([(-w,h-.035,z),(-w*.72,h+.005,z),(0,h+.03,z),(w*.72,h+.005,z),(w,h-.035,z)])
    mesh(roofverts,[(i*5+j,(i+1)*5+j,(i+1)*5+j+1,i*5+j+1) for i in range(5) for j in range(4)],'soot' if wreck else paint,True)
    # Sloped windscreen and rear window, framed by metal pillars.
    for front,aa,bb in [(True,rings[0],rings[1]),(False,rings[-1],rings[-2])]:
        za,wa,ha=aa; zb,wb,hb=bb
        corners=[(-wa+.065,ha+.017,za), (wa-.065,ha+.017,za), (wb-.065,hb-.012,zb),(-wb+.065,hb-.012,zb)]
        if not wreck: mesh(corners,[(3,2,1,0) if front else (0,1,2,3)],'glass')
        else:
            mesh([corners[0],corners[1],tuple((Vector(corners[1])+Vector(corners[2]))*.5),tuple((Vector(corners[0])+Vector(corners[3]))*.5)],[(3,2,1,0) if front else (0,1,2,3)],'glass')
        for a,b in [(corners[0],corners[3]),(corners[1],corners[2])]: line([a,b],.029,paint,5)
    for s in [-1,1]:
        # Split windows, thin rubber weather seals, B pillar.
        for z1,z2 in [(-.94,-.02),(.045,1.43 if wreck else 1.0)]:
            top1=-.57 if z1<0 else .045; top2=-.02 if z1<0 else 1.18 if wreck else .66
            pts=[(s*.805,.974,z1),(s*.805,.974,z2),(s*.695,1.395,top2),(s*.695,1.395,top1)]
            if not wreck: mesh(pts,[(3,2,1,0) if s>0 else (0,1,2,3)],'glass')
            line(pts+[pts[0]],.012,'dark',4)
        rod((s*.81,.96,.012),(s*.70,1.42,.012),.034,paint,5)
        # Door perimeter and inset handles read in profile.
        for z1,z2 in [(-1.02,.015),(.035,1.10)]:
            line([(s*.943,.78,z1),(s*.946,.39,z1+.04),(s*.946,.34,z2-.04),(s*.943,.78,z2)],.006,'dark',3)
            box((s*.955,.824,z2-.18),(.027,.035,.17),'chrome' if taxi else 'steel',.006)
        box((s*.94,.30,0),(.025,.07,1.8),'soot' if wreck else 'dark',.006)
        rod((s*.78,1.04,-.84),(s*1.005,1.07,-.88),.022,paint,6)
        box((s*1.025,1.09,-.90),(.07,.13,.23),paint,.025)
        box((s*1.063,1.09,-.875),(.006,.085,.155),'glass',.003)
    # Bumpers, grille, inner lamp reflectors, number plates, front/rear seams.
    for z in [-2.015,2.015]:
        end=math.copysign(2.065,z)
        box((0,.40,math.copysign(2.02,z)),(1.79,.17,.085),'soot' if wreck else paint,.025)
        if z<0:
            box((0,.64,end),(.67,.16,.018),'dark',.015)
            for y in [.59,.64,.69]: box((0,y,end+math.copysign(.01,z)),(.62,.012,.008),'steel')
        else: box((0,.68,end),(.9,.05,.012),'steel',.008)
        box((0,.395,end),(.43,.10,.012),'deadlamp' if wreck else 'white',.008)
        for s in [-1,1]:
            box((s*.63,.76,end),(.43,.16,.015),'chrome',.028)
            for xx in [-.12,0,.12]:
                box((s*.63+xx,.76,end+math.copysign(.008,z)),(.103,.115,.009),
                    'deadlamp' if wreck else 'glass' if z<0 else 'taillight',.02)
            if z<0:
                if not wreck: box((s*.63,.815,-2.077),(.35,.012,.004),'headlight')
                for dx in [-.095,.07]:
                    rod((s*.63+dx,.76,-2.077),(s*.63+dx,.76,-2.079),.04,'deadlamp' if wreck else 'glass',10)
                    rod((s*.63+dx,.76,-2.079),(s*.63+dx,.76,-2.0795),.023,'deadlamp' if wreck else 'headlight',10)
        if z<0:
            box((0,.35,-2.066),(1.15,.07,.012),'dark',.012)
            for x in [-.48,-.24,0,.24,.48]: box((x,.35,-2.075),(.016,.07,.005),'steel')
    for x in [-.38,.24]: line([(x,.99,-1.01),(x+.21,1.07,-.90),(x+.35,1.13,-.83)],.009,'dark',4)
    # Hood/trunk shut lines; wreck hood has an actual raised edge and cavity.
    line([(-.72,.965,-1.74),(-.74,.991,-1.02),(.74,.991,-1.02),(.72,.965,-1.74)],.006,'dark',3)
    if wreck:
        box((0,.98,-1.46),(1.28,.024,.68),'soot')
        mesh([(-.71,1.02,-1.85),(.71,1.01,-1.85),(.70,1.13,-1.08),(-.70,1.08,-1.08)],[(3,2,1,0)],'rust')
        for x in [-.4,.4]:
            for z in [-.35,.57]:
                box((x,.62,z),(.49,.17,.46),'soot',.04)
                box((x,.89,z+.15),(.46,.48,.13),'soot',.04)
        for s in [-1,1]:
            for z in [-.6,.4,1.65]:
                rod((s*.95,.63,z),(s*.962,.63,z),.019,'soot',7)
    if taxi: box((0,1.55,.02),(.51,.14,.26),'white',.025)
    for x in [-.835,.835]:
        for z in [-1.28,1.28]:
            wheel(x,z,wreck and x<0 and z>0,wreck)
            s=1 if x>0 else -1
            verts=[(s*xx,.32+.391*math.sin(j*math.pi/12),z+.391*math.cos(j*math.pi/12))
                   for j in range(13) for xx in [.935,.72]]
            faces=[(j*2,j*2+1,j*2+3,j*2+2) for j in range(12)]
            mesh(verts,[tuple(reversed(f)) if s<0 else f for f in faces],'dark',True)
            line([(s*.948,.32+.394*math.sin(j*math.pi/12),z+.394*math.cos(j*math.pi/12)) for j in range(13)],.008,paint,3)
    for s in [-1,1]:
        for z in [-1,1]:
            pts=[(s*x,y,z*zz) for x,zz in [(.862,2.066),(.954,1.981),(.954,1.82)] for y in ([.77,.79] if z<0 else [.725,.795])]
            faces=[(0,1,3,2),(2,3,5,4)]
            mesh(pts,[f if s*z<0 else tuple(reversed(f)) for f in faces],'deadlamp' if wreck else 'headlight' if z<0 else 'taillight')
    line([(.947,.74,1.48),(.947,.86,1.48),(.947,.86,1.66),(.947,.74,1.66),(.947,.74,1.48)],.005,'dark',3)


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
    high=low.copy(); high.data=low.data.copy(); bpy.context.collection.objects.link(high)
    select([high])
    bevel=high.modifiers.new('Bake bevels','BEVEL'); bevel.width=.004; bevel.segments=3
    bevel.limit_method='ANGLE'; bevel.angle_limit=.65
    bpy.ops.object.modifier_apply(modifier=bevel.name)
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
                    ao=n.new('ShaderNodeAmbientOcclusion'); ao.inputs['Distance'].default_value=.22; ao.samples=8
                    c=n.new('ShaderNodeCombineColor'); c.mode='RGB'; l.new(ao.outputs['AO'],c.inputs[0])
                    c.inputs[1].default_value=m['rough']; c.inputs[2].default_value=m['metal']; l.new(c.outputs[0],emit.inputs[0])
                else:
                    p=n.get('Principled BSDF'); emit.inputs[0].default_value=p.inputs['Emission Color'].default_value if m['glow'] else (0,0,0,1)
                    emit.inputs[1].default_value=.3
                l.new(emit.outputs[0],out.inputs['Surface'])
        high.hide_render=channel!='normal'
        scene.render.bake.use_selected_to_active=channel=='normal'
        scene.render.bake.cage_extrusion=.012; scene.render.bake.max_ray_distance=.025
        select([low,high] if channel=='normal' else [low]); bpy.context.view_layer.objects.active=low
        print('BAKE',channel,flush=True)
        bpy.ops.object.bake(type={'base':'DIFFUSE','normal':'NORMAL','orm':'EMIT','emissive':'EMIT'}[channel],pass_filter={'COLOR'})
        for m,old in saved: m.node_tree.links.new(old,m.node_tree.nodes.get('Material Output').inputs['Surface'])
        im.filepath_raw=str(TEMP/('props_'+channel+'.jpg')); im.file_format='JPEG'
        im.save(quality=68)
    bpy.data.objects.remove(high,do_unlink=True)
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
    assert OUT.stat().st_size<=4_000_000,('file size',OUT.stat().st_size)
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


def previews(round_number):
    bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
    # Importer creates a larger settings group; do not reuse the bake-only AO group.
    group=bpy.data.node_groups.get('glTF Material Output')
    if group: group.name='Bake AO output'
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    objects=[bpy.data.objects[name] for name in SPEC]
    scene=bpy.context.scene; device(); scene.cycles.samples=48; scene.cycles.use_denoising=True
    scene.render.resolution_x=640; scene.render.resolution_y=480; scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.world.use_nodes=True
    background=scene.world.node_tree.nodes.get('Background')
    background.inputs['Color'].default_value=(.22,.25,.30,1); background.inputs['Strength'].default_value=.5
    scene.view_settings.view_transform='AgX'; scene.view_settings.look='AgX - Medium High Contrast'
    scene.view_settings.exposure=-.6
    material('studio_floor',(.22,.23,.24),.82)
    box((0,-.045,0),(200,.08,200),'studio_floor'); ground=PARTS.pop(); ground.name='preview_ground'
    for loc,energy,size in [((3,6,-4),1800,5),((-4,4,2),1300,4),((1,5,5),1800,3)]:
        bpy.ops.object.light_add(type='AREA',location=xyz(loc)); light=bpy.context.object
        light.data.energy=energy; light.data.shape='DISK'; light.data.size=size
        light.rotation_euler=(xyz((0,1,0))-light.location).to_track_quat('-Z','Y').to_euler()
    bpy.ops.object.camera_add(); camera=bpy.context.object; scene.camera=camera
    folder=TEMP/('round-'+str(round_number)); folder.mkdir(exist_ok=True)
    files=[]
    for o in objects:
        for other in objects: other.hide_render=other!=o
        dims=SPEC[o.name][1]; span=max(dims)
        front=-1 if o.name.startswith('car_') else 1
        views=[(span*1.08,span*.72,front*span*1.25),(-span*1.08,span*.65,-front*span*1.25),(span*1.8,span*.38,0),(0,1.65,front*(dims[2]/2+2))]
        for j,pos in enumerate(views):
            camera.location=xyz(pos); target=xyz((0,dims[1]*.47,0))
            camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
            camera.data.lens=34 if j<3 else 14 if span>2.4 else 22
            scene.render.filepath=str(folder/(o.name+'-'+str(j)+'.png'))
            bpy.ops.render.render(write_still=True); files.append((o.name,j,scene.render.filepath))
    # Contact sheets use Blender image pixels; no imaging packages are needed.
    for group,names in [('cars',list(SPEC)[:3]),('props',list(SPEC)[3:])]:
        w,h=320,240; sheet=bpy.data.images.new('sheet',w*4,h*len(names),alpha=False)
        import numpy as np  # Bundled with Blender, never installed by this script.
        pixels=np.ones((h*len(names),w*4,4),dtype=np.float32)
        for name,j,path in files:
            if name not in names: continue
            im=bpy.data.images.load(path,check_existing=False); im.scale(w,h)
            arr=np.empty(w*h*4,dtype=np.float32); im.pixels.foreach_get(arr)
            row=len(names)-1-names.index(name); pixels[row*h:(row+1)*h,j*w:(j+1)*w]=arr.reshape(h,w,4)
            bpy.data.images.remove(im)
        sheet.pixels.foreach_set(pixels.ravel()); sheet.file_format='PNG'
        sheet.filepath_raw=str(TEMP/('final-'+group+'.png')); sheet.save()
        sheet.filepath_raw=str(folder/('contact-'+group+'.png')); sheet.save()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify',action='store_true'); parser.add_argument('--preview-only',action='store_true')
    parser.add_argument('--round',type=int,choices=[1,2,3],default=1)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    TEMP.mkdir(exist_ok=True); os.environ['OPTIX_CACHE_PATH']=str(TEMP/'optix-cache')
    if args.verify: verify(); return
    palette()
    if not args.preview_only:
        bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
        objects=[]
        builders=[lambda:car('car_sedan'),lambda:car('car_taxi'),lambda:car('car_wreck'),lamp,barrier,crate,bin_prop,bench,hydrant,busstop]
        for name,builder in zip(SPEC,builders): builder(); objects.append(join_prop(name))
        objects=bake(objects); select(objects)
        bpy.ops.export_scene.gltf(filepath=str(OUT),export_format='GLB',use_selection=True,
            export_yup=True,export_apply=True,export_animations=False,export_cameras=False,
            export_lights=False,export_extras=False,export_tangents=True,export_image_format='JPEG',
            export_jpeg_quality=65,export_draco_mesh_compression_enable=False)
        verify()
    previews(args.round)


if __name__=='__main__': main()
