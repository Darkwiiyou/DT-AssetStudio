#include "model.hpp"
#include <iostream>
using namespace studio;

static void budgets(J &summary, const J &doc, const Model &m) {
  std::map<std::string, std::string> bodyOf;
  bool grouped = false;
  for (const auto &part : doc.at("parts")) {
    if (!part.contains("body") || !part.at("body").is_string())
      continue;
    auto body = part.at("body").get<std::string>();
    if (body.empty())
      continue;
    bodyOf[part.at("id").get<std::string>()] = body;
    grouped = true;
  }
  std::map<std::string, int> perPart, perBody;
  for (const auto &box : m.boxes) {
    auto part = box.at("part").get<std::string>();
    perPart[part]++;
    if (!grouped)
      continue;
    auto owner = bodyOf.find(part);
    perBody[owner == bodyOf.end() ? part : owner->second]++;
  }
  int fullest = int(m.boxes.size());
  if (grouped) {
    fullest = 0;
    J bodies = J::object();
    for (const auto &row : perBody) {
      fullest = std::max(fullest, row.second);
      bodies[row.first] = std::to_string(row.second) + "/32";
    }
    summary["body_budgets"] = std::move(bodies);
  }
  summary["box_budget"] = std::to_string(fullest) + "/32";
  J warnings = J::array();
  if (!grouped && m.boxes.size() > 32)
    warnings.push_back(std::to_string(m.boxes.size()) +
                       " box colliders exceed the native "
                       "32-box rigid-body limit");
  if (grouped)
    for (const auto &row : perBody)
      if (row.second > 32)
        warnings.push_back(row.first + ": " + std::to_string(row.second) +
                           " collision boxes exceed the native "
                           "32-box rigid-body limit");
  for (const auto &row : perPart)
    if (row.second > 32)
      warnings.push_back(row.first + " contributes " +
                         std::to_string(row.second) +
                         " boxes toward one body's 32-box limit");
  for (const auto &part : doc.at("parts")) {
    if (part.value("shape", std::string()) != "tube_bend")
      continue;
    V size = vec(part.at("size"));
    if (std::fabs(size[0] - size[2]) > 1e-4)
      warnings.push_back(
          part.at("id").get<std::string>() +
          ": tube_bend diameter is the first size value; the third differs and is not used");
  }
  if (!warnings.empty())
    summary["warnings"] = std::move(warnings);
}

static J vec3(V v) { return J::array({v[0], v[1], v[2]}); }

static void grow(V &lo, V &hi, V v) {
  for (int i = 0; i < 3; i++) {
    lo[i] = std::min(lo[i], v[i]);
    hi[i] = std::max(hi[i], v[i]);
  }
}

static J extent(V lo, V hi) {
  return {{"min", vec3(lo)}, {"max", vec3(hi)}, {"size", vec3(sub(hi, lo))}};
}

static J boundsReport(const J &doc, const Model &m) {
  require(!m.faces.empty(), "Cannot bound empty geometry");
  V lo = m.faces[0].a, hi = lo;
  const auto &parts = doc.at("parts");
  std::vector<char> seen(parts.size(), 0);
  std::vector<V> partLo(parts.size()), partHi(parts.size());
  for (const auto &face : m.faces)
    for (V v : {face.a, face.b, face.c}) {
      grow(lo, hi, v);
      if (!seen[face.owner]) {
        partLo[face.owner] = partHi[face.owner] = v;
        seen[face.owner] = 1;
      } else
        grow(partLo[face.owner], partHi[face.owner], v);
    }
  J listed = J::array();
  for (size_t i = 0; i < seen.size(); i++)
    if (seen[i])
      listed.push_back({{"id", parts.at(i).at("id")},
                        {"bounds", extent(partLo[i], partHi[i])}});
  return {{"asset", doc.at("id")}, {"bounds", extent(lo, hi)}, {"parts", listed}};
}

// Positive when the boxes are apart. The magnitude of a negative result is
// how far the boxes interpenetrate along the tightest separating axis.
static double separation(V ca, V ha, Q qa, V cb, V hb, Q qb) {
  V ax[3], bx[3];
  for (int i = 0; i < 3; i++) {
    V basis{};
    basis[i] = 1;
    ax[i] = rotate(qa, basis);
    bx[i] = rotate(qb, basis);
  }
  V delta = sub(cb, ca);
  double best = -1e300;
  auto axis = [&](V n) {
    double len2 = dot(n, n);
    if (len2 < 1e-16)
      return;
    n = scale(n, 1 / std::sqrt(len2));
    double ra = 0, rb = 0;
    for (int i = 0; i < 3; i++) {
      ra += std::fabs(dot(ax[i], n)) * ha[i];
      rb += std::fabs(dot(bx[i], n)) * hb[i];
    }
    best = std::max(best, std::fabs(dot(delta, n)) - ra - rb);
  };
  for (int i = 0; i < 3; i++) {
    axis(ax[i]);
    axis(bx[i]);
    for (int j = 0; j < 3; j++)
      axis(cross(ax[i], bx[j]));
  }
  return best;
}

static J interferenceReport(const J &doc, const Model &m) {
  std::map<std::string, std::vector<const J *>> boxes;
  for (const auto &box : m.boxes)
    boxes[box.at("part").get<std::string>()].push_back(&box);
  std::vector<std::string> names;
  for (const auto &row : boxes)
    names.push_back(row.first);
  J overlaps = J::array();
  for (size_t i = 0; i < names.size(); i++)
    for (size_t j = i + 1; j < names.size(); j++) {
      double gap = 1e300;
      for (const J *a : boxes[names[i]])
        for (const J *b : boxes[names[j]])
          gap = std::min(gap, separation(a->at("center").get<V>(), a->at("half").get<V>(),
                                         a->at("rot").get<Q>(), b->at("center").get<V>(),
                                         b->at("half").get<V>(), b->at("rot").get<Q>()));
      if (gap < -1e-6)
        overlaps.push_back({{"parts", J::array({names[i], names[j]})},
                             {"overlap_m", -gap}});
    }
  return {{"asset", doc.at("id")}, {"overlaps", overlaps}};
}

int wmain(int argc, wchar_t **argv) {
  try {
    require(
        argc >= 3,
        "Usage: AssetTool new PROJECT.json [profile_plate] | check|bounds|interference|export|live PROJECT.json [output folder]");
    fs::path file = argv[2];
    std::wstring verb = argv[1];
    if (verb == L"new") {
      require(!fs::exists(file), "File already exists");
      auto project = blank();
      if (argc > 3) {
        require(argc == 4 && std::wstring(argv[3]) == L"profile_plate",
                "Usage: AssetTool new PROJECT.json [profile_plate]");
        profile::preset(project["parts"][0]);
      }
      atomic(file, project.dump(2) + "\n");
      return 0;
    }
    auto bytes = read(file);
    auto doc = J::parse(bytes);
    auto m = compile(doc);
    if (verb == L"export") {
      require(argc == 4, "Supply the export directory");
      exportTo(doc, argv[3]);
    } else if (verb == L"live") {
      atomic(liveInbox(), bytes);
    } else if (verb == L"bounds") {
      std::cout << boundsReport(doc, m).dump() << "\n";
      return 0;
    } else if (verb == L"interference") {
      std::cout << interferenceReport(doc, m).dump() << "\n";
      return 0;
    } else
      require(verb == L"check", "Unknown command");
    J summary{{"asset", doc["id"]},
              {"parts", doc["parts"].size()},
              {"triangles", m.faces.size()},
              {"box_colliders", m.boxes.size()}};
    // One static file is one body. Parts that name a body are budgeted
    // separately, which is what native export enforces.
    budgets(summary, doc, m);
    if (verb == L"check")
      summary["fit"] = m.fit;
    std::cout << summary.dump() << "\n";
    return 0;
  } catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 1;
  }
}
