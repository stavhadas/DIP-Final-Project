# Training the hand / not hand classifier

Makes the model of [[2.4] hand_check](../../docs/002%20-%20Algo%20Pipeline/blocks/07-hand_check.md), once, by the team. The player never trains anything. The block's doc explains the algorithm and the choices.

```
A. Data preprocessing                                   B. Training
photos -> our pipeline -> labels -> labeled dataset  ->  k-fold, SVM, test -> models/hand_check.npz
```

Run everything from the repository folder. `--help` explains the options of each command.

## Stage A: data preprocessing

```powershell
.\.venv\Scripts\python.exe -m training.hand_check.download        # photos -> data/hagrid
.\.venv\Scripts\python.exe -m training.hand_check.make_dataset    # -> data/hand_check
```

- `download` takes one photo per person from [HaGRIDv2](https://github.com/hukenovs/hagrid). It reads only the chosen photos from the 119 GB archive, and continues where it stopped if you run it again.
- `make_dataset` shrinks each photo until its largest hand is as small as the player's at about 1.5 m (a palm radius of 11–20 pixels). Then it runs them through [1.2] median and [2.1]–[2.3] with the live settings, and labels each proposed place. If `configs/air_synth.yaml` exists, its settings are used, as in the app.
- Look at `sheet_hands.png`, `sheet_not_hands.png` and `sheet_unclear.png` in `data/hand_check/` before training. They show development photos only.

Run `make_dataset` again whenever [1.2], [2.1], [2.2] or [2.3] change, and then train again.

## Stage B: training

```powershell
.\.venv\Scripts\python.exe -m training.hand_check.train --c 0.1 --no-hard-negatives   # as the current model: 5-fold cross-validation, then models/hand_check.npz
.\.venv\Scripts\python.exe -m training.hand_check.test     # the final test: ONCE, when the model is final
```

- Without these options, `train` also tries other values of `C` and learning from mistakes. Neither helped before. It takes a few minutes and uses only the development people. It needs no extra packages: `svm.py` is our own solver.
- `test` uses the people the training never saw. If you change the model because of its result, those photos are no longer a fair test. **Not run yet.**

The photos show real people. `data/` is ignored by git, and it must stay that way.
