# 003 – Game

[← Roadmap](../roadmap.md) · Requirements: [001](../001%20-%20System%20Requirements/README.md) · Pipeline: [002](../002%20-%20Algo%20Pipeline/architecture_overview.md)

# Part A – How to play

What each hand and finger means, and the UI, are defined in [001 – User experience](../001%20-%20System%20Requirements/README.md#user-experience). This part is the player-facing guide built from it.

## Setup & calibration

> TODO: camera placement, background, lighting, and the calibration steps.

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
