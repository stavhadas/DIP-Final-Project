# 001 – System Requirements

[← Roadmap](../roadmap.md)

## Purpose & scope

> TODO: what Air Synth is and what this document covers.

## Constraints (course)

> TODO: classical algorithms + classical ML (SVM, k-NN, random forest, GMM…); no deep learning; 1–2 webcams, ≤ 4 days, course material.

## User experience

### Play space

> TODO: where the player stands or sits, and how the camera view is split into zones (e.g. the right half is the theremin area and the left half the chord area), drawn as a sketch.

### Gesture vocabulary (what hands and fingers mean)

> TODO: a table of hand, gesture/pose, the musical meaning, and MVP / Stretch. For example: right-hand height → pitch, right-hand x → volume, left-hand finger count 1–5 → chord, fist / open palm / no hand → mute or hold. Also cover what happens when a hand leaves the frame or the gestures are ambiguous.

### Screen layout

> TODO: what the player sees in prod mode (camera view, hand markers, note grid / pitch lanes, current note and chord, sound visual, status), drawn as a sketch.

### Feedback

> TODO: how the player knows a gesture was recognized (visual highlight, sound change) and how fast it must respond.

### Session flow

> TODO: start → calibration → play → recalibrate / settings → quit. Covers what the player does at each step and what is on screen.

### Keyboard & settings

> TODO: the keys and the settings the player can change (key, scale, octave, sound/waveform, chords on/off, mute).

## Functional requirements

> TODO: numbered FR-n list (hand detection, pitch, volume, chords, calibration, visuals, controls), each tagged MVP / Stretch. Each item traces back to the User experience section.

## Non-functional requirements

> TODO: fps, gesture-to-sound latency, audio quality (no clicks), robustness to lighting, live tunability, testability.

## Environment & hardware

> TODO: camera, background, lighting, player distance, audio output.

## Dependencies

> TODO: libraries (OpenCV, numpy, audio library) and why.

## Out of scope

> TODO: what we explicitly don't do.

## Acceptance criteria

> TODO: what the demo must show to count as done.

---

Next: [002 – Algo pipeline architecture](../002%20-%20Algo%20Pipeline/architecture_overview.md) · [003 – Game](../003%20-%20Game/README.md)
