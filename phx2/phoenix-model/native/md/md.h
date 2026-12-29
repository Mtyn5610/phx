#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#define MD_NOEXCEPT noexcept
#else
#define MD_NOEXCEPT
#endif
#if defined(_WIN32) && defined(PHOENIX_MD_BUILD)
#define MD_API __declspec(dllexport)
#elif defined(_WIN32)
#define MD_API __declspec(dllimport)
#else
#define MD_API __attribute__((visibility("default")))
#endif

/* Caller owns mutually disjoint buffers, valid throughout the call. Inputs
 * must remain readable and stable. out must be writable for cap bytes; r
 * must point to one aligned writable int32_t. No arbitrary pointer validation.
 * Allow ~146 KiB of stack plus callees and platform-dependent headroom.
 * Canonical ASCII unsigned a (1..10 digits), b (one digit); seed 37 or 83.
 * op=0 multiply: size 72692, width n+1, *r=-1.
 * op=1 divide: size 72748, width n, *r=predicted remainder.
 * Returns width and writes raw ASCII (leading zeros retained, no NUL).
 * On error neither output changes:
 * -1 null, invalid op, size, lengths or digits
 * -2 cap outside [width,11]
 * -3 zero divisor
 * -4 unsupported seed, layout, digest or parameter data
 * Validation order: null/op/size/lengths, capacity, digits, divisor, model.
 */
MD_API int32_t phoenix_md_v1(const unsigned char* weights, int32_t size,
    int32_t seed, int32_t op, const char* a, int32_t n, const char* b, int32_t m,
    char* out, int32_t cap, int32_t* r) MD_NOEXCEPT;

#undef MD_API
#undef MD_NOEXCEPT
#ifdef __cplusplus
}
#endif
