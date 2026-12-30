# Roadmap

Air Synth – a webcam instrument played in the air.

## Initial steps

- [ ] 1. **System requirements:** [001 - System Requirements](001%20-%20System%20Requirements/README.md)
- [ ] 2. **Algo pipeline architecture** (high-level stages; blocks are added by the stage plans): [002 - Algo Pipeline/architecture_overview.md](002%20-%20Algo%20Pipeline/architecture_overview.md)
- [ ] 3. **Per-block docs:** [002 - Algo Pipeline/blocks/](002%20-%20Algo%20Pipeline/blocks/README.md), one file per block, copied from [`_template.md`](002%20-%20Algo%20Pipeline/blocks/_template.md)
- [ ] 4. **Game instructions + implementation:** [003 - Game](003%20-%20Game/README.md)

## Stage 1: algorithm implementation and testing

The stages are described in the [architecture overview](002%20-%20Algo%20Pipeline/architecture_overview.md). Each one follows the same cycle:

**plan** (blocks and algorithms) → **block docs** → **build** → **test live**

Every step is tested live with the webcam. Recording test clips is not planned for now. To check that a stage works for others too, also try it with someone who didn't help build it, and in another room or light.

| Step | What | Done when | Owner |
| --- | --- | --- | --- |
| 1 | Agree on the stages and on [what the app receives](002%20-%20Algo%20Pipeline/architecture_overview.md#interface-to-the-app) | The overview is approved by the team | All |
| 2 | [1] preprocessing and [2] hand_detection (bare hands). Includes [training](002%20-%20Algo%20Pipeline/blocks/07-hand_check.md#training) the hand classifier | Live, both hands are found in at least two rooms or lights, after at most the short [calibration](002%20-%20Algo%20Pipeline/architecture_overview.md#calibration), with long and short sleeves | Guy |
| 3 | [4] left_hand | Live, LOW / MIDDLE / HIGH are correct, and the loudness is steady | Tomer |
| 4 | [3] right_hand | Live, someone who didn't help build it shows each pose several times, and about 90% are correct ([NFR-3](001%20-%20System%20Requirements/README.md#non-functional-requirements)) | Shelly |
| 5 | [5] output, and connecting the app | A simple melody can be played live. Frame rate and delay are measured | All; Stav for the app |
| 6 | Acceptance | A new person plays in a new room and the [stage 1 criteria](001%20-%20System%20Requirements/README.md#acceptance-criteria) pass | All |

**Order**
- Step 2 comes first, because everything after it depends on the hand masks.
- Steps 3 and 4 run in parallel.
- The app can be built in parallel from step 1, against the agreed results.

**Main risks**

| Risk | Checked in | If it fails |
| --- | --- | --- |
| Hands aren't found for some people, rooms or lights | Step 2 | Use the short [calibration](002%20-%20Algo%20Pipeline/architecture_overview.md#calibration) (built, to be checked live), then the [learned color table](002%20-%20Algo%20Pipeline/blocks/04-skin.md#training-fallback-only) |
| Bare hands don't work well enough | End of step 2 | Plan B: blue gloves. Only [2.1] and [2.4] change |
| Poses aren't recognized for new people | Step 4 | Use examples from more people, then require gaps between the fingers. Never train on the player |
| Gesture to sound feels slow | Step 5 | Shorten the smoothing, then process a smaller image |

## Later phases

> TODO: the stage 1 app, stage 2 and the advanced work, and how all steps fit the 4-day budget.

## Related

- Framework docs: [000 - Infrastructure](000%20-%20Infrastructure/README.md)
- Preliminary report for the course: [preliminary-report](preliminary-report/README.md)
