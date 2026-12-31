#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#define DUAL_NOEXCEPT noexcept
#else
#define DUAL_NOEXCEPT
#endif
#if defined(_WIN32) && defined(PHOENIX_DUAL_BUILD)
#define DUAL_API __declspec(dllexport)
#elif defined(_WIN32)
#define DUAL_API __declspec(dllimport)
#else
#define DUAL_API __attribute__((visibility("default")))
#endif

/* Caller supplies non-overlapping, stable, readable buffers and separately
 * writable out[cap] throughout the call. No ownership transfer. Allow stack
 * headroom beyond the ~132 KiB network and snapshot. No NUL terminator.
 * Returns max(n,m)+1 ASCII digits (including leading zeros), or leaves out
 * untouched on failure. Inputs are canonical unsigned ASCII decimals.
 * -1 null, size != 66540, length outside 1..10, op outside 0(add)/1(sub),
 *    invalid digits or leading zero
 * -2 capacity outside [max(n,m)+1,11]
 * -3 subtraction outside the nonnegative domain
 * -4 invalid seed (expected 37/83), layout, digest or parameter data
 * Validation order: pointers/size/length/op, capacity, digits, domain, model.
 */
DUAL_API int32_t phoenix_dual_v1(const unsigned char* weights, int32_t size,
    int32_t seed, int32_t op, const char* a, int32_t n, const char* b, int32_t m,
    char* out, int32_t cap) DUAL_NOEXCEPT;

#undef DUAL_API
#undef DUAL_NOEXCEPT
#ifdef __cplusplus
}
#endif
