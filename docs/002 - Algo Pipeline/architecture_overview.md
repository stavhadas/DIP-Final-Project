# 002 – Algo Pipeline Architecture

[← Roadmap](../roadmap.md) · Requirements: [001](../001%20-%20System%20Requirements/README.md) · Block docs: [blocks/](blocks/README.md)

This page describes the **high-level stages** of the Air Synth pipeline (project stage 1: bare hands, one zone per hand, free play): what each stage must do, why it exists, and what it passes on.

It doesn't choose algorithms. Each stage gets its own plan later, which splits it into blocks and picks the algorithm for each one.

## Overview / data flow

The pipeline gets a camera picture and has to answer two questions: **which note** (right hand) and **how high and how loud** (left hand).

```
                                               +-> [3] right_hand --+
                                               |    which pose?     |
camera -> [1] preprocessing -> [2] hand_detection                   +-> [5] output -> app
             clean image         where are the |                    |    one result   game, sound
                                 hands?        +-> [4] left_hand ---+
                                                    tilt, height?
```

| Stage | Question it answers | In → out |
| --- | --- | --- |
| [1] preprocessing | What does the camera see? | camera → clean image |
| [2] hand_detection | Where is each hand? | image → one mask and one box per hand, or "missing" |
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

- **It works for anyone, with bare hands, in ordinary indoor scenes.** The player never trains the system. Room light changes the skin color too much for one fixed range, so a [short calibration](#calibration) before playing is allowed. The pipeline must still run without it.
- **It is tested on people and rooms that weren't used to build it.** Otherwise we only show that it works on us.
- **It uses mostly course algorithms.** Any syllabus subject may be used, including lectures not given yet. Anything outside the syllabus is marked "not taught" in the stage's plan.

## Major stages

The stages are pipeline [groups](../000%20-%20Infrastructure/pipeline.md#groups), and the steps inside them will be blocks.

### [1] preprocessing

**Problem.** Camera pictures are noisy, and the camera doesn't mirror them, while a player expects to see a mirror.

**What must be done**
- Capture the picture and mirror it, so the right hand appears on the right.
- Reduce noise without blurring the fingers away.

**Intuition.** Noise makes neighboring pixels of the same hand look different. Cleaning once, at the start, helps every later stage.

**It works when** both hands and the gaps between open fingers are still sharp, and still areas of the picture don't flicker.

**Blocks** (built; still to be checked live with the webcam)

| Block | What it does |
| --- | --- |
| [[1.1] cam](blocks/01-cam.md) | Capture at 640×480 and mirror |
| [[1.2] median](blocks/02-median.md) | Remove isolated wrong pixels inside a frame (3×3 median) |
| [[1.3] steady](blocks/03-steady.md) | Remove flicker between frames: average over time, only where nothing moves |

Stage [2] reads `steady.image`.

### [2] hand_detection

**Problem.** Find the player's bare hands in a full room, and know which one is the right hand.

**What must be done**
- Give one mask and one box per hand, without the arm, or report clearly that the hand is missing.
- Don't take the face, neck, arms or furniture for a hand.
- Give each hand its role by the half of the image it is in, and report when both hands are in the same half.
- Work for new people, skin tones and rooms, without training by the player.

**Intuition.** Skin color finds everything that *could* be a hand, but a face has the same color. So color only proposes places, and shape decides. After this stage the room no longer matters: what is left is the shape of a hand.

**It works when** both hands are found in people and rooms that weren't used to build it, after at most a short [calibration](#calibration), with long and short sleeves and with the face in view.

**Blocks** ([2.1]–[2.3] are built and work live in our room; [2.4] is trained but [not good enough yet](blocks/07-hand_check.md#results); [2.5] is built, but not checked live yet; [2.6] is planned)

```
[2.1] skin -> [2.2] clean -> [2.3] candidates -> [2.4] hand_check -> [2.5] roles -> [2.6] hand_mask
```

| Block | What it does | Input | Output |
| --- | --- | --- | --- |
| [[2.1] skin](blocks/04-skin.md) | Mark skin-colored pixels (HSV, one hue range per hand) | color image | mask: white = skin color |
| [[2.2] clean](blocks/05-clean.md) | Remove specks, holes and tiny regions | skin mask | solid mask |
| [[2.3] candidates](blocks/06-candidates.md) | Propose places that are as wide as a palm | solid mask | up to 10 places: palm center, palm radius, box |
| [[2.4] hand_check](blocks/07-hand_check.md) | Keep only real hands, by shape (HOG + linear SVM). **The only trained block** | color image, places | the hands, each with a score |
| [[2.5] roles](blocks/08-roles.md) | Right or left, found or missing, kept steady over time. Ignores the middle, where the face is | color image, the hands | one right hand and one left hand, or none |
| [[2.6] hand_mask](blocks/09-hand_mask.md) | Cut off the arm at the wrist | solid mask, right and left hand | right mask, left mask, tight boxes, outlines, wrists |

Stages [3] and [4] read `hand_mask.right` and `hand_mask.left`.

**Example.** A player in a T-shirt raises both hands. [2.1] marks the face, the neck, both arms and a wooden shelf. [2.2] removes the specks. [2.3] proposes 6 places. [2.4] keeps 2 of them. [2.5] names them right and left. [2.6] cuts off the arms.

**Three ways to find the hands were compared**

| Option | For | Against |
| --- | --- | --- |
| **Color first (chosen)** | Only a few places to check, so few false hands; every step is easy to see and tune | Fails when a hand touches the face or something skin-colored |
| Boxes first: slide a window over the whole image and classify each position (closest to YOLO) | Finding doesn't depend on color | Thousands of windows, so more false hands and more training data |
| Windows only where there is skin | Between the two | More work than color first |

YOLO proposes and classifies boxes inside one neural network, which isn't allowed here. We do the same two jobs in two classical steps: [2.3] proposes and [2.4] classifies. If color proves too weak, only [2.3] is replaced by a sliding window.

**Training.** Only [2.4] is trained, once, by the team: see [how to train it](blocks/07-hand_check.md#training). The skin range of [2.1] is tuned by hand. Its fallback, a learned color table, [has its own recipe](blocks/04-skin.md#training-fallback-only).

**Limits**
- Hands must be held beside the face, not in front of it. A hand that overlaps the face may be reported as missing.
- A hand touching a wooden or beige background may be lost.

**If it fails**

| Problem | Next step |
| --- | --- |
| No hue range suits everyone, or the light changes too much | The [calibration](#calibration), then the learned color table |
| Bare hands fail the live test | Plan B, blue gloves: [2.1] gets a blue range, and [2.4] is retrained or switched off. The other blocks stay |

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

**Note:** the installed OpenCV (5.1) has no built-in SVM or HOG. If the stage plan chooses them, they must come from another library or be written by us.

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

**Intuition.** With one fixed "socket" between the pipeline and the game, any stage can be replaced later (for example, telling left from right without zones) without changing the game.

**It works when** the game can be built and run using only this stage's results.

**Open question:** how does the game start the [calibration](#calibration) and then switch to this pipeline? For now they are run separately, by hand.

## Calibration

The light in the room changes the color of skin, and can give the two hands different tones. The separate pipeline `air_synth_calibration` finds the color range of each hand, and saves it for [2.1] skin.

```
[1] preprocessing (the same as above) -> [2.1] palm_samples -> [2.2] skin_fit -> configs/calibration/air_synth.yaml
```

| Block | What it does |
| --- | --- |
| [[2.1] palm_samples](blocks/10-palm_samples.md) | Read the colors inside two circles, where the player holds the palms |
| [[2.2] skin_fit](blocks/11-skin_fit.md) | START button, 5 s timer, 3 s of collecting; then find, check and save a range for each hand |

```powershell
python main.py --pipeline air_synth_calibration        # press START; close the window when it says "Saved"
python main.py --pipeline air_synth                    # uses the saved ranges
python main.py --pipeline air_synth --no-calibration   # ignores them, to compare
```

- Stand about 1.5 m away, so that the hands fit the outlines.
- Calibrate before a session, and again when the light changes.
- Without a calibration, or for a hand that failed, [2.1] uses its default range.
- It doesn't help [2.4] to reject faces: that is about shape, not color.
- Later the game will start it by itself.

### Where each requirement is handled

| Requirement | Handled in |
| --- | --- |
| [FR-1](../001%20-%20System%20Requirements/README.md#stage-1) Detect the hands | [2] |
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

## Debug & tuning

**[1] preprocessing.** Run `main.py --pipeline air_synth`, and tune in this order:

| Step | Watch | Good when | If not |
| --- | --- | --- | --- |
| 1 | `cam.image` | The right hand is on the right, and finger gaps are visible at playing distance | Check `cam.mirror`; try a larger camera size |
| 2 | `steady.motion` and the channel `steady.motion_fraction`, holding still | Almost black, near 0 | Raise `steady.motion_threshold` |
| 3 | `steady.image`, waving and changing poses quickly | No trail, and the gaps stay open | Lower `steady.motion_threshold`; set `median.ksize` to 1 |
| 4 | The same in dimmer light and in a second room | The same values work in both | Retune once |

A filter that makes no visible difference when switched off (`median.ksize` = 1, `steady.alpha` = 1) is removed.

**[2] hand_detection** (steps 1–3 can be done now, the rest once built). Stand about 1.5 m from the camera: the pixel sizes in [2.2], [2.3], [2.5] and the calibration are made for that distance. Tune in the order of the blocks, since each one depends on the one before:

| Step | Watch | Good when | If not |
| --- | --- | --- | --- |
| 1 | `skin.image` | Both hands are almost completely white, for several people | [Calibrate](#calibration) again, then adjust the `hue`, `sat` and `val` values of that hand's half |
| 2 | `clean.image` | The hands are solid, and spread fingers are apart | Raise `clean.close_ksize` for holes, lower it if fingers merge; raise `open_ksize` for specks |
| 3 | `candidates.image` | There is always a circle on each palm. Others are fine | Go back to steps 1–2, or widen `candidates.min_radius` and `max_radius` |
| 4 | `hand_check.count` | 2 with both hands up, 0 with only the face | Adjust `hand_check.threshold`, or retrain |
| 5 | `roles.image` | LEFT and RIGHT are steady on the correct hands. A lowered hand's box disappears and doesn't jump to the face | Raise `roles.middle_gap` for the face, lower `enter_score` for a hand that isn't found, raise `hold_s` for flicker |
| 6 | `hand_mask.right`, `hand_mask.left` | A whole hand without the arm, also when tilted | Adjust `hand_mask.wrist_scale` |

> TODO: stages [3]–[5], filled in by their stage plans.

## Course-material mapping

| Block | Algorithm | Course subject |
| --- | --- | --- |
| [1.2] median | Median filter | Spatial filtering, denoising |
| [1.3] steady | Running average over time | Temporal averaging (spatial filtering lecture) |
| [1.3] steady | Difference between frames, threshold | Video and motion |
| [1.3] steady | Growing the moving area (dilation) | Morphology |
| [2.1] skin | HSV, hue threshold | Color; isolating a hand by hue (Class3 p. 26–28, Class10 p. 13–14) |
| [2.1] skin, fallback | Color histograms with Bayes' rule | Classification (Class10 p. 34, 60–64) |
| [2.2] clean | Opening, closing, connected regions | Morphology (syllabus, not lectured yet) |
| [2.3] candidates | Distance transform | Morphology (syllabus, not lectured yet) |
| [2.4] hand_check | HOG | Descriptors (Class8 p. 72–74) |
| [2.4] hand_check | Linear SVM | Classification (Class10 p. 42–46) |
| [2.4] hand_check | Cross-validation, for training | Classification (Class10 p. 9) |
| [2.5] roles | Two limits (hysteresis), applied over time | The idea is from Canny (Class7 p. 15, 20) |
| [2.6] hand_mask | Wrist = widest crossing of a circle around the palm | **Not taught**: our own geometric rule, needed because the arm has the color of the hand |

Nothing in stage [1] is outside the syllabus. In stage [2] only the wrist rule is.

The [lecturer's remarks](../../course-lectures/finger-counting-remarks-from-lectures.md) are used as follows: HSV and threshold in [2.1], gradients and their histograms in [2.4], cross-validation in its training. Counting fingers and rotating by the dominant direction belong to stage [3].

> TODO: stages [3]–[5], filled in by their stage plans.
