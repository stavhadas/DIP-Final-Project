# 003 – Game

[← Roadmap](../roadmap.md) · Requirements: [001](../001%20-%20System%20Requirements/README.md) · Pipeline: [002](../002%20-%20Algo%20Pipeline/architecture_overview.md)

# Part A – How to play

What each hand and finger means, and the UI, are defined in [001 – User experience](../001%20-%20System%20Requirements/README.md#user-experience). This part is the player-facing guide built from it.

## Setup & calibration

**Stand about 1.5 m from the camera.** Closer than about 1 m, your hands are too large to be found.

> TODO: camera height, background and lighting.

**Calibration** teaches the game the color of your hands in this light. Do it before you play, and again when the light changes.

1. Run `python main.py --pipeline air_synth_calibration`.
2. Press **START**, and step back to about 1.5 m. You have 5 seconds.
3. Hold both hands in the outlines. If your hands are larger, step back; if they are smaller, come closer. Hold them palms to the camera, beside your face. Keep still while the bar fills.
4. Two green check marks: close the window and start Air Synth. A red cross: that hand wasn't found. Try more light or another background, and press **TRY AGAIN**.

You can play without it, but your hands may not be found in every light.

## Controls (hands)

> TODO: what each hand does (right hand → pitch / volume, left hand → chords).

## Keyboard

> TODO: key table.

## Screen

> TODO: what the display shows.

# Part B – Implementation

The game is an [app](../000%20-%20Infrastructure/apps.md) running on its own thread on top of the pipeline.

## App class & input refs

> TODO: app name, `pipeline`, `inputs` / `optional_inputs` (must match the [interface contract](../002%20-%20Algo%20Pipeline/architecture_overview.md#interface-to-the-app)).

## Params

> TODO: table of app params (name, default, range, meaning).

## Music mapping

> TODO: hand position → note / scale snapping / volume; fingers → chords.

## Audio engine

> TODO: synthesis, audio thread, latency, avoiding clicks.

## Visuals

> TODO: what `update()` draws.

## Testing

> TODO: unit tests and manual checks.
