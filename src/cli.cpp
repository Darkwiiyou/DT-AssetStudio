#include "model.hpp"
#include <iostream>
using namespace studio;
int wmain(int argc, wchar_t **argv) {
  try {
    require(
        argc >= 3,
        "Usage: AssetTool new PROJECT.json [profile_plate] | check|export|live PROJECT.json [output folder]");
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
    } else
      require(verb == L"check", "Unknown command");
    J summary{{"asset", doc["id"]},
              {"parts", doc["parts"].size()},
              {"triangles", m.faces.size()},
              {"box_colliders", m.boxes.size()}};
    if (verb == L"check") {
      // Native rigid bodies carry at most 32 box colliders; meter the budget
      // and warn before export instead of failing late.
      summary["box_budget"] = std::to_string(m.boxes.size()) + "/32";
      if (m.boxes.size() > 32)
        summary["warnings"] = J::array({std::to_string(m.boxes.size()) +
                                        " box colliders exceed the native "
                                        "32-box rigid-body limit"});
      summary["fit"] = m.fit;
    }
    std::cout << summary.dump() << "\n";
    return 0;
  } catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 1;
  }
}
