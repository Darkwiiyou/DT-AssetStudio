#include "geometry_editor.hpp"
#include "imgui_impl_win32.h"
#include <GL/gl.h>
#include <shellapi.h>
#include "mechanical_editor.hpp"
static Studio geometryEditor;
static machinery::Editor mechanicalEditor;
static bool editingMechanics=false;
extern IMGUI_IMPL_API LRESULT ImGui_ImplWin32_WndProcHandler(HWND, UINT, WPARAM,
                                                             LPARAM);
static LRESULT CALLBACK events(HWND h, UINT m, WPARAM w, LPARAM l) {
  if (ImGui_ImplWin32_WndProcHandler(h, m, w, l))
    return 1;
  if (m == WM_CLOSE) {
    if (discard(geometryEditor.dirty || mechanicalEditor.dirty()))
      PostQuitMessage(0);
    return 0;
  }
  return DefWindowProcW(h, m, w, l);
}
static void render_frame(ImDrawData *data) {
  int width = int(data->DisplaySize.x), height = int(data->DisplaySize.y);
  glViewport(0, 0, width, height);
  glClearColor(.13f, .15f, .15f, 1);
  glClear(GL_COLOR_BUFFER_BIT);
  glMatrixMode(GL_PROJECTION);
  glLoadIdentity();
  glOrtho(0, width, height, 0, -1, 1);
  glMatrixMode(GL_MODELVIEW);
  glLoadIdentity();
  glEnable(GL_BLEND);
  glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
  glEnable(GL_SCISSOR_TEST);
  glEnable(GL_TEXTURE_2D);
  if (data->Textures)
    for (auto *t : *data->Textures) {
      if (t->Status == ImTextureStatus_WantCreate ||
          t->Status == ImTextureStatus_WantUpdates) {
        GLuint tex = (GLuint)t->GetTexID();
        if (t->Status == ImTextureStatus_WantCreate)
          glGenTextures(1, &tex);
        glBindTexture(GL_TEXTURE_2D, tex);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        GLenum fmt = t->BytesPerPixel == 4 ? GL_RGBA : GL_ALPHA;
        glTexImage2D(GL_TEXTURE_2D, 0, fmt, t->Width, t->Height, 0, fmt,
                     GL_UNSIGNED_BYTE, t->Pixels);
        t->SetTexID(tex);
        t->SetStatus(ImTextureStatus_OK);
      } else if (t->Status == ImTextureStatus_WantDestroy) {
        GLuint tex = (GLuint)t->GetTexID();
        glDeleteTextures(1, &tex);
        t->SetTexID(ImTextureID_Invalid);
        t->SetStatus(ImTextureStatus_Destroyed);
      }
    }
  glEnableClientState(GL_VERTEX_ARRAY);
  glEnableClientState(GL_COLOR_ARRAY);
  glEnableClientState(GL_TEXTURE_COORD_ARRAY);
  for (auto *list : data->CmdLists)
    for (const auto &c : list->CmdBuffer) {
      if (c.UserCallback)
        continue;
      auto base = list->VtxBuffer.Data + c.VtxOffset;
      glVertexPointer(2, GL_FLOAT, sizeof(ImDrawVert), &base->pos);
      glTexCoordPointer(2, GL_FLOAT, sizeof(ImDrawVert), &base->uv);
      glColorPointer(4, GL_UNSIGNED_BYTE, sizeof(ImDrawVert), &base->col);
      auto clip = c.ClipRect;
      glScissor(int(clip.x), int(height - clip.w),
                std::max(0, int(clip.z - clip.x)),
                std::max(0, int(clip.w - clip.y)));
      glBindTexture(GL_TEXTURE_2D, (GLuint)c.GetTexID());
      glDrawElements(GL_TRIANGLES, c.ElemCount,
                     sizeof(ImDrawIdx) == 2 ? GL_UNSIGNED_SHORT
                                            : GL_UNSIGNED_INT,
                     list->IdxBuffer.Data + c.IdxOffset);
    }
  glDisable(GL_SCISSOR_TEST);
}
static void capture(const fs::path &p, int w, int h) {
  std::vector<unsigned char> rgb(size_t(w) * h * 4);
  glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, rgb.data());
  for (size_t i = 0; i < rgb.size(); i += 4)
    std::swap(rgb[i], rgb[i + 2]);
  BITMAPFILEHEADER file{};
  BITMAPINFOHEADER info{};
  file.bfType = 0x4d42;
  file.bfOffBits = sizeof(file) + sizeof(info);
  file.bfSize = file.bfOffBits + DWORD(rgb.size());
  info.biSize = sizeof(info);
  info.biWidth = w;
  info.biHeight = h;
  info.biPlanes = 1;
  info.biBitCount = 32;
  std::ofstream out(p, std::ios::binary);
  out.write((char *)&file, sizeof(file));
  out.write((char *)&info, sizeof(info));
  out.write((char *)rgb.data(), rgb.size());
}
int WINAPI wWinMain(HINSTANCE inst, HINSTANCE, LPWSTR, int) {
  int argc;
  auto argv = CommandLineToArgvW(GetCommandLineW(), &argc);
  bool smoke = argc >= 2 && (wcscmp(argv[1], L"--smoke") == 0 || wcscmp(argv[1], L"--render") == 0);
  bool follow = argc >= 2 && wcscmp(argv[1], L"--watch-pose") == 0;
  if (follow && argc != 3) return 2;
  bool assemblySmoke=argc>=2 && wcscmp(argv[1],L"--assembly-smoke")==0;
  if(assemblySmoke && argc!=4)return 2;
  bool catalogSmoke=argc>=2 && wcscmp(argv[1],L"--catalog-smoke")==0;
  if(catalogSmoke && argc!=3)return 2;
  bool assemblyFlag=argc>=2 && wcscmp(argv[1],L"--assembly")==0;
  if(assemblyFlag && argc>3)return 2;
  bool assemblyFile=argc==2 && std::wstring(argv[1]).ends_with(L".assembly.json");
  editingMechanics=assemblySmoke || assemblyFlag || assemblyFile || catalogSmoke;
  smoke|=assemblySmoke || catalogSmoke;
  if (argc >= 2 && wcscmp(argv[1],L"--render")==0 && argc!=4 && argc!=5) return 2;
  try {
    WNDCLASSW wc{};
    wc.style = CS_OWNDC;
    wc.lpfnWndProc = events;
    wc.hInstance = inst;
    wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
    wc.lpszClassName = L"DirtyToolsAssetStudio";
    RegisterClassW(&wc);
    HWND hwnd = CreateWindowW(wc.lpszClassName, L"Dirt Town Asset Studio",
                              WS_OVERLAPPEDWINDOW, CW_USEDEFAULT, CW_USEDEFAULT,
                              (argc==5?1520:1080), (argc==5?980:800), nullptr, nullptr, inst, nullptr);
    require(hwnd, "Window creation failed");
    HDC dc = GetDC(hwnd);
    PIXELFORMATDESCRIPTOR pf{};
    pf.nSize = sizeof(pf);
    pf.nVersion = 1;
    pf.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER;
    pf.iPixelType = PFD_TYPE_RGBA;
    pf.cColorBits = 32;
    int pix = ChoosePixelFormat(dc, &pf);
    require(pix && SetPixelFormat(dc, pix, &pf), "OpenGL pixel format failed");
    auto rc = wglCreateContext(dc);
    require(rc && wglMakeCurrent(dc, rc), "OpenGL initialization failed");
    ImGui::CreateContext();
    auto &io = ImGui::GetIO();
    io.IniFilename = nullptr;
    io.BackendFlags |= ImGuiBackendFlags_RendererHasTextures |
                       ImGuiBackendFlags_RendererHasVtxOffset;
    ImGui_ImplWin32_InitForOpenGL(hwnd);
    ImGui::StyleColorsDark();
    auto &style = ImGui::GetStyle();
    style.FrameRounding = 3;
    style.WindowPadding = {14, 12};
    style.Colors[ImGuiCol_Button] = {.24f, .29f, .27f, 1};
    style.Colors[ImGuiCol_Header] = {.39f, .32f, .12f, 1};
    style.Colors[ImGuiCol_CheckMark] = {.92f, .71f, .24f, 1};
    int projectArg = (smoke || follow) ? 2 : 1;
    if(editingMechanics){
      int fileIndex=assemblyFile?1:2;
      if(catalogSmoke){mechanicalEditor.loadCatalog();mechanicalEditor.triedCatalog=true;}
      else if(argc>fileIndex)mechanicalEditor.open(argv[fileIndex]);
    }else if (argc > projectArg)
      geometryEditor.open(argv[projectArg]);
    if(follow){
      geometryEditor.followPoses=true;
      geometryEditor.fitNextViewport=true;
      geometryEditor.yaw=2.53f;
    }
    const std::wstring captureView = smoke && argc == 5 ? argv[4] : L"";
    if(captureView == L"catalog" || captureView == L"catalog-rear" || captureView == L"collision" ||
       captureView == L"catalog-overhead" || captureView == L"front" ||
       captureView == L"rear" || captureView == L"side" || captureView == L"plan"){
      geometryEditor.inspectionWidth=true;
      geometryEditor.frameForCatalog=true;
      if(captureView == L"collision") geometryEditor.boxes=true;
      if(captureView == L"catalog-rear") geometryEditor.yaw = 2.53f;
      if(captureView == L"catalog-overhead") geometryEditor.pitch = .95f;
      if(captureView == L"front" || captureView == L"rear" || captureView == L"side" || captureView == L"plan"){
        geometryEditor.yaw = captureView==L"side" ? 1.5707963f : captureView==L"rear" ? 3.14159265f : 0.f;
        geometryEditor.pitch = captureView==L"plan" ? 1.5707963f : 0.f;
      }
    }else if(smoke && argc==5){
      const std::wstring poses[]={L"lift",L"dump",L"ripper",L"tracks"};
      auto it=std::find(std::begin(poses),std::end(poses),argv[4]);
      require(it!=std::end(poses),"Unknown render view");
      require(geometryEditor.isTrax,"Trax inspection poses require \"drive\": \"trax\"");
      geometryEditor.inspect(int(it-std::begin(poses))+1);
    }
    if (!smoke)
      ShowWindow(hwnd, SW_SHOW);
    bool run = true;
    int frames = 0;
    while (run) {
      MSG msg;
      while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
        if (msg.message == WM_QUIT)
          run = false;
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
      }
      if (!run)
        break;
      ImGui_ImplWin32_NewFrame();
      ImGui::NewFrame();
      auto size = io.DisplaySize;
      ImGui::SetNextWindowPos({0, 0});
      ImGui::SetNextWindowSize(size);
      ImGui::Begin("Asset Studio", nullptr,
                   ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove);
      if(!smoke && !follow){
        if(ImGui::Button(editingMechanics?"Return to geometry editor":"Mechanical assemblies"))
          editingMechanics=!editingMechanics;
        ImGui::Separator();
      }
      if(editingMechanics){
        mechanicalEditor.draw(geometryEditor.doc);
      }else{
        geometryEditor.Tick();
        geometryEditor.Draw();
      }
      ImGui::End();
      ImGui::Render();
      render_frame(ImGui::GetDrawData());
      if (smoke && ++frames == 3) {
        if (catalogSmoke || argc >= 4)
          capture(argv[catalogSmoke?2:3], int(size.x), int(size.y));
        run = false;
      }
      SwapBuffers(dc);
      Sleep(12);
    }
    ImGui_ImplWin32_Shutdown();
    ImGui::DestroyContext();
    wglMakeCurrent(nullptr, nullptr);
    wglDeleteContext(rc);
    ReleaseDC(hwnd, dc);
    DestroyWindow(hwnd);
    LocalFree(argv);
    return 0;
  } catch (const std::exception &e) {
    if (!smoke)
      MessageBoxA(nullptr, e.what(), "Asset Studio", MB_OK);
    return 1;
  }
}
