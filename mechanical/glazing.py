"""Cab glazing with a constant radial thickness. The mount is the crown of the pane."""
import math

try:
    from .frames import Y, axis_angle, mm, point
except ImportError:
    from frames import Y, axis_angle, mm, point


class Pane:
    def __init__(self, ctx, p, curved):
        self.ctx = ctx
        self.mount, = ctx.sockets("opening")
        self.frame = ctx.frame(self.mount)
        self.radius = 0.
        self.angle = 0.
        self.width = self.arc = p["width"]
        self.height = p["height"]
        self.thickness = p["thickness"]
        self.pieces = 0
        self.max_angle = 0.
        count = 1
        if curved:
            count = int(p["segments"])
            if p["curve_mode"] == "radius":
                self.radius = p["radius"]
                if self.width / (2 * self.radius) >= 1:
                    raise ValueError("radius must exceed half the installed chord width")
                self.angle = 2 * math.asin(self.width / (2 * self.radius))
            else:
                self.angle = math.radians(p["angle_deg"])
                self.radius = self.width / (2 * math.sin(self.angle / 2))
            if self.angle > math.radians(150) + 1e-12:
                raise ValueError("windshield wrap exceeds the 150-degree template limit")
            self.arc = self.radius * self.angle
        self.cuts = [-self.arc / 2 + self.arc * i / count for i in range(1, count)]

    def sector(self, key, u0, u1, low, high, depth, material, collide):
        """Use chord-local bounds: each exported box hugs one facet of the bend."""
        r = self.radius
        if r and depth / 2 >= r:
            raise ValueError("rim or glass extends through the curvature center")
        breaks = [u0] + sorted(u for u in self.cuts if u0 + 1e-9 < u < u1 - 1e-9) + [u1]
        for i, (left, right) in enumerate(zip(breaks, breaks[1:])):
            mid = (left + right) / 2
            angle = mid / r if r else 0.
            align = axis_angle(Y, math.degrees(angle))
            if r:
                eff = (right - left) / r
                self.max_angle = max(self.max_angle, eff)
                # cos(a)-1 without loss of precision for shallow bends
                anchor = (r * math.sin(angle), 0, -2 * r * math.sin(angle/2)**2)
            else:
                anchor = (mid, 0, 0)

            def corner(u, y, d):
                if not r:
                    return (u - mid, y, d)
                a = (u-mid) / r
                return ((r+d) * math.sin(a), y, d * math.cos(a) - 2*r*math.sin(a/2)**2)

            vertices = [corner(u, y, d) for d in (depth/2, -depth/2)
                        for u, y in ((left, low), (right, low), (right, high), (left, high))]
            quads = [(0,1,2,3), (4,7,6,5), (4,5,1,0), (3,2,6,7)]
            if i == 0:
                quads.append((4,0,3,7))
            if i == len(breaks)-2:
                quads.append((1,5,6,2))
            triangles = [face for a,b,c,d in quads for face in ([a,b,c], [a,c,d])]
            ranges = [(min(row), max(row)) for row in zip(*vertices)]
            center = tuple((lo+hi)/2 for lo,hi in ranges)
            sizes = tuple(max(.001, hi-lo) for lo,hi in ranges)
            normalized = [[max(-.5, min(.5, (v-c)/s)) for v,c,s in zip(vtx, center, sizes)] for vtx in vertices]
            local_center = point((anchor, align), center)
            suffix = key if len(breaks) == 2 else f"{key}_{i:02d}"
            self.ctx.part(suffix, self.mount, "mesh", sizes, point(self.frame, local_center),
                          mm(self.frame[1], align), material, collide, vertices=normalized, triangles=triangles)
            self.pieces += 1


def glazing(ctx, p, *, curved=False, divided=False):
    pane = Pane(ctx, p, curved)
    half = pane.arc / 2
    high = pane.height / 2
    rim = p["frame_width"] if p["frame"] else 0.
    seal = p["gasket_width"] if p["gasket"] else 0.
    inset = rim + seal
    middle = p["mullion_width"]/2 if divided else 0.
    if inset >= high - .001 or inset + middle + (seal if divided else 0) >= half - .001:
        raise ValueError("frame, seal or mullion leaves no clear glass opening")
    # Ring edges, panes and mullions share the exact same angular stations. This
    # keeps a coarse-tessellated seal from cutting across the edge of the glass.
    for x in (half-rim, half-inset, middle, middle+seal if divided else half):
        if 0 < x < half:
            pane.cuts.extend((-x,x))
    pane.cuts = sorted(set(round(u,12) for u in pane.cuts))

    def ring(prefix, outer, width, depth, color):
        if width == 0:
            return
        w, h = half-outer, high-outer
        for suffix, left, right, bottom, top in (
                ("sill", -w,w,-h,-h+width), ("head", -w,w,h-width,h),
                ("left", -w,-w+width,-h+width,h-width), ("right",w-width,w,-h+width,h-width)):
            pane.sector(prefix+suffix, left, right, bottom, top, depth, color, p["frame_collision"])

    ring("rim_", 0., rim, p["frame_depth"], "graphite")
    ring("seal_", rim, seal, p["thickness"]+2*p["gasket_lip"], "rubber")
    left, right = -half+inset, half-inset
    bottom, top = -high+inset, high-inset
    if divided:
        pane.sector("mullion", -middle,middle,bottom,top,p["frame_depth"],"graphite",p["frame_collision"])
        if seal:
            for key,u in (("bead_l",-middle-seal), ("bead_r",middle)):
                pane.sector(key,u,u+seal,bottom,top,p["thickness"]+2*p["gasket_lip"],"rubber",p["frame_collision"])
        spans = [("glass_l", left, -middle-seal), ("glass_r", middle+seal, right)]
    else:
        spans = [("glass",left,right)]
    for key,a,b in spans:
        pane.sector(key,a,b,bottom,top,p["thickness"],"glass_blue",p["glass_collision"])
    return dict(chord_width_m=pane.width, height_m=pane.height, arc_width_m=pane.arc,
                centerline_radius_m=pane.radius, wrap_deg=math.degrees(pane.angle),
                crown_m=2*pane.radius*math.sin(pane.angle/4)**2,
                max_chord_error_m=2*pane.radius*math.sin(pane.max_angle/4)**2,
                thickness_m=pane.thickness, glass_area_m2=sum(b-a for _,a,b in spans)*(top-bottom),
                panes=len(spans), mesh_parts=pane.pieces)


def flat_windshield(ctx, p):
    return glazing(ctx, p)


def curved_windshield(ctx, p):
    return glazing(ctx, p, curved=True)


def split_window(ctx, p):
    return glazing(ctx, p, divided=True)


GENERATORS = {"flat-windshield": flat_windshield, "curved-windshield": curved_windshield,
              "split-window": split_window}
