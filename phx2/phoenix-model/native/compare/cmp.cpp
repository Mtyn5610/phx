#include "pins.h"
#include "digest.h"
#include <initializer_list>
#if defined(__FAST_MATH__) || defined(_M_FP_FAST) || (defined(__FINITE_MATH_ONLY__) && __FINITE_MATH_ONLY__)
#error "Use strict floating point for the comparator"
#endif
#include <cmath>
#include <cstring>
#include <limits>
#include <cstdint>
#include <algorithm>
#ifdef _WIN32
#define API extern "C" __declspec(dllexport) int32_t
#else
#define API extern "C" __attribute__((visibility("default"))) int32_t
#endif
using Byte=unsigned char;
static_assert(sizeof(int32_t)==4 && sizeof(int)==4 && sizeof(float)==4 && std::numeric_limits<float>::is_iec559 && sizeof(header)==416);
struct Net {
 float w[3715];
 bool load(const Byte* source,int n,int s) noexcept {
  if(!source||n!=15276||(s!=37&&s!=83))return false;
  Byte snapshot[15276];
  memcpy(snapshot,source,sizeof snapshot);
  const Byte* p=snapshot;
  if(memcmp(p,header,416))return false;
  Byte digest[32];
  if(!integrity::digest(p,n,digest)||memcmp(digest,s==37?pin37:pin83,32))return false;
  p+=416;
  for(float &v:w){
   uint32_t bits=uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);
   memcpy(&v,&bits,4);
   if(!std::isfinite(v))return false;
   p+=4;
  }
  return true;
 }
 int operator()(int x,int y,int state) const noexcept {
  double a[64]={},b[64]={};
  a[x]=a[10+y]=a[20+state]=1;
  const float* p=w;
  int width=23;
  for(int out:{64,32,3}){
   const float* bias=p;
   p+=out;
   for(int i=0;i<out;i++){
    double sum=0;
    for(int j=0;j<width;j++)sum+=a[j]*(*p++);
    sum+=bias[i];
    b[i]=out==3?sum:std::max(0.,sum);
   }
   std::copy_n(b,out,a);
   width=out;
  }
  return std::max_element(a,a+3)-a;
 }
};
static bool valid(const char* p,int n) noexcept {
 if(!p||n<1||n>10||(n>1&&*p=='0'))return false;
 for(int i=0;i<n;i++)if(p[i]<'0'||p[i]>'9')return false;
 return true;
}
template<class Cell> static int run(const char*a,int n,const char*b,int m,const Cell& cell) noexcept {
 int state=1;
 for(int i=0;i<10;i++)state=cell(i<n?a[n-1-i]-'0':0,i<m?b[m-1-i]-'0':0,state);
 return state;
}
// Caller owns readable buffers of the declared sizes, stable throughout the call.
// Snapshots limit rereads; invalid pointers or concurrent writes are still unsafe.
// ASCII canonical unsigned decimals. Returns less/equal/greater (0/1/2), -1 invalid.
API phoenix_compare_v1(const Byte*p,int32_t bytes,int32_t seed,const char*a,int32_t n,const char*b,int32_t m) noexcept {
 Net net;
 if(!p||bytes!=15276||!a||!b||n<1||n>10||m<1||m>10)return -1;
 char lhs[10],rhs[10];
 memcpy(lhs,a,n);
 memcpy(rhs,b,m);
 if(!valid(lhs,n)||!valid(rhs,m)||!net.load(p,bytes,seed))return -1;
 return run(lhs,n,rhs,m,net);
}
#ifdef AUDIT
API phoenix_compare_v1_cell(const Byte*p,int32_t bytes,int32_t seed,int32_t x,int32_t y,int32_t state) noexcept {
 Net net;
 if(x<0||x>9||y<0||y>9||state<0||state>2||!net.load(p,bytes,seed))return -1;
 return net(x,y,state);
}
#endif
