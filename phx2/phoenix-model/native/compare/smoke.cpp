// Weight-free smoke: link the public ABI with its real pins.
#include "digest.h"
#include "pins.h"
#include <chrono>
#include <cstdio>
#include <cstdint>
#include <cstring>

extern "C" int32_t phoenix_compare_v1(const unsigned char*, int32_t, int32_t,
    const char*, int32_t, const char*, int32_t) noexcept;

int main() {
    using Clock = std::chrono::steady_clock;
    const auto start = Clock::now();
    unsigned char digest[32];
    constexpr unsigned char abc[] = "abc";
    constexpr unsigned char expected[] = {
        0xba,0x78,0x16,0xbf,0x8f,0x01,0xcf,0xea,0x41,0x41,0x40,0xde,0x5d,0xae,0x22,0x23,
        0xb0,0x03,0x61,0xa3,0x96,0x17,0x7a,0x9c,0xb4,0x10,0xff,0x61,0xf2,0x00,0x15,0xad
    };
    if (!integrity::digest(abc, 3, digest) || std::memcmp(digest, expected, 32)) return 1;
    unsigned char blob[15276] = {};
    auto reject = [](const unsigned char* p, int32_t size, int32_t seed,
                     const char* a, int32_t n, const char* b, int32_t m) {
        return phoenix_compare_v1(p, size, seed, a, n, b, m) == -1;
    };
    if (!reject(nullptr,15276,37,"1",1,"9",1) ||
        !reject(blob,15276,37,"1",1,"9",1)) return 2;
    std::memcpy(blob, header, sizeof header);
    if (!reject(blob,15276,37,"1",1,"9",1) ||
        !reject(blob,15276,83,"1",1,"9",1) ||
        !reject(blob,15275,37,"1",1,"9",1) ||
        !reject(blob,15276,37,nullptr,1,"9",1) ||
        !reject(blob,15276,37,"1",1,"9",-1) ||
        !reject(blob,15276,37,"1",11,"9",1) ||
        !reject(blob,15276,37,"x",1,"9",1)) return 3;
    const auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-start);
    std::printf("Comparator smoke: SHA vector and 9 rejections passed in %lld us\n",
                static_cast<long long>(elapsed.count()));
}
