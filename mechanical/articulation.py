"""Machinery hinges, actuator mountings, grooved sheaves and equal-pulley open belts."""
from math import acos, atan2, cos, degrees, pi, sin, sqrt
try:
    from .components import annulus
    from .frames import X, Y, Z, add, align_y, axis_angle, cross, dot, length, mm, mv, point, scale, sub, unit
except ImportError:
    from components import annulus
    from frames import X, Y, Z, add, align_y, axis_angle, cross, dot, length, mm, mv, point, scale, sub, unit


def spindle(c, sock):
    """Local Y is the socket pin. Local Z is its positive radial reference."""
    axis = sock["world_axis"]
    basis = c.frame(sock)[1]
    for candidate in (Z, Y, X):
        direction = mv(basis, candidate)
        tangent = cross(axis, direction)
        if length(tangent) > 0.1:
            tangent = unit(tangent)
            return sock["world"], tuple(zip(tangent, axis, cross(tangent, axis)))


def geometry(c, name, sock, frame, shape, size, at, material, angle=0, collision=False, **extra):
    c.part(name, sock, shape, size, point(frame, at), mm(frame[1], axis_angle(Y, angle)),
           material, collision=collision, **extra)


def pair(c, fixed, moving, span, pin, bore):
    if fixed["body"] == moving["body"]:
        c.error("moving and fixed sockets need separate bodies")
    if bore <= pin:
        raise ValueError("pin diameter must leave running clearance inside the bore")
    h = fixed["world_axis"]
    d = sub(moving["world"], fixed["world"])
    axial = abs(dot(d,h))
    radial = length(sub(d,scale(h,dot(d,h))))
    tilt = acos(min(1.0, abs(dot(h,moving["world_axis"]))))
    # Project both ends of the bushing against the stationary pin.
    # Clearance to the flats of the 16-sided imported bushing, including pin tilt.
    fit = (bore*cos(pi/16)-pin)/2 - radial - .5*span*sin(tilt)
    if fit < -1e-7:
        c.error(f"pin fouls bore by {-fit*1000:.2f} mm")
    return axial, radial, tilt, fit


def hinge(c, p):
    fixed, moving = c.sockets("frame", "leaf")
    ff, mf = spindle(c,fixed), spindle(c,moving)
    pin, bore, od = p["pin_diameter"], p["bore_diameter"], p["barrel_diameter"]
    outer, middle, gap = p["outer_length"], p["center_length"], p["end_clearance"]
    plate, reach = p["leaf_thickness"], p["leaf_reach"]
    half_span = middle/2 + gap + outer
    pivot = middle/2 + gap + outer/2
    if od <= bore+plate*.5 or reach <= od/2:
        raise ValueError("larger barrel or longer hinge leaf required")
    axial, radial, tilt, fit = pair(c,fixed,moving,middle,pin,bore)
    if axial + od/2*sin(tilt) > gap+1e-7:
        c.error("center knuckle touches an outer knuckle")
    if p["pin_length"] < 2*half_span + 2*p["retainer_width"]:
        c.error("pin does not seat both retainers outside the knuckles")
    for name,owner,f,at,width,sign in [
        ("outer_a",fixed,ff,-pivot,outer,-1),("outer_b",fixed,ff,pivot,outer,-1),
        ("center",moving,mf,0,middle,1)]:
        geometry(c,name,owner,f,"mesh",[od,width,od],(0,at,0),"track_steel",**annulus(bore/od))
        # The leaf touches the outside of the knuckle, without spanning its bore.
        near=(od+bore)/4
        geometry(c,name+"_strap",owner,f,"box",[plate,width,reach-near],(0,at,sign*(reach+near)/2),
                 "industrial_yellow",collision=True)
    geometry(c,"crosspiece",fixed,ff,"box",[plate,2*half_span,plate],
             (0,0,-reach+plate/2),"industrial_yellow",collision=True)
    geometry(c,"pin",fixed,ff,"cylinder",[pin,p["pin_length"],pin],(0,0,0),"worn_edge")
    for name,s in [("cap_a",-1),("cap_b",1)]:
        geometry(c,name,fixed,ff,"cylinder",[bore*1.35,p["retainer_width"],bore*1.35],
                 (0,s*(p["pin_length"]+p["retainer_width"])/2,0),"graphite")
    a,b=mv(ff[1],Z),mv(mf[1],Z)
    angle=degrees(atan2(dot(fixed["world_axis"],cross(a,b)), dot(a,b)))
    if abs(angle)>p["travel_limit_deg"]+1e-6:
        c.error(f"hinge angle {angle:.2f} exceeds its travel limit")
    c.port("pivot",fixed,(0,0,0),axis=fixed["axis"])
    return dict(angle_deg=angle,axial_play=gap-axial,radial_fit=fit,pin_engagement=2*half_span)


def clevis(c,p):
    # The mating cylinder supplies its eye and working pin. Its size parameters
    # here describe that interface and the generator emits only the chassis fork.
    fixed,eye=c.sockets("mount","eye")
    f=spindle(c,fixed)
    pin,bore,ear=p["pin_diameter"],p["bore_diameter"],p["ear_thickness"]
    gap,od,eye_od=p["jaw_opening"],p["ear_diameter"],p["eye_diameter"]
    width,reach=p["eye_width"],p["backplate_distance"]
    if od<=bore or eye_od<=pin or reach<=max(od,eye_od)*.5:
        raise ValueError("cheek bore or backplate obstructs the eye")
    axial,radial,tilt,fit=pair(c,fixed,eye,width,pin,bore)
    rest = gap/2 - axial - .5*(width*cos(tilt)+eye_od*sin(tilt))
    engagement=(p["pin_length"]-gap-2*ear)/2-axial
    if rest<-1e-7:c.error(f"actuator eye fouls mounting ear by {-rest*1000:.2f} mm")
    if engagement < 0:c.error(f"working pin is {-engagement*1000:.2f} mm short of full cheek engagement")
    near=(bore+od)/4
    for name,sign in [("left",-1),("right",1)]:
        y=sign*(gap+ear)/2
        geometry(c,name+"_ear",fixed,f,"mesh",[od,ear,od],(0,y,0),"track_steel",**annulus(bore/od))
        geometry(c,name+"_web",fixed,f,"box",[od*.84,ear,reach-near],(0,y,-(near+reach)/2),
                 "industrial_yellow",collision=True)
    geometry(c,"foot",fixed,f,"box",[od*1.18,gap+2*ear,p["foot_thickness"]],
             (0,0,-reach-p["foot_thickness"]/2),"industrial_yellow",collision=True)
    c.port("mount_pin",fixed,(0,0,0),axis=fixed["axis"])
    return dict(jaw_clearance=rest,pin_protrusion=engagement,radial_fit=fit,inner_width=gap)


def grooved_rim(p):
    """Closed cross-section of the rim. Dimensions are normalized for AssetTool."""
    r=p["pitch_radius"];lip=p["flange_height"];width=p["face_width"]
    outer=r+lip
    inner=r-p["rim_depth"]
    rope=p["rope_diameter"]
    if inner<=0 or rope>=width*.95 or lip>=r*.3:
        raise ValueError("sheave groove, rim or flange dimensions do not fit")
    # Groove bottom is below the rope centerline by half its diameter.
    if inner>=r-rope/2:raise ValueError("groove cuts through the rim")
    section=[(-.5,inner),(-.5,outer),(-.40,outer),(-rope*.5/width,r),
             (-rope*.34/width,r-rope*.37), (0,r-rope*.5),
             (rope*.34/width,r-rope*.37),(rope*.5/width,r),(.40,outer),(.5,outer),(.5,inner)]
    if rope/width>.79:raise ValueError("rope does not fit the flanged opening")
    verts=[];faces=[]
    for y,rad in section:
        for j in range(32):
            a=2*pi*j/32
            verts.append([.5*rad/outer*cos(a),y,.5*rad/outer*sin(a)])
    for i in range(len(section)):
        k=(i+1)%len(section)
        for j in range(32):
            m=(j+1)%32
            a,b,d,e=32*i+j,32*i+m,32*k+j,32*k+m
            faces.extend([[a,d,e],[a,e,b]])
    return dict(vertices=verts,triangles=faces)


def sheave(c,p):
    fixed,rotor=c.sockets("block","wheel")
    f,q=spindle(c,fixed),spindle(c,rotor)
    r,w,lip=p["pitch_radius"],p["face_width"],p["flange_height"]
    shaft,bore,hub=p["shaft_diameter"],p["bearing_bore"],p["hub_diameter"]
    gap,cheek=p["side_clearance"],p["cheek_thickness"]
    if hub<=bore or hub/2>=r-p["rim_depth"]:
        raise ValueError("spoke span is incompatible with hub and rim")
    axial,radial,tilt,fit=pair(c,fixed,rotor,w,shaft,bore)
    free=gap-axial-(r+lip)*sin(tilt)
    if free < -1e-7:c.error(f"sheave flange cuts a cheek by {-free*1000:.2f} mm")
    geometry(c,"rim",rotor,q,"mesh",[2*(r+lip),w,2*(r+lip)],(0,0,0),"track_steel",**grooved_rim(p))
    geometry(c,"hub",rotor,q,"mesh",[hub,w,hub],(0,0,0),"track_steel",**annulus(bore/hub))
    inner,outer=hub*.46,r-p["rim_depth"]*.85
    for j in range(6):
        angle=60*j;radial_dir=mv(axis_angle(Y,angle),Z)
        geometry(c,"spoke"+str(j),rotor,q,"box",[p["spoke_width"],w*.48,outer-inner],
                 scale(radial_dir,(outer+inner)/2),"industrial_yellow",angle)
    for name,s in [("left",-1),("right",1)]:
        y=s*(w/2+gap+cheek/2)
        geometry(c,name+"_boss",fixed,f,"mesh",[hub,cheek,hub],(0,y,0),"graphite",**annulus(bore/hub))
        # Cheeks take bearing load into the back of the mounting block.
        near=(bore+hub)/4;far=r+lip+p["block_clearance"]
        geometry(c,name+"_cheek",fixed,f,"box",[hub*.82,cheek,far-near],(0,y,-(near+far)/2),"track_steel",collision=True)
    far=r+lip+p["block_clearance"]
    geometry(c,"heel",fixed,f,"box",[hub,w+2*(gap+cheek),cheek],
             (0,0,-far-cheek/2),"industrial_yellow",collision=True)
    geometry(c,"shaft",fixed,f,"cylinder",[shaft,w+2*(gap+1.25*cheek),shaft],(0,0,0),"worn_edge")
    c.port("axle",fixed,(0,0,0),axis=fixed["axis"])
    # Publish the pitch-circle tangencies in the stationary socket's own frame.
    radial_local=mv(tuple(zip(*c.frame(fixed)[1])),mv(f[1],X))
    for name,sign in [("line_a",-1),("line_b",1)]:
        c.port(name,fixed,scale(radial_local,sign*r),axis=mv(tuple(zip(*c.frame(fixed)[1])),mv(f[1],Z)))
    return dict(pitch_radius=r,rope_diameter=p["rope_diameter"],radial_fit=fit,cheek_clearance=free)


def belt_mesh(radius,thickness,distance):
    """One closed ribbon with separate running and return spans, on equal rollers."""
    extent=distance+2*(radius+thickness);verts=[];faces=[]
    for y,rad in [(-.5,radius+thickness),(.5,radius+thickness),(.5,radius),(-.5,radius)]:
        for start,base in [(0.,distance),(pi,0.)]:
            for j in range(17):
                a=start+pi*j/16
                verts.append([rad*cos(a)/(2*(radius+thickness)),y,
                              (base+rad*sin(a)-distance/2)/extent])
    for i in range(4):
        for j in range(34):
            a=i*34+j;b=i*34+(j+1)%34;d=((i+1)%4)*34+j;e=((i+1)%4)*34+(j+1)%34
            faces.extend([[a,d,e],[a,e,b]])
    return dict(vertices=verts,triangles=faces)


def belt(c,p):
    mount,driver,idler=c.sockets("frame","driver","idler")
    axis=driver["world_axis"];delta=sub(idler["world"],driver["world"])
    axial=dot(axis,delta);flat=sub(delta,scale(axis,axial))
    distance=length(flat);r,w,t=p["roller_radius"],p["belt_width"],p["belt_thickness"]
    if distance<=2*(r+t):raise ValueError("two pulley rims overlap")
    if p["shaft_diameter"]>=2*r:raise ValueError("shaft exceeds roller OD")
    if len({s["body"] for s in (mount,driver,idler)})!=3:c.error("both pulley bodies must rotate independently of the carrier")
    tilt=acos(min(1.,abs(dot(axis,idler["world_axis"]))))
    lateral=abs(axial)+r*sin(tilt)
    if lateral>p["face_margin"]:c.error(f"belt overhangs the pulley face by {1000*(lateral-p['face_margin']):.2f} mm")
    along=unit(flat);f=(scale(add(driver["world"],idler["world"]),.5),tuple(zip(cross(axis,along),axis,along)))
    pitch=2*distance+2*pi*(r+t/2)
    if abs(pitch-p["belt_length"])>p["length_tolerance"]:
        c.error(f"belt pitch length differs by {1000*(pitch-p['belt_length']):+.2f} mm")
    geometry(c,"loop",mount,f,"mesh",[2*(r+t),w,distance+2*(r+t)],(0,0,0),"rubber",**belt_mesh(r,t,distance))
    for label,sock in [("drive",driver),("idle",idler)]:
        q=spindle(c,sock);face=w+2*p["face_margin"];shaft=p["shaft_diameter"]
        geometry(c,label+"_roll",sock,q,"cylinder",[2*r,face,2*r],(0,0,0),"graphite",segments=32)
        geometry(c,label+"_shaft",sock,q,"cylinder",[shaft,face+2*p["bearing_width"],shaft],(0,0,0),"worn_edge")
        key_start=max(shaft*1.12,r*.48)
        if key_start>=r*.94:raise ValueError("roller face leaves no clearance for the keyed end plate")
        geometry(c,label+"_key",sock,q,"box",[r*.18,p["bearing_width"]*.3,r*.94-key_start],
                 (0,face/2+p["bearing_width"]*.15,(r*.94+key_start)/2),"industrial_yellow")
        fixed_bearing=(sock["world"],f[1])
        for side,sign in [("a",-1),("b",1)]:
            geometry(c,label+"_bearing_"+side,mount,fixed_bearing,"mesh",[2*shaft,p["bearing_width"],2*shaft],
                     (0,sign*(face+p["bearing_width"])/2,0),"track_steel",**annulus(.52))
            low,high=shaft*.8,r+t+shaft*.5
            geometry(c,label+"_foot_"+side,mount,fixed_bearing,"box",[high-low,p["bearing_width"],shaft*1.1],
                     ((high+low)/2,sign*(face+p["bearing_width"])/2,0),"industrial_yellow",collision=True)
    for side,sign in [("a",-1),("b",1)]:
        geometry(c,"rail_"+side,mount,f,"box",[shaft,p["bearing_width"]*1.4,distance+2*shaft],
                 (r+t+shaft,sign*(face+p["bearing_width"])/2,0),"industrial_yellow",collision=True)
    # Fixed-frame pitch-line tangencies for chute, guard and adjacent belt mating.
    mount_frame=c.frame(mount)
    inverse=tuple(zip(*mount_frame[1]))
    for label,sock in [("drive",driver),("idle",idler)]:
        for side,sign in [("a",1),("b",-1)]:
            tangent=add(sock["world"],scale(mv(f[1],X),sign*(r+t/2)))
            c.port(label+"_run_"+side,mount,mv(inverse,sub(tangent,mount_frame[0])),
                   axis=mv(inverse,scale(along,sign)))
    # The belt has equal drive and idler pitch diameters. Compare radial keys
    # in world space so either shaft may be authored with its axis reversed.
    da=mv(spindle(c,driver)[1],Z)
    db=mv(spindle(c,idler)[1],Z)
    phases=degrees(atan2(dot(axis,cross(da,db)),dot(da,db)))
    phase_error=(phases-p["phase_offset_deg"]+180)%360-180
    if abs(phase_error)>p["phase_tolerance_deg"]+1e-6:
        c.error(f"equal-pitch pulleys disagree by {phase_error:.2f} deg")
    return dict(center_distance=distance,pitch_length=pitch,face_clearance=p["face_margin"]-lateral,
                speed_ratio=1.,wrap_angle_deg=180.,phase_error_deg=phase_error)


GENERATORS={"knuckle-hinge":hinge,"actuator-clevis":clevis,"grooved-sheave":sheave,"two-pulley-belt":belt}
