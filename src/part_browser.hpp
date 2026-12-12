#pragma once
#include <cctype>
#include <iterator>
#include <sstream>
namespace machinery {
using namespace studio;

inline std::string titleFor(const std::string &id, const J &spec) {
  return spec.value("title", id);
}
inline std::string familyFor(const J &spec) {
  return spec.value("family", std::string("Project presets"));
}
inline std::string lower(std::string value) {
  std::transform(value.begin(), value.end(), value.begin(),
                 [](unsigned char c) { return char(std::tolower(c)); });
  return value;
}

inline J controlRoles(const J &spec) {
  auto roles = spec.value("controls", J::object());
  if (roles.is_object())
    return roles;
  J result = J::object();
  for (const std::string name : roles)
    result[name] = "";
  return result;
}

struct PartBrowser {
  char query[128]{};
  std::string family, selected;
  bool open = false;
  J shipped, packErrors;
  std::vector<std::string> matches(const J &catalog) const {
    std::istringstream stream(lower(query));
    std::vector<std::string> words{std::istream_iterator<std::string>{stream},
                                   {}};
    std::vector<std::string> result;
    for (const auto &row : catalog.items()) {
      const auto &spec = row.value();
      if (!family.empty() && familyFor(spec) != family)
        continue;
      auto searchable = lower(row.key() + " " + titleFor(row.key(), spec) +
                              " " + familyFor(spec) + " " +
                              spec.value("description", std::string()) + " " +
                              spec.at("mounts").dump() + " " +
                              spec.value("keywords", J::array()).dump());
      searchable += " " + lower(spec.value("mount_roles", J::object()).dump());
      for (auto &p : spec.at("defaults").items())
        searchable += " " + lower(p.key());
      if (std::all_of(words.begin(), words.end(), [&](const auto &word) {
            return searchable.find(word) != std::string::npos;
          }))
        result.push_back(row.key());
    }
    std::sort(result.begin(), result.end(), [&](const auto &a, const auto &b) {
      return std::pair{familyFor(catalog.at(a)), titleFor(a, catalog.at(a))} <
             std::pair{familyFor(catalog.at(b)), titleFor(b, catalog.at(b))};
    });
    return result;
  }
  fs::path example(const fs::path &bin, const J &spec) const {
    const auto relative = fs::u8path(spec.value("example", std::string()));
    if (relative.empty() || relative.is_absolute())
      return {};
    for (const auto &dir :
         {bin / "mechanical", bin.parent_path() / "mechanical"}) {
      auto file = fs::weakly_canonical(dir / relative);
      auto safe =
          file.lexically_relative(fs::weakly_canonical(dir / "examples"));
      if (!safe.empty() && !safe.is_absolute() && *safe.begin() != L".." &&
          file.filename().wstring().ends_with(L".assembly.json") &&
          fs::is_regular_file(file))
        return file;
    }
    return {};
  }
};
} // namespace machinery
