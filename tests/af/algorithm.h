#pragma once

// Host doubles for the IPA boundary. All AF decisions come from the runtime patches.
#include <cstdint>
#include <map>
#include <optional>

#include <libcamera/control_ids.h>

#define REGISTER_IPA_ALGORITHM(type, name)

namespace libcamera {

class ControlList {
public:
    void set(controls::Control key, double value) { values_[key] = value; }
    std::optional<double> get(controls::Control key) const
    {
        auto it = values_.find(key);
        if (it == values_.end())
            return std::nullopt;
        return it->second;
    }

private:
    std::map<controls::Control, double> values_;
};

struct ControlInfo {
    template<typename... Args> ControlInfo(Args...) {}
};

namespace ipa::soft {

struct ValueNode {};
struct IPAConfigInfo { bool pdafAvailable = true; };
struct IPAContext {
    std::map<const controls::Control *, ControlInfo> ctrlMap;
    struct {
        struct { int focus_min = 0, focus_max = 4095; } focus;
    } configuration;
};
struct IPAFrameContext {
    struct { unsigned int regions = 8; int value = 1; } phase;
    struct { int focus_pos = -1; } lens;
};
struct SwIspStats {
    bool valid = true;
    unsigned int focusSamples = 100;
    double focusSum = 10000;
    struct { double g() const { return 5000; } } sum_;
};

class Algorithm {
public:
    virtual ~Algorithm() = default;
    virtual int init(IPAContext &, const ValueNode &) = 0;
    virtual int configure(IPAContext &, const IPAConfigInfo &) = 0;
    virtual void queueRequest(IPAContext &, uint32_t, IPAFrameContext &, const ControlList &) = 0;
    virtual void process(IPAContext &, uint32_t, IPAFrameContext &, const SwIspStats *, ControlList &) = 0;
};

} // namespace ipa::soft
} // namespace libcamera
