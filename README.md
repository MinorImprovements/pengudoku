# Pengudoku

Plays *Pengudoku* (`gg.dolly.pengudoku`) over adb: reads the board off the screen, solves it,
places the penguins.

Verified on a Galaxy S24+ against boards of 4x4 through 10x10, with no configuration between
them. The 9x9 and 10x10 boards were not anticipated - two runs of fifty levels turned up twenty
of them and the reader took them without a change, which is the measured-geometry approach
earning its keep.

## The game

It is the *Queens* puzzle with penguins, and it states its own rules on a banner above the board:

```
1 Penguin Per Color
1 Penguin Per Column And Row
Penguins Cannot Touch
```

An N x N board carries N colour regions and takes N penguins: one per region, one per row, one
per column, and none of them adjacent - including diagonally, which is the rule that makes these
boards interesting rather than mechanical. Some boards start with a penguin already placed.

A **single tap** marks a cell excluded, which is the player's own pencil mark. A **double-tap**
places a penguin. The driver only ever double-taps.

## How it reads a board

Nothing assumes a size. The grid's dimensions, position and pitch are all measured, because the
game grows the board as the levels go on - it went 4x4, 5x5, 6x6, 7x7, 8x8 within ten levels -
and a reader that knows "five by five" has a shelf life of about a minute.

1. **Find cell-shaped blobs**: rounded squares of flat colour, 5% to 32% of the screen width,
   square to within 22%, and at least 70% solid.
2. **Keep the ones that agree on size.** The board is the largest group that does.
3. **Keep only the evenly spaced ones.** This is the step that keeps the chrome out, and it is
   not optional: the undo and pause buttons are rounded squares of flat colour measuring 136x144,
   which on a 6x6 board is exactly a cell's size. They pass every test about shape and colour,
   and they added a phantom seventh row 656 pixels above the real first one - the reader reported
   a `7x6` board and refused to play it. What they cannot fake is standing one pitch from the
   grid.
4. **Build a lattice** from the surviving rows and columns, and read each cell from it.

Geometry comes from the pixels and colours come from the lattice, in that order. A cell with a
penguin on it is a cell whose middle is a cartoon bird, so its blob is broken and its centre is
unreadable; finding the grid first and then asking each lattice point for the colour **around its
edge** is what survives that. A penguin is detected by the same patch having both near-black and
near-white in it, which nothing else on the board does.

The reader also corrected a mistake made by eye: counting the first level's colours off a
screenshot by looking gave four, and there are five. Two of the regions are pinks a shade apart.

## How it handles advertisements

Most of this driver is about advertisements, for a reason worth writing down. Tapping a cell
during the tutorial threw an interstitial which launched **TikTok's account-signup flow and asked
for a birthdate**. A driver that keeps tapping coordinates while that is on screen is typing into
somebody else's signup form.

So the rule is stronger than "avoid the ad button". **Every tap must name the thing it is aimed
at**, and the only things with names are:

- the middle of a cell of a board that has actually been found in the pixels,
- a menu button that has actually been found in the pixels,
- a close button that has actually been found in the pixels,
- the Back key.

There is no fallback that taps a remembered coordinate, because a remembered coordinate is
exactly what becomes dangerous the moment the screen is not what it was.

Three independent layers, each of which caught something real:

- **The package check.** If the foreground app is not the game: Back, up to three times, then
  force-stop the intruder and relaunch. TikTok needed exactly that - four Back presses did not
  shift it off its splash screen.

- **The activity check.** This one is easy to miss. The adverts run *inside the game's own
  package*:

  ```
  gg.dolly.pengudoku/com.fyber.inneractive.sdk.activities.InneractiveFullscreenAdActivity
  gg.dolly.pengudoku/com.google.android.gms.ads.AdActivity
  ```

  so a check on the package name alone reports the game as happily in front while a full-screen
  advert for a strategy game is on the glass. Being a Unity game, the real thing runs in a
  `UnityPlayerActivity` and every advert SDK brings its own activity, which is what parts them.

- **The board check.** Cell taps happen only when a board was found. On the TikTok form, on the
  interstitial and on the menu, `read_board` returns `None`, so there is nothing to tap even if
  both checks above were wrong.

**Back before the X.** When an advert is up the driver presses Back first and only looks for a
close button if Back fails. That order is the other way round from how it was first written, and
the log is why: tapping an X at (672,548) on an AdMob interstitial is what launched TikTok in the
first place. Whether that X was mis-detected or was a decoy - the sort that opens the store
instead of closing the advert - Back can do neither, so Back is the plan and the X is the
fallback.

**The close button is found by its cross, not its colour.** The first version looked for a red
square, borrowed from another driver. The advert that turned up has a near-black X - measured
(33,31,20) with a white cross on it - and its dark chip merges with the advert's own black
letterboxing, so keying on the chip failed too. What works is the white cross itself: a 32x32
near-white blob, square, in the top right, with a dark surround. The surround is what tells it
from the game's own pause button, which is also a small white glyph in that corner but sits on
pale blue.

**Adverts arrive on a timer, not on finishing a board**, so one can appear between the second and
third penguin of a four-penguin answer. The screen is therefore re-checked before *every* tap,
not once per board. Giving up half-way needs no repair: the penguins already placed are read back
as givens on the next pass and the solver builds the rest of the answer around them - the same
givens logic added for boards that start with a penguin, doing a second job for free.

## Counting promotions

`play.py 200 --ranks 2` plays until the rank has gone up twice. The rank is **read off the
progress bar, not off the rank number**, and the number was tried first:

- The badge's digit sampled on an 8x8 grid is sub-pixel sensitive, and the badge does not render
  identically on every screen. The *same* rank 6 digit reads as two bitmaps one bit apart -
  `0011110...` on a level-complete sheet against `0001110...` on the home menu. The rule "believe
  a change only when two frames running agree" does not rescue it either, because the difference
  belongs to which screen is up rather than to a momentary wobble, so consecutive frames of the
  same screen agree perfectly. It declared a promotion twice in a hundred levels and the run
  stopped two ranks short, claiming rank 8 while the phone was on rank 6.
- A digit's bitmap also says nothing about *which way* the rank moved, so a misread counts as
  progress exactly as readily as progress does.

The bar says both things plainly. Within a rank it only climbs, by about half a point per level;
on promotion it wraps - 91.7% to 0.3% on the one real rank-up captured. A fall of 25 points is a
hundred times the reading noise and cannot be anything else. Two readings must agree, because a
frame caught while the menu animates in can measure a partial bar; erring there costs an
unnoticed promotion and some extra levels, which is the safe direction to fail.

Both frames of the false positive and both sides of the real wrap are kept as fixtures, and
replaying the two recorded runs through the tracker gives one promotion where there was one and
none where the old code claimed two.

## Solving

Backtracking over regions, fewest cells first. That is the whole strategy and it is ample at
these sizes.

Penguins already on the board are **givens, not suggestions**. The solver originally ignored them
and happened to agree on the first two boards, which is the kind of luck that hides a bug until
the day it costs a wrong tap. A board whose existing penguins already break the rules is refused
rather than repaired, because that means the *reading* is wrong and tapping is the last thing to
do about it.

## Layout

```
board.py              Reading a board off a screenshot, and solving it. No device, no adb.
play.py               The driver: adb, advert handling, placing penguins, counting promotions.
progress.py           Measuring the rank progress bar.
test_pengudoku.py     34 tests against real screenshots. No device needed, and they fail if a
                      test tries to touch the phone.
pengu_screens/        The frames, named for what is in them - including both adverts.
```

## Using it

```bash
python3 -I play.py 10                # play up to 10 levels
python3 -I play.py 10 /tmp/frames    # and keep a frame of every screen it read
python3 -I play.py --ranks 2 700     # play until the rank has gone up twice, 700 levels at most
python3 -I progress.py frame.png     # how full the rank bar is on a frame
python3 -I test_pengudoku.py         # the tests
```

One driver at a time, by flock on `/tmp/pengudoku.lock`.

## Known limitations

- **The tutorial is not understood.** On a tutorial board the game only accepts a tap on the cell
  it is pointing at, and the driver will try to play the whole board. It gets away with it
  because the tutorial only runs on level 1.
- **A level-complete screen is not recognised as such.** The driver gets to the next level by
  finding the menu's button, which works, but it cannot tell "well done" from any other screen
  without a board on it.
- **Only `gg.dolly.pengudoku`.** There are at least eight apps called some variant of Pengudoku
  from different developers; this reads the one that is installed.
- **The adverts are only as handled as the ones that have been seen.** Two kinds have been
  captured and are kept as fixtures. The design is meant to fail safe on a third - nothing
  unidentified gets tapped - but that is a claim about the design, not a measurement.
