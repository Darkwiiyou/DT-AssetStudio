"""Revision-one mechanism generators. Distances are in meters."""
from math import atan2, ceil, cos, degrees, pi, sin
try:
    from .frames import *
except ImportError:
    from frames import *


def annulus(ratio, count=16):
    vertices=[]
    for y in [-.5,.5]:
        for radius in [.5,ratio*.5]:
            for i in range(count):
                a=2*pi*i/count
                vertices.append([radius*cos(a),y,radius*sin(a)])
    triangles=[]
    for i in range(count):
        j=(i+1)%count
        for loop in [(i,i+2*count,j+2*count,j),(i+count,j+count,j+3*count,i+3*count),
                     (i,j,j+count,i+count),(i+2*count,i+3*count,j+3*count,j+2*count)]:
            a,b,c,d=loop
            triangles.extend([[a,b,c],[a,c,d]])
    return dict(vertices=vertices,triangles=triangles)


def cylinder(c,p):
    base,rod=c.sockets("base","rod")
    a,b=base["world"],rod["world"]
    delta=sub(b,a);distance=length(delta);direction=unit(delta)
    pose=align_y(direction)
    bore,diam,pin=p["bore"],p["rod_diameter"],p["pin_diameter"]
    od=p["barrel_diameter"];eye=p["eye_diameter"];base_end=p["barrel_eye_offset"];rod_end=p["rod_eye_offset"]
    if diam>=bore or bore>=od:
        c.error("rod diameter must be smaller than bore, and bore smaller than barrel OD")
    if eye<=pin*1.04 or p["pin_length"]<p["eye_width"]:
        raise ValueError("pin and eye dimensions leave no wall or pin engagement")
    tube,shaft=p["barrel_length"],p["rod_length"]
    overlap=tube+shaft-distance
    eye_skew=max(degrees(asin(min(1.,abs(dot(direction,sock["world_axis"]))))) for sock in (base,rod))
    if eye_skew>p["max_eye_skew"]+1e-6:
        c.error(f"pin axis exceeds permitted eye misalignment: {eye_skew:.2f} deg")
    metrics={"distance":distance,"extension":distance-p["closed_length"],"overlap":overlap,"eye_skew":eye_skew}
    for label,short in [("retraction past closed length",p["closed_length"]-distance),
                        ("missing stroke",distance-p["closed_length"]-p["stroke"]),
                        ("insufficient rod overlap",p["min_overlap"]-overlap),
                        ("rod bottoms against base end",overlap-(tube-base_end)),
                        ("gland reaches rod eye",tube+rod_end-distance)]:
        if short>1e-7:
            c.error(f"{label}: {short*1000:.2f} mm")
    c.part("tube",base,"mesh",[od,tube-base_end,od],add(a,scale(direction,(tube+base_end)*.5)),pose,**annulus(bore/od))
    c.part("piston",rod,"cylinder",[diam,shaft-rod_end,diam],sub(b,scale(direction,(shaft+rod_end)*.5)),pose,"worn_edge")
    gland=p["gland_length"];gland_od=p["gland_diameter"]
    if gland_od<=diam or gland>tube-base_end:raise ValueError("gland dimensions exceed available barrel or rod fits")
    c.part("gland",base,"mesh",[gland_od,gland,gland_od],add(a,scale(direction,tube-.5*gland)),pose,"graphite",**annulus(diam/gland_od))
    for prefix,sock in [("base",base),("rod",rod)]:
        rot=align_y(sock["world_axis"])
        c.part(prefix+"_eye",sock,"mesh",[eye,p["eye_width"],eye],sock["world"],rot,"track_steel",**annulus(pin*1.04/eye))
        c.part(prefix+"_pin",sock,"cylinder",[pin,p["pin_length"],pin],sock["world"],rot,"worn_edge")
    c.joint("cylinder",base=base["id"],rod=rod["id"],tube=c.name("tube"),piston=c.name("piston"),
            tube_parts=[c.name("tube"),c.name("gland"),c.name("base_eye")],piston_parts=[c.name("piston"),c.name("rod_eye")])
    return metrics


def hitch(c,p):
    mount,mate=c.sockets("mount","mate")
    a,b=mount["world"],mate["world"];pa,pb=mount["world_axis"],mate["world_axis"]
    pin,outer,plate,clearance=p["pin_diameter"],p["eye_outer_diameter"],p["eye_thickness"],p["clearance"]
    if outer<=pin*1.06:raise ValueError("eye diameter must exceed the pin plus clearance")
    eye=annulus(pin*1.05/outer)
    offset=plate+clearance
    for sign,name in [(-1,"fork_lower"),(1,"fork_upper")]:
        c.part(name,mount,"mesh",[outer,plate,outer],add(a,scale(pa,sign*offset)),align_y(pa),"track_steel",**eye)
    # Fork cheeks extend back to one load plate; the opposing tongue carries the eye.
    # A spherical drawbar bushing accommodates modest pitch inside these plate clearances.
    for sign,name in [(-1,"lower_web"),(1,"upper_web")]:
        f=c.frame(mount)
        c.part(name,mount,"box",[outer*.84,plate,outer*.90],
               add(point(f,(0,0,-outer*.66)),scale(pa,sign*offset)),f[1],"track_steel")
    mf=c.frame(mount)
    c.part("bridge",mount,"box",[outer*1.15,2*offset+plate,plate],point(mf,(0,0,-outer*1.10)),mf[1],"graphite",collision=True)
    rf=c.frame(mate)
    c.part("tongue",mate,"box",[outer*.78,plate,outer*1.4],point(rf,(0,0,outer*.92)),rf[1],"track_steel",collision=True)
    c.part("eye",mate,"mesh",[outer,plate,outer],b,align_y(pb),"track_steel",**eye)
    c.part("pin",mount,"cylinder",[pin,3.5*plate+2*clearance,pin],a,align_y(pa),"worn_edge")
    local=mv(tuple(zip(*c.frame(mount)[1])),mv(c.frame(mate)[1],Z))
    yaw=abs(degrees(atan2(local[0],local[2])))
    pitch=abs(degrees(atan2(local[1],length((local[0],local[2])))))
    tilt=acos(max(-1,min(1,abs(dot(pa,pb)))))
    swept_half_thickness=(outer*sin(tilt)+plate*cos(tilt))*.5
    if swept_half_thickness>plate*.5+clearance+1e-6:
        c.error(f"eye interferes with fork by {(swept_half_thickness-plate*.5-clearance)*1000:.1f} mm")
    gap=length(sub(a,b))
    if gap>p["tolerance"]:c.error(f"hitch eyes displaced {1000*gap:.2f} mm")
    if yaw>p["max_yaw"]+1e-6 or pitch>p["max_pitch"]+1e-6:
        c.error(f"hitch articulation {yaw:.2f} deg yaw / {pitch:.2f} deg pitch exceeds envelope")
    c.joint("hitch",mount=mount["id"],mate=mate["id"],max_yaw=p["max_yaw"],max_pitch=p["max_pitch"],pin_diameter=pin)
    return dict(separation=gap,yaw=yaw,pitch=pitch)


def drums(c,p):
    sock,=c.sockets("carrier")
    frame=c.frame(sock);width=p["width"];outer=p["outer_width"];center=p["center_width"];r=p["radius"]
    wheel_limit=p["max_wheel_width"]
    if outer>width/2 or center>width:raise ValueError("drum widths exceed intended paving width")
    if p["stagger"]<2*r:c.error("stagger leaves insufficient fore-aft cylinder clearance where drum widths overlap")
    uncovered=max(0,width-2*outer-center)
    if uncovered>1e-6:c.error(f"uncompacted center gaps total {uncovered*1000:.1f} mm")
    parts=[]
    for name,x,z,w in [("left",-(width-outer)/2,0,outer),("right",(width-outer)/2,0,outer),("center",0,-p["stagger"],center)]:
        c.part(name+"_drum",sock,"cylinder",[2*r,w,2*r],point(frame,(x,0,z)),mm(frame[1],align_y(X)),"track_steel",segments=24)
        for label,sign in [("a",-1),("b",1)]:
            c.part(name+"_bearing_"+label,sock,"cylinder",[r*.46,.07,r*.46],point(frame,(x+sign*(w/2+.035),0,z)),mm(frame[1],align_y(X)),"graphite")
            c.part(name+"_arm_"+label,sock,"box",[.06,r*1.25,r*.38],point(frame,(x+sign*(w/2+.09),r*.48,z)),frame[1])
        c.part(name+"_beam",sock,"box",[w+.22,r*.3,r*.4],point(frame,(x,r*1.15,z)),frame[1])
        count=ceil(w/wheel_limit)
        for i in range(count):
            parts.append(dict(x=x-w/2+(i+.5)*w/count,z=z,width=w/count,radius=r))
    return dict(width=width,uncovered_width=uncovered,wheel_segments=parts)


def hopper(c,p):
    hopper,gate,discharge,receiver=c.sockets("hopper","gate","discharge","receiver")
    f=c.frame(hopper);w,l,h=p["width"],p["length"],p["height"]
    rise,opening=p["slope_height"],p["outlet_width"]
    if opening>=w or rise>=h:raise ValueError("hopper throat must fit inside bin and floor rise must be below rim")
    run=(w-opening)/2
    for sign,name in [(-1,"left"),(1,"right")]:
        c.part(name+"_wall",hopper,"box",[.045,h-rise,l],point(f,(sign*(w/2+.0225),(rise+h)/2,0)),f[1],collision=True)
        rot=mm(f[1],axis_angle(Z,sign*degrees(atan2(rise,run))))
        c.part(name+"_floor",hopper,"box",[length((run,rise)),.04,l],point(f,(sign*(w+opening)/4,rise/2,0)),rot,collision=True)
    for sign,name in [(-1,"rear"),(1,"nose")]:
        cut=.22 if sign==1 else 0
        c.part(name+"_wall",hopper,"box",[w,h-cut,.045],point(f,(0,(h+cut)/2,sign*(l/2+.0225))),f[1],collision=True)
    c.part("floor_belt",hopper,"box",[opening,.065,l],point(f,(0,-.04,0)),f[1],"rubber",collision=True)
    # Gate socket is its bottom edge at the hopper outlet. Leave side clearance.
    gf=c.frame(gate)
    c.part("gate",gate,"box",[opening+.05,.26,.04],point(gf,(0,.13,0)),gf[1],"track_steel",collision=True)
    tail=point(f,(0,-.14,l/2+.03));head=discharge["world"]
    d=sub(head,tail);along=unit(d)
    x=unit(cross(Y,along));up=unit(cross(along,x));belt=tuple(zip(x,up,along))
    center=scale(add(tail,head),.5)
    c.part("transfer_belt",hopper,"box",[p["belt_width"],.075,length(d)],center,belt,"rubber",collision=True)
    for label,end in [("tail",tail),("head",head)]:
        c.part(label+"_pulley",hopper,"cylinder",[.16,p["belt_width"]+.03,.16],sub(end,scale(up,.09)),align_y(x),"graphite")
    incline=degrees(atan2(d[1],length((d[0],d[2]))))
    if abs(incline)>p["max_incline"]:c.error(f"transfer belt incline {incline:.1f} deg exceeds allowed angle")
    # Project the discharge lip vertically onto the receiver opening, with belt width at both edges.
    rf=c.frame(receiver);normal=mv(rf[1],Y)
    if normal[1]<.2:raise ValueError("receiver opening must face upward")
    margin=float("inf");drops=[]
    for sign in (-1,1):
        edge=add(head,scale(x,sign*p["belt_width"]/2));drop=dot(normal,sub(edge,rf[0]))/normal[1]
        local=mv(tuple(zip(*rf[1])),sub(sub(edge,scale(Y,drop)),rf[0]))
        margin=min(margin,p["receiver_width"]/2-abs(local[0]),p["receiver_length"]/2-abs(local[2]));drops.append(drop)
    if margin<0 or min(drops)<0 or max(drops)>p["max_drop"]:
        c.error(f"discharge misses receiver envelope: edge clearance {margin:.3f} m, drop {max(drops):.3f} m")
    if p["fill_fraction"]>1:raise ValueError("fill_fraction exceeds 1")
    vol=(w*h-(w-opening)*rise/2)*l
    lip=point(f,(0,0,l/2));gate_pos=mv(tuple(zip(*f[1])),sub(gate["world"],lip))
    if abs(gate_pos[0])>.05 or abs(gate_pos[2])>.1:
        c.error("gate socket does not line up with the hopper throat")
    return dict(interior_m3=vol,usable_m3=vol*p["fill_fraction"],capacity_kg=vol*p["fill_fraction"]*p["bulk_density"],
                gate_opening=max(0,min(.22,gate_pos[1])),receiver_clearance=margin,drop=max(drops),incline=incline)


GENERATORS={"pinned-cylinder":cylinder,"hitch":hitch,"drum-carrier":drums,"hopper-conveyor":hopper}
