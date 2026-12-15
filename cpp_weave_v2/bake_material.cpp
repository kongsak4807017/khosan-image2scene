// KHOSAN C++20 PBR baker CLI. Writes source-independent PPM/PGM channels.
// Requires C++20 compiler. Use pipeline/weave_cpp_backend.py to create PNG/receipt.
#include "khosan_material_kernel.hpp"
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
namespace fs=std::filesystem;
static std::uint8_t u8(double x){
  return static_cast<std::uint8_t>(std::round(khosan::sat(x)*255.));
}
static std::uint8_t srgb(double x){
  x=khosan::sat(x);return u8(x<=.0031308?12.92*x:1.055*std::pow(x,1./2.4)-.055);
}
static void output(fs::path file,int n,int channels,const std::vector<std::uint8_t>& data){
  std::ofstream o(file,std::ios::binary);
  if(!o)throw std::runtime_error("cannot open map");
  o<<(channels==3?"P6":"P5")<<"\n"<<n<<" "<<n<<"\n255\n";
  o.write(reinterpret_cast<const char*>(data.data()),static_cast<std::streamsize>(data.size()));
  if(!o)throw std::runtime_error("map write failed");
}
int main(int argc,char**argv){
 try{
  if(argc!=6)throw std::invalid_argument("bake: KIND SIZE UINT32_SEED SPAN_METRES OUT_DIR");
  const std::string kind=argv[1];
  const int n=std::stoi(argv[2]);
  const unsigned long long rawSeed=std::stoull(argv[3]);
  const double span=std::stod(argv[4]);
  if(n<16||n>1024||(n&(n-1))||rawSeed>4294967295ULL||
     !std::isfinite(span)||span<.01||span>20.)
    throw std::invalid_argument("bad size, seed or physical span");
  const auto seed=static_cast<std::uint32_t>(rawSeed);
  const fs::path dest=argv[5];
  std::vector<std::uint8_t> albedo,normal,rough,metal,height;
  albedo.reserve(n*n*3);normal.reserve(n*n*3);
  rough.reserve(n*n);metal.reserve(n*n);height.reserve(n*n);
  auto query=[&](double u,double v){return khosan::sample(kind,u*span,v*span,seed);};
  for(int y=0;y<n;y++)for(int x=0;x<n;x++){
    double u=(x+.5)/n,v=(y+.5)/n;
    auto mat=query(u,v);
    for(double c:mat.linearBase)albedo.push_back(srgb(c));
    rough.push_back(u8(mat.roughness));
    metal.push_back(u8(mat.metallic));
    height.push_back(u8(.5+.45*mat.height));
    double eps=1./n;
    double dx=(query(u+eps,v).height-query(u-eps,v).height)*.5;
    double dy=(query(u,v+eps).height-query(u,v-eps).height)*.5;
    double inv=1./std::sqrt(1.+dx*dx+dy*dy);
    normal.push_back(u8(.5-.5*dx*inv));
    normal.push_back(u8(.5-.5*dy*inv));
    normal.push_back(u8(.5+.5*inv));
  }
  fs::create_directories(dest);
  output(dest/"base_color.ppm",n,3,albedo);
  output(dest/"normal.ppm",n,3,normal);
  output(dest/"roughness.pgm",n,1,rough);
  output(dest/"metallic.pgm",n,1,metal);
  output(dest/"height.pgm",n,1,height);
  std::cout<<"CPP20_5_CHANNELS_PASS "<<kind<<" "<<n<<"\n";
  return 0;
 }catch(const std::exception&ex){
  std::cerr<<ex.what()<<"\n";return 2;
 }
}
