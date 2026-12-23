# Air Synth – A Webcam Instrument Played in the Air

Preliminary report, Digital Image Processing final project

## Students

| | Full name | ID |
| --- | --- | --- |
| Student 1 | Guy Eisen | 314939158 |
| Student 2 | Shelly Schwabe | 322635004 |
| Student 3 | Tomer Benveniste | 207961954 |
| Student 4 | Stav Hadas | 206538324 |

## Short description

Air Synth is a musical instrument played in the air, in front of a webcam. The player wears two blue gloves. The right hand picks the note (Do, Re, Mi, Fa, Sol, La, Ti), and the left hand sets how high and how loud it sounds.

The player can play freely or choose a song. In a song, notes fall toward a line on the screen, the player plays each one as it arrives, and the game keeps score. No musical knowledge is needed: a short tutorial teaches the hand poses before each song.

![The player in front of the computer, wearing the two blue gloves](images/01-setup.jpg)

*Figure 1: The planned setup.*

## How it is played

The camera view is mirrored.

**Right hand: which note**

| Pose | Note |
| --- | --- |
| 1 finger | Do |
| 2 fingers | Re |
| 3 fingers | Mi |
| 4 fingers | Fa |
| 5 fingers | Sol |
| "L" (thumb + index finger) | La |
| "Shaka" (thumb + pinky) | Ti |
| Fist | Silence |

The note sounds for as long as the pose is held.

![The eight right-hand poses](images/03-right-hand-poses.jpg)

*Figure 2: The right-hand poses.*

**Left hand: how high and how loud**

| Movement | Effect |
| --- | --- |
| Tilt left / upright / tilt right | Low / middle / high version of the note |
| Lower / raise the hand | Quieter / louder |

![The left hand tilted left, upright and tilted right](images/04-left-hand-tilt.jpg)

*Figure 3: Left-hand tilt sets low, middle or high.*

![The left hand held low and held high](images/05-left-hand-height.jpg)

*Figure 4: Left-hand height sets the loudness.*

**Menu:** the player swipes a hand to browse the songs and holds it still to choose one.

## General plan of the system

Camera → find the gloves → read each hand → note and loudness → sound and game

| Part | What it does |
| --- | --- |
| Camera input | Captures the player and mirrors the picture |
| Glove detection | Finds the two blue gloves and separates them from the background |
| Right-hand recognition | Recognizes which note pose the hand is holding |
| Left-hand measurement | Measures the tilt and height of the hand |
| Menu gestures | Recognizes a swipe and a still hold |
| Sound | Plays the chosen note while the pose is held |
| Game and display | Shows the camera view with the menu, tutorial, falling notes and score drawn over it |

### Glove detection

The gloves are blue so that they stand out from the skin and the rest of the scene.

![Camera view with both gloved hands raised](images/02-player-view.jpg)

*Figure 5: The camera view, with one hand in each half of the picture.*

![Blue channel of the same picture, with the gloves bright](images/06-blue-channel.png)

*Figure 6: The blue channel of the same picture. The gloves appear bright.*

### Planned song screen

The camera view fills the screen, and the game is drawn over it. Each note has its own lane, and the player makes the matching pose when a tile reaches the hit line.

![Mockup of the song screen: falling notes, score and hand overlays over the camera view](images/07-song-screen-mockup.jpg)

*Figure 7: Mockup of the planned song screen.*

## Number of cameras

**One** camera: a standard PC webcam facing the player, with both hands in view.

## Workload division

| Student | Responsibility |
| --- | --- |
| Guy Eisen | Camera input and glove detection |
| Shelly Schwabe | Right-hand note recognition |
| Tomer Benveniste | Left-hand tilt and height, and the menu gestures (swipe and hold) |
| Stav Hadas | Sound, game screens, songs and scoring |
| All | Integration, testing, final report and presentation |
