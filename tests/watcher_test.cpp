#include "desktop.cpp"
#include <iostream>
// Exercise the actual project watcher and undo stack used by the desktop.
int wmain(int argc, wchar_t** argv) {
 try {
  require(argc==3 && fs::is_directory(argv[1]),"Supply an empty test directory and tool directory");
  auto p=fs::path(argv[1])/L"watch.asset.json";require(!fs::exists(p),"Use an empty test directory");
  Studio editor;auto initial=blank();atomic(p,initial.dump());editor.open(p);
  auto update=initial;update["parts"][0]["size"]=V{5.1,1.0,0.2};atomic(p,update.dump());editor.poll=0;editor.Tick();
  require(editor.doc==update&&!editor.dirty,"External document did not reload");
  atomic(p,"{broken");editor.poll=0;editor.Tick();require(editor.doc==update,"Invalid draft lost the previous model");
  auto local=update;local["id"]="local_edit";editor.set(local,true);
  atomic(p,initial.dump());editor.poll=0;editor.Tick();require(editor.doc==local,"External edit overwrote unsaved work");
  bool conflict=false;try{editor.save(p);}catch(const std::exception&){conflict=true;}require(conflict,"Save ignored an external modification");
  editor.history(true);require(editor.doc==update,"Undo failed");editor.history(false);require(editor.doc==local,"Redo failed");
  editor.save(p.parent_path()/L"recovered.json");require(!editor.dirty,"Save As failed");
  Studio stream;stream.followPoses=true;stream.open(p);
  auto depth=stream.undo.size();
  atomic(p,update.dump());stream.poll=0;stream.Tick();
  require(stream.doc==update && stream.undo.size()==depth,"Pose playback accumulated undo history");
  std::cout<<"PASS: live reload, invalid update, local conflict, undo, redo, Save As\n";
  machinery::Editor rig;
  rig.work.init();rig.work.bin=argv[2];
  auto geometry=blank();geometry["parts"][0]["rotation"]=V{10,40,15};auto child=geometry["parts"][0];
  child["parent"]=child.at("id");child["id"]="tip";child["position"]=V{1,.5,.2};geometry["parts"].push_back(child);
  rig.importGeometry(geometry);
  auto offset=sub(rig.preview.model.poses[1].p,compile(geometry).poses[1].p);
  require(dot(offset,offset)<1e-12,
          "Geometry import shifted a nested part");
  rig.create();rig.instanceAction(false);
  require(rig.instanceId=="lift_ram" && rig.havePreview,"Cylinder insert and preview failed");
  auto start=rig.preview.doc;
  rig.controls.at("extend")=1;rig.refreshPose(false,rig.controls);
  require(start!=rig.preview.doc,"Cylinder pose did not update in the viewport");
  rig.parameterValues["stroke"]=.05;rig.instanceAction(false);
  require(!rig.notice.empty(),"Invalid extended pose did not report travel shortage");
  rig.job(false);
  require(rig.pending.get().code!=0,"Sweep accepted an undersized cylinder");
  rig.travel(true);
  rig.job(false);
  require(rig.pending.get().code==0,"Undo did not restore the valid travel envelope");
  rig.makePreset();
  require(rig.info.at("templates").contains("shop-cylinder@1"),"Project preset failed");
  auto presetFile=p.parent_path()/L"shop-cylinder.preset.json";
  rig.exportPreset("shop-cylinder@1",presetFile);
  machinery::Editor secondRig;secondRig.work.init();secondRig.work.bin=argv[2];secondRig.create();
  secondRig.importPreset(presetFile);
  require(secondRig.templateId=="shop-cylinder@1","Imported template was not selected for insertion");
  secondRig.instanceAction(false);
  require(secondRig.info.at("instance_details").at("lift_ram").at("template")=="shop-cylinder@1","Cross-project insertion failed");
  machinery::Editor cab;cab.work.init();cab.work.bin=argv[2];cab.loadCatalog();
  cab.browser.family="Glazing";strcpy_s(cab.browser.query,"curve windshield");
  auto found=cab.browser.matches(cab.browser.shipped);
  require(std::find(found.begin(),found.end(),"curved-windshield@1")!=found.end(),"Filtered catalog search missed curved windshield");
  for(auto& entry:cab.browser.shipped.items()){
    auto example=cab.browser.example(cab.work.bin,entry.value());
    require(!example.empty(),"Missing shipped example: "+entry.key());
    auto model=J::parse(read(example));bool editable=false;
    for(const auto& part:model.at("instances"))if(part.value("template",std::string())==entry.key())editable=true;
    require(editable,"Example does not contain editable "+entry.key());
  }
  cab.openExample(cab.browser.example(cab.work.bin,cab.browser.shipped.at("curved-windshield@1")));
  require(cab.path.empty()&&cab.havePreview,"Example must open as an unsaved editable copy");
  cab.create();cab.usePart("curved-windshield@1");
  require(cab.mounts.at("opening")=="","Unrelated socket selected for windshield");
  cab.beginMount("opening");cab.newSocketBody="frame";cab.addMountedSocket();
  cab.parameterValues["frame"]=false;cab.instanceAction(false);
  strcpy_s(cab.presetName,"crew-cab-glass@1");cab.makePreset();
  auto glassFile=p.parent_path()/L"crew-cab-glass.preset.json";cab.exportPreset("crew-cab-glass@1",glassFile);
  secondRig.importPreset(glassFile);
  require(secondRig.templateId=="crew-cab-glass@1" && secondRig.parameterValues.at("frame")==false,"Glazing preset did not round trip");
  secondRig.beginMount("opening");secondRig.newSocketBody="frame";secondRig.addMountedSocket();
  strcpy_s(secondRig.newId,"glass");secondRig.instanceAction(false);
  require(secondRig.info["instance_details"]["glass"]["template"]=="crew-cab-glass@1","Reused glazing did not resolve");
  std::cout<<"PASS: catalog search, all shipped example paths, editable example, new mount, glazing preset share and reuse\n";
  rig.instanceAction(true);require(J::parse(rig.source)["instances"][0].contains("local"),"Template detach failed");
  auto localFile=p.parent_path()/L"saved.assembly.json";
  rig.save(localFile);rig.open(localFile);
  require(!rig.dirty() && rig.info.at("instance_details").at("lift_ram").at("template")=="(local)","Detached instance did not round trip");
  auto valid=rig.source;auto bad=J::parse(valid);bad["sockets"][0]["body"]="missing_body";
  bool rejected=false;try{rig.apply(bad.dump(),true);}catch(const std::exception&){rejected=true;}
  require(rejected && rig.source==valid && rig.havePreview,"Structural error lost the previous assembly");
  auto anchorDoc=rig.work.bin/"mechanical/examples/rigging-native-chain-anchor.assembly.json";
  rig.open(anchorDoc);
  require(rig.mountedChains.size()==2,"Workbench must distinguish native chain anchors from ordinary sockets");
  const auto fixed=rig.mountedChains.at("lug_eye"),swing=rig.mountedChains.at("tie_crown");
  require(fixed.id=="fixed_eye" && fixed.side=="front" && swing.id=="swing_eye" && swing.side=="rear","Wrong socket labels on native chain anchors");
  rig.controls.at("fold")=1;rig.refreshPose(false,rig.controls);
  const auto shifted=sub(rig.mountedChains.at("tie_crown").world,swing.world);
  require(dot(shifted,shifted)>.03 && rig.mountedChains.at("lug_eye").world==fixed.world,
          "Workbench marker must follow folded D-ring while fixed padeye stays stationary");
  std::cout<<"PASS: native chain markers follow their mounted sockets through full D-ring travel\n";
  auto target=p.parent_path()/L"native";
  machinery::Workspace::checked(rig.work.run(L"native/export.py",{localFile.wstring(),target.wstring(),L"--asset-tool",(rig.work.bin/L"AssetTool.exe").wstring()}));
  require(fs::file_size(target/L"machine.mesh")>0 && fs::exists(target/L"bindings.json"),"Missing exported assembly");
  std::cout<<"PASS: desktop template insert, pose, edit, failed sweep, undo, detach, reload, invalid socket and native export\n";
  return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}
}
