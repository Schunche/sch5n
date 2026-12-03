# Copyright (c) 2026 Schunche
"""The settings screen: one page per topic, chosen in a sidebar."""

from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any, cast

import pygame

from sch5n.client import keys
from sch5n.client.button_focus import HELD, SIDEWAYS_KEYS, ButtonFocus
from sch5n.client.hud import Hud, SlotLook, draw_vitals
from sch5n.client.hud_layout import BAR_HEIGHT, scaled
from sch5n.client.hud_layout import GAP as HUD_GAP
from sch5n.client.keybinds import (
    MODIFIER_KEYS,
    SLOTS,
    Action,
    Binding,
    Context,
    grouped,
)
from sch5n.client.render.atlas import create_texture
from sch5n.client.render.batch import rgba
from sch5n.client.render.image import load_rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.resourcepacks import (
    PackInfo,
    discover,
    open_folder,
    pack_icon,
)
from sch5n.client.scenes.base import Scene
from sch5n.client.steam import TURNED_OFF
from sch5n.client.textedit import CTRL
from sch5n.client.ui import (
    FOOTER_MARGIN,
    GAP,
    PANEL_PADDING,
    STEAM_NAME_NOTE,
    TABLE_GAP,
    TABLE_WIDTH,
    Button,
    ButtonSpec,
    InventoryLayout,
    RowArea,
    StackArea,
    TableLayout,
    TextField,
    aligned_rect,
    block_height,
    button_row,
    button_rows,
    button_stack,
    draw_panel,
    fitted_width,
    group_width,
    hit_button,
    specs,
    wrap_to_width,
)
from sch5n.client.ui_sound import take_picked
from sch5n.client.video import (
    DESKTOP,
    FPS_LIMITS,
    WINDOW_SIZES,
    cycle,
    fps_label,
    resolution_choices,
    resolution_text,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
    Window,
)
from sch5n.game.config import (
    GUI_PIXELS_AT_ONE,
    MAX_NAME_LENGTH,
    MAX_PLAYERS,
    MAX_PORT,
    MIN_PLAYERS,
    CursorStyle,
    Difficulty,
    DisplayMode,
    MenuBackground,
    Settings,
    ShakeLevel,
    gui_pixel,
    gui_scale_of,
)
from sch5n.game.inventory import HOTBAR_SIZE, ItemStack
from sch5n.game.vitals import MAX_HEALTH, MAX_HUNGER
from sch5n.i18n import DEFAULT_LANGUAGE, LANGUAGES, tr, translate_line
from sch5n.math.rect import Rect
lazy from sch5n.client.scenes.achievements import AchievementsScene
lazy from sch5n.client.scenes.menu import MainMenu, draw_menu_background
lazy from sch5n.client.scenes.play import PlayScene

if TYPE_CHECKING:
    from collections.abc import Callable

    import moderngl

    from sch5n.client.app import App
    from sch5n.client.window import Event

PREVIEW_ITEMS = ("wooden_pickaxe", "wooden_axe", "wooden_hoe", "stone_pickaxe")
"""What the hotbar preview of the GUI scale holds."""
CURSOR_LABELS = {
    CursorStyle.GAME: "Game",
    CursorStyle.SYSTEM: "System",
}
SHAKE_LABELS = {
    ShakeLevel.OFF: "Off",
    ShakeLevel.LOW: "Low",
    ShakeLevel.NORMAL: "Normal",
    ShakeLevel.HIGH: "High",
}
MENU_BACKGROUND_LABELS = {
    MenuBackground.WORLD: "Game world",
    MenuBackground.THEME: "Theme",
}
VOLUME_STEP = 5
MAX_VOLUME = 100
PLAYER_LIMITS = tuple(range(MIN_PLAYERS, MAX_PLAYERS + 1))
CARET_BLINK_TICKS = 30

TITLE_Y = 44
GROUP_GAP = 12
"""Space between the footer's page row and the game's row."""
PANEL_TOP = 84
COMPACT_HEIGHT = 0.7
"""Share of the usual button height in a window that is too short."""
FIT_SLACK = 0.5
"""Pixels a button may stand past the panel before it does not fit."""
MESSAGE_HEIGHT = 28
MESSAGE_SIZE = 14
MESSAGE_LINES = 2
"""Lines the message under the table may wrap to."""
NARROW_TABLE = 250
"""Least width of the table beside the page buttons; a narrower window puts
the page buttons above the table."""
PAGE_GRID_COLUMNS = 2
"""Columns of the page buttons when they sit above the table."""
TIGHT_GRID_COLUMNS = 3
"""Columns of them in a window so short that even lower buttons leave the
table no row."""
ROW_LABEL_SIZE = 16
LABEL_GAP = 8
"""Free space between a row's label and its buttons."""
BACKDROP_DIM = 0.55
"""Opacity of the theme color over the backdrop."""
SLIDER_HEIGHT = 8
SLIDER_LABEL_WIDTH = 56
SLIDER_VALUE_SIZE = 14
"""Font size of the number beside a volume slider, at the 100% scale."""
SLIDER_MIN_WIDTH = 64
"""Narrowest a volume slider gets when long labels take its space."""
"""Room right of a slider for its value."""
SLIDER_KNOB = SLIDER_HEIGHT * 2
MIN_HEADED_ROWS = 4
"""Rows the controls table must show for the group headings to stay."""
CAPTURE_SCROLL_GRACE = 0.4
"""Seconds after a binding slot is picked in which the wheel does not bind:
a trackpad keeps scrolling for a moment after the fingers lift."""


class Page(StrEnum):
    """Settings pages, in sidebar order."""

    VIDEO = "Video"
    AUDIO = "Audio"
    INTERFACE = "Interface"
    RESOURCES = "Resource Packs"
    """Pictures and sounds to use in place of the game's."""
    MULTIPLAYER = "Multiplayer"
    CONTROLS = "Controls"
    """Bindings of the program the settings were opened from."""


OPTION_PAGES = (Page.VIDEO, Page.AUDIO, Page.INTERFACE, Page.MULTIPLAYER)
"""Pages whose rows are all options: they size the table of every page."""


class Option(StrEnum):
    """Adjustable values, other than key bindings."""

    DISPLAY_MODE = "Display mode"
    WINDOW_SIZE = "Window size"
    RESOLUTION = "Resolution"
    VSYNC = "VSync"
    SMOOTH_MOTION = "Smooth motion"
    FPS_LIMIT = "Frame rate limit"
    MASTER_VOLUME = "Master volume"
    MUSIC_VOLUME = "Music volume"
    EFFECTS_VOLUME = "Effects volume"
    AMBIENCE_VOLUME = "Ambience volume"
    LANGUAGE = "Language"
    THEME = "Theme"
    MENU_BACKGROUND = "Menu background"
    GUI_SCALE = "GUI scale"
    FONT = "Font"
    CURSOR = "Cursor"
    HINTS = "Tips"
    BLOCK_PREVIEW = "Block preview"
    SCREEN_SHAKE = "Shake and flashes"
    PAUSE_UNFOCUSED = "Pause when unfocused"
    PLAYER_NAME = "Your name"
    PORT = "Port"
    LAN_ANNOUNCE = "Show on network"
    STEAM = "Steam"
    MAX_PLAYERS = "Max players"


PAGE_OPTIONS: dict[Page, tuple[Option, ...]] = {
    Page.VIDEO: (
        Option.DISPLAY_MODE,
        Option.WINDOW_SIZE,
        Option.RESOLUTION,
        Option.VSYNC,
        Option.FPS_LIMIT,
        Option.SMOOTH_MOTION,
    ),
    Page.AUDIO: (
        Option.MASTER_VOLUME,
        Option.MUSIC_VOLUME,
        Option.EFFECTS_VOLUME,
        Option.AMBIENCE_VOLUME,
    ),
    Page.INTERFACE: (
        Option.LANGUAGE,
        Option.THEME,
        Option.MENU_BACKGROUND,
        Option.GUI_SCALE,
        Option.FONT,
        Option.CURSOR,
        Option.BLOCK_PREVIEW,
        Option.SCREEN_SHAKE,
        Option.PAUSE_UNFOCUSED,
        Option.HINTS,
    ),
    Page.MULTIPLAYER: (
        Option.PLAYER_NAME,
        Option.PORT,
        Option.LAN_ANNOUNCE,
        Option.MAX_PLAYERS,
        Option.STEAM,
    ),
}

OPTION_FIELDS: dict[Option, tuple[str, ...]] = {
    Option.DISPLAY_MODE: ("display_mode", "fullscreen_kind"),
    Option.WINDOW_SIZE: ("window_width", "window_height"),
    Option.RESOLUTION: (
        "fullscreen_width",
        "fullscreen_height",
        "fullscreen_refresh",
    ),
    Option.VSYNC: ("vsync",),
    Option.FPS_LIMIT: ("fps_limit",),
    Option.MASTER_VOLUME: ("master_volume",),
    Option.MUSIC_VOLUME: ("music_volume",),
    Option.EFFECTS_VOLUME: ("effects_volume",),
    Option.AMBIENCE_VOLUME: ("ambience_volume",),
    Option.LANGUAGE: ("language",),
    Option.THEME: ("theme",),
    Option.MENU_BACKGROUND: ("menu_background",),
    Option.GUI_SCALE: ("gui_scale",),
    Option.FONT: ("font",),
    Option.CURSOR: ("cursor",),
    Option.PLAYER_NAME: ("player_name",),
    Option.PORT: ("multiplayer_port",),
    Option.HINTS: ("show_hints",),
    Option.BLOCK_PREVIEW: ("block_preview",),
    Option.SMOOTH_MOTION: ("smooth_motion",),
    Option.SCREEN_SHAKE: ("screen_shake",),
    Option.PAUSE_UNFOCUSED: ("pause_unfocused",),
    Option.LAN_ANNOUNCE: ("lan_announce",),
    Option.STEAM: ("steam",),
    Option.MAX_PLAYERS: ("max_players",),
}
"""Settings fields behind each option."""

VOLUMES = {
    Option.MASTER_VOLUME: "master_volume",
    Option.MUSIC_VOLUME: "music_volume",
    Option.EFFECTS_VOLUME: "effects_volume",
    Option.AMBIENCE_VOLUME: "ambience_volume",
}

TEXT_OPTIONS = {
    Option.PLAYER_NAME: MAX_NAME_LENGTH,
    Option.PORT: len(str(MAX_PORT)),
}
"""Options typed in, with the longest text each takes."""

NO_SOUND_NOTE = (
    "No sound device could be opened, so the game is silent. Check your "
    "speakers or headphones, then restart the game."
)
"""Shown on the Audio page when the sliders have nothing to move."""

PAGE_NOTES: dict[Page, str] = {
    Page.VIDEO: "Left click: next value. Right click: previous.",
    Page.AUDIO: "Music, effects and ambience mix under the master volume.",
    Page.INTERFACE: "Left click: next value. Right click: previous.",
    Page.MULTIPLAYER: "Used the next time you host or join a game.",
    Page.RESOURCES: (
        "Click a pack to turn it on. Higher packs win; use Up and Down "
        "(or right click) to reorder."
    ),
}
OPTION_HINTS: dict[Option, str] = {
    Option.DISPLAY_MODE: (
        "Windowed, borderless fullscreen or exclusive fullscreen. "
        "F11 switches."
    ),
    Option.WINDOW_SIZE: "Size of the window when it is not fullscreen.",
    Option.RESOLUTION: (
        "Screen resolution and refresh rate in exclusive fullscreen."
    ),
    Option.VSYNC: (
        "Syncs frames to the screen: no tearing, and the rate follows it."
    ),
    Option.FPS_LIMIT: (
        "Most frames a second when VSync is off. Lower saves power."
    ),
    Option.SMOOTH_MOTION: (
        "Evens out motion on screens that do not refresh at 60 Hz."
    ),
    Option.MUSIC_VOLUME: "Plays only inside a world.",
    Option.EFFECTS_VOLUME: "Digging, footsteps, fights and menu clicks.",
    Option.AMBIENCE_VOLUME: "Wind, water and the sounds of caves.",
    Option.MENU_BACKGROUND: (
        "What shows behind the menus: the game world or a plain color."
    ),
    Option.GUI_SCALE: (
        "Size of menus and the HUD. Auto takes the largest that fits."
    ),
    Option.CURSOR: (
        "Game draws its own mouse cursor; System keeps your system's."
    ),
    Option.BLOCK_PREVIEW: "Outlines the block the mouse or cursor aims at.",
    Option.SCREEN_SHAKE: (
        "How hard the picture shakes and flashes: when hurt, in a quake or in "
        "a storm. Off if it makes you ill."
    ),
    Option.PAUSE_UNFOCUSED: (
        "Opens this menu when the window loses focus. Single player stops; a "
        "game on a network goes on."
    ),
    Option.HINTS: "Short tips for new players, shown once each.",
    Option.PLAYER_NAME: "What other players see you called.",
    Option.PORT: "The port other players join on when you host a game.",
    Option.LAN_ANNOUNCE: (
        "Lets others on your network see your hosted game in their list."
    ),
    Option.MAX_PLAYERS: "Most players in a hosted game, you included.",
    Option.STEAM: (
        "Shares your Steam name and status with friends. Applies after a "
        "restart."
    ),
}
"""What each option does, for the line under the table, where its name does
not say. Volumes and the like are left out."""
BUTTON_HINTS: dict[str, str] = {
    "reset": "Puts the settings of this page back to their defaults.",
    "lan": "Lets players on your network join. Stays open until you quit.",
    "difficulty": "Changes how hard creatures and hunger are, at once.",
    "invite": "Opens the Steam window to invite friends into this game.",
    "friends": "Lets Steam friends join from their friends list, or not.",
    "copy": "Saves the world you see here as a new world on this computer.",
    "menu": "Saves the world and goes to the main menu.",
    "discard": "Goes to the main menu and gives up what was not saved.",
}
"""What the footer buttons do, for the same line."""
STEAM_GONE = (
    "Steam is not running, so friends cannot join. Start Steam and restart "
    "the game."
)
"""Told when a button for Steam friends is used after Steam went away."""
HOSTING_OPTIONS = frozenset({
    Option.PORT,
    Option.LAN_ANNOUNCE,
    Option.MAX_PLAYERS,
})
HOSTING_NOW_HINT = (
    "This game is open already: a change applies to the next game you open."
)
"""Added to the hint of a hosting option in a game that is already open."""
BACK_HINT = "Back to the game. Esc does the same."
FOCUS_LOST_NOTE = (
    "The window lost focus, so the menu opened. Click Resume to play on."
)
GOES_ON_HINT = "The game does not pause while this menu is open."
"""Added to the Resume hint in a game on a network, where others play on."""
NO_PACKS_TITLE = "No resource packs yet"
NO_PACKS_NOTE = "Use Open Folder to add packs, then Reload."
"""Shown in the empty table of the Resource Packs page."""
CONTROLS_NOTE = "Click a slot, press a key. Right click clears."
TOUCH_CONTROLS_NOTE = (
    "The touch controls cannot be changed. Keys are set on a computer."
)
"""Shown in place of the key bindings on a touch screen, which has no key to
press for one."""


@dataclass(frozen=True, slots=True)
class OptionRow:
    """A value; click to change it."""

    option: Option


@dataclass(frozen=True, slots=True)
class BindRow:
    """An action with its binding slots."""

    context: Context
    action: Action


@dataclass(frozen=True, slots=True)
class PackRow:
    """A resource pack; click to turn it on or off."""

    pack: PackInfo
    position: int | None
    """Place in the list of packs in use, from 0 on top; `None` if off."""


@dataclass(frozen=True, slots=True)
class HeaderRow:
    """A heading over a group of rows: shown, never clicked or focused."""

    title: str
    """The heading, not yet translated."""


type Row = OptionRow | BindRow | PackRow | HeaderRow


def pack_rows(app: App) -> list[PackRow]:
    """Rows of the packs found: those in use first, in their order.

    Returns:
        list[PackRow]: One row per pack in the packs folder.

    """
    found = {info.id: info for info in discover(app.packs_dir)}
    active = [i for i in app.settings.resource_packs if i in found]
    rows = [PackRow(found[i], n) for n, i in enumerate(active)]
    rows += [
        PackRow(info, None) for i, info in found.items() if i not in active
    ]
    return rows


def pack_note(info: PackInfo) -> str:
    """Say what is worth knowing of a pack.

    That is why it is no good, what is wrong with it, and what it says of
    itself.

    Returns:
        str: One line, empty when there is nothing to say.

    """
    if info.problem:
        return translate_line(info.problem)
    return " ".join(
        part
        for part in (info.description, translate_line(info.warning))
        if part
    )


def packs_in_use(app: App) -> list[str]:
    """List the packs turned on that are still in the packs folder.

    A pack deleted while on would otherwise stay in the list unseen, and
    moving a pack past it would seem to do nothing.

    Returns:
        list[str]: Their ids, most important first.

    """
    return [
        i for i in app.settings.resource_packs if (app.packs_dir / i).exists()
    ]


def toggle_pack(app: App, pack_id: str) -> None:
    """Turn a pack on, above the others, or off, and apply it."""
    ids = packs_in_use(app)
    if pack_id in ids:
        ids.remove(pack_id)
    else:
        ids.insert(0, pack_id)
    app.update_settings(resource_packs=ids)


def move_pack(app: App, pack_id: str, step: int) -> None:
    """Move a pack in use up (`-1`) or down (`1`) the list and apply it."""
    ids = packs_in_use(app)
    if pack_id not in ids:
        return
    old = ids.index(pack_id)
    new = min(max(old + step, 0), len(ids) - 1)
    ids.insert(new, ids.pop(old))
    if new != old:
        app.update_settings(resource_packs=ids)


def page_rows(
    app: App, page: Page, controls: Context, *, headings: bool = True
) -> list[Row]:
    """Rows of a settings page, top to bottom.

    `controls` is the program whose bindings the controls page shows, under
    headings unless `headings` is off.

    Returns:
        list[Row]: The rows.

    """
    if page is Page.CONTROLS:
        rows: list[Row] = []
        if app.touch.enabled:
            return rows
        for title, actions in grouped(
            controls, (action for action, _ in app.keybinds[controls])
        ):
            if headings:
                rows.append(HeaderRow(title))
            rows.extend(BindRow(controls, action) for action in actions)
        return rows
    if page is Page.RESOURCES:
        return list(pack_rows(app))
    return [
        OptionRow(option)
        for option in PAGE_OPTIONS[page]
        if option_applies(app.settings, option)
    ]


PHONE_HIDDEN = frozenset({
    Option.DISPLAY_MODE,
    Option.WINDOW_SIZE,
    Option.RESOLUTION,
    Option.CURSOR,
    Option.STEAM,
})
"""Options a phone has no use for: the app fills the screen, there is no
mouse pointer to restyle and no Steam to connect to."""


def option_applies(settings: Settings, option: Option) -> bool:
    """Whether an option does anything with the other settings as they are.

    The window size is for the window, the resolution for exclusive
    fullscreen only.

    Returns:
        bool: False for options that are left out of the page.

    """
    if sys.platform == "android" and option in PHONE_HIDDEN:
        return False
    mode = settings.display_mode
    if option is Option.WINDOW_SIZE:
        return not mode.fullscreen
    if option is Option.RESOLUTION:
        return mode is DisplayMode.EXCLUSIVE
    return True


def _fps_text(settings: Settings) -> str:
    text = (
        tr("Unlimited")
        if settings.fps_limit <= 0
        else fps_label(settings.fps_limit)
    )
    return tr("{text} (VSync on)", text=text) if settings.vsync else text


def percent(pixel: float) -> int:
    """Write a UI pixel size as a GUI scale in percent.

    Returns:
        int: 100 for the pixel of the 100% scale.

    """
    return round(pixel * 100 / GUI_PIXELS_AT_ONE)


def gui_scale_choices(app: App) -> list[float | None]:
    """List the GUI scales this window has room for.

    Returns:
        list[float | None]: Automatic first, then the scales that keep UI
        pixels whole, smallest first.

    """
    return [None, *(gui_scale_of(pixel) for pixel in app.gui_pixels())]


def next_gui_scale(app: App, step: int) -> float | None:
    """Move the GUI scale `step` places along the ones that fit.

    A scale that no longer fits the window counts as the closest one.

    Returns:
        float | None: The scale to set, `None` for automatic.

    """
    choices = gui_scale_choices(app)
    current = app.settings.gui_scale
    if current in choices:
        index = choices.index(current)
    else:
        index = min(
            range(1, len(choices)),
            key=lambda i: abs((choices[i] or 0.0) - (current or 0.0)),
        )
    return choices[(index + step) % len(choices)]


def gui_scale_text(app: App) -> str:
    """Describe the GUI scale, and what a window too small for it gets.

    Returns:
        str: Like `Auto (133%)`, `100%` or `200% (133% fits)`.

    """
    scale = app.settings.gui_scale
    now = percent(app.batch.ui_pixel)
    if scale is None:
        return tr("Auto ({now}%)", now=now)
    wanted = percent(gui_pixel(scale))
    if wanted == now:
        return f"{wanted}%"
    return tr("{wanted}% ({now}% fits)", wanted=wanted, now=now)


def _on_off(value: bool) -> str:  # ruff: ignore[boolean-type-hint-positional-argument]
    return tr("On") if value else tr("Off")


def _resolution_text(app: App, width: int, height: int, refresh: int) -> str:
    """Describe a resolution; the desktop mode is translated.

    Returns:
        str: The text of the option.

    """
    text = resolution_text(app.window.display, width, height, refresh)
    if (width, height, refresh) != DESKTOP:
        return text
    if text == "Desktop mode":
        return tr(text)
    return tr("Desktop ({mode})", mode=text.removeprefix("Desktop (")[:-1])


_VALUE_TEXT: dict[Option, Callable[[App], str]] = {
    Option.DISPLAY_MODE: lambda app: tr(app.settings.display_mode.label),
    Option.WINDOW_SIZE: lambda app: (
        f"{app.settings.window_width} x {app.settings.window_height}"
    ),
    Option.RESOLUTION: lambda app: _resolution_text(
        app,
        app.settings.fullscreen_width,
        app.settings.fullscreen_height,
        app.settings.fullscreen_refresh,
    ),
    Option.LANGUAGE: lambda app: LANGUAGES.get(
        app.settings.language or DEFAULT_LANGUAGE, ""
    ),
    Option.VSYNC: lambda app: _on_off(app.settings.vsync),
    Option.FPS_LIMIT: lambda app: _fps_text(app.settings),
    Option.THEME: lambda app: tr(app.ui.theme.label),
    Option.MENU_BACKGROUND: lambda app: tr(
        MENU_BACKGROUND_LABELS[app.settings.menu_background]
    ),
    Option.GUI_SCALE: gui_scale_text,
    Option.FONT: lambda app: tr(
        app.ui.config.fonts[app.ui.font_name(app.settings.font)].label
    ),
    Option.CURSOR: lambda app: tr(CURSOR_LABELS[app.settings.cursor]),
    Option.HINTS: lambda app: _on_off(app.settings.show_hints),
    Option.BLOCK_PREVIEW: lambda app: _on_off(app.settings.block_preview),
    Option.SMOOTH_MOTION: lambda app: _on_off(app.settings.smooth_motion),
    Option.SCREEN_SHAKE: lambda app: tr(
        SHAKE_LABELS[app.settings.screen_shake]
    ),
    Option.PAUSE_UNFOCUSED: lambda app: _on_off(app.settings.pause_unfocused),
    Option.PLAYER_NAME: lambda app: app.settings.player_name,
    Option.PORT: lambda app: str(app.settings.multiplayer_port),
    Option.LAN_ANNOUNCE: lambda app: _on_off(app.settings.lan_announce),
    Option.MAX_PLAYERS: lambda app: str(app.settings.max_players),
    Option.STEAM: lambda app: _on_off(app.settings.steam),
} | {
    option: lambda app, field=field: f"{getattr(app.settings, field)}%"
    for option, field in VOLUMES.items()
}


def option_value(app: App, option: Option) -> str:
    """Describe the current value of an option.

    Returns:
        str: Display text.

    """
    return _VALUE_TEXT[option](app)


_CHOICES: dict[Option, Callable[[App], list[str]]] = {
    Option.DISPLAY_MODE: lambda _: [tr(mode.label) for mode in DisplayMode],
    Option.WINDOW_SIZE: lambda _: [f"{w} x {h}" for w, h in WINDOW_SIZES],
    Option.RESOLUTION: lambda app: [
        _resolution_text(app, *choice)
        for choice in resolution_choices(app.window.display)
    ],
    Option.FPS_LIMIT: lambda app: [
        _fps_text(app.settings.model_copy(update={"fps_limit": limit}))
        for limit in FPS_LIMITS
    ],
    Option.LANGUAGE: lambda _: list(LANGUAGES.values()),
    Option.THEME: lambda app: [
        tr(t.label) for t in app.ui.config.themes.values()
    ],
    Option.FONT: lambda app: [
        tr(f.label) for f in app.ui.config.fonts.values()
    ],
    Option.MENU_BACKGROUND: lambda _: [
        tr(label) for label in MENU_BACKGROUND_LABELS.values()
    ],
    Option.CURSOR: lambda _: [tr(label) for label in CURSOR_LABELS.values()],
    Option.SCREEN_SHAKE: lambda _: [
        tr(label) for label in SHAKE_LABELS.values()
    ],
}


def option_choices(app: App, option: Option) -> list[str]:
    """Everything an option's value can read, to size its button for.

    Returns:
        list[str]: Every value of an option that cycles through a few,
        else just the current one.

    """
    choices = _CHOICES.get(option)
    return choices(app) if choices else [option_value(app, option)]


def _change_number(app: App, option: Option, step: int) -> None:
    """Move the player limit or a volume."""
    s = app.settings
    if option is Option.LANGUAGE:
        codes = list(LANGUAGES)
        app.update_settings(
            language=cycle(codes, s.language or DEFAULT_LANGUAGE, step)
        )
        return
    if option is Option.MAX_PLAYERS:
        limit = cycle(PLAYER_LIMITS, s.max_players, step)
        app.update_settings(max_players=limit)
        return
    field = VOLUMES[option]
    value = getattr(s, field) + step * VOLUME_STEP
    app.update_settings(**{field: min(max(value, 0), MAX_VOLUME)})


def _change_display(app: App, option: Option, step: int) -> None:
    """Move the display mode, or the resolution of exclusive fullscreen."""
    s = app.settings
    if option is Option.DISPLAY_MODE:
        modes = list(DisplayMode)
        app.update_settings(display_mode=cycle(modes, s.display_mode, step))
        return
    width, height, refresh = cycle(
        resolution_choices(app.window.display),
        (s.fullscreen_width, s.fullscreen_height, s.fullscreen_refresh),
        step,
    )
    app.update_settings(
        fullscreen_width=width,
        fullscreen_height=height,
        fullscreen_refresh=refresh,
    )


def change_option(app: App, option: Option, step: int) -> None:
    """Move an option `step` values forward (or back), apply and save."""
    s = app.settings
    match option:
        case (
            Option.VSYNC
            | Option.LAN_ANNOUNCE
            | Option.HINTS
            | Option.BLOCK_PREVIEW
            | Option.SMOOTH_MOTION
            | Option.PAUSE_UNFOCUSED
            | Option.STEAM
        ):
            (field,) = OPTION_FIELDS[option]
            app.update_settings(**{field: not getattr(s, field)})
        case Option.DISPLAY_MODE | Option.RESOLUTION:
            _change_display(app, option, step)
        case Option.WINDOW_SIZE:
            width, height = cycle(
                WINDOW_SIZES, (s.window_width, s.window_height), step
            )
            app.update_settings(window_width=width, window_height=height)
        case Option.FPS_LIMIT:
            app.update_settings(fps_limit=cycle(FPS_LIMITS, s.fps_limit, step))
        case Option.THEME:
            names = app.ui.theme_names
            app.update_settings(theme=cycle(names, app.ui.theme_name, step))
        case Option.MENU_BACKGROUND:
            choices = list(MenuBackground)
            app.update_settings(
                menu_background=cycle(choices, s.menu_background, step)
            )
        case Option.GUI_SCALE:
            app.update_settings(gui_scale=next_gui_scale(app, step))
        case Option.FONT:
            current = app.ui.font_name(s.font)
            app.update_settings(font=cycle(app.ui.font_names, current, step))
        case Option.CURSOR | Option.SCREEN_SHAKE:
            # An enum setting goes through its values.
            (field,) = OPTION_FIELDS[option]
            now: StrEnum = getattr(s, field)
            # (`cast`: the `save` keyword of `update_settings` is a bool, and
            # a dict of settings must not be taken for passing it.)
            changes = cast(
                "dict[str, Any]", {field: cycle(list(type(now)), now, step)}
            )
            app.update_settings(**changes)
        case _:
            _change_number(app, option, step)


def set_volume(app: App, option: Option, fraction: float) -> None:
    """Set a volume from a mouse position along its slider.

    Settings are only applied when the volume changes, as dragging calls this
    for every mouse movement, and saved when the drag ends:
    every write waits for the disk.
    """
    steps = round(min(max(fraction, 0.0), 1.0) * MAX_VOLUME / VOLUME_STEP)
    value = steps * VOLUME_STEP
    field = VOLUMES[option]
    if value != getattr(app.settings, field):
        app.update_settings(save=False, **{field: value})


def set_text_option(app: App, option: Option, text: str) -> None:
    """Check a typed value, apply and save it.

    Raises:
        ValueError: The text is not a valid value; it says why.

    """
    if option is Option.PLAYER_NAME:
        name = " ".join(text.split())
        if not name:
            msg = tr("The name cannot be empty")
            raise ValueError(msg)
        app.update_settings(player_name=name[:MAX_NAME_LENGTH])
        return
    digits = text.strip()
    if not digits.isdecimal() or not 0 < int(digits) <= MAX_PORT:
        msg = tr("The port must be a number from 1 to {max}", max=MAX_PORT)
        raise ValueError(msg)
    app.update_settings(multiplayer_port=int(digits))


def reset_asks(app: App, page: Page) -> bool:
    """Whether Reset Page would lose something the player typed or set up.

    Values that a click cycles through are one click from coming back. The
    controls, the name and port and the packs in use are not.

    Returns:
        bool: True if Reset Page wants a second click on this page.

    """
    defaults = Settings()
    settings = app.settings
    match page:
        case Page.CONTROLS:
            return True
        case Page.MULTIPLAYER:
            return (
                settings.player_name != defaults.player_name
                or settings.multiplayer_port != defaults.multiplayer_port
            )
        case Page.RESOURCES:
            return bool(settings.resource_packs)
        case _:
            return False


def reset_page(app: App, page: Page, controls: Context) -> None:
    """Restore the defaults of one page and save.

    The controls page resets only the bindings of `controls`. The language
    stays: pressing Reset Page in Hungarian must not throw the player into
    English, which they may not read.
    """
    if page is Page.CONTROLS:
        app.keybinds[controls].reset()
        app.update_settings()
        return
    defaults = Settings()
    if page is Page.RESOURCES:
        app.update_settings(resource_packs=[])
        return
    changes = {
        field: getattr(defaults, field)
        for option in PAGE_OPTIONS[page]
        for field in OPTION_FIELDS[option]
        if field != "language"
    }
    app.update_settings(**changes)


class SettingsScene(Scene):
    """Every setting, on pages picked in a sidebar.

    Values: left click for the next value, right click for the previous.
    Volumes are sliders: click or drag. Names and ports are typed: click,
    type, then press Enter or click elsewhere; Escape cancels. Bindings:
    click a slot, then press a key, mouse button or wheel direction, with
    modifiers if wanted. Escape cancels, Backspace, Delete or a right click
    clears. Everything is applied and saved immediately.
    """

    reloads_packs = True
    drag_scrolls = True
    _tap: MouseButtonEvent | None = None
    """A finger's press, acted on when it lifts, unless it scrolled."""

    def __init__(
        self,
        app: App,
        back: Scene,
        *,
        in_game: bool = False,
        page: Page = Page.VIDEO,
        told: str = "",
    ) -> None:
        """Create the screen. `back` is shown again when leaving.

        `told` is said until a hint replaces it, like why the menu opened.
        """
        super().__init__(app)
        self.back = back
        self.controls = back.controls
        """Only the program the settings were opened from is editable."""
        self.in_game = in_game
        self.compact = False
        """Whether the buttons are lower, in a window that is very short."""
        self.tight = False
        """Whether the page buttons take fewer rows and the message a single
        line, in a window too short even for lower buttons."""
        self.page = page
        self.rows: list[Row] = []
        self.headings = True
        """Whether the controls have group headings: not where the table
        shows so few rows that a heading would take a good part of them."""
        self.scroll = 0.0
        self.capturing: BindRow | None = None
        self.capture_slot = 0
        self._capture_began = 0.0
        """When the capture started (`Window.time`), to ignore the tail of a
        trackpad scroll that was still coming in."""
        self._pending_modifier: int | None = None
        """Modifier key pressed while capturing, bound if released alone."""
        self.message = ""
        self._passive = {""}
        """Messages a hint always replaces: the page's note and the last
        value shown."""
        self._errors: set[str] = set()
        """Messages no hint replaces: what went wrong stays until changed."""
        self._owned: tuple[str, str | None] = ("", None)
        """The message last seen and the button or row the mouse or keyboard
        was on when it changed: what that control's click said stays while
        it is there, but hovering another one shows its hint."""
        self.discarding = False
        """Whether Quit Without Saving awaits a second click."""
        self.resetting = False
        """Whether Reset Page awaits a second click: it would wipe the keys,
        name, port or packs the player chose (`reset_asks`)."""
        self.dragging: Option | None = None
        """Volume whose slider is being dragged."""
        self.editing: Option | None = None
        """Option being typed into `field`."""
        self.field = TextField("setting", "", Rect(0, 0, 0, 0))
        self.icons: dict[str, moderngl.Texture] = {}
        """Pictures of the resource packs on the page, by pack."""
        self.ticks = 0
        self.panel = Rect(0, 0, 0, 0)
        self.table = TableLayout.placed(0, Rect(0, 0, 0, 0))
        self.value_width = 0.0
        """Width of the buttons that show an option's value."""
        self.gutter = PANEL_PADDING
        self.sidebar: list[Button] = []
        self.buttons: list[Button] = []
        self.focus = ButtonFocus()
        """Where the keyboard is: a page, a row or a footer button."""
        self.show_page(page, told)

    # Layout

    def show_page(self, page: Page, told: str = "") -> None:
        """Switch to a page, saying `told` rather than the page's own."""
        self.page = page
        self.rows = page_rows(
            self.app, page, self.controls, headings=self.headings
        )
        self.scroll = 0.0
        if (self.focus.focused(self._stops()) or "").startswith("row:"):
            self.focus.index = None
        self.capturing = None
        self.dragging = None
        self.editing = None
        note = CONTROLS_NOTE if page is Page.CONTROLS else ""
        if page is Page.CONTROLS and self.app.touch.enabled:
            note = TOUCH_CONTROLS_NOTE
        self.message = tr(PAGE_NOTES.get(page, note))
        if page is Page.AUDIO and self.app.audio.failed:
            self.message = tr(NO_SOUND_NOTE)
        if page is Page.RESOURCES and not self.rows:
            self.message = ""  # the table says what to do; no pack to click
        self._passive = {"", self.message}
        self.message = told or self.message
        if page is Page.RESOURCES and self.app.resource_notice:
            # What went wrong with the packs stands, hints do not cover it.
            self.message = self.app.resource_notice
        self._load_icons()
        self.layout()

    def _load_icons(self) -> None:
        """Make textures of the pictures (`pack.png`) of the listed packs."""
        self.release_icons()
        for row in self.rows:
            if not isinstance(row, PackRow) or not row.pack.usable:
                continue
            data = pack_icon(row.pack)
            if data is None:
                continue
            try:
                pixels = load_rgba(data)
            except pygame.error, ValueError:
                # A picture that is no picture, or claims to be huge.
                continue
            self.icons[row.pack.id] = create_texture(self.app.ctx, pixels)

    def release_icons(self) -> None:
        """Free the pack pictures."""
        for texture in self.icons.values():
            texture.release()
        self.icons.clear()

    def on_exit(self) -> None:
        """Free what the page holds on the GPU, and save a slider's value."""
        if self.dragging is not None:
            self.dragging = None
            self.app.update_settings()
        self.release_icons()

    def reload_packs(self) -> None:
        """Load the packs again, to see changes made to their files."""
        focused = self.focus.focused(self._stops())
        self.app.reload_resources()
        self.show_page(self.page)
        if focused is not None:
            # Showing the page again lets go of a row; the keyboard stays
            # where it was while the row is still there.
            self.focus.follow(focused, self._stops())
            if focused.startswith("row:") and self.focus.index is not None:
                self._reveal(int(focused.removeprefix("row:")))
        if self.app.resource_notice:
            self.complain(self.app.resource_notice)
        else:
            self.message = tr("Reloaded the resource packs")

    def layout(self) -> None:
        """Place the panel, sidebar, table and footer for the window size.

        The panel is as tall as the page needs, and the footer sits right
        under it, as wide as the panel: the page's own buttons on one row,
        those of the game behind (if any) on the next. In a window too
        small for the panel, it keeps the outer padding from the edges and
        the label column of the table gets narrower. Buttons that do not
        fit in one row go on further rows.
        """
        self.headings = True
        self._arrange()
        table = self.table
        if (
            any(isinstance(row, HeaderRow) for row in self.rows)
            and table.area.h < MIN_HEADED_ROWS * table.row_height
        ):
            self.headings = False
            self._arrange()

    def _arrange(self) -> None:
        """Place everything, with the rows as `headings` says."""
        focused = self.focus.focused(self._stops())
        if self.page in {Page.VIDEO, Page.CONTROLS}:
            self.rows = page_rows(
                self.app, self.page, self.controls, headings=self.headings
            )
        groups = self._footer_groups()
        width = self._panel_width()
        left = (self.app.screen[0] - width) / 2
        self.compact = self.tight = False
        place, block = self._best_footer(groups, left, width)
        # In a window too short even then, the buttons are made lower.
        if self._footer_room(block) < self._least_room():
            self.compact = True
            place, block = self._best_footer(groups, left, width)
        margin = block + 2 * self.app.ui.px(FOOTER_MARGIN)
        self._place_panel(margin)
        # The estimate may be off: lower buttons, then a closer page grid
        # and message, until the table shows a row.
        for step in ("compact", "tight"):
            if not self._starved() or getattr(self, step):
                continue
            setattr(self, step, True)
            place, block = self._best_footer(groups, left, width)
            margin = block + 2 * self.app.ui.px(FOOTER_MARGIN)
            self._place_panel(margin)
        top = self.panel.bottom + self.app.ui.px(FOOTER_MARGIN)
        self.buttons = place(groups, left, width, top)
        self.focus.follow(focused, self._stops())

    def _starved(self) -> bool:
        """Tell whether the panel is too short for what it holds.

        Returns:
            bool: True if the page has rows but the table shows none of
            them, or the page buttons run past the panel's bottom or into
            the message.

        """
        if any(b.rect.bottom > self.panel.bottom for b in self.sidebar):
            return True
        if not self._message_clear():
            # The page buttons would run into the message under them.
            return True
        return bool(self.rows) and not self.table.is_visible(0, 0)

    def _best_footer(
        self, groups: list[list[ButtonSpec]], left: float, width: float
    ) -> tuple[Callable[..., list[Button]], float]:
        """Choose how to place the footer: lined up, or flowed on.

        In a short window the buttons of every group flow on, each as
        wide as its label, when that leaves the panel more room.

        Returns:
            tuple: The method that places it, and the footer's height.

        """
        block = block_height(self._footer(groups, left, width, 0))
        loose = block_height(self._flowed(groups, left, width, 0))
        if self._footer_room(block) < self._least_room() and loose < block:
            return self._flowed, loose
        return self._footer, block

    def _high(self) -> float:
        """Height of a button here: lower in a window that is very short.

        Returns:
            float: Pixels.

        """
        style = self.app.ui
        height = style.button_height()
        return round(height * COMPACT_HEIGHT) if self.compact else height

    def _footer_room(self, block: float) -> float:
        """Tell how tall the panel can be above a footer of height `block`.

        Returns:
            float: Pixels.

        """
        px = self.app.ui.px
        return (
            self.app.screen[1] - px(PANEL_TOP) - block - 2 * px(FOOTER_MARGIN)
        )

    def _least_room(self) -> float:
        """Height the panel wants at least: page grid, a row and the message.

        Returns:
            float: Pixels.

        """
        style = self.app.ui
        pitch = self._high() + style.px(GAP)
        return (
            (self._grid_rows + 1) * pitch
            + self._message_height()
            + 2 * style.px(PANEL_PADDING)
        )

    def _flowed(
        self,
        groups: list[list[ButtonSpec]],
        left: float,
        width: float,
        top: float,
    ) -> list[Button]:
        """Place the footer buttons of every group in rows, side by side.

        Each button is as wide as its own label needs, and a row is as full
        as it can be, centered.

        Returns:
            list[Button]: Every button, in order.

        """
        text, style = self.app.text, self.app.ui
        chosen = [spec for group in groups for spec in group]
        widths = [
            min(group_width(text, [spec], style, 0.0), width)
            for spec in chosen
        ]
        gap, high = style.px(GAP), self._high()
        buttons: list[Button] = []
        for row, indices in enumerate(button_rows(widths, width, gap)):
            used = sum(widths[i] for i in indices) + gap * (len(indices) - 1)
            x = left + (width - used) / 2
            for i in indices:
                rect = aligned_rect(
                    (x, top + row * (high + gap)), (widths[i], high)
                )
                buttons.append(Button(chosen[i].id, chosen[i].label, rect))
                x += widths[i] + gap
        return buttons

    def _stops(self) -> list[Button]:
        """Everything the keyboard can be on: pages, rows, then the footer.

        Returns:
            list[Button]: A stop for each row, with the id `row:<index>`.

        """
        rows = [
            Button(
                f"row:{index}", "", self.table.span_rect(index, self.scroll)
            )
            for index, row in enumerate(self.rows)
            if not isinstance(row, HeaderRow)
        ]
        return [*self.sidebar, *rows, *self.buttons]

    def _footer(
        self,
        groups: list[list[ButtonSpec]],
        left: float,
        width: float,
        top: float,
    ) -> list[Button]:
        """Place groups of footer buttons in rows under each other.

        Every button is as wide as the widest needs, so the rows line up.

        Returns:
            list[Button]: Every group's buttons, in order.

        """
        text, style = self.app.text, self.app.ui
        each = group_width(text, [b for g in groups for b in g], style)
        area = RowArea(
            left, top, width, minimum=min(each, width), height=self._high()
        )
        buttons: list[Button] = []
        for group in groups:
            if not group:
                continue
            row = button_row(group, text, style, replace(area, top=top))
            buttons += row
            top += block_height(row) + style.px(GROUP_GAP)
        return buttons

    def _panel_width(self) -> float:
        """Width of the panel: room for the sidebar and the table.

        Returns:
            float: Pixels, no wider than the window minus its padding.

        """
        style = self.app.ui
        return min(
            self._ideal_width(),
            self.app.screen[0] - 2 * style.px(style.outer_padding),
        )

    def _ideal_width(self) -> float:
        """Width the panel would like: the sidebar, the table and padding.

        Returns:
            float: Pixels.

        """
        return (
            self._sidebar_width()
            + self._table_width()
            + 3 * self.app.ui.px(PANEL_PADDING)
        )

    def _table_width(self) -> float:
        """Width of the table: the usual one, or wider for long text.

        The panel must not change width from page to page, or the page
        buttons jump sideways: so the table is as wide as the widest page
        of option rows needs, which do not shrink with the GUI scale.

        Returns:
            float: Pixels.

        """
        usual = round(TABLE_WIDTH * self.app.ui.scale)
        return max(
            usual,
            *(
                self._rows_width(rows)
                for rows in (
                    self.rows,
                    *(
                        page_rows(self.app, page, self.controls)
                        for page in OPTION_PAGES
                        if page is not self.page
                    ),
                )
            ),
        )

    def _rows_width(self, rows: list[Row]) -> float:
        """Width a page of option rows wants for its table.

        Returns:
            float: Pixels; 0 for a page with other rows.

        """
        labels = self._option_labels(rows)
        if not labels:
            return 0.0
        return (
            self._label_need(labels)
            + self.app.ui.px(TABLE_GAP)
            + self._least_values(rows)
        )

    def _label_need(self, labels: list[str]) -> float:
        """Width the longest of some row labels needs.

        Returns:
            float: Pixels, with the gap before the buttons.

        """
        ui = self.app.ui
        size = ui.font(ROW_LABEL_SIZE)
        return ui.px(LABEL_GAP) + max(
            self.app.text.measure(text, size)[0] for text in labels
        )

    def _option_labels(self, rows: list[Row] | None = None) -> list[str]:
        """Name the rows of the page, if all of them are options.

        Returns:
            list[str]: Row labels; empty for a page with other rows.

        """
        rows = self.rows if rows is None else rows
        options = [r.option for r in rows if isinstance(r, OptionRow)]
        if not options or len(options) != len(rows):
            return []
        return [tr(option) for option in options]

    def _least_values(self, rows: list[Row] | None = None) -> float:
        """Room the buttons and sliders of the page need beside the labels.

        Returns:
            float: Pixels.

        """
        rows = self.rows if rows is None else rows
        slider = (
            self._slider_label_width() + self.app.ui.px(SLIDER_MIN_WIDTH)
            if any(
                isinstance(r, OptionRow) and r.option in VOLUMES for r in rows
            )
            else 0
        )
        return max(self._wide_value(rows), slider)

    def _slider_label_width(self) -> float:
        """Room right of a slider for its value, at the widest.

        Returns:
            float: Pixels.

        """
        ui = self.app.ui
        widest = self.app.text.measure(
            f"{MAX_VOLUME}%", ui.font(SLIDER_VALUE_SIZE)
        )[0]
        return max(
            ui.px(SLIDER_LABEL_WIDTH), widest + ui.px(SLIDER_HEIGHT * 2)
        )

    def _content_height(
        self, pitch: float, lines: int = 1, *, grid: bool = False
    ) -> float:
        """Height the panel's content needs: the sidebar or the page.

        Pages with a few options are all as tall as the longest of them, so
        the panel does not jump while switching between them.

        Returns:
            float: Pixels, without the panel's padding.

        """
        pages = len(Page)
        px = self.app.ui.px
        sidebar = pages * pitch - px(GAP)
        rows = max(len(self.rows), *(len(o) for o in PAGE_OPTIONS.values()))
        table = rows * pitch * lines + self._message_height()
        if grid:
            return self._grid_rows * pitch + table
        return max(sidebar, table)

    @property
    def _message_lines(self) -> int:
        """Lines the message may wrap to: fewer in a very short window."""
        return 1 if self.tight else MESSAGE_LINES

    @property
    def _grid_columns(self) -> int:
        """Columns of the page buttons above the table."""
        return TIGHT_GRID_COLUMNS if self.tight else PAGE_GRID_COLUMNS

    @property
    def _grid_rows(self) -> int:
        """Rows of the page buttons above the table."""
        return -(-len(Page) // self._grid_columns)

    def _message_height(self) -> float:
        """Height of the message under the table: its lines, wrapped.

        Returns:
            float: Pixels, at least `MESSAGE_HEIGHT` scaled.

        """
        ui = self.app.ui
        line = self.app.text.measure("Mg", ui.font(MESSAGE_SIZE))[1]
        lines = self._message_lines
        return max(ui.px(MESSAGE_HEIGHT), lines * line + ui.px(GAP))

    def _message_top(self) -> float:
        """Where the room of the message under the table starts.

        Returns:
            float: Pixels from the window's top.

        """
        return self.panel.bottom - self.gutter - self._message_height()

    def _message_clear(self) -> bool:
        """Tell whether the message has room under the page buttons.

        Returns:
            bool: False in a window so short that, with the pause menu's
            buttons, the panel has no room for the message: it is left out
            rather than written over the buttons.

        """
        top = self._message_top()
        return all(b.rect.bottom <= top + FIT_SLACK for b in self.sidebar)

    def _hint(self) -> str:
        """Explain what the keyboard focus or the mouse is on.

        Returns:
            str: The row's or button's explanation; empty where there is
            none, while typing or binding, and in a window so short that
            the message has a single line.

        """
        if self.tight or self.editing is not None or self.capturing:
            return ""
        active = self._hover_id()
        if active is None:
            return ""
        if active.startswith("row:"):
            return self._row_hint(int(active.removeprefix("row:")))
        if active == "back":
            return self._resume_hint()
        if active == "menu" and self._is_guest():
            return tr("Leaves the server and goes to the main menu.")
        return self._button_hint(active)

    def _button_hint(self, button_id: str) -> str:
        """Explain a footer button.

        Returns:
            str: What it does; empty where there is nothing to say.

        """
        if button_id == "lancopy" and isinstance(self.back, PlayScene):
            return tr(
                "Others on your network join at {address}. Click to copy it. "
                "If they cannot connect, allow the game through your "
                "firewall.",
                address=self.back.lan_address,
            )
        hint = tr(BUTTON_HINTS[button_id]) if button_id in BUTTON_HINTS else ""
        if button_id in {"menu", "discard"} and self._others_playing():
            hint += " " + tr("The other players are disconnected.")
        return hint

    def _resume_hint(self) -> str:
        """Explain the Resume button.

        Returns:
            str: Where it goes, and that the game did not wait if so; empty
            outside the pause menu.

        """
        if not self.in_game:
            return ""
        if self._runs_on():
            return f"{tr(BACK_HINT)} {tr(GOES_ON_HINT)}"
        return tr(BACK_HINT)

    def _runs_on(self) -> bool:
        """Whether the game behind goes on while this menu is open.

        Returns:
            bool: True in a game joined or hosted to the network; a single
            player game waits.

        """
        back = self.back
        return (
            self.in_game
            and isinstance(back, PlayScene)
            and (back.server is None or back.server.port is not None)
        )

    def _others_playing(self) -> bool:
        """Whether the hosted game behind has players besides the host.

        Returns:
            bool: True when leaving would disconnect somebody.

        """
        back = self.back
        return (
            self.in_game
            and isinstance(back, PlayScene)
            and back.server is not None
            and back.server.player_count > 1
        )

    def _is_guest(self) -> bool:
        """Whether the game behind is somebody else's server.

        Returns:
            bool: True in a game joined, not hosted.

        """
        back = self.back
        return (
            self.in_game
            and isinstance(back, PlayScene)
            and back.server is None
        )

    def _hosting_now(self) -> bool:
        """Whether the game behind is already open to the network or friends.

        Returns:
            bool: True once it listens, or Steam friends may join.

        """
        back = self.back
        return (
            self.in_game
            and isinstance(back, PlayScene)
            and back.server is not None
            and (back.server.port is not None or back.friends_open)
        )

    def _row_hint(self, index: int) -> str:
        """Explain a row.

        Returns:
            str: What the option does, or what the pack says of itself.

        """
        match self.rows[index] if index < len(self.rows) else None:
            case OptionRow(Option.STEAM) if (
                self.app.settings.steam
                and not self.app.steam.available
                # Switched on since the game started: the hint already says
                # it applies after a restart, "turned off" would contradict.
                and self.app.steam.unavailable != tr(TURNED_OFF)
            ):
                return (
                    tr(OPTION_HINTS[Option.STEAM])
                    + " "
                    + tr(
                        "Right now: {reason}.",
                        reason=self.app.steam.unavailable,
                    )
                )
            case OptionRow(option) if option in OPTION_HINTS:
                hint = tr(OPTION_HINTS[option])
                if option in HOSTING_OPTIONS and self._hosting_now():
                    hint += " " + tr(HOSTING_NOW_HINT)
                return hint
            case PackRow() as pack_row:
                info = pack_row.pack
                note = pack_note(info)
                if self._pack_label(info) == info.name:
                    return note
                # A long name is cut in the list; the hint has it whole.
                return f"{info.name}: {note}" if note else info.name
            case _:
                return ""

    def complain(self, text: str) -> None:
        """Show what went wrong. No hint replaces it until it changes."""
        self.message = text
        self._errors.add(text)

    def _hover_id(self) -> str | None:
        """Find what the keyboard focus or the mouse is on.

        Returns:
            str | None: Its id, `None` where there is nothing.

        """
        active = self.focus.focused(self._stops())
        if active is None:
            mouse = self.app.window.mouse_pos
            row = self.table.row_at(mouse, self.scroll)
            active = (
                hit_button(self.buttons, mouse)
                if row is None
                else f"row:{row}"
            )
        return active

    def _shown_message(self) -> str:
        """Pick the line under the table: a hint, unless a message stands.

        A hint replaces the page's note and the value just set. It also
        replaces what a click said (but not an error), once another
        control than the one clicked is under the mouse or the keyboard;
        the message comes back when that ends.

        Returns:
            str: The hint, or the message.

        """
        message = self.message
        if message in self._errors:
            return message
        active = self._hover_id()
        if message != self._owned[0]:
            self._owned = (message, active)
        if message not in self._passive:
            if active is None or active == self._owned[1]:
                return message
            self._owned = (message, None)
        return self._hint() or message

    def _draw_message(self) -> None:
        """Write the message under the table, wrapped to the panel.

        It lies under the sidebar too, where long messages have room. What
        does not fit in `MESSAGE_LINES` is cut with an ellipsis.
        """
        message = self._shown_message()
        if not message or not self._message_clear():
            return
        app = self.app
        style = app.ui
        size = style.font(MESSAGE_SIZE)
        room = self.panel.w - 2 * self.gutter
        lines = wrap_to_width(app.text, message, size, room)
        count = self._message_lines
        if len(lines) > count:
            rest = " ".join(lines[count - 1 :])
            lines = [
                *lines[: count - 1],
                app.text.fit(rest, size, room),
            ]
        height = self._message_height()
        step = height / count
        top = self._message_top()
        # What a click did or what went wrong stands out from a hint, as it
        # does on the worlds and new world screens.
        told = self.message not in self._passive
        color = rgba(style.color("accent" if told else "text_dim"))
        # A single line sits in the middle of the room, as it always did.
        top += (count - len(lines)) * step / 2
        for number, line in enumerate(lines):
            self._text(
                line,
                (self.panel.x + self.gutter, top + (number + 0.5) * step),
                TextStyle(size, color, Anchor.MIDDLE_LEFT),
            )

    def _place_panel(self, bottom_margin: float) -> None:
        """Place the panel, the sidebar in it and the table beside that."""
        w, h = self.app.screen
        style = self.app.ui
        px = style.px
        pitch = self._high() + px(GAP)
        sidebar_width = self._sidebar_width()
        width = self._panel_width()
        self.gutter = (
            px(PANEL_PADDING)
            if width == self._ideal_width()
            else px(style.outer_padding)
        )
        room = max(h - px(PANEL_TOP) - bottom_margin, 0)
        inner = width - 2 * self.gutter
        # In a window too narrow for both, the pages go in a grid above.
        narrow = inner - sidebar_width - self.gutter < px(NARROW_TABLE)
        # Beside the sidebar first, then the labels above their buttons, then
        # the pages in a grid so the table gets the whole width.
        table_left, top = 0.0, 0.0
        tries = [(narrow, False), (narrow, True)]
        if not narrow:
            tries.append((True, True))
        for grid, stacked in tries:
            wanted = 2 * self.gutter + self._content_height(
                pitch, 2 if stacked else 1, grid=grid
            )
            self.panel = Rect(
                (w - width) / 2, px(PANEL_TOP), width, min(wanted, room)
            )
            left = self.panel.x + self.gutter
            top = self.panel.y + self.gutter
            if grid:
                self.sidebar = self._page_grid(left, top, inner, pitch)
                table_left = left
                top += self._grid_rows * pitch
            else:
                self.sidebar = button_stack(
                    specs((f"page:{page}", tr(page)) for page in Page),
                    self.app.text,
                    self.app.ui,
                    StackArea(
                        left,
                        top,
                        width=sidebar_width,
                        spacing=pitch,
                        height=pitch - px(GAP),
                    ),
                )
                table_left = left + sidebar_width + self.gutter
            self._place_table(table_left, top, pitch, stacked=stacked)
            if not self._labels_cut() and self._pages_fit():
                break
        if self.table.stacked and self._starved():
            # Not even one stacked row fits: beside its buttons a label is
            # cut, but the row can be used.
            self._place_table(table_left, top, pitch, stacked=False)
        self.scroll = self.table.clamp_scroll(self.scroll)

    def _pages_fit(self) -> bool:
        """Tell whether the page buttons end in the panel, above the message.

        Returns:
            bool: False where the panel is too short for them, which makes
            the layout try the grid above the table.

        """
        bottom = max((b.rect.bottom for b in self.sidebar), default=0.0)
        return bottom <= self._message_top() + FIT_SLACK

    def _page_grid(
        self, left: float, top: float, width: float, pitch: float
    ) -> list[Button]:
        """Place the page buttons in columns.

        Returns:
            list[Button]: One per page, in reading order.

        """
        px = self.app.ui.px
        columns = self._grid_columns
        widths = self._grid_widths(width - (columns - 1) * px(GAP))
        starts = [left + sum(widths[:c]) + c * px(GAP) for c in range(columns)]
        return [
            Button(
                f"page:{page}",
                self._page_label(page),
                Rect(
                    starts[i % columns],
                    top + (i // columns) * pitch,
                    widths[i % columns],
                    pitch - px(GAP),
                ),
            )
            for i, page in enumerate(Page)
        ]

    def _page_label(self, page: Page) -> str:
        """Name a page on its button in the grid.

        Returns:
            str: The page's name; a short one for the longest, when the grid
            has three columns and would cut it.

        """
        if page is Page.RESOURCES and self._grid_columns > PAGE_GRID_COLUMNS:
            return tr("Packs")
        return tr(page)

    def _grid_widths(self, room: float) -> list[float]:
        """Split the width of the page grid between its columns.

        Columns are alike, unless a label would be cut: then each column
        takes what its longest label needs, and shrinks only if all of
        them together do not fit.

        Returns:
            list[float]: One width per column.

        """
        columns = self._grid_columns
        equal = room / columns
        text, style = self.app.text, self.app.ui
        need = [
            group_width(
                text,
                specs(
                    (f"page:{p}", self._page_label(p))
                    for p in list(Page)[c::columns]
                ),
                style,
                0.0,
            )
            for c in range(columns)
        ]
        if max(need) <= equal:
            return [equal] * columns
        total = sum(need)
        if total >= room:
            return [room * n / total for n in need]
        spare = (room - total) / columns
        return [n + spare for n in need]

    def _place_table(
        self, left: float, top: float, pitch: float, *, stacked: bool
    ) -> None:
        """Place the table of rows right of the sidebar.

        A `stacked` table puts each label above its buttons, in rows twice
        as tall, for when the labels do not fit beside them.
        """
        style = self.app.ui
        area = Rect(
            left,
            top,
            self.panel.right - self.gutter - left,
            max(self._message_top() - top, 0),
        )
        table = TableLayout.placed(
            len(self.rows), area, pitch, scale=style.scale
        )
        if stacked:
            table = replace(
                table,
                row_height=2 * pitch,
                label_width=0.0,
                cell_width=(area.w - table.columns * table.gap)
                / table.columns,
                stacked=True,
                short_rows=frozenset(
                    i
                    for i, row in enumerate(self.rows)
                    if isinstance(row, HeaderRow)
                ),
                short_height=pitch,
            )
        self.table = table
        self.value_width = self._value_width()
        if not stacked:
            self.table = self._with_room_for_labels(table)

    def _labels_cut(self) -> bool:
        """Whether a label of the page is too long for its column.

        Returns:
            bool: True if some label would be shortened.

        """
        text, ui = self.app.text, self.app.ui
        room = self.table.label_room - ui.px(LABEL_GAP)
        size = ui.font(ROW_LABEL_SIZE)
        return any(
            text.measure(label, size)[0] > room for label in self._row_labels()
        )

    def _row_labels(self) -> list[str]:
        """List the labels of the rows that have one.

        Returns:
            list[str]: Option names and key binding names.

        """
        labels = []
        for row in self.rows:
            if isinstance(row, OptionRow):
                labels.append(tr(row.option))
            elif isinstance(row, BindRow):
                labels.append(row.action.label)
        return labels

    def _with_room_for_labels(self, table: TableLayout) -> TableLayout:
        """Give long labels the space the value buttons do not use.

        Only a page of option rows is changed, and only when a label would
        be cut: the label column grows into the button columns, which keep
        room for the widest value and for a slider.

        Returns:
            TableLayout: `table`, with a wider label column if needed.

        """
        labels = self._option_labels()
        if not labels:
            return self._with_room_for_bindings(table)
        wanted = self._label_need(labels)
        span = table.cell_width * table.columns + table.gap
        keep = max(self.value_width, self._least_values())
        extra = min(wanted - table.label_width, span - keep)
        if extra <= 0:
            return table
        cell = (span - extra - table.gap) / table.columns
        return replace(
            table,
            cell_width=cell,
            label_width=table.area.w - table.columns * (cell + table.gap),
        )

    def _with_room_for_bindings(self, table: TableLayout) -> TableLayout:
        """Widen the binding buttons so no key name is cut, if labels allow.

        A name like "Mouse Middle" does not fit the standard cell in a small
        window. The label column gives up what its own longest label does
        not need.

        Returns:
            TableLayout: `table`, with wider cells if needed and possible.

        """
        binds = [row for row in self.rows if isinstance(row, BindRow)]
        names = [
            binding.label
            for row in binds
            for binding in self.app.keybinds[row.context].slots(row.action)
            if binding
        ]
        if not names:
            return table
        wanted = fitted_width(self.app.text, names, self.app.ui)
        most = (
            table.area.w - self._label_need([r.action.label for r in binds])
        ) / table.columns - table.gap
        cell = min(wanted, most)
        if cell <= table.cell_width:
            return table
        return replace(
            table,
            cell_width=cell,
            label_width=table.area.w - table.columns * (cell + table.gap),
        )

    def _sidebar_width(self) -> float:
        """Fit the page buttons to the longest page name.

        Returns:
            float: Pixels.

        """
        names = [tr(page) for page in Page]
        return fitted_width(self.app.text, names, self.app.ui)

    def _value_width(self) -> float:
        """Width of the value buttons of the page, all alike.

        Wide enough for the longest value any of them can show, so they
        line up and keep their size while the values change; no wider than
        the table has room for.

        Returns:
            float: Pixels.

        """
        room = self.table.cell_width * self.table.columns + self.table.gap
        return min(self._wide_value(), room)

    def _wide_value(self, rows: list[Row] | None = None) -> float:
        """Width of the widest value any button on the page can show.

        Returns:
            float: Pixels.

        """
        rows = self.rows if rows is None else rows
        labels = [
            label
            for row in rows
            if isinstance(row, OptionRow) and row.option not in VOLUMES
            for label in option_choices(self.app, row.option)
        ]
        return fitted_width(self.app.text, labels, self.app.ui)

    def value_rect(self, index: int) -> Rect:
        """Button of the value in an option row.

        Returns:
            Rect: Screen rectangle, at the left of the row's buttons.

        """
        span = self.table.span_rect(index, self.scroll)
        return Rect(span.x, span.y, min(self.value_width, span.w), span.h)

    def _footer_groups(self) -> list[list[ButtonSpec]]:
        """Make the footer's rows of buttons, sized for every label they show.

        The buttons are all as wide as the widest, so one that changes its
        label (to ask "Sure?", or to cycle the difficulty) must not make
        the rest of the footer shift under the pointer.

        Returns:
            list[list[ButtonSpec]]: The page's row, then the game's.

        """
        other_labels = {
            "reset": (tr("Reset Page"), tr("Sure?")),
            "discard": (tr("Quit Without Saving"), tr("Sure?")),
            "lan": (tr("Open to LAN"), tr("Copy LAN Address")),
            "difficulty": tuple(
                tr("Difficulty: {value}", value=tr(difficulty.label))
                for difficulty in Difficulty
            ),
            "friends": (tr("Open to Friends"), tr("Close to Friends")),
        }
        return [
            [
                replace(spec, others=other_labels.get(spec.id, ()))
                for spec in specs(entries)
            ]
            for entries in (self._footer_entries(), self._game_entries())
        ]

    def _footer_entries(self) -> list[tuple[str, str]]:
        """Footer buttons of the page, left to right.

        Returns:
            list[tuple[str, str]]: Button ids and labels.

        """
        reset = tr("Sure?") if self.resetting else tr("Reset Page")
        back = tr("Resume") if self.in_game else tr("Back")
        entries = [("reset", reset), ("back", back)]
        if self.page is Page.CONTROLS and self.app.touch.enabled:
            entries = [("back", back)]  # nothing there to reset
        if self.page is Page.RESOURCES:
            if not self.rows:
                entries = [("back", back)]  # no pack to switch off
            entries[-1:-1] = [
                ("folder", tr("Open Folder")),
                ("reload", tr("Reload (F5)")),
            ]
        return entries

    def _game_entries(self) -> list[tuple[str, str]]:
        """Buttons for the game behind, if opened from one, on their own row.

        Returns:
            list[tuple[str, str]]: Button ids and labels.

        """
        back = self.back
        if not self.in_game or not isinstance(back, PlayScene):
            return []
        achievements = ("achievements", tr("Achievements"))
        if back.server is None:
            return [
                achievements,
                ("copy", tr("Save World Copy")),
                ("menu", tr("Leave Server")),
            ]
        entries: list[tuple[str, str]] = [achievements]
        if back.can_open_to_lan:
            entries.append(("lan", tr("Open to LAN")))
        elif back.lan_address is not None:
            entries.append(("lancopy", tr("Copy LAN Address")))
        entries.append((
            "difficulty",
            tr(
                "Difficulty: {value}",
                value=tr(back.server.game.difficulty.label),
            ),
        ))
        if back.can_invite_friends:
            friends = (
                tr("Close to Friends")
                if back.friends_open
                else tr("Open to Friends")
            )
            entries.extend([
                ("invite", tr("Invite Friends")),
                ("friends", friends),
            ])
        return [
            *entries,
            ("menu", tr("Save & Quit")),
            (
                "discard",
                tr("Sure?") if self.discarding else tr("Quit Without Saving"),
            ),
        ]

    @property
    def hosted_game(self) -> PlayScene | None:
        """The game behind, if it may still be opened to the network."""
        back = self.back
        if isinstance(back, PlayScene) and back.can_open_to_lan:
            return back
        return None

    def _open_to_lan(self) -> None:
        game = self.hosted_game
        if game is None:
            return
        address = game.open_to_lan()
        if address is None:
            self.complain(game.notice)
            self.layout()
            return
        joined = tr(
            "Others on your network can join at {address}", address=address
        )
        # The note is a sentence of its own: close the one before it.
        self.message = (
            f"{joined}. {game.lan_note}" if game.lan_note else joined
        )
        self.layout()

    def _copy_lan_address(self, game: PlayScene) -> None:
        """Put the address others join at on the clipboard."""
        address = game.lan_address
        if address is None:
            return
        self.app.window.clipboard = address
        self.message = tr("Copied {address}", address=address)
        self.layout()

    def _change_difficulty(self, game: PlayScene) -> None:
        """Make the hosted world one step harder, easy again after hard."""
        if game.server is None:
            return
        server = game.server
        server.set_difficulty(
            server.game.difficulty.next.value,
            self.complain,
        )
        self.message = tr(
            "The difficulty is now {value}",
            value=tr(server.game.difficulty.label),
        )
        self.layout()

    def _click_friends_button(self, button_id: str, game: PlayScene) -> None:
        if button_id == "invite":
            self.message = game.invite_friends()
        elif game.friends_open:
            game.close_to_friends()
            self.message = tr("Friends can no longer join (players stay)")
        elif game.open_to_friends():
            self.message = tr("Steam friends can join from their friends list")
        else:
            self.complain(tr(STEAM_GONE))
        self.layout()

    def row_index(self, row: Row) -> int:
        """Position of a row on the current page.

        Returns:
            int: Row index.

        """
        return self.rows.index(row)

    # Input

    def _leave(self) -> None:
        self.app.switch(self.back)

    def _assign(self, binding: Binding | None) -> None:
        if self.capturing is None:
            return
        row, slot = self.capturing, self.capture_slot
        self.capturing = None
        self._pending_modifier = None
        try:
            lost = self.app.keybinds[row.context].bind(
                row.action, slot, binding
            )
        except ValueError as e:
            self.complain(str(e))
            return
        action = row.action
        if binding is None:
            self.message = tr("Cleared {name}", name=action.label)
        elif lost is not None:
            self.message = tr(
                "{key} was moved from {old} to {new}",
                key=binding.label,
                old=lost.label,
                new=action.label,
            )
            if not any(self.app.keybinds[row.context].slots(lost)):
                self.message += " " + tr(
                    "({old} has no key now)", old=lost.label
                )
        else:
            self.message = tr(
                "{name}: {value}", name=action.label, value=binding.label
            )
        self.app.update_settings()

    def _begin_capture(self, row: BindRow, slot: int) -> None:
        self.capturing, self.capture_slot = row, slot
        self._capture_began = Window.time()

    def _other_slot(self, pos: tuple[float, float]) -> BindRow | None:
        """Find the key slot under a position, other than the one waited on.

        Returns:
            BindRow | None: Its row; `None` where there is no such slot.

        """
        cell = self.table.cell_at(pos, self.scroll)
        if cell is None or cell[1] >= SLOTS:
            return None
        row = self.rows[cell[0]]
        if not isinstance(row, BindRow):
            return None
        if row == self.capturing and cell[1] == self.capture_slot:
            return None
        return row

    def _on_capture(self, event: Event) -> None:
        match event:
            case ScrollEvent() if (
                Window.time() - self._capture_began < CAPTURE_SCROLL_GRACE
            ):
                # Momentum of the scroll that brought the row into view.
                pass
            case KeyEvent(key=keys.KEY_ESCAPE) if event.pressed:
                self.capturing = None
                self._pending_modifier = None
                self.message = tr("Canceled")
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
                and hit_button(self.sidebar + self.buttons, event.pos)
            ):
                # Clicking a page or Back means leaving the slot alone, not
                # binding Mouse Left (and taking it from Use item).
                self.capturing = None
                self._pending_modifier = None
                self.message = tr("Canceled")
                self._click_button(event.pos)
            case MouseButtonEvent(
                button=keys.MOUSE_BUTTON_LEFT | keys.MOUSE_BUTTON_RIGHT
            ) if event.pressed and (row := self._other_slot(event.pos)):
                # A click on another slot moves there; it does not bind the
                # mouse button to this one (taking Mouse Left from Use item).
                self._click_binding(row, event)
            case KeyEvent(key=key) if event.pressed and key in {
                keys.KEY_BACKSPACE,
                keys.KEY_DELETE,
            }:
                self._assign(None)
            case KeyEvent(key=key) if event.pressed and key in MODIFIER_KEYS:
                # Wait: it may be the start of a combination like Ctrl+S.
                self._pending_modifier = key
            case KeyEvent(key=key, action=keys.RELEASE) if (
                key == self._pending_modifier
            ):
                self._assign(Binding.key(key))
            case _:
                binding = Binding.from_event(event)
                if binding is not None:
                    self._assign(binding)
                elif isinstance(event, KeyEvent) and event.pressed:
                    self.message = tr(
                        "That key cannot be used. "
                        "Press another, or Esc to cancel."
                    )

    def _option_message(self, option: Option) -> str:
        """Tell an option's name and its value.

        Returns:
            str: For the message line.

        """
        line = tr(
            "{name}: {value}",
            name=tr(option),
            value=option_value(self.app, option),
        )
        if option is Option.STEAM:
            line += " " + tr("(takes effect on the next start)")
        self._passive.add(line)
        return line

    def _preview(self, option: Option) -> None:
        """Make a click at the new volume, to hear what a slider set.

        Music and ambience are heard as they are; only the effects, and the
        master volume over them, are silent until something happens.
        """
        if option in {Option.MASTER_VOLUME, Option.EFFECTS_VOLUME}:
            self.app.audio.play("ui_click", self.app.settings)

    def _drag_to(self, x: float) -> None:
        """Move the dragged slider to screen position `x`."""
        option = self.dragging
        if option is None:
            return
        track = self.slider_rect(self.row_index(OptionRow(option)))
        set_volume(self.app, option, (x - track.x) / track.w)
        self.message = self._option_message(option)

    def _grab_slider(
        self, index: int, option: Option, event: MouseButtonEvent
    ) -> None:
        """Start dragging a slider pressed on its track or knob."""
        if event.button != keys.MOUSE_BUTTON_LEFT:
            return
        track = self.slider_rect(index)
        # The knob reaches past the ends of the track.
        reach = SLIDER_KNOB / 2
        if track.x - reach <= event.pos[0] <= track.right + reach:
            self.dragging = option
            self._drag_to(event.pos[0])

    def _start_editing(self, option: Option) -> None:
        self.editing = option
        self.field = TextField(
            "setting",
            "",
            Rect(0, 0, 0, 0),
            option_value(self.app, option),
            TEXT_OPTIONS[option],
        )
        self.message = tr("Type, then press Enter. Esc cancels.")

    def _finish_editing(self) -> bool:
        """Save what was typed.

        Returns:
            bool: False if it is not a valid value; `message` says why.

        """
        option = self.editing
        if option is None:
            return True
        try:
            set_text_option(self.app, option, self.field.text)
        except ValueError as error:
            self.complain(str(error))
            return False
        self.editing = None
        self.message = self._option_message(option)
        self.layout()
        return True

    def _on_typing(self, event: KeyEvent) -> None:
        if event.action not in {keys.PRESS, keys.REPEAT}:
            return
        match event.key:
            case keys.KEY_ESCAPE:
                self.editing = None
                self.message = tr("Canceled")
            case keys.KEY_ENTER | keys.KEY_KP_ENTER:
                self._finish_editing()
            case _:
                self._edit_key(event)

    def _edit_key(self, event: KeyEvent) -> None:
        if event.key == keys.KEY_V and event.mods & CTRL:
            self._type(self.app.window.clipboard)
        else:
            self.field.handle_window_key(
                event.key, event.mods, self.app.window
            )

    def _type(self, chars: str) -> None:
        if self.editing is Option.PORT:
            chars = "".join(c for c in chars if c.isdecimal())
        self.field.type(chars)

    def _click_option(
        self, index: int, option: Option, event: MouseButtonEvent
    ) -> None:
        if option in VOLUMES:
            self._grab_slider(index, option, event)
            return
        if not self.value_rect(index).contains_point(*event.pos):
            return
        if option in TEXT_OPTIONS:
            if option is Option.PLAYER_NAME and self.app.steam_name:
                self.message = tr(
                    "Your name comes {note}", note=tr(STEAM_NAME_NOTE)
                )
            elif event.button == keys.MOUSE_BUTTON_LEFT:
                self._start_editing(option)
            return
        step = 1 if event.button == keys.MOUSE_BUTTON_LEFT else -1
        change_option(self.app, option, step)
        self.message = self._option_message(option)
        # New sizes: the window's, the text's on the buttons, the options
        # the display mode leaves out, or the room the longest value needs.
        self.layout()

    def _click_binding(self, row: BindRow, event: MouseButtonEvent) -> None:
        cell = self.table.cell_at(event.pos, self.scroll)
        if cell is None:
            return
        self._begin_capture(row, cell[1])
        if event.button == keys.MOUSE_BUTTON_RIGHT:
            self._assign(None)
        else:
            self._tell_capturing()

    def _tell_capturing(self) -> None:
        self.message = tr(
            "Press a key, mouse button or wheel (modifiers allowed). "
            "Esc cancels, Backspace clears."
        )

    def _click_pack(self, row: PackRow, event: MouseButtonEvent) -> None:
        cell = self.table.cell_at(event.pos, self.scroll)
        info = row.pack
        if cell is None or not info.usable:
            if not info.usable:
                self._tell_broken(info)
            return
        right = event.button == keys.MOUSE_BUTTON_RIGHT
        self._use_pack(row, None if cell[1] == 0 else (1 if right else -1))

    def _tell_broken(self, info: PackInfo) -> None:
        self.message = tr(
            "{name}: {value}",
            name=info.name,
            value=translate_line(info.problem),
        )

    def _use_pack(self, row: PackRow, move: int | None) -> None:
        """Turn a pack on or off (`move` of `None`), or move it in the list."""
        info = row.pack
        if move is None:
            toggle_pack(self.app, info.id)
            # What is wrong with the pack itself comes before what is wrong
            # with some of its files.
            if info.warning:
                self.message = pack_note(info)
            elif self.app.resource_notice:
                self.complain(self.app.resource_notice)
            else:
                self.message = pack_note(info)
        elif row.position is not None:
            move_pack(self.app, info.id, move)
            self.complain(self.app.resource_notice)
        scroll, message = self.scroll, self.message
        keyboard = (self.focus.focused(self._stops()) or "").startswith("row:")
        self.show_page(self.page)
        self.scroll, self.message = self.table.clamp_scroll(scroll), message
        if keyboard:
            # The pack changed place: the keyboard goes with it.
            index = next(
                (
                    i
                    for i, other in enumerate(self.rows)
                    if isinstance(other, PackRow) and other.pack.id == info.id
                ),
                None,
            )
            if index is not None:
                self.focus.follow(f"row:{index}", self._stops())
                self._reveal(index)

    def _click_button(self, pos: tuple[float, float]) -> None:
        self._act(hit_button(self.sidebar + self.buttons, pos))

    def _withdraw(self, keep: str | None = None) -> None:
        """Take back the question of a button that asks twice.

        `keep` is the button just clicked: its own question stands.
        """
        if (self.discarding and keep != "discard") or (
            self.resetting and keep != "reset"
        ):
            self.discarding = self.resetting = False
            self.layout()

    def _act(self, button_id: str | None) -> None:
        """Do what a clicked or picked page or footer button asks."""
        self._withdraw(keep=button_id)
        match button_id:
            case str() if button_id.startswith("page:"):
                self.show_page(Page(button_id.removeprefix("page:")))
            case "reset" if not self.resetting and reset_asks(
                self.app, self.page
            ):
                self.resetting = True
                self.layout()
            case "reset":
                self.resetting = False
                reset_page(self.app, self.page, self.controls)
                self.message = tr(
                    "{page} reset to defaults", page=tr(self.page)
                )
                self.layout()
            case "back":
                self._leave()
            case "reload":
                self.reload_packs()
            case "folder":
                if not open_folder(self.app.packs_dir):
                    self.message = tr(
                        "Packs go in {folder}", folder=self.app.packs_dir
                    )
            case (
                "achievements"
                | "lan"
                | "lancopy"
                | "difficulty"
                | "invite"
                | "friends"
                | "menu"
                | "discard"
                | "copy"
            ):
                self._click_world_button(button_id)
            case _:
                pass

    def _save_and_quit(self) -> None:
        """Save the world and go to the main menu, saying so there.

        A world that cannot be saved is not left behind: the problem is
        shown here, and Quit Without Saving gives it up on purpose.
        """
        game = self.back
        notice = ""
        if isinstance(game, PlayScene):
            if game.server is not None and game.save_path is not None:
                # A big world takes a while to write, with the loop held up.
                self.app.show_busy(tr("Saving the world"))
            problem = game.save_before_leaving()
            if problem is not None:
                self.complain(problem)
                return
            saved = game.server is not None and game.save_path is not None
            if saved:
                notice = tr("Saved {name}", name=game.server_name)
            game.leave(save=False)
        else:
            game.leave()
        self.app.switch(MainMenu(self.app, notice=notice))

    def _click_world_button(self, button_id: str) -> None:
        """Do what a button of the game behind asks."""
        match button_id:
            case "achievements" if isinstance(self.back, PlayScene):
                self.app.switch(
                    AchievementsScene(self.app, back=self, game=self.back)
                )
            case "lan":
                self._open_to_lan()
            case "lancopy" if isinstance(self.back, PlayScene):
                self._copy_lan_address(self.back)
            case "difficulty" if isinstance(self.back, PlayScene):
                self._change_difficulty(self.back)
            case "invite" | "friends" if isinstance(self.back, PlayScene):
                self._click_friends_button(button_id, self.back)
            case "menu":
                self._save_and_quit()
            case "discard" if not self.discarding:
                # Unsaved play is lost: ask once more, as the world list
                # does before deleting.
                self.discarding = True
                self.layout()
            case "discard":
                self.back.leave(save=False)
                self.app.switch(MainMenu(self.app))
            case "copy" if isinstance(self.back, PlayScene):
                self.app.show_busy(tr("Saving a copy of the world"))
                name = self.back.save_copy()
                self.message = tr(
                    "Saved a copy as {name}, under Singleplayer",
                    name=name,
                )
            case _:
                pass

    def _click_editing(self, event: MouseButtonEvent) -> bool:
        """Handle a click while a value is typed.

        In its field it moves the caret; elsewhere it saves the value.

        Returns:
            bool: Whether the click was in the field, and nothing more.

        """
        if self.editing is None:
            return False
        row = self.row_index(OptionRow(self.editing))
        if self.table.is_visible(row, self.scroll) and (
            self.table.span_rect(row, self.scroll).contains_point(*event.pos)
        ):
            if event.button == keys.MOUSE_BUTTON_LEFT:
                self.field.click(event.pos, self.app.text, self.app.ui)
            return True
        if not self._finish_editing():
            # Clicking elsewhere drops a value that cannot be saved.
            self.editing = None
        return False

    def _on_click(self, event: MouseButtonEvent) -> None:
        self.focus.index = None
        if event.button not in {
            keys.MOUSE_BUTTON_LEFT,
            keys.MOUSE_BUTTON_RIGHT,
        }:
            return
        if self.editing is not None and self._click_editing(event):
            return
        index = self.table.row_at(event.pos, self.scroll)
        if index is not None:
            self._withdraw()  # working on the page takes a question back
            match self.rows[index]:
                case OptionRow(option):
                    self._click_option(index, option, event)
                case BindRow() as bind_row:
                    self._click_binding(bind_row, event)
                case PackRow() as pack_row:
                    self._click_pack(pack_row, event)
                case _:  # a heading: nothing to click
                    pass
            return
        if event.button == keys.MOUSE_BUTTON_LEFT:
            self._click_button(event.pos)

    def _on_key(self, event: KeyEvent) -> None:
        asking = self.discarding or self.resetting
        if event.pressed and event.key == keys.KEY_ESCAPE and asking:
            self.discarding = self.resetting = False
            self.layout()
        elif event.pressed and event.key == keys.KEY_ESCAPE:
            self._leave()
        elif event.pressed and event.key == keys.KEY_F5:
            self.reload_packs()
        else:
            self._on_focus_key(event)

    def _on_focus_key(self, event: KeyEvent) -> bool:
        """Move or use the keyboard focus.

        Left and Right change the value of a focused row.

        Returns:
            bool: Whether the key was the focus's.

        """
        stops = self._stops()
        focused = self.focus.focused(stops) or ""
        if (
            focused.startswith("row:")
            and event.action in HELD
            and event.key in SIDEWAYS_KEYS
        ):
            step = 1 if event.key == keys.KEY_RIGHT else -1
            self._step_row(int(focused.removeprefix("row:")), step)
            return True
        # An empty `current` keeps Enter from picking the first stop.
        used, picked = self.focus.press(event, stops, typing=(), current="")
        landed = self.focus.focused(stops) or ""
        if landed.startswith("row:"):
            self._reveal(int(landed.removeprefix("row:")))
        if picked is None:
            return used
        if picked.startswith("row:"):
            self._press_row(int(picked.removeprefix("row:")))
        else:
            self._act(picked)
        return True

    def _reveal(self, index: int) -> None:
        """Scroll so a row is wholly in view."""
        table = self.table
        if table.is_visible(index, self.scroll):
            return
        top = table.offset(index)
        if top < self.scroll:
            self.scroll = table.clamp_scroll(top)
        else:
            bottom = top + table.extent(index) - table.area.h
            self.scroll = table.clamp_scroll(bottom)

    def _step_row(self, index: int, step: int) -> None:
        """Move a focused row's value, or a pack in the list, by a step."""
        match self.rows[index]:
            case OptionRow(option) if option not in TEXT_OPTIONS:
                change_option(self.app, option, step)
                self.message = self._option_message(option)
                self._preview(option)
                self.layout()
            case PackRow() as pack_row if pack_row.pack.usable:
                self._use_pack(pack_row, step)
            case BindRow() as bind_row:
                # Right takes the second binding, Left the first.
                self._begin_capture(bind_row, 1 if step > 0 else 0)
                self._tell_capturing()
            case _:
                pass

    def _press_row(self, index: int) -> None:
        """Do what a click on the row's first button does."""
        match self.rows[index]:
            case OptionRow(option) if option in VOLUMES:
                take_picked()  # a slider takes Left and Right, not a click
            case OptionRow(option) if option in TEXT_OPTIONS:
                if option is Option.PLAYER_NAME and self.app.steam_name:
                    self.message = tr(
                        "Your name comes {note}", note=tr(STEAM_NAME_NOTE)
                    )
                else:
                    self._start_editing(option)
            case OptionRow():
                self._step_row(index, 1)
            case BindRow() as bind_row:
                self._begin_capture(bind_row, 0)
                self._tell_capturing()
            case PackRow() as pack_row:
                if pack_row.pack.usable:
                    self._use_pack(pack_row, None)
                else:
                    self._tell_broken(pack_row.pack)
            case HeaderRow():
                pass

    @property
    def text_field(self) -> Rect | None:
        """The field of the setting being typed, once it was drawn."""
        if self.editing is None or not self.field.rect.w:
            return None
        return self.field.rect

    @property
    def takes_function_keys(self) -> bool:
        """Whether a key is being waited for: F5 and F11 are refused here."""
        return self.capturing is not None

    def on_event(self, event: Event) -> None:
        """Handle input."""
        if self.capturing is not None:
            self._on_capture(event)
            return
        match event:
            case KeyEvent() if self.editing is not None:
                self._on_typing(event)
            case CharEvent(char=char) if self.editing is not None:
                self._type(char)
            case KeyEvent():
                self._on_key(event)
            case MouseButtonEvent() if event.pressed:
                if not self._defer_tap(event):
                    self._on_click(event)
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT):
                self._release(event)
            case MouseMoveEvent(pos=(x, _)):
                self.focus.index = None
                self._drag_to(x)
            case ScrollEvent(dy=dy) if dy:
                self._tap = None
                self.scroll = self.table.clamp_scroll(
                    self.scroll - dy * self.table.row_height
                )
            case _:
                pass

    def _defer_tap(self, event: MouseButtonEvent) -> bool:
        """Hold a finger's press until it lifts, as a drag may scroll.

        Otherwise a finger that starts a scroll on a button would also press
        it. A slider takes the finger at once, to be dragged.

        Returns:
            bool: Whether the press was held back.

        """
        if not event.touch or event.button != keys.MOUSE_BUTTON_LEFT:
            return False
        index = self.table.row_at(event.pos, self.scroll)
        row = None if index is None else self.rows[index]
        if isinstance(row, OptionRow) and row.option in VOLUMES:
            return False
        self._tap = event
        return True

    def _release(self, event: MouseButtonEvent) -> None:
        """Let go of a slider, or press what a finger held back."""
        if self.dragging is not None:
            self._preview(self.dragging)
            self.app.update_settings()
        self.dragging = None
        tap, self._tap = self._tap, None
        if tap is not None and event.touch:
            self._on_click(tap)

    def tick(self) -> None:
        """Let the scene behind the settings keep moving, if it wants to."""
        self.ticks += 1
        if self.app.notices:
            # Settings that cannot be saved are lost on closing: say so here,
            # where the player changes them, not on the next main menu.
            self.complain(self.app.take_notices())
            self.layout()
        if self.page is Page.VIDEO and self.rows != page_rows(
            self.app, self.page, self.controls
        ):
            # F11 changed the display mode, and with it the options.
            self.layout()
        self.back.tick_backdrop()

    # Drawing

    def _text(
        self, text: str, pos: tuple[float, float], style: TextStyle
    ) -> None:
        self.app.text.draw(self.app.batch, text, pos, style)

    def slider_rect(self, index: int) -> Rect:
        """Track area of the slider in a row.

        Returns:
            Rect: Screen rectangle, leaving room for the value text.

        """
        span = self.table.span_rect(index, self.scroll)
        return Rect(
            span.x, span.y, span.w - self._slider_label_width(), span.h
        )

    def _draw_slider(self, rect: Rect, option: Option) -> None:
        app = self.app
        value = getattr(app.settings, VOLUMES[option])
        thick = app.ui.px(SLIDER_HEIGHT)
        track = Rect(rect.x, rect.center[1] - thick / 2, rect.w, thick)
        radius = thick / 2
        app.batch.shape(
            (track.x, track.y, track.w, track.h),
            rgba(app.ui.color("button_inner")),
            radius=radius,
        )
        fill = track.w * value / MAX_VOLUME
        if fill > 0:
            app.batch.shape(
                (track.x, track.y, fill, track.h),
                rgba(app.ui.color("accent")),
                radius=radius,
            )
        knob = app.ui.px(SLIDER_KNOB)
        app.batch.shape(
            (track.x + fill - knob / 2, rect.center[1] - knob / 2, knob, knob),
            rgba(app.ui.color("text")),
            radius=knob / 2,
        )

    def _label(self, label: str, table: TableLayout) -> str:
        """Shorten a row's label so it stays in the label column.

        Returns:
            str: The label that fits.

        """
        ui = self.app.ui
        return self.app.text.fit(
            label,
            ui.font(ROW_LABEL_SIZE),
            table.label_room - ui.px(LABEL_GAP),
        )

    def _draw_row(
        self, index: int, row: Row, mouse: tuple[float, float]
    ) -> None:
        app = self.app
        px = app.ui.px
        table = self.table
        label_style = TextStyle(
            app.ui.font(ROW_LABEL_SIZE),
            rgba(app.ui.color("text")),
            Anchor.MIDDLE_LEFT,
        )
        anchor = table.label_anchor(index, self.scroll)
        if isinstance(row, HeaderRow):
            self._draw_header(index, tr(row.title))
            return
        match row:
            case OptionRow(option):
                self._text(self._label(tr(option), table), anchor, label_style)
                rect = self.value_rect(index)
                if option in VOLUMES:
                    rect = self.slider_rect(index)
                    self._draw_slider(rect, option)
                    value = TextStyle(
                        app.ui.font(SLIDER_VALUE_SIZE),
                        rgba(app.ui.color("text_dim")),
                        Anchor.MIDDLE_LEFT,
                    )
                    self._text(
                        option_value(app, option),
                        (rect.right + px(SLIDER_HEIGHT * 2), rect.center[1]),
                        value,
                    )
                elif option is self.editing:
                    self.field.rect = table.span_rect(index, self.scroll)
                    self.field.track_mouse(mouse)
                    self.field.draw(
                        app.batch,
                        app.text,
                        app.ui,
                        focused=True,
                        caret=(self.ticks // CARET_BLINK_TICKS) % 2 == 0,
                    )
                else:
                    Button(option, option_value(app, option), rect).draw(
                        app.batch, app.text, app.ui, mouse
                    )
            case PackRow(info, position):
                self._draw_pack(index, info, position, mouse)
            case BindRow(context, action):
                self._text(
                    self._label(action.label, table), anchor, label_style
                )
                slots = app.keybinds[context].slots(action)
                for slot, binding in enumerate(slots):
                    rect = table.cell_rect(index, slot, self.scroll)
                    capturing = (
                        self.capturing == row and self.capture_slot == slot
                    )
                    if capturing:
                        label = "..."
                    else:
                        label = binding.label if binding else "-"
                    Button(f"{action}:{slot}", label, rect).draw(
                        app.batch, app.text, app.ui, mouse, selected=capturing
                    )

    def _draw_header(self, index: int, title: str) -> None:
        """Draw a group's heading, with a line along the rest of the row."""
        app = self.app
        ui = app.ui
        table = self.table
        area = table.area
        size = ui.font(ROW_LABEL_SIZE)
        title = app.text.fit(title, size, area.w)
        x, y = table.label_anchor(index, self.scroll)
        color = rgba(ui.color("accent"))
        self._text(title, (x, y), TextStyle(size, color, Anchor.MIDDLE_LEFT))
        start = x + app.text.measure(title, size)[0] + ui.px(GAP)
        if start < area.right:
            line = max(1.0, ui.px(1))
            app.batch.shape(
                (start, y - line / 2, area.right - start, line),
                rgba(ui.color("accent"), 0.5),
            )

    def _pack_label(self, info: PackInfo) -> str:
        """Shorten a pack's name so it stays beside its picture.

        Returns:
            str: The name that fits in the label column.

        """
        ui = self.app.ui
        # Every name keeps clear of the picture column, a pack with a
        # picture or not, so the names line up.
        shift = self.table.row_height if self.icons else 0
        room = self.table.label_room - ui.px(8) - shift
        return self.app.text.fit(info.name, ui.font(16), room)

    def _draw_pack(
        self,
        index: int,
        info: PackInfo,
        position: int | None,
        mouse: tuple[float, float],
    ) -> None:
        app = self.app
        px = app.ui.px
        table = self.table
        dim = rgba(app.ui.color("text_dim"))
        text = rgba(app.ui.color("text" if info.usable else "text_dim"))
        anchor = table.label_anchor(index, self.scroll)
        icon = self.icons.get(info.id)
        shift = table.row_height if self.icons else 0
        if icon is not None:
            side = table.row_height - px(GAP)
            app.batch.sprite(
                icon, (anchor[0], anchor[1] - side / 2, side, side)
            )
        anchor = (anchor[0] + shift, anchor[1])
        name = self._pack_label(info)
        size = app.ui.font(16)
        self._text(name, anchor, TextStyle(size, text, Anchor.MIDDLE_LEFT))
        if not info.usable:
            rect = table.cell_rect(index, 0, self.scroll)
            self._text(
                tr("Broken"),
                rect.center,
                TextStyle(app.ui.font(14), dim, Anchor.CENTER),
            )
            return
        label = (
            tr("Off")
            if position is None
            else tr("On  #{number}", number=position + 1)
        )
        rect = table.cell_rect(index, 0, self.scroll)
        Button(f"pack:{info.id}", label, rect).draw(
            app.batch, app.text, app.ui, mouse, selected=position is not None
        )
        if position is not None:
            rect = table.cell_rect(index, 1, self.scroll)
            Button(f"move:{info.id}", tr("Up / Down"), rect).draw(
                app.batch, app.text, app.ui, mouse
            )

    def _draw_row_focus(self, index: int) -> None:
        """Outline the row the keyboard is on, over the whole row."""
        ui = self.app.ui
        area = self.table.area
        row = Rect(
            area.x,
            self.table.row_top(index, self.scroll),
            area.w,
            self.table.extent(index),
        )
        self.app.batch.shape(
            (row.x, row.y, row.w, row.h),
            rgba(ui.color("accent")),
            radius=ui.px(4),
            border=ui.px(ui.button.border_width / 2),
        )

    def _draw_scrollbar(self) -> None:
        table = self.table
        area = table.area
        height = area.h * area.h / table.content_height
        top = area.y + (area.h - height) * (self.scroll / table.max_scroll)
        px = self.app.ui.px
        self.app.batch.shape(
            (area.right + px(8), top, px(4), height),
            rgba(self.app.ui.color("text_dim"), 0.5),
            radius=px(2),
        )

    def render(self) -> None:
        """Draw the screen."""
        app = self.app
        style = app.ui
        px = style.px
        w = app.screen[0]
        mouse = app.window.mouse_pos

        draw_menu_background(app, self.back, BACKDROP_DIM)
        app.text.draw_shadowed(
            app.batch,
            tr("Game Menu") if self.in_game else tr("Settings"),
            (w / 2, px(TITLE_Y)),
            TextStyle(
                style.font(32), rgba(style.color("text")), Anchor.CENTER
            ),
        )
        draw_panel(app.batch, self.panel, style)
        active = self.focus.focused(self._stops())
        for button, page in zip(self.sidebar, Page, strict=True):
            button.draw(
                app.batch,
                app.text,
                style,
                mouse,
                selected=page is self.page,
                focused=button.id == active,
            )

        for index, row in enumerate(self.rows):
            if self.table.is_visible(index, self.scroll):
                self._draw_row(index, row, mouse)
                if active == f"row:{index}":
                    self._draw_row_focus(index)
        if self.table.max_scroll > 0:
            self._draw_scrollbar()

        if self.page is Page.RESOURCES and not self.rows:
            self._draw_no_packs()
        self._draw_message()
        for button in self.buttons:
            button.draw(
                app.batch, app.text, style, mouse, focused=button.id == active
            )
        if self.page is Page.INTERFACE:
            self._draw_preview()
        app.draw_cursor()

    def _draw_no_packs(self) -> None:
        """Say in the middle of the empty table that there are no packs."""
        app = self.app
        ui = app.ui
        area = self.table.area
        size = ui.font(MESSAGE_SIZE + 2)
        lines = wrap_to_width(app.text, tr(NO_PACKS_NOTE), size, area.w)
        step = size * 1.5
        x, y = area.x + area.w / 2, area.y + area.h * 0.35
        self._text(
            tr(NO_PACKS_TITLE),
            (x, y),
            TextStyle(ui.font(20), rgba(ui.color("text")), Anchor.CENTER),
        )
        for number, line in enumerate(lines, 1):
            self._text(
                line,
                (x, y + number * step + ui.px(8)),
                TextStyle(size, rgba(ui.color("text_dim")), Anchor.CENTER),
            )

    def _draw_preview(self) -> None:
        """Show a hotbar with the health bars at the GUI scale now in use.

        It sits under the footer, and is left out where there is no room.
        """
        app = self.app
        unit = round(app.batch.ui_pixel)
        inventory = app.content.game.inventory
        layout = InventoryLayout.create(
            inventory.columns, inventory.size, app.ui, unit
        )
        gap = scaled(HUD_GAP, unit)
        hotbar = layout.bounds(hotbar_only=True)
        bars = scaled(BAR_HEIGHT, unit)
        top = max(b.rect.bottom for b in self.buttons) + 2 * app.ui.px(GAP)
        width, height = hotbar.w, hotbar.h + gap + bars
        left = (app.screen[0] - width) / 2
        if top + height + app.ui.px(app.ui.outer_padding) > app.screen[1]:
            return
        layout = replace(
            layout,
            origin=(
                left + layout.border,
                top + layout.border,
            ),
        )
        hud = Hud(app.assets, app.text, app.ui, layout.slot_size)
        for index in range(HOTBAR_SIZE):
            name = PREVIEW_ITEMS[index] if index < len(PREVIEW_ITEMS) else None
            stack = (
                None if name is None else ItemStack(app.content.items[name])
            )
            hud.draw_slot(
                app.batch,
                layout.slot_rect(index),
                stack,
                layout.border,
                SlotLook(selected=index == 0),
            )
        draw_vitals(
            app.batch,
            app.text,
            app.ui,
            Rect(left, top + hotbar.h + gap, hotbar.w, bars),
            (MAX_HEALTH, MAX_HEALTH),
            (MAX_HUNGER, MAX_HUNGER),
            unit,
        )
