#define PHOENIX_MD_BUILD
#include "md.h"
#include <cstring>
#include "digest.h"
#include "pins.h"
#include <algorithm>
#include <initializer_list>
#include <cmath>
#include <limits>
#include <stdint.h>
#if defined(__FAST_MATH__) || defined(_M_FP_FAST) || (defined(__FINITE_MATH_ONLY__) && __FINITE_MATH_ONLY__)
#error "Strict FP required"
#endif
namespace {
using Byte=unsigned char;
static_assert(sizeof(float)==4 && std::numeric_limits<float>::is_iec559 && sizeof(int)==4);
static_assert(sizeof(multiplyheader)==424 && sizeof(divideheader)==480);
struct Net {
 float w[18067];
 bool load(const Byte* src,int size,int op,int seed) noexcept {
  if(!src||(op!=0&&op!=1)||size!=(op?72748:72692)||(seed!=37&&seed!=83))return false;
  Byte snapshot[72748],hash[32];
  std::memcpy(snapshot,src,size);
  const Byte* head=op?divideheader:multiplyheader;
  const Byte* pin=op?(seed==37?divide37:divide83):(seed==37?multiply37:multiply83);
  int offset=op?480:424;
  if(std::memcmp(snapshot,head,offset)||!md_integrity::digest(snapshot,size,hash)||std::memcmp(hash,pin,32))return false;
  const Byte* p=snapshot+offset;
  for(float& v:w){
   uint32_t bits=uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);
   std::memcpy(&v,&bits,4);
   if(!std::isfinite(v))return false;
   p+=4;
  }
  return true;
 }
 int operator()(int digit,int operand,int& state)const noexcept {
  double x[128]={},y[128];
  x[digit]=x[10+operand]=x[20+state]=1.;
  int width=29;
  const float* p=w;
  for(int n:{128,96,19}){
   const float* bias=p;
   p+=n;
   for(int i=0;i<n;i++){
    double sum=0;
    for(int j=0;j<width;j++)sum+=x[j]*(*p++);
    sum+=bias[i];
    y[i]=n==19?sum:std::max(0.,sum);
   }
   std::copy_n(y,n,x);
   width=n;
  }
  state=std::max_element(x+10,x+19)-(x+10);
  return std::max_element(x,x+10)-x;
 }
};
template<class Cell>
int run(int op,const char*a,int n,int b,char*out,int32_t*r,const Cell& cell) noexcept {
 int state=0;
 const int width=op?n:n+1;
 for(int i=0;i<width;i++){
  int pos=op?i:n-i;
  int digit=op?a[i]-'0':(i<n?a[n-1-i]-'0':0);
  out[pos]=char('0'+cell(digit,b,state));
 }
 *r=op?state:-1;
 return width;
}
}
// Caller supplies disjoint stable readable inputs and independent writable out,r.
// Raw ASCII, no terminator. Negative status leaves both outputs unchanged.
extern "C" int32_t phoenix_md_v1(const Byte*w,int32_t size,int32_t seed,int32_t op,
 const char*a,int32_t n,const char*b,int32_t m,char*out,int32_t cap,int32_t*r) noexcept {
 if(!w||!a||!b||!out||!r||(op!=0&&op!=1)||size!=(op?72748:72692)||n<1||n>10||m!=1)return -1;
 if(cap<(op?n:n+1)||cap>11)return -2;
 char lhs[10],rhs;
 std::memcpy(lhs,a,n);
 std::memcpy(&rhs,b,1);
 if((n>1&&lhs[0]=='0')||rhs<'0'||rhs>'9')return -1;
 for(int i=0;i<n;i++)if(lhs[i]<'0'||lhs[i]>'9')return -1;
 if(op&&rhs=='0')return -3;
 Net net;
 if(!net.load(w,size,op,seed))return -4;
 return run(op,lhs,n,rhs-'0',out,r,net);
}
