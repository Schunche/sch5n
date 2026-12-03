# Copyright (c) 2026 Schunche
"""The HUD at the smallest window and at awkward shapes of window.

The window is never smaller than 400x300 (`window.MIN_WINDOW`), and can be
dragged very wide or very tall. At each such size and in both languages the
HUD parts must lie on the window and not over each other or the player's
figure. Skipped without a display.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import Page, SettingsScene
from sch5n.client.window import ScrollEvent, WindowError
from sch5n.client.world_map import LABEL_SIZE
from sch5n.game.config import GameMode
from sch5n.game.inventory import HOTBAR_SIZE
from sch5n.i18n import set_language, tr
from sch5n.net.protocol import ChatMessage
from tests.ui_rig import EXTREME_SIZES, Rig, flaws, hud_flaws, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

LONG_NOTICE = (
    "Could not open to LAN: {error}. A firewall or security program may be "
    "blocking the game."
)
WARMUP = 20
SETTLE = 4
BENCH_SIDE = 3
SCALES = (0.67, 1.0, 2.0, None)
LANGUAGES = ("en", "hu")
NEAR_MINIMUM = ((440, 320), (480, 340), (520, 360))
"""Where the chat's reserved place used to reach the player's figure."""


@pytest.fixture(scope="module", params=[False, True], ids=["mouse", "touch"])
def app(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[App]:
    """Open a hidden window, with the touch controls on or off.

    Yields:
        App: The application.

    """
    try:
        application = open_app(
            tmp_path_factory.mktemp("user"), touch=request.param
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def rig(app: App) -> Iterator[Rig]:
    """Start a game and let it settle.

    Yields:
        Rig: The rig driving the game scene.

    """
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    # A long notice is up all the while: it wraps and must keep clear too.
    play.show_notice(tr(LONG_NOTICE, error="Address already in use"), 1 << 30)
    rigging = Rig(app)
    play.mouse.clock = lambda: rigging.now
    rigging.frames(WARMUP)
    yield rigging
    rigging.resize((1280, 720))
    app.update_settings(gui_scale=1.0, language="en")
    set_language("en")
    app.scene = play
    play.leave(save=False)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_closed_hud_is_clear_of_the_figure_at_every_size(
    app: App, rig: Rig, language: str
) -> None:
    """The chat and notices stop short of the player, from 400x300 up."""
    app.update_settings(language=language)
    wrong: list[str] = []
    for size in (*EXTREME_SIZES, *NEAR_MINIMUM):
        for scale in SCALES:
            rig.resize(size)
            app.update_settings(gui_scale=scale)
            rig.frames(3)
            play = rig.scene
            assert isinstance(play, PlayScene)
            wrong += [
                f"{size} {scale} {language}: {flaw}"
                for flaw in hud_flaws(play, app.screen)
            ]
    assert wrong == []


CONTAINERS = ("", "chest", "large_chest", "furnace")
"""What is opened beside the bench; empty for the bench alone."""
BENCH_SIZES = (*EXTREME_SIZES, *NEAR_MINIMUM, (640, 360), (360, 640))


def open_beside_bench(app: App, rig: Rig, block: str) -> PlayScene:
    """Put a bench and a container by the player and open them.

    Returns:
        PlayScene: The game scene, the inventory open.

    """
    play = rig.scene
    assert isinstance(play, PlayScene)
    assert play.server is not None
    if play.inventory_open:
        rig.tap_key(keys.KEY_TAB)
        rig.frames(SETTLE)
    player = play.player
    assert player is not None
    column = math.floor(player.body.center[0] / play.tile_size)
    row = math.floor((player.body.y + player.body.h + 1) / play.tile_size) - 1
    tiles = play.server.game.tilemap
    tiles.set(column + 4, row, app.content.blocks.id_of("crafting_bench"))
    if block:
        tiles.set(column + 2, row, app.content.blocks.id_of(block))
    rig.tap_key(keys.KEY_TAB)
    rig.frames(SETTLE)
    if block:
        play._use_block((column + 2, row), smart=False)  # ruff: ignore[private-member-access]
        rig.frames(SETTLE)
        assert play.world.chest is not None
    assert play.world.inventory.crafting_side == BENCH_SIDE
    return play


def panel_flaws(play: PlayScene, screen: tuple[int, int]) -> list[str]:
    """Find panels off the window or over each other.

    Returns:
        list[str]: What is wrong, if anything.

    """
    named = {
        f"panel {i}": r
        for i, r in enumerate(play._occupied())  # ruff: ignore[private-member-access]
    }
    named |= {f"button {i}": b.rect for i, b in enumerate(play.buttons)}
    found = [
        f"{name} off the window: {rect}"
        for name, rect in named.items()
        if rect.x < 0
        or rect.y < 0
        or rect.right > screen[0]
        or rect.bottom > screen[1]
    ]
    names = list(named)
    found += [
        f"{a} over {b}"
        for i, a in enumerate(names)
        for b in names[i + 1 :]
        if named[a].collides(named[b])
    ]
    return found


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("block", CONTAINERS)
def test_a_container_beside_a_bench_fits_at_every_size(
    app: App, rig: Rig, block: str, language: str
) -> None:
    """The 3x3 grid and a chest or furnace stay on the window, apart.

    Down to 400x300 the bag shows fewer rows (the wheel scrolls it) and,
    with a container open, the crafting grid gives way if it must.
    """
    app.update_settings(language=language)
    wrong: list[str] = []
    for size in BENCH_SIZES:
        for scale in (1.0, None):
            rig.resize(size)
            app.update_settings(gui_scale=scale)
            rig.frames(SETTLE)
            play = open_beside_bench(app, rig, block)
            wrong += [
                f"{size} {scale} {language} {block}: {flaw}"
                for flaw in (
                    *hud_flaws(play, app.screen),
                    *panel_flaws(play, app.screen),
                )
            ]
            reachable = set(play.inventory_layout.shown(hotbar_only=False))
            for step in range(play.inventory_layout.max_scroll + 1):
                play.bag_scroll = step
                play._lay_out_bag()  # ruff: ignore[private-member-access]
                reachable |= set(
                    play.inventory_layout.shown(hotbar_only=False)
                )
            play.bag_scroll = 0
            if reachable != set(range(play.inventory_layout.slot_count)):
                wrong.append(f"{size} {scale} {block}: slots out of reach")
    assert not wrong, "\n".join(wrong)


@pytest.mark.parametrize("size", [(400, 300), (480, 340), (640, 360)])
def test_the_creative_trash_slot_clears_the_settings_button(
    app: App, rig: Rig, size: tuple[int, int]
) -> None:
    """The bag gives up a row rather than put the slot under the button."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    play.world.mode = GameMode.CREATIVE
    rig.resize(size)
    app.update_settings(gui_scale=1.0)
    rig.frames(SETTLE)
    rig.tap_key(keys.KEY_TAB)
    rig.frames(SETTLE)
    assert play.inventory_open
    assert play.trash.main is not None
    trash = play.trash.main.bounds(hotbar_only=False)
    assert not any(trash.collides(b.rect) for b in play.buttons)
    assert trash.bottom <= app.screen[1]


def test_the_chat_gives_way_to_the_map_hint_in_the_smallest_window(
    app: App, rig: Rig
) -> None:
    """Squeezed beside the chat the hint would take a dozen lines."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    app.update_settings(gui_scale=1.0)
    play.chat.add(ChatMessage(sender="ann", text="hello there " * 5), 0)
    play.world_map.show()
    hidden = {}
    for size in ((400, 300), (1280, 720)):
        rig.resize(size)
        rig.frames(SETTLE)
        plan = play.hud_plan()
        hidden[size] = play._chat_hidden(plan)  # ruff: ignore[private-member-access]
    play.world_map.hide()
    assert hidden == {(400, 300): True, (1280, 720): False}


def test_a_map_name_at_the_window_edge_is_not_cut(
    app: App, rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker half off the window keeps its name on it."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    rig.resize((400, 300))
    app.update_settings(gui_scale=1.0)
    rig.frames(SETTLE)
    drawn: list[tuple[float, float]] = []
    monkeypatch.setattr(
        app.text,
        "draw_shadowed",
        lambda _batch, _text, at, _style: drawn.append(at),
    )
    name = "A waypoint with a long name"
    width = app.text.measure(name, LABEL_SIZE)[0]
    for x in (0, app.screen[0]):
        play.world_map._label(name, (x, 100), (255, 255, 255, 255))  # ruff: ignore[private-member-access]
    left, right = drawn
    assert left[0] - width / 2 >= 0
    assert right[0] + width / 2 <= app.screen[0]


def test_the_chat_gives_way_to_a_sign_being_written(
    app: App, rig: Rig
) -> None:
    """The box opens over the chat lines; they are left out meanwhile."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    rig.resize((400, 300))
    app.update_settings(gui_scale=1.0)
    play.chat.add(ChatMessage(sender="ann", text="hello there " * 5), 0)
    rig.frames(SETTLE)
    plan = play.hud_plan()
    assert plan.chat is not None
    assert not play._chat_hidden(plan)  # ruff: ignore[private-member-access]
    play.sign_box.start((0, 0), "")
    rig.frames(SETTLE)
    frame = play.sign_box.frame
    assert frame is not None
    assert frame.collides(plan.chat)
    assert play._chat_hidden(plan)  # ruff: ignore[private-member-access]
    play.sign_box.tile = None


def test_the_creative_palette_fits_a_phone_sized_window(
    app: App, rig: Rig
) -> None:
    """Beside the inventory and under the bars, when above them it is cut."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    play.world.mode = GameMode.CREATIVE
    rig.resize((640, 360))
    app.update_settings(gui_scale=1.0)
    rig.frames(SETTLE)
    rig.tap_key(keys.KEY_TAB)
    rig.frames(SETTLE)
    assert play.inventory_open
    wrong = hud_flaws(play, app.screen)
    assert wrong == []
    assert play.palette.usable
    assert not any(play.palette.frame.collides(r) for r in play._occupied())  # ruff: ignore[private-member-access]
    # Over the touch controls, which hide, but not over the Items button.
    way_out = play._touch_way_out()  # ruff: ignore[private-member-access]
    assert not any(play.palette.frame.collides(r) for r in way_out)
    assert bool(way_out) is app.touch.enabled


def test_the_wheel_scrolls_a_bag_that_does_not_fit(
    app: App, rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the smallest window a bench leaves room for fewer bag rows.

    The hotbar stays, and the wheel over the bag brings the others.
    """
    rig.resize((400, 300))
    app.update_settings(gui_scale=1.0)
    rig.frames(SETTLE)
    play = open_beside_bench(app, rig, "")
    layout = play.inventory_layout
    assert layout.max_scroll > 0
    assert layout.shown(hotbar_only=True) == range(HOTBAR_SIZE)
    first = layout.slot_rect(HOTBAR_SIZE)
    area = layout.bounds(hotbar_only=False)
    monkeypatch.setattr(
        type(app.window), "mouse_pos", property(lambda _: area.center)
    )
    play.on_event(ScrollEvent(0, -1))
    scrolled = play.inventory_layout
    assert scrolled.scroll == 1
    # The rows move up by one, the hotbar does not.
    assert scrolled.slot_rect(2 * layout.columns) == first
    assert scrolled.slot_rect(0) == layout.slot_rect(0)
    assert (
        scrolled.slot_at(
            scrolled.slot_rect(2 * layout.columns).center, hotbar_only=False
        )
        == 2 * layout.columns
    )
    play.on_event(ScrollEvent(0, 1))
    assert play.inventory_layout.scroll == 0


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("in_game", [False, True])
def test_every_settings_page_fits_at_every_size(
    app: App, rig: Rig, *, in_game: bool, language: str
) -> None:
    """The page buttons and the footer, with the pause menu's, stay apart.

    In the smallest windows the footer's buttons flow on in rows and are
    lower, and the page buttons, which sit in the panel, never reach the
    footer.
    """
    app.update_settings(language=language)
    play = rig.scene
    assert isinstance(play, PlayScene)
    wrong: list[str] = []
    for size in (*EXTREME_SIZES, *NEAR_MINIMUM, (640, 360), (360, 640)):
        for scale in (1.0, None):
            rig.resize(size)
            app.update_settings(gui_scale=scale)
            for page in Page:
                back = play if in_game else MainMenu(app)
                scene = SettingsScene(app, back, in_game=in_game, page=page)
                app.scene = scene
                scene.on_enter()
                scene.update_layout()
                wrong += [
                    f"{size} {scale} {language} {page.name}: {flaw}"
                    for flaw in flaws(scene, app.screen)
                ]
    app.scene = play
    assert not wrong, "\n".join(wrong)
