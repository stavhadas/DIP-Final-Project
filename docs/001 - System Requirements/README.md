# 001 – System Requirements

[← Roadmap](../roadmap.md)

## Purpose & scope

Air Synth is a webcam instrument played in the air. The right hand picks the note, and the left hand sets how high and how loud it sounds. In stage 2 it becomes a game: notes fall on the screen, the player plays them, and the game keeps score.

This document says **what** the system must do and how it looks and sounds to the player. How it is done is covered in [002 – Algo pipeline](../002%20-%20Algo%20Pipeline/architecture_overview.md) and [003 – Game](../003%20-%20Game/README.md).

### Stages

| Stage | Contents |
| --- | --- |
| **1** (MVP) | Bare hands, one zone per hand, free play |
| **2** | Gesture menu, tutorial, song game with falling notes, score |
| **Advanced** | The algorithm detects which hand is left or right, so zones are no longer needed |

Advanced work starts only after stage 1 works. It doesn't depend on stage 2.

**Plan B:** if bare hands fail the live test, the player wears two plain blue gloves. Only the hand detection changes, and the rest stays the same.

### Music terms

| Term | Meaning |
| --- | --- |
| **Note** | One of the 7 basic sounds: Do Re Mi Fa Sol La Ti |
| **Pitch** | How high or low a sound is, i.e. its frequency in Hz |
| **Octave** | The same 7 notes repeated higher or lower. One octave up doubles the frequency: middle Do ≈ 262 Hz, the next Do ≈ 523 Hz |
| **Intensity** | Loudness (volume) |
| **Melody** | The notes of a song one after another: the part you hum |
| **Chord** | Several notes played together (e.g. Do + Mi + Sol), usually to accompany a melody |

Notes are always named Do Re Mi: on screen, in the docs and in song files.

## Constraints (course)

- Classical algorithms and classical machine learning (SVM, k-NN, random forest, GMM, k-means). **No deep learning or neural networks.**
- 1–2 PC cameras. The design uses one.
- About 4 days of work.

## User experience

**The player is not a musician.** They know "Do Re Mi", high/low and loud/quiet, and nothing more is assumed.

### Play space

One camera faces the player, and the view is mirrored, so the right hand appears on the right.

```
+-----------------------+-----------------------+
|       LEFT ZONE       |      RIGHT ZONE       |
|  left hand:           |  right hand:          |
|  tilt   -> low / high |  pose -> note         |
|  height -> loudness   |                       |
+-----------------------+-----------------------+
                   center line
```

- **Stage 1:** each hand has its own zone, and the zone decides the hand's role. Both hands have the same color, so color can't tell them apart. If both hands are in one zone, the screen asks the player to separate them.
- **Distance:** the player stands about **1.5 m** from the camera. Roughly 1–2.3 m should work; closer than about 1 m isn't supported.
- **Hands are held beside the face,** not in front of it: a hand and a face have the same color. A hand in front of the face may be reported as missing.
- **Advanced:** the algorithm identifies left and right from the hand itself (e.g. thumb side, tracking over time, a classical classifier). Hands may then move anywhere and cross. The pipeline still publishes "right hand" and "left hand", so the game doesn't change.

### Gesture vocabulary (what hands and fingers mean)

**Right hand: which note**

| Pose | Note |
| --- | --- |
| 1 finger | Do |
| 2 fingers (index + middle) | Re |
| 3 fingers | Mi |
| 4 fingers | Fa |
| 5 fingers | Sol |
| "L": thumb + index | La |
| "Shaka": thumb + pinky | Ti |
| Fist, or no hand | Silence |

- A note sounds **for as long as the pose is held**. To repeat a note, make a short fist in between.
- If the pose is unclear, the last note is kept briefly and then fades to silence.
- "L" and "shaka" also show two fingers, but spread much wider than index + middle, so the angle between the fingers tells them apart. These two gestures may change after testing.

**Left hand: how high and how loud**

| Movement | Effect |
| --- | --- |
| Tilt left / upright / tilt right | LOW / MIDDLE / HIGH: shifts the note by one octave down / none / up |
| Height in the image | Bottom = quiet, top = loud; continuous and smoothed |
| Hand missing | The last octave and loudness are kept |

- The tilt threshold starts at ±20° from upright. It has a margin (hysteresis), so the octave doesn't flicker near the edge.
- Pitch moves in whole octaves rather than sliding, so every note is in tune. This gives 7 notes × 3 octaves = **21 notes**.
- Until the left hand is first seen, the note is MIDDLE at medium loudness.

**Menu gestures (stage 2):** swipe to browse, hold still for about 1 s to choose.

### Screen layout

Rules for every screen:
- The **camera view fills the screen**, and everything else is overlaid on it.
- Plain words only: Do–Ti, LOW / MIDDLE / HIGH, QUIET / LOUD. No sheet music, and the word "octave" never appears.
- Each note always has the same **color + name + hand-pose icon**. Nothing depends on color alone.
- Hand outlines are drawn on top of everything else.

**Free play (stage 1).** The camera view with the hand overlays, the pose legend along the bottom, and the current note shown big (e.g. "SOL - HIGH"). There are no lanes and no score.

**Menu (stage 2).** Song cards with name, difficulty and best stars, plus "Swipe to browse, hold to choose". Free play is one of the cards.

**Song (stage 2).** Notes fall toward a hit line, one lane per note:

```
+--------------------------------------------------------------+
| Twinkle Twinkle    [=====>--------]    SCORE 1250   COMBO x8 |
|                                                              |
|                 .   .   .   .  [^]  .   .                    |
|                [ ]  .   .   .  [ ]  .   .                    |
|    /=====\     [ ]  .   .   .   .   .   .       /=====\      |
|   ( left  )    [ ]  .   .   .   .   .   .      ( right )     |
|   ( hand  )    [ ]  .   .   .   .   .   .      ( hand  )     |
|    \=====/    ===== HIT LINE ==============     \=====/      |
|    ^ HIGH      DO  RE  MI  FA  SOL LA  TI         SOL        |
|    vol 70%      1   2   3   4   5   L shaka                  |
|                (pose icon under each lane)     NEXT: LA (L)  |
+--------------------------------------------------------------+
```

| Need | How it is shown |
| --- | --- |
| **Next notes** | Tiles fall in their note's lane and are played when they reach the hit line. About 3 s are visible. Tile length = how long to hold. An up / down arrow = HIGH / LOW, no arrow = MIDDLE. "NEXT" shows the coming pose |
| **Legend** | Right-hand pose icons are always visible under the lanes. Left-hand controls are taught in the [tutorial](#tutorial-stage-2) |
| **Score** | Points and combo at the top, "PERFECT / GOOD / MISS" at the hit line |
| **End screen** | 1–3 stars, points, % of notes hit and longest combo |

The lanes are a semi-transparent strip in the center, between the hands, so the player can still see themselves.

### Feedback

The player must always know what the system sees.

| State | What the player sees |
| --- | --- |
| Hand not found | Gray hand outline in that zone + "Show your right / left hand" |
| Hand found, pose unclear | White outline around the hand, no lane lit |
| Pose recognized | The outline and the lane (or legend icon) light up in the note's color, with the note name next to the hand |
| Fist | Outline with "silence", so it isn't mistaken for a failure |
| Left hand | LOW / MIDDLE / HIGH with an arrow, and an arc around the hand that fills as it gets louder. This appears **only on the hand's own overlay**; there are no separate gauges |
| Correct note in a song | The tile fills while held and then bursts; the combo grows |
| Wrong or missed note | The tile turns gray, "MISS" appears and the needed pose icon flashes. The song never stops early |
| Menu swipe / hold | Cards slide with the swipe. A ring fills around the hand during a hold, and moving away cancels it |

### Sound UX

| Scenario | Sound | Stage |
| --- | --- | --- |
| Pose recognized and held | The note, with a short fade-in, for as long as it is held | 1 |
| Note, octave or loudness changes | Smooth transition with no click | 1 |
| Fist, right hand lost, or pose unclear for too long | The note fades out quickly | 1 |
| Left hand lost | No change | 1 |
| Calibration: hand captured / failed | Short chime / soft low tone, always with text | 1 |
| Mute key | Everything is silent, with a mute icon on screen | 1 |
| Menu: swipe / hold / selected | Soft tick / quiet rising tone / short chime. Hands don't play notes in the menu | 2 |
| Tutorial step | The target note plays as an example, then the player copies it. Chime on success | 2 |
| Countdown 3-2-1 | Three beeps, the last one higher | 2 |
| Song: correct note | The player's own note, with no extra effect over it | 2 |
| Song: wrong note | The note that was actually played, so the player hears the difference. No buzzer | 2 |
| Song: missed note | Nothing; the backing keeps playing | 2 |
| Combo milestone / song end | Small sparkle / short jingle that depends on the stars | 2 |

- Interface sounds are short, quieter than the notes and have a different timbre, so they aren't mistaken for notes.
- The optional backing (a soft beat or chords, played by the game) is always quieter than the player.

### Session flow

- **Stage 1:** start → ready check → free play.
- **Stage 2:** start → ready check → menu → free play, or song → tutorial → countdown → play → end screen → menu.

#### Ready check and calibration

**The color calibration runs before playing and never blocks the game.** Light changes the skin color, so the app measures each hand first. If that fails, or there is no saved calibration, the default skin-color settings are used. What always runs is a **ready check** of a few seconds: "Show both hands".

For now the calibration is a separate program, started by hand ([how](../003%20-%20Game/README.md#setup--calibration)). How the game starts it by itself is decided when the game is built.

| When | What happens |
| --- | --- |
| Start, both hands found | Continue straight away |
| Start, a hand isn't found within about 5 s | Calibration is offered |
| Recalibrate key, outside a song | Calibration runs, e.g. after the light changes |
| During a song | Calibration never interrupts; only the "Show your hand" hint appears |

The parts of the calibration:
1. **Color:** the player presses START, has 5 s to step back to about 1.5 m, and holds both hands inside two drawn outlines for 3 s. The outlines also show the right distance: the hands should fit them. The app sets a color range for each hand. A check mark or a cross appears for each hand.
2. **Left-hand range (optional):** the player holds the hand upright, then at a comfortable low and high position. This sets the neutral tilt and the quiet and loud heights.
3. **Confirm:** the result is saved by itself, and the player can try again.

If a hand fails, it uses the default settings, never an old calibration, and a hint is shown (add light, another background).

#### Tutorial (stage 2)

The tutorial runs after a song is chosen and before the countdown, and takes about 30 s. It can be **skipped at any moment** by holding a hand on the on-screen SKIP button or pressing a key.

1. Copy the poses **this song uses**, one at a time.
2. Raise and lower the left hand to change the loudness.
3. Tilt the left hand for LOW and HIGH, only if the song needs it.
4. Hit two or three slow practice tiles.

Each step waits until the player succeeds, and nothing is scored.

#### Song rules (stage 2)

- **Songs are made of notes, not chords.** The melody is what people recognize, and one pose per note is easy to learn and to score.
- **Easy** songs are slow, use only MIDDLE and ignore the left-hand tilt. **Normal** songs use LOW, MIDDLE and HIGH.
- A note is judged by its pitch, its timing and how long it is held. Loudness changes the sound but is **not scored**.
- Starting timing windows are Perfect ±200 ms and Good ±400 ms, after compensating for the measured latency. Tune them by playing.

### Keyboard & settings

Playing never needs the keyboard, except to recalibrate or mute.

| Action | Stage |
| --- | --- |
| Recalibrate | 1 |
| Mute / unmute | 1 |
| Skip the tutorial | 2 |
| Back to the menu | 2 |

The exact keys are set in [003 – Game](../003%20-%20Game/README.md#keyboard). Thresholds, smoothing, volume and timing windows are app or block params, so they can be changed live in debug mode.

## Functional requirements

### Stage 1

| ID | Requirement |
| --- | --- |
| FR-1 | Detect up to two bare hands in the camera image, with any sleeve length, and ignore the face and arms |
| FR-2 | Assign the right or left role by zone, and warn when both hands are in one zone |
| FR-3 | Classify the right hand as one of the 7 note poses, a fist, or unclear |
| FR-4 | Measure the left hand's tilt and height |
| FR-5 | Turn the pose into a note, the tilt into LOW / MIDDLE / HIGH and the height into loudness |
| FR-6 | Play the note for as long as the pose is held, and go silent on a fist or a missing right hand |
| FR-7 | Handle missing hands and unclear poses as described in [Gesture vocabulary](#gesture-vocabulary-what-hands-and-fingers-mean) |
| FR-8 | Run the ready check at start, and offer calibration when a hand isn't found or on request. Save the result |
| FR-9 | Show the free-play screen with the hand overlays, the pose legend and the current note |
| FR-10 | Show every hand state listed in [Feedback](#feedback) that applies to free play |
| FR-11 | Play the stage 1 sounds in [Sound UX](#sound-ux), and support mute |

### Stage 2

| ID | Requirement |
| --- | --- |
| FR-12 | Recognize swipe and hold, and use them to browse the menu and choose a song |
| FR-13 | Load songs from data files: note, octave, start time and length, plus name and difficulty |
| FR-14 | Run the tutorial before a song, skippable at any moment |
| FR-15 | Show the falling notes, hit line, pose legend and next note over the camera view |
| FR-16 | Judge each note as Perfect, Good or Miss |
| FR-17 | Keep the points and combo, and show the end screen with stars |
| FR-18 | Support Easy and Normal songs |
| FR-19 | Play the stage 2 sounds in [Sound UX](#sound-ux) |
| FR-20 | Optional: play a quiet backing track |

### Advanced

| ID | Requirement |
| --- | --- |
| FR-21 | Tell the left hand from the right without zones, also when they cross |
| FR-22 | Moved to stage 1: bare hands are now part of FR-1 |

FR-21 keeps the same pipeline outputs, so the game doesn't change.

## Non-functional requirements

The rule is **"good enough to play"**, not a fixed frame rate. The numbers are guides. The deciding test is whether a player can play a simple melody comfortably.

| ID | Aspect | Aim for | Still acceptable |
| --- | --- | --- | --- |
| NFR-1 | Frame rate | About 30 fps | About 15 fps or more, if it feels steady |
| NFR-2 | Gesture to sound | About 150 ms | About 250 ms, if the player can still keep time in an Easy song |
| NFR-3 | Pose recognition | About 90% correct in a live test, with people who weren't used to build it | Lower, if the errors are brief and don't disturb playing |

- **NFR-4 Audio:** no audible clicks or gaps, even when the video is slow.
- **NFR-5 Tuning:** detection and mapping parameters can be changed live in debug mode.
- **NFR-6 Testing:** the vision part can be tested from recordings, without a camera.
- **NFR-7 Ease of use:** a non-musician plays a correct note within about 1 minute, using only what is on screen.
- **NFR-8 Any player, any room:** it works for anyone, with bare hands and any skin tone, in the conditions of [Environment & hardware](#environment--hardware). The player never records examples or trains the system. A short calibration of the color of their hands is allowed.

## Environment & hardware

- One PC webcam facing the player, with both hands in view.
- Bare hands, with long or short sleeves. No gloves (except in plan B).
- Even indoor lighting, with no strong light behind the player.
- No large skin-colored areas behind the hands (wood, beige walls), and no skin-colored clothes.
- Only the player's hands are in view.
- Speakers or headphones.

## Dependencies

| Library | Why |
| --- | --- |
| OpenCV, NumPy | Image processing, and drawing the game screen |
| PySide6, pyqtgraph, PyYAML | The framework's GUI, plots and configs |
| Audio output library (`sounddevice` proposed) | Continuous low-latency sound. Not in `requirements.txt` yet; add it when the audio is built |

## Out of scope

- Deep learning
- Chords played by the player
- More than one player
- Sliding between notes (pitch bend)
- MIDI output, and recording or editing songs in the app

## Acceptance criteria

**Stage 1**
- [ ] All 7 notes can be played at LOW, MIDDLE and HIGH.
- [ ] Raising and lowering the left hand changes the loudness.
- [ ] A fist, or removing the right hand, gives silence.
- [ ] A simple melody can be played comfortably.
- [ ] A non-musician plays a correct note within about 1 minute without help.
- [ ] It works for a person and a room that weren't used to build it, with no training.
- [ ] It works with long and with short sleeves, with the face in view.

**Stage 2**
- [ ] A song can be chosen with gestures only.
- [ ] The tutorial can be completed, and it can be skipped.
- [ ] A non-musician finishes an Easy song and sees the score.

**Advanced**
- [ ] Notes and loudness stay correct when the hands cross.

---

Next: [002 – Algo pipeline architecture](../002%20-%20Algo%20Pipeline/architecture_overview.md) · [003 – Game](../003%20-%20Game/README.md)
