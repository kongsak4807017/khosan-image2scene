// KHOSAN CPP-06, source-bound real Weave mesh hair/grass root baker.
// Original C++20 implementation using khosan::fibreOnTriangle() barycentric
// roots. Outputs binary float32 triples ROOT, TIP, plus deterministic phase.
// No image card/billboard, no physics collider changes. Independent of camera.
#include "khosan_material_kernel.hpp"
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
int main(int argc,char**argv) {
  try {
    if(argc!=10)throw std::invalid_argument(
      "count seed x_min x_max z_min z_max top_y length_m output.bin");
    int count=std::stoi(argv[1]);
    unsigned long long seed64=std::stoull(argv[2]);
    double x0=std::stod(argv[3]),x1=std::stod(argv[4]);
    double z0=std::stod(argv[5]),z1=std::stod(argv[6]);
    double y=std::stod(argv[7]),len=std::stod(argv[8]);
    std::filesystem::path out=argv[9];
    if(count<20||count>50000||seed64>4294967295ULL||
       !std::isfinite(x0)||!std::isfinite(x1)||
       !std::isfinite(z0)||!std::isfinite(z1)||!std::isfinite(y)||
       !std::isfinite(len)||x1<=x0||z1<=z0||len<=0||len>=.15)
      throw std::invalid_argument("Invalid bounded source triangle geometry");
    const std::uint32_t seed=static_cast<std::uint32_t>(seed64);
    // Original Weave terrain top (GL +Y), triangles wind +Y.
    using khosan::Vec3;
    const Vec3 aa{x0,y,z0},bb{x1,y,z1},cc{x1,y,z0};
    const Vec3 dd{x0,y,z0},ee{x0,y,z1},ff{x1,y,z1};
    std::ofstream f(out,std::ios::binary);
    if(!f)throw std::runtime_error("Cannot create fixed source-root stream");
    for(int i=0;i<count;i++){
      const auto index=seed+static_cast<std::uint32_t>(i*97);
      const double phase=khosan::lattice(i,27,seed+7);
      const double length=len*(.61+.39*phase);  // deterministic varying natural blade heights
      auto a=(i%2==0)?khosan::fibreOnTriangle(aa,bb,cc,index,length):
                      khosan::fibreOnTriangle(dd,ee,ff,index,length);
      const float data[7]={static_cast<float>(a.localRoot.x),
        static_cast<float>(a.localRoot.y),static_cast<float>(a.localRoot.z),
        static_cast<float>(a.localTip.x),static_cast<float>(a.localTip.y),
        static_cast<float>(a.localTip.z),static_cast<float>(phase)};
      f.write(reinterpret_cast<const char*>(data),sizeof(data));
    }
    if(!f)throw std::runtime_error("Fibre stream write failed");
    std::cout<<"CPP20_FIBRE_ROOTS_PASS "<<count<<"\n";
    return 0;
  }catch(const std::exception&ex){
    std::cerr<<ex.what()<<"\n";return 2;
  }
}
