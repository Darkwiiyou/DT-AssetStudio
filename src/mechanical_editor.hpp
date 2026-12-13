// Desktop-only mechanical authoring. The CLI and viewport consume the same
// resolved assembly.
#pragma once
#include "part_browser.hpp"
#include <atomic>
#include <chrono>
#include <functional>
#include <future>
#include <shlobj.h>

namespace machinery {
using namespace studio;

inline std::wstring argument(const std::wstring &value) {
  std::wstring quoted = L"\"";
  size_t slashes = 0;
  for (wchar_t c : value) {
    if (c == L'\\') {
      ++slashes;
      continue;
    }
    quoted.append(c == L'"' ? 2 * slashes + 1 : slashes, L'\\');
    quoted += c;
    slashes = 0;
  }
  quoted.append(2 * slashes, L'\\');
  return quoted + L"\"";
}

struct Result {
  DWORD code;
  std::string output;
};
using Args = std::vector<std::wstring>;

struct Workspace {
  fs::path folder, bin;
  mutable std::atomic<HANDLE> active{nullptr};
  void cancel() const {
    if (HANDLE running = active.load())
      TerminateProcess(running, 1);
  }
  void init() {
    if (!folder.empty())
      return;
    wchar_t exe[32768];
    DWORD size = GetModuleFileNameW(nullptr, exe, 32768);
    require(size && size < 32768, "Cannot locate AssetStudio");
    bin = fs::path(exe).parent_path();
    GUID guid{};
    require(SUCCEEDED(CoCreateGuid(&guid)),
            "Cannot reserve a private preview directory");
    wchar_t id[40]{};
    StringFromGUID2(guid, id, 40);
    auto candidate =
        fs::temp_directory_path() / (std::wstring(L"AssetStudio-") + id);
    require(fs::create_directory(candidate), "Cannot create preview directory");
    folder = candidate;
  }
  ~Workspace() {
    std::error_code error;
    if (!folder.empty())
      fs::remove_all(folder, error);
  }
  Result run(const fs::path &script, const Args &args) const {
    auto entry = bin / script;
    if (!fs::is_regular_file(entry))
      entry = bin.parent_path() / script;
    require(fs::is_regular_file(entry),
            "Missing " + script.generic_string() +
                ". Rebuild the AssetStudio desktop package.");
    wchar_t python[32768];
    DWORD n =
        SearchPathW(nullptr, L"python.exe", nullptr, 32768, python, nullptr);
    require(n && n < 32768,
            "Python 3 must be installed and available on PATH.");
    std::wstring line =
        argument(python) + L" -X utf8 " + argument(entry.wstring());
    for (const auto &arg : args)
      line += L" " + argument(arg);
    SECURITY_ATTRIBUTES sa{sizeof(sa), nullptr, TRUE};
    const fs::path log = folder / L"operation.log";
    HANDLE out = CreateFileW(log.c_str(), GENERIC_WRITE, FILE_SHARE_READ, &sa,
                             CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    require(out != INVALID_HANDLE_VALUE, "Cannot write command output");
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdOutput = startup.hStdError = out;
    startup.hStdInput =
        CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                    &sa, OPEN_EXISTING, 0, nullptr);
    PROCESS_INFORMATION child{};
    BOOL ok = startup.hStdInput != INVALID_HANDLE_VALUE &&
              CreateProcessW(python, line.data(), nullptr, nullptr, TRUE,
                             CREATE_NO_WINDOW, nullptr,
                             entry.parent_path().c_str(), &startup, &child);
    CloseHandle(out);
    if (startup.hStdInput != INVALID_HANDLE_VALUE)
      CloseHandle(startup.hStdInput);
    require(ok, "Could not start Python");
    CloseHandle(child.hThread);
    active.store(child.hProcess);
    WaitForSingleObject(child.hProcess, INFINITE);
    active.store(nullptr);
    DWORD status = 1;
    GetExitCodeProcess(child.hProcess, &status);
    CloseHandle(child.hProcess);
    std::ifstream f(log, std::ios::binary);
    return {status, std::string(std::istreambuf_iterator<char>(f), {})};
  }
  Result mech(const Args &args) const {
    return run(L"mechanical/assembly.py", args);
  }
  static std::string checked(Result r) {
    require(r.code == 0,
            r.output.empty() ? "Mechanical tool failed" : r.output);
    return std::move(r.output);
  }
};

inline fs::path outputFolder() {
  HRESULT init = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
  fs::path selected;
  {
    Microsoft::WRL::ComPtr<IFileOpenDialog> dlg;
    if (SUCCEEDED(CoCreateInstance(CLSID_FileOpenDialog, nullptr,
                                   CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&dlg)))) {
      FILEOPENDIALOGOPTIONS options{};
      dlg->GetOptions(&options);
      dlg->SetOptions(options | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM |
                      FOS_PATHMUSTEXIST);
      dlg->SetTitle(L"Choose native export directory");
      Microsoft::WRL::ComPtr<IShellItem> item;
      PWSTR path = nullptr;
      if (SUCCEEDED(dlg->Show(GetActiveWindow())) &&
          SUCCEEDED(dlg->GetResult(&item)) &&
          SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &path))) {
        selected = path;
        CoTaskMemFree(path);
      }
    }
  }
  if (init == S_OK)
    CoUninitialize();
  return selected;
}

inline std::wstring wide(const std::string &text) {
  return fs::u8path(text).wstring();
}
inline bool select(const char *label, std::string &current, const J &choices) {
  bool changed = false;
  if (ImGui::BeginCombo(label,
                        current.empty() ? "Choose..." : current.c_str())) {
    for (const std::string choice : choices)
      if (ImGui::Selectable(choice.c_str(), current == choice)) {
        current = choice;
        changed = true;
      }
    ImGui::EndCombo();
  }
  return changed;
}
inline J keys(const J &object) {
  J result = J::array();
  for (const auto &item : object.items())
    result.push_back(item.key());
  return result;
}
inline void fillText(std::vector<char> &buffer, const std::string &text) {
  buffer.assign(text.begin(), text.end());
  buffer.resize(buffer.size() + 1);
}
inline int resizeText(ImGuiInputTextCallbackData *cb) {
  auto &buf = *static_cast<std::vector<char> *>(cb->UserData);
  buf.resize(cb->BufTextLen + 1);
  cb->Buf = buf.data();
  return 0;
}
inline bool multiline(const char *label, std::vector<char> &buffer,
                      float height) {
  return ImGui::InputTextMultiline(
      label, buffer.data(), buffer.size(), {-1, height},
      ImGuiInputTextFlags_CallbackResize | ImGuiInputTextFlags_AllowTabInput,
      resizeText, &buffer);
}

struct ChainMarker {
  std::string id, side;
  V world;
};
using ChainMarkers = std::map<std::string, ChainMarker>;
inline ChainMarkers chainMarkers(const J &resolved) {
  ChainMarkers markers;
  for (const auto &anchor : resolved.value("chain_anchors", J::array())) {
    const std::string socket = anchor.at("socket");
    const auto &sockets = resolved.at("sockets");
    auto it = std::find_if(sockets.begin(), sockets.end(),
                           [&](const auto &p) { return p.at("id") == socket; });
    require(it != sockets.end(),
            "Chain anchor refers to a missing posed socket: " + socket);
    markers.emplace(socket, ChainMarker{anchor.at("id"), anchor.at("side"),
                                        vec(it->at("world"))});
  }
  return markers;
}
inline ImVec2 markerPosition(const Studio &view, ImVec2 origin, ImVec2 size,
                             V point) {
  V right{cos(view.yaw), 0, -sin(view.yaw)};
  V up{-sin(view.yaw) * sin(view.pitch), cos(view.pitch),
       -cos(view.yaw) * sin(view.pitch)};
  const auto centered = sub(point, view.focus);
  return {origin.x + size.x * .5f + float(dot(centered, right)) * view.zoom,
          origin.y + size.y * .5f - float(dot(centered, up)) * view.zoom};
}
inline void drawChainMarker(ImDrawList *draw, ImVec2 pos,
                            const ChainMarker &marker) {
  const auto boundsMin = draw->GetClipRectMin(),
             boundsMax = draw->GetClipRectMax();
  if (pos.x < boundsMin.x || pos.x > boundsMax.x || pos.y < boundsMin.y ||
      pos.y > boundsMax.y)
    return;
  constexpr auto gold = IM_COL32(255, 189, 70, 255);
  constexpr auto dark = IM_COL32(25, 30, 33, 240);
  ImVec2 top{pos.x, pos.y - 7}, right{pos.x + 7, pos.y},
      bottom{pos.x, pos.y + 7}, left{pos.x - 7, pos.y};
  draw->AddQuadFilled(top, right, bottom, left, dark);
  draw->AddQuad(top, right, bottom, left, gold, 2);
  draw->AddCircleFilled(pos, 2, gold);
  const std::string label = marker.id + "  [chain / " + marker.side + "]";
  ImVec2 text{pos.x + 9, pos.y - 7},
      extent = ImGui::CalcTextSize(label.c_str());
  if (text.x + extent.x + 2 > boundsMax.x)
    text.x = std::max(boundsMin.x + 2, pos.x - 9 - extent.x);
  text.y = std::clamp(text.y, boundsMin.y + 1,
                      std::max(boundsMin.y + 1, boundsMax.y - extent.y - 1));
  draw->AddRectFilled({text.x - 2, text.y - 1},
                      {text.x + extent.x + 2, text.y + extent.y + 1}, dark, 2);
  draw->AddText(text, gold, label.c_str());
}
struct Editor {
  Workspace work;
  Studio preview;
  fs::path path;
  std::string disk, source, notice, templateId, instanceId, picking;
  J info, sockets = J::array(), mounts = J::object();
  ChainMarkers mountedChains, catalogChains;
  bool showChains = true;
  std::vector<char> sourceText{0};
  std::map<std::string, float> controls;
  char newId[32] = "lift_ram", assetId[32]{};
  unsigned long long nextPoseRefresh = 0;
  std::vector<std::string> undo, redo;
  std::future<Result> pending;
  std::function<void(Result)> finish;
  J pendingMeta;
  bool pendingHistory = false;
  std::string pendingCandidate;
  std::function<void()> pendingAfter;
  J parameterValues, selectedSpec, driveNames, editableSockets;
  PartBrowser browser;
  Studio catalogPreview;
  std::string previewFamilyId, previewError;
  bool catalogGeometry = false;
  bool triedCatalog = false;
  std::string newSocketRole;
  char newSocketName[32]{};
  std::string newSocketBody;
  V newSocketPosition{}, newSocketAxis{1, 0, 0};
  std::string socketId, socketBody;
  char addedSocket[32] = "new_pin", motionControl[32] = "travel";
  std::string motionBody, motionKind;
  V motionAxis{1, 0, 0};
  double motionMin = 0, motionMax = 1;
  V socketPosition{}, socketAxis{1, 0, 0};
  bool draft = false, havePreview = false, showSockets = true,
       editInstance = false;
  bool dirty() const { return draft || source != disk; }
  ~Editor() { work.cancel(); }
  fs::path stage() const { return work.folder / L"edit.json"; }
  fs::path proposed() const { return work.folder / L"proposed.json"; }
  void snapshot(const std::string &s) { atomic(stage(), s); }
  void selectTemplate(const std::string &id) {
    templateId = id;
    newSocketRole.clear();
    picking.clear();
    mounts = J::object();
    if (id.empty())
      return;
    const auto &spec = info.at("templates").at(id);
    const auto &options = info.at("sockets");
    selectedSpec = spec;
    driveNames = J::object();
    for (const std::string role : spec.at("mounts")) {
      mounts[role] = "";
      for (const std::string socket : options) {
        if (socket == role || socket == role + "_pin") {
          mounts[role] = socket;
          break;
        }
      }
    }
    parameterValues = spec.at("defaults");
  }
  void selectInstance(const std::string &id) {
    instanceId = id;
    newSocketRole.clear();
    picking.clear();
    if (id.empty())
      return;
    auto &item = info.at("instance_details").at(id);
    mounts = item.at("mounts");
    parameterValues = item.at("parameters");
    driveNames = item.value("controls", J::object());
    const std::string revision = item.at("template");
    if (info.at("templates").contains(revision))
      selectedSpec = info.at("templates").at(revision);
    else {
      auto src = J::parse(source);
      for (const auto &part : src.at("instances"))
        if (part.at("id") == id) {
          selectedSpec = part.at("local");
          break;
        }
    }
  }
  void launch(const char *status, std::function<Result()> task,
              std::function<void(Result)> done) {
    require(!pending.valid(), "A mechanical command is still running");
    notice = status;
    finish = std::move(done);
    pending = std::async(std::launch::async, std::move(task));
  }
  void finishPending() {
    if (!pending.valid() ||
        pending.wait_for(std::chrono::seconds(0)) != std::future_status::ready)
      return;
    Result result{1, {}};
    try {
      result = pending.get();
    } catch (const std::exception &error) {
      finish = nullptr;
      notice = error.what();
      return;
    }
    auto done = std::move(finish);
    finish = nullptr;
    try {
      if (done)
        done(std::move(result));
      else
        notice = (result.code ? "Failed\n" : "Passed\n") + result.output;
    } catch (const std::exception &error) {
      notice = error.what();
    }
  }
  void commitApply() {
    try {
      auto meta = std::move(pendingMeta);
      auto candidate = pendingCandidate;
      const bool history = pendingHistory;
      auto next = std::map<std::string, float>{};
      for (const std::string name : meta.at("controls"))
        next[name] = controls.count(name) ? controls.at(name) : 0.f;
      if (history && !source.empty() && candidate != source) {
        if (undo.size() >= 50)
          undo.erase(undo.begin());
        undo.push_back(source);
        redo.clear();
      }
      editableSockets = J::array();
      for (const auto &socket :
           J::parse(candidate).at("sockets").get<std::vector<J>>())
        editableSockets.push_back(socket.at("id"));
      const auto assetName = J::parse(candidate).at("id").get<std::string>();
      strncpy_s(assetId, assetName.c_str(), _TRUNCATE);
      motionBody.clear();
      socketId.clear();
      socketBody.clear();
      info = std::move(meta);
      source = candidate;
      draft = false;
      fillText(sourceText, source);
      controls.swap(next);
      if (!info.at("templates").contains(templateId))
        templateId = info.at("templates").contains("pinned-cylinder@1")
                         ? "pinned-cylinder@1"
                         : info.at("templates").begin().key();
      if (editInstance && info.at("instance_details").contains(instanceId))
        selectInstance(instanceId);
      else {
        editInstance = false;
        selectTemplate(templateId);
      }
      auto after = std::move(pendingAfter);
      pendingAfter = nullptr;
      if (after)
        after();
    } catch (...) {
      pendingAfter = nullptr;
      if (!source.empty())
        snapshot(source);
      throw;
    }
  }
  void startResolve(bool fit, std::map<std::string, float> poseControls,
                    std::function<void()> after = {}) {
    const auto model = work.folder / L"preview.json";
    const auto detail = work.folder / L"resolved.json";
    fs::remove(model);
    fs::remove(detail);
    Args args = {L"resolve",      stage().wstring(), L"--asset-out",
                 model.wstring(), L"--out",          detail.wstring()};
    for (const auto &[name, value] : poseControls) {
      args.push_back(L"--control");
      args.push_back(wide(name) + L"=" + std::to_wstring(value));
    }
    launch("Resolving pose...", [this, args] { return work.mech(args); },
           [this, fit, model, detail, after](Result result) {
             require(result.code == 0 && fs::is_regular_file(detail) &&
                         fs::is_regular_file(model),
                     result.output.empty()
                         ? "Unable to resolve the mechanical pose"
                         : result.output);
             auto resolved = J::parse(read(detail));
             auto anchors = chainMarkers(resolved);
             auto pins = std::move(resolved.at("sockets"));
             auto doc = J::parse(read(model));
             const bool visible = !doc.at("parts").empty();
             if (visible) {
               preview.set(std::move(doc), false);
               preview.fitNextViewport = fit;
             }
             sockets = std::move(pins);
             mountedChains = std::move(anchors);
             havePreview = visible;
             notice.clear();
             if (after)
               after();
           });
  }
  void apply(const std::string &candidate, bool history,
             std::function<void()> after = {}) {
    work.init();
    snapshot(candidate);
    launch("Checking assembly...",
           [this] { return work.mech({L"inspect", stage().wstring()}); },
           [this, candidate, history, after](Result result) {
             try {
               pendingMeta = J::parse(Workspace::checked(result));
               pendingHistory = history;
               pendingCandidate = candidate;
               pendingAfter = after;
               std::map<std::string, float> next;
               for (const std::string name : pendingMeta.at("controls"))
                 next[name] = controls.count(name) ? controls.at(name) : 0.f;
               startResolve(!havePreview, next, [this] { commitApply(); });
             } catch (...) {
               pendingAfter = nullptr;
               if (!source.empty())
                 snapshot(source);
               throw;
             }
           });
  }
  void open(const fs::path &p, std::function<void()> extra = {}) {
    if (p.empty())
      return;
    auto bytes = read(p);
    apply(bytes, false, [this, p, bytes, extra] {
      browser.open = false;
      path = p;
      disk = bytes;
      undo.clear();
      redo.clear();
      preview.fitNextViewport = true;
      if (!info.at("instances").empty()) {
        editInstance = true;
        selectInstance(info.at("instances").at(0));
      }
      if (extra)
        extra();
    });
  }
  void importGeometry(const J &asset) {
    std::set<std::string> identifiers;
    for (const auto &part : asset.at("parts"))
      identifiers.insert(part.at("id").get<std::string>());
    std::string base = "rig_root";
    for (int i = 1; identifiers.count(base); i++)
      base = "rig_root_" + std::to_string(i);
    J doc = {{"format", "dirtytools.assembly/1"},
             {"id", asset.at("id")},
             {"name", asset.value("name", asset.at("id").get<std::string>())},
             {"bodies", J::array({J{{"id", base}}})},
             {"sockets", J::array()},
             {"instances", J::array()},
             {"parts", J::array()}};
    for (auto part : asset.at("parts")) {
      auto parent = part.value("parent", std::string());
      J body = {{"id", part.at("id")},
                {"parent", parent.empty() ? base : parent},
                {"position", part.value("position", J{0, 0, 0})},
                {"rotation", part.value("rotation", J{0, 0, 0})}};
      doc["bodies"].push_back(body);
      part.erase("parent");
      part["body"] = part.at("id");
      part["position"] = J{0, 0, 0};
      part["rotation"] = J{0, 0, 0};
      doc["parts"].push_back(part);
    }
    apply(doc.dump(2) + "\n", false, [this] {
      browser.open = false;
      path.clear();
      disk.clear();
      undo.clear();
      redo.clear();
      preview.fitNextViewport = true;
    });
  }
  void create(std::function<void()> extra = {}) {
    work.init();
    fs::remove(proposed());
    launch("Creating assembly...",
           [this] { return work.mech({L"new", proposed().wstring()}); },
           [this, extra](Result result) {
             Workspace::checked(result);
             apply(read(proposed()), false, [this, extra] {
               browser.open = false;
               path.clear();
               disk.clear();
               undo.clear();
               redo.clear();
               preview.fitNextViewport = true;
               if (extra)
                 extra();
             });
           });
  }
  void writeSave(const fs::path &output) {
    if (output == path && fs::exists(path))
      require(read(path) == disk,
              "Assembly changed on disk. Reopen or Save as.");
    atomic(output, source);
    path = output;
    disk = source;
    notice = "Saved " + displayPath(path);
  }
  bool save(fs::path output) {
    if (output.empty())
      return false;
    if (draft) {
      auto text = std::string(sourceText.data());
      apply(text, true, [this, output] { writeSave(output); });
      return true;
    }
    writeSave(output);
    return true;
  }
  void travel(bool back) {
    auto &stack = back ? undo : redo;
    if (stack.empty())
      return;
    auto value = stack.back(), prior = source;
    apply(value, false, [this, back, prior] {
      auto &done = back ? undo : redo;
      done.pop_back();
      (back ? redo : undo).push_back(prior);
    });
  }
  void instanceAction(bool detach) {
    std::string id = editInstance ? instanceId : std::string(newId);
    if (editInstance && !detach) {
      auto doc = J::parse(source);
      for (auto &instance : doc.at("instances"))
        if (instance.at("id") == id) {
          instance["mounts"] = mounts;
          if (!driveNames.empty())
            instance["controls"] = driveNames;
          else
            instance.erase("controls");
          for (auto &item : parameterValues.items()) {
            const auto &defaults =
                instance.contains("local")
                    ? instance.at("local").at("defaults")
                    : info.at("templates")
                          .at(instance.at("template").get<std::string>())
                          .at("defaults");
            if (item.value() != defaults.at(item.key()))
              instance["overrides"][item.key()] = item.value();
            else if (instance.contains("overrides"))
              instance["overrides"].erase(item.key());
          }
        }
      apply(doc.dump(2) + "\n", true);
      return;
    }
    require(!id.empty(), "Enter an instance ID.");
    Args args = {detach ? L"detach" : L"insert", stage().wstring(), wide(id)};
    if (!detach) {
      args.push_back(wide(templateId));
      for (const auto &kv : driveNames.items()) {
        if (kv.value().get<std::string>().empty())
          continue;
        args.push_back(L"--drive");
        args.push_back(wide(kv.key() + "=" + kv.value().get<std::string>()));
      }
      for (const auto &item : mounts.items()) {
        args.push_back(L"--mount");
        args.push_back(
            wide(item.key() + "=" + item.value().get<std::string>()));
      }
      auto params = parameterValues;
      require(params.is_object(), "Parameters must be a JSON object.");
      for (const auto &item : params.items()) {
        if (item.value() ==
            info.at("templates").at(templateId).at("defaults").at(item.key()))
          continue;
        args.push_back(L"--set");
        args.push_back(wide(item.key() + "=" + item.value().dump()));
      }
    }
    args.push_back(L"--out");
    args.push_back(proposed().wstring());
    fs::remove(proposed());
    launch(detach ? "Detaching part..." : "Inserting part...",
           [this, args] { return work.mech(args); },
           [this, id](Result result) {
             Workspace::checked(result);
             apply(read(proposed()), true, [this, id] {
               editInstance = true;
               selectInstance(id);
             });
           });
  }
  void beginExport() {
    auto target = outputFolder();
    if (target.empty())
      return;
    auto argv = Args{path.wstring(), target.wstring(), L"--asset-tool",
                     (work.bin / L"AssetTool.exe").wstring()};
    launch("Exporting native mesh and bindings...",
           [this, argv] { return work.run(L"native/export.py", argv); },
           nullptr);
  }
  void job(bool exportNative) {
    if (!exportNative) {
      launch("Sweeping mechanical travel...",
             [this] { return work.mech({L"sweep", stage().wstring()}); },
             nullptr);
      return;
    }
    if (path.empty() || dirty()) {
      auto output = path.empty() ? choose(true) : path;
      if (output.empty())
        return;
      auto saved = [this, output] {
        writeSave(output);
        beginExport();
      };
      if (draft)
        apply(std::string(sourceText.data()), true, saved);
      else
        saved();
      return;
    }
    beginExport();
  }
  void beginMount(const std::string &role) {
    newSocketRole = role;
    auto candidate = role.substr(0, 26);
    for (int n = 1;
         std::find(info.at("sockets").begin(), info.at("sockets").end(),
                   candidate) != info.at("sockets").end();
         n++)
      candidate = role.substr(0, 25) + "_" + std::to_string(n);
    strncpy_s(newSocketName, candidate.c_str(), _TRUNCATE);
    newSocketBody = info.at("bodies").empty()
                        ? ""
                        : info.at("bodies").front().get<std::string>();
    newSocketPosition = {};
    newSocketAxis = {1, 0, 0};
  }
  void addMountedSocket() {
    auto doc = J::parse(source);
    std::string id = newSocketName;
    require(!id.empty() && !newSocketBody.empty(),
            "Select an owning body and enter a socket ID");
    for (const auto &p : doc.at("sockets"))
      require(p.at("id") != id, "Socket ID already exists");
    doc["sockets"].push_back({{"id", id},
                              {"body", newSocketBody},
                              {"position", newSocketPosition},
                              {"axis", newSocketAxis}});
    auto chosen = mounts, values = parameterValues, names = driveNames;
    const auto role = newSocketRole;
    apply(doc.dump(2) + "\n", true, [this, chosen, values, names, role, id] {
      mounts = chosen;
      mounts[role] = id;
      parameterValues = values;
      driveNames = names;
      newSocketRole.clear();
    });
  }
  void mountPicker() {
    if (!mounts.is_object())
      return;
    for (auto &item : mounts.items()) {
      auto name = item.key(), val = item.value().get<std::string>();
      ImGui::PushID(name.c_str());
      ImGui::TextUnformatted(name.c_str());
      const auto hints = selectedSpec.value("mount_roles", J::object());
      if (hints.contains(name))
        ImGui::TextWrapped("%s", hints.at(name).get<std::string>().c_str());
      ImGui::SetNextItemWidth(-100);
      if (select(("##" + name).c_str(), val, info.at("sockets")))
        item.value() = val;
      ImGui::SameLine();
      if (ImGui::SmallButton("Pick")) {
        picking = picking == name ? "" : name;
        showSockets = true;
      }
      ImGui::SameLine();
      if (ImGui::SmallButton("New"))
        beginMount(name);
      ImGui::PopID();
    }
    if (!newSocketRole.empty()) {
      ImGui::Text("New %s mount", newSocketRole.c_str());
      ImGui::InputText("Socket ID##mount", newSocketName,
                       sizeof(newSocketName));
      select("Owner body##mount", newSocketBody, info.at("bodies"));
      ImGui::InputScalarN("XYZ in body (m)", ImGuiDataType_Double,
                          newSocketPosition.data(), 3, nullptr, nullptr,
                          "%.4f");
      ImGui::InputScalarN("Axis in body", ImGuiDataType_Double,
                          newSocketAxis.data(), 3, nullptr, nullptr, "%.4f");
      if (ImGui::Button("Add and select socket"))
        operate([&] { addMountedSocket(); });
      ImGui::SameLine();
      if (ImGui::Button("Cancel socket"))
        newSocketRole.clear();
    }
    if (!picking.empty())
      ImGui::TextWrapped("Click the %s socket in the viewport.",
                         picking.c_str());
  }
  void viewport() {
    if (!havePreview) {
      ImGui::TextDisabled("No posed geometry to display.");
      return;
    }
    preview.readOnlyViewport = true;
    auto origin = ImGui::GetCursorScreenPos();
    preview.viewport(true);
    auto size = ImGui::GetItemRectSize();
    if (!showSockets && (!showChains || mountedChains.empty()))
      return;
    auto &io = ImGui::GetIO();
    const bool click = ImGui::IsItemHovered() && ImGui::IsMouseClicked(0);
    auto draw = ImGui::GetWindowDrawList();
    draw->PushClipRect(origin, {origin.x + size.x, origin.y + size.y}, true);
    float nearest = 100;
    std::string hit;
    for (const auto &marker : sockets) {
      const std::string id = marker.at("id");
      auto anchor = mountedChains.find(id);
      const bool chain = showChains && anchor != mountedChains.end();
      if (!chain && !showSockets)
        continue;
      ImVec2 pos =
          markerPosition(preview, origin, size, vec(marker.at("world")));
      if (!chain) {
        auto dotColor = IM_COL32(80, 225, 215, 255);
        draw->AddCircle(pos, 5, dotColor, 12, 2);
        draw->AddText({pos.x + 6, pos.y - 6}, dotColor, id.c_str());
      }
      const auto dx = io.MousePos.x - pos.x, dy = io.MousePos.y - pos.y;
      const float d = dx * dx + dy * dy;
      if (d < nearest) {
        hit = id;
        nearest = d;
      }
    }
    if (showChains)
      for (const auto &[socket, anchor] : mountedChains)
        drawChainMarker(
            draw, markerPosition(preview, origin, size, anchor.world), anchor);
    draw->PopClipRect();
    if (click && !hit.empty() && !picking.empty()) {
      mounts[picking] = hit;
      picking.clear();
    }
  }
  template <class Action> void operate(Action action) {
    try {
      action();
    } catch (const std::exception &error) {
      notice = error.what();
    }
  }
  void motionFields() {
    if (!ImGui::CollapsingHeader("Body motion"))
      return;
    if (select("Body to move", motionBody, info.at("bodies"))) {
      auto doc = J::parse(source);
      for (auto &body : doc.at("bodies"))
        if (body.at("id") == motionBody) {
          auto motion = body.value("motion", J::object());
          motionKind = motion.value("kind", std::string("fixed"));
          strncpy_s(motionControl,
                    motion.value("control", std::string("travel")).c_str(),
                    _TRUNCATE);
          motionMin = motion.value("min", 0.0);
          motionMax = motion.value("max", 1.0);
          motionAxis = vec(motion.value("axis", J{1, 0, 0}));
        }
    }
    if (motionBody.empty())
      return;
    select("Joint", motionKind, J{"fixed", "hinge", "slide"});
    if (motionKind != "fixed") {
      ImGui::InputText("Control", motionControl, sizeof(motionControl));
      ImGui::InputScalarN("Local axis", ImGuiDataType_Double, motionAxis.data(),
                          3, nullptr, nullptr, "%.3f");
      ImGui::InputDouble(motionKind == "slide" ? "Start (m)"
                                               : "Start (degrees)",
                         &motionMin, 0, 0, "%.5g");
      ImGui::InputDouble(motionKind == "slide" ? "End (m)" : "End (degrees)",
                         &motionMax, 0, 0, "%.5g");
    }
    if (ImGui::Button("Apply joint"))
      operate([&] {
        auto doc = J::parse(source);
        for (auto &body : doc.at("bodies"))
          if (body.at("id") == motionBody) {
            if (motionKind == "fixed") {
              body.erase("motion");
              continue;
            }
            require(body.contains("parent"),
                    "A moving joint requires a parent body");
            if (body.contains("motion") &&
                body["motion"].at("kind") != motionKind)
              body["motion"].erase("ram");
            auto &motion = body["motion"];
            motion["kind"] = motionKind;
            motion["control"] = motionControl;
            motion["axis"] = motionAxis;
            motion["min"] = motionMin;
            motion["max"] = motionMax;
          }
        apply(doc.dump(2) + "\n", true);
      });
  }
  void socketFields() {
    if (!ImGui::CollapsingHeader("Edit mount sockets"))
      return;
    bool reset = select("Socket ID", socketId, editableSockets);
    ImGui::SameLine();
    if (ImGui::SmallButton("Add new")) {
      socketId.clear();
      socketBody.clear();
    }
    if (!socketId.empty() && reset) {
      for (const auto &item :
           J::parse(source).at("sockets").get<std::vector<J>>()) {
        if (item.at("id") != socketId)
          continue;
        socketBody = item.at("body");
        socketPosition = vec(item.value("position", J{0, 0, 0}));
        socketAxis = vec(item.value("axis", J{1, 0, 0}));
      }
    }
    if (socketId.empty())
      ImGui::InputText("New socket ID", addedSocket, sizeof(addedSocket));
    select("Body", socketBody, info.at("bodies"));
    ImGui::InputScalarN("Local XYZ (m)", ImGuiDataType_Double,
                        socketPosition.data(), 3, nullptr, nullptr, "%.4f");
    ImGui::InputScalarN("Pin axis", ImGuiDataType_Double, socketAxis.data(), 3,
                        nullptr, nullptr, "%.3f");
    if (ImGui::Button("Apply socket"))
      operate([&] {
        J doc = J::parse(source);
        std::string id = socketId.empty() ? std::string(addedSocket) : socketId;
        J *socket = nullptr;
        for (auto &existing : doc.at("sockets"))
          if (existing.at("id") == id)
            socket = &existing;
        require(!socket || !socketId.empty(), "Socket ID already exists");
        if (!socket) {
          doc.at("sockets").push_back(J{{"id", id}});
          socket = &doc.at("sockets").back();
        }
        (*socket)["body"] = socketBody;
        (*socket)["position"] = socketPosition;
        (*socket)["axis"] = socketAxis;
        apply(doc.dump(2) + "\n", true, [this, id] { socketId = id; });
      });
  }
  char presetName[64] = "shop-cylinder@1";
  void makePreset() {
    fs::remove(proposed());
    auto id = instanceId;
    auto name = std::string(presetName);
    launch("Saving preset...",
           [this, id, name] {
             return work.mech({L"preset", stage().wstring(), wide(id),
                               wide(name), L"--out", proposed().wstring()});
           },
           [this](Result result) {
             Workspace::checked(result);
             apply(read(proposed()), true);
           });
  }
  void exportPreset(const std::string &key, const fs::path &target) {
    if (target.empty())
      return;
    require(path.empty() || !fs::exists(path) || !fs::exists(target) ||
                !fs::equivalent(path, target),
            "Choose a separate preset file to keep your assembly source.");
    launch("Exporting preset...",
           [this, key, target] {
             return work.mech({L"export-preset", stage().wstring(), wide(key),
                               L"--out", target.wstring()});
           },
           [this, key, target](Result result) {
             Workspace::checked(result);
             notice = "Saved " + key + " to " + displayPath(target);
           });
  }
  void importPreset(const fs::path &file) {
    if (file.empty())
      return;
    auto old = info.at("templates");
    fs::remove(proposed());
    launch("Importing preset...",
           [this, file] {
             return work.mech({L"import-preset", stage().wstring(),
                               file.wstring(), L"--out", proposed().wstring()});
           },
           [this, old](Result result) {
             Workspace::checked(result);
             apply(read(proposed()), true, [this, old] {
               for (const auto &row : info.at("templates").items()) {
                 if (!old.contains(row.key())) {
                   editInstance = false;
                   selectTemplate(row.key());
                   notice = "Imported " + row.key() +
                            ". Choose the mount sockets and insert the part.";
                   return;
                 }
               }
               notice = "This template revision is already available.";
             });
           });
  }
  void loadCatalog() {
    work.init();
    launch("Loading part catalog...",
           [this] { return work.mech({L"catalog"}); }, [this](Result result) {
             auto catalog = J::parse(Workspace::checked(result));
             browser.shipped = catalog.at("templates");
             browser.packErrors = catalog.value("pack_errors", J::object());
             require(!browser.shipped.empty(), "Template catalog is empty");
             notice.clear();
           });
  }
  void usePart(const std::string &key) {
    if (source.empty()) {
      create([this, key] { usePart(key); });
      return;
    }
    selectTemplate(key);
    editInstance = false;
    newSocketRole.clear();
    auto base = key.substr(0, key.find('@'));
    std::replace(base.begin(), base.end(), '-', '_');
    const auto &spec = info.at("templates").at(key);
    const auto example = browser.example(work.bin, spec);
    if (!example.empty()) {
      auto doc = J::parse(read(example));
      for (const auto &part : doc.at("instances"))
        if (part.value("template", std::string()) ==
            spec.at("kind").get<std::string>() + "@1") {
          base = part.at("id");
          break;
        }
    }
    base.resize(std::min<size_t>(base.size(), 12));
    auto id = base;
    const auto &taken = info.at("instance_details");
    for (int i = 2; taken.contains(id); i++)
      id = base + "_" + std::to_string(i);
    strncpy_s(newId, id.c_str(), _TRUNCATE);
    browser.open = false;
  }
  void openExample(const fs::path &example, const std::string &partKey = {}) {
    require(!example.empty(), "No example is packaged for this part");
    open(example, [this, partKey] {
      for (const auto &row : info.at("instance_details").items())
        if (row.value().at("template") == partKey) {
          editInstance = true;
          selectInstance(row.key());
          break;
        }
      path.clear();
      disk.clear();
      browser.open = false;
    });
  }
  void showCatalogGeometry(const fs::path &example, const std::string &key,
                           const J &spec) {
    if (previewFamilyId != key) {
      if (pending.valid())
        return;
      previewFamilyId = key;
      catalogGeometry = false;
      catalogChains.clear();
      previewError.clear();
      work.init();
      auto file = work.folder / L"catalog-preview.json";
      fs::remove(file);
      bool nativeAnchor = spec.at("kind") == "native-chain-anchor";
      auto kind = spec.at("kind").get<std::string>();
      launch("Loading part preview...",
             [this, example, file, nativeAnchor] {
               return work.mech({L"resolve", example.wstring(),
                                 nativeAnchor ? L"--out" : L"--asset-out",
                                 file.wstring()});
             },
             [this, example, file, key, kind, nativeAnchor](Result result) {
               try {
                 require(result.code == 0 && fs::exists(file), result.output);
                 auto asset = J::parse(read(file));
                 if (nativeAnchor) {
                   catalogChains = chainMarkers(asset);
                   J geometry = std::move(asset.at("asset"));
                   asset = std::move(geometry);
                 }
                 std::string prefix;
                 auto document = J::parse(read(example));
                 for (const auto &part : document.at("instances")) {
                   const auto revision = part.value("template", std::string());
                   if (revision == key || revision == kind + "@1") {
                     prefix = part.at("id").get<std::string>() + "_";
                     break;
                   }
                 }
                 if (!prefix.empty()) {
                   auto own = J::array();
                   for (const auto &part : asset.at("parts"))
                     if (part.at("id").get<std::string>().starts_with(prefix))
                       own.push_back(part);
                   if (!own.empty())
                     asset["parts"] = std::move(own);
                 }
                 catalogPreview.set(std::move(asset), false);
                 catalogPreview.readOnlyViewport = true;
                 catalogPreview.fitNextViewport = true;
                 catalogGeometry = true;
                 notice.clear();
               } catch (const std::exception &error) {
                 previewError = error.what();
                 notice = previewError;
               }
             });
    }
    if (catalogGeometry) {
      const auto origin = ImGui::GetCursorScreenPos();
      catalogPreview.viewport(false);
      if (!catalogChains.empty()) {
        const auto size = ImGui::GetItemRectSize();
        auto draw = ImGui::GetWindowDrawList();
        draw->PushClipRect(origin, {origin.x + size.x, origin.y + size.y},
                           true);
        for (const auto &[socket, anchor] : catalogChains)
          drawChainMarker(
              draw, markerPosition(catalogPreview, origin, size, anchor.world),
              anchor);
        draw->PopClipRect();
      }
    } else if (!previewError.empty())
      ImGui::TextWrapped("%s", previewError.c_str());
    else
      ImGui::TextUnformatted("Loading part preview...");
  }
  void catalogPanel() {
    if (!triedCatalog) {
      triedCatalog = true;
      operate([&] { loadCatalog(); });
    }
    const auto &catalog =
        info.contains("templates") ? info.at("templates") : browser.shipped;
    if (!browser.packErrors.empty() &&
        ImGui::CollapsingHeader("Unavailable part packs")) {
      for (const auto &pack : browser.packErrors.items())
        ImGui::TextWrapped("%s: %s", pack.key().c_str(),
                           pack.value().get<std::string>().c_str());
    }
    if (catalog.empty()) {
      ImGui::TextWrapped("The workbench could not load the part catalog.");
      if (ImGui::Button("Reload catalog"))
        operate([&] { loadCatalog(); });
      return;
    }
    ImGui::SetNextItemWidth(250);
    ImGui::InputTextWithHint("##search", "Search parts, mounts or descriptions",
                             browser.query, sizeof(browser.query));
    ImGui::SameLine();
    std::set<std::string> families;
    for (const auto &row : catalog.items())
      families.insert(familyFor(row.value()));
    ImGui::SetNextItemWidth(200);
    if (ImGui::BeginCombo("##family", browser.family.empty()
                                          ? "All families"
                                          : browser.family.c_str())) {
      if (ImGui::Selectable("All families", browser.family.empty()))
        browser.family.clear();
      for (const auto &family : families)
        if (ImGui::Selectable(family.c_str(), family == browser.family))
          browser.family = family;
      ImGui::EndCombo();
    }
    auto rows = browser.matches(catalog);
    ImGui::SameLine();
    ImGui::TextDisabled("%zu parts", rows.size());
    if (rows.empty()) {
      ImGui::TextUnformatted("No matching parts.");
      return;
    }
    if (std::find(rows.begin(), rows.end(), browser.selected) == rows.end())
      browser.selected = rows.front();
    if (ImGui::BeginTable("Part catalog", 2,
                          ImGuiTableFlags_Resizable |
                              ImGuiTableFlags_BordersInnerV)) {
      ImGui::TableSetupColumn("Parts", ImGuiTableColumnFlags_WidthFixed, 320);
      ImGui::TableSetupColumn("Part details",
                              ImGuiTableColumnFlags_WidthStretch);
      ImGui::TableNextColumn();
      ImGui::BeginChild("Catalog results", {0, 0});
      std::string group;
      for (const auto &key : rows) {
        const auto &spec = catalog.at(key);
        if (group != familyFor(spec)) {
          group = familyFor(spec);
          ImGui::SeparatorText(group.c_str());
        }
        ImGui::PushID(key.c_str());
        std::string label = titleFor(key, spec);
        if (key != spec.at("kind").get<std::string>() + "@1")
          label += "  [" + key + "]";
        if (ImGui::Selectable(label.c_str(), key == browser.selected))
          browser.selected = key;
        ImGui::PopID();
      }
      ImGui::EndChild();
      ImGui::TableNextColumn();
      ImGui::BeginChild("Part details", {0, 0});
      const auto key = browser.selected;
      const auto spec = catalog.at(key);
      ImGui::SeparatorText(titleFor(key, spec).c_str());
      ImGui::TextDisabled("%s", key.c_str());
      ImGui::TextWrapped("%s",
                         spec.value("description", std::string()).c_str());
      ImGui::SeparatorText("Required mount sockets");
      const auto hints = spec.value("mount_roles", J::object());
      for (const std::string role : spec.at("mounts")) {
        if (hints.contains(role))
          ImGui::TextWrapped("%s  %s", role.c_str(),
                             hints.at(role).get<std::string>().c_str());
        else
          ImGui::TextUnformatted(role.c_str());
      }
      const auto channelSpec = controlRoles(spec);
      if (!channelSpec.empty()) {
        ImGui::SeparatorText("Motion controls");
        for (const auto &ch : channelSpec.items())
          ImGui::TextWrapped("%s  %s", ch.key().c_str(),
                             ch.value().is_string()
                                 ? ch.value().get<std::string>().c_str()
                                 : "");
      }
      ImGui::Spacing();
      if (ImGui::Button(source.empty() ? "Start assembly with this part"
                                       : "Configure in this assembly"))
        operate([&] { usePart(key); });
      fs::path example = browser.example(work.bin, spec);
      if (!example.empty()) {
        ImGui::SameLine();
        if (ImGui::Button("Open editable example") && discard(dirty()))
          operate([&] { openExample(example, key); });
        ImGui::SeparatorText("Example geometry");
        showCatalogGeometry(example, key, spec);
      }
      ImGui::EndChild();
      ImGui::EndTable();
    }
  }
  void parameterFields() {
    const auto specs = selectedSpec.value("parameters", J::object());
    for (auto &item : parameterValues.items()) {
      std::string key = item.key(), label = key;
      std::replace(label.begin(), label.end(), '_', ' ');
      auto rules = specs.value(key, J::object());
      std::string unit = rules.value("unit", std::string());
      if (!unit.empty())
        label += " (" + unit + ")";
      const auto type = rules.value("type", std::string());
      ImGui::SetNextItemWidth(120);
      if (rules.contains("enum")) {
        auto options = rules.at("enum");
        auto value = item.value();
        auto display = [](const J &v) {
          return v.is_string() ? v.get<std::string>() : v.dump();
        };
        if (ImGui::BeginCombo(label.c_str(), display(value).c_str())) {
          for (const auto &v : options)
            if (ImGui::Selectable(display(v).c_str(), v == value))
              item.value() = v;
          ImGui::EndCombo();
        }
      } else if (item.value().is_boolean()) {
        bool value = item.value();
        if (ImGui::Checkbox(label.c_str(), &value))
          item.value() = value;
      } else if (type == "integer" || type == "int") {
        int n = item.value().get<int>();
        if (ImGui::InputInt(label.c_str(), &n))
          item.value() = n;
      } else if (item.value().is_number()) {
        double n = item.value().get<double>();
        if (ImGui::InputDouble(label.c_str(), &n, 0, 0, "%.5g"))
          item.value() = n;
      } else if (item.value().is_string()) {
        char value[256]{};
        strncpy_s(value, item.value().get<std::string>().c_str(), _TRUNCATE);
        if (ImGui::InputText(label.c_str(), value, sizeof(value)))
          item.value() = value;
      }
      if (ImGui::IsItemHovered() &&
          (rules.contains("minimum") || rules.contains("maximum"))) {
        auto low = rules.contains("minimum") ? rules.at("minimum").dump()
                                             : std::string("open");
        auto high = rules.contains("maximum") ? rules.at("maximum").dump()
                                              : std::string("open");
        ImGui::SetTooltip("Range %s to %s", low.c_str(), high.c_str());
      }
    }
  }
  void fields() {
    if (ImGui::RadioButton("Insert template", !editInstance)) {
      editInstance = false;
      selectTemplate(templateId);
    }
    if (!info.at("instances").empty()) {
      ImGui::SameLine();
      if (ImGui::RadioButton("Edit instance", editInstance)) {
        editInstance = true;
        selectInstance(info.at("instances").at(0));
      }
    }
    if (editInstance) {
      if (select("Instance", instanceId, info.at("instances")))
        selectInstance(instanceId);
      ImGui::TextDisabled("%s", info.at("instance_details")
                                    .at(instanceId)
                                    .at("template")
                                    .get<std::string>()
                                    .c_str());
    } else {
      ImGui::TextWrapped("%s", titleFor(templateId, selectedSpec).c_str());
      if (ImGui::SmallButton("Choose a different part"))
        browser.open = true;
      ImGui::InputText("Instance ID", newId, sizeof(newId));
    }
    ImGui::SeparatorText("Mount sockets");
    mountPicker();
    const auto channelSpec = controlRoles(selectedSpec);
    if (!channelSpec.empty()) {
      ImGui::SeparatorText("Control bindings");
      for (const auto &ch : channelSpec.items()) {
        char name[32]{};
        strncpy_s(name, driveNames.value(ch.key(), std::string()).c_str(),
                  _TRUNCATE);
        if (ImGui::InputTextWithHint(ch.key().c_str(), "Default or control ID",
                                     name, sizeof(name))) {
          if (name[0])
            driveNames[ch.key()] = std::string(name);
          else
            driveNames.erase(ch.key());
        }
      }
    }
    ImGui::SeparatorText("Dimensions and limits");
    parameterFields();
    const bool needsSocket =
        std::any_of(mounts.begin(), mounts.end(),
                    [](const J &value) { return value == ""; });
    ImGui::BeginDisabled(needsSocket);
    if (ImGui::Button(editInstance ? "Apply instance" : "Insert"))
      operate([&] { instanceAction(false); });
    ImGui::EndDisabled();
    if (needsSocket)
      ImGui::TextDisabled("Assign each required socket before inserting.");
    if (editInstance &&
        info.at("instance_details").at(instanceId).at("template") !=
            "(local)") {
      ImGui::SameLine();
      if (ImGui::Button("Make independent"))
        operate([&] { instanceAction(true); });
    }
    if (ImGui::CollapsingHeader("Reusable project presets")) {
      if (editInstance) {
        ImGui::InputText("Name and version", presetName, sizeof(presetName));
        if (ImGui::Button("Save applied dimensions as template"))
          operate([&] { makePreset(); });
      }
      if (ImGui::Button("Import preset file"))
        operate([&] { importPreset(choose(false)); });
      std::string selected = editInstance ? info.at("instance_details")
                                                .at(instanceId)
                                                .at("template")
                                                .get<std::string>()
                                          : templateId;
      if (selected != "(local)") {
        ImGui::SameLine();
        if (ImGui::Button("Export preset file"))
          operate([&] { exportPreset(selected, choose(true)); });
      }
    }
  }
  void draw(const J &openGeometry) {
    finishPending();
    if (!notice.empty()) {
      ImGui::BeginChild("Mechanical results", {0, 72}, ImGuiChildFlags_Borders);
      ImGui::TextWrapped("%s", notice.c_str());
      if (pending.valid() && ImGui::Button("Cancel"))
        work.cancel();
      ImGui::EndChild();
    }
    bool busy = pending.valid();
    ImGui::BeginDisabled(busy);
    if (ImGui::Button("New assembly") && discard(dirty()))
      operate([&] { create(); });
    ImGui::SameLine();
    if (ImGui::Button("Open assembly") && discard(dirty()))
      operate([&] { open(choose(false)); });
    ImGui::SameLine();
    if (ImGui::Button("From open geometry") && discard(dirty()))
      operate([&] { importGeometry(openGeometry); });
    ImGui::SameLine();
    if (!source.empty() &&
        ImGui::Button(browser.open ? "Back to assembly" : "Browse parts"))
      browser.open = !browser.open;
    if (source.empty() || browser.open) {
      ImGui::SeparatorText("Part catalog");
      catalogPanel();
      ImGui::EndDisabled();
      return;
    }
    ImGui::SameLine();
    if (ImGui::Button("Save"))
      operate([&] { save(path.empty() ? choose(true) : path); });
    ImGui::SameLine();
    if (ImGui::Button("Save as"))
      operate([&] { save(choose(true)); });
    ImGui::SameLine();
    ImGui::TextDisabled("%s%s",
                        path.empty()
                            ? "Untitled assembly"
                            : displayPath(path.filename()).c_str(),
                        dirty() ? " *" : "");
    if (ImGui::BeginTable("Assembly workspace", 2,
                          ImGuiTableFlags_Resizable |
                              ImGuiTableFlags_BordersInnerV)) {
      ImGui::TableSetupColumn("Mechanical controls",
                              ImGuiTableColumnFlags_WidthFixed, 355);
      ImGui::TableSetupColumn("Posed assembly",
                              ImGuiTableColumnFlags_WidthStretch);
      ImGui::TableNextColumn();
      ImGui::BeginChild("Mechanical tools", {0, 0}, ImGuiChildFlags_None);
      ImGui::BeginDisabled(draft);
      if (ImGui::Button("Undo"))
        operate([&] { travel(true); });
      ImGui::SameLine();
      if (ImGui::Button("Redo"))
        operate([&] { travel(false); });
      ImGui::SameLine();
      if (ImGui::Button("Sweep"))
        operate([&] { job(false); });
      ImGui::SameLine();
      if (ImGui::Button("Export native"))
        operate([&] { job(true); });
      fields();
      socketFields();
      motionFields();
      if (ImGui::CollapsingHeader("Asset identity")) {
        ImGui::InputText("Asset ID", assetId, sizeof(assetId));
        if (ImGui::Button("Apply ID"))
          operate([&] {
            auto doc = J::parse(source);
            doc["id"] = std::string(assetId);
            apply(doc.dump(2) + "\n", true);
          });
      }
      ImGui::EndDisabled();
      if (ImGui::CollapsingHeader("Assembly source and sockets")) {
        if (multiline("##assemblysource", sourceText, 215))
          draft = true;
        if (ImGui::Button("Apply source") && draft)
          operate([&] { apply(sourceText.data(), true); });
        ImGui::SameLine();
        if (ImGui::Button("Reset text")) {
          fillText(sourceText, source);
          draft = false;
        }
      }
      ImGui::EndChild();
      ImGui::TableNextColumn();
      ImGui::BeginChild("Mechanical pose", {0, 0}, ImGuiChildFlags_None);
      ImGui::Checkbox("Sockets", &showSockets);
      if (!mountedChains.empty()) {
        ImGui::SameLine();
        ImGui::Checkbox("Chain anchors", &showChains);
      }
      ImGui::SameLine();
      if (ImGui::Button("Fit view"))
        preview.fitNextViewport = true;
      for (auto &[name, value] : controls) {
        bool changed = ImGui::SliderFloat(name.c_str(), &value, 0, 1);
        if (!pending.valid() &&
            ((changed && GetTickCount64() >= nextPoseRefresh) ||
             ImGui::IsItemDeactivatedAfterEdit())) {
          startResolve(false, controls);
          nextPoseRefresh = GetTickCount64() + 125;
        }
      }
      viewport();
      ImGui::EndChild();
      ImGui::EndTable();
    }
    ImGui::EndDisabled();
  }
};
} // namespace machinery
