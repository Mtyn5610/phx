#include <initializer_list>
#include "md.h"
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
        {119, "da18797ed7c3a777f0847f429724a2d8cd5138e6ed2895c3fa1a6d39d18f7ec6"},
        {120, "f52b23db1fbb6ded89ef42a23ce0c8922c45f25c50b568a93bf1c075420bbb7c"},
        {72691, "72df2186c4027202a9958d24f55156e7485973de5aeaccc3dc740519895b9e8e"},
        {72692, "ff3b697b932a35a1a52a3f80f982678f0bee5cac08268b37f1c519e0d6988626"},
        {72747, "069dc3deafd18a4ca517cfe404a78661e6a696e3b433c7b901a1f367fabf51c9"},
        {72748, "8c06f2e2333d082fd6b60f51726019f7e63365471ce01031e7fd6f0ce6d444e4"},
    };
    for (int i=0; i<72749; ++i) data[i]=static_cast<unsigned char>(i);
    unsigned char hash[32];
    for (auto v : cases) {
        if (!md_integrity::digest(data, v.n, hash)) return false;
        char text[65];
        for (int i=0; i<32; ++i) std::snprintf(text+2*i, 3, "%02x", unsigned(hash[i]));
        if (std::strcmp(text,v.hex)) return false;
    }
    return !md_integrity::digest(data,72749,hash);
}

int main() {
    static unsigned char data[72749];
    if (!vectors(data)) return 1;
    for (int op : {0,1}) {
        int size = op ? 72748 : 72692;
        auto reject = [&](int code, int bytes, int seed, int mode,
                          const char* a, int n, const char* b, int m, int cap,
                          int null_arg = 0) {
            char out[14];
            std::memset(out, 'X', sizeof out);
            int32_t r[] = {-88,-99,-77};
            int status = phoenix_md_v1(null_arg==1 ? nullptr : data, bytes, seed,
                mode, a, n, b, m, null_arg==2 ? nullptr : out+1, cap,
                null_arg==3 ? nullptr : r+1);
            for (char ch : out) if (ch!='X') return false;
            return status==code && r[0]==-88 && r[1]==-99 && r[2]==-77;
        };
        for (int arg : {1,2,3})
            if (!reject(-1,size,37,op,"1",1,"2",1,11,arg)) return 2;
        if (!reject(-1,size,37,op,nullptr,1,"2",1,11) ||
            !reject(-1,size,37,op,"1",1,nullptr,1,11) ||
            !reject(-1,size-1,37,op,"1",1,"2",1,11) ||
            !reject(-1,size+1,37,op,"1",1,"2",1,11) ||
            !reject(-1,size,37,2,"1",1,"2",1,11) ||
            !reject(-1,size,37,op,"01",2,"2",1,11) ||
            !reject(-1,size,37,op,"x",1,"2",1,11) ||
            !reject(-1,size,37,op,"1",1,"x",1,11) ||
            !reject(-1,size,37,op,"1",0,"2",1,11) ||
            !reject(-1,size,37,op,"12345678901",11,"2",1,11) ||
            !reject(-1,size,37,op,"1",1,"22",2,11) ||
            !reject(-2,size,37,op,"1",1,"2",1,12) ||
            !reject(-2,size,37,op,"1234567890",10,"2",1,10-op) ||
            !reject(-4,size,37,op,"1",1,"2",1,2-op)) return 3;
        std::memcpy(data, op ? divideheader : multiplyheader, size-72268);
        for (int seed : {37,83,0})
            if (!reject(-4,size,seed,op,"1",1,"2",1,11)) return 4;
        if (!reject(op ? -3 : -4,size,37,op,"0",1,"0",1,11)) return 5;
    }
    std::puts("MD: 13 digest checks, 42 exact rejections, both outputs and guards unchanged");
}
