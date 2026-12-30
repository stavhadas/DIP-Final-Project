# CLAUDE.md – Algo Pipeline

## Available datasets

Public datasets that can help build the Air Synth pipeline (surveyed 2026-12-30). A selection of HaGRIDv2 is downloaded by `training/hand_check`; the others haven't been tried. Stage 1 uses bare hands, so these datasets fit directly.

| Stage | Use a dataset? |
| --- | --- |
| [2] hand_detection | **Yes, HaGRIDv2**, to train the hand / not hand classifier ([recipe](blocks/07-hand_check.md#training)). HGR and UCI Skin only for the fallback of [2.1] ([recipe](blocks/04-skin.md#training-fallback-only)) |
| [3] right_hand | Yes, HaGRIDv2, if the chosen method learns from examples |
| [4] left_hand | Not needed: it measures tilt and height |

### HaGRIDv2 (main candidate)

[Repository](https://github.com/hukenovs/hagrid) · [paper](https://arxiv.org/abs/2412.01508) · license: a variant of CC BY-SA 4.0 (read the repository's license file before redistributing anything)

- About 1.09M RGB images of about 66,000 people, mostly indoors in varied light, 0.5–4 m from the camera.
- Labels per hand: bounding box `[x, y, width, height]` (top-left corner, normalized to 0–1), gesture name and 21 landmarks. Each image has a `user_id`. All hands are boxed, also those that don't gesture (`no_gesture`). **No masks.**
- The boxes were made by a neural detector (YOLOv10x) and moderated by people. Those of the original HaGRID (v1) were made by hand. The lecturer allowed using the v2 boxes as labels.
- All 8 right-hand poses exist (checked against the repository's gesture chart):

| Our pose | HaGRIDv2 class |
| --- | --- |
| Do (1 finger) | `one` |
| Re (2 fingers) | `two_up` (fingers together), `peace` (apart) |
| Mi (3 fingers) | `three` (not `three2` or `three3`, which use other fingers) |
| Fa (4 fingers) | `four` |
| Sol (5 fingers) | `palm` |
| La ("L") | `thumb_index` (`thumb_index2` is the two-handed version) |
| Ti ("shaka") | `call` |
| Silence | `fist` |
| Unclear | `no_gesture`, and other gestures such as `ok`, `rock`, `grabbing` |

**Limits**
- There are no masks, so stage [3] must make them with our own stage [2], including the wrist cut. How cleanly this works is untested.
- For stage [3], train on features of the mask's shape, not on skin color. Stage [2] uses the gray picture, for the reason in [its doc](blocks/07-hand_check.md#algorithm).
- The chart shows `three` and `four` with the fingers apart. If the player may hold them together, we need our own examples.
- Images may show either hand. Mirror left hands so that all examples look like a right hand.

**Download**
- Don't download it whole: the 512px version is 119 GB, and the full-size archives are mostly 40–50 GB per gesture. The annotations are about 0.7 GB.
- `training/hand_check/download.py` reads only the chosen photos out of the 512px archive, with HTTP range requests. Reuse it for stage [3].
- Choose photos where the hand is large enough: many people stand far from the camera. Then shrink them to our playing distance (`playing_scale` in `training/hand_check/common.py`): palms of 11–20 pixels, for a player at about 1.5 m.

### HGR (small, with masks)

[Page](https://sun.aei.polsl.pl/~mkawulok/gestures/) · free for research, non-commercial use

- 1,558 images of sign-language gestures, with skin masks and hand feature points (including the wrist). The series have 12 (HGR1), 3 (HGR2A) and 18 (HGR2B) people.
- Useful for checking skin segmentation, and for the learned color table of [2.1]. The HGR2B backgrounds are plain green, unlike real rooms. Which of our poses it covers hasn't been checked.

### UCI Skin Segmentation (pixels only)

[Page](https://archive.ics.uci.edu/dataset/229/skin+segmentation) · CC BY 4.0

- 50,859 skin and 194,198 non-skin pixels, as B, G, R values. The skin comes from faces of different ages, skin tones and genders.
- No images and no person ids, so it can train the learned color table of [2.1] but can't test it fairly. The page doesn't say which label means skin, so check that first.

### HANDS (possible second test)

[Page](https://data.mendeley.com/datasets/ndrczc35bt/2) · CC BY 4.0

- 5 people, 29 gesture classes (both hands, front and back), 960×540, with hand boxes. A different camera than HaGRID, so it would show whether a classifier only learned HaGRID's style.
- The site blocks scripts, so it must be downloaded in a browser: `SubjectN.zip` (about 1.4 GB each) and `SubjectN.txt`. Not done yet.

### Others (not checked in depth)

- **Oxford Hands:** taken offline for a privacy review. Don't use copies of it.
- **OUHANDS:** 10 gestures, 23 people, with segmentation masks. The gesture list and download link still need checking.
- **Roboflow blue gloves (plan B only):** [Finding_Gloves_v2](https://universe.roboflow.com/workshop-l16o9/finding_gloves_v2) (detection) and [Gloves_cls](https://universe.roboflow.com/workshop-l16o9/gloves_cls) (classification) have a `Blue_glove` class. They have no pose labels, and their quality is unknown.

## Rules for using a dataset

- **No neural networks.** Don't use the pretrained models that come with HaGRID. Its landmarks were made by MediaPipe, also a neural network: ask the lecturer before using them, even for preparing data.
- **Split by person** (`user_id`), never by image, including inside cross-validation. Otherwise the score only shows that it works on people it has already seen.
- **A dataset score is not the final result.** Judge it live with the webcam, on people who weren't used to build it.
- **The player never trains the system.** Training happens once, during development, and the app ships with the trained model.
- **Keep images out of git.** They are large and show real people. Commit only the scripts and the trained model.
- **Document it:** when a block uses a dataset, name the dataset, classes and number of images in the block's doc.
