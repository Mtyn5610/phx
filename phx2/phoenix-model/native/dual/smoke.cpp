#include <initializer_list>
#include "dual.h"
#include "digest.h"
#include "pins.h"
#include <cstdio>
#include <cstring>

// Digests of bytes(i % 256 for i in range(n)), generated with Python hashlib.
static bool vectors(unsigned char* data) {
    struct Vector { int n; const char* hex; };
    const Vector cases[] = {
        {0, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},
        {55, "463eb28e72f82e0a96c0a4cc53690c571281131f672aa229e0d45ae59b598b59"},
        {56, "da2ae4d6b36748f2a318f23e7ab1dfdf45acdc9d049bd80e59de82a60895f562"},
        {63, "29af2686fd53374a36b0846694cc342177e428d1647515f078784d69cdb9e488"},
        {64, "fdeab9acf3710362bd2658cdc9a29e8f9c757fcf9811603a8c447cd1d9151108"},
        {65, "4bfd2c8b6f1eec7a2afeb48b934ee4b2694182027e6d0fc075074f2fabb31781"},
        {66539, "85b90dd85235c7b046739a3f0a0227b96df4680488da56e08cb9be95137e1e32"},
        {66540, "bc6377ba60fb772539c70948f6ed9eaca0012bde78dbe3fe2a585c45dea0efc8"},
    };
    for (int i=0; i<66541; ++i) data[i]=static_cast<unsigned char>(i);
    unsigned char hash[32];
    for (auto v : cases) {
        if (!dual_integrity::digest(data, v.n, hash)) return false;
        char text[65];
        for (int i=0; i<32; ++i) std::snprintf(text+2*i, 3, "%02x", unsigned(hash[i]));
        if (std::strcmp(text,v.hex)) return false;
    }
    return !dual_integrity::digest(data,66541,hash);
}

int main() {
    static unsigned char data[66541];
    if (!vectors(data)) return 1;
    char output[12];
    auto reject = [&](int expected, int size, int seed, int op, const char* a,
                      int n, const char* b, int m, int cap) {
        std::memset(output,'X',sizeof output);
        int status=phoenix_dual_v1(data,size,seed,op,a,n,b,m,output,cap);
        for (char c : output) if (c!='X') return false;
        return status==expected;
    };
    if (!reject(-1,66539,37,0,"1",1,"2",1,11) ||
        !reject(-1,66541,37,0,"1",1,"2",1,11) ||
        !reject(-1,66540,37,2,"1",1,"2",1,11) ||
        !reject(-1,66540,37,0,nullptr,1,"2",1,11) ||
        !reject(-1,66540,37,0,"01",2,"2",1,11) ||
        !reject(-1,66540,37,0,"1",1,"x",1,11) ||
        !reject(-1,66540,37,0,"1",1,"2",-1,11) ||
        !reject(-1,66540,37,0,"12345678901",11,"2",1,11) ||
        !reject(-2,66540,37,0,"1",1,"2",1,12) ||
        !reject(-2,66540,37,0,"1234567890",10,"2",1,10) ||
        !reject(-3,66540,37,1,"1",1,"2",1,2) ||
        !reject(-3,66540,37,1,"9",1,"10",2,11) ||
        !reject(-4,66540,37,0,"1",1,"2",1,2)) return 2;
    std::memcpy(data,header,sizeof header);
    for (int seed : {37,83,0})
        if (!reject(-4,66540,seed,0,"1",1,"2",1,11)) return 3;
    std::puts("Dual: 9 digest checks, 16 exact rejections, output unchanged");
}
