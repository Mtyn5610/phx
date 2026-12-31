#define PHOENIX_DUAL_BUILD
#include "dual.h"
#include "pins.h"
#include "digest.h"
#include <initializer_list>
#if defined(__FAST_MATH__) || defined(_M_FP_FAST) || (defined(__FINITE_MATH_ONLY__) && __FINITE_MATH_ONLY__)
#error "Use strict floating point for the dual network"
#endif
#include <cmath>
#include <cstring>
#include <limits>
#include <cstdint>
#include <algorithm>
namespace {
using Byte=unsigned char;
static_assert(sizeof(int32_t)==4 && sizeof(int)==4 && sizeof(float)==4 && std::numeric_limits<float>::is_iec559 && sizeof(header)==448);
struct Net {
 float w[16523];
 bool load(const Byte* source,int n,int s) noexcept {
  if(!source||n!=66540||(s!=37&&s!=83))return false;
  Byte snapshot[66540];
  memcpy(snapshot,source,sizeof snapshot);
  const Byte* p=snapshot;
  if(memcmp(p,header,448))return false;
  Byte digest[32];
  if(!dual_integrity::digest(p,n,digest)||memcmp(digest,s==37?pin37:pin83,32))return false;
  p+=448;
  for(float &v:w){
   uint32_t bits=uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);
   memcpy(&v,&bits,4);
   if(!std::isfinite(v))return false;
   p+=4;
  }
  return true;
 }
 int operator()(int op,int left,int right,double& state)const noexcept{
  double x[128]={},y[128];
  x[left]=x[10+right]=x[20+op]=1.;
  x[22]=state;
  int width=23;
  const float* p=w;
  for(int n:{128,96,11}){
   const float* biases=p;
   p+=n;
   for(int i=0;i<n;i++){
    double sum=0;
    for(int j=0;j<width;j++)sum+=x[j]*(*p++);
    sum+=biases[i];
    y[i]=n==11?sum:std::max(0.,sum);
   }
   std::copy_n(y,n,x);
   width=n;
  }
  state=1./(1.+std::exp(-x[10]));
  return std::max_element(x,x+10)-x;
 }
};
static bool valid(const char* p,int n)noexcept{
 if(n>1&&p[0]=='0')return false;
 for(int i=0;i<n;i++)if(p[i]<'0'||p[i]>'9')return false;
 return true;
}
template<class Cell>
static int run(int op,const char*a,int n,const char*b,int m,char*out,const Cell& cell)noexcept{
 double state=0;
 const int width=std::max(n,m)+1;
 for(int i=0;i<width;i++){
  int digit=cell(op,i<n?a[n-1-i]-'0':0,i<m?b[m-1-i]-'0':0,state);
  out[width-1-i]=char('0'+digit);
 }
 return width;
}
// Stable readable buffers throughout call, separate writable output.
// Returns raw length without NUL; failures leave output untouched.
} // namespace
extern "C" int32_t phoenix_dual_v1(const Byte*p,int32_t size,int32_t seed,int32_t op,
 const char*a,int32_t n,const char*b,int32_t m,char*out,int32_t cap) noexcept {
 if(!p||!a||!b||!out||size!=66540||n<1||n>10||m<1||m>10||op<0||op>1)return -1;
 if(cap<std::max(n,m)+1||cap>11)return -2;
 char lhs[10],rhs[10];
 memcpy(lhs,a,n);memcpy(rhs,b,m);
 if(!valid(lhs,n)||!valid(rhs,m))return -1;
 // Domain gate only. No swap or sign handling.
 if(op&&(n<m||(n==m&&memcmp(lhs,rhs,n)<0)))return -3;
 Net net;
 if(!net.load(p,size,seed))return -4;
 return run(op,lhs,n,rhs,m,out,net);
}
