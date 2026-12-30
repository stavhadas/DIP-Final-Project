# [2.4] hand_check

[← Block index](README.md) · [Architecture overview](../architecture_overview.md)

> **Status: built and trained, but not good enough yet.** It accepts far too many non-hands: see [Results](#results). Not checked live. Code: `HandCheck` in `dip/blocks/hands.py`, HOG in `dip/blocks/hog.py`.

## Purpose

Decide for each proposed place whether it is really a hand. Color can't do this, because a face has the same color, so this block looks at **shape**. It is the only block of the stage that is trained.

## Inputs / Outputs / Measurements

| Kind | Name | Type | Notes |
| --- | --- | --- | --- |
| Input | `image` | color image | required, from `steady.image` |
| Input | `candidates` | list of places | required, from `candidates.candidates` |
| Output | `hands` | list of places | only the hands, each with its `score`; usually 0–2 |
| Output | `image` | color image | for debugging: the picture with the accepted boxes and their scores |
| Output | `cuts` | color image | for debugging: the normalized 64×64 cuts of the accepted places, as the classifier sees them |
| Measurement | `count` | number | hands found |
| Measurement | `best_score` | number | highest score among all places, for tuning |

## Algorithm

1. **Cut and resize.** Cut out the box, make it gray, and resize it to 64×64. Near and far hands now look alike. Parts outside the picture are filled by repeating the edge.
2. **Describe the shape with HOG** (histogram of oriented gradients; Class8, p. 72–74):
   - Find the edges, with the strength and direction of each.
   - Divide the square into 8×8 cells of 8×8 pixels. In each cell, add up the edge strength in each of 9 directions.
   - Normalize every 2×2 group of cells together, so that strong or weak light matters less.
   - The result is a list of 7 × 7 × 4 × 9 = 1,764 numbers. Raised fingers give long parallel edges; a face gives eyes, a nose and a mouth.
3. **Classify with a linear SVM** (support vector machine; Class10, p. 42–46). Multiply each number by its learned weight, add everything up, and add a constant. A high score means hand.
4. **Remove doubles.** When two accepted palm centers are closer than `min_distance` palm radii, keep only the higher score. (Comparing how much the boxes overlap wouldn't work: they are large, so two real hands near each other overlap a lot.)

What the SVM learns: each example is a point in a space with 1,764 axes. Training looks for the flat boundary that separates hands from non-hands with the **widest empty margin** on both sides. A wide margin leaves room for new hands that look a little different.

| Option | For | Against |
| --- | --- | --- |
| Rules about size and position | No training | Can't tell a fist from a face |
| **HOG + linear SVM (chosen)** | Both taught; very fast; the model is one list of weights | Only a flat boundary, so it needs varied examples |
| HOG + random forest (Class10, p. 52–59) | Can learn curved boundaries | Larger model; usually weaker on long lists of numbers |
| HOG + k-NN (Class10, p. 36) | Easiest to explain | Must compare with all the examples in every frame |

**Why the gray picture and not the mask?** In the lecture the gradients are taken from the mask (Class10, p. 14), to count fingers without depending on skin or wall. Here the question is different: on a mask, a fist and a face are both ovals, while the gray picture still shows the eyes and mouth. Stage [3] can use the mask as in the lecture.

## Params

| Name | Default | Range | Meaning |
| --- | --- | --- | --- |
| `threshold` | 0.0 | -3 to 3 | A place needs at least this score. 0 is the limit chosen in training |
| `min_distance` | 2.0 | 0–5 | Two places closer than this, in palm radii, count as the same hand |

The memory of [[2.5] roles](08-roles.md) needs weaker hands too, so `threshold` is the *low* limit; [2.5] asks for more before accepting a new hand.

The HOG sizes aren't params: changing them requires retraining.

## State & reset

No state between frames. The weights are loaded once, from `models/hand_check.npz`. If the file is missing or was made with other HOG sizes, the block reports an error.

## Failure modes & fallbacks

- **A face or an elbow is accepted:** raise `threshold`, then add such examples and retrain.
- **A real hand is rejected:** check that its box holds the whole hand. If it does, that pose, tilt or light is missing from the training data.
- **Fast motion blurs the edges:** the score drops for a moment, and [2.5] bridges short gaps.
- **Plan B, blue gloves:** retrain with gloved examples, or accept everything: with no other blue objects in view, color alone is enough.

## Debug view

- `hand_check.image`: a box on each hand, and none on the face.
- **A face is accepted:** read its score in `image` and raise `threshold` above it.
- **A hand has no box:** first check that it has one in `candidates.boxes`. Then lower `threshold` until its box appears; the score is written on it.
- `hand_check.cuts`: the whole hand must be inside its cut.
- Watch `hand_check.count`: 2 with both hands up, 0 with only the face in view.
- Record `hand_check.best_score` while showing a hand and then hiding it. There should be a clear gap between the two levels, and `threshold` goes inside it.

## Training

Done **once by the team**, never by the player, in two separate stages. The commands are in [training/hand_check](../../../training/hand_check/README.md).

```
A. Data preprocessing                                   B. Training
photos -> our pipeline -> labels -> labeled dataset  ->  k-fold, SVM, test -> models/hand_check.npz
```

Stage B reads only the labeled dataset, so training can be repeated quickly. Stage A runs again only if [1.2], [2.1]–[2.3] or the labeling rule change.

### Stage A: data preprocessing

1. **Get the photos** (`download`). One photo per person from [HaGRIDv2](../CLAUDE.md#hagridv2-main-candidate): about 300 for each of our 8 poses, 100 for each of the 17 other one-handed gestures, and `no_gesture`. Here the other gestures count as **hands**, because this block only answers "hand or not?". The 7 two-handed gestures are left out: touching hands become one shape. Only photos where the hand is at least 60 pixels wide at the live picture size are used, so that shrinking them in step 3 never needs enlarging.
2. **Divide by person.** Development photos come from HaGRID's `train` part, and final-test photos (a quarter as many) from its `test` part. Nobody is in both. The test photos aren't looked at until the final test.
3. **Run our own blocks** (`make_dataset`). Shrink each photo until its largest hand is as small as the player's at about 1.5 m: a palm radius of 11–20 pixels, random but always the same for a photo (the palm radius is about a third of the labeled box's shorter side). Then run [1.2] median and [2.1]–[2.3] with the live settings, and cut out every proposed place with the live code. So training sees what the live block sees. Only [1.3] steady is skipped, because it needs several frames.
4. **Label each place** by its palm center:

   | Palm center is | Label |
   | --- | --- |
   | inside a labeled hand box, in the middle 80% of its width and the lower 80% of its height, and `r` is 0.15–0.65 of the box's shorter side | hand |
   | outside all the labeled boxes, each enlarged by 10% | not hand |
   | anything else | skip it, because it is unclear |

   Faces, arms and furniture become "not hand" examples without any manual work. The *lower* part, because raised fingers fill the top of the box.

   > Why not compare the boxes by IoU (shared area divided by total area), as is common? Our box has room for open fingers, so around a fist it is several times larger than the labeled box. Good fists would be labeled "not hand".
5. **Save and check.** For each place, save the 64×64 cut, a wider cut (for rotating later without empty corners), the label, the person and the gesture. Look through the sample sheets, and count the hands that [2.3] never proposed: the SVM can't recover those.

**The labeled dataset** (HaGRIDv2, made 2026-12-30 with the default values of [1.2] and [2.1]–[2.3]):

| Part | People = photos | Hands | Not hands | Unclear, skipped |
| --- | --- | --- | --- | --- |
| Development | 4,260 | 3,577 | 19,746 | 742 |
| Final test | 1,226 | 1,009 | 5,862 | 224 |

212 more photos gave no places at all. How many hands were never proposed is in [[2.3] candidates](06-candidates.md#failure-modes--fallbacks).

### Stage B: training

Steps 1–5 use only the development part. Hands that don't gesture (resting or hanging down) are left out, because the player's hands are raised: that leaves 3,115 hands. The SVM is our own short solver (`training/hand_check/svm.py`, Newton's method). It solves the same problem as scikit-learn's `LinearSVC` and gave the same scores, but scikit-learn was far too slow and used too much memory on this many examples. HOG is our own code (`dip/blocks/hog.py`), because the installed OpenCV has none. Training and the live block call the **same functions**; otherwise the weights wouldn't fit.

1. **Add variety:** mirror, rotate up to ±40° (the left hand tilts while playing), and change the brightness.
2. **Choose `C` by 5-fold cross-validation** (Class10, p. 9). `C` says how strictly to punish mistakes: too high memorizes the examples, too low ignores them. Divide the people into 5 parts, train on 4, check on the 5th, and rotate. Try C = 0.001, 0.01, 0.1, 1, and keep the best average. All the examples of a person, and their altered copies, stay in the same part. Check on unaltered examples. Weight the two classes equally, since there are more non-hands.
3. **Learn from the mistakes, once.** Add altered copies of the places wrongly called "hand", and train again. Keep the new version only if cross-validation improves.
4. **Check the amount of data.** Train on 25%, 50% and 100%. If the score is still clearly rising, get more photos.
5. **Train the final model** on all the development examples. The limit that lets about 95% of the hands pass becomes score 0, so `threshold` = 0 is the limit chosen in training.
6. **Test once** on the held-out people (`test`), when the model is final, and report:
   - **Precision:** how many of the reported hands are real.
   - **Recall:** how many of the real hands are found, also **per pose**, to notice a weak one such as the fist.
   - Hands that [2.3] never proposed, counted separately.
7. **Judge it live.** The dataset score isn't the final result: try people and rooms that weren't used to build it.

### Results

5-fold cross-validation on the development people, 2026-12-30, with hands at the size of a player at about 1.5 m. **The final test hasn't been run:** it can be used only once, and this model will probably change.

| Hands that pass | Non-hands accepted |
| --- | --- |
| 95% (score 0) | 50% (the target was 5%) |
| 90% | 36% |
| 80% | 22% |
| 70% | 15% |

- **Best place in the picture:** in 75% of the photos with a proposed hand, the highest score is a hand (one of the best two: 90%).
- **More photos may help a little now:** 61% with a quarter of the people, 55% with half, 52% with all of them (first fold, 95% of the hands). It won't be enough to reach the target.

**Was retraining for the distance worth it?** Both recipes were tested on the same small examples of people they hadn't seen (average of 5 folds):

| Trained on | Non-hands accepted when 95% / 90% / 80% of the hands pass | Best place is a hand |
| --- | --- | --- |
| Hands close to the camera | 49% / 36% / 23% | 74% |
| **Hands at playing distance** | 49% / 35% / 22% | 75% |

Only a little: the best place improved in all 5 folds, but by 1.4 points on average. HOG sees every cut at the same size anyway.

**Found with the earlier, larger hands** and not repeated: 46% of the non-hands were accepted when 95% of the hands passed. `C` hardly mattered (46–47% for all four values), so 0.1 is kept. Learning from mistakes didn't help (48%), so it isn't used.

Quick experiments with the first skin range and the larger hands, on one fold and a third of the non-hands, so compare them only with each other. All at 95% of the hands:

| Change | Non-hands accepted |
| --- | --- |
| As built | 42% |
| Also counting resting hands | 51% |
| Cutting out the background with the skin mask | 52–54% |
| HOG of the mask instead of the gray picture | 62% |
| Tighter cuts (1.6–2.4 `r`) | 46–47% |
| Random forest instead of the linear SVM | 42% |

The HOG code was compared with a plain textbook version and gives the same numbers. So the limit is probably in what the cuts show: places from [2.3] aren't centered or sized the same way on every hand, and HOG is sensitive to that. This is a guess and hasn't been tested.

The lecturer allowed the HaGRIDv2 boxes as labels, although a neural detector made them (people then checked them). The MediaPipe landmarks aren't used at all.

## Tests

`tests/test_hand_detection.py`: HOG has its peak in the right direction for vertical and horizontal edges and doesn't change with contrast; computing several cuts together gives the same numbers as one by one; a small hand-made model accepts and rejects as expected, with the right boxes in each debug view; doubles leave the better one; a box partly outside the picture works; no places give no hands; a missing or old model gives a clear error.

`tests/test_training.py`: the labeling rule; a drawn photo becomes the right examples; label files that are cut off; the hand-size limit; photos are shrunk to playing distance; the SVM finds the widest margin and weights both classes equally; a person is in one fold only; altered copies stay centered.
