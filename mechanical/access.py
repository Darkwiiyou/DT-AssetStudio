"""Cab access with physical mount faces. All dimensions are in mounting-socket coordinates."""
import math

try:
    from .frames import X, Y, Z, add, align_y, length, mm, point, scale, sub
    from .rigging import block, tube_data
except ImportError:
    from frames import X, Y, Z, add, align_y, length, mm, point, scale, sub
    from rigging import block, tube_data


def member(ctx, key, wall, start, end, width, depth, material, collision):
    delta = sub(end, start)
    frame = ctx.frame(wall)
    ctx.part(key, wall, "box", (width,length(delta),depth), point(frame,scale(add(start,end),.5)),
             mm(frame[1],align_y(delta)),material,collision)


def tube(ctx, key, wall, start, end, diameter, material, collide=False, sides=12):
    delta = sub(end,start)
    frame = ctx.frame(wall)
    ctx.part(key,wall,"cylinder",(diameter,length(delta),diameter),point(frame,scale(add(start,end),.5)),
             mm(frame[1],align_y(delta)),material,collide,segments=sides)


def foot(ctx, key, wall, x, y, width, height, thick):
    """Backing pad at wall z=0. The bolt heads seat against the outward pad face."""
    block(ctx,key+"_pad",wall,(x,y,thick/2),(width,height,thick),"graphite",False)
    for sign, label in ((-1,"a"),(1,"b")):
        px=x+sign*.32*width
        tube(ctx,key+"_"+label,wall,(px,y,thick),(px,y,thick+.008),.016,"worn_edge",sides=6)


def ladder(ctx,p):
    wall, = ctx.sockets("wall_base")
    count = p["rungs"]
    pitch = p["pitch"]
    first = p["first_rise"]
    tread = p["tread_depth"]
    thick = p["tread_thickness"]
    width = p["clear_width"]
    back = p["toe_clearance"]
    rail = p["rail_width"]
    z = back+tread/2
    collide = p["collision"]
    last = first+(count-1)*pitch
    # The three wear strips form the actual top tread datum.
    grip_h = .003
    for i in range(count):
        y = first+i*pitch
        block(ctx,f"rung_{i+1}",wall,(0,y-grip_h-thick/2,z),(width,thick,tread),"graphite",collide)
        for j in range(3):
            block(ctx,f"grip_{i+1}_{j+1}",wall,(0,y-grip_h/2,back+tread*(j+.5)/3),
                  (width,grip_h,.006),"worn_edge",False)
    lo, hi = first-thick-.035, last+.035
    for sign,label in ((-1,"l"),(1,"r")):
        x = sign*(width+rail)/2
        block(ctx,label+"_stile",wall,(x,(lo+hi)/2,z),(rail,hi-lo,tread),"industrial_yellow",collide)
        for tag,y in (("lo",first-thick/2),("hi",last-thick/2)):
            key = label+"_"+tag
            foot(ctx,key,wall,x,y,max(.094,rail+.06),.072,.009)
            block(ctx,key+"_arm",wall,(x,y,(back+.009)/2),(rail,.037,back-.009),
                  "graphite",False)
    landing = last+pitch
    ctx.port("deck_mount",wall,(0,landing,0),axis=Z)
    ctx.port("top_tread",wall,(0,last,z),axis=Y)
    return dict(first_rise_m=first,rung_pitch_m=pitch,clear_step_width_m=width,clear_to_wall_m=back,
                top_tread_height_m=last,landing_height_m=landing,rungs=count)


def platform(ctx,p):
    wall, = ctx.sockets("wall")
    width,depth = p["width"],p["projection"]
    edge,rail_h = p["edge_width"],p["bar_height"]
    bar,gap = p["bar_width"],p["max_gap"]
    collide=p["collision"]
    inside=width-2*edge
    length_z=depth-2*edge
    if inside < 3*bar+4*gap or length_z < .09:
        raise ValueError("grate requires space for three bearing bars and both crossmembers")
    number=math.ceil((inside-gap)/(bar+gap))
    clear=(inside-number*bar)/(number+1)
    if clear<.001 or number>120:
        raise ValueError("grate pitch or width exceeds the editable bar budget")
    for sign,label in ((-1,"l"),(1,"r")):
        x=sign*(width-edge)/2
        block(ctx,label+"_edge",wall,(x,-rail_h/2,depth/2),(edge,rail_h,depth),"graphite",collide)
        foot(ctx,label+"_low",wall,x,-p["bracket_drop"],max(edge+.065,.095),.07,.009)
        foot(ctx,label+"_hi",wall,x,-rail_h/2,max(edge+.065,.095),.065,.009)
        member(ctx,label+"_brace",wall,(x,-p["bracket_drop"],.009),(x,-rail_h,depth*.83),
               edge,edge,"graphite",collide)
    for key,z in (("rear",edge/2),("nose",depth-edge/2)):
        block(ctx,key,wall,(0,-rail_h/2,z),(inside,rail_h,edge),"graphite",collide)
    for i in range(number):
        x=-inside/2+clear+bar/2+i*(bar+clear)
        # Secondary bars fit under the raised traction bars. Their individual
        # geometry preserves the clear pitch without consuming a native box each.
        block(ctx,f"bar_{i+1}",wall,(x,-(rail_h+.003)/2,depth/2),(bar,rail_h-.003,length_z),"track_steel",False)
    # Primary transverse bearers seat in both side rails and carry the standing
    # surface. Limit the open span between native contacts on the deepest steps.
    crossbar_width=.020
    max_bars=max(1,math.floor(length_z/(crossbar_width+.012))-1)
    crossbars=min(max_bars,max(p["cross_ties"],math.ceil(length_z/.11)-1))
    for i in range(crossbars):
        z=edge+length_z*(i+1)/(crossbars+1)
        block(ctx,f"tie_{i+1}",wall,(0,-rail_h/2,z),(inside,rail_h,crossbar_width),"graphite",collide)
    ctx.port("nose",wall,(0,0,depth),axis=Y)
    ctx.port("wall_top",wall,(0,0,0),axis=Z)
    return dict(bearing_bars=number,clear_opening_m=clear,crossbearers=crossbars,
                max_open_contact_span_m=length_z/(crossbars+1)-crossbar_width/2,
                platform_area_m2=width*depth,
                rear_mount_to_nose_m=depth,brace_drop_m=p["bracket_drop"])


def elbow(ctx,key,wall,center,radius,limits,diameter):
    path=[]
    for i in range(9):
        theta = math.radians(limits[0]+(limits[1]-limits[0])*i/8)
        path.append((0,center[0]+radius*math.sin(theta),center[1]+radius*math.cos(theta)))
    vertices,triangles=tube_data(path,X,diameter/2,sides=12)
    bounds=[(min(row),max(row)) for row in zip(*vertices)]
    size=[hi-lo for lo,hi in bounds]
    mid=[(hi+lo)/2 for lo,hi in bounds]
    normalized=[[max(-.5,min(.5,(v-c)/s)) for v,c,s in zip(vert,mid,size)] for vert in vertices]
    frame=ctx.frame(wall)
    ctx.part(key,wall,"mesh",size,point(frame,mid),frame[1],"industrial_yellow",
             False,vertices=normalized,triangles=triangles)


def handrail(ctx,p):
    wall, = ctx.sockets("lower_pad")
    d,r,span = p["diameter"],p["bend_radius"],p["mount_spacing"]
    back=p["hand_clearance"]+d/2
    straight=span-2*r
    if straight<p["min_grip"]:
        raise ValueError(f"clear straight hand grip is only {straight:.3f} m")
    if r<1.25*d or back-r<.016:
        raise ValueError("tube bend must fit between the wall pad and clear gripping span")
    pw=max(.105,d+.072)
    for label,y in (("low",0),("hi",span)):
        foot(ctx,label,wall,0,y,pw,.075,.009)
        tube(ctx,label+"_return",wall,(0,y,.009),(0,y,back-r),d,"industrial_yellow",p["collision"])
    elbow(ctx,"lo_bend",wall,(r,back-r),r,(-90,0),d)
    elbow(ctx,"hi_bend",wall,(span-r,back-r),r,(0,90),d)
    tube(ctx,"grip",wall,(0,r,back),(0,span-r,back),d,"industrial_yellow",p["collision"])
    ctx.port("upper_mount",wall,(0,span,0),axis=Z)
    return dict(clear_hand_space_m=p["hand_clearance"],clear_straight_grip_m=straight,
                mount_spacing_m=span,bend_radius_m=r,tube_diameter_m=d)


GENERATORS = {"access-ladder":ladder,"grated-platform":platform,"grab-rail":handrail}
