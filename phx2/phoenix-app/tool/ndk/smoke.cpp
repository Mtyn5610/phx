// Static x86_64 NDK probe for compatible Linux CI kernels. No Android UI.
#include <cstdint>
#include <cstring>
#include <vector>
extern "C" int32_t phoenix_mini_v1(const uint8_t*, int32_t, const int32_t*, int32_t, int32_t*, int32_t);
int main() {
    std::vector<uint8_t> model(879112);
    std::memcpy(model.data(), "PHM1\0\2\0\0", 8);
    int32_t ids[] = {256, 32}, out[16] = {};
    if (phoenix_mini_v1(model.data(), model.size(), ids, 2, out, 16) != 16) return 1;
    for (auto id : out) if (id != 0) return 2;
    ids[1] = 512;
    return phoenix_mini_v1(model.data(), model.size(), ids, 2, out, 16) == -1 ? 0 : 3;
}
