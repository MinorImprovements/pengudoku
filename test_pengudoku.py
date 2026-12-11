#!/usr/bin/env python3
"""Tests for reading and solving Pengudoku boards.

    python3 -I test_pengudoku.py

No device needed. Screen reading is checked against real screenshots in pengu_screens/, and the
tests fail if anything tries to touch the phone.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board as B  # noqa: E402
import play  # noqa: E402

FAILS: list[str] = []
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pengu_screens")


def check(name: str, got, want) -> None:
    if got != want:
        FAILS.append(f"{name}: got {got!r}, wanted {want!r}")


def shot(name: str):
    from PIL import Image

    path = os.path.join(SHOTS, name + ".png")
    if not os.path.exists(path):
        FAILS.append(f"missing screenshot {name}.png")
        return None
    return Image.open(path).convert("RGB")


def verify(bd, solution) -> list[str]:
    """Checks a solution against the three rules the game states, independently of the solver.

    Written out separately on purpose. The solver and the checker agreeing is worth something
    only if they are not the same code - a solver that enforces a rule it invented would
    otherwise validate itself.
    """
    if solution is None:
        return ["no solution"]
    errs = []
    if len(solution) != bd.region_count:
        errs.append(f"{len(solution)} penguins for {bd.region_count} colours")
    if len({r for r, _ in solution}) != len(solution):
        errs.append("two penguins share a row")
    if len({c for _, c in solution}) != len(solution):
        errs.append("two penguins share a column")
    if len({bd.regions[r][c] for r, c in solution}) != len(solution):
        errs.append("two penguins share a colour")
    for i, (r, c) in enumerate(solution):
        for r2, c2 in solution[i + 1:]:
            if abs(r - r2) <= 1 and abs(c - c2) <= 1:
                errs.append(f"{(r, c)} touches {(r2, c2)}")
    for p in sorted(bd.penguins):
        if p not in solution:
            errs.append(f"ignores the penguin already placed at {p}")
    return errs


# ---------------------------------------------------------------- reading


def test_reads_a_four_by_four() -> None:
    im = shot("lvl2-4x4-one-placed")
    if not im:
        return
    bd = B.read_board(im)
    if bd is None:
        FAILS.append("4x4: no board found")
        return
    check("4x4 rows", bd.rows, 4)
    check("4x4 cols", bd.cols, 4)
    check("4x4 colours", bd.region_count, 4)
    check("4x4 regions", str(bd), "AaBB/CABB/CDDD/CDDD")
    check("4x4 penguin", sorted(bd.penguins), [(0, 1)])
    check("4x4 all legible", bd.unreadable(), [])


def test_reads_a_five_by_five() -> None:
    """A different size, read with no configuration change - which is the whole point.

    This board also corrected a miscount by eye: counting its colours off the screenshot by
    looking gave four, and there are five. Two of the regions are pinks a shade apart.
    """
    im = shot("lvl1-5x5-tutorial")
    if not im:
        return
    bd = B.read_board(im)
    if bd is None:
        FAILS.append("5x5: no board found")
        return
    check("5x5 rows", bd.rows, 5)
    check("5x5 cols", bd.cols, 5)
    check("5x5 colours", bd.region_count, 5)
    check("5x5 penguin", sorted(bd.penguins), [(0, 2)])
    check("5x5 all legible", bd.unreadable(), [])


def test_one_colour_per_row() -> None:
    """Every board seen has as many colours as it has rows, and the driver relies on it."""
    for name in ("lvl2-4x4-one-placed", "lvl1-5x5-tutorial", "lvl-6x6-with-chrome"):
        im = shot(name)
        if im:
            bd = B.read_board(im)
            if bd and bd.region_count != bd.rows:
                FAILS.append(f"{name}: {bd.region_count} colours for {bd.rows} rows")


def test_chrome_is_not_mistaken_for_a_row() -> None:
    """The undo and pause buttons are rounded squares of flat colour, 136x144.

    On a six-by-six board that is exactly a cell's size, so they pass every test about shape and
    colour and added a phantom seventh row 656 pixels above the real first one - the reader
    reported a 7x6 board and refused to play it. What they cannot fake is standing one pitch away
    from the rest of the grid, which is what the evenly-spaced filter checks.
    """
    im = shot("lvl-6x6-with-chrome")
    if not im:
        return
    bd = B.read_board(im)
    if bd is None:
        FAILS.append("6x6: no board found")
        return
    check("6x6 rows", bd.rows, 6)
    check("6x6 cols", bd.cols, 6)
    check("6x6 square", bd.rows == bd.cols, True)
    check("6x6 all legible", bd.unreadable(), [])


def test_a_ten_by_ten_survives_a_stray_column() -> None:
    """A real 10x10 board was thrown away by reporting it as 6x10.

    A stray column centre at 608 landed between the real 586 and 679 - the rules banner's little
    diagrams are 58px squares, close enough to a 74px cell to slip through the size filter. The
    lattice was then found as "the longest unbroken run" and stopped dead at the interloper, six
    columns into a ten-column board. Fitting a pitch progression steps over it instead.
    """
    im = shot("lvl-10x10")
    if not im:
        return
    bd = B.read_board(im)
    if bd is None:
        FAILS.append("10x10: no board found")
        return
    check("10x10 rows", bd.rows, 10)
    check("10x10 cols", bd.cols, 10)
    check("10x10 colours", bd.region_count, 10)
    check("10x10 all legible", bd.unreadable(), [])
    errs = verify(bd, B.solve(bd))
    if errs:
        FAILS.append("10x10: " + "; ".join(errs))


def test_sizes_seen_so_far() -> None:
    """Four different board sizes read with no configuration between them."""
    sizes = []
    for name in ("lvl2-4x4-one-placed", "lvl1-5x5-tutorial", "lvl-6x6-with-chrome", "lvl-10x10"):
        im = shot(name)
        if im:
            bd = B.read_board(im)
            sizes.append(bd.rows if bd else None)
    check("4, 5, 6 and 10 all read", sizes, [4, 5, 6, 10])


def test_a_non_square_lattice_is_refused() -> None:
    """A board is square, so a lattice that is not one is a misreading.

    It has to be square: one penguin per row and one per column with as many colours as rows
    only works when those counts agree, and every board seen from 4x4 to 9x9 is square. A run
    ended with the reader insisting on a "4x3 board, 3 cells unreadable" and waiting for it to
    become legible, which it never would.
    """
    for name in ("home-menu", "tiktok-signup-ad", "interstitial-lords-mobile",
                 "in-level-title-in-the-rank-band"):
        im = shot(name)
        if im:
            bd = B.read_board(im)
            if bd is not None and bd.rows != bd.cols:
                FAILS.append(f"{name}: accepted a {bd.rows}x{bd.cols} lattice as a board")
    # And the real boards are all square, so the rule costs nothing.
    for name in ("lvl2-4x4-one-placed", "lvl1-5x5-tutorial", "lvl-6x6-with-chrome"):
        im = shot(name)
        if im:
            bd = B.read_board(im)
            if bd is None:
                FAILS.append(f"{name}: the squareness rule threw away a real board")


def test_a_win_dialog_is_not_a_board() -> None:
    """A finished level puts a YOU WIN sheet over the board, leaving its edges showing.

    The reader found those exposed cells, built a 4x4 lattice from them, and then waited forever
    for four cells it could not see to become legible. The run stopped having played one level.
    So a dialog is looked for before a board is read, and the board behind one is left alone.
    """
    im = shot("you-win-dialog-over-a-board")
    if not im:
        return
    if play.dialog_panel(im) is None:
        FAILS.append("win dialog: not detected")
    go = play.menu_button(im)
    if go is None or abs(go[0] - 540) > 40 or abs(go[1] - 1512) > 40:
        FAILS.append(f"win dialog: CONTINUE at {go}, wanted near (540, 1512)")


def test_the_board_tray_is_not_a_dialog() -> None:
    """The board sits on a white tray *larger* than the dialog - 960x956 against 688x704.

    So size cannot separate them and solidity has to: the YOU WIN sheet is 0.51 solid white, the
    board trays 0.19 to 0.24, and the home menu's panel 0.29.
    """
    for name in ("lvl2-4x4-one-placed", "lvl-6x6-with-chrome", "lvl1-5x5-tutorial", "home-menu"):
        im = shot(name)
        if im:
            check(f"no dialog on {name}", play.dialog_panel(im), None)


def test_no_board_where_there_is_none() -> None:
    """A menu is not a board, and neither is somebody else's signup form.

    This is the test that matters most for safety. read_board returning None is what stops the
    driver tapping cell coordinates at a screen that has no cells.
    """
    for name in ("home-menu", "tiktok-signup-ad"):
        im = shot(name)
        if im:
            check(f"no board on {name}", B.read_board(im), None)


# ---------------------------------------------------------------- solving


def test_solutions_obey_the_rules() -> None:
    for name in ("lvl2-4x4-one-placed", "lvl1-5x5-tutorial", "lvl-6x6-with-chrome"):
        im = shot(name)
        if not im:
            continue
        bd = B.read_board(im)
        if bd is None:
            FAILS.append(f"{name}: no board found")
            continue
        errs = verify(bd, B.solve(bd))
        if errs:
            FAILS.append(f"{name}: " + "; ".join(errs))


def solvable_board(n: int, penguins=frozenset()):
    """A board of any size with a guaranteed answer, built back to front.

    A valid placement is chosen first and every remaining cell is then given to its nearest
    chosen cell, so each region contains exactly one of them. That makes the answer known by
    construction, which is what a test of a solver needs - an arbitrary-looking layout is just as
    likely to be impossible, and telling those two cases apart by eye is how the first version of
    these tests went wrong.

    The columns are the odd ones then the even ones, which keeps consecutive rows at least two
    columns apart and so satisfies "penguins cannot touch" for every n from four up. The obvious
    even-then-odd order does not: at n=4 it puts rows 1 and 2 diagonally adjacent.
    """
    cols = [c for c in range(n) if c % 2] + [c for c in range(n) if not c % 2]
    picks = [(r, cols[r]) for r in range(n)]
    regions: list[list[int | None]] = [[None] * n for _ in range(n)]
    for i, (r, c) in enumerate(picks):
        regions[r][c] = i
    for r in range(n):
        for c in range(n):
            if regions[r][c] is None:
                regions[r][c] = min(
                    range(n), key=lambda k: abs(picks[k][0] - r) + abs(picks[k][1] - c)
                )
    bd = B.Board(
        rows=n, cols=n, regions=regions, penguins=set(penguins),
        centres={(r, c): (c, r) for r in range(n) for c in range(n)}, side=100,
    )
    return bd, picks


def test_the_generated_fixtures_are_sound() -> None:
    """The construction above must really satisfy the rules, or every test using it is noise."""
    for n in range(4, 11):
        _bd, picks = solvable_board(n)
        for i, (r, c) in enumerate(picks):
            for r2, c2 in picks[i + 1:]:
                if abs(r - r2) <= 1 and abs(c - c2) <= 1:
                    FAILS.append(f"fixture {n}x{n}: {(r, c)} touches {(r2, c2)}")
        if len({c for _, c in picks}) != n:
            FAILS.append(f"fixture {n}x{n}: columns repeat")


def test_placed_penguins_are_givens() -> None:
    """A penguin already on the board constrains the answer; it is not a suggestion.

    The solver originally ignored them and happened to agree on the first two real boards, which
    is the kind of luck that hides a bug until the day it costs a wrong tap.
    """
    for n in (4, 5, 6, 7):
        _bd, picks = solvable_board(n)
        given = picks[n // 2]
        bd, _ = solvable_board(n, penguins={given})
        sol = B.solve(bd)
        if sol is None:
            FAILS.append(f"givens {n}x{n}: no solution found")
            continue
        if given not in sol:
            FAILS.append(f"givens {n}x{n}: solution {sol} drops the penguin at {given}")
        errs = verify(bd, sol)
        if errs:
            FAILS.append(f"givens {n}x{n}: " + "; ".join(errs))


def test_a_contradictory_board_is_refused() -> None:
    """Two penguins already sharing a row means the reading is wrong. Refuse, do not repair."""
    bd = B.Board(
        rows=4, cols=4,
        regions=[[0, 0, 1, 1], [2, 0, 1, 1], [2, 3, 3, 3], [2, 3, 3, 3]],
        penguins={(0, 0), (0, 2)},
        centres={(r, c): (c, r) for r in range(4) for c in range(4)},
        side=100,
    )
    check("contradictory board refused", B.solve(bd), None)


def test_the_touching_rule_is_enforced() -> None:
    """A board whose only row/column answer needs two penguins adjacent has no answer.

    Two regions split left and right down a 2x2: the only way to take one from each without
    sharing a row or column puts them diagonally adjacent, which the game forbids.
    """
    bd = B.Board(
        rows=2, cols=2,
        regions=[[0, 1], [0, 1]],
        penguins=set(),
        centres={(r, c): (c, r) for r in range(2) for c in range(2)},
        side=100,
    )
    check("touching refused", B.solve(bd), None)
    # And allowed, if the rule is turned off - so the test is about the rule, not about the board
    # being impossible for some other reason.
    if B.solve(bd, touching_allowed=True) is None:
        FAILS.append("touching: board is impossible even with the rule off")


def test_solves_bigger_boards() -> None:
    """Sizes the game has not shown yet, so the solver is not quietly tuned to small ones."""
    for n in range(4, 13):
        bd, picks = solvable_board(n)
        sol = B.solve(bd)
        errs = verify(bd, sol)
        if errs:
            FAILS.append(f"{n}x{n}: " + "; ".join(errs))


def test_diagonal_stripes_are_impossible_on_even_boards() -> None:
    """A board of diagonal stripes has an answer only when it has an odd number of rows.

    This was the first attempt at a fixture for the test above, and it failed at 6, 8 and 10
    while passing at 7 and 9. The solver was right and the fixture was wrong: taking one cell per
    anti-diagonal with one per row and one per column is a complete mapping of the integers
    modulo n, and those exist only for odd n. Kept as a test, because it is a case where the
    correct answer is "no answer" and a solver that invents one would pass everything else here.
    """
    for n in (4, 6, 8, 10):
        regions = [[(r + c) % n for c in range(n)] for r in range(n)]
        bd = B.Board(
            rows=n, cols=n, regions=regions, penguins=set(),
            centres={(r, c): (c, r) for r in range(n) for c in range(n)}, side=100,
        )
        check(f"{n}x{n} stripes have no answer", B.solve(bd, touching_allowed=True), None)
    # And odd ones do, which is what makes the point about the parity rather than about stripes.
    for n in (5, 7, 9):
        regions = [[(r + c) % n for c in range(n)] for r in range(n)]
        bd = B.Board(
            rows=n, cols=n, regions=regions, penguins=set(),
            centres={(r, c): (c, r) for r in range(n) for c in range(n)}, side=100,
        )
        if B.solve(bd, touching_allowed=True) is None:
            FAILS.append(f"{n}x{n} stripes: expected an answer for an odd board")


# ---------------------------------------------------------------- advertisements


def test_the_menu_button_is_found() -> None:
    im = shot("home-menu")
    if im:
        got = play.menu_button(im)
        if got is None or abs(got[0] - 540) > 40 or abs(got[1] - 1292) > 40:
            FAILS.append(f"menu button: got {got}, wanted near (540, 1292)")


def test_nothing_is_tappable_on_someone_elses_app() -> None:
    """The screenshot that caused all this: an interstitial launched TikTok's signup form.

    Nothing on it may be identified as a board, a menu button or a close button, because every
    tap this driver makes has to name what it is aimed at. With all three returning nothing, the
    only move left is the Back key - and ensure_game refuses to be here at all, since the
    foreground package is not the game.
    """
    im = shot("tiktok-signup-ad")
    if im:
        check("no board", B.read_board(im), None)
        check("no menu button", play.menu_button(im), None)
        check("no close button", play.close_button(im), None)


def test_a_board_is_not_mistaken_for_a_menu_button() -> None:
    """The boards have purple cells; the menu button is purple. Shape is what parts them."""
    for name in ("lvl2-4x4-one-placed",):
        im = shot(name)
        if im:
            check(f"no menu button on {name}", play.menu_button(im), None)


def test_an_advert_inside_the_games_own_package() -> None:
    """The advertisements run under the game's package name, which breaks the obvious check.

        gg.dolly.pengudoku/com.fyber.inneractive.sdk.activities.InneractiveFullscreenAdActivity

    A driver testing only the package would call that "the game is in front" and tap cell
    coordinates onto a full-screen advert for something else. Being a Unity game, the real thing
    runs in a UnityPlayerActivity and every advertisement SDK brings its own activity.
    """
    real = ("mCurrentFocus=Window{1 u0 gg.dolly.pengudoku/"
            "com.google.firebase.MessagingUnityPlayerActivity}")
    advert = ("mCurrentFocus=Window{2 u0 gg.dolly.pengudoku/"
              "com.fyber.inneractive.sdk.activities.InneractiveFullscreenAdActivity}")
    check("the game is playable", play.playable(real), True)
    check("an advert is not", play.playable(advert), False)
    # Both report the same package, which is exactly why the package test is not enough.
    check("same package either way", play.package_of(advert), play.package_of(real))


def test_the_adverts_close_button_is_found() -> None:
    """A real interstitial, captured while it was up.

    Its X is near-black - measured (33,31,20) with a white cross on it - so the first version of
    this detector, which looked for a *red* square borrowed from the Eatventure driver, missed it
    entirely. The dark chip also merges with the advert's black letterboxing, so keying on the
    chip failed too. What works is the white cross itself, 32x32, with a dark surround.
    """
    im = shot("interstitial-lords-mobile")
    if im:
        got = play.close_button(im)
        if got is None or abs(got[0] - 1016) > 40 or abs(got[1] - 153) > 40:
            FAILS.append(f"advert close: got {got}, wanted near (1016, 153)")
        # And the advert offers nothing else to tap. The "Open App" button at the bottom is the
        # one thing on this screen that must never be pressed.
        check("no board on an advert", B.read_board(im), None)
        check("no menu button on an advert", play.menu_button(im), None)


def test_a_playable_advert_closes_from_the_top_left() -> None:
    """The playable adverts put their dismiss arrow on the *left*.

    A Raid: Shadow Legends playable ran with a white arrow-in-circle at (94,178) and a big gold
    SELECT button in the middle. The detector only looked in the top right, found nothing, and
    the driver spent its whole run printing "nothing recognised; pressing Back". Either top
    corner is allowed now - and nothing in the middle, which is where every advert keeps its own
    button: SELECT, Install, Open App.
    """
    im = shot("playable-ad-close-top-left")
    if im:
        got = play.close_button(im)
        if got is None or abs(got[0] - 84) > 50 or abs(got[1] - 174) > 50:
            FAILS.append(f"playable advert: close at {got}, wanted near (84, 174)")
        check("no board on a playable advert", B.read_board(im), None)


def test_a_landscape_video_advert_can_be_skipped() -> None:
    """A video advert rotates the handset, so the screen is 2340x1080 and nothing is where it was.

    Its control is a skip pill rather than an X, and it is the opposite polarity from the first
    one handled: a *light* translucent chip with a *dark* glyph in it, on bright green artwork, so
    there is no dark surround anywhere near it. Measured 112x80 at (2160,104) with its min
    channel at 199 to 211 - not a flat white.

    The driver sat on one of these printing "Back did not shift it and no close button found"
    until the barren count ended the run.
    """
    im = shot("landscape-video-ad-skip")
    if not im:
        return
    if im.size[0] <= im.size[1]:
        FAILS.append("landscape advert: fixture is not landscape")
    got = play.close_button(im)
    if got is None or abs(got[0] - 2160) > 60 or abs(got[1] - 104) > 60:
        FAILS.append(f"landscape advert: skip at {got}, wanted near (2160, 104)")
    check("no board on a landscape advert", B.read_board(im), None)


def test_the_largest_corner_patch_wins() -> None:
    """Selecting the *topmost* candidate picked the R of the RAID logo over the real control.

    A 32x28 letter on dark artwork passes the light-glyph-on-a-dark-chip test perfectly. A
    dismiss control is a chip meant to be hit, so it is bigger than lettering, and size is what
    to prefer.
    """
    im = shot("playable-ad-close-top-left")
    if im:
        got = play.close_button(im)
        if got is not None and abs(got[0] - 176) < 20 and abs(got[1] - 162) < 20:
            FAILS.append("playable advert: picked the logo letter again")


def test_nothing_on_an_advert_is_tapped() -> None:
    """The close detector is wrong often enough that adverts are no longer tapped at all.

    On an AppLovin playable it picks (666,400), which is the white headline "DIGITAL PACKS. REAL
    CARDS!" - large light letters on a dark background are exactly the pattern a close cross
    makes - and the driver tapped it forty-five times. Earlier, tapping an X on an AdMob
    interstitial launched TikTok's signup form, and another tap reached a Google Play install
    sheet.

    So the policy is Back, and then restart the game. This test pins the policy rather than the
    detector: the advert path must not consult close_button at all.
    """
    import inspect

    src = inspect.getsource(play.play_one)
    advert_part = src.split("# A dialog first.")[0]
    if "close_button" in advert_part:
        FAILS.append("the advert path consults close_button again")
    if "force-stop" not in advert_part:
        FAILS.append("the advert path no longer restarts the game")
    # And the false positive is still there to be tapped, if anybody re-enables it.
    im = shot("applovin-playable-text-false-positive")
    if im:
        check("no board on the playable", B.read_board(im), None)
        if play.close_button(im) is None:
            FAILS.append("the headline false positive is gone - this test can be simplified")


def test_no_close_button_on_the_games_own_screens() -> None:
    """The game's pause button is also a small white glyph in the top right corner.

    It sits on pale blue rather than on a dark chip, which is what the surround test is for.
    """
    for name in ("home-menu", "lvl2-4x4-one-placed", "lvl1-5x5-tutorial", "tiktok-signup-ad",
                 "lvl-6x6-with-chrome", "you-win-dialog-over-a-board",
                 "in-level-title-in-the-rank-band"):
        im = shot(name)
        if im:
            check(f"no close button on {name}", play.close_button(im), None)


def test_the_level_title_is_not_a_rank_badge() -> None:
    """In a level the header reads "LVL12" in big white letters, and its L and V land in the band.

    So the rank reader saw a shape, then saw the real badge, called the difference a rank-up, and
    reported reaching the target rank after two levels while the rank sat at 2 the whole time.
    The badge is a saturated cyan-to-blue chip - (50,200,217) at the top, (44,145,246) at the
    bottom - and the title sits on the pale page at (178,235,247), so what settles it is whether
    the digit is standing on the badge.
    """
    im = shot("in-level-title-in-the-rank-band")
    if im:
        check("the level title is not a badge", play.rank_shape(im), None)
    for name in ("lvl2-4x4-one-placed", "lvl-6x6-with-chrome", "interstitial-lords-mobile"):
        im = shot(name)
        if im:
            check(f"no badge on {name}", play.rank_shape(im), None)


def test_rank_shape_ignores_the_progress_bar() -> None:
    """The same rank at different progress must read as the same shape, or every few levels
    looks like a promotion. Two frames of rank 2, one at 14% and one at 31%."""
    a = shot("rank2-at-14-percent")
    b = shot("rank2-at-31-percent")
    if a and b:
        sa, sb = play.rank_shape(a), play.rank_shape(b)
        if sa is None or sb is None:
            FAILS.append("rank badge: not found on one of the two rank-2 frames")
        else:
            check("same rank, same shape", sa, sb)


def test_the_menu_shows_a_rank_badge() -> None:
    im = shot("home-menu")
    if im and play.rank_shape(im) is None:
        FAILS.append("home menu: no rank badge found")


def test_a_steady_rank_is_not_a_promotion() -> None:
    """The bug that stopped a rank-8 run two ranks short, as a test.

    These two frames are the same rank 6 badge at the same 48%, one on a level-complete sheet
    and one on the home menu. The digit reader called them two different ranks - their 8x8
    bitmaps differ by a single bit - and because that difference belongs to the screen rather
    than to a momentary wobble, the "believe it when two frames agree" rule confirmed it. Twice
    in a hundred levels, which is once per claimed promotion.

    The bar cannot make that mistake: it reads the same on both.
    """
    a = shot("rank6-at-48-percent-on-a-win-sheet")
    b = shot("rank6-at-48-percent-on-the-menu")
    if not (a and b):
        return
    # First, the premise: the digit bitmaps really do disagree on the same rank.
    sa, sb = play.rank_shape(a), play.rank_shape(b)
    if sa is not None and sb is not None and sa == sb:
        FAILS.append("rank 6 badge: the fixtures no longer show the bitmap disagreeing")
    ranks = play.RankTracker()
    fired = [ranks.update(im) for im in (a, b, a, b, a, b)]
    if any(fired):
        FAILS.append(f"steady rank: counted a promotion from a bar that did not wrap ({fired})")
    check("steady rank: no promotions", ranks.promotions, 0)


def test_the_bar_wrapping_is_a_promotion() -> None:
    """The one real rank-up captured: rank 5 at 91.7%, then rank 6 at 0.3%."""
    before = shot("rank5-at-92-percent")
    after = shot("rank6-at-0-percent")
    if not (before and after):
        return
    ranks = play.RankTracker()
    ranks.update(before)
    first = ranks.update(after)
    second = ranks.update(after)
    if first:
        FAILS.append("wrap: counted a promotion off a single low reading, with no confirmation")
    if not second:
        FAILS.append("wrap: 91.7% to 0.3% was not counted as a promotion")
    check("wrap: exactly one promotion", ranks.promotions, 1)
    # And it must not keep counting the same wrap while the bar climbs again.
    ranks.update(after)
    ranks.update(before)
    check("wrap: still exactly one promotion", ranks.promotions, 1)


def test_frames_with_no_bar_are_not_readings() -> None:
    """Boards and adverts have no bar, and must leave the tracker's state alone rather than
    reading as a fall to nothing - which is what every board would look like."""
    menu = shot("rank5-at-92-percent")
    if not menu:
        return
    ranks = play.RankTracker()
    ranks.update(menu)
    high = ranks.high
    for name in ("lvl-6x6-with-chrome", "lvl-10x10", "interstitial-lords-mobile",
                 "you-win-dialog-over-a-board"):
        im = shot(name)
        if im and ranks.update(im):
            FAILS.append(f"{name}: counted as a promotion")
    check("no-bar frames leave the high mark alone", ranks.high, high)
    check("no-bar frames count no promotions", ranks.promotions, 0)


def test_the_home_screen_is_not_an_intruder() -> None:
    """The bug that ended a run at 28 levels, as a test.

    An advert launched Steam, Back dismissed it, and the home screen was what Back landed on. The
    driver then force-stopped the launcher, because its rule was "whatever is in front and is not
    the game is an intruder". The relaunch failed and the run gave up with the phone on a store
    page.
    """
    home = "com.sec.android.app.launcher"
    check("the launcher is left alone", play.intruder_to_stop(home, home), None)
    check(
        "a launcher is left alone even when it is not the resolved home",
        play.intruder_to_stop("com.sec.android.app.launcher", None),
        None,
    )
    check("system UI is left alone", play.intruder_to_stop("com.android.systemui", home), None)
    # And the thing it is for still works.
    check(
        "a real intruder is stopped",
        play.intruder_to_stop("com.valvesoftware.android.steam.community", home),
        "com.valvesoftware.android.steam.community",
    )
    check("tiktok is stopped", play.intruder_to_stop("com.zhiliaoapp.musically", home),
          "com.zhiliaoapp.musically")
    # The game is never its own intruder, and nor is a line that parsed to nothing useful.
    check("the game is not stopped", play.intruder_to_stop(play.GAME, home), None)
    check("nothing is not stopped", play.intruder_to_stop(None, home), None)
    check("a bare word is not stopped", play.intruder_to_stop("something", home), None)


def test_package_name_parsing() -> None:
    """ensure_game decides what to force-stop from this string, so it had better be right."""
    check(
        "game focus",
        play.package_of(
            "mCurrentFocus=Window{10add29 u0 gg.dolly.pengudoku/"
            "com.google.firebase.MessagingUnityPlayerActivity}"
        ),
        "gg.dolly.pengudoku",
    )
    check(
        "intruder focus",
        play.package_of(
            "mCurrentFocus=Window{3ac940b u0 com.zhiliaoapp.musically/"
            "com.ss.android.ugc.aweme.splash.SplashActivity}"
        ),
        "com.zhiliaoapp.musically",
    )
    check("nothing in front", play.package_of("mCurrentFocus=null"), None)


# ---------------------------------------------------------------- harness


def run() -> int:
    """Every test gets a dead phone: adb raises, so a stray tap fails loudly."""

    def dead(*args: str, timeout: float = 40) -> str:
        raise AssertionError(f"a test tried to touch the phone: {args}")

    play.sh = dead
    play.frame = lambda keep=None: (_ for _ in ()).throw(
        AssertionError("a test tried to capture the screen")
    )

    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - a crash is a failure like any other
            FAILS.append(f"{fn.__name__}: raised {exc!r}")

    print(f"{len(tests)} tests, {len(FAILS)} failure(s)")
    for f in FAILS:
        print(f"  FAIL {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(run())
