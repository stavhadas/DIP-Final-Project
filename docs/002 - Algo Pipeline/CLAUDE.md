# CLAUDE.md – Algo Pipeline

## Available datasets

Public datasets that can help build the Air Synth pipeline (surveyed 2026-12-30). None has been downloaded or tried yet. No dataset was found with our poses in blue gloves.

| Stage | Use a dataset? |
| --- | --- |
| [2] glove_detection | Not needed: blue is found by color, with no training |
| [3] right_hand | Yes, HaGRIDv2, if the chosen method learns from examples |
| [4] left_hand | Not needed: it measures tilt and height |
| Advanced (no gloves) | Yes: HaGRIDv2 for finding hands, HGR for skin masks |

### HaGRIDv2 (main candidate)

[Repository](https://github.com/hukenovs/hagrid) · [paper](https://arxiv.org/abs/2412.01508) · license: a variant of CC BY-SA 4.0 (read the repository's license file before redistributing anything)

- About 1.09M RGB images of about 66,000 people, mostly indoors in varied light, 0.5–4 m from the camera.
- Labels per hand: bounding box `[x, y, width, height]` (top-left corner, normalized to 0–1), gesture name and 21 landmarks. Each image has a `user_id`. **No masks.**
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
- The hands are bare. To resemble our glove masks, the skin inside each box must be segmented and cut at the wrist. How cleanly this works is untested, and is the main risk.
- Train on features of the mask's shape, not on skin color or texture, which don't carry over to gloves.
- The chart shows `three` and `four` with the fingers apart. If the player may hold them together, we need our own examples.
- Images may show either hand. Mirror left hands so that all examples look like a right hand.

**Download**
- Don't download it whole: the 512px version is 119 GB, and the full-size archives are mostly 40–50 GB per gesture. The annotations are about 0.7 GB.
- The server accepts HTTP range requests, so it should be possible to extract only chosen images from the zip (not tried yet). Links are in the repository's README.
- Suggested start: about 300 images per pose, each from a different person.

### HGR (small, with masks)

[Page](https://sun.aei.polsl.pl/~mkawulok/gestures/) · free for research, non-commercial use

- About 1,550 images of sign-language gestures, with skin masks and hand feature points. The series have 12 (HGR1), 3 (HGR2A) and 18 (HGR2B) people.
- Useful for checking skin segmentation. Which of our poses it covers hasn't been checked.

### Others (not checked in depth)

- **OUHANDS:** 10 gestures, 23 people, with segmentation masks. The gesture list and download link still need checking.
- **Roboflow blue gloves:** [Finding_Gloves_v2](https://universe.roboflow.com/workshop-l16o9/finding_gloves_v2) (detection) and [Gloves_cls](https://universe.roboflow.com/workshop-l16o9/gloves_cls) (classification) have a `Blue_glove` class. They have no pose labels, and their quality is unknown.

## Rules for using a dataset

- **No neural networks.** Don't use the pretrained models that come with HaGRID. Its landmarks were made by MediaPipe, also a neural network: ask the lecturer before using them, even for preparing data.
- **Split by person** (`user_id`), never by image, including inside cross-validation. Otherwise the score only shows that it works on people it has already seen.
- **A dataset score is not the final result.** Add a short gloved recording from the team during development, then judge live with the webcam, on people who weren't used to build it.
- **The player never trains the system.** Training happens once, during development, and the app ships with the trained model.
- **Keep images out of git.** They are large and show real people. Commit only the scripts and the trained model.
- **Document it:** when a block uses a dataset, name the dataset, classes and number of images in the block's doc.
