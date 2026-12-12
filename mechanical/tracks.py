"""Rigid crawler shoes and axles in the +Z work direction, dimensions in metres.

Default datums follow the Trax running gear with forty shoes, fourteen teeth, seven
lower rollers and two returns. Motion is distance along a stadium pitch line.
"""
from math import atan2, cos, degrees, pi, sin, sqrt
try:
    from .frames import IDENTITY, X, axis_angle, mm, point
except ImportError:
    from frames import IDENTITY, X, axis_angle, mm, point


def count(value, low, high, name):
    if int(value) != value or not low <= value <= high:
        raise ValueError(f"{name} must be a whole number in [{low}, {high}]")
    return int(value)


def loop_point(s, spacing, radius):
    """Return Y/Z of one pin on the closed pitch line, origin between end axles."""
    s %= 2*spacing + 2*pi*radius
    if s < spacing:
        return radius, s-spacing/2
    s -= spacing
    if s < pi*radius:
        return radius*cos(s/radius), spacing/2+radius*sin(s/radius)
    s -= pi*radius
    if s < spacing:
        return -radius, spacing/2-s
    s -= spacing
    return -radius*cos(s/radius), -spacing/2-radius*sin(s/radius)


class Solid:
    """Each independent part contains its own closed machinable panels or rings."""
    def __init__(self):
        self.vertices = []
        self.faces = []

    def axial(self, profile, segments=16, teeth=0):
        """Revolve a closed axial/radius profile about X; optional tooth flank profile."""
        n = 4*teeth if teeth else segments
        offset = len(self.vertices)
        outer = max(r for _,r in profile)
        for x,r in profile:
            for j in range(n):
                phase = 2*pi*j/n
                # Tooth indexes align bushing clearances with each physical sprocket pocket.
                rr = r*(1 if j%4 in (1,2) else .89) if teeth and r==outer else r
                self.vertices.append((x,rr*cos(phase),rr*sin(phase)))
        for ring in range(len(profile)):
            start = offset+ring*n
            next_ring = offset+((ring+1)%len(profile))*n
            for j in range(n):
                k=(j+1)%n
                self.faces.extend([(start+j,next_ring+k,next_ring+j),(start+j,start+k,next_ring+k)])

    def box(self, size, center, angle=0.):
        start=len(self.vertices)
        c,s=cos(angle),sin(angle)
        for x,y,z in [(-1,-1,-1),(1,-1,-1),(-1,1,-1),(1,1,-1),
                      (-1,-1,1),(1,-1,1),(-1,1,1),(1,1,1)]:
            x*=size[0]/2; y*=size[1]/2; z*=size[2]/2
            self.vertices.append((center[0]+x,center[1]+c*y-s*z,center[2]+s*y+c*z))
        for a,b,c,d in [(0,2,3,1),(4,5,7,6),(0,1,5,4),(2,6,7,3),(0,4,6,2),(1,3,7,5)]:
            self.faces.extend([(start+a,start+b,start+c),(start+a,start+c,start+d)])

    def emit(self,c,key,sock,shape_position,shape_rotation,material,collision=False,proxy=None):
        lo=[min(p[i] for p in self.vertices) for i in range(3)]
        hi=[max(p[i] for p in self.vertices) for i in range(3)]
        size=[b-a for a,b in zip(lo,hi)]
        mid=[(a+b)/2 for a,b in zip(lo,hi)]
        verts=[[round((p[i]-mid[i])/size[i],8) for i in range(3)] for p in self.vertices]
        f=c.frame(sock)
        center=point(f,point((shape_position,shape_rotation),mid))
        extras={}
        if proxy:
            proxy_center,proxy_size=proxy
            extras["collision_proxy"]={"size":proxy_size,"offset":[a-b for a,b in zip(proxy_center,mid)]}
        c.part(key,sock,"mesh",size,center,mm(f[1],shape_rotation),material,
               collision=collision,vertices=verts,triangles=self.faces,**extras)


def shoe_solid(pitch,width,pad,grouser):
    s=Solid()
    s.box((width,pad,.91*pitch),(0,.012+pad/2,0))
    for sign in (-1,1):
        s.box((width,.98*grouser,.12*pitch),(0,.012+pad+.48*grouser,sign*.27*pitch))
        s.box((.1*width,.065,.92*pitch),(sign*.235*width,-.0135,0))
    # Front bushing, through bore. The axis sits between the two chain link plates.
    rr=min(.027,.12*pitch)
    first=len(s.vertices)
    s.axial([(-.305*width,.52*rr),(-.305*width,rr),(.305*width,rr),(.305*width,.52*rr)],10)
    for i in range(first,len(s.vertices)):
        x,y,z=s.vertices[i];s.vertices[i]=(x,y,z+pitch*.5)
    return s


def roller_solid(radius,width,bore,teeth=0,rim=True):
    if bore>=.38*radius:
        raise ValueError("roller hub bore must be smaller than the hub outside radius")
    s=Solid()
    half=width/2
    if teeth:
        s.axial([(-.57*half,.75*radius),(-.57*half,radius),(.57*half,radius),(.57*half,.75*radius)],teeth=teeth)
    elif rim:
        flange=radius*1.065
        s.axial([(-half,.70*radius),(-half,flange),(-.8*half,flange),(-.8*half,radius),
                 (.8*half,radius),(.8*half,flange),(half,flange),(half,.70*radius)],20)
    s.axial([(-1.04*half,bore),(-1.04*half,.38*radius),(1.04*half,.38*radius),(1.04*half,bore)],16)
    for j in range(6):
        phase=j*2*pi/6
        s.box((.63*width,.43*radius,.16*radius),(0,.565*radius*cos(phase),.565*radius*sin(phase)),phase)
    return s


def track_shoe(c,p):
    sock,=c.sockets("pad")
    if p["width"] < p["pitch"] or p["pad_thickness"]+p["grouser_height"] > .65*p["pitch"]:
        c.error("shoe proportions leave insufficient clearance around the adjoining chain pins")
    pad=p["pad_thickness"]
    # Only the continuous pad carries the native box. Keep the transverse pin
    # bore open, including the game's 20 mm minimum box dimension.
    front_radius=min(.027,.12*p["pitch"])
    usable_length=min(.91*p["pitch"],p["pitch"]-2*front_radius)
    if min(usable_length,p["width"])<.02:
        c.error("shoe plate is too small for a native 20 mm contact box")
    shoe_solid(p["pitch"],p["width"],pad,p["grouser_height"]).emit(c,"shoe",sock,(0,0,0),IDENTITY,"track_steel",
                collision=True,proxy=((0,.012+pad/2,0),[p["width"],pad,usable_length]))
    c.port("front_pin",sock,(0,0,.5*p["pitch"]))
    c.port("rear_pin",sock,(0,0,-.5*p["pitch"]))
    return dict(pitch_m=p["pitch"],width_m=p["width"],contact_boxes=1)


def tread_sector(radius,width,half_sweep):
    # Three closed axial sections create the running band and both flanges.
    # At assembly each seam meets its adjacent sector along the radial plane.
    s=Solid()
    for left,right,outer in [(-.5,-.4,1.065),(-.4,.4,1.),(.4,.5,1.065)]:
        start=len(s.vertices)
        for angle in (-half_sweep,0,half_sweep):
            for x,r in [(left,.7),(left,outer),(right,outer),(right,.7)]:
                s.vertices.append((x*width,r*radius*cos(angle),r*radius*sin(angle)))
        for band in (0,1):
            for i in range(4):
                k=(i+1)%4; a=start+4*band; b=a+4
                s.faces.extend([(a+i,b+k,a+k),(a+i,b+i,b+k)])
        for a in (start,start+8):
            faces=[(a,a+1,a+2),(a,a+2,a+3)]
            s.faces.extend(faces if a==start else [tuple(reversed(face)) for face in faces])
    return s


def track_roller(c,p):
    sock,=c.sockets("axle")
    travel=(2*c.control("travel",.5)-1)*p["travel_m"]
    phase=degrees(travel/p["radius"])
    radius,width=p["radius"],p["width"]
    roller_solid(radius,width,p["bore_radius"],rim=False).emit(c,"hub",sock,(0,0,0),axis_angle(X,phase),"track_steel")
    sectors=12
    shape=tread_sector(radius,width,pi/sectors)
    if .7*radius*cos(pi/sectors)-.01<=p["bore_radius"]:
        c.error("native 20 mm minimum rim boxes cannot clear the specified axle bore")
    for i in range(sectors):
        shape.emit(c,f"tread_{i:02}",sock,(0,0,0),axis_angle(X,phase+i*360/sectors),"track_steel",collision=True)
    c.port("axle_end_a",sock,(-.52*p["width"],0,0))
    c.port("axle_end_b",sock,(.52*p["width"],0,0))
    return dict(travel_m=travel,rotation_deg=phase,running_radius_m=radius,contact_boxes=sectors)


def crawler(c,p):
    sock,=c.sockets("axle")
    spacing=p["axle_spacing"];radius=p["pitch_radius"];width=p["shoe_width"]
    n=count(p["shoe_count"],12,120,"shoe_count")
    lower=count(p["roller_count"],2,14,"roller_count")
    upper=count(p["carrier_count"],1,8,"carrier_count")
    teeth=count(p["sprocket_teeth"],8,32,"sprocket_teeth")
    perimeter=2*spacing+2*pi*radius
    pitch=perimeter/n
    travel=(2*c.control("travel",.5)-1)*p["travel_loops"]*perimeter
    sprocket_pitch_radius=teeth*pitch/(2*pi)
    if abs(sprocket_pitch_radius-radius)>.075*radius:
        c.error("sprocket tooth spacing does not agree with chain pitch at the specified return radius")
    if p["idler_radius"]>=radius-.015 or p["idler_radius"]<radius-.15:
        c.error("idler running radius leaves the chain unsupported or intersects the shoe")
    rr=p["roller_radius"]; cr=p["carrier_radius"]
    # Give every coplanar wheel actual radial clearance from the larger end wheels.
    # The legacy Trax visual used 175 mm lower wheels whose discs intersect at
    # both ends; 135 mm wheels retain all seven supported axles at this wheelbase.
    end_radius=max(radius*.98,p["idler_radius"]*1.065)
    lower_drop=radius-.044-rr
    end_margin=sqrt(max(0,(end_radius+1.065*rr+.006)**2-lower_drop**2))
    span=spacing-2*end_margin
    if span<=0 or span/(lower-1)<2.13*rr:
        c.error("lower rollers overlap or run into an end wheel")
    if 2.13*(rr+cr)>=2*radius-.09:
        c.error("support rollers collide across the track frame")
    upper_span=spacing*.505
    upper_drop=radius-.048-cr
    upper_clearance=((spacing-upper_span)**2/4+upper_drop**2)**.5-end_radius-1.065*cr
    if upper>1 and (upper_span/(upper-1)<2.13*cr or upper_clearance<.003):
        c.error("upper rollers overlap an adjacent return roller or an end wheel")
    # Bound chain articulation at the returns. Plates and pins keep rigid dimensions.
    min_chord=2*radius*sin(pitch/(2*radius))
    chord_slack=pitch-min_chord
    if chord_slack>.08*pitch:
        c.error("return bend compresses the link spacing more than eight percent")
    shoe=shoe_solid(pitch,width,.036,.042)
    shoes=[]
    for i in range(n):
        a=loop_point(travel+i*pitch,spacing,radius)
        b=loop_point(travel+(i+1)*pitch,spacing,radius)
        rotation=axis_angle(X,-degrees(atan2(b[0]-a[0],b[1]-a[1])))
        shoe.emit(c,f"shoe_{i:03}",sock,(0,(a[0]+b[0])/2,(a[1]+b[1])/2),rotation,"track_steel")
        shoes.append(dict(part=c.name(f"shoe_{i:03}"),phase_m=i*pitch))
    wheel_width=width*(.294/.675)
    # Stub axles span the inside bearings. Split the longitudinal frame around
    # the sprocket line so the chain and rolling gear can be edited independently.
    for side,key in [(-1,"rail_a"),(1,"rail_b")]:
        rail_center=(side*width*.33,0,0)
        c.part(key,sock,"box",[width*.088,radius*.32,spacing*.99],point(c.frame(sock),rail_center),c.frame(sock)[1],"graphite",collision=True)
    c.port("drive_axis",sock,(0,0,-spacing/2))
    c.port("idler_axis",sock,(0,0,spacing/2))
    wheels=[]
    def wheel(key,y,z,r,angle,teeth=0):
        solid=roller_solid(r,wheel_width,r*.19,teeth)
        solid.emit(c,key,sock,(0,y,z),axis_angle(X,degrees(angle)),"industrial_yellow")
        wheels.append(dict(part=c.name(key),center=[0,y,z],travel_radius_m=sprocket_pitch_radius if teeth else r))
        # The axle is stationary within the rotating bored wheel hub. The
        # mounting ends reach the articulated frame / the inboard hub carriers.
        center=(0,y,z)
        c.part(key+"_axle",sock,"cylinder",[.35*r,width*.735,.35*r],point(c.frame(sock),center),
               mm(c.frame(sock)[1],axis_angle((0.,0.,1.),90)),"track_steel",segments=12)
        if abs(y)>radius*.16:
            for side,tag in [(-1,"a"),(1,"b")]:
                mount=(side*width*.33,y*.5,z)
                c.part(key+"_arm_"+tag,sock,"box",[width*.088,abs(y),.55*r],point(c.frame(sock),mount),c.frame(sock)[1],"graphite")
    wheel("sprocket",0,-spacing/2,radius*.98,travel/sprocket_pitch_radius,teeth)
    wheel("idler",0,spacing/2,p["idler_radius"],travel/p["idler_radius"])
    for i in range(lower):
        wheel(f"lower_{i:02}",-radius+.044+rr,span*(i/(lower-1)-.5),rr,travel/rr)
    for i in range(upper):
        z=(i/(upper-1)-.5)*upper_span if upper>1 else 0
        wheel(f"upper_{i:02}",radius-.048-cr,z,cr,travel/cr)
    return dict(shoe_count=n,lower_rollers=lower,carrier_rollers=upper,pitch_m=pitch,perimeter_m=perimeter,
                travel_m=travel,max_chord_slack_m=chord_slack,sprocket_tooth_pitch_radius_m=sprocket_pitch_radius,
                sprocket_turns=travel/(teeth*pitch),idler_turns=travel/(2*pi*p["idler_radius"]),
                contact_run_m=spacing,ground_contact_y_relative_to_mount_m=-radius-.09,
                animation=dict(kind="closed-stadium",socket=sock["id"],spacing_m=spacing,pitch_radius_m=radius,
                               travel_control=c.item.get("controls",{}).get("travel"),shoes=shoes,wheels=wheels))


GENERATORS={"crawler-track":crawler,"track-shoe":track_shoe,"track-roller":track_roller}
