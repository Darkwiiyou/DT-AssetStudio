#pragma once

// Included by model.hpp after the vertex, pose and JSON helpers.
namespace studio::profile {
inline void preset(J &item) {
  item["shape"] = "profile_plate";
  item["size"] = V{.8, .5, .02};
  item["arc_deg"] = 0;
  item["outline"] = {{0, 0}, {1, 0}, {1, .55, 1, 1}, {.6, 1}, {0, .7}};
}

struct Point {
  double x, y;
};
constexpr double eps = 1e-9;

inline double turn(Point a, Point b, Point c) {
  return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
}

inline bool intersects(Point a, Point b, Point c, Point d) {
  auto overlaps = [](double a, double b, double c, double d) {
    return std::max(std::min(a, b), std::min(c, d)) <=
           std::min(std::max(a, b), std::max(c, d)) + eps;
  };
  auto straddles = [](double a, double b) {
    return std::min(a, b) <= 1e-12 && std::max(a, b) >= -1e-12;
  };
  return overlaps(a.x, b.x, c.x, d.x) && overlaps(a.y, b.y, c.y, d.y) &&
         straddles(turn(a, b, c), turn(a, b, d)) &&
         straddles(turn(c, d, a), turn(c, d, b));
}

// A control point belongs to the edge leaving the current anchor.
inline Point sample(const J &a, const J &b, double t) {
  const double u = 1 - t;
  auto coord = [&](int k) {
    double x = a[k].get<double>(), y = b[k].get<double>();
    return a.size() == 2
               ? u * x + t * y
               : u * u * x + 2 * t * u * a[k + 2].get<double>() + t * t * y;
  };
  return {coord(0), coord(1)};
}

inline std::vector<Point> polygon(const J &outline, int steps) {
  require(outline.is_array() && outline.size() >= 3 && outline.size() <= 64,
          "Outline needs 3 to 64 points");
  for (const auto &p : outline) {
    require(p.is_array() && (p.size() == 2 || p.size() == 4),
            "Use [x,y] or [x,y,control_x,control_y] in outline");
    for (const auto &v : p)
      require(v.is_number() && std::abs(v.get<double>()) <= 10000,
              "Outline coordinates must be numbers within +/-10000");
  }
  std::vector<Point> points;
  for (size_t i = 0; i < outline.size(); ++i) {
    const auto &p = outline[i];
    int n = p.size() == 4 ? steps : 1;
    for (int j = 0; j < n; ++j)
      points.push_back(
          sample(p, outline[(i + 1) % outline.size()], double(j) / n));
  }
  require(points.size() <= 512,
          "Reduce curve_steps or use fewer curved edges (512 samples max)");
  Point lo = points.front(), hi = lo;
  for (auto p : points) {
    lo = {std::min(lo.x, p.x), std::min(lo.y, p.y)};
    hi = {std::max(hi.x, p.x), std::max(hi.y, p.y)};
  }
  require(hi.x - lo.x > eps && hi.y - lo.y > eps,
          "Outline must have width and height");
  for (auto &p : points) {
    p.x = (p.x - lo.x) / (hi.x - lo.x) - .5;
    p.y = (p.y - lo.y) / (hi.y - lo.y) - .5;
  }
  const size_t n = points.size();
  double area = 0;
  for (size_t i = 0; i < n; ++i) {
    Point a = points[i], b = points[(i + 1) % n], c = points[(i + 2) % n];
    require(std::hypot(b.x - a.x, b.y - a.y) > eps,
            "Duplicate outline point; closure is automatic");
    require(std::abs(turn(a, b, c)) > 1e-12 ||
                (b.x - a.x) * (c.x - b.x) + (b.y - a.y) * (c.y - b.y) >= 0,
            "Outline doubles back on itself");
    area += a.x * b.y - a.y * b.x;
    for (size_t j = i + 2; j < n; ++j) {
      if (i == 0 && j == n - 1)
        continue;
      require(!intersects(a, b, points[j], points[(j + 1) % n]),
              "Outline edges cross or touch");
    }
  }
  require(std::abs(area) > eps, "Outline has no usable area");
  if (area < 0)
    std::reverse(points.begin(), points.end());
  return points;
}

struct Edge {
  Point a, b; // left to right
  double y(double x) const {
    if (x == a.x)
      return a.y;
    if (x == b.x)
      return b.y;
    return a.y + (b.y - a.y) * ((x - a.x) / (b.x - a.x));
  }
};

template <class Triangle> J build(const J &part, V size, Triangle tri) {
  auto count = [&](const char *key, int fallback, int low, int high) {
    auto v = part.value(key, J(fallback));
    require(v.is_number_integer() && v >= low && v <= high,
            std::string(key) + " must be an integer from " +
                std::to_string(low) + " to " + std::to_string(high));
    return v.get<int>();
  };
  const int spans = count("segments", 8, 3, 64);
  auto points = polygon(part.at("outline"), count("curve_steps", 6, 2, 32));
  const bool bent = part.at("shape") == "bent_plate";
  const auto angle = part.value("arc_deg", J(bent ? 90 : 0));
  require(angle.is_number() &&
              ((!bent && angle == 0) || (angle >= 5 && angle <= 180)),
          "Use 0 for a flat profile_plate or 5 to 180 degrees for a bend");
  const double arc = angle.get<double>() * std::numbers::pi / 180;
  const double half = size[2] / 2;
  const double radius = arc ? size[0] / (2 * sin(arc / 2)) : 0;
  require(!arc || radius > half, "Profile thickness reaches bend centre");
  double crownDeg = part.value("crown_deg", 0.0);
  require(!part.contains("crown_deg") || part.at("crown_deg").is_number(),
          "crown_deg must be numeric");
  require(crownDeg >= 0 && crownDeg <= 180, "crown_deg must be 0 to 180");
  const double crownAngle = crownDeg * std::numbers::pi / 180;
  const double crownRadius = crownAngle ? size[1] / (2 * sin(crownAngle / 2)) : 0;
  require(!crownAngle || crownRadius > half, "Crown reaches the bend centre");
  double leanDeg = part.value("lean_deg", 0.0);
  require(!part.contains("lean_deg") || part.at("lean_deg").is_number(),
          "lean_deg must be numeric");
  require(std::abs(leanDeg) <= 60, "lean_deg must be -60 to 60");
  const double lean = std::tan(leanDeg * std::numbers::pi / 180) * size[1];
  int crownSteps = 1;
  if (crownAngle)
    crownSteps = count("crown_segments", 4, 2, 32);

  // Cut at every boundary event and regular bend station. Within a strip
  // the outline consists of disjoint trapezoids, including triangular tips.
  std::vector<double> cuts;
  for (auto p : points)
    cuts.push_back(p.x);
  for (int i = 1; i < spans; ++i) {
    double x = double(i) / spans - .5;
    // Avoid microscopic strips when a float-edited anchor is nearly on a
    // regular division. Keep the actual anchor, not the generated division.
    if (std::none_of(points.begin(), points.end(),
                     [&](Point p) { return std::abs(p.x - x) < 1e-7; }))
      cuts.push_back(x);
  }
  std::sort(cuts.begin(), cuts.end());
  cuts.erase(
      std::unique(cuts.begin(), cuts.end(),
                  [](double a, double b) { return std::abs(b - a) < eps; }),
      cuts.end());
  for (auto &p : points) {
    auto it = std::lower_bound(cuts.begin(), cuts.end(), p.x);
    if (it != cuts.begin() && p.x - *(it - 1) < eps)
      --it;
    p.x = *it;
  }
  const double crown =
      *std::min_element(cuts.begin(), cuts.end(), [](double a, double b) {
        return std::abs(a) < std::abs(b);
      });
  const double zCenter = arc ? -((radius + half) * cos(crown * arc) +
                                 (radius - half) * cos(arc / 2)) /
                                   2
                             : 0;
  // A second bend about X, plus a lean that tucks +Y toward +Z. arc_deg
  // alone keeps the previous single-bend placement, including its centre.
  const double crownShift = crownAngle ? -crownRadius * (1 - cos(crownAngle / 2)) / 2 : 0;
  auto vertex = [&](Point p, double z) -> V {
    const double tuck = (p.y + .5) * lean;
    if (!crownAngle) {
      if (!arc)
        return {size[0] * p.x, size[1] * p.y, z + tuck};
      return {(radius - z) * sin(p.x * arc), size[1] * p.y,
              -(radius - z) * cos(p.x * arc) - zCenter + tuck};
    }
    const double theta = p.x * arc, phi = p.y * crownAngle;
    const double x = arc ? radius * sin(theta) : size[0] * p.x;
    const double y = crownRadius * sin(phi);
    double sag = -crownRadius * (cos(phi) - cos(crownAngle / 2)) - crownShift + tuck;
    V across{size[0], 0, 0}, along{0, crownRadius * cos(phi), crownRadius * sin(phi)};
    if (arc) {
      sag += -radius * (cos(theta) - cos(arc / 2));
      across = {radius * cos(theta), 0, radius * sin(theta)};
    }
    return add({x, y, sag}, scale(normalize(cross(across, along)), z));
  };
  auto wall = [&](Point a, Point b) {
    for (int step = 0; step < crownSteps; ++step) {
      auto mix = [&](int i) {
        double t = double(i) / crownSteps;
        return Point{a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t};
      };
      Point p = mix(step), q = mix(step + 1);
      tri(vertex(p, -half), vertex(q, -half), vertex(q, half));
      tri(vertex(p, -half), vertex(q, half), vertex(p, half));
    }
  };
  auto skin = [&](Point a, Point b, Point c) {
    auto at = [&](int i, int j) {
      double u = double(i) / crownSteps, v = double(j) / crownSteps, w = 1 - u - v;
      return Point{w * a.x + u * b.x + v * c.x, w * a.y + u * b.y + v * c.y};
    };
    for (int i = 0; i < crownSteps; ++i)
      for (int j = 0; j < crownSteps - i; ++j) {
        Point p = at(i, j), q = at(i + 1, j), r = at(i, j + 1);
        tri(vertex(p, half), vertex(q, half), vertex(r, half));
        tri(vertex(p, -half), vertex(r, -half), vertex(q, -half));
        if (i + j + 1 < crownSteps) {
          Point s = at(i + 1, j + 1);
          tri(vertex(q, half), vertex(s, half), vertex(r, half));
          tri(vertex(q, -half), vertex(r, -half), vertex(s, -half));
        }
      }
  };
  std::vector<Edge> edges;
  for (size_t i = 0; i < points.size(); ++i) {
    Point a = points[i], b = points[(i + 1) % points.size()];
    if (a.x == b.x)
      wall(a, b);
    else
      edges.push_back(a.x < b.x ? Edge{a, b} : Edge{b, a});
  }
  // Split vertical seams at *all* incident corners so adjacent faces share
  // complete edges even where a notch divides one strip into several.
  auto seam = [&](double x, double low, double high) {
    std::vector<double> ys{low};
    for (auto p : points)
      if (p.x == x && p.y > low && p.y < high)
        ys.push_back(p.y);
    if (high > low)
      ys.push_back(high);
    std::sort(ys.begin(), ys.end());
    return ys;
  };
  J boxes = J::array();
  const bool fit =
      part.value("collision", true) && !part.contains("collision_boxes");
  for (size_t i = 1; i < cuts.size(); ++i) {
    double l = cuts[i - 1], r = cuts[i], mid = (l + r) / 2;
    std::vector<Edge> active;
    for (auto edge : edges)
      if (edge.a.x < mid && edge.b.x > mid)
        active.push_back(edge);
    std::sort(active.begin(), active.end(),
              [&](Edge a, Edge b) { return a.y(mid) < b.y(mid); });
    require(active.size() % 2 == 0, "Invalid outline intersections");
    for (size_t j = 0; j < active.size(); j += 2) {
      auto left = seam(l, active[j].y(l), active[j + 1].y(l));
      auto right = seam(r, active[j].y(r), active[j + 1].y(r));
      wall({l, left.front()}, {r, right.front()});
      wall({r, right.back()}, {l, left.back()});
      for (size_t k = 1; k < left.size(); ++k)
        skin({l, left[k - 1]}, {r, right.front()}, {l, left[k]});
      for (size_t k = 1; k < right.size(); ++k)
        skin({l, left.back()}, {r, right[k - 1]}, {r, right[k]});
      if (!fit)
        continue;
      require(boxes.size() < 256,
              "Too many profile boxes; simplify or set collision_boxes");
      double low = std::min(left.front(), right.front()),
             high = std::max(left.back(), right.back());
      double a = arc * mid, da = arc * (r - l) / 2;
      const double yMid = (low + high) / 2;
      V center{size[0] * mid, size[1] * yMid, 0};
      V extent{size[0] * (r - l) / 2, size[1] * (high - low) / 2, half};
      if (arc) {
        center[0] = radius * cos(da) * sin(a);
        center[2] = -radius * cos(da) * cos(a) - zCenter;
        extent[0] = (radius + half) * sin(da);
        extent[2] = half * cos(da);
      }
      Q rotation{0, -sin(a / 2), 0, cos(a / 2)};
      if (crownAngle || lean) {
        Point quad[4] = {{l, left.front()}, {r, right.front()}, {r, right.back()}, {l, left.back()}};
        V lo = vertex(quad[0], 0), hi = lo;
        for (int iu = 0; iu <= 4; ++iu)
          for (int iv = 0; iv <= 4; ++iv)
            for (double z : {-half, half}) {
              double u = iu / 4.0, v = iv / 4.0;
              double y0 = (1 - u) * quad[0].y + u * quad[1].y;
              double y1 = (1 - u) * quad[3].y + u * quad[2].y;
              V point = vertex({(1 - u) * l + u * r, (1 - v) * y0 + v * y1}, z);
              for (int k = 0; k < 3; ++k) {
                lo[k] = std::min(lo[k], point[k]);
                hi[k] = std::max(hi[k], point[k]);
              }
            }
        center = scale(add(lo, hi), .5);
        extent = scale(sub(hi, lo), .5);
        for (double &h : extent)
          h = std::max(h, .0005);
        rotation = {0, 0, 0, 1};
      }
      boxes.push_back({{"center", center}, {"half", extent}, {"rot", rotation}});
    }
  }
  return boxes;
}
} // namespace studio::profile
