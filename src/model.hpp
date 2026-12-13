#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <nlohmann/json.hpp>
#include <numbers>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>
#include <windows.h>
namespace studio {
using J = nlohmann::json;
namespace fs = std::filesystem;
using V = std::array<double, 3>;
using Q = std::array<double, 4>;
using RGB = std::array<int, 3>;
inline const std::map<std::string, RGB> palette = {
    {"industrial_yellow", {224, 158, 26}},
    {"graphite", {56, 61, 65}},
    {"track_steel", {77, 81, 82}},
    {"timber", {146, 106, 67}},
    {"rubber", {40, 43, 42}},
    {"feeder_green", {67, 113, 71}},
    {"glass_blue", {94, 128, 139}},
    {"cab_navy", {34, 47, 69}},
    {"primer_red", {145, 65, 49}},
    {"worn_edge", {157, 158, 150}}};
inline void require(bool ok, const std::string &reason) {
  if (!ok)
    throw std::runtime_error(reason);
}
inline fs::path liveInbox() {
  auto base = _wgetenv(L"LOCALAPPDATA");
  if (!base || !*base) base = _wgetenv(L"APPDATA");
  auto dir = (base && *base ? fs::path(base) : fs::temp_directory_path()) / L"DirtyTools";
  fs::create_directories(dir);
  return dir / L"asset-live.json";
}
inline V add(V a, V b) { return {a[0] + b[0], a[1] + b[1], a[2] + b[2]}; }
inline V sub(V a, V b) { return {a[0] - b[0], a[1] - b[1], a[2] - b[2]}; }
inline V scale(V a, double k) { return {a[0] * k, a[1] * k, a[2] * k}; }
inline double dot(V a, V b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
inline V cross(V a, V b) {
  return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
          a[0] * b[1] - a[1] * b[0]};
}
inline Q mul(Q a, Q b) {
  V u{a[0], a[1], a[2]}, v{b[0], b[1], b[2]};
  auto t = add(add(scale(u, b[3]), scale(v, a[3])), cross(u, v));
  return {t[0], t[1], t[2], a[3] * b[3] - dot(u, v)};
}
inline V rotate(Q q, V v) {
  Q p = mul(mul(q, {v[0], v[1], v[2], 0}), {-q[0], -q[1], -q[2], q[3]});
  return {p[0], p[1], p[2]};
}
inline V normalize(V a) {
  double length = sqrt(dot(a, a));
  require(length > 1e-12, "Cannot normalize a zero vector");
  return scale(a, 1 / length);
}
// Local +X/+Y/+Z map onto the supplied part-space axes.
inline Q basisQuat(V x, V y, V z) {
  x = normalize(x);
  y = normalize(y);
  z = normalize(z);
  double m00 = x[0], m01 = y[0], m02 = z[0];
  double m10 = x[1], m11 = y[1], m12 = z[1];
  double m20 = x[2], m21 = y[2], m22 = z[2];
  double trace = m00 + m11 + m22;
  Q q;
  if (trace > 0) {
    double s = .5 / sqrt(trace + 1);
    q = {(m21 - m12) * s, (m02 - m20) * s, (m10 - m01) * s, .25 / s};
  } else if (m00 > m11 && m00 > m22) {
    double s = 2 * sqrt(1 + m00 - m11 - m22);
    q = {.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s};
  } else if (m11 > m22) {
    double s = 2 * sqrt(1 + m11 - m00 - m22);
    q = {(m01 + m10) / s, .25 * s, (m12 + m21) / s, (m02 - m20) / s};
  } else {
    double s = 2 * sqrt(1 + m22 - m00 - m11);
    q = {(m02 + m20) / s, (m12 + m21) / s, .25 * s, (m10 - m01) / s};
  }
  double norm = sqrt(dot({q[0], q[1], q[2]}, {q[0], q[1], q[2]}) + q[3] * q[3]);
  return {q[0] / norm, q[1] / norm, q[2] / norm, q[3] / norm};
}
inline J fittedBox(const std::vector<V> &corners, Q q) {
  Q inv{-q[0], -q[1], -q[2], q[3]};
  V lo = rotate(inv, corners[0]), hi = lo;
  for (auto &corner : corners) {
    V local = rotate(inv, corner);
    for (int i = 0; i < 3; ++i) {
      lo[i] = std::min(lo[i], local[i]);
      hi[i] = std::max(hi[i], local[i]);
    }
  }
  V half = scale(sub(hi, lo), .5);
  for (double &h : half)
    h = std::max(h, .0005);
  return {{"center", rotate(q, scale(add(lo, hi), .5))}, {"half", half}, {"rot", q}};
}
inline Q orientation(V deg) {
  Q q{0, 0, 0, 1};
  for (int i = 0; i < 3; i++) {
    double a = deg[i] * 0.008726646259971648;
    Q axis{0, 0, 0, cos(a)};
    axis[i] = sin(a);
    q = mul(axis, q);
  }
  return q;
}
inline V vec(const J &j) {
  require(j.is_array() && j.size() == 3, "Expected three coordinates");
  for (const auto &x : j)
    require(x.is_number(), "Coordinate must be numeric");
  V v = j.get<V>();
  for (double x : v)
    require(std::isfinite(x) && fabs(x) <= 10000, "Coordinate exceeds range");
  return v;
}
inline bool id(const std::string &s) {
  static const std::set<std::string> reserved = {
      "con",  "prn",  "aux",  "nul",  "com1", "com2", "com3", "com4",
      "com5", "com6", "com7", "com8", "com9", "lpt1", "lpt2", "lpt3",
      "lpt4", "lpt5", "lpt6", "lpt7", "lpt8", "lpt9"};
  return !reserved.count(s) && !s.empty() && s.size() <= 31 &&
         std::all_of(s.begin(), s.end(), [](unsigned char c) {
           return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
         });
}
inline J part(std::string name = "body") {
  return {{"id", name},
          {"shape", "box"},
          {"position", V{0, 0, 0}},
          {"rotation", V{0, 0, 0}},
          {"size", V{1, 1, 1}},
          {"material", "industrial_yellow"},
          {"collision", true}};
}
inline J blank() {
  return {{"format", "dirtytools.asset/1"},
          {"id", "untitled"},
          {"parts", J::array({part()})}};
}
struct Pose {
  V p{};
  Q q{0, 0, 0, 1};
};
struct Face {
  V a, b, c, n;
  RGB color;
  int owner;
};
struct Model {
  std::vector<Face> faces;
  std::vector<Pose> poses;
  J boxes = J::array();
  J fit = J::array();
};
// Fits a part's posed collision boxes against that part's posed vertices.
// Each emitted box reports under (the fraction of the part's posed vertices
// outside that box), over (the furthest box corner to the nearest posed
// vertex, in metres) and volume (the box volume over the posed-vertex
// bounding-box volume). The part aggregate judges the union of the part's
// boxes: GOOD while under <= .05 and the worst corner distance is <= .35 of
// the bounding-box diagonal, ROUGH while under <= .20 and it is <= .60,
// otherwise BAD. A per-box verdict uses only its own corner distance on the
// same .35/.60 bounds; in a fitted multi-box part each box is expected to
// leave the other boxes' vertices outside, so per-box under is informational
// there. volume is informational too: sparse parts and deliberately small
// fitted proxies give legitimate ratios far from 1.
inline J boxFit(const std::string &name, const std::vector<V> &verts,
                const std::vector<J> &boxes) {
  require(!verts.empty() && !boxes.empty(), "Cannot fit empty geometry");
  V lo = verts[0], hi = verts[0];
  for (auto &v : verts)
    for (int i = 0; i < 3; i++) {
      lo[i] = std::min(lo[i], v[i]);
      hi[i] = std::max(hi[i], v[i]);
    }
  V extent = sub(hi, lo);
  double diag = std::max(sqrt(dot(extent, extent)), 1e-9);
  double bulk = extent[0] * extent[1] * extent[2];
  J detail = J::array();
  std::vector<char> covered(verts.size(), 0);
  double worst = 0, total = 0;
  for (auto &box : boxes) {
    auto center = box.at("center").get<V>();
    auto half = box.at("half").get<V>();
    Q rot = box.at("rot").get<Q>();
    Q inv{-rot[0], -rot[1], -rot[2], rot[3]};
    double vol = 8 * half[0] * half[1] * half[2], over = 0;
    int outside = 0;
    for (size_t i = 0; i < verts.size(); i++) {
      V local = rotate(inv, sub(verts[i], center));
      bool inside = true;
      for (int k = 0; k < 3; k++)
        if (fabs(local[k]) > half[k] + 1e-9) inside = false;
      if (inside) covered[i] = 1;
      else outside++;
    }
    total += vol;
    for (int mask = 0; mask < 8; mask++) {
      V corner;
      for (int k = 0; k < 3; k++)
        corner[k] = mask & (1 << k) ? half[k] : -half[k];
      corner = add(center, rotate(rot, corner));
      double nearest = 1e18;
      for (auto &v : verts) {
        V d = sub(corner, v);
        nearest = std::min(nearest, dot(d, d));
      }
      over = std::max(over, sqrt(nearest));
    }
    double span = over / diag;
    detail.push_back({{"under", double(outside) / verts.size()},
                      {"over", over},
                      {"volume", bulk > 0 ? vol / bulk : 0},
                      {"verdict", span <= .35 ? "GOOD" : span <= .60 ? "ROUGH" : "BAD"}});
    worst = std::max(worst, over);
  }
  int missed = 0;
  for (char c : covered)
    if (!c) missed++;
  double under = double(missed) / verts.size(), span = worst / diag;
  return {{"part", name},
          {"boxes", detail},
          {"under", under},
          {"over", worst},
          {"volume", bulk > 0 ? total / bulk : 0},
          {"verdict", under <= .05 && span <= .35 ? "GOOD"
                       : under <= .20 && span <= .60 ? "ROUGH" : "BAD"}};
}
// Sweep a rectangular or circular section. Vertices are already in metres;
// use the same rings for the shell, the end caps and the collision bounds.
template <class Triangle>
inline J sweepBend(const J &part, V size, Triangle tri) {
  const bool plate = part.at("shape") == "bent_plate";
  const auto name = part.at("id").get<std::string>();
  const auto count = part.value("segments", J(plate ? 8 : 12));
  require(count.is_number_integer() && count >= 3 && count <= 64,
          "Expected 3 to 64 integer segments in " + name);
  require(!part.contains("arc_deg") || part.at("arc_deg").is_number(),
          "Expected numeric arc_deg in " + name);
  const double degrees = part.value("arc_deg", 90.0);
  require(degrees >= 5 && degrees <= 180, "Expected 5 to 180 degrees in " + name);
  const int segments = count.get<int>();
  const int spans = plate ? segments : std::max(4, segments / 2);
  const int sides = plate ? 4 : segments;
  const double arc = degrees * std::numbers::pi / 180;
  const double radius = plate ? size[0] / (2 * sin(arc / 2)) : size[1];
  const double half = (plate ? size[2] : size[0]) / 2;
  require(radius > half, "Section reaches the bend centre in " + name);
  double crownDeg = 0;
  if (plate && part.contains("crown_deg")) {
    require(part.at("crown_deg").is_number(), "Expected numeric crown_deg in " + name);
    crownDeg = part.at("crown_deg").get<double>();
    require(crownDeg >= 0 && crownDeg <= 180, "crown_deg must be 0 to 180 in " + name);
  }
  if (plate && crownDeg > 0) {
    const auto rows = part.value("crown_segments", J(4));
    require(rows.is_number_integer() && rows >= 2 && rows <= 32,
            "crown_segments must be an integer from 2 to 32 in " + name);
    const int nv = rows.get<int>();
    const double crown = crownDeg * std::numbers::pi / 180;
    const double crownRadius = size[1] / (2 * sin(crown / 2));
    require(crownRadius > half, "Crown reaches the bend centre in " + name);
    const double shift = -radius * (1 - cos(arc / 2)) / 2 -
                         crownRadius * (1 - cos(crown / 2)) / 2;
    auto place = [&](double u, double v, double thick) {
      const double theta = u * arc, phi = v * crown;
      const V across{radius * cos(theta), 0, radius * sin(theta)};
      const V along{0, crownRadius * cos(phi), crownRadius * sin(phi)};
      const V normal = normalize(cross(across, along));
      const V mid{radius * sin(theta), crownRadius * sin(phi),
                  -radius * (cos(theta) - cos(arc / 2)) -
                      crownRadius * (cos(phi) - cos(crown / 2)) - shift};
      return add(mid, scale(normal, thick));
    };
    const int nu = spans;
    std::vector<V> grid((nu + 1) * (nv + 1) * 2);
    auto at = [&](int i, int j, int face) {
      return (i * (nv + 1) + j) * 2 + face;
    };
    for (int i = 0; i <= nu; ++i)
      for (int j = 0; j <= nv; ++j) {
        const double u = double(i) / nu - .5, v = double(j) / nv - .5;
        grid[at(i, j, 0)] = place(u, v, -half);
        grid[at(i, j, 1)] = place(u, v, half);
      }
    auto quad = [&](int a, int b, int c, int d) {
      tri(grid[a], grid[b], grid[c]);
      tri(grid[a], grid[c], grid[d]);
    };
    J boxes = J::array();
    const bool fit = part.value("collision", true) && !part.contains("collision_boxes");
    for (int i = 0; i < nu; ++i)
      for (int j = 0; j < nv; ++j) {
        const int a = at(i, j, 0), b = at(i + 1, j, 0), c = at(i + 1, j + 1, 0), d = at(i, j + 1, 0);
        quad(a, d, c, b);
        quad(at(i, j, 1), b + 1, c + 1, d + 1);
        if (!fit)
          continue;
        const double u = (i + .5) / nu - .5, v = (j + .5) / nv - .5;
        const double theta = u * arc, phi = v * crown;
        const V across = normalize({radius * cos(theta), 0, radius * sin(theta)});
        const V along = normalize({0, crownRadius * cos(phi), crownRadius * sin(phi)});
        std::vector<V> corners;
        for (int face : {0, 1})
          for (int ii : {i, i + 1})
            for (int jj : {j, j + 1})
              corners.push_back(grid[at(ii, jj, face)]);
        boxes.push_back(fittedBox(corners, basisQuat(across, along, cross(across, along))));
      }
    for (int i = 0; i < nu; ++i) {
      quad(at(i, 0, 0), at(i + 1, 0, 0), at(i + 1, 0, 1), at(i, 0, 1));
      quad(at(i + 1, nv, 0), at(i, nv, 0), at(i, nv, 1), at(i + 1, nv, 1));
    }
    for (int j = 0; j < nv; ++j) {
      quad(at(0, j + 1, 0), at(0, j, 0), at(0, j, 1), at(0, j + 1, 1));
      quad(at(nu, j, 0), at(nu, j + 1, 0), at(nu, j + 1, 1), at(nu, j, 1));
    }
    return boxes;
  }

  std::vector<V> vertices;
  vertices.reserve((spans + 1) * sides);
  for (int i = 0; i <= spans; ++i) {
    const double angle = arc * (double(i) / spans - .5);
    const double sn = sin(angle), cs = cos(angle);
    // Each section winds around the positive tangent, including at the ends.
    if (plate) {
      const double outer = radius + half, inner = radius - half, h = size[1] / 2;
      vertices.push_back({outer * sn, -h, -outer * cs});
      vertices.push_back({outer * sn,  h, -outer * cs});
      vertices.push_back({inner * sn,  h, -inner * cs});
      vertices.push_back({inner * sn, -h, -inner * cs});
    } else {
      for (int j = 0; j < sides; ++j) {
        const double a = 2 * std::numbers::pi * j / sides;
        const double r = radius + half * sin(a);
        vertices.push_back({half * cos(a), r * sn, -r * cs});
      }
    }
  }

  auto bounds = [&](int first, int last, Q inverse) {
    V lo = rotate(inverse, vertices[first]), hi = lo;
    for (int i = first + 1; i < last; ++i) {
      V v = rotate(inverse, vertices[i]);
      for (int k = 0; k < 3; ++k) {
        lo[k] = std::min(lo[k], v[k]);
        hi[k] = std::max(hi[k], v[k]);
      }
    }
    return std::array<V, 2>{scale(add(lo, hi), .5), scale(sub(hi, lo), .5)};
  };
  const V center = bounds(0, int(vertices.size()), {0, 0, 0, 1})[0];
  for (V &v : vertices)
    v = sub(v, center);

  J boxes = J::array();
  const bool fit = part.value("collision", true) && !part.contains("collision_boxes");
  for (int i = 0; i < spans; ++i) {
    const int start = i * sides;
    for (int j = 0; j < sides; ++j) {
      const int a = start + j, b = start + (j + 1) % sides;
      tri(vertices[a], vertices[b], vertices[b + sides]);
      tri(vertices[a], vertices[b + sides], vertices[a + sides]);
    }
    if (fit) {
      // The plate chord follows +X rotated about -Y; the elbow follows
      // +Y rotated about +X. Bound both end rings in that chord frame.
      const double mid = degrees * ((i + .5) / spans - .5);
      const Q q = orientation(plate ? V{0, -mid, 0} : V{mid, 0, 0});
      const auto [c, h] = bounds(start, start + 2 * sides, {-q[0], -q[1], -q[2], q[3]});
      boxes.push_back({{"center", rotate(q, c)}, {"half", h}, {"rot", q}});
    }
  }
  const int end = spans * sides;
  for (int j = 1; j < sides - 1; ++j) {
    tri(vertices[0], vertices[j + 1], vertices[j]);
    tri(vertices[end], vertices[end + j], vertices[end + j + 1]);
  }
  return boxes;
}

} // namespace studio
#include "profile_plate.hpp"
namespace studio {
inline Model compile(const J &doc, bool desktopInspection = false) {
  const bool assembly = doc.value("inspection_scene", false);
  require(!assembly || desktopInspection, "Open an individual asset to export or publish");
  require(doc.at("format") == "dirtytools.asset/1" &&
              id(doc.at("id").get<std::string>()),
          "Invalid format or asset ID");
  auto &parts = doc.at("parts");
  require(parts.is_array() && !parts.empty() && parts.size() <= (assembly ? 1536 : 768),
          assembly ? "Inspection scene exceeds 1536 parts" : "Use 1 to 768 parts");
  Model out;
  std::map<std::string, Pose> known;
  for (int index = 0; index < int(parts.size()); ++index) {
    auto &p = parts.at(index);
    auto name = p.at("id").get<std::string>();
    require(id(name) && !known.count(name),
            "Invalid or duplicate part ID: " + name);
    Pose pose{vec(p.at("position")), orientation(vec(p.at("rotation")))};
    auto parent = p.value("parent", std::string());
    if (!parent.empty()) {
      require(known.count(parent) > 0, "Parent must precede child: " + name);
      auto base = known.at(parent);
      pose = {add(base.p, rotate(base.q, pose.p)), mul(base.q, pose.q)};
    }
    known[name] = pose;
    out.poses.push_back(pose);
    V s = vec(p.at("size"));
    for (auto x : s)
      require(x >= .001 && x <= 100, "Size must be 0.001 to 100 m");
    auto mat = p.at("material").get<std::string>();
    require(palette.count(mat) > 0, "Unknown material: " + mat);
    auto color = palette.at(mat);
    auto kind = p.at("shape").get<std::string>();
    const bool profiled = kind == "profile_plate" || (kind == "bent_plate" && p.contains("outline"));
    const bool metric = profiled || kind == "bent_plate" || kind == "tube_bend";
    J bendBoxes;
    auto world = [&](V a) {
      if (!metric)
        for (int i = 0; i < 3; i++)
          a[i] *= s[i];
      return add(pose.p, rotate(pose.q, a));
    };
    std::vector<V> posed; // this part's posed corners, for the fit report
    auto tri = [&](V a, V b, V c) {
      a = world(a);
      b = world(b);
      c = world(c);
      auto n = cross(sub(b, a), sub(c, a));
      double length = sqrt(dot(n, n));
      require(length > 1e-12, "Degenerate triangle in " + name);
      require(out.faces.size() < (assembly ? 65536 : 32768), "Triangle budget exceeded");
      posed.push_back(a);
      posed.push_back(b);
      posed.push_back(c);
      out.faces.push_back({a, b, c, scale(n, 1 / length), color, index});
    };
    auto quad = [&](V a, V b, V c, V d) {
      tri(a, b, c);
      tri(a, c, d);
    };
    if (kind == "box" || kind == "wedge") {
      V a{-.5, -.5, -.5}, b{.5, -.5, -.5}, c{.5, -.5, .5}, d{-.5, -.5, .5},
          e{-.5, .5, -.5}, f{.5, .5, -.5}, g{.5, .5, .5}, h{-.5, .5, .5};
      quad(a, b, c, d);
      quad(a, e, f, b);
      if (kind == "box") {
        quad(e, h, g, f);
        quad(d, c, g, h);
        quad(a, d, h, e);
        quad(b, f, g, c);
      } else {
        quad(e, d, c, f);
        tri(a, d, e);
        tri(b, f, c);
      }
    } else if (kind == "cylinder") {
      require(!p.contains("segments") || p["segments"].is_number_integer(),
              "Cylinder segments must be an integer");
      int seg = p.value("segments", 12);
      require(seg >= 3 && seg <= 64, "Cylinder needs 3 to 64 segments");
      for (int i = 0; i < seg; i++) {
        double a = i * 6.283185307179586 / seg,
               b = (i + 1) * 6.283185307179586 / seg;
        V l{cos(a) * .5, -.5, sin(a) * .5}, r{cos(b) * .5, -.5, sin(b) * .5},
            u = l, v = r;
        u[1] = v[1] = .5;
        quad(l, u, v, r);
        tri({0, .5, 0}, v, u);
        tri({0, -.5, 0}, l, r);
      }
    } else if (profiled) {
      require(p.contains("outline"), "Missing outline in " + name);
      bendBoxes = profile::build(p, s, tri);
    } else if (metric) {
      bendBoxes = sweepBend(p, s, tri);
    } else if (kind == "mesh") {
      auto &vs = p.at("vertices");
      auto &ts = p.at("triangles");
      require(vs.is_array() && vs.size() >= 3 && vs.size() <= 2048 &&
                  ts.is_array() && !ts.empty() && ts.size() <= 4096,
              "Invalid custom mesh count");
      std::vector<V> verts;
      for (auto &j : vs) {
        auto v = vec(j);
        for (auto x : v)
          require(fabs(x) <= .5,
                  "Custom mesh coordinates must lie within +/-0.5");
        verts.push_back(v);
      }
      for (auto &t : ts) {
        require(t.is_array() && t.size() == 3, "Expected triangle triplet");
        for (auto &i : t)
          require(i.is_number_integer() && i.get<long long>() >= 0 &&
                      i.get<long long>() < (long long)verts.size(),
                  "Invalid triangle index");
        tri(verts[t[0].get<int>()], verts[t[1].get<int>()],
            verts[t[2].get<int>()]);
      }
    } else
      throw std::runtime_error("Unknown shape: " + kind);
    size_t boxStart = out.boxes.size();
    if (p.contains("collision_boxes") || !bendBoxes.empty()) {
      const auto &boxes = p.contains("collision_boxes") ? p.at("collision_boxes") : bendBoxes;
      require(boxes.is_array() && !boxes.empty() && boxes.size() <= 256,
              "Use 1 to 256 local collision boxes in " + name);
      for (const auto &box : boxes) {
        auto center = vec(box.at("center")), half = vec(box.at("half"));
        for (double h : half)
          require(h > 0 && h <= 100, "Invalid collision half extent in " + name);
        Q rotation{0, 0, 0, 1};
        if (box.contains("rot")) {
          const auto &values = box.at("rot");
          require(values.is_array() && values.size() == 4,
                  "Expected XYZW collision rotation in " + name);
          rotation = values.get<Q>();
          double norm = 0;
          for (double v : rotation) norm += v * v;
          require(std::isfinite(norm) && fabs(norm - 1) < .001,
                  "Collision rotation must be a unit quaternion in " + name);
          for (double &v : rotation) v /= sqrt(norm);
        }
        if (p.value("collision", true))
          out.boxes.push_back({{"part", name}, {"center", add(pose.p, rotate(pose.q, center))},
                               {"half", half}, {"rot", mul(pose.q, rotation)}});
      }
    } else if (p.value("collision", true)) {
      out.boxes.push_back({{"part", name}, {"center", pose.p},
                           {"half", scale(s, .5)}, {"rot", pose.q}});
    }
    if (out.boxes.size() > boxStart) {
      std::vector<J> emitted(out.boxes.begin() + boxStart, out.boxes.end());
      out.fit.push_back(boxFit(name, posed, emitted));
    }
  }
  return out;
}
inline std::string read(const fs::path &p) {
  require(fs::file_size(p) <= 4 * 1024 * 1024, "Project exceeds 4 MiB");
  std::ifstream f(p, std::ios::binary);
  require(bool(f), "Cannot open project");
  return {std::istreambuf_iterator<char>(f), {}};
}
inline void atomic(const fs::path &p, const std::string &b) {
  auto t = p;
  t += L"." + std::to_wstring(GetCurrentProcessId()) + L".tmp";
  {
    std::ofstream f(t, std::ios::binary | std::ios::trunc);
    f.write(b.data(), b.size());
    f.close();
    require(bool(f), "Write failed");
  }
  if (!MoveFileExW(t.c_str(), p.c_str(),
                   MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
    DeleteFileW(t.c_str());
    throw std::runtime_error("File replacement failed");
  }
}
inline std::string digm(const Model &m, const std::string &id) {
  std::string data = "DIGM";
  auto put = [&](auto v) {
    data.append(reinterpret_cast<const char *>(&v), sizeof(v));
  };
  uint32_t n = uint32_t(m.faces.size() * 3);
  for (uint32_t v : {2u, 1u, 1u, n, n})
    put(v);
  char name[32]{};
  memcpy(name, id.data(), id.size());
  data.append(name, 32);
  put(int32_t(-1));
  for (float v : {0.f, 0.f, 0.f, 0.f, 0.f, 0.f, 1.f})
    put(v);
  for (uint32_t v : {0u, 10u, 0u, n, 0u})
    put(v);
  for (auto &f : m.faces)
    for (auto &v : {f.a, f.b, f.c}) {
      for (double a : v)
        put(float(a));
      for (double a : f.n)
        put(float(a));
      for (int c : f.color)
        put(uint8_t(c));
      put(uint8_t(255));
    }
  for (uint32_t i = 0; i < n; i++)
    put(i);
  return data;
}
inline void exportTo(const J &doc, const fs::path &dir) {
  auto m = compile(doc);
  auto id = doc.at("id").get<std::string>();
  fs::create_directories(dir);
  atomic(dir / (id + ".mesh"), digm(m, id));
  atomic(dir / (id + ".collision.json"), m.boxes.dump(2));
}
} // namespace studio
