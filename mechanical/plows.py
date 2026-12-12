"""Road-maintenance plows. Contact distances refer to the assembly ground plane, Y=0."""
from math import atan2, cos, degrees, pi, sin
try:
    from .frames import *
    from .components import annulus
except ImportError:
    from frames import *
    from components import annulus


def member(c, key, socket, a, b, width, depth, material="graphite", collision=False):
    frame=c.frame(socket)
    d=sub(b,a)
    # Local Y runs along the member; local X follows the transverse direction where possible.
    y=unit(d)
    side=Z if abs(dot(y,X))>.98 else X
    z=unit(cross(side,y));basis=tuple(zip(cross(y,z),y,z))
    c.part(key,socket,"box",[width,length(d),depth],point(frame,scale(add(a,b),.5)),mm(frame[1],basis),material,collision)


def box(c, key, socket, pos, size, material, collision=False):
    frame=c.frame(socket)
    c.part(key,socket,"box",size,point(frame,pos),frame[1],material,collision)


def pin(c, key, socket, pos, axis, diameter, span):
    frame=c.frame(socket)
    c.part(key,socket,"cylinder",[diameter,span,diameter],point(frame,pos),
           mm(frame[1],align_y(axis)),"worn_edge",segments=12)


def fork(c, key, sock, pivot):
    # The yaw cylinder eyes swing between horizontal, bored clevis plates.
    frame=c.frame(sock)
    c.port(key+"_port",sock,pivot,Y)
    for suffix,d in [("a",-.034),("b",.034)]:
        p=add(pivot,(0,d,0))
        c.part(key+"_"+suffix,sock,"mesh",[.082,.018,.082],point(frame,p),frame[1],
               "graphite",False,**annulus(.031/.082))


def planar_angle(frame, relative, kind):
    f=mv(tuple(zip(*frame[1])),mv(relative[1],Z))
    return degrees(atan2(f[0],f[2]) if kind=="yaw" else atan2(-f[1],f[2]))


def anchor(c, first, second, offset=(0,0,0)):
    a=point(c.frame(first),offset)
    error=length(sub(a,second["world"]))
    if error>.002:
        c.error(f"{first['id']} / {second['id']} pivot centers differ by {1000*error:.1f} mm")


def roll_face(c, key, sock, lo, hi, p, front):
    """Fabricated rolled plate approximated by eight tangent facets, with an independent wear bar."""
    frame=c.frame(sock); width=hi-lo; mid=(hi+lo)/2
    height=p["height"]; edge=p["edge_height"]; pivot=p["pivot_height"]; sag=p["curvature"]
    if pivot>=height or edge>=.5*height:
        raise ValueError("cutting edge and pivot must fit the moldboard height")
    tip=-pivot
    def profile(t):
        return (tip+edge+t*(height-edge),front-.02-4*sag*t*(1-t))
    box(c,key+"edge",sock,(mid,tip+edge/2,front),(width,edge,p["edge_thickness"]),"worn_edge",True)
    # Back the proxy away from the leading face so the visible steel remains the working datum.
    cap=max(.02,p["edge_thickness"])
    c.out["asset"]["parts"][-1]["collision_proxy"]={"size":[width,edge,cap],"offset":[0,0,(p["edge_thickness"]-cap)*.5]}
    # These individually oriented collision plates follow the concave working face.
    for i in range(8):
        y0,z0=profile(i/8);y1,z1=profile((i+1)/8)
        member(c,key+f"skin{i}",sock,(mid,y0,z0),(mid,y1,z1),width,p["plate"],"industrial_yellow",True)
        skin=c.out["asset"]["parts"][-1]
        cap=max(.02,p["plate"])
        skin["collision_proxy"]={"size":[*skin["size"][:2],cap],"offset":[0,0,(p["plate"]-cap)*.5]}
    # Welded curved stiffeners follow the back of the sheet at every moldboard station.
    rib_span=.09
    section=[]
    for j in range(9):
        y,z=profile(j/8)
        for x,d in [(-.016,0),(.016,0),(.016,-rib_span),(-.016,-rib_span)]:
            section.append((x,y,z-p["plate"]*.5+d))
    minv=tuple(min(vals) for vals in zip(*section));maxv=tuple(max(vals) for vals in zip(*section))
    center=scale(add(minv,maxv),.5);extents=sub(maxv,minv)
    verts=[[(v-origin)/span for v,origin,span in zip(vertex,center,extents)] for vertex in section]
    faces=[[0,1,2],[0,2,3],[32,34,33],[32,35,34]]
    for j in range(8):
        for k in range(4):
            a=4*j+k;b=4*j+(k+1)%4
            faces.extend([[a,b+4,b],[a,a+4,b+4]])
    count=max(2,round(width/.37))
    for i in range(count):
        x=lo+(i+.5)*width/count
        pin(c,key+f"bolt{i}",sock,(x,tip+.62*edge,front+.009),Z,.022,.036)
        c.part(key+f"rib{i}",sock,"mesh",extents,point(frame,add((x,0,0),center)),frame[1],
               "graphite",False,vertices=verts,triangles=faces)
    box(c,key+"rail",sock,(mid,tip+height-.04,front-.09),(width,.06,.08),"graphite")
    c.port(key+"edge_left",sock,(lo,tip,front),X)
    c.port(key+"edge_right",sock,(hi,tip,front),X)
    return point(frame,(lo,tip,front)),point(frame,(hi,tip,front))


def trip_spring(c,key,owner,a,b,diameter):
    """Open-ended helix, rendered as a continuous hexagonal wire between spring seats."""
    axis=unit(sub(b,a));basis=align_y(axis);mid=scale(add(a,b),.5)
    span=length(sub(b,a)); radius=diameter*.5; wire=diameter*.065
    if span < .14:
        c.error(f"{key} spring seats collapse to {span:.3f} m")
    n=72;k=6;verts=[];tris=[]
    size=[2*(radius+wire),span+2*wire,2*(radius+wire)]
    for i in range(n+1):
        t=i/n;ang=2*pi*6*t
        for j in range(k):
            beta=2*pi*j/k
            r=radius+wire*cos(beta)
            verts.append([r*cos(ang)/size[0],((t-.5)*span+wire*sin(beta))/size[1],r*sin(ang)/size[2]])
    for i in range(n):
        for j in range(k):
            v=i*k+j; nxt=i*k+(j+1)%k
            tris.extend([[v,nxt,nxt+k],[v,nxt+k,v+k]])
    for start,sign in [(0,1),(n*k,-1)]:
        for i in range(1,k-1):
            tri=[start,start+i,start+i+1]
            tris.append(tri if sign>0 else tri[::-1])
    c.part(key,owner,"mesh",size,mid,basis,"track_steel",False,vertices=verts,triangles=tris)


def straight(c,p):
    carrier,turn,blade=c.sockets("carrier","turntable","blade")
    reach=p["trip_offset"]
    anchor(c,carrier,turn);anchor(c,turn,blade,(0,0,reach))
    w=p["width"]
    # A-frame carries the vertical kingpin load back to two vehicle mounting lugs.
    for side,s in [("l",-1),("r",1)]:
        member(c,side+"_draw",carrier,(s*.46,0,-.83),(s*.055,0,0),.08,.11)
        pin(c,side+"_hitch",carrier,(s*.46,0,-.83),X,.047,.14)
    box(c,"crossbar",carrier,(0,0,-.83),(1.05,.14,.12),"graphite",True)
    pin(c,"kingpin",carrier,(0,0,0),Y,.09,.19)
    box(c,"sector",turn,(0,0,reach*.49),(w*.41,.085,reach*.98),"graphite",True)
    for side,s in [("l",-1),("r",1)]:
        x=s*w*.19
        fork(c,side+"_rear_lug",carrier,(s*.43,.09,-.78))
        fork(c,side+"_sector_lug",turn,(s*.46,.09,.1))
        pin(c,side+"_trip_pin",turn,(x,0,reach),X,.055,.21)
        box(c,side+"_carrier_ear",turn,(x+.08,0,reach-.032),(.025,.095,.15),"graphite")
        box(c,side+"_blade_ear",blade,(x,0,-.042),(.068,.10,.13),"track_steel")
        a=(x,.13,reach-.21);b=(x,p["height"]*.52,-.11)
        pb=point(c.frame(blade),b);pa=point(c.frame(turn),a)
        pin(c,side+"_low_anchor",turn,a,X,.035,.15)
        pin(c,side+"_high_anchor",blade,b,X,.035,.15)
        trip_spring(c,side+"_spring",turn,pa,pb,.067)
    left,right=roll_face(c,"",blade,-w/2,w/2,p,.14)
    yaw=planar_angle(c.frame(carrier),c.frame(turn),"yaw")
    trip=planar_angle(c.frame(turn),c.frame(blade),"pitch")
    if abs(yaw)>p["max_yaw"]+1e-6 or not -.001<=trip<=p["max_trip"]+.001:
        c.error(f"blade travel outside stops: yaw {yaw:.2f} deg, trip {trip:.2f} deg")
    pieces={f["id"]:f for f in c.out["asset"]["parts"]}
    clearance=min(projection_gap(pieces[c.name("crossbar")],pieces[c.name(key)]) for key in ["edge"]+[f"skin{i}" for i in range(8)])
    if clearance<.025:c.error(f"blade approaches rear carrier crossbar to {clearance:.3f} m")
    return dict(projected_cut_width=abs(right[0]-left[0]),cutting_ends=[left,right],edge_height=min(left[1],right[1]),
                carrier_clearance=clearance,yaw_deg=yaw,trip_deg=trip)


def vplow(c,p):
    carrier,left,right=c.sockets("carrier","left","right")
    w=p["width"]; relief=p["root_relief"]
    if not .02<=relief<w/5:raise ValueError("wing root relief must fit between center knuckle and wing tip")
    box(c,"push_beam",carrier,(0,0,-.93),(.71,.12,.15),"graphite",True)
    member(c,"left_draw",carrier,(-.28,0,-.93),(0,0,0),.1,.1)
    member(c,"right_draw",carrier,(.28,0,-.93),(0,0,0),.1,.1)
    pin(c,"kingpin",carrier,(0,.11,0),Y,.052,.54)
    tips=[]; angles=[]
    for side,sock,s in [("l",left,-1),("r",right,1)]:
        anchor(c,carrier,sock)
        angle=planar_angle(c.frame(carrier),c.frame(sock),"yaw")
        if abs(angle)>p["max_yaw"]+.001:c.error(f"{side} wing exceeds stop at {angle:.2f} degrees")
        angles.append(angle)
        fork(c,side+"_rear_lug",carrier,(s*.28,.09,-.93))
        fork(c,side+"_wing_lug",sock,(s*.45,.09,-.10))
        ends=roll_face(c,side+"_",sock,*sorted((s*relief,s*w/2)),p,.065)
        tips.append(ends[0 if s<0 else 1])
        # Interleaved hinge sleeves are on the same centerline, at alternating elevations.
        for k in range(2):
            y=-.07+(k*2+(s>0))*.105
            frame=c.frame(sock)
            c.part(side+f"_knuckle{k}",sock,"mesh",[.094,.097,.094],point(frame,(0,y,0)),frame[1],
                   "track_steel",False,**annulus(.055/.094))
            member(c,side+f"_strap{k}",sock,(0,y,0),(s*(relief+.15),y,-.06),.042,.061)
    box(c,"center_guard",carrier,(0,-p["pivot_height"]+.047,.032),(2.2*relief,.094,.045),"worn_edge",True)
    pieces={part["id"]:part for part in c.out["asset"]["parts"]}
    gaps=[]
    for i in ["edge"]+[f"skin{k}" for k in range(8)]:
        for j in ["edge"]+[f"skin{k}" for k in range(8)]:
            gaps.append(projection_gap(pieces[c.name("l_"+i)],pieces[c.name("r_"+j)]))
    if min(gaps)<.003:c.error(f"left/right wing working faces intersect or lack running clearance ({min(gaps):.4f} m)")
    return dict(wing_angles_deg=angles,cutting_ends=tips,projected_cut_width=abs(tips[1][0]-tips[0][0]),
                wing_clearance=min(gaps),edge_height=min(v[1] for v in tips))


def scarifier(c,p):
    carrier,beam=c.sockets("carrier","beam")
    anchor(c,carrier,beam)
    n=p["shanks"];w=p["width"];r=p["reach"];length_=p["shank_length"]
    if n<1 or int(n)!=n or n>12:raise ValueError("select one through twelve equally spaced scarifier shanks")
    n=int(n);spacing=w/n
    if spacing<p["shank_width"]+.09:raise ValueError("shank sockets overlap laterally")
    # Carrier hinge is forward of the beam. Twin side plates carry the toolbar torque into it.
    for side,s in [("l",-1),("r",1)]:
        pin(c,side+"_lift_pin",carrier,(s*w*.27,0,0),X,.059,.15)
        member(c,side+"_arm",beam,(s*w*.27,0,0),(s*w*.27,-.072,-r),.072,.10)
        box(c,side+"_mount",carrier,(s*w*.27,.04,.035),(.086,.17,.13),"graphite",True)
    box(c,"toolbar",beam,(0,-.06,-r),(w,.135,.15),"industrial_yellow",True)
    tips=[]
    for j in range(n):
        x=(j+.5-n*.5)*spacing; key=f"s{j}_"
        box(c,key+"socket",beam,(x,-.12,-r-.095),(p["shank_width"]+.048,.18,.10),"graphite",True)
        pin(c,key+"keeper",beam,(x,-.105,-r-.095),X,.022,p["shank_width"]+.072)
        a=(x,-.03,-r-.09);elbow=(x,-.06-length_,-r-.14);wear=(x,elbow[1]-.06,elbow[2]+.10)
        member(c,key+"shank",beam,a,elbow,p["shank_width"],.065,"track_steel",True)
        member(c,key+"point",beam,elbow,wear,p["shank_width"]*1.9,.05,"worn_edge",True)
        tips.append(point(c.frame(beam),wear))
        c.port(key+"tip",beam,wear,Z)
    pitch=planar_angle(c.frame(carrier),c.frame(beam),"pitch")
    if pitch<-.001 or pitch>p["max_lift"]+.001:c.error(f"scarifier tilt exceeds mechanical travel ({pitch:.2f} deg)")
    return dict(shank_count=n,shank_spacing=spacing,tip_positions=tips,minimum_tip_height=min(t[1] for t in tips),
                projected_tool_width=w,pitch_deg=pitch)


GENERATORS={"straight-plow":straight,"v-plow":vplow,"scarifier":scarifier}

