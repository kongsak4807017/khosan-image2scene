// KHOSAN ORIGINAL C++20 Procedural Material Reference Kernel.
// Architectural techniques studied from petergpt/cpp-3d-styles (MIT).
// No upstream C++ source is copied. Runtime integration is WEAVE CONTEXT ONLY.
// Inputs are object-local metres. Material seeds are stable across frames.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <string_view>
namespace khosan {
using RGB=std::array<double,3>;
struct PBR {RGB linearBase;double roughness,metallic,height;};
constexpr double TAU=6.2831853071795864769;
inline double sat(double v){return std::clamp(v,0.,1.);}
inline double smooth(double lo,double hi,double v){double t=sat((v-lo)/(hi-lo));return t*t*(3-2*t);}
inline double fract(double v){return v-std::floor(v);}
inline std::uint32_t hash(std::uint32_t a){
  a^=a>>16;a*=0x7feb352dU;a^=a>>15;a*=0x846ca68bU;a^=a>>16;return a;
}
inline double lattice(int x,int y,std::uint32_t seed){
  return double(hash(static_cast<std::uint32_t>(x)*0x9e3779b9U ^
                     static_cast<std::uint32_t>(y)*0x85ebca6bU ^ seed))/4294967295.;
}
inline double noise(double x,double y,std::uint32_t s){
  const int i=static_cast<int>(std::floor(x)),j=static_cast<int>(std::floor(y));
  double u=fract(x),v=fract(y);u=u*u*(3-2*u);v=v*v*(3-2*v);
  return std::lerp(std::lerp(lattice(i,j,s),lattice(i+1,j,s),u),
                   std::lerp(lattice(i,j+1,s),lattice(i+1,j+1,s),u),v);
}
inline double fbm(double x,double y,std::uint32_t seed){
  double result=0,weight=.55;
  for(int i=0;i<5;++i){result+=weight*noise(x,y,seed+i*31U);x*=2.07;y*=2.07;weight*=.48;}
  return result;
}
inline RGB tint(RGB rgb,double intensity){
  for(auto&v:rgb)v=sat(v*intensity);
  return rgb;
}
inline PBR wood(double u,double v,std::uint32_t s){
  // Wood axis is local U; growth rings extend across local V, never screen space.
  const double bend=.045*(fbm(u*1.8,v*.75,s+3)-.5);
  const double ring=(v+bend)*43.+.14*fbm(u*5.,v*3.,s+11);
  const double late=std::pow(.5+.5*std::cos(TAU*ring),14.);
  const double pore=fbm(u*4.,v*72.,s+18);
  const double color=std::clamp(.83-.22*late+.12*pore+.07*(fbm(u,v*2.,s+102)-.5),.57,1.04);
  return {tint({.30,.14,.062},color),sat(.62-.08*pore+.08*late),0.,.37*late+.06*pore};
}
inline PBR wetStone(double x,double y,std::uint32_t s){
  // Puddle coverage is local 2D low-frequency, independent of changing light.
  const double grit=fbm(x*60.,y*60.,s+71),low=fbm(x*1.6,y*1.3,s+7);
  const double pool=smooth(.51,.66,low+.08*(grit-.5));
  const double rough=sat(.73-.68*pool+.08*(grit-.5));
  return {tint({.25,.24,.22},.83-.47*pool+.1*(grit-.5)),rough,0.,-.09*pool+.035*(grit-.5)};
}
inline PBR enamel(double x,double y,std::uint32_t s){
  const double grain=fbm(x*13,y*13,s+13),fine=noise(x*205,y*205,s+51);
  const double chips=smooth(.71,.89,.6*grain+.4*fine)*.85;
  const double stripe=std::abs(std::sin((y+.045*fbm(x*5.,y*5.,s))*57.+x*2.1));
  const double cut=smooth(.966,.998,stripe);
  const double exposed=sat(chips+.4*(1-cut));
  const RGB paint={.08,.18,.24},metal={.31,.32,.33};
  RGB c{};for(int i=0;i<3;i++)c[i]=paint[i]*(1-exposed)+metal[i]*exposed;
  return {c,sat(.43-.24*exposed+.04*(fine-.5)),sat(exposed*.92),-.19*exposed+.025*fine};
}
inline PBR felt(double x,double y,std::uint32_t s){
  const double knots=fbm(x*70,y*83,s+61),fine=noise(x*303,y*258,s+77);
  return {tint({.51,.105,.095},.77+.34*knots),sat(.94-.07*knots),0.,.12*(knots-.5)+.025*fine};
}
inline PBR sample(std::string_view kind,double u,double v,std::uint32_t seed){
  if(!std::isfinite(u)||!std::isfinite(v)||std::abs(u)>1e5||std::abs(v)>1e5)
    throw std::invalid_argument("finite object-local metres required");
  if(kind=="wood")return wood(u,v,seed);
  if(kind=="wet_stone")return wetStone(u,v,seed);
  if(kind=="enamel")return enamel(u,v,seed);
  if(kind=="felt")return felt(u,v,seed);
  throw std::invalid_argument("unsupported material");
}
struct Vec3{double x,y,z;};
inline Vec3 interp(Vec3 a,Vec3 b,Vec3 c,double u,double v){
  return {a.x*(1-u-v)+b.x*u+c.x*v,a.y*(1-u-v)+b.y*u+c.y*v,a.z*(1-u-v)+b.z*u+c.z*v};
}
struct Fibre{Vec3 localRoot,localTip;double u,v;};
inline Fibre fibreOnTriangle(Vec3 a,Vec3 b,Vec3 c,std::uint32_t seed,double metres){
  if(!(metres>0 && metres<.15))throw std::invalid_argument("unsupported fibre extent");
  double u=lattice(int(seed),1,seed+7),v=lattice(int(seed),2,seed+11);
  if(u+v>1){u=1-u;v=1-v;}
  auto p=interp(a,b,c,u,v);
  const Vec3 e{b.x-a.x,b.y-a.y,b.z-a.z},f{c.x-a.x,c.y-a.y,c.z-a.z};
  Vec3 n{e.y*f.z-e.z*f.y,e.z*f.x-e.x*f.z,e.x*f.y-e.y*f.x};
  const double len=std::sqrt(n.x*n.x+n.y*n.y+n.z*n.z);
  if(len<1e-10)throw std::invalid_argument("degenerate triangle");
  n={n.x/len,n.y/len,n.z/len};
  return {p,{p.x+n.x*metres,p.y+n.y*metres,p.z+n.z*metres},u,v};
}
} // namespace khosan
