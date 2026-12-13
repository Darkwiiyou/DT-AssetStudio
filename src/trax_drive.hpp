#pragma once
#include "model.hpp"
#include <Xinput.h>
#pragma comment(lib,"Xinput9_1_0.lib")

namespace trax {
using namespace studio;
constexpr double rad=0.0174532925199433;
constexpr double power=205000, referenceMass=29892, ripperMass=1700;
constexpr double gauge=2.16, topSpeed=2.60; // Game travel range, m/s.
inline V design(double z,double y){return {0,(y+.026)*3.51/3.856,z*1.291};}
inline V pitch(V v,V pivot,double a){
    const auto p=sub(v,pivot);
    return add(pivot,{p[0],p[1]*cos(a)+p[2]*sin(a),p[2]*cos(a)-p[1]*sin(a)});
}
struct Input{double travel=0,steer=0,lift=0,curl=0,ripper=0,brake=0;};
struct Drive{
    double x=0,z=0,heading=0,left=0,right=0,arm=0,tilt=0,rip=0;
    double payload=0, leftMeters=0, rightMeters=0;
    V boomPivot=design(-.34,1.83), toolPivot=design(2.51,.26);
    double liftLimit() const {
        auto p=sub(toolPivot,boomPivot);
        return asin((4.218-boomPivot[1])/hypot(p[1],p[2]))-atan2(p[1],p[2]);
    }
    V boom(V v) const {return pitch(v,boomPivot,arm);}
    V tool(V v) const {return add(boom(toolPivot),sub(pitch(v,toolPivot,tilt),toolPivot));}
    void implements(Input u,double dt,bool blade);
    void stop(){left=right=0;}
    void step(Input u,double dt,bool blade){
        implements(u,dt,blade);
        double maxInput=std::max(1.,fabs(u.travel)+fabs(u.steer));
        auto integrate=[&](double v,double command){
            double target=command*topSpeed/maxInput*(1-u.brake);
            const double mass=referenceMass+ripperMass+payload;
            // Split net power across both tracks, with an estimated 78% drive efficiency.
            double accel=std::min(.90*9.81,.78*power/(mass*std::max(.40,fabs(v))));
            accel=std::min(accel,2.2); // Hydrostatic response near standstill.
            if(v*command<0 || fabs(target)<fabs(v))accel=2.6+3*u.brake;
            return v+std::clamp(target-v,-accel*dt,accel*dt);
        };
        // A full steering input from neutral rotates the machine about its centre.
        const double steer=u.steer*.48;
        left=integrate(left,u.travel+steer);right=integrate(right,u.travel-steer);
        leftMeters+=left*dt; rightMeters+=right*dt;
        double dyaw=(left-right)/gauge*dt,ds=(left+right)*.5*dt;
        x+=sin(heading+dyaw*.5)*ds;z+=cos(heading+dyaw*.5)*ds;
        heading=std::remainder(heading+dyaw,6.283185307179586);
    }
};
inline bool key(int vk){return (GetAsyncKeyState(vk)&0x8000)!=0;}
inline bool owns(const J &doc){
    if(doc.value("drive",std::string())=="trax")return true;
    const auto id=doc.value("id",std::string());
    return id=="trax_blade"||id=="trax_bucket";
}
inline bool blade(const J &doc){
    if(doc.value("implement",std::string())=="blade")return true;
    return doc.value("id",std::string())=="trax_blade";
}
inline Input read(){
    Input u;
    XINPUT_STATE state{};
    if(XInputGetState(0,&state)==ERROR_SUCCESS){
        auto axis=[](SHORT val){
            double v=std::clamp(val/32767.,-1.,1.);
            return std::copysign(std::max(0.,(fabs(v)-.15)/.85),v);
        };
        auto &p=state.Gamepad;u.travel=axis(p.sThumbLY);u.steer=axis(p.sThumbLX);
        u.lift=-axis(p.sThumbRY);u.curl=-axis(p.sThumbRX);u.brake=p.bLeftTrigger/255.;
        u.ripper=bool(p.wButtons&XINPUT_GAMEPAD_DPAD_UP)-bool(p.wButtons&XINPUT_GAMEPAD_DPAD_DOWN);
    }
    auto assign=[](double &axis,int plus,int minus){if(key(plus)||key(minus))axis=int(key(plus))-int(key(minus));};
    assign(u.travel,'W','S');assign(u.steer,'D','A');assign(u.lift,VK_DOWN,VK_UP);
    assign(u.curl,VK_LEFT,VK_RIGHT);assign(u.ripper,VK_OEM_6,VK_OEM_4);
    if(key(VK_SPACE))u.brake=1;
    return u;
}
// A part transform is affine. Evaluate it four times per part, then reuse it for all vertices.
struct Frame{
    V o,x,y,z;
    V apply(V v) const{return add(o,add(scale(x,v[0]),add(scale(y,v[1]),scale(z,v[2]))));}
};
inline V span(V v,V a,V b,V destA,V destB,bool stretch){
    double src=atan2(b[1]-a[1],b[2]-a[2]),dst=atan2(destB[1]-destA[1],destB[2]-destA[2]);
    V p=sub(v,a);
    if(stretch){
        V axis={0,sin(src),cos(src)};
        double ratio=hypot(destB[1]-destA[1],destB[2]-destA[2])/hypot(b[1]-a[1],b[2]-a[2]);
        p=add(p,scale(axis,(ratio-1)*dot(p,axis)));
    }
    return add(destA,pitch(p,{0,0,0},dst-src));
}
inline V zy(double z,double y){return {0,y,z};}
inline double distance(V a,V b){V v=sub(a,b);return sqrt(dot(v,v));}
inline double angle(V a,V b){return atan2(b[1]-a[1],b[2]-a[2]);}
struct Gear{
    V pivot=zy(1.975,1.497), output=zy(1.576,.658),input=zy(1.857,2.217),lug=zy(2.95,.90);
    V rockerPivot,rockerOut,rockerIn,toolLug,ripOffset;
    double rockerAngle;
    explicit Gear(const Drive &d){
        rockerPivot=d.boom(pivot);toolLug=d.tool(lug);
        const double r=distance(pivot,output),l=distance(output,lug),h=distance(rockerPivot,toolLug);
        const double along=(r*r+h*h-l*l)/(2*h);
        const double height=sqrt(std::max(0.,r*r-along*along));
        V unit=scale(sub(toolLug,rockerPivot),1/h);
        // Select the lower assembly branch continuously from the digging pose.
        rockerOut=add(rockerPivot,add(scale(unit,along),scale(zy(-unit[1],unit[2]),-height)));
        rockerAngle=angle(rockerPivot,rockerOut)-angle(pivot,output);
        rockerIn=rock(input);
        // The horizontal displacement follows the circle of the two equal draft links.
        constexpr double dz=.734,dy=.195;
        ripOffset=zy(dz-sqrt(std::max(0.,dz*dz+dy*dy-(dy+d.rip)*(dy+d.rip))),d.rip);
    }
    V rock(V v) const{return add(rockerPivot,sub(pitch(v,pivot,rockerAngle),pivot));}
};
// Limit the commanded joint motion by actual pin-to-pin cylinder displacement.
inline void Drive::implements(Input u,double dt,bool blade){
    Drive before=*this;
        const double a=u.lift*.395*dt; // Stock large-loader lift rate, rad/s.
        arm=std::clamp(arm+a,0.,liftLimit());
        tilt=std::clamp(tilt+u.curl*.55*dt,blade?-12*rad:-49*rad,blade?12*rad:43*rad);
        // Restrict the leading edge at ground level during a lowering/dump command.
        const V edge=blade?add(design(2.71,.10),V{0,0,.48}):design(3.69,.066);
        if(tool(edge)[1]<-.08){
            double lo=tilt,hi=blade?12*rad:43*rad;
            for(int i=0;i<16;++i){double m=(lo+hi)*.5;tilt=m;if(tool(edge)[1]<-.08)lo=m;else hi=m;}
            tilt=hi;
        }
        rip=std::clamp(rip+u.ripper*.40*dt,-.397-.40,.888-.40);
    if(dt<=0)return;
    auto lengths=[](const Drive &p){
        Gear g(p);return V{distance(zy(-.42,.83),p.boom(zy(1.31,1.65))),
            distance(p.boom(zy(-.244,1.61)),g.rockerIn),
            distance(zy(-2.87,2.11),add(zy(-3.307,.8525),scale(g.ripOffset,.5)))};
    };
    V from=lengths(before);
    const V rates={.22,.38,.30}; // Representative metered oil flow, metres of cylinder travel per second.
    auto allowed=[&](){auto to=lengths(*this);for(int k=0;k<3;++k)if(fabs(to[k]-from[k])>rates[k]*dt)return false;return true;};
    if(allowed())return;
    auto goal=*this;
    auto interpolate=[&](double t){
        arm=before.arm+(goal.arm-before.arm)*t;tilt=before.tilt+(goal.tilt-before.tilt)*t;
        rip=before.rip+(goal.rip-before.rip)*t;
    };
    double lo=0,hi=1;
    for(int i=0;i<16;++i){auto m=(lo+hi)/2;interpolate(m);if(allowed())lo=m;else hi=m;}
    interpolate(lo);
}
inline V transform(const Drive &d,const Gear &gear,const std::string &group,V v){
    if(group=="boom")v=d.boom(v);
    else if(group=="tool")v=d.tool(v);
    else if(group=="rocker")v=gear.rock(v);
    else if(group=="pushrod")v=span(v,gear.output,gear.lug,gear.rockerOut,gear.toolLug,false);
    else if(group=="rip_carrier")v=add(v,gear.ripOffset);
    else if(group=="upper_rip" || group=="lower_rip"){
        double y=group=="upper_rip"?1.215:.755;
        V a=zy(-2.94,y),b=zy(-3.674,y+.195);v=span(v,a,b,a,add(b,gear.ripOffset),false);
    }else if(group.ends_with("_barrel") || group.ends_with("_rod")){
        V a,b,A,B;
        if(group.starts_with("lift")){a=zy(-.42,.83);b=zy(1.31,1.65);A=a;B=d.boom(b);}
        else if(group.starts_with("tilt")){a=zy(-.244,1.61);b=gear.input;A=d.boom(a);B=gear.rockerIn;}
        else{a=zy(-2.87,2.11);b=zy(-3.307,.8525);A=a;B=add(b,scale(gear.ripOffset,.5));}
        v=group.ends_with("_barrel")?span(v,a,b,A,B,false):span(v,b,a,B,A,false);
    }else if(group.starts_with("wheel") && group.size()>=7){
        int i=group[6]-'0';if(group.size()==8)i=10*i+group[7]-'0';
        const double z[]={-1.465,1.465,-1.04,-.695,-.35,0,.35,.695,1.04,-.74,.74};
        if(i>=0 && i<11){
            double meters=group[5]=='L'?d.leftMeters:d.rightMeters;
            // Fourteen sprocket teeth advance fourteen shoe pitches per revolution.
            constexpr double tau=6.283185307179586,shoePitch=(5.86+tau*.51)/40.;
            double radius=i==0?14.*shoePitch/tau:(i==1?.51:(i<9?.175:.122));
            v=pitch(v,zy(z[i],i<2?.60:(i<9?.309:.94)),-meters/radius);
        }
    }
    double c=cos(d.heading),s=sin(d.heading);
    return {v[0]*c+v[2]*s+d.x,v[1],v[2]*c-v[0]*s+d.z};
}
inline void pose(const Model &rest,Model &out,const std::vector<std::string> &groups,const Drive &d){
    const Gear gear(d);
    std::vector<Frame> frames;frames.reserve(groups.size());
    for(auto &g:groups){
        auto T=[&](V v){return transform(d,gear,g,v);};V o=T({0,0,0});
        frames.push_back({o,sub(T({1,0,0}),o),sub(T({0,1,0}),o),sub(T({0,0,1}),o)});
    }
    constexpr double pi=3.141592653589793, r=.51, straight=2.93, arc=r*pi, length=2*(straight+arc);
    auto shoePoint=[&](double s){
        s=fmod(s,length);if(s<0)s+=length;
        if(s<straight)return zy(-straight/2+s,1.11);s-=straight;
        if(s<arc)return zy(straight/2+r*sin(s/r),.60+r*cos(s/r));s-=arc;
        if(s<straight)return zy(straight/2-s,.09);s-=straight;
        return zy(-straight/2-r*sin(s/r),.60-r*cos(s/r));
    };
    std::array<Frame,80> tracks{};
    for(int side=0;side<2;side++)for(int shoe=0;shoe<40;shoe++){
        double s=shoe*length/40.,ds=length/40.,travel=side?d.rightMeters:d.leftMeters;
        V a=shoePoint(s),b=shoePoint(s+ds),c=shoePoint(s+travel),e=shoePoint(s+travel+ds);
        auto T=[&](V v){return transform(d,gear,"frame",span(v,a,b,c,e,false));};
        auto o=T({0,0,0});tracks[40*side+shoe]={o,sub(T({1,0,0}),o),sub(T({0,1,0}),o),sub(T({0,0,1}),o)};
    }
    size_t first=0;
    for(size_t i=0;i<rest.faces.size();++i){
        auto &f=rest.faces[i];auto &p=out.faces[i];if(i==0 || rest.faces[i-1].owner!=f.owner)first=i;
        auto &group=groups[f.owner];
        bool belt=group.starts_with("belt") && group.size()==8;
        size_t count=belt?(group[6]-'0')*10+group[7]-'0':1;
        size_t k=(i-first)/std::max<size_t>(1,count);
        auto &t=belt && k<40?tracks[(group[4]=='R'?40:0)+k]:frames[f.owner];
        p.a=t.apply(f.a);p.b=t.apply(f.b);p.c=t.apply(f.c);
        auto n=cross(sub(p.b,p.a),sub(p.c,p.a));p.n=scale(n,1/std::max(1e-12,sqrt(dot(n,n))));
    }
}
}
