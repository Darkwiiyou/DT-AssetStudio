"""Reusable construction-machinery rigging. Socket distances in metres."""
from math import atan2, cos, degrees, hypot, pi, radians, sin, sqrt

try:
    from .frames import (IDENTITY, X, Y, Z, add, align_y, cross, dot, length,
                         mm, mv, point, scale, sub, unit)
except ImportError:
    from frames import (IDENTITY, X, Y, Z, add, align_y, cross, dot, length,
                        mm, mv, point, scale, sub, unit)


def mesh(c, key, sock, vertices, triangles, material="track_steel"):
    """Emit vertices given in mounting-socket coordinates."""
    bounds = list(zip(*vertices))
    size = [max(v)-min(v) for v in bounds]
    mid = [(max(v)+min(v))/2 for v in bounds]
    local = [[max(-.5,min(.5,(p[i]-mid[i])/size[i])) for i in range(3)] for p in vertices]
    f = c.frame(sock)
    c.part(key, sock, "mesh", size, point(f, mid), f[1], material,
           vertices=local, triangles=triangles)


def block(c, key, sock, center, size, material="track_steel", collision=True, **extra):
    f = c.frame(sock)
    c.part(key, sock, "box", size, point(f, center), f[1], material, collision, **extra)


def pin(c, key, sock, center, diameter, span):
    f = c.frame(sock)
    c.part(key, sock, "cylinder", [diameter, span, diameter], point(f, center),
           mm(f[1], align_y(X)), "worn_edge", segments=16)


def flange(c, key, sock, center, thickness, outer, bore, profile=None):
    """Perforated plate in YZ, its through-hole axis along X."""
    vertices = []
    # Include exact rectangle corners in the outer perimeter when specified.
    angles = [2*pi*i/24 for i in range(24)]
    if profile:
        ymin,ymax,zmin,zmax = profile
        angles += [atan2(z,y)%(2*pi) for y in (ymin,ymax) for z in (zmin,zmax)]
    angles = sorted({round(a,10) for a in angles})
    n = len(angles)
    for x in (-thickness/2,thickness/2):
        for exterior in (True,False):
            for a in angles:
                u,v = cos(a),sin(a)
                r = outer/2 if exterior else bore/2
                if exterior and profile:
                    r = min((ymax if u>0 else ymin)/u if abs(u)>1e-9 else float("inf"),
                            (zmax if v>0 else zmin)/v if abs(v)>1e-9 else float("inf"))
                vertices.append(add(center,(x,r*u,r*v)))
    triangles = []
    for i in range(n):
        j = (i+1)%n
        for a,b,d,e in [(i,j,j+2*n,i+2*n),(i+n,i+3*n,j+3*n,j+n),
                        (i,i+n,j+n,j),(i+2*n,j+2*n,j+3*n,i+3*n)]:
            triangles.extend(([a,b,d],[a,d,e]))
    mesh(c,key,sock,vertices,triangles)


def tube_data(path, normal, radius, closed=False, sides=8):
    count = len(path)
    vertices = []
    for i,p in enumerate(path):
        before = path[(i-1)%count] if i or closed else p
        after = path[(i+1)%count] if i<count-1 or closed else p
        # Bisect chord tangents so adjoining arcs share the same ring of vertices.
        tangent = unit(sub(after,before))
        side = unit(cross(tangent, normal))
        for j in range(sides):
            a = 2*pi*j/sides
            vertices.append(add(p,add(scale(normal,radius*cos(a)),scale(side,radius*sin(a)))))
    triangles = []
    for i in range(count if closed else count-1):
        for j in range(sides):
            a=i*sides+j; b=i*sides+(j+1)%sides
            d=((i+1)%count)*sides+(j+1)%sides; e=((i+1)%count)*sides+j
            triangles.extend(([a,b,d],[a,d,e]))
    if not closed:
        for j in range(1,sides-1):
            triangles.extend(([0,j+1,j],[(count-1)*sides,(count-1)*sides+j,(count-1)*sides+j+1]))
    return vertices,triangles


def padeye(c,p):
    foot, = c.sockets("foot")
    bore,od,t = p["hole_diameter"],p["eye_diameter"],p["plate_thickness"]
    h,b = p["pin_height"],p["base_thickness"]
    if bore>=od or h<b+od/2 or p["base_width"]<=t or p["base_length"]<=od:
        raise ValueError("padeye needs material around its bore and a supporting base wider than the upright")
    block(c,"base",foot,(0,b/2,0),(p["base_width"],b,p["base_length"]))
    # A rounded crown with a continuous, thicker rectangular load path to the foot.
    vertices=[];n=24
    for x in (-t/2,t/2):
        for exterior in (True,False):
            for i in range(n):
                a=2*pi*i/n;dy,dz=cos(a),sin(a);r=bore/2
                if exterior:
                    r=od/2 if dy>=0 else min((b-h)/dy,(od/2)/max(abs(dz),1e-12))
                vertices.append((x,h+dy*r,dz*r))
    triangles=[]
    for i in range(n):
        j=(i+1)%n
        for a,b0,d,e in [(i,j,j+2*n,i+2*n),(i+n,i+3*n,j+3*n,j+n),
                         (i,i+n,j+n,j),(i+2*n,j+2*n,j+3*n,i+3*n)]:
            triangles.extend(([a,b0,d],[a,d,e]))
    mesh(c,"lug",foot,vertices,triangles)
    c.port("eye",foot,(0,h,0),axis=X)
    return dict(hole_diameter=bore,pin_height=h,plate_thickness=t)


def d_ring(c,p):
    base,loop=c.sockets("bracket","swing")
    f,g=c.frame(base),c.frame(loop)
    wire,span,h=p["bar_diameter"],p["ring_width"],p["ring_height"]
    cheek,clear=p["strap_width"],p["running_clearance"]
    if span<=cheek+3*wire or h<=span/2+wire:raise ValueError("ring must clear strap ends and leave a usable throat")
    if length(sub(base["world"],loop["world"]))>.0005 or abs(dot(mv(f[1],X),mv(g[1],X)))<.999:
        c.error("ring and saddle pivot centers or X axes do not coincide")
    # The D is a continuous rod through the bore of a weld-on saddle.
    r=span/2
    path=[(-r,0,0),(r,0,0)]+[(r*cos(pi*i/16),h-r+r*sin(pi*i/16),0) for i in range(17)]
    mesh(c,"ring",loop,*tube_data(path,Z,wire/2,True),"worn_edge")
    od=wire+2*(clear+p["strap_wall"])
    flange(c,"saddle",base,(0,0,0),cheek,od,wire+2*clear)
    foot=p["strap_wall"]
    block(c,"weld_foot",base,(0,-od/2,0),(cheek*1.25,foot,od*1.25))
    c.port("crown",loop,(0,h,0),axis=X)
    delta=mv(tuple(zip(*f[1])),mv(g[1],Y))
    if delta[1]<-.001:c.error("ring folds through its mounting foot")
    return dict(usable_width=span-wire,angle_deg=degrees(atan2(delta[2],delta[1])))


def shackle(c,p):
    socket,=c.sockets("pin")
    bore,wire,w,h=p["pin_diameter"],p["bow_diameter"],p["jaw_width"],p["inside_height"]
    wall=p["eye_width"];a=(w+wall)/2
    boss=bore+2*p["boss_wall"]
    crown_r=(p["bow_inside_width"]+wire)/2
    if wire>wall or h<=crown_r+wire or crown_r<a or min(w,bore)<=2*p["clearance"]:
        raise ValueError("invalid shackle eye, bow or pin fit")
    for sign,name in [(-1,"near_eye"),(1,"far_eye")]:
        flange(c,name,socket,(sign*a,0,0),wall,boss,bore+2*p["clearance"])
    top=h+bore/2+wire/2
    neck=boss*.38;spring=top-crown_r
    if spring<=neck:raise ValueError("shackle bow does not clear the pin bosses")
    stem=[]
    for j in range(5):
        u=j/5
        stem.append((a+(crown_r-a)*u*u*(3-2*u),neck+(spring-neck)*u))
    path=[(-x,y,0) for x,y in stem]
    path+=[(-crown_r*cos(i*pi/16),spring+crown_r*sin(i*pi/16),0) for i in range(17)]
    path+=[(x,y,0) for x,y in reversed(stem)]
    theta=radians(p["installed_angle"]);co,si=cos(theta),sin(theta)
    path=[(x,y*co,y*si) for x,y,_ in path]
    mesh(c,"bow",socket,*tube_data(path,(0,-si,co),wire/2))
    pin(c,"cross_pin",socket,(0,0,0),bore,w+2*wall+wire*.6)
    pin(c,"pin_head",socket,(-w/2-wall-wire*.28,0,0),bore*1.45,wire*.4)
    c.port("crown",socket,(0,top*co,top*si),axis=X,rotation=(p["installed_angle"],0,0))
    return dict(clear_jaw=w,clear_height=h,pin_diameter=bore)


def receiver(c,p):
    socket,insert=c.sockets("mouth","shank")
    inside,wall,l=p["inside_width"],p["wall"],p["socket_depth"]
    bore,back,clear=p["pin_diameter"],p["pin_setback"],p["clearance"]
    tongue=inside-2*clear;stick=p["projection"];hole=bore+2*clear
    if min(back,l-back)*2<=hole or tongue<=hole or min(tongue,l,wall)<=0:
        raise ValueError("pin bore must clear the tube ends and fit through the shank")
    # Mouth at local zero, open toward +Z, shank centered here.
    for sign,label,side in [(-1,"bottom","left_wall"),(1,"top","right_wall")]:
        native_wall=max(.02,wall)
        block(c,label,socket,(0,sign*(inside+wall)/2,-l/2),(inside+2*wall,wall,l),
              collision_proxy={"size":[inside+2*wall,native_wall,l],"offset":[0,sign*(native_wall-wall)/2,0]})
        # The drilled web stays visual. Two longitudinal cheek sections carry
        # collisions, with the minimum native proxy thickness growing outward.
        web=min(max(hole*.68,.012),back,l-back)
        x=sign*(inside+wall)/2
        flange(c,side,socket,(x,0,-back),wall,inside,hole,(-inside/2,inside/2,-web,web))
        for tag,begin,end in [("fore",-back+web,0),("aft",-l,-back-web)]:
            span=end-begin
            if span>=.001:
                block(c,side+"_"+tag,socket,(x,0,(begin+end)/2),(wall,inside,span),collision=span>=.02,
                      collision_proxy={"size":[native_wall,inside,span],"offset":[sign*(native_wall-wall)/2,0,0]})
    # A profile with a real transverse through bore supports a separate cross pin.
    flange(c,"drawbar",insert,(0,0,-back),tongue,tongue,hole,
           (-tongue/2,tongue/2,-l+back+clear,back+stick))
    housing=c.frame(socket);moving=c.frame(insert)
    offset=mv(tuple(zip(*housing[1])),sub(moving[0],housing[0]))
    inserted=l-clear-offset[2]
    if inserted>0:
        # Check every inserted shank corner. Linear faces make their extrema
        # occur at its end or where a long edge crosses the receiver mouth.
        inverse=tuple(zip(*housing[1]))
        for x in (-tongue/2,tongue/2):
            for y in (-tongue/2,tongue/2):
                rear,front=[mv(inverse,sub(point(moving,(x,y,z)),housing[0])) for z in (-l+clear,stick)]
                samples=[p for p in (rear,front) if -l<=p[2]<=0]
                dz=front[2]-rear[2]
                if abs(dz)>1e-9:
                    for z in (-l,0):
                        t=(z-rear[2])/dz
                        if 0<=t<=1:samples.append(add(rear,scale(sub(front,rear),t)))
                if any(max(abs(p[0]),abs(p[1]))>inside/2+1e-7 for p in samples):
                    c.error("drawbar intersects the receiver wall")
                    break
    if p["pin_installed"]:
        for x in (-tongue/2,tongue/2):
            bore_center=mv(tuple(zip(*housing[1])),sub(point(moving,(x,0,-back)),housing[0]))
            if hypot(bore_center[1],bore_center[2]+back)>clear+1e-7 or abs(offset[0])>clear:
                c.error("drawbar cross bore is out of line with the installed hitch pin")
                break
        pin(c,"lock_pin",socket,(0,0,-back),bore,inside+2*wall+2*bore)
        pin(c,"head",socket,(-(inside+2*wall+bore)/2,0,-back),1.45*bore,bore*.5)
    c.port("coupler",insert,(0,0,stick),axis=Y)
    c.port("lock",socket,(0,0,-back),axis=X)
    return dict(drawbar_width=tongue,insertion=max(0.,inserted),pin_diameter=bore)


def chain_directions(horizontal, rise, spans):
    """Uniform-link suspended polygon. End segments allow for support-pin radii."""
    total=sum(spans)
    straight=hypot(horizontal,rise)
    if straight >= total-1e-8:
        return [(horizontal/straight,rise/straight)]*len(spans)
    if horizontal < 1e-6:
        raise ValueError("slack vertical chain requires lateral separation to define its sag plane")
    # Each link carries the same horizontal tension. Vertical tension increases
    # by one link weight per segment. Solve end height and span independently.
    def at(h):
        n=len(spans)
        bound=n+2+h*abs(rise)/sqrt(max(1e-15,total**2-rise**2))
        low,high=-bound,bound
        for _ in range(48):
            v=(low+high)/2
            if sum(s*(v+i)/hypot(h,v+i) for i,s in enumerate(spans)) < rise:
                low=v
            else:
                high=v
        v=(low+high)/2
        return [(h/hypot(h,v+i),(v+i)/hypot(h,v+i)) for i in range(n)]
    def projected(dirs):
        return sum(s*d[0] for s,d in zip(spans,dirs))
    low,high=0.,1.
    while projected(at(high))<horizontal:
        high*=2
    for _ in range(46):
        trial=(low+high)/2
        if projected(at(trial))<horizontal:
            low=trial
        else:
            high=trial
    return at((low+high)/2)


def chain(c,p):
    start,end=c.sockets("start","end")
    n=p["links"];wire=p["wire_diameter"];pitch=p["inside_length"];w=p["inside_width"]
    support=p["end_pin_diameter"]
    if type(n) is not int or not 2<=n<=64:
        raise ValueError("chain requires 2 to 64 whole links")
    if w<=wire or pitch<=w or support>=w:
        raise ValueError("each link needs room for the neighboring wire and the support pin")
    delta=sub(end["world"],start["world"]);horizontal=hypot(delta[0],delta[2])
    heading=(delta[0]/horizontal,0,delta[2]/horizontal) if horizontal>1e-9 else X
    normal=unit(cross(heading,Y))
    spans=[pitch]*n;spans[0]-=support/2;spans[-1]-=support/2
    shortage=length(delta)-sum(spans)
    if shortage>1e-6:c.error(f"chain is short of the end pin by {shortage*1000:.1f} mm")
    slopes=chain_directions(horizontal,delta[1],spans)
    f=c.frame(start);inverse=tuple(zip(*f[1]))
    tail=start["world"];bottom=tail[1];max_kink=0
    initial=add(scale(heading,slopes[0][0]),scale(Y,slopes[0][1]))
    radial=cross(start["world_axis"],initial)
    if length(radial)<1e-5:
        c.error("the start pin points along the chain instead of through its link opening")
        radial=normal
    radial=unit(radial)
    start_twist=atan2(dot(radial,unit(cross(normal,initial))),dot(radial,normal))
    final=add(scale(heading,slopes[-1][0]),scale(Y,slopes[-1][1]))
    radial=cross(end["world_axis"],final)
    if length(radial)<1e-5:
        c.error("the end pin points along the chain instead of through its link opening")
        radial=normal
    end_twist=atan2(dot(radial,unit(cross(normal,final))),dot(radial,normal))
    # Ring planes repeat every half revolution. Spread the smallest correction
    # across the span while retaining alternate link orientation.
    total_twist=(end_twist-start_twist-(n-1)*pi/2+pi/2)%pi-pi/2
    for i,(horizontal_part,vertical_part) in enumerate(slopes):
        direction=add(scale(heading,horizontal_part),scale(Y,vertical_part))
        if i:
            max_kink=max(max_kink,degrees(atan2(length(cross(last,direction)),dot(last,direction))))
        last=direction
        center=add(tail,scale(direction,pitch/2-(support/2 if i==0 else 0)))
        phase=start_twist+i*pi/2+total_twist*i/(n-1)
        side=add(scale(normal,cos(phase)),scale(unit(cross(normal,direction)),sin(phase)))
        half_straight=(pitch-w)/2;r=(w+wire)/2
        path=[]
        for sign in (1,-1):
            for j in range(9):
                a=pi*j/8
                axial=sign*(half_straight+r*sin(a))
                lateral=sign*r*cos(a)
                pos=add(center,add(scale(direction,axial),scale(side,lateral)))
                bottom=min(bottom,pos[1]-wire/2)
                path.append(mv(inverse,sub(pos,f[0])))
        plane_normal=mv(inverse,unit(cross(direction,side)))
        mesh(c,f"link_{i:02d}",start,*tube_data(path,plane_normal,wire/2,True,sides=6))
        tail=add(tail,scale(direction,spans[i]))
    if max_kink>p["articulation_limit"]:
        c.error(f"adjacent links bend {max_kink:.1f} deg, above the chosen articulation limit")
    return dict(links=n,taut_pin_span=sum(spans),distance=length(delta),
                endpoint_error=length(sub(tail,end["world"])),lowest_y=bottom,max_kink_deg=max_kink,
                twist_per_joint_deg=degrees(total_twist)/(n-1))


def chain_anchor(c,p):
    eye,=c.sockets("eye")
    anchor=dict(id=c.id,socket=eye["id"],side=p["side"])
    if p["approach"]!="automatic":
        direction={"x":X,"y":Y,"z":Z}[p["approach"][1]]
        anchor["face"]=scale(direction,1 if p["approach"][0]=="+" else -1)
    c.out["chain_anchors"].append(anchor)
    return dict(socket=eye["id"],body=eye["body"],side=p["side"])


GENERATORS={"native-chain-anchor":chain_anchor,"weld-on-padeye":padeye,"folding-d-ring":d_ring,"bow-shackle":shackle,
            "receiver-hitch":receiver,"chain-span":chain}
