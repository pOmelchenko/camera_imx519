#include "af.h"

#include <cassert>
#include <cstdlib>
#include <iostream>

using namespace libcamera;
using namespace libcamera::controls;
using namespace libcamera::ipa::soft;

struct Stream {
    algorithms::Af af;
    IPAContext context;
    SwIspStats stats;
    IPAFrameContext frame;
    uint32_t number = 0;

    Stream()
    {
        af.configure(context, {});
        ControlList request;
        request.set(AfMode, AfModeContinuous);
        af.queueRequest(context, number, frame, request);
        // Let phase sampling start before any pause request.
        for (int i = 0; i < 13; ++i)
            check(AfStateScanning, AfPauseStateRunning);
    }

    void requestPause(Pause pause)
    {
        ControlList request;
        request.set(AfPause, pause);
        af.queueRequest(context, number, frame, request);
    }

    void check(State state, PauseState pause)
    {
        ControlList metadata;
        af.process(context, number++, frame, &stats, metadata);
        auto focus = metadata.get(AfState);
        auto status = metadata.get(AfPauseState);
        if (focus != state || status != pause) {
            std::cerr << "\nFrame " << number - 1
                      << " expected AfState=" << state << " AfPauseState=" << pause
                      << ", got AfState=" << focus.value_or(-1)
                      << " AfPauseState=" << status.value_or(-1) << '\n';
            std::exit(EXIT_FAILURE);
        }
    }
};

int main()
{
    // At frame 12 we have one of eight samples. The last sample is frame 19.
    Stream deferred;
    deferred.requestPause(AfPauseDeferred);
    for (int i = 0; i < 6; ++i)
        deferred.check(AfStateScanning, AfPauseStatePausing);
    deferred.check(AfStateFocused, AfPauseStatePaused);
    const int locked = deferred.frame.lens.focus_pos;
    deferred.frame.phase.value = 35;
    for (int i = 0; i < 40; ++i) {
        deferred.check(AfStateFocused, AfPauseStatePaused);
        assert(deferred.frame.lens.focus_pos == locked);
    }
    deferred.requestPause(AfPauseResume);
    // Allow settling, then three large phase errors trigger a new scan.
    for (int i = 0; i < 14; ++i)
        deferred.check(AfStateFocused, AfPauseStateRunning);
    for (int i = 0; i < 20; ++i)
        deferred.check(AfStateScanning, AfPauseStateRunning);
    assert(deferred.frame.lens.focus_pos < locked);

    Stream normal;
    for (int i = 0; i < 6; ++i)
        normal.check(AfStateScanning, AfPauseStateRunning);
    normal.check(AfStateFocused, AfPauseStateRunning);

    Stream immediate;
    immediate.requestPause(AfPauseImmediate);
    for (int i = 0; i < 20; ++i)
        immediate.check(AfStateScanning, AfPauseStatePaused);
    immediate.requestPause(AfPauseResume);
    for (int i = 0; i < 18; ++i)
        immediate.check(AfStateScanning, AfPauseStateRunning);
    immediate.check(AfStateFocused, AfPauseStateRunning);

    // Eight missing samples switch to contrast. Nine coarse and seven fine
    // positions each take twelve frames before the next contrast evaluation.
    Stream fallback;
    fallback.frame.phase.regions = 0;
    fallback.requestPause(AfPauseDeferred);
    for (int i = 0; i < 7; ++i)
        fallback.check(AfStateScanning, AfPauseStatePausing);
    for (int i = 0; i < 16 * 12; ++i)
        fallback.check(AfStateScanning, AfPauseStatePausing);
    fallback.check(AfStateFocused, AfPauseStatePaused);
}
