"""Rigid frames in meters. AssetStudio applies Euler rotations X, then Y, then Z."""
from math import acos, asin, atan2, cos, degrees, isfinite, radians, sin, sqrt

ZERO = (0., 0., 0.)
X, Y, Z = (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)
IDENTITY = (X, Y, Z)


def scalar(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"expected a finite number, got {value!r}")
    return float(value)


def vec(value):
    if len(value) != 3:
        raise ValueError(f"expected XYZ vector, got {value!r}")
    return tuple(scalar(v) for v in value)


def add(a, b): return tuple(x+y for x, y in zip(a,b))
def sub(a, b): return tuple(x-y for x, y in zip(a,b))
def scale(v, k): return tuple(x*k for x in v)
def dot(a,b): return sum(x*y for x,y in zip(a,b))
def length(v): return sqrt(dot(v,v))
def cross(a,b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def unit(v):
    n=length(v)
    if n < 1e-10:
        raise ValueError("zero length axis")
    return scale(v,1/n)


def mv(matrix, v): return tuple(dot(row,v) for row in matrix)
def mm(a,b): return tuple(tuple(dot(row,col) for col in zip(*b)) for row in a)
def point(frame,v): return add(frame[0],mv(frame[1],v))
def compose(a,b): return point(a,b[0]), mm(a[1],b[1])


def axis_angle(axis, angle):
    x,y,z=unit(axis)
    c=cos(radians(angle)); s=sin(radians(angle)); t=1-c
    return ((t*x*x+c,t*x*y-s*z,t*x*z+s*y),(t*x*y+s*z,t*y*y+c,t*y*z-s*x),(t*x*z-s*y,t*y*z+s*x,t*z*z+c))


def rotation(xyz):
    x,y,z=vec(xyz)
    return mm(axis_angle(Z,z),mm(axis_angle(Y,y),axis_angle(X,x)))


def angles(m):
    pitch=asin(max(-1,min(1,-m[2][0])))
    if abs(cos(pitch))>1e-7:
        roll=atan2(m[2][1],m[2][2]); yaw=atan2(m[1][0],m[0][0])
    else:
        roll=atan2(-m[1][2],m[1][1]); yaw=0
    return [degrees(v) for v in (roll,pitch,yaw)]


def align_y(direction):
    y=unit(direction)
    seed=X if abs(dot(y,X))<.9 else Z
    z=unit(cross(seed,y))
    return tuple(zip(cross(y,z),y,z))


def local_frame(item):
    return vec(item.get("position",ZERO)), rotation(item.get("rotation",ZERO))


def clearance_size(part):
    """Conservative whole-part bounds, including the bow between arc ends."""
    shape = part.get("shape")
    if shape == "profile_plate":
        if not part.get("arc_deg", 0):
            return part["size"]
        shape = "bent_plate"
    if shape not in ("bent_plate", "tube_bend"):
        return part["size"]
    x, y, z = vec(part["size"])
    arc = scalar(part.get("arc_deg", 90))
    if not 5 <= arc <= 180:
        raise ValueError("arc_deg must be 5 to 180")
    angle = radians(arc / 2)
    plate = shape == "bent_plate"
    radius, half = (x / (2*sin(angle)), z/2) if plate else (y, x/2)
    if radius <= half:
        raise ValueError("section reaches the bend centre")
    span = 2 * (radius + half) * sin(angle)
    depth = radius + half - (radius - half) * cos(angle)
    return (span, y, depth) if plate else (x, span, depth)


def projection_gap(a,b):
    """Separating-axis test of two boxes. Nonpositive means overlap or contact."""
    def axes(part): return list(zip(*rotation(part["rotation"])))
    left,right=axes(a),axes(b)
    offset=sub(a["position"],b["position"])
    a_size,b_size=clearance_size(a),clearance_size(b)
    def radius(size,basis,axis): return sum(abs(dot(v,axis))*s*.5 for v,s in zip(basis,size))
    candidates=left+right+[cross(x,y) for x in left for y in right]
    return max(abs(dot(offset,n))-radius(a_size,left,n)-radius(b_size,right,n)
               for n in (unit(v) for v in candidates if length(v)>1e-7))
