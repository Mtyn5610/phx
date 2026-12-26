// Synchronous ABI for a worker isolate. All buffers belong to the caller.
#define PHOENIX_NO_MAIN
#include "mini.cpp"
#include <chrono>
#include <sstream>
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

// Return generated count including EOS, -1 invalid, -2 deadline exceeded.
// Caller supplies room for 16 int32s. No retained state or callbacks.
extern "C" EXPORT int32_t phoenix_mini_v1(const uint8_t* weights, int32_t bytes,
        const int32_t* ids, int32_t count, int32_t* output, int32_t capacity) noexcept {
    using namespace phoenix;
    using Clock = std::chrono::steady_clock;
    auto deadline = Clock::now() + std::chrono::seconds(3);
    if (!weights || !ids || !output || bytes != 879112 || capacity != 16 ||
        count < 2 || count > 128 || ids[0] != 256) return -1;
    try {
        std::istringstream stream(std::string(reinterpret_cast<const char*>(weights), bytes));
        Model model(stream);
        if (model.embedding.scales.size() != 512) return -1;
        Session session(model);
        Vec logits;
        for (int i=0; i<count; ++i) {
            if (Clock::now() >= deadline) return -2;
            if (i && (ids[i]==256 || ids[i]==257)) return -1;
            logits=session.step(ids[i], i+1==count);
        }
        for (int i=0; i<capacity; ++i) {
            if (Clock::now() >= deadline) return -2;
            for (float x : logits) if (!std::isfinite(x)) return -1;
            int next=int(std::max_element(logits.begin(), logits.end())-logits.begin());
            output[i]=next;
            if (next==257 || i+1==capacity) return i+1;
            logits=session.step(next);
        }
    } catch (...) { return -1; }
    return -1;
}
