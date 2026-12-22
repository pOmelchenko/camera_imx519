#pragma once

namespace libcamera::controls {

using Control = int;
inline constexpr Control AfMode = 0, AfPause = 1, AfTrigger = 2,
                         LensPosition = 3, AfState = 4, AfPauseState = 5;
enum Mode { AfModeManual, AfModeAuto, AfModeContinuous };
enum Trigger { AfTriggerStart, AfTriggerCancel };
enum Pause { AfPauseImmediate, AfPauseDeferred, AfPauseResume };
enum State { AfStateIdle, AfStateScanning, AfStateFocused, AfStateFailed };
enum PauseState { AfPauseStateRunning, AfPauseStatePausing, AfPauseStatePaused };

constexpr int AfModeValues = 0, AfTriggerValues = 0, AfPauseValues = 0;

} // namespace libcamera::controls
