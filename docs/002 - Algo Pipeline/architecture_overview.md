# 002 – Algo Pipeline Architecture

[← Roadmap](../roadmap.md) · Requirements: [001](../001%20-%20System%20Requirements/README.md) · Block docs: [blocks/](blocks/README.md)

This page describes the **high-level stages** of the Air Synth pipeline (project stage 1: blue gloves, one zone per hand, free play): what each stage must do, why it exists, and what it passes on.

It doesn't choose algorithms. Each stage gets its own plan later, which splits it into blocks and picks the algorithm for each one.

## Overview / data flow

The pipeline gets a camera picture and has to answer two questions: **which note** (right hand) and **how high and how loud** (left hand).

```
                                               +-> [3] right_hand --+
                                               |    which pose?     |
camera -> [1] preprocessing -> [2] glove_detection                  +-> [5] output -> app
             clean image         where are the |                    |    one result   game, sound
                                 hands?        +-> [4] left_hand ---+
                                                    tilt, height?
```

| Stage | Question it answers | In → out |
| --- | --- | --- |
| [1] preprocessing | What does the camera see? | camera → clean image |
| [2] glove_detection | Where is each hand? | image → one mask per hand, or "missing" |
| [3] right_hand | Which pose is it holding? | right-hand mask + image → pose and confidence |
| [4] left_hand | How tilted and how high is it? | left-hand mask → LOW / MIDDLE / HIGH and loudness |
| [5] output | What should the game know? | results of stages 2–4 → one set of results for the app |

A **mask** is a black-and-white image that marks which pixels belong to the hand.

### Why these stages

- **From pixels to meaning.** An image has about a million numbers, and the game needs only a few. Each stage throws away information the next one doesn't need: first the noise, then the background, then the exact shape.
- **Each kind of difficulty is handled in one place.** Light and background are stage 2's problem. Differences between people's hands are mainly stage 3's problem. The later stages don't have to deal with either.
- **Independent hands.** After stage 2 the hands don't affect each other, so stages 3 and 4 can be developed in parallel.
- **Easy to test.** Each stage can be checked alone, live in the debug view, so a wrong note can be traced to the stage that caused it.

### Rules for every stage

- **It works for anyone wearing the gloves, in ordinary indoor scenes.** The player never trains the system. The goal is no calibration at all; a short one is acceptable only as a fallback.
- **It is tested on people and rooms that weren't used to build it.** Otherwise we only show that it works on us.
- **It uses mostly course algorithms.** Any syllabus subject may be used, including lectures not given yet. Anything outside the syllabus is marked "not taught" in the stage's plan.

## Major stages

The stages are pipeline [groups](../000%20-%20Infrastructure/pipeline.md#groups), and the steps inside them will be blocks.

### [1] preprocessing

**Problem.** Camera pictures are noisy, and the camera doesn't mirror them, while a player expects to see a mirror.

**What must be done**
- Capture the picture and mirror it, so the right hand appears on the right.
- Reduce noise without blurring the fingers away.

**Intuition.** Noise makes neighboring pixels of the same glove look different. Cleaning once, at the start, helps every later stage.

**It works when** both hands and the gaps between open fingers are still sharp, and still areas of the picture don't flicker.

### [2] glove_detection

**Problem.** Find the gloves in a full room, and know which one is the right hand.

**What must be done**
- Decide for every pixel whether it is glove or not.
- Clean the result: remove small false spots and fill small holes.
- Group the pixels into separate hands, and ignore anything too small to be a hand.
- Give each hand its role by the half of the image it is in, and report when both gloves are in the same half.
- Report clearly when a hand is missing.

**Intuition.** The gloves were chosen because their blue is rare indoors. They also hide skin color and end at the wrist, so the arm isn't part of the shape. After this stage the room no longer matters: what is left is the shape of a hand.

**It works when** both hands are found in people and rooms that weren't used to build it, without calibration.

**Open question: how to stay reliable in different light?** This is the main scene risk, because every later stage depends on the mask. See the [first measurements](#first-measurements).

### [3] right_hand

**Problem.** Recognize which of 8 poses the hand shows: 7 notes or a fist. If it is none of them clearly, say "unclear".

**What must be done**
- Bring the hand to a standard size and position, so near and far hands look alike.
- Recognize the pose, with a confidence.
- Ignore mistakes that last a single frame, without adding a delay the player can feel.

**Intuition.** This is a *recognition* problem: the answer is one name from a short list. "Unclear" matters because a wrong note is worse than a short wait, and the hand passes through in-between shapes whenever the pose changes.

**It works when** about 90% of poses are correct on people who weren't used to build it ([NFR-3](../001%20-%20System%20Requirements/README.md#non-functional-requirements)).

**Open questions**
- **Must the player leave gaps between the fingers?** The planned poses for 2, 3 and 4 hold the fingers together. Requiring gaps makes recognition easier but playing harder.
- **How do we make sure it works for new people?** Hands differ in proportions, and everyone holds a pose a little differently. This is the main person risk. If the chosen method learns from examples, the team provides them once during development, and never the player.

### [4] left_hand

**Problem.** Turn the hand's tilt and height into LOW / MIDDLE / HIGH and a loudness.

**What must be done**
- Measure the tilt from upright and the height in the image.
- Turn the tilt into LOW / MIDDLE / HIGH, with a margin so it doesn't flicker near the limit.
- Turn the height into a loudness from 0 (quiet) to 1 (loud), and smooth it.

**Intuition.** This is a *measurement* problem: the answers are numbers, and the finger pose doesn't matter. An upright hand is a long shape, so the direction it points in gives the tilt. Measurements shake a little even when the hand is still, and the ear notices, so steadiness is as important as accuracy.

**It works when** all three tilts are read correctly, a still hand gives a steady loudness, and nothing flickers near the tilt limit.

**Open question:** does one tilt limit suit everyone? The starting value is ±20°.

### [5] output

**Problem.** The game shouldn't need to know how the pipeline works inside.

**What must be done**
- Collect the results of stages 2–4 in one place.
- Keep the last LOW / MIDDLE / HIGH and loudness while the left hand is missing. Before it is first seen, use MIDDLE and medium loudness.
- Draw the results on the camera view, so the pipeline can be checked without the game.

**Intuition.** With one fixed "socket" between the pipeline and the game, any stage can be replaced later (for example, bare hands instead of gloves) without changing the game.

**It works when** the game can be built and run using only this stage's results.

**Open question:** how does the game start the fallback calibration? Today an app has no direct way to change pipeline settings.

### Where each requirement is handled

| Requirement | Handled in |
| --- | --- |
| [FR-1](../001%20-%20System%20Requirements/README.md#stage-1) Detect the gloves | [2] |
| FR-2 Right or left by zone, warn when both are in one | [2] |
| FR-3 Classify the right-hand pose | [3] |
| FR-4 Measure the left hand's tilt and height | [4] |
| FR-5 Turn them into note, LOW / MIDDLE / HIGH and loudness | [4]; the note's name and sound are chosen in the app |
| FR-7 Missing hands and unclear poses | Missing hand reported in [2], "unclear" in [3], last left-hand values kept in [5]; holding and fading the note is in the app |

## Interface to the app

What the app receives, all from stage [5], plus the camera image as the background. The exact names, types and refs (`stage.output|measurement`) are fixed in the stage 5 plan. Consumed by [003 – Game](../003%20-%20Game/README.md#app-class--input-refs).

| Result | Values |
| --- | --- |
| Right hand found, left hand found | yes / no, for each hand |
| Both hands in one zone | yes / no |
| Right-hand pose | one of the 7 note poses, fist, or unclear |
| Pose confidence | number |
| Left-hand level | LOW / MIDDLE / HIGH |
| Loudness | 0 (quiet) to 1 (loud) |
| Hand positions and outlines | in image pixels, for drawing |

The **app** owns the music: note names, holding an unclear note briefly, fades, sound and mute.

## Threading

- The pipeline runs on its own thread, one camera frame at a time.
- The app runs on another thread and always takes the latest result, so a slow game never slows the pipeline (see [apps.md](../000%20-%20Infrastructure/apps.md)).
- The sound must keep playing smoothly even when the video is slow ([NFR-4](../001%20-%20System%20Requirements/README.md#non-functional-requirements)). How this is done belongs to [003 – Game](../003%20-%20Game/README.md#audio-engine).
- The time from gesture to sound (NFR-2, about 150 ms) is shared by the camera, all the stages, the app and the sound. Any smoothing in stages 3 and 4 uses up part of it.

## First measurements

A quick test on the photos of the [preliminary report](../preliminary-report/README.md). It covers **one person**, and the light changes were made artificially, so these are hints for the stage plans and not proof.

| Stage | What was seen |
| --- | --- |
| [2] | The glove's blue is very consistent, but nearby teal mugs are close to it. Half the brightness and light from one side caused little or no damage. A fixed color range lost the gloves completely in a warm color cast, and adapting the range to the picture recovered them. Strong bright light and a cool color cast still failed in both cases |
| [3] | Counting the gaps between fingers can't work on the current poses, because the fingers are held together in poses 2, 3 and 4. A simple classifier trained on the hand's shape coped with rotated and stretched copies, and recognized the hands of another photo. Its mistakes came where the light had already damaged the mask. New people are still untested |
| [4] | The three tilt photos measured −32°, −3° and +47°, so a ±20° limit separates them |
| All | The installed OpenCV (5.1) has no built-in SVM or HOG. If a stage plan chooses them, they must come from another library or be written by us |

## Debug & tuning

> TODO: filled in by the stage plans: which stages, overlays and channels to watch, and the tuning order.

## Course-material mapping

> TODO: filled in by the stage plans: which course subjects each stage uses, and which algorithms were not taught.
