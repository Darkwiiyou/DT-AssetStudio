#pragma once
#include "trax_drive.hpp"
#include "imgui.h"
#include <commdlg.h>
#include <wincodec.h>
#include <wrl/client.h>
#pragma comment(lib, "Comdlg32.lib")
#pragma comment(lib, "Windowscodecs.lib")
#pragma comment(lib, "Ole32.lib")
namespace {
bool discard(bool dirty) {
  return !dirty ||
         MessageBoxW(GetActiveWindow(),
                     L"Discard unsaved edits to the current document?",
                     L"Asset Studio", MB_YESNO | MB_DEFBUTTON2) == IDYES;
}
using namespace studio;
using Microsoft::WRL::ComPtr;
std::string displayPath(const fs::path &path) {
  auto bytes = path.u8string();
  return std::string(bytes.begin(), bytes.end());
}
fs::path choose(bool save, bool image = false) {
  wchar_t file[32768]{};
  OPENFILENAMEW d{sizeof(d)};
  d.hwndOwner = GetActiveWindow();
  d.lpstrFile = file;
  d.nMaxFile = 32768;
  d.lpstrFilter = image ? L"Reference image\0*.png;*.jpg;*.jpeg;*.bmp\0\0"
                        : L"Asset JSON\0*.json\0\0";
  d.lpstrDefExt = L"json";
  d.Flags = OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST |
            (save ? OFN_OVERWRITEPROMPT : OFN_FILEMUSTEXIST);
  return (save ? GetSaveFileNameW(&d) : GetOpenFileNameW(&d)) ? fs::path(file)
                                                              : fs::path{};
}
struct Ref {
  UINT w = 0, h = 0;
  std::vector<ImU32> pixels;
  void load(const fs::path &p) {
    HRESULT init = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    struct Release {
      bool done;
      ~Release() {
        if (done)
          CoUninitialize();
      }
    } release{init == S_OK};
    ComPtr<IWICImagingFactory> fac;
    ComPtr<IWICBitmapDecoder> dec;
    ComPtr<IWICBitmapFrameDecode> frame;
    ComPtr<IWICBitmapScaler> scaler;
    ComPtr<IWICFormatConverter> fmt;
    auto ok = [](HRESULT hr) {
      require(SUCCEEDED(hr), "Cannot decode reference image");
    };
    ok(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER,
                        IID_PPV_ARGS(&fac)));
    ok(fac->CreateDecoderFromFilename(p.c_str(), nullptr, GENERIC_READ,
                                      WICDecodeMetadataCacheOnDemand, &dec));
    ok(dec->GetFrame(0, &frame));
    UINT x, y;
    ok(frame->GetSize(&x, &y));
    require(x && y, "Empty image");
    double k = 96. / std::max(x, y);
    UINT W = std::max(1u, UINT(x * k)), H = std::max(1u, UINT(y * k));
    ok(fac->CreateBitmapScaler(&scaler));
    ok(scaler->Initialize(frame.Get(), W, H, WICBitmapInterpolationModeFant));
    ok(fac->CreateFormatConverter(&fmt));
    ok(fmt->Initialize(scaler.Get(), GUID_WICPixelFormat32bppRGBA,
                       WICBitmapDitherTypeNone, nullptr, 0,
                       WICBitmapPaletteTypeCustom));
    std::vector<ImU32> buffer(W * H);
    ok(fmt->CopyPixels(nullptr, W * 4, W * H * 4, (BYTE *)buffer.data()));
    w = W;
    h = H;
    pixels.swap(buffer);
  }
  void show() {
    if (!w)
      return;
    auto pos = ImGui::GetCursorScreenPos();
    auto dl = ImGui::GetWindowDrawList();
    float s = 2;
    ImGui::Dummy({w * s, h * s});
    for (UINT y = 0; y < h; y++)
      for (UINT x = 0; x < w; x++)
        dl->AddRectFilled({pos.x + x * s, pos.y + y * s},
                          {pos.x + (x + 1) * s, pos.y + (y + 1) * s},
                          pixels[y * w + x]);
  }
};
struct Studio {
  J doc = blank();
  Model model = compile(doc);
  bool driving=false, isBlade=false, isTrax=false;
  int inspection=0;bool inspectionWidth=false;
  bool frameForCatalog=false;
  bool followPoses=false, fitNextViewport=false, readOnlyViewport=false;
  trax::Drive drive;
  Model moving;
  std::vector<std::string> groups;
  unsigned long long lastDrive=0;
  fs::path path;
  std::string disk, notice;
  int selected = 0;
  std::vector<J> undo, redo;
  std::vector<char> jsonBuffer = std::vector<char>(1);
  bool reloadText = true;
  bool dirty = false, watch = true, wire = false, boxes = false;
  float yaw = .65f, pitch = .32f, zoom = 42;
  V focus{0, 0, 0};
  unsigned long long poll = 0;
  Ref ref;
  int outlinePoint = 0, draggingHandle = -1;
  float outlineScale = 1;
  ImVec2 outlineOrigin{};

  // Edit the unwrapped outline. Drags keep the same view until release,
  // even when the selected point becomes a new extreme.
  bool editOutline(J &p) {
    auto &pts = p.at("outline");
    int n = int(pts.size());
    outlinePoint = std::clamp(outlinePoint, 0, n - 1);
    ImGui::TextUnformatted("Outline - drag a point or its control");
    const ImVec2 top = ImGui::GetCursorScreenPos();
    const ImVec2 area{std::max(100.f, ImGui::GetContentRegionAvail().x), 150.f};
    ImGui::InvisibleButton("##outline", area);
    if (!ImGui::IsItemActive() || ImGui::IsItemActivated()) {
      draggingHandle = -1;
      V low{10000, 10000, 0}, high{-10000, -10000, 0};
      for (auto &pt : pts)
        for (int k = 0; k < int(pt.size()); ++k) {
          double value = pt[k].get<double>();
          low[k % 2] = std::min(low[k % 2], value);
          high[k % 2] = std::max(high[k % 2], value);
        }
      double sx = (area.x - 32) / (high[0] - low[0]),
             sy = (area.y - 32) / (high[1] - low[1]);
      outlineScale = float(std::min(sx, sy));
      outlineOrigin = {
          float(area.x / 2 - (high[0] + low[0]) * outlineScale / 2),
          float(area.y / 2 + (high[1] + low[1]) * outlineScale / 2)};
    }
    auto pixel = [&](double x, double y) {
      return ImVec2(float(top.x + outlineOrigin.x + x * outlineScale),
                    float(top.y + outlineOrigin.y - y * outlineScale));
    };
    auto draw = ImGui::GetWindowDrawList();
    draw->AddRectFilled(top, {top.x + area.x, top.y + area.y},
                        IM_COL32(26, 31, 33, 255));
    const auto mouse = ImGui::GetMousePos();
    float nearest = 100.f;
    for (int i = 0; i < n; ++i) {
      auto &a = pts[i], &b = pts[(i + 1) % n];
      auto from = pixel(a[0], a[1]), to = pixel(b[0], b[1]);
      auto color = i == outlinePoint ? IM_COL32(255, 191, 51, 255)
                                     : IM_COL32(150, 209, 225, 255);
      if (a.size() == 4) {
        auto ctrl = pixel(a[2], a[3]);
        draw->AddLine(from, ctrl, IM_COL32(130, 130, 130, 255));
        draw->AddLine(ctrl, to, IM_COL32(130, 130, 130, 255));
        draw->AddBezierQuadratic(from, ctrl, to, color, 2.f,
                                 p.value("curve_steps", 6));
      } else
        draw->AddLine(from, to, color, 2.f);
      for (int k = 0; k < int(a.size()); k += 2) {
        auto handle = pixel(a[k], a[k + 1]);
        draw->AddCircleFilled(handle, 4.f,
                              k ? IM_COL32(244, 132, 120, 255) : color);
        float dx = handle.x - mouse.x, dy = handle.y - mouse.y;
        if (ImGui::IsItemActivated() && dx * dx + dy * dy < nearest) {
          nearest = dx * dx + dy * dy;
          outlinePoint = i;
          draggingHandle = k;
        }
      }
    }
    bool moved = false;
    if (ImGui::IsItemActive() && draggingHandle >= 0 &&
        ImGui::IsMouseDragging(0)) {
      auto &point = pts[outlinePoint];
      const auto delta = ImGui::GetIO().MouseDelta;
      if (draggingHandle + 1 < int(point.size()) && (delta.x || delta.y)) {
        point[draggingHandle] =
            (mouse.x - top.x - outlineOrigin.x) / outlineScale;
        point[draggingHandle + 1] =
            (top.y + outlineOrigin.y - mouse.y) / outlineScale;
        moved = true;
      }
    }
    ImGui::SliderInt("Point", &outlinePoint, 0, n - 1);
    auto &a = pts[outlinePoint], &b = pts[(outlinePoint + 1) % n];
    for (int k = 0; k < int(a.size()); k += 2) {
      float xy[] = {a[k].get<float>(), a[k + 1].get<float>()};
      if (ImGui::DragFloat2(k ? "Control XY" : "Point XY", xy,
                            1.f / outlineScale)) {
        a[k] = xy[0];
        a[k + 1] = xy[1];
        return true;
      }
    }
    bool curve = a.size() == 4;
    if (ImGui::Checkbox("Curve to next point", &curve)) {
      if (curve) {
        auto mid = profile::sample(a, b, .5);
        a.push_back(mid.x);
        a.push_back(mid.y);
      } else
        a = J::array({a[0], a[1]});
      return true;
    }
    if (n < 64 && ImGui::Button("Split edge")) {
      auto mid = profile::sample(a, b, .5);
      J next = J::array({mid.x, mid.y});
      if (curve) {
        for (int k = 0; k < 2; ++k) {
          double control = a[k + 2];
          next.push_back((control + b[k].get<double>()) / 2);
          a[k + 2] = (a[k].get<double>() + control) / 2;
        }
      }
      pts.insert(pts.begin() + outlinePoint + 1, next);
      ++outlinePoint;
      return true;
    }
    if (n < 64)
      ImGui::SameLine();
    if (n > 3 && ImGui::Button("Remove point")) {
      pts.erase(pts.begin() + outlinePoint);
      return true;
    }
    int steps = p.value("curve_steps", 6);
    if (ImGui::SliderInt("Curve steps", &steps, 2, 32)) {
      p["curve_steps"] = steps;
      return true;
    }
    return moved;
  }
  void remember() {
    if (undo.size() >= 60)
      undo.erase(undo.begin());
    undo.push_back(doc);
    redo.clear();
  }
  void set(J value, bool history) {
    auto next = compile(value, true);
    if (history)
      remember();
    doc = std::move(value);
    model = std::move(next);
    driving=false; inspection=0; moving={}; groups.clear();
    isBlade=trax::blade(doc); isTrax=trax::owns(doc);
    if(isTrax) for(const auto &p:doc["parts"]) groups.push_back(p.value("rig_group",std::string("frame")));
    selected = std::clamp(selected, 0, int(doc["parts"].size()) - 1);
    dirty = true;
    reloadText = true;
  }
  void fit() {
    V lo = model.faces[0].a, hi = lo;
    for (auto &f : model.faces)
      for (auto v : {f.a, f.b, f.c})
        for (int i = 0; i < 3; i++) {
          lo[i] = std::min(lo[i], v[i]);
          hi[i] = std::max(hi[i], v[i]);
        }
    focus = scale(add(lo, hi), .5);
    zoom = float(310 / std::max(.25, sqrt(dot(sub(hi, lo), sub(hi, lo)))));
  }
  bool commit(const J &j) {
    try {
      set(j, true);
      return true;
    } catch (const std::exception &e) {
      notice = e.what();
      return false;
    }
  }
  void open(fs::path p) {
    if (p.empty())
      return;
    auto bytes = read(p);
    set(J::parse(bytes), true);
    path = p;
    disk = bytes;
    dirty = false;
    fit();
    notice = "Opened " + displayPath(path);
  }
  void save(fs::path p) {
    if (p.empty())
      return;
    if (p == path && fs::exists(p))
      require(read(p) == disk,
              "File changed externally. Use Save As or reload.");
    auto b = doc.dump(2) + "\n";
    atomic(p, b);
    path = p;
    disk = b;
    dirty = false;
    notice = "Saved " + displayPath(p);
  }
  void history(bool back) {
    auto &src = back ? undo : redo;
    auto &dst = back ? redo : undo;
    if (src.empty())
      return;
    auto j = src.back();
    dst.push_back(doc);
    set(j, false);
    src.pop_back();
  }
  std::string unique() {
    int n = 1;
    while (true) {
      auto s = "part_" + std::to_string(n++);
      bool found = false;
      for (auto &p : doc["parts"])
        if (p["id"] == s)
          found = true;
      if (!found)
        return s;
    }
  }
  void Tick() {
    if(driving){
      DWORD pid=0;GetWindowThreadProcessId(GetForegroundWindow(),&pid);
      bool active=pid==GetCurrentProcessId() && !trax::key(VK_ESCAPE) && !ImGui::GetIO().WantTextInput;
      if(!active){driving=false;moving={};}
      else{
        auto now=GetTickCount64(); double dt=std::min(.10,(now-lastDrive)/1000.);lastDrive=now;
        auto prev=drive;
        auto input=trax::read();
        while(dt>1e-8){double step=std::min(dt,1./120);drive.step(input,step,isBlade);dt-=step;}
        trax::pose(model,moving,groups,drive);
      }
    }
    if (!watch || path.empty() || GetTickCount64() < poll)
      return;
    poll = GetTickCount64() + (followPoses ? 250 : 750);
    try {
      auto b = read(path);
      if (b == disk)
        return;
      if (dirty) {
        notice =
            "External edit waiting. Save As to keep local edits, or Reload.";
        return;
      }
      set(J::parse(b), !followPoses);
      disk = b;
      dirty = false;
      notice = "Reloaded external edit";
    } catch (const std::exception &e) {
      notice = e.what();
    }
  }
  struct Screen {
    ImVec2 a, b, c;
    double depth;
    ImU32 color;
    int part;
  };
  template <class Project>
  void render(ImDrawList *dl, Project project, bool pick) {
    std::vector<Screen> surface;
    const auto &visible=(driving||inspection)?moving:model;
    surface.reserve(visible.faces.size());
    for (auto &f : visible.faces) {
      Screen t{};
      double da, db, dc;
      if (!project(f.a, t.a, da) || !project(f.b, t.b, db) ||
          !project(f.c, t.c, dc))
        continue;
      double winding =
          (t.b.x - t.a.x) * (t.c.y - t.a.y) - (t.b.y - t.a.y) * (t.c.x - t.a.x);
      if (winding >= 0 && doc["parts"][f.owner]["shape"] != "mesh")
        continue;
      if (winding < 0)
        std::swap(t.a, t.c);
      t.depth = (da + db + dc) / 3;
      t.part = f.owner;
      double k = .60 + .40 * std::max(0., dot(f.n, V{-.45, .80, .38}));
      t.color = IM_COL32(int(f.color[0] * k), int(f.color[1] * k),
                         int(f.color[2] * k), 255);
      surface.push_back(t);
    }
    std::stable_sort(surface.begin(), surface.end(),
                     [](auto &a, auto &b) { return a.depth > b.depth; });
    auto mouse = ImGui::GetIO().MousePos;
    for (auto &t : surface) {
      dl->AddTriangleFilled(t.a, t.b, t.c, t.color);
      if (wire)
        dl->AddTriangle(t.a, t.b, t.c, IM_COL32(55, 60, 66, 160));
      if (pick) {
        auto side = [&](ImVec2 a, ImVec2 b) {
          return (b.x - a.x) * (mouse.y - a.y) - (b.y - a.y) * (mouse.x - a.x);
        };
        auto a = side(t.a, t.b), b = side(t.b, t.c), c = side(t.c, t.a);
        if ((a >= 0 && b >= 0 && c >= 0) || (a <= 0 && b <= 0 && c <= 0))
          selected = t.part;
      }
    }
    if (boxes && !driving)
      for (auto &b : model.boxes) {
        V h = b["half"], p = b["center"];
        Q q = b["rot"];
        for (int i = 0; i < 8; i++)
          for (int k = 0; k < 3; k++)
            if (!(i & (1 << k))) {
              auto corner = [&](int j) {
                V v = h;
                for (int n = 0; n < 3; n++)
                  if (!(j & (1 << n)))
                    v[n] = -v[n];
                return add(p, rotate(q, v));
              };
              ImVec2 u, v;
              double a, c;
              if (project(corner(i), u, a) &&
                  project(corner(i | (1 << k)), v, c))
                dl->AddLine(u, v, IM_COL32(86, 230, 160, 255));
            }
      }
  }
  void inspect(int preset){
    if(!isTrax || !preset){inspection=0;fit();return;}
    driving=false;inspectionWidth=true;inspection=preset;drive={};
    const char* part=nullptr;
    if(preset==1){
      drive.arm=.44;drive.tilt=.10;yaw=.98f;pitch=.31f;focus={0,2.05,1.00};zoom=132;part="rocker_web";
    }else if(preset==2){
      drive.arm=drive.liftLimit();drive.tilt=(isBlade?-12.:-45.)*trax::rad;
      yaw=1.33f;pitch=.12f;focus={0,2.67,.17};zoom=110;part="bucket_pushrods";
    }else if(preset==3){
      drive.rip=-.55; yaw=2.39f;pitch=.28f;focus={0,1.09,-3.15};zoom=183;part="lower_draft_arms";
    }else{
      drive.arm=.28;drive.leftMeters=.15;drive.rightMeters=-.12;
      yaw=1.64f;pitch=.08f;focus={.74,.92,0};zoom=177;part="r_drive_teeth";
    }
    for(int i=0;i<int(doc["parts"].size());++i)if(doc["parts"][i]["id"]==part)selected=i;
    moving=model;trax::pose(model,moving,groups,drive);
  }
  template<class Project>
  void depthView(ImDrawList *dl,Project project,ImVec2 origin,float w,float h,bool pick) {
    int width=std::max(1,int(w)),height=std::max(1,int(h));
    struct Pixel{float z=FLT_MAX;ImU32 color=0;int owner=-1;};
    std::vector<Pixel> pixels(size_t(width)*height);
    auto &mesh=(driving||inspection)?moving:model;
    for(auto &f:mesh.faces){
      ImVec2 pts[3];double depths[3];int i=0;
      for(auto v:{f.a,f.b,f.c}){project(v,pts[i],depths[i]);pts[i].x-=origin.x;pts[i].y-=origin.y;++i;}
      auto a=pts[0],b=pts[1],c=pts[2];
      float det=(b.y-c.y)*(a.x-c.x)+(c.x-b.x)*(a.y-c.y);
      if(fabs(det)<.0001)continue;
      int x0=std::max(0,int(floor(std::min({a.x,b.x,c.x})))),x1=std::min(width-1,int(ceil(std::max({a.x,b.x,c.x}))));
      int y0=std::max(0,int(floor(std::min({a.y,b.y,c.y})))),y1=std::min(height-1,int(ceil(std::max({a.y,b.y,c.y}))));
      double shade=.68+.35*std::max(0.,dot(f.n,V{.45,.82,.32}));
      auto color=IM_COL32(int(f.color[0]*shade),int(f.color[1]*shade),int(f.color[2]*shade),255);
      for(int y=y0;y<=y1;++y)for(int x=x0;x<=x1;++x){
        float dx=x+.5f-c.x,dy=y+.5f-c.y;
        float u=((b.y-c.y)*dx+(c.x-b.x)*dy)/det,v=((c.y-a.y)*dx+(a.x-c.x)*dy)/det,q=1-u-v;
        if(u<0 || v<0 || q<0)continue;
        float z=float(u*depths[0]+v*depths[1]+q*depths[2]);auto &p=pixels[size_t(y)*width+x];
        if(z<p.z)p={z,color,f.owner};
      }
    }
    for(int y=0;y<height;++y)for(int x=0;x<width;){
      int end=x+1;auto color=pixels[size_t(y)*width+x].color;
      while(end<width && pixels[size_t(y)*width+end].color==color)++end;
      if(color)dl->AddRectFilled({origin.x+x,origin.y+y},{origin.x+end,origin.y+y+1},color);
      x=end;
    }
    auto mouse=ImGui::GetIO().MousePos;int x=int(mouse.x-origin.x),y=int(mouse.y-origin.y);
    if(pick && x>=0 && x<width && y>=0 && y<height){int owner=pixels[size_t(y)*width+x].owner;if(owner>=0)selected=owner;}
  }
  void viewport(bool wide) {
    auto origin = ImGui::GetCursorScreenPos();
    float w = std::max(100.f, ImGui::GetContentRegionAvail().x),
          h = wide ? std::max(350.f, ImGui::GetContentRegionAvail().y - 95)
                   : 270;
    ImGui::InvisibleButton("Orbit viewport", {w, h},
                           ImGuiButtonFlags_MouseButtonLeft |
                               ImGuiButtonFlags_MouseButtonRight);
    bool hover = ImGui::IsItemHovered() && !driving;
    auto &io = ImGui::GetIO();
    if (hover) {
      if (ImGui::IsMouseDragging(1)) {
        yaw += io.MouseDelta.x * .012f;
        pitch = std::clamp(pitch + io.MouseDelta.y * .012f, -1.5f, 1.5f);
      }
      zoom = std::clamp(zoom * float(pow(1.12, io.MouseWheel)), .15f, 800.f);
    }
    auto dl = ImGui::GetWindowDrawList();
    dl->PushClipRect(origin, {origin.x + w, origin.y + h}, true);
    dl->AddRectFilled(origin, {origin.x + w, origin.y + h},
                      IM_COL32(35, 40, 42, 255));
    V r{cos(yaw), 0, -sin(yaw)},
        up{-sin(yaw) * sin(pitch), cos(pitch), -cos(yaw) * sin(pitch)},
        d{sin(yaw) * cos(pitch), sin(pitch), cos(yaw) * cos(pitch)};
    if((frameForCatalog || fitNextViewport) && !model.faces.empty()){
      fitNextViewport=false;
      double left=DBL_MAX,right=-DBL_MAX,bottom=DBL_MAX,top=-DBL_MAX;
      for(const auto &face:model.faces){
        for(auto point:{face.a,face.b,face.c}){
          double x=dot(point,r),y=dot(point,up);
          left=std::min(left,x);right=std::max(right,x);
          bottom=std::min(bottom,y);top=std::max(top,y);
        }
      }
      focus=add(scale(r,(left+right)*.5),scale(up,(bottom+top)*.5));
      zoom=float(.85*std::min(w/std::max(.001,right-left),h/std::max(.001,top-bottom)));
    }
    if (hover && ImGui::IsMouseDragging(2)) {
      focus = add(focus, add(scale(r, -io.MouseDelta.x / zoom),
                             scale(up, io.MouseDelta.y / zoom)));
    }
    if (hover && !inspection && !readOnlyViewport && io.KeyShift && ImGui::IsMouseDragging(0) &&
        (io.MouseDelta.x || io.MouseDelta.y)) {
      auto j = doc;
      auto &part = j["parts"][selected];
      V delta = add(scale(r, io.MouseDelta.x / zoom),
                    scale(up, -io.MouseDelta.y / zoom));
      auto par = part.value("parent", std::string());
      if (!par.empty())
        for (int i = 0; i < selected; i++)
          if (j["parts"][i]["id"] == par) {
            auto q = model.poses[i].q;
            delta = rotate({-q[0], -q[1], -q[2], q[3]}, delta);
            break;
          }
      part["position"] = add(vec(part["position"]), delta);
      commit(j);
    }
    V center=focus;
    if(driving){center[0]+=drive.x;center[2]+=drive.z;}
    auto project = [&](V v, ImVec2 &o, double &z) {
      v = sub(v, center);
      o = {origin.x + w * .5f + float(dot(v, r) * zoom),
           origin.y + h * .5f - float(dot(v, up) * zoom)};
      z = -dot(v, d);
      return true;
    };
    auto grid = [&](V a, V b, ImU32 color) {
      ImVec2 u, v;
      double z;
      if(driving){
        a[0]+=floor(drive.x);b[0]+=floor(drive.x);
        a[2]+=floor(drive.z);b[2]+=floor(drive.z);
      }
      project(a, u, z);
      project(b, v, z);
      dl->AddLine(u, v, color);
    };
    for (int i = -15; i <= 15; i++) {
      grid({double(i), 0, -15}, {double(i), 0, 15},
           i ? IM_COL32(61, 69, 69, 160) : IM_COL32(78, 116, 124, 255));
      grid({-15, 0, double(i)}, {15, 0, double(i)},
           i ? IM_COL32(61, 69, 69, 160) : IM_COL32(146, 96, 73, 255));
    }
    if(!wire && !boxes)depthView(dl,project,origin,w,h,hover && ImGui::IsMouseClicked(0));
    else render(dl, project, hover && ImGui::IsMouseClicked(0));
    dl->PopClipRect();
  }
  void Draw() {
    try {
      panel();
    } catch (const std::exception &e) {
      notice = e.what();
    }
    ImGui::TextWrapped("%s", notice.c_str());
  }
  void panel() {
    if (ImGui::Button("New") && discard(dirty)) {
      set(blank(), true);
      path.clear();
      disk.clear();
      fit();
    }
    ImGui::SameLine();
    if (ImGui::Button("Open") && discard(dirty))
      open(choose(false));
    ImGui::SameLine();
    if (ImGui::Button("Save"))
      save(path.empty() ? choose(true) : path);
    ImGui::SameLine();
    if (ImGui::Button("Save As"))
      save(choose(true));
    ImGui::SameLine();
    if (ImGui::Button("Undo"))
      history(true);
    ImGui::SameLine();
    if (ImGui::Button("Redo"))
      history(false);
    ImGui::SameLine();
    if (ImGui::Button("Reload") && !path.empty() && discard(dirty))
      open(path);
    ImGui::SameLine();
    ImGui::Checkbox("Watch file", &watch);
    ImGui::SameLine();
    if (ImGui::Button("Open live inbox") && discard(dirty)) {
      open(liveInbox());
      watch = true;
    }
    ImGui::Separator();
    ImGui::Text("%s%s    |    %d parts    %d triangles",
                doc["id"].get<std::string>().c_str(), dirty ? " *" : "",
                int(doc["parts"].size()), int(model.faces.size()));
    if (doc.value("inspection_scene", false)) {
      ImGui::TextUnformatted("Desktop assembly inspection");
    } else if (ImGui::Button("Publish to game preview")) {
      atomic(liveInbox(), doc.dump(2) + "\n");
      notice = "Published. In Dirt Town choose Open live inbox, then Place "
               "preview at aim.";
    }
    if(isTrax){
      if(ImGui::Button(driving?"End Trax test drive":"Start Trax test drive")){
        inspection=0;driving=!driving;
        if(driving){drive={};moving=model;lastDrive=GetTickCount64();}
      }
      ImGui::SameLine();
      const char *views[]={"Edit model","Lift linkage","Full dump","Rear ripper","Track drive"};
      ImGui::SetNextItemWidth(146);
      int view=inspection;
      if(ImGui::Combo("Inspection view",&view,views,5))inspect(view);
      if(inspection)ImGui::Text("Hinge %.3f m    Bucket / blade %.1f deg    Ripper tip %.3f m",drive.boom(drive.toolPivot)[1],drive.tilt/trax::rad,.40+drive.rip);
      if(driving){
        if(!isBlade){
          float load=float(drive.payload/1000.);
          if(ImGui::SliderFloat("Simulated bucket load (t)",&load,0,7.795f,"%.2f"))drive.payload=load*1000.;
        }
        ImGui::Text("Travel %.1f km/h   Hinge %.2f m   Tool %.0f deg",1.8*(drive.left+drive.right),drive.boom(drive.toolPivot)[1],drive.tilt/trax::rad);
        ImGui::TextWrapped("WASD travel and steer. Down raises, Up lowers. Left curls, Right dumps. Space brakes. [ / ] ripper. Esc ends test. Xbox pad: left stick travel, right stick implement, LT brake, D-pad ripper.");
      }
    }
    bool wide = ImGui::GetContentRegionAvail().x > 820;
    if (wide) {
      ImGui::Columns(2, "##workspace", true);
      if(inspectionWidth){
        ImGui::SetColumnWidth(0,ImGui::GetWindowWidth()*.74f);inspectionWidth=false;
      }else if (ImGui::GetColumnWidth() < 450)
        ImGui::SetColumnWidth(0, 540);
    }
    struct EndColumns {
      bool active;
      ~EndColumns() {
        if (active)
          ImGui::Columns(1);
      }
    } endColumns{wide};
    if (ImGui::Button("Fit view"))
      fit();
    ImGui::SameLine();
    ImGui::Checkbox("Wireframe", &wire);
    ImGui::SameLine();
    ImGui::Checkbox("Collision boxes", &boxes);
    if (ImGui::Button("Front")) {
      yaw = 0;
      pitch = 0;
    }
    ImGui::SameLine();
    if (ImGui::Button("Side")) {
      yaw = 1.5707963f;
      pitch = 0;
    }
    ImGui::SameLine();
    if (ImGui::Button("Top")) {
      yaw = 0;
      pitch = 1.5707963f;
    }
    ImGui::SameLine();
    if (ImGui::Button("Three-quarter")) {
      yaw = .65f;
      pitch = .32f;
    }
    viewport(wide);
    ImGui::TextWrapped(
        "Right-drag to orbit, wheel to zoom, middle-drag to pan. Click a part "
        "to select it. Shift-drag to move it.");
    if (wide)
      ImGui::NextColumn();
    ImGui::TextUnformatted("Part inspector");
    auto j = doc;
    auto &list = j["parts"];
    auto &p = list[selected];
    std::string current = p["id"];
    if (ImGui::BeginCombo("Part", current.c_str())) {
      for (int i = 0; i < int(list.size()); i++) {
        auto id = list[i]["id"].get<std::string>();
        if (ImGui::Selectable(id.c_str(), i == selected))
          selected = i;
      }
      ImGui::EndCombo();
    }
    if (current != list[selected]["id"].get<std::string>())
      return;
    auto setShape = [](J &item, const std::string &kind) {
      const bool wasBent = item["shape"] == "bent_plate";
      const bool wasProfile = item["shape"] == "profile_plate";
      if (kind != "profile_plate" && kind != "bent_plate") {
        item.erase("outline");
        item.erase("curve_steps");
        item.erase("arc_deg");
        item.erase("crown_deg");
        item.erase("crown_segments");
        item.erase("lean_deg");
      }
      item["shape"] = kind;
      if (kind == "profile_plate") {
        item["arc_deg"] = wasBent ? item.value("arc_deg", 90.0) : 0.0;
        if (!item.contains("outline"))
          item["outline"] = {{0, 0}, {1, 0}, {1, 1}, {0, 1}};
      } else if (kind == "bent_plate" && wasProfile) {
        if (!item.value("arc_deg", 0.0))
          item["arc_deg"] = 90;
      } else if (kind == "mesh" && !item.contains("vertices")) {
        item["vertices"] = {{-.5, -.5, 0}, {.5, -.5, 0}, {0, .5, 0}};
        item["triangles"] = {{0, 1, 2}};
      } else if (kind == "bent_plate" || kind == "tube_bend") {
        const bool plate = kind == "bent_plate";
        item["size"] = plate ? V{.6, .4, .02} : V{.04, .12, .04};
        item["arc_deg"] = 90.0;
        item["segments"] = plate ? 8 : 12;
        if (!plate)
          item["collision"] = false;
      }
    };
    auto addPart = [&](const std::string &kind) {
      auto item = part(unique());
      setShape(item, kind);
      if (kind == "profile_plate")
        profile::preset(item);
      if (kind == "tube_bend")
        item["material"] = "graphite";
      list.push_back(item);
      if (commit(j))
        selected = int(list.size()) - 1;
    };
    if (ImGui::Button("Add profile plate")) {
      addPart("profile_plate");
      return;
    }
    if (ImGui::Button("Add bent plate")) {
      addPart("bent_plate");
      return;
    }
    ImGui::SameLine();
    if (ImGui::Button("Add tube bend")) {
      addPart("tube_bend");
      return;
    }
    if (ImGui::Button("Add box")) {
      addPart("box");
      return;
    }
    ImGui::SameLine();
    if (ImGui::Button("Duplicate")) {
      auto copy = p;
      copy["id"] = unique();
      list.push_back(copy);
      if (commit(j))
        selected = int(list.size()) - 1;
      return;
    }
    ImGui::SameLine();
    if (ImGui::Button("Delete part")) {
      list.erase(list.begin() + selected);
      commit(j);
      return;
    }
    auto editText = [&](const char *label, std::string value, auto fn) {
      char buf[64]{};
      strncpy_s(buf, value.c_str(), _TRUNCATE);
      if (ImGui::InputText(label, buf, sizeof buf,
                           ImGuiInputTextFlags_EnterReturnsTrue)) {
        fn(std::string(buf));
        commit(j);
      }
    };
    editText("Asset ID", j.at("id"), [&](auto s) { j["id"] = s; });
    editText("Part ID", current, [&](auto s) {
      p["id"] = s;
      for (auto &item : list)
        if (item.value("parent", std::string()) == current)
          item["parent"] = s;
    });
    auto shape = p["shape"].get<std::string>();
    if (ImGui::BeginCombo("Shape", shape.c_str())) {
      for (auto s : {"box", "cylinder", "wedge", "profile_plate", "bent_plate",
                     "tube_bend", "mesh"})
        if (ImGui::Selectable(s, shape == s) && shape != s) {
          setShape(p, s);
          commit(j);
          ImGui::EndCombo();
          return;
        }
      ImGui::EndCombo();
    }
    const bool profilePlate = shape == "profile_plate";
    const bool plate = shape == "bent_plate" || profilePlate,
               tube = shape == "tube_bend";
    bool bent = !profilePlate || p.value("arc_deg", 0.0) > 0;
    if (profilePlate && ImGui::Checkbox("Bend plate", &bent)) {
      p["arc_deg"] = bent ? 90 : 0;
      commit(j);
      return;
    }
    if ((plate || tube) && bent) {
      float arc = float(p.value("arc_deg", 90.0));
      if (ImGui::SliderFloat("Arc degrees", &arc, 5.f, 180.f, "%.1f")) {
        p["arc_deg"] = arc;
        commit(j);
      }
    }
    if (plate) {
      float crown = float(p.value("crown_deg", 0.0));
      if (ImGui::SliderFloat("Crown degrees", &crown, 0.f, 180.f, "%.1f")) {
        p["crown_deg"] = crown;
        commit(j);
      }
      if (crown > 0.f) {
        int rows = p.value("crown_segments", 4);
        if (ImGui::SliderInt("Crown segments", &rows, 2, 32)) {
          p["crown_segments"] = rows;
          commit(j);
        }
      }
      float lean = float(p.value("lean_deg", 0.0));
      if (ImGui::SliderFloat("Lean degrees", &lean, -60.f, 60.f, "%.1f")) {
        p["lean_deg"] = lean;
        commit(j);
      }
      ImGui::TextUnformatted("Arc bends the width. Crown bends the height. Lean tucks +Y toward +Z.");
    }
    if (shape == "cylinder" || plate || tube) {
      int n = p.value("segments", plate ? 8 : 12);
      if (ImGui::SliderInt(!bent   ? "Width slices"
                           : plate ? "Arc segments"
                                   : "Sides",
                           &n, 3, 64)) {
        p["segments"] = n;
        commit(j);
      }
    }
    if (plate && !p.contains("outline") && ImGui::Button("Edit outline")) {
      setShape(p, "profile_plate");
      commit(j);
      return;
    }
    if (plate && p.contains("outline") &&
        ImGui::TreeNodeEx("Edit outline", ImGuiTreeNodeFlags_DefaultOpen)) {
      bool changed = editOutline(p);
      ImGui::TreePop();
      if (changed) {
        commit(j);
        return;
      }
    }
    if (shape == "mesh" && p.contains("vertices") &&
        ImGui::TreeNode("Vertices and faces")) {
      static int vertex = 0, face = 0;
      auto &vs = p["vertices"];
      auto &ts = p["triangles"];
      vertex = std::clamp(vertex, 0, int(vs.size()) - 1);
      face = std::clamp(face, 0, int(ts.size()) - 1);
      ImGui::SliderInt("Vertex", &vertex, 0, int(vs.size()) - 1);
      auto vv = vec(vs[vertex]);
      float xyz[] = {float(vv[0]), float(vv[1]), float(vv[2])};
      if (ImGui::DragFloat3("Local XYZ", xyz, .005f, -.5f, .5f)) {
        vs[vertex] = V{xyz[0], xyz[1], xyz[2]};
        commit(j);
      }
      if (ImGui::Button("Add vertex")) {
        vs.push_back(V{0, 0, 0});
        if (commit(j))
          vertex = int(vs.size()) - 1;
      }
      ImGui::SliderInt("Face", &face, 0, int(ts.size()) - 1);
      auto idx = ts[face].get<std::array<int, 3>>();
      static int corners[3] = {0, 1, 2};
      ImGui::InputInt3("Vertex indices", corners);
      if (ImGui::Button("Add face")) {
        ts.push_back({corners[0], corners[1], corners[2]});
        if (commit(j))
          face = int(ts.size()) - 1;
      }
      ImGui::SameLine();
      if (ImGui::Button("Flip winding")) {
        ts[face] = {idx[0], idx[2], idx[1]};
        commit(j);
      }
      ImGui::SameLine();
      if (ImGui::Button("Delete face")) {
        ts.erase(ts.begin() + face);
        commit(j);
      }
      ImGui::TreePop();
    }
    auto material = p["material"].get<std::string>();
    if (ImGui::BeginCombo("Material", material.c_str())) {
      for (auto &[s, c] : palette)
        if (ImGui::Selectable(s.c_str(), s == material)) {
          p["material"] = s;
          commit(j);
        }
      ImGui::EndCombo();
    }
    auto parent = p.value("parent", std::string());
    if (ImGui::BeginCombo("Parent",
                          parent.empty() ? "(root)" : parent.c_str())) {
      if (ImGui::Selectable("(root)")) {
        p.erase("parent");
        commit(j);
      }
      for (int i = 0; i < selected; i++) {
        auto n = list[i]["id"].get<std::string>();
        if (ImGui::Selectable(n.c_str(), parent == n)) {
          p["parent"] = n;
          commit(j);
        }
      }
      ImGui::EndCombo();
    }
    for (auto key : {"position", "rotation", "size"}) {
      V v = p.at(key);
      float a[] = {float(v[0]), float(v[1]), float(v[2])};
      if ((plate || tube) && !strcmp(key, "size")) {
        const char *labels[] = {!bent   ? "Width (m)"
                                : plate ? "Chord (m)"
                                        : "Diameter (m)",
                                plate ? "Height (m)" : "Bend radius (m)",
                                "Thickness (m)"};
        for (int k = 0; k < (plate ? 3 : 2); ++k) {
          if (ImGui::DragFloat(labels[k], &a[k], .001f, .001f, 100.f, "%.4f")) {
            v[k] = a[k];
            if (tube)
              v[2] = v[0];
            p[key] = v;
            commit(j);
          }
        }
        if (tube && std::fabs(v[0] - v[2]) > 1e-4)
          ImGui::TextWrapped(
              "Diameter follows the first size value. The third value differs and is unused until the diameter is edited.");
        continue;
      }
      if (ImGui::DragFloat3(key, a, strcmp(key, "rotation") ? .025f : 1.f)) {
        p[key] = V{a[0], a[1], a[2]};
        commit(j);
      }
    }
    bool coll = p.value("collision", true);
    if (ImGui::Checkbox("Collision", &coll)) {
      p["collision"] = coll;
      commit(j);
    }
    if (p.contains("collision_boxes")) {
      ImGui::Text("%zu fitted boxes", p["collision_boxes"].size());
      if (p["collision_boxes"].size() > 32)
        ImGui::TextWrapped(
            "This part has %zu boxes. One rigid body allows 32.",
            p["collision_boxes"].size());
    }
    else if (coll && (plate || tube)) {
      auto count = std::count_if(
          model.boxes.begin(), model.boxes.end(),
          [&](const J &box) { return box.at("part") == current; });
      ImGui::Text("%d automatic boxes", int(count));
      if (count > 32)
        ImGui::TextWrapped(
            "This part has %d boxes. One rigid body allows 32, so simplify the outline or replace them with fewer collision boxes.",
            int(count));
    }
    if (ImGui::TreeNode("Mesh and document source")) {
      if (reloadText) {
        auto text = doc.dump(2);
        jsonBuffer.assign(std::min<size_t>(4194305, text.size() + 65536), 0);
        memcpy(jsonBuffer.data(), text.data(),
               std::min(text.size(), jsonBuffer.size() - 1));
        reloadText = false;
      }
      ImGui::InputTextMultiline("##source", jsonBuffer.data(),
                                jsonBuffer.size(), ImVec2(-1, 210));
      if (ImGui::Button("Apply JSON")) {
        try {
          commit(J::parse(jsonBuffer.data()));
        } catch (const std::exception &e) {
          notice = e.what();
        }
      }
      ImGui::SameLine();
      if (ImGui::Button("Reset text"))
        reloadText = true;
      ImGui::TreePop();
    }
    if (!doc.value("inspection_scene", false) && ImGui::Button("Export DIGM mesh + collision")) {
      if (path.empty())
        notice = "Save the project before exporting.";
      else {
        auto dest = path.parent_path() / L"export";
        exportTo(doc, dest);
        notice = "Exported to " + displayPath(dest);
      }
    }
    ImGui::SameLine();
    if (ImGui::Button("Open reference image")) {
      auto f = choose(false, true);
      if (!f.empty())
        ref.load(f);
    }
    ref.show();
  }
};
} // namespace
