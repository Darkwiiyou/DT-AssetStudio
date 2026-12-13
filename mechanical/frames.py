"""Rigid frames in meters. AssetStudio applies Euler rotations X, then Y, then Z."""
from math import acos, asin, atan2, cos, degrees, hypot, isfinite, radians, sin, sqrt, tan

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


def _sample(a, b, t):
    u = 1 - t
    def coord(k):
        x, y = float(a[k]), float(b[k])
        if len(a) == 2:
            return u * x + t * y
        return u * u * x + 2 * t * u * float(a[k + 2]) + t * t * y
    return (coord(0), coord(1))


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _outline(part):
    """Normalized perimeter, matching AssetTool's profile sampler."""
    outline = part.get("outline")
    steps = int(part.get("curve_steps", 6))
    if not isinstance(outline, list) or not 3 <= len(outline) <= 64:
        raise ValueError("Outline needs 3 to 64 points")
    if not 2 <= steps <= 32:
        raise ValueError("curve_steps must be an integer from 2 to 32")
    points = []
    count = len(outline)
    for i, anchor in enumerate(outline):
        if not isinstance(anchor, (list, tuple)) or len(anchor) not in (2, 4):
            raise ValueError("Use [x,y] or [x,y,control_x,control_y] in outline")
        for value in anchor:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or abs(float(value)) > 10000:
                raise ValueError("Outline coordinates must be numbers within +/-10000")
        nxt = outline[(i + 1) % count]
        spans = steps if len(anchor) == 4 else 1
        for j in range(spans):
            points.append(_sample(anchor, nxt, j / spans))
    if len(points) > 512:
        raise ValueError("Reduce curve_steps or use fewer curved edges (512 samples max)")
    lo = hi = points[0]
    for p in points:
        lo = (min(lo[0], p[0]), min(lo[1], p[1]))
        hi = (max(hi[0], p[0]), max(hi[1], p[1]))
    span = (hi[0] - lo[0], hi[1] - lo[1])
    if span[0] <= 1e-9 or span[1] <= 1e-9:
        raise ValueError("Outline must have width and height")
    points = [((p[0] - lo[0]) / span[0] - .5, (p[1] - lo[1]) / span[1] - .5) for p in points]
    area = 0
    n = len(points)
    for i, a in enumerate(points):
        b, c = points[(i + 1) % n], points[(i + 2) % n]
        if hypot(b[0] - a[0], b[1] - a[1]) <= 1e-9:
            raise ValueError("Duplicate outline point; closure is automatic")
        forward = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
        if abs(_turn(a, b, c)) <= 1e-12 and forward < 0:
            raise ValueError("Outline doubles back on itself")
        area += a[0] * b[1] - a[1] * b[0]
    if abs(area) <= 1e-9:
        raise ValueError("Outline has no usable area")
    if area < 0:
        points.reverse()
    return points


def profile_boxes(part):
    """Local collision boxes for one outline, including the empty notch.

    Flat plates are axis-aligned strips. A bend uses the same strip stations
    as AssetTool, so a probe sitting in a cutout does not count as a hit.
    """
    shape = part.get("shape")
    bent = shape == "bent_plate"
    width, height, thickness = vec(part["size"])
    spans = int(part.get("segments", 8))
    if not 3 <= spans <= 64:
        raise ValueError("segments must be an integer from 3 to 64")
    angle = scalar(part.get("arc_deg", 90 if bent else 0))
    if not ((not bent and angle == 0) or 5 <= angle <= 180):
        raise ValueError("Use 0 for a flat profile_plate or 5 to 180 degrees for a bend")
    arc = radians(angle)
    half = thickness / 2
    radius = width / (2 * sin(arc / 2)) if arc else 0
    if arc and radius <= half:
        raise ValueError("Profile thickness reaches bend centre")
    crown_deg = scalar(part.get("crown_deg", 0))
    lean_deg = scalar(part.get("lean_deg", 0))
    if not 0 <= crown_deg <= 180:
        raise ValueError("crown_deg must be 0 to 180")
    if abs(lean_deg) > 60:
        raise ValueError("lean_deg must be -60 to 60")
    crown = radians(crown_deg)
    crown_radius = height / (2 * sin(crown / 2)) if crown else 0
    if crown and crown_radius <= half:
        raise ValueError("Crown reaches the bend centre")
    lean = tan(radians(lean_deg)) * height
    crown_shift = -crown_radius * (1 - cos(crown / 2)) / 2 if crown else 0
    points = _outline(part)
    cuts = [p[0] for p in points]
    for i in range(1, spans):
        station = i / spans - .5
        if all(abs(p[0] - station) >= 1e-7 for p in points):
            cuts.append(station)
    cuts.sort()
    merged = []
    for value in cuts:
        if not merged or abs(value - merged[-1]) >= 1e-9:
            merged.append(value)
    cuts = merged
    snapped = []
    for p in points:
        index = 0
        while index < len(cuts) and cuts[index] < p[0]:
            index += 1
        if index and p[0] - cuts[index - 1] < 1e-9:
            index -= 1
        snapped.append((cuts[min(index, len(cuts) - 1)], p[1]))
    points = snapped
    crown = min(cuts, key=abs)
    z_center = 0
    if arc:
        z_center = -((radius + half) * cos(crown * arc) + (radius - half) * cos(arc / 2)) / 2
    edges = []
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]
        if a[0] != b[0]:
            edges.append((a, b) if a[0] < b[0] else (b, a))
    def y_at(edge, x):
        a, b = edge
        if x == a[0] or a[0] == b[0]:
            return a[1]
        if x == b[0]:
            return b[1]
        return a[1] + (b[1] - a[1]) * ((x - a[0]) / (b[0] - a[0]))
    def seam(x, low, high):
        ys = [low]
        ys.extend(p[1] for p in points if p[0] == x and low < p[1] < high)
        if high > low:
            ys.append(high)
        return sorted(ys)
    boxes = []
    for i in range(1, len(cuts)):
        left, right = cuts[i - 1], cuts[i]
        mid = (left + right) / 2
        active = [edge for edge in edges if edge[0][0] < mid < edge[1][0]]
        active.sort(key=lambda edge: y_at(edge, mid))
        if len(active) % 2:
            raise ValueError("Invalid outline intersections")
        for j in range(0, len(active), 2):
            left_ys = seam(left, y_at(active[j], left), y_at(active[j + 1], left))
            right_ys = seam(right, y_at(active[j], right), y_at(active[j + 1], right))
            low = min(left_ys[0], right_ys[0])
            high = max(left_ys[-1], right_ys[-1])
            y_mid = (low + high) / 2
            if high - low <= 1e-9 or right - left <= 1e-9:
                continue
            a = arc * mid
            da = arc * (right - left) / 2
            center = [width * mid, height * (low + high) / 2, 0]
            extent = [width * (right - left) / 2, height * (high - low) / 2, half]
            rot = [0, 0, 0, 1]
            if arc:
                center[0] = radius * cos(da) * sin(a)
                center[2] = -radius * cos(da) * cos(a) - z_center
                extent[0] = (radius + half) * sin(da)
                extent[2] = half * cos(da)
                rot = [0, -sin(a / 2), 0, cos(a / 2)]
            if crown or lean:
                def place(u, v, thick):
                    x = (1 - u) * left + u * right
                    y0 = (1 - u) * left_ys[0] + u * right_ys[0]
                    y1 = (1 - u) * left_ys[-1] + u * right_ys[-1]
                    py = (1 - v) * y0 + v * y1
                    tuck = (py + .5) * lean
                    if not crown:
                        if not arc:
                            return (width * x, height * py, thick + tuck)
                        return ((radius - thick) * sin(x * arc), height * py,
                                -(radius - thick) * cos(x * arc) - z_center + tuck)
                    theta = x * arc
                    phi = py * crown
                    px = radius * sin(theta) if arc else width * x
                    yy = crown_radius * sin(phi)
                    sag = -crown_radius * (cos(phi) - cos(crown / 2)) - crown_shift + tuck
                    across = (width, 0, 0)
                    along = (0, crown_radius * cos(phi), crown_radius * sin(phi))
                    if arc:
                        sag -= radius * (cos(theta) - cos(arc / 2))
                        across = (radius * cos(theta), 0, radius * sin(theta))
                    normal = unit(cross(across, along))
                    return tuple(p + n * thick for p, n in zip((px, yy, sag), normal))
                samples = [place(iu / 4, iv / 4, thick)
                           for iu in range(5) for iv in range(5) for thick in (-half, half)]
                lo = [min(p[k] for p in samples) for k in range(3)]
                hi = [max(p[k] for p in samples) for k in range(3)]
                center = [(a + b) / 2 for a, b in zip(lo, hi)]
                extent = [max(.0005, (b - a) / 2) for a, b in zip(lo, hi)]
                rot = [0, 0, 0, 1]
            boxes.append(dict(center=center, half=extent, rot=rot))
            if len(boxes) > 256:
                raise ValueError("Too many profile boxes; simplify or set collision_boxes")
    return boxes


def _quat_matrix(q):
    x, y, z, w = (float(v) for v in q)
    n = sqrt(x * x + y * y + z * z + w * w)
    if n <= 1e-12:
        raise ValueError("Collision rotation must be a unit quaternion")
    x, y, z, w = x / n, y / n, z / n, w / n
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
            (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
            (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))


def _solid_records(part):
    """World-space oriented boxes that clearance is allowed to treat as solid."""
    shape = part.get("shape")
    outlined = shape == "profile_plate" or (shape == "bent_plate" and part.get("outline"))
    if outlined:
        raw = part["collision_boxes"] if part.get("collision_boxes") else profile_boxes(part)
        origin, basis = local_frame(part)
        placed = []
        for box in raw:
            local_rot = _quat_matrix(box.get("rot", (0, 0, 0, 1)))
            placed.append((point((origin, basis), vec(box["center"])),
                           list(zip(*mm(basis, local_rot))),
                           vec(box["half"])))
        return placed
    origin, basis = local_frame(part)
    return [(origin, list(zip(*basis)), [value * .5 for value in clearance_size(part)])]


def _box_gap(a, b):
    offset = sub(a[0], b[0])
    def radius(box, axis):
        return sum(abs(dot(direction, axis)) * half for direction, half in zip(box[1], box[2]))
    candidates = a[1] + b[1] + [cross(x, y) for x in a[1] for y in b[1]]
    return max(abs(dot(offset, n)) - radius(a, n) - radius(b, n)
               for n in (unit(v) for v in candidates if length(v) > 1e-7))


def clearance_size(part):
    """Conservative whole-part bounds, including the bow between arc ends."""
    shape = part.get("shape")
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
    crown_deg = scalar(part.get("crown_deg", 0))
    if crown_deg:
        if not 0 < crown_deg <= 180:
            raise ValueError("crown_deg must be 0 to 180")
        bow = radians(crown_deg) / 2
        bow_radius = y / (2 * sin(bow))
        if bow_radius <= z / 2:
            raise ValueError("Crown reaches the bend centre")
        depth += bow_radius * (1 - cos(bow))
    return (span, y, depth) if plate else (x, span, depth)


def projection_gap(a,b):
    """Separating-axis gap. Nonpositive means overlap or contact.

    An outlined plate is the union of its solid strips, so a notch is empty.
    Other shapes keep one box around clearance_size.
    """
    return min(_box_gap(left, right) for left in _solid_records(a) for right in _solid_records(b))
