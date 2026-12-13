"""Resolve versioned mechanical assemblies to AssetStudio geometry and native rig metadata."""
import argparse
import copy
import importlib
import itertools
import json
import os
import re
import sys
import tempfile
from pathlib import Path
try:
    from . import components
    from .frames import *
except ImportError:
    import components
    from frames import *

def load_catalog(folder):
    """Only shipped Python modules supply code; project presets stay plain data."""
    generators=dict(components.GENERATORS)
    errors={}
    for family in ("tracks","plows","articulation","glazing","rigging","access"):
        if not (folder/(family+".py")).is_file():
            continue
        try:
            module=importlib.import_module("."+family,__package__) if __package__ else importlib.import_module(family)
            overlap=generators.keys() & module.GENERATORS.keys()
            if overlap:raise ValueError(f"duplicate geometry kernels {sorted(overlap)}")
            generators.update(module.GENERATORS)
        except (ImportError,SyntaxError,ValueError,AttributeError) as exc:
            errors[family+".py"]=str(exc)
    catalog=json.loads((folder/"catalog.json").read_text(encoding="utf-8-sig"))
    for path in sorted((folder/"catalogs").glob("*.json")):
        if path.stem+".py" in errors:
            continue
        try:
            pack=json.loads(path.read_text(encoding="utf-8-sig"))
            for key,spec in pack.items():
                if key in catalog:raise ValueError(f"duplicate catalog entry {key}")
                if spec.get("kind") not in generators:raise ValueError(f"missing geometry kernel for {key}")
            catalog.update(pack)
        except (ValueError,AttributeError,OSError) as exc:
            errors[path.name]=str(exc)
    return catalog,generators,errors


CATALOG,GENERATORS,PACK_ERRORS=load_catalog(Path(__file__).resolve().parent)
FORMAT="dirtytools.assembly/1"


def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r"[a-z0-9_]{1,31}",value):
        raise ValueError(f"invalid AssetStudio ID {value!r} (1-31 lowercase letters, digits or underscores)")
    return value


def indexed(items):
    table={}
    for item in items:
        key=identifier(item["id"])
        if key in table:raise ValueError(f"duplicate ID {key}")
        table[key]=item
    return table


def validate_value(name,value,rule):
    kind=rule.get("type","number")
    if kind in ("integer","number"):
        scalar(value)
        if kind=="integer" and type(value) is not int:
            raise ValueError(f"{name} must be an integer")
        if "minimum" in rule and value<rule["minimum"] or "maximum" in rule and value>rule["maximum"]:
            raise ValueError(f"{name} outside allowed range")
        if "exclusiveMinimum" in rule and value<=rule["exclusiveMinimum"]:
            raise ValueError(f"{name} must exceed {rule['exclusiveMinimum']}")
        if "exclusiveMaximum" in rule and value>=rule["exclusiveMaximum"]:
            raise ValueError(f"{name} must be below {rule['exclusiveMaximum']}")
    elif kind=="string":
        if not isinstance(value,str):raise ValueError(f"{name} must be text")
    elif kind=="boolean":
        if type(value) is not bool:raise ValueError(f"{name} must be true or false")
    else:raise ValueError(f"unsupported parameter type {kind!r}")
    if "enum" in rule and value not in rule["enum"]:raise ValueError(f"{name} must be one of {rule['enum']}")


def validate_values(values,rules):
    if not isinstance(rules,dict) or rules.keys()-values.keys():
        raise ValueError("parameter metadata references missing defaults")
    for key,value in values.items():
        validate_value(key,value,rules.get(key,{"type":"number","exclusiveMinimum":0}))


def validate_preset(key,spec):
    if not isinstance(key,str) or not re.fullmatch(r"[a-z][a-z0-9_-]*@[1-9][0-9]*",key):
        raise ValueError(f"invalid versioned preset name: {key!r}")
    if not isinstance(spec,dict) or not isinstance(spec.get("kind"),str):
        raise ValueError(f"{key}: expected a mechanism definition")
    kind=spec["kind"]
    if kind not in GENERATORS or type(spec.get("revision")) is not int or spec["revision"]!=1:
        raise ValueError(f"{key}: unsupported geometry kernel revision")
    original=CATALOG[kind+"@1"]
    if spec.get("mounts")!=original["mounts"]:
        raise ValueError(f"{key}: {kind} requires socket roles {original['mounts']}")
    defaults=spec.get("defaults")
    if not isinstance(defaults,dict) or defaults.keys()!=original["defaults"].keys():
        raise ValueError(f"{key}: preset parameters differ from the declared geometry revision")
    validate_values(defaults,original.get("parameters",{}))


def export_preset(doc,key):
    available=catalog_for(doc)
    if key not in available:
        raise ValueError(f"unknown preset {key!r}")
    spec=available[key]
    validate_preset(key,spec)
    return dict(format="dirtytools.part-preset/1",key=key,definition=copy.deepcopy(spec))


def same_revision(existing,incoming):
    def signature(spec):
        # Labels, units and example paths may gain documentation after a part has shipped.
        shape=(spec["kind"],spec["revision"],spec["mounts"],spec["defaults"],spec.get("part_overrides",{}))
        domains={}
        for key in spec["defaults"]:
            domain=spec.get("parameters",{}).get(key,{"type":"number","exclusiveMinimum":0})
            domains[key]={k:domain[k] for k in ("type","minimum","maximum","exclusiveMinimum","exclusiveMaximum","enum") if k in domain}
        return shape,domains,set(spec.get("controls",{}))
    return signature(existing)==signature(incoming)


def import_preset(doc,bundle):
    if not isinstance(bundle,dict) or bundle.get("format")!="dirtytools.part-preset/1":
        raise ValueError("expected dirtytools.part-preset/1")
    key,spec=bundle["key"],bundle["definition"]
    validate_preset(key,spec)
    available=catalog_for(doc)
    if key in available:
        if not same_revision(available[key],spec):
            raise ValueError(f"{key}: conflicting definition for this revision; give the changed preset a new revision")
        return doc
    doc.setdefault("templates",{})[key]=copy.deepcopy(spec)
    return doc


def catalog_for(doc):
    templates=dict(CATALOG)
    for key,spec in doc.get("templates",{}).items():
        if key in templates or not re.fullmatch(r"[a-z][a-z0-9_-]*@[1-9][0-9]*",key):
            raise ValueError(f"invalid or conflicting project template {key!r}")
        validate_preset(key,spec)
        templates[key]=spec
    return templates


def definition(instance,catalog=None):
    if ("local" in instance)==("template" in instance):
        raise ValueError("instance requires one versioned template or one local definition")
    if "template" in instance:
        key=instance["template"]
        available=CATALOG if catalog is None else catalog
        if key not in available:
            extra=f"; unavailable packs: {PACK_ERRORS}" if PACK_ERRORS else ""
            raise ValueError(f"unavailable template revision {key!r}{extra}")
        return available[key]
    local=instance["local"]
    if local["kind"] not in GENERATORS or type(local["revision"]) is not int or local["revision"]!=1:
        raise ValueError("unsupported local mechanism kernel")
    return local


def parameters(instance,catalog=None):
    spec=definition(instance,catalog)
    values=spec["defaults"].copy();override=instance.get("overrides",{})
    unknown=override.keys()-values.keys()
    if unknown:raise ValueError(f"unknown template parameter(s) {sorted(unknown)}")
    values.update(override)
    # Detached parts carry their parameter domains with them.
    validate_values(values,spec.get("parameters",{}))
    canonical=CATALOG.get(spec["kind"]+"@1")
    if canonical is not None and spec is not canonical:
        validate_values(values,canonical.get("parameters",{}))
    return values


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path,value):
    target=Path(path)
    data=json.dumps(value,indent=2,allow_nan=False)+"\n"
    # No partially written project while a desktop instance is watching.
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=target.parent,delete=False) as out:
        name=out.name
        out.write(data)
    try:os.replace(name,target)
    finally:Path(name).unlink(missing_ok=True)


def control_names(doc):
    names={identifier(b["motion"]["control"]) for b in doc["bodies"] if "motion" in b}
    for instance in doc.get("instances",[]):
        names.update(identifier(name) for name in instance.get("controls",{}).values())
    return sorted(names)


def search_catalog(catalog,query="",family=""):
    def matches(key,spec):
        label=spec.get("family","General")
        if family and label.casefold()!=family.casefold():return False
        fields=[key,label,spec.get("title",""),spec.get("description",""),*spec["mounts"],*spec["defaults"]]
        fields.extend(spec.get("mount_roles",{}).values())
        haystack=" ".join(fields).casefold()
        return all(word in haystack for word in query.casefold().split())
    return {"templates":{k:v for k,v in catalog.items() if matches(k,v)},
            "families":sorted({v.get("family","General") for v in catalog.values()}),
            "pack_errors":dict(PACK_ERRORS)}


def inspect(doc):
    instances=indexed(doc.get("instances",[]))
    catalog=catalog_for(doc)
    posed=resolve(doc)
    return {"bodies":list(indexed(doc["bodies"])),"sockets":[s["id"] for s in posed["sockets"]],"controls":control_names(doc),
            "chain_anchors":posed["chain_anchors"],
            "instances":list(instances),"instance_details":{k:{"template":v.get("template","(local)"),
            "kind":definition(v,catalog)["kind"],"local":"local" in v,"controls":v.get("controls",{}),
            "overrides":v.get("overrides",{}),"mounts":v["mounts"],"parameters":parameters(v,catalog)}
            for k,v in instances.items()},**search_catalog(catalog)}


def body_frames(bodies, controls):
    poses={};pending=set()
    def visit(key):
        if key in poses:return poses[key]
        if key in pending:raise ValueError(f"body parent cycle at {key}")
        if key not in bodies:raise ValueError(f"missing parent body {key}")
        b=bodies[key];pending.add(key)
        rest=local_frame(b)
        if "motion" in b:
            motion=b["motion"];axis=unit(vec(motion["axis"]))
            lo,hi=scalar(motion["min"]),scalar(motion["max"])
            value=lo+(hi-lo)*controls.get(motion["control"],0.)
            kind=motion["kind"]
            if kind=="slide":move=(scale(axis,value),IDENTITY)
            elif kind=="hinge":move=(ZERO,axis_angle(axis,value))
            else:raise ValueError(f"unknown joint kind {kind}")
            rest=compose(rest,move)
        if "parent" in b:rest=compose(visit(b["parent"]),rest)
        poses[key]=rest;pending.remove(key)
        return rest
    for k in bodies:visit(k)
    return poses


class Instance:
    def __init__(self,item,source,frames,out,spec,body_poses,controls):
        self.id=item["id"];self.item=item;self.out=out
        self.styles={key:style.copy() for key,style in spec.get("part_overrides",{}).items()}
        for key,style in item.get("part_overrides",{}).items():
            self.styles.setdefault(key,{}).update(style)
        self.source=source
        self.body_poses=body_poses
        self.controls=controls
        self.drives=item.get("controls",{})
        self.roles=spec.get("controls",{})
        unknown=self.drives.keys()-set(self.roles)
        if unknown:raise ValueError(f"unknown control roles {sorted(unknown)}")
        mounts=item["mounts"]
        if set(mounts)!=set(spec["mounts"]):raise ValueError(f"{self.id} needs sockets {spec['mounts']}")
        self.refs={local:source[key] for local,key in mounts.items()}
        self.frames=frames
    def name(self,key):return identifier(self.id+"_"+key)
    def sockets(self,*keys):return tuple(self.refs[k] for k in keys)
    def frame(self,socket):return self.frames[socket["id"]]
    def control(self,role,fallback=0.):
        if role not in self.roles:raise ValueError(f"undeclared generator control {role}")
        return self.controls.get(self.drives.get(role),fallback)

    def port(self,key,socket,local_position,axis=X,rotation=ZERO):
        """Publish a mounting socket measured in another socket's rigid frame."""
        name=self.name(key)
        if name in self.source:raise ValueError(f"duplicate socket {name}")
        local=local_frame(dict(position=local_position,rotation=rotation))
        world=compose(self.frame(socket),local)
        body_id=socket["body"]
        body_origin,body_basis=self.body_poses[body_id]
        inverse=tuple(zip(*body_basis))
        local_axis=unit(vec(axis))
        local_basis=mm(inverse,world[1])
        result=dict(id=name,body=body_id,instance=self.id,position=list(mv(inverse,sub(world[0],body_origin))),
                    rotation=angles(local_basis),axis=list(local_axis),body_axis=list(mv(local_basis,local_axis)),
                    world=list(world[0]),world_rotation=angles(world[1]),world_axis=list(mv(world[1],local_axis)))
        self.source[name]=result
        self.frames[name]=world
        return result

    def error(self,message):self.out["diagnostics"].append(dict(severity="error",instance=self.id,message=message))
    def part(self,key,socket,shape,size,pos,basis,material="industrial_yellow",collision=False,**extra):
        part=dict(id=self.name(key),shape=shape,size=list(size),position=list(pos),rotation=angles(basis),
                  material=material,collision=collision,body=socket["body"],**extra)
        style=self.styles.get(key,{})
        if style.keys()-{"material","collision"}:raise ValueError("part overrides support material and collision")
        part.update(style);self.out["asset"]["parts"].append(part)
        self.out["bindings"].append(dict(part=part["id"],body=socket["body"]))
    def joint(self,kind,**values):self.out["joints"].append(dict(id=self.id,kind=kind,**values))


def resolve(doc,controls=None):
    if doc.get("format")!=FORMAT:raise ValueError("expected "+FORMAT)
    controls=controls or {};names=control_names(doc)
    for key,val in controls.items():
        if key not in names or not 0<=scalar(val)<=1:raise ValueError(f"unknown control or value outside 0..1: {key}={val}")
    aid=identifier(doc["id"])
    out=dict(format="dirtytools.resolved/1",asset=dict(format="dirtytools.asset/1",id=aid,name=doc.get("name",aid),parts=[]),
             bodies=[],sockets=[],joints=[],bindings=[],metrics={},diagnostics=[],chain_anchors=[])
    bodies=indexed(doc["bodies"]);frames=body_frames(bodies,controls)
    for key,body in bodies.items():
        frame=frames[key]
        out["bodies"].append(dict(body,world=list(frame[0]),world_rotation=angles(frame[1])))
        if "motion" in body:
            motion=body["motion"]
            value=motion["min"]+(motion["max"]-motion["min"])*controls.get(motion["control"],0.)
            out["joints"].append(dict(id=key,parent=body.get("parent"),child=key,**motion,value=value))
            out["bodies"][-1]["motion"]=dict(motion,value=value)
    sockets={};socket_frames={}
    for key,source in indexed(doc["sockets"]).items():
        f=compose(frames[source["body"]],local_frame(source));socket_frames[key]=f
        axis=unit(vec(source.get("axis",X)))
        sockets[key]=dict(source,position=list(vec(source.get("position",ZERO))),axis=list(axis),
                          body_axis=list(mv(local_frame(source)[1],axis)),world=list(f[0]),
                          world_rotation=angles(f[1]),world_axis=list(mv(f[1],axis)))
    # Templates may publish additional sockets while resolving.
    for part in doc.get("parts",[]):
        shape=part.copy();body=shape["body"]
        if "parent" in shape:raise ValueError("mechanical source parts must use body ownership")
        pos,rot=compose(frames[body],local_frame(part))
        shape.update(position=list(pos),rotation=angles(rot))
        out["asset"]["parts"].append(shape);out["bindings"].append(dict(part=part["id"],body=body))
    catalog=catalog_for(doc)
    pending=indexed(doc.get("instances",[]))
    while pending:
        runnable=[key for key,item in pending.items() if all(port in sockets for port in item["mounts"].values())]
        if not runnable:
            missing={key:sorted(set(item["mounts"].values())-sockets.keys()) for key,item in pending.items()}
            raise ValueError(f"missing socket or cyclic port dependency: {missing}")
        for key in runnable:
            item=pending.pop(key)
            try:
                spec=definition(item,catalog)
                ctx=Instance(item,sockets,socket_frames,out,spec,frames,controls)
                start=len(out["asset"]["parts"])
                out["metrics"][key]=GENERATORS[spec["kind"]](ctx,parameters(item,catalog))
                emitted={p["id"][len(key)+1:] for p in out["asset"]["parts"][start:]}
                unknown=ctx.styles.keys()-emitted
                if unknown:raise ValueError(f"missing generated part(s): {sorted(unknown)}")
            except (ValueError,KeyError,TypeError) as exc:
                raise ValueError(f"{key}: {exc}") from exc
    out["sockets"]=list(sockets.values())
    # Dirt Town addresses recovery eyes by their declaration order. Socket
    # dependencies may resolve in another order when a fitting is replaced.
    if out["chain_anchors"]:
        order={instance["id"]:i for i,instance in enumerate(doc["instances"])}
        out["chain_anchors"].sort(key=lambda anchor:order[anchor["id"]])
        eyes=[anchor["socket"] for anchor in out["chain_anchors"]]
        if len(eyes)!=len(set(eyes)):raise ValueError("two native chain anchors target the same socket")
    parts=indexed(out["asset"]["parts"]);indexed(out["joints"])
    for check in doc.get("clearances",[]):
        a,b=check["parts"];margin=scalar(check.get("margin",0))
        if margin<0:raise ValueError("clearance margin must be nonnegative")
        gap=projection_gap(parts[a],parts[b])
        if gap < margin-1e-8:
            out["diagnostics"].append(dict(severity="error",instance=check.get("id",a),message=f"{a} / {b}: box separation {gap:.4f} m, required {margin:.4f} m"))
    for p in parts.values():
        if any(s<.001 or s>100 for s in vec(p["size"])):raise ValueError(f"{p['id']}: dimensions exceed AssetStudio part range")
    return out


def sweep(doc,steps=11):
    if not 2<=steps<=1001:raise ValueError("steps must be 2..1001")
    names=control_names(doc);tested=steps**len(names)
    if tested>20000:raise ValueError(f"{tested} Cartesian poses; reduce --steps or isolate the subassembly")
    failures=[];bad=0
    for combo in itertools.product(range(steps),repeat=len(names)):
        values={k:i/(steps-1) for k,i in zip(names,combo)}
        result=resolve(doc,values)
        if result["diagnostics"]:
            bad+=1
            if len(failures)<25:failures.append(dict(controls=values,diagnostics=result["diagnostics"]))
    return dict(poses=tested,failed_poses=bad,first_failures=failures)


def detach(doc,key):
    item=indexed(doc["instances"])[key]
    if "local" in item:raise ValueError(f"{key} is already independent")
    item["local"]=copy.deepcopy(definition(item,catalog_for(doc)));del item["template"]
    return doc


def starter(name="assembly"):
    asset_id=re.sub(r"[^a-z0-9_]+","_",name.lower()).strip("_")[:31] or "assembly"
    return dict(format=FORMAT,id=identifier(asset_id),name=name,
        bodies=[dict(id="frame"),dict(id="slide",parent="frame",position=[0,0,1],motion=dict(kind="slide",axis=Z,control="extend",min=0,max=.4))],
        sockets=[dict(id="base_pin",body="frame",position=[0,.18,0]),dict(id="rod_pin",body="slide",position=[0,.18,0])],
        parts=[dict(id=body+"_plate",body=body,shape="box",size=[.5,.08,.25],material="graphite",collision=True) for body in ["frame","slide"]],instances=[])


def assignments(pairs,numeric=False):
    result={}
    for entry in pairs or []:
        key,sep,value=entry.partition("=")
        if not sep or not key or key in result:raise ValueError(f"expected unique KEY=VALUE, got {entry}")
        result[key]=json.loads(value) if numeric else value
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="cmd",required=True)
    new=subs.add_parser("new");new.add_argument("output");new.add_argument("--name",default="assembly")
    catalog=subs.add_parser("catalog")
    catalog.add_argument("--search",default="")
    catalog.add_argument("--family",default="")
    for name in ["inspect","insert","set","detach","preset","export-preset","import-preset","resolve","sweep"]:
        subp=subs.add_parser(name);subp.add_argument("input")
        if name in ["insert","set","detach","preset"]:subp.add_argument("instance")
        if name in ["insert","preset"]:subp.add_argument("template")
        if name in ["insert","set"]:
            subp.add_argument("--mount",action="append")
            subp.add_argument("--set",action="append")
            subp.add_argument("--drive",action="append")
        if name=="export-preset":subp.add_argument("key")
        if name=="import-preset":subp.add_argument("bundle")
        if name in ["insert","set","detach","preset","export-preset","import-preset","resolve"]:
            subp.add_argument("--out",required=name!="resolve")
        if name=="resolve":
            subp.add_argument("--asset-out");subp.add_argument("--control",action="append")
        if name=="sweep":subp.add_argument("--steps",type=int,default=11)
    args=parser.parse_args();cmd=args.cmd
    if cmd=="new":write(args.output,starter(args.name));return 0
    if cmd=="catalog":
        print(json.dumps(search_catalog(CATALOG,args.search,args.family)));return 0
    doc=read(args.input)
    if cmd=="inspect":print(json.dumps(inspect(doc)));return 0
    if cmd=="sweep":
        report=sweep(doc,args.steps);print(json.dumps(report,indent=2));return int(bool(report["failed_poses"]))
    if cmd=="resolve":
        result=resolve(doc,assignments(args.control,True))
        if args.asset_out:write(args.asset_out,result["asset"])
        if args.out:write(args.out,result)
        if not args.out and not args.asset_out:print(json.dumps(result,indent=2))
        for d in result["diagnostics"]:print(f"{d['instance']}: {d['message']}",file=sys.stderr)
        return int(bool(result["diagnostics"]))
    if cmd=="export-preset":
        if Path(args.input).resolve()==Path(args.out).resolve():
            raise ValueError("choose a preset output distinct from the source assembly")
        write(args.out,export_preset(doc,args.key));return 0
    if cmd=="import-preset":
        if Path(args.bundle).resolve()==Path(args.out).resolve():
            raise ValueError("choose an assembly output distinct from the preset")
        import_preset(doc,read(args.bundle))
    elif cmd=="detach":detach(doc,args.instance)
    elif cmd=="preset":
        available=catalog_for(doc)
        if args.template in available:raise ValueError(f"template revision already exists: {args.template}")
        item=indexed(doc["instances"])[args.instance]
        spec=copy.deepcopy(definition(item,available))
        spec["defaults"]=parameters(item,available)
        for name,style in item.pop("part_overrides",{}).items():
            spec.setdefault("part_overrides",{}).setdefault(name,{}).update(style)
        doc.setdefault("templates",{})[args.template]=spec
        item.pop("local",None);item["template"]=args.template;item["overrides"]={}
    elif cmd=="insert":
        item=dict(id=args.instance,template=args.template,mounts=assignments(args.mount),overrides=assignments(args.set,True))
        if args.drive:item["controls"]=assignments(args.drive)
        doc.setdefault("instances",[]).append(item)
    elif cmd=="set":
        item=indexed(doc["instances"])[args.instance];item.setdefault("overrides",{}).update(assignments(args.set,True))
        if args.mount:item["mounts"].update(assignments(args.mount))
        if args.drive:
            drives=item.setdefault("controls",{})
            for role,name in assignments(args.drive).items():
                if name:drives[role]=name
                else:drives.pop(role,None)
    # Geometric diagnostics are inspectable in sweep/resolve; permit authoring an out-of-travel pose.
    resolve(doc);write(args.out,doc);return 0


if __name__=="__main__":
    try:sys.exit(main())
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print(f"assembly: {exc}",file=sys.stderr);sys.exit(2)
