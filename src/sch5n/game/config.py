# Copyright (c) 2026 Schunche
"""Typed configuration loaded from the JSON files in `data`."""

from __future__ import annotations

import math
from enum import StrEnum
from typing import TYPE_CHECKING
lazy import argparse
lazy from pathlib import Path

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from sch5n.game.chat import sanitize

if TYPE_CHECKING:
    from collections.abc import Callable

DEFAULT_PORT = 47315
"""TCP port multiplayer games use unless another is chosen."""
MAX_PORT = 65535
MAX_NAME_LENGTH = 24
"""Longest player name."""
MIN_PLAYERS = 2
MAX_PLAYERS = 16
"""Most players one server takes, the host included."""
DEFAULT_PLAYER_NAME = "Player"
"""The name of a player who has not picked one; the language question
changes it to the language's word for a player."""
MAX_RECENT_SERVERS = 5
"""Addresses remembered on the multiplayer screen."""

MIN_WINDOW_SIZE = 100
MAX_WINDOW_SIZE = 16384
"""Smallest and largest side of the window, in pixels; a hand edited
setting outside goes to the nearest."""
MAX_FPS_LIMIT = 1000
MAX_SERVER_NAME = 80
"""Longest remembered server name."""
MAX_ADDRESS_LENGTH = 300
"""Longest remembered server address (a host name is at most 253)."""

GUI_PIXELS_AT_ONE = 3
"""Screen pixels in one UI pixel at the 100% GUI scale."""
MIN_GUI_PIXEL = 2
MAX_GUI_PIXEL = 12
OLD_GUI_SIZE_DEFAULT = 24
"""The GUI size (a slot's width over 1.5, in pixels) older settings had."""
OLD_GUI_SIZE_PER_PIXEL = 8
"""Old GUI size per UI pixel: a slot was 12 UI pixels wide, 1.5 per size."""
OLD_GUI_SIZE_LIMIT = 10**6
"""Larger or smaller old sizes are the same to the nearest scale."""


def gui_pixel(scale: float) -> int:
    """Turn a GUI scale into the size of one UI pixel on the screen.

    Returns:
        int: Whole screen pixels, so every UI box stays on the pixel grid.

    """
    # Bounded before it is rounded: a scale of 1e308 times three is infinity,
    # which cannot be rounded.
    wanted = min(MAX_GUI_PIXEL, max(MIN_GUI_PIXEL, scale * GUI_PIXELS_AT_ONE))
    return round(wanted)


def gui_scale_of(pixel: int) -> float:
    """Name the GUI scale that makes a UI pixel `pixel` screen pixels.

    Returns:
        float: The scale, 1.0 for the 100% look.

    """
    return round(pixel / GUI_PIXELS_AT_ONE, 2)


type Color = tuple[int, int, int]
type Rgba = tuple[int, int, int] | tuple[int, int, int, int]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class GameMode(StrEnum):
    """How forgiving the game is."""

    SURVIVAL = "survival"
    CREATIVE = "creative"
    """Build freely: no harm, no hunger, endless blocks, instant breaking."""
    ADMIN = "admin"

    @property
    def creative(self) -> bool:
        """Whether players build freely and take items from a palette."""
        return self is GameMode.CREATIVE

    @property
    def invulnerable(self) -> bool:
        """Whether nothing can hurt the players, nor make them hungry."""
        return self is not GameMode.SURVIVAL

    @property
    def label(self) -> str:
        """Name shown to players."""
        return self.value.capitalize()


class Difficulty(StrEnum):
    """How hard the creatures and hunger are on the players."""

    PEACEFUL = "peaceful"
    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"

    @property
    def label(self) -> str:
        """Name shown to players."""
        return self.value.capitalize()

    @property
    def next(self) -> Difficulty:
        """The next harder difficulty, the easiest after the hardest."""
        order = list(Difficulty)
        return order[(order.index(self) + 1) % len(order)]


def option_of[E: StrEnum](kind: type[E], what: str) -> Callable[[str], E]:
    """Make a command line reader for a choice among the members of `kind`.

    Returns:
        Callable[[str], E]: A function taking the text typed, which says what
        the choices are when it is none of them, unlike argparse's own
        "invalid GameMode value".

    """

    def read(text: str) -> E:
        try:
            return kind(text.strip().lower())
        except ValueError:
            names = ", ".join(member.value for member in kind)
            msg = f"{text!r} is not a {what} (choose from {names})"
            raise argparse.ArgumentTypeError(msg) from None

    return read


class DifficultyRules(_Model):
    """What a difficulty changes. The defaults are the normal game."""

    spawns: float = Field(default=1.0, ge=0)
    """Share of the usual number of hostile creatures that come, and how
    often. Zero lets none come and sends the ones around away."""
    damage: float = Field(default=1.0, ge=0)
    """Share of the usual health that touches, arrows and globs of
    creatures take."""
    hunger: float = Field(default=1.0, ge=0)
    """Share of the usual speed at which players get hungry."""
    starves: bool = True
    """Whether a player with no food left loses health."""
    boss_health: float = Field(default=1.0, gt=0)
    """Share of its usual health a boss comes with."""


class CursorStyle(StrEnum):
    """Which mouse cursor is shown."""

    GAME = "game"
    """The game's cursor image (tinted by `cursor_color` if set)."""
    SYSTEM = "system"
    """The operating system's normal pointer."""


class ShakeLevel(StrEnum):
    """How hard the screen shakes at a hit or a blast."""

    OFF = "off"
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class DisplayMode(StrEnum):
    """How the game window covers the screen."""

    WINDOWED = "windowed"
    BORDERLESS = "borderless"
    """An undecorated window over the whole monitor, at the desktop mode:
    switching to other programs is instant."""
    EXCLUSIVE = "exclusive"
    """The window owns the monitor and sets its resolution and refresh
    rate."""

    @property
    def fullscreen(self) -> bool:
        """Whether the window covers the monitor."""
        return self is not DisplayMode.WINDOWED

    @property
    def label(self) -> str:
        """Name shown to players."""
        return {
            DisplayMode.WINDOWED: "Windowed",
            DisplayMode.BORDERLESS: "Borderless fullscreen",
            DisplayMode.EXCLUSIVE: "Exclusive fullscreen",
        }[self]


class MenuBackground(StrEnum):
    """What menus show behind them."""

    WORLD = "world"
    """The world: a live one on the main menu, the paused game in game."""
    THEME = "theme"
    """The theme's background."""


class PhysicsConfig(_Model):
    """World physics. Units are pixels and ticks."""

    gravity: float = 0.4
    max_fall_speed: float = 10.0


class PlayerConfig(_Model):
    """Player movement tuning. Units are pixels and ticks."""

    size: tuple[int, int] = (20, 46)
    """Hitbox in pixels. The sprite is drawn bottom centered on it."""
    walk_speed: float = 1.0
    acceleration: float = 0.1
    max_speed: float = 2.0
    friction: float = 0.1
    jump_velocity: float = 5.0
    jump_hold_ticks: int = 15
    """Ticks a held jump keeps rising at `jump_velocity`."""
    wall_jump_velocity: tuple[float, float] = (4.5, 5.0)
    """Push away from the wall and lift."""
    wall_slide_speed: float = 1.5
    climb_speed: float = 2.5
    """Upward speed on a ladder while jump is held."""
    ladder_slide_speed: float = 1.5
    """Fastest fall on a ladder."""
    swim_speed: float = 1.2
    """Fastest sideways speed in water."""
    swim_up: float = 2.2
    """Upward speed in water while jump is held."""
    swim_exit: float = 8.0
    """Upward speed of the hop that gets a swimmer onto a bank."""
    swim_sink: float = 1.3
    """Fastest fall in water."""
    breath_ticks: int = 900
    """Ticks the head may stay under water before drowning starts."""
    airborne_after_ticks: int = 4
    coyote_ticks: int = 6
    """Ticks after leaving the ground in which a jump still works."""
    jump_buffer_ticks: int = 6
    """Ticks a jump pressed in the air waits for the ground."""
    reach: float = Field(default=5.0, gt=0)
    """How far, in tiles from the body's middle, blocks can be used."""
    punch_seconds: float = Field(default=0.5, gt=0)
    """Wait between two punches of a bare hand or a plain item at a
    creature: two a second."""
    jab_seconds: float = Field(default=0.2, gt=0)
    """How long the arm's jab of a punch takes, which is the swing seen."""
    punch_grace_seconds: float = Field(default=0.5, ge=0)
    """How long a punched creature shrugs off further punches, from anyone."""
    max_jumps: dict[GameMode, int] = Field(
        default_factory=lambda: {
            GameMode.SURVIVAL: 1,
            GameMode.CREATIVE: 256,
            GameMode.ADMIN: 256,
        }
    )


class CameraConfig(_Model):
    """Camera follow behaviour."""

    smoothing: float = 2.0
    """Fraction of the distance (per second) the camera closes."""


class FloatingItemConfig(_Model):
    """Dropped item physics."""

    magnet_range: float = Field(default=2.0, gt=0)
    """How far, in tiles between middles, a player's magnet reaches. It
    only pulls items it can see and the player has room for."""
    magnet_speed: float = Field(default=9.0, gt=0)
    """Top speed, in pixels a tick, of an item flying to a player."""
    magnet_ease: float = Field(default=0.15, gt=0, le=1)
    """Share of the way to top speed a pulled item speeds up each tick."""
    pickup_reach: float = Field(default=0.15, ge=0)
    """How far, in tiles, an item may be from a player's body and still be
    picked up."""
    terminal_velocity: float = 8.0
    gravity: float = 0.3
    air_resistance: float = 0.03
    pickup_delay: int = 15
    """Ticks after dropping before a player can pick an item up."""
    owner_delay: int = 105
    """Ticks after a player drops or throws an item before that player's
    magnet pulls it and their touch picks it up again. Others are not held
    back."""


class StartingItem(_Model):
    """An item the player spawns with."""

    item: str
    amount: int = 1


class InventoryConfig(_Model):
    """Inventory dimensions."""

    columns: int = 10
    rows: int = 5
    starting_items: tuple[StartingItem, ...] = ()

    @property
    def size(self) -> int:
        """Number of slots."""
        return self.columns * self.rows


class ParticleConfig(_Model):
    """Ambient particle behaviour."""

    lifetime: int
    """In ticks."""
    spawn_chance: float
    """Chance per emitting tile per tick."""
    drift: tuple[float, float] = (0.2, 0.4)
    sway_amplitude: float = 0.0
    sway_frequency: float = 0.0
    follows_wind: bool = False
    sheds: bool = False
    """Whether it only comes loose from tiles with free air below (the
    underside of a crown, not its inside) and is gone once it lands on a
    solid block."""
    gravity: float = 0.0
    """Downward pull on the particle, pixels per tick squared."""
    liquid_only: bool = False
    """Whether the particle vanishes once it leaves liquid."""
    origin: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    """Where in an emitting tile it appears, as shares of the tile: left,
    top, width and height."""


class CloudConfig(_Model):
    """Background clouds."""

    count: int = 24
    altitude: tuple[float, float] = (80.0, 520.0)
    """Height above the horizon in pixels, for the nearest clouds."""
    speed: float = 0.5
    """Pixels per tick of the nearest clouds at wind strength 1."""
    parallax: float = 1.3
    """How strongly depth separates the cloud layers. 1 moves each layer
    with its depth; higher values make distant clouds follow the camera
    and the wind less, so the layers drift apart more."""
    follow: tuple[float, float] = (0.02, 0.15)
    """How much the farthest and the nearest cloud move with the camera.
    The clouds are drawn behind the hills, so they must not outrun the
    ridges that hide them; the nearest stops at the sky's own `parallax`."""


class WindConfig(_Model):
    """Wind that blows in gusts."""

    max: float = 1.5
    """Strongest wind, either way."""
    gust_strength: float = 0.6
    """How far a gust may stray from the session's prevailing wind."""
    gust_interval: tuple[int, int] = (240, 900)
    """Ticks between gusts."""
    change_rate: float = 0.0015
    """How fast the wind turns towards a gust, per tick."""


class WindStreakConfig(_Model):
    """Faint lines in the air that show the wind."""

    rate: float = 0.1
    """Expected new streaks per tick at wind strength 1, for a 1280 pixel
    wide view."""
    min_wind: float = 0.7
    """No streaks in a calmer wind: only a real wind shows."""
    full_wind: float = 1.3
    """From this wind on streaks are as many and as plain as they get; in
    between both grow with the wind."""
    fade_depth: float = 20.0
    """Tiles below the surface where streaks have faded out completely."""
    lifetime: int = 100
    length: tuple[float, float] = (40.0, 140.0)
    speed: float = 3.0
    """Pixels per tick at wind strength 1."""


class SkyConfig(_Model):
    """The sky behind the world. Sizes are screen pixels unless noted."""

    horizon: Color = (184, 226, 246)
    middle: Color = (74, 156, 224)
    zenith: Color = (30, 82, 168)
    sun: Color = (255, 244, 214)
    """Color of the soft glow around the sun."""
    sun_position: tuple[float, float] = (0.78, 0.72)
    """Across the screen (0 left, 1 right) and up the sky (0 horizon,
    1 zenith)."""
    sun_size: float = 260.0
    """Radius of the glow."""
    deep: Color = (14, 18, 34)
    """Shown through holes deep underground."""
    height: float = 900.0
    """From the horizon to the zenith color."""
    parallax: float = 0.15
    """How much the sky moves with the camera, in (0, 1]."""
    underground: tuple[float, float] = (640.0, 2400.0)
    """World pixels below the surface where the deep color starts and
    where it takes over."""


class SceneryLayer(_Model):
    """One band of distant scenery, a texture that repeats sideways."""

    size: tuple[int, int]
    """Width and height of its textures in texels; other sizes are scaled."""
    parallax: float
    """How much it moves with the camera, in (0, 1]: less is further away."""
    lift: float = 0.0
    """Screen pixels its foot sits above where the parallax puts it."""
    haze: float = 0.0
    """How far it is pulled towards the color of the sky at the horizon."""


class SceneryConfig(_Model):
    """Ridges, hills, mountains and trees far behind the world, per biome.

    Textures are `background/<biome>_<layer>`.
    """

    scale: int = 2
    """Screen pixels per texel."""
    distant: SceneryLayer = SceneryLayer(
        size=(896, 160), parallax=0.04, lift=0.0, haze=0.8
    )
    far: SceneryLayer = SceneryLayer(
        size=(768, 160), parallax=0.08, lift=0.0, haze=0.6
    )
    mid: SceneryLayer = SceneryLayer(
        size=(640, 160), parallax=0.18, lift=0.0, haze=0.35
    )
    hill: SceneryLayer = SceneryLayer(
        size=(576, 160), parallax=0.25, lift=0.0, haze=0.22
    )
    near: SceneryLayer = SceneryLayer(
        size=(512, 160), parallax=0.32, lift=0.0, haze=0.12
    )
    fade: tuple[float, float] = (96.0, 640.0)
    """World pixels below the ground, where the camera is, at which the
    layers start to fade and are gone."""
    pit: tuple[float, float] = (32.0, 112.0)
    """World pixels below the ground, where the camera is, at which the
    bodies of the bands start to melt away and have: in a dug out valley
    only the ridges are left, floating in the haze, not a wall that hides
    the sky."""
    foot_fade: float = 48.0
    """Texels above the foot of a band over which its body melts away once
    the camera is in a pit."""
    valley: float = 0.62
    """How far the sky seen down a pit (a ravine, a dug out valley) deepens
    into shadow at most, from 0 (not at all) to 1."""
    night: Color = (60, 72, 130)
    """What the layers are multiplied by at night, out of 255."""


class GameConfig(_Model):
    """Fixed game rules, `game.json`."""

    title: str = "sch5n"
    tick_rate: int = 60
    tile_size: int = 32
    sky: SkyConfig = SkyConfig()
    scenery: SceneryConfig = SceneryConfig()
    physics: PhysicsConfig = PhysicsConfig()
    player: PlayerConfig = PlayerConfig()
    camera: CameraConfig = CameraConfig()
    floating_item: FloatingItemConfig = FloatingItemConfig()
    inventory: InventoryConfig = InventoryConfig()
    particles: dict[str, ParticleConfig] = Field(default_factory=dict)
    clouds: CloudConfig = CloudConfig()
    wind: WindConfig = WindConfig()
    wind_streaks: WindStreakConfig = WindStreakConfig()
    difficulty: dict[Difficulty, DifficultyRules] = Field(default_factory=dict)
    """What each difficulty changes; one left out plays like normal."""

    def rules(self, difficulty: Difficulty) -> DifficultyRules:
        """Tell what a difficulty changes.

        Returns:
            DifficultyRules: Its rules, the normal ones if it has none.

        """
        return self.difficulty.get(difficulty, DifficultyRules())


class RecentServer(_Model):
    """A server joined before, for joining it again with one click."""

    address: str
    """`host:port`, as typed to join."""
    name: str = ""
    """The server's world name when last joined, empty if unknown."""

    @field_validator("address", mode="before")
    @classmethod
    def _short_address(cls, value: object) -> object:
        """Cut an address that is far too long to be one.

        Returns:
            object: The address, at most `MAX_ADDRESS_LENGTH` characters.

        """
        if isinstance(value, str):
            return value.strip()[:MAX_ADDRESS_LENGTH]
        return value

    @field_validator("name", mode="before")
    @classmethod
    def _short_name(cls, value: object) -> object:
        """Clean a server name, which the server chose.

        Returns:
            object: The name without control characters, at most
            `MAX_SERVER_NAME` characters.

        """
        if isinstance(value, str):
            return sanitize(value, MAX_SERVER_NAME)
        return value


def _address_host(address: str) -> str:
    """Cut the host from a `host:port` address; empty if it has no port.

    Returns:
        str: The host, in brackets for IPv6, as it was typed.

    """
    host, colon, port = address.rpartition(":")
    return host if colon and port.isdigit() else ""


def remember_server(
    recent: list[RecentServer], address: str, name: str
) -> list[RecentServer]:
    """Put a joined server first in the list of recent ones.

    A server of the same name on the same host under another port is the
    same world after a restart (a game hosted on the LAN takes a new port
    each run), so it is replaced rather than listed again.

    Returns:
        list[RecentServer]: The new list, newest first, without repeats
        and at most `MAX_RECENT_SERVERS` long.

    """
    host = _address_host(address)
    others = [
        entry
        for entry in recent
        if entry.address != address
        and not (
            name
            and entry.name == name
            and host
            and _address_host(entry.address) == host
        )
    ]
    return [RecentServer(address=address, name=name), *others][
        :MAX_RECENT_SERVERS
    ]


OLD_MINIMAP = "key:M"
"""The key the minimap used to be on by default."""
NEW_MINIMAP = "key:N"
"""The key it is on now; M is the world map's."""


def _move_minimap_off_world_map(game: dict[str, object]) -> dict[str, object]:
    """Move a minimap left on the old default key, M, to N.

    M opens the world map now. Settings written before it existed have no
    binding for it and list the minimap on M if it was never changed; a
    binding the player did change stays, as does one in settings that
    know the world map. If N is taken the minimap is left unbound.

    Returns:
        dict[str, object]: The game's bindings, upgraded.

    """
    minimap = game.get("minimap")
    if (
        "world_map" in game
        or not isinstance(minimap, list | tuple)
        or tuple(minimap) != (OLD_MINIMAP,)
    ):
        return game
    taken = any(
        NEW_MINIMAP in bindings
        for action, bindings in game.items()
        if isinstance(bindings, list | tuple) and action != "minimap"
    )
    return {**game, "minimap": () if taken else (NEW_MINIMAP,)}


LEGACY_SETTINGS = frozenset({"gui_size", "fullscreen"})
"""Settings of older versions that are turned into current ones when read,
so they are not kept as unknown keys."""


class Settings(_Model):
    """User adjustable settings, `settings.json`."""

    window_width: int = 1280
    window_height: int = 720
    window_x: int | None = None
    window_y: int | None = None
    """Where the window was when the game last closed; `None` lets the
    system place it."""
    vsync: bool = True
    fps_limit: int = 0
    """Frame cap when vsync is off. 0 means unlimited."""
    display_mode: DisplayMode = DisplayMode.WINDOWED
    fullscreen_kind: DisplayMode = DisplayMode.BORDERLESS
    """The fullscreen display mode F11 switches to, the last one chosen."""
    fullscreen_width: int = Field(default=0, ge=0)
    fullscreen_height: int = Field(default=0, ge=0)
    fullscreen_refresh: int = Field(default=0, ge=0)
    """Video mode of exclusive fullscreen. 0 is the monitor's desktop
    mode."""
    gui_scale: float | None = None
    """Size of the interface, 1.0 being 100%. Only the scales that make a UI
    pixel a whole number of screen pixels exist. `None` follows the height
    of the window."""
    theme: str = "dusk"
    """Name of a theme in `ui.json`."""
    language: str | None = None
    """Code of the language of the text (`sch5n.i18n.LANGUAGES`); `None`
    until the player picked one on the first start."""
    menu_background: MenuBackground = MenuBackground.WORLD
    cursor: CursorStyle = CursorStyle.GAME
    font: str = "vt323"
    """Name of a font in `ui.json`."""
    cursor_color: Color | None = None
    """`None` uses the operating system cursor with the cursor image. A
    color hides it and draws the cursor image tinted with this color."""
    show_hints: bool = True
    """Whether new players are given short tips."""
    block_preview: bool = True
    """Whether the tile the mouse or the smart cursor aims at is outlined in
    the world. Never drawn while a panel such as the inventory is open."""
    smooth_motion: bool = True
    """Whether bodies are drawn between their last two ticks, so a screen
    that does not draw 60 times a second shows even steps."""
    screen_shake: ShakeLevel = ShakeLevel.NORMAL
    """How hard the picture shakes when the player is hurt or something
    big lands nearby; off for those who feel ill from it."""
    pause_unfocused: bool = True
    """Whether the game opens its pause menu when the window loses the
    focus, like on switching to another window or minimizing it."""
    seen_hints: list[str] = Field(default_factory=list)
    """Tips that were shown already, in any game, so they do not come back."""
    resource_packs: list[str] = Field(default_factory=list)
    """Names of the resource packs in use, the most important first."""
    master_volume: int = Field(default=100, ge=0, le=100)
    music_volume: int = Field(default=70, ge=0, le=100)
    effects_volume: int = Field(default=80, ge=0, le=100)
    ambience_volume: int = Field(default=70, ge=0, le=100)
    player_name: str = Field(
        default=DEFAULT_PLAYER_NAME,
        min_length=1,
        max_length=MAX_NAME_LENGTH,
    )
    """Shown to other players in multiplayer."""
    multiplayer_port: int = Field(default=DEFAULT_PORT, ge=1, le=MAX_PORT)
    """TCP port games opened to the network listen on, and the one joined
    when an address names none."""
    steam: bool = True
    """Whether to connect to Steam, when it is running, for the player's
    name and a status friends can see. Takes effect on the next start."""
    lan_announce: bool = True
    """Whether a hosted game shows up in others' lists of network games."""
    max_players: int = Field(
        default=MAX_PLAYERS, ge=MIN_PLAYERS, le=MAX_PLAYERS
    )
    """Most players in a hosted game, the host included."""
    last_server: str = ""
    """Address typed last on the multiplayer screen."""
    recent_servers: list[RecentServer] = Field(default_factory=list)
    """Servers joined lately, newest first."""
    keybinds: dict[str, dict[str, tuple[str, ...]]] = Field(
        default_factory=dict
    )
    """Context (`game`, `editor`, `viewer`) to action to bindings like
    `key:SPACE`. Missing entries use the defaults."""

    @field_validator("window_width", "window_height", mode="before")
    @classmethod
    def _sane_window_size(cls, value: object) -> object:
        """Keep a window side between the smallest and largest.

        Returns:
            object: The nearest allowed number, for a number.

        """
        return _clamped(value, MIN_WINDOW_SIZE, MAX_WINDOW_SIZE)

    @field_validator("fps_limit", mode="before")
    @classmethod
    def _sane_fps_limit(cls, value: object) -> object:
        """Keep the frame cap from being negative or absurd.

        Returns:
            object: The nearest allowed number, for a number.

        """
        return _clamped(value, 0, MAX_FPS_LIMIT)

    @field_validator(
        "fullscreen_width",
        "fullscreen_height",
        "fullscreen_refresh",
        mode="before",
    )
    @classmethod
    def _sane_video_mode(cls, value: object) -> object:
        """Keep the exclusive fullscreen mode from being negative or absurd.

        Returns:
            object: The nearest allowed number, for a number.

        """
        return _clamped(value, 0, MAX_WINDOW_SIZE)

    @field_validator("player_name", mode="before")
    @classmethod
    def _presentable_name(cls, value: object) -> object:
        """Clean the name like the server does, and cut it to fit.

        Returns:
            object: The name; "Player" if nothing printable was left.

        """
        if not isinstance(value, str):
            return value
        return sanitize(value, MAX_NAME_LENGTH) or DEFAULT_PLAYER_NAME

    @field_validator("recent_servers", mode="before")
    @classmethod
    def _usable_servers(cls, value: object) -> object:
        """Leave out the entries of a hand edited list that are no servers.

        Returns:
            object: The entries that fit; anything but a list is left for
            the validation to refuse.

        """
        if not isinstance(value, list):
            return value
        kept: list[object] = []
        for entry in value:
            try:
                RecentServer.model_validate(entry)
            except ValidationError:
                continue
            kept.append(entry)
        return kept

    @field_validator("resource_packs", mode="before")
    @classmethod
    def _named_packs(cls, value: object) -> object:
        """Leave out the entries of a hand edited list that are no names.

        Returns:
            object: The strings of the list; anything but a list is left
            for the validation to refuse.

        """
        if not isinstance(value, list):
            return value
        return [entry for entry in value if isinstance(entry, str)]

    @field_validator("recent_servers", mode="after")
    @classmethod
    def _few_servers(cls, value: list[RecentServer]) -> list[RecentServer]:
        """Keep the newest servers a hand edited file lists, no more.

        Returns:
            list[RecentServer]: At most `MAX_RECENT_SERVERS`.

        """
        return value[:MAX_RECENT_SERVERS]

    @field_validator("last_server", mode="before")
    @classmethod
    def _short_address(cls, value: object) -> object:
        """Cut an address that is far too long to be one.

        Returns:
            object: The address, at most `MAX_ADDRESS_LENGTH` characters.

        """
        if isinstance(value, str):
            return value.strip()[:MAX_ADDRESS_LENGTH]
        return value

    @model_validator(mode="before")
    @classmethod
    def _upgrade_gui_size(cls, data: object) -> object:
        """Turn the old pixel `gui_size` into the nearest GUI scale.

        The old default is the new automatic scale.

        Returns:
            object: The settings with `gui_scale` in place of `gui_size`.

        """
        if not isinstance(data, dict) or "gui_size" not in data:
            return data
        old = dict(data)
        size = old.pop("gui_size")
        if (
            "gui_scale" not in old
            and isinstance(size, int)
            and size != OLD_GUI_SIZE_DEFAULT
        ):
            # A number too big to divide as a float is cut first.
            size = max(-OLD_GUI_SIZE_LIMIT, min(size, OLD_GUI_SIZE_LIMIT))
            nearest = int(size / OLD_GUI_SIZE_PER_PIXEL + 0.5)
            old["gui_scale"] = gui_scale_of(
                min(MAX_GUI_PIXEL, max(MIN_GUI_PIXEL, nearest))
            )
        return old

    @field_validator("gui_scale")
    @classmethod
    def _whole_gui_scale(cls, value: float | None) -> float | None:
        """Snap the scale to one that keeps UI pixels whole.

        Returns:
            float | None: The nearest valid scale, or `None`.

        Raises:
            ValueError: The scale is not a finite number.

        """
        if value is None:
            return None
        if not math.isfinite(value):
            msg = "The GUI scale must be a finite number"
            raise ValueError(msg)
        return gui_scale_of(gui_pixel(value))

    @model_validator(mode="before")
    @classmethod
    def _upgrade_fullscreen(cls, data: object) -> object:
        """Accept the old `fullscreen` flag.

        It put the window on the monitor at the desktop mode through the
        window system's fullscreen, which is what exclusive is now.

        Returns:
            object: Settings with a display mode instead of the flag.

        """
        if not isinstance(data, dict) or "fullscreen" not in data:
            return data
        old = dict(data)
        if old.pop("fullscreen") and "display_mode" not in old:
            old["display_mode"] = DisplayMode.EXCLUSIVE
            old.setdefault("fullscreen_kind", DisplayMode.EXCLUSIVE)
        return old

    @model_validator(mode="after")
    def _fullscreen_kind_covers_the_screen(self) -> Settings:
        """Keep `fullscreen_kind` a fullscreen mode.

        Returns:
            Settings: This, or a copy with the default kind.

        """
        if self.fullscreen_kind.fullscreen:
            return self
        return self.model_copy(
            update={"fullscreen_kind": DisplayMode.BORDERLESS}
        )

    @field_validator("keybinds", mode="before")
    @classmethod
    def _upgrade_keybinds(cls, value: object) -> object:
        """Accept older formats.

        The oldest had no contexts: those are the game's binds. The map
        editor had its own until it became part of the map viewer; those
        are dropped, as they clash with the viewer's.

        Returns:
            object: Keybinds grouped by context.

        """
        if not isinstance(value, dict):
            return value
        if any(isinstance(v, list | tuple) for v in value.values()):
            value = {"game": value}
        upgraded: dict[object, object] = {
            k: v for k, v in value.items() if k != "editor"
        }
        if isinstance(game := upgraded.get("game"), dict):
            upgraded["game"] = _move_minimap_off_world_map(game)
        return _well_formed_binds(upgraded)


def _well_formed_binds(contexts: dict[object, object]) -> dict[object, object]:
    """Drop the keybinds that have the wrong shape, keep the others.

    A hand edit that puts a number or a list where the bindings of one
    action go costs that action its binding (it keeps the default), not all
    the keybinds. A single binding written without the list is accepted.

    Returns:
        dict[object, object]: Context to action to a list of binding names.

    """
    kept: dict[object, object] = {}
    for context, actions in contexts.items():
        if not isinstance(actions, dict):
            continue
        binds: dict[object, object] = {}
        for action, texts in actions.items():
            names = [texts] if isinstance(texts, str) else texts
            if isinstance(names, list | tuple) and all(
                isinstance(name, str) for name in names
            ):
                binds[action] = names
        kept[context] = binds
    return kept


def _clamped(value: object, low: int, high: int) -> object:
    """Move a number into a range; anything else is left for validation.

    Returns:
        object: `value` within `low` and `high` as an integer.

    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return value
    if isinstance(value, float) and not math.isfinite(value):
        return value
    return min(max(int(value), low), high)


class ButtonStyle(_Model):
    """Button look."""

    width: int = 128
    height: int = 32
    border_width: int = 4
    border_radius: int = 4
    font_size: int = 16


class SlotStyle(_Model):
    """Inventory slot look."""

    border_width: int = 4
    padding: int = 12
    alpha: int = 159
    amount_font_size: int = 12


class MainMenuStyle(_Model):
    """Main menu look."""

    button_spacing: int = 48


class TouchButtonStyle(_Model):
    """An on-screen button of the touch controls."""

    action: str
    """The game action it holds down, as in the keybinds (`jump`)."""
    label: str
    column: int = Field(default=0, ge=0)
    """Grid cell from the right edge, in steps of a button and a gap."""
    row: int = Field(default=0, ge=0)
    """Grid cell from the bottom edge."""
    span: int = Field(default=1, ge=1)
    """Cells the button covers each way."""


class TouchStyle(_Model):
    """On-screen touch controls: sizes at the 100% GUI scale, and timing."""

    opacity: float = Field(default=0.6, gt=0, le=1)
    """How opaque the controls are; the world shows through."""
    margin: int = 24
    """Distance of the stick and the buttons from the screen edges."""
    stick_radius: int = 80
    knob_radius: int = 32
    stick_catch: float = Field(default=1.6, ge=1)
    """How far from the stick a finger still takes it, in stick radii."""
    dead_zone: float = Field(default=0.3, ge=0, lt=1)
    """Share of the radius the knob moves before the player walks."""
    jump_zone: float | None = Field(default=0.6, gt=0, le=1)
    """Share of the radius the knob goes up to jump; `None` never jumps."""
    sprint_reach: float | None = Field(default=1.3, gt=1)
    """Finger distance in stick radii from which the player sprints;
    `None` never sprints."""
    button_size: int = 72
    button_gap: int = 12
    font_size: int = 16
    hold_seconds: float = Field(default=0.25, gt=0)
    """How long a finger rests on the world before it mines or attacks;
    a shorter touch is a tap, which places or uses."""
    tap_slop: int = 12
    """How far a finger may wander and still tap."""
    pinch_step: float = Field(default=1.3, gt=1)
    """How much two fingers spread or close to zoom one step."""
    scroll_drag: int = 40
    """Pixels a finger drags in the menus per step of the mouse wheel."""
    buttons: tuple[TouchButtonStyle, ...] = (
        TouchButtonStyle(action="jump", label="Jump", span=2),
        TouchButtonStyle(action="inventory", label="Items", column=2),
        TouchButtonStyle(action="drop_item", label="Drop", column=2, row=1),
        TouchButtonStyle(action="world_map", label="Map", row=2),
        TouchButtonStyle(action="chat", label="Chat", column=1, row=2),
    )


class ThemeColors(_Model):
    """Every color a theme defines. Each may have an alpha component."""

    background: Rgba
    """Screen clear color, behind everything."""
    panel: Rgba
    """Panels behind menu content."""
    button_inner: Rgba
    button_border: Rgba
    button_hover: Rgba
    text: Rgba
    text_dim: Rgba
    """Secondary text, like hints."""
    accent: Rgba
    """Selection: the active hotbar slot, page or binding."""


class BackgroundKind(StrEnum):
    """What fills the screen behind menus."""

    SHADER = "shader"
    """Animated, pixelated noise in the theme's colors."""
    IMAGE = "image"
    SOLID = "solid"


class ThemeBackground(_Model):
    """Menu background of a theme."""

    kind: BackgroundKind = BackgroundKind.SHADER
    colors: tuple[Color, Color, Color] = (
        (20, 16, 40),
        (70, 40, 110),
        (240, 140, 90),
    )
    """Dark, middle and highlight color of the shader."""
    speed: float = 1.0
    pixel_size: int = 4
    """Size of the shader's pixels, to match the pixel art."""
    image: str | None = None
    """Texture for `kind: image`."""


class Theme(_Model):
    """A named look for the GUI."""

    label: str
    colors: ThemeColors
    background: ThemeBackground = ThemeBackground()


class FontStyle(_Model):
    """A font to choose from."""

    label: str
    file: str | None = None
    """File in `assets/fonts`."""
    system: tuple[str, ...] = ()
    """Fonts installed on the computer to use instead, first found wins,
    for fonts that may not be shipped with the game. Without `file` or
    any of these, pygame's built in font is used."""
    pixel_grid: float = Field(default=0, ge=0)
    """For pixel fonts, the size at which one font pixel is one screen
    pixel: units per em divided by the units of one font pixel. Text is
    drawn at that size, enlarged by whole factors. 0 for smooth fonts."""
    scale_step: float | None = None
    """Requested text size per enlargement step; `pixel_grid` if unset.
    Fonts drawn large at their native size use a smaller step, so
    headings are still enlarged."""


class UiConfig(_Model):
    """GUI styling and themes, `ui.json`."""

    default_theme: str
    themes: dict[str, Theme]
    default_font: str = "vt323"
    fonts: dict[str, FontStyle] = Field(
        default_factory=lambda: {
            "vt323": FontStyle(
                label="VT323", file="VT323.ttf", pixel_grid=25, scale_step=20
            ),
            "jersey": FontStyle(
                label="Jersey 10", file="Jersey10.ttf", pixel_grid=1400 / 75
            ),
            "pixelify": FontStyle(
                label="Pixelify Sans",
                file="PixelifySans.ttf",
                pixel_grid=10,
            ),
            "arial": FontStyle(
                label="Arial", system=("arial", "liberationsans", "arimo")
            ),
            "classic": FontStyle(label="Classic"),
        }
    )
    outer_padding: int = 16
    button: ButtonStyle = ButtonStyle()
    slot: SlotStyle = SlotStyle()
    main_menu: MainMenuStyle = MainMenuStyle()
    touch: TouchStyle = TouchStyle()

    @model_validator(mode="after")
    def _default_theme_exists(self) -> UiConfig:
        """Check that the default theme is defined.

        Returns:
            UiConfig: The validated config.

        Raises:
            ValueError: The default theme is missing.

        """
        if self.default_theme not in self.themes:
            msg = f"Unknown default theme {self.default_theme!r}"
            raise ValueError(msg)
        return self


class AnimationClip(_Model):
    """A sequence of frames loaded from a texture directory."""

    path: str
    frame_ticks: int = 5
    loop: bool = False
    sequence: tuple[int, ...] = ()
    """Order in which the frames are shown, one step per `frame_ticks`; a
    frame may come up several times, for a pause or an occasional fidget.
    Empty means the frames in turn."""

    def frame_index(self, age: int, frame_count: int) -> int:
        """Frame to display after `age` ticks.

        Returns:
            int: Index in `range(frame_count)`.

        """
        if frame_count <= 0:
            return 0
        index = max(age, 0) // max(self.frame_ticks, 1)
        if self.sequence:
            step = (
                index % len(self.sequence)
                if self.loop
                else min(index, len(self.sequence) - 1)
            )
            return min(self.sequence[step], frame_count - 1)
        if self.loop:
            return index % frame_count
        return min(index, frame_count - 1)


class Fidget(AnimationClip):
    """A short clip played now and then while a mob keeps to one action."""

    name: str
    action: str = "idle"
    """The action it interrupts, which resumes when the clip is over."""
    after: int = Field(default=0, ge=0)
    """Ticks the mob must have kept to the action before it may play."""
    weight: int = Field(default=1, ge=1)
    """How often it is picked, next to the others that may play."""


class Variant(_Model):
    """A colouring a creature may come in."""

    name: str
    """Key of its clips in `AnimationsConfig.mobs`; the kind's own name for
    the plain one."""
    grounds: tuple[str, ...] = ()
    """Blocks it is at home on, the ground below where it is first seen;
    empty for anywhere."""
    weight: int = Field(default=1, ge=1)
    """How often it is picked, next to the other variants that fit."""


class Transition(_Model):
    """A clip played once when an animation changes from one to another."""

    from_: tuple[str, ...] = Field(alias="from")
    to: tuple[str, ...]
    play: str
    """Clip played in between; it must not loop."""


MIN_SWING_KEYS = 2
"""A swing needs at least its start and its end."""


class SwingKey(_Model):
    """One keyframe of a swing."""

    at: float = Field(ge=0, le=1)
    """When, as a fraction of the swing."""
    arm: str
    """Arm pose, by its name in the rig."""
    item: float
    """Direction the item points, from grip to head: degrees clockwise
    from straight forward."""
    behind: bool = False
    """The arm and item are behind the body, as when it turns away."""
    scale: float = Field(default=1.0, gt=0)
    """Item size, smaller when it points at the viewer."""
    body: str | None = None
    """Body pose (a clip of the mob) shown while standing, like stepping
    onto a shovel. `None` keeps the current animation."""
    off_arm: str | None = None
    """Arm pose of the other hand, behind the body, for two-handed tools.
    `None` holds the tool with one hand. Spreading the hands opens a
    scissor tool, see `ScissorTool`."""


class ScissorTool(_Model):
    """An item drawn in use as two halves on a hinge, like the lopper.

    Each hand holds one handle, so the blades open as the hands part and
    snap shut as they meet.

    Both images point their blade forward (right) from the handle, with
    the hinge at the same pixel.
    """

    front: str
    """Texture of the half held by the front hand, drawn over the body."""
    back: str
    """Texture of the half held by the other hand, drawn behind the body."""
    hinge: tuple[float, float]
    """Hinge position in both images, in pixels from their top left."""
    reach: float = Field(gt=0)
    """Pixels from between the hands to the hinge, along the item
    direction of the swing keyframes."""


class ToolUseConfig(_Model):
    """How a mob swings items.

    The body is drawn without its front arm, then the item rotating around
    the hand, then the arm pose closest to the item's direction.
    """

    armless: str
    """Texture directory with an armless copy of every clip."""
    bare: str
    """Texture directory with a copy of every clip without either arm, for
    swings holding the tool in both hands."""
    arm: str
    """Texture directory with the front arm poses."""
    rig: str
    """JSON file with shoulder and hand positions, see `Rig`."""
    swing: tuple[float, float] = (-100.0, 55.0)
    """Direction of the arm at the start and end of a swing, in degrees,
    clockwise from straight forward."""
    wrist: tuple[float, float] = (-90.0, -15.0)
    """Angle of the item to the arm at the start and end of a swing: cocked
    back across the fist, then snapping through to strike."""
    grip: tuple[float, float] = (0.15, 0.85)
    """Where the hand holds an item image, as a fraction of its size. Item
    images point up and forward (45 degrees) from the grip."""
    overhead_arms: tuple[str, ...] = (
        "overhead",
        "up",
        "forward",
        "down_forward",
    )
    """Arm poses of the overhead swing, picked by the arm's direction."""
    styles: dict[str, tuple[SwingKey, ...]] = Field(default_factory=dict)
    """Swings of tool kinds that are not overhead, like the axe's chop:
    keyframes over the swing. Other items swing overhead."""
    mirrored: tuple[str, ...] = ()
    """Tool kinds whose item is mirrored across its handle, for images with
    the blade on the wrong side for a swing that turns counterclockwise
    facing right."""
    scissors: dict[str, ScissorTool] = Field(default_factory=dict)
    """Items, by name, drawn in use as two halves instead of their icon.
    Their swing style needs an `off_arm` for the second hand."""

    @field_validator("styles")
    @classmethod
    def _keys_in_order(
        cls, styles: dict[str, tuple[SwingKey, ...]]
    ) -> dict[str, tuple[SwingKey, ...]]:
        """Check that keyframes run from 0 to 1 in order.

        Returns:
            dict[str, tuple[SwingKey, ...]]: The styles.

        Raises:
            ValueError: A style's keyframes are out of order.

        """
        for kind, keys in styles.items():
            times = [key.at for key in keys]
            if len(times) < MIN_SWING_KEYS or (times[0], times[-1]) != (0, 1):
                msg = f"{kind}: keyframes must run from 0 to 1"
                raise ValueError(msg)
            if times != sorted(times):
                msg = f"{kind}: keyframes must be in order"
                raise ValueError(msg)
        return styles

    @model_validator(mode="after")
    def _mirrored_have_styles(self) -> ToolUseConfig:
        """Check that mirrored tool kinds have their own swing.

        Returns:
            ToolUseConfig: The config.

        Raises:
            ValueError: A mirrored kind swings overhead.

        """
        for kind in self.mirrored:
            if kind not in self.styles:
                msg = f"{kind}: only keyframed swings can be mirrored"
                raise ValueError(msg)
        return self


class ArmRig(_Model):
    """Front arm poses: their shoulder, hand positions and directions."""

    shoulder: tuple[float, float]
    names: tuple[str, ...] = ()
    """Name of each pose, for swing keyframes."""
    angles: tuple[float, ...]
    """Direction of each pose, degrees clockwise from straight forward."""
    hands: tuple[tuple[float, float], ...]


class Rig(_Model):
    """Attachment points in sprite pixels, written next to the frames."""

    shoulders: dict[str, tuple[tuple[float, float], ...]]
    """Front shoulder in every frame of every clip."""
    arm: ArmRig


class AnimationsConfig(_Model):
    """Which textures make up which animation, `animations.json`."""

    mobs: dict[str, dict[str, AnimationClip]]
    transitions: dict[str, tuple[Transition, ...]] = Field(
        default_factory=dict
    )
    """Per mob, clips that bridge changes between animations."""
    fidgets: dict[str, tuple[Fidget, ...]] = Field(default_factory=dict)
    """Per mob, clips it plays at random while it stands about."""
    tool_use: dict[str, ToolUseConfig] = Field(default_factory=dict)
    """Per mob, how it swings items."""
    variants: dict[str, tuple[Variant, ...]] = Field(default_factory=dict)
    """Per kind, the colourings individuals come in. The first is the plain
    kind, which is also what a creature gets where no other variant is at
    home."""
    particles: dict[str, AnimationClip]
    clouds: str
    cursor: str
    window_icon: str
    transparent_color: Color = (255, 0, 254)

    @model_validator(mode="after")
    def _variants_have_the_kinds_clips(self) -> AnimationsConfig:
        """Check that every variant plays the same clips as its kind.

        Returns:
            AnimationsConfig: The validated config.

        Raises:
            ValueError: A variant is missing, or has other clips.

        """
        for kind, variants in self.variants.items():
            names = [variant.name for variant in variants]
            if names[0] != kind:
                msg = f"{kind} variants must begin with the plain {kind}"
                raise ValueError(msg)
            for name in names:
                if (
                    self.mobs.get(name, {}).keys()
                    != self.mobs.get(kind, {}).keys()
                ):
                    msg = f"{name} does not play the clips of {kind}"
                    raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _transitions_use_known_clips(self) -> AnimationsConfig:
        """Check that transitions name clips of their mob.

        Returns:
            AnimationsConfig: The validated config.

        Raises:
            ValueError: A transition names an unknown or looping clip.

        """
        for mob, transitions in self.transitions.items():
            clips = self.mobs.get(mob, {})
            for transition in transitions:
                names = {*transition.from_, *transition.to, transition.play}
                unknown = names - clips.keys()
                if unknown:
                    msg = f"{mob} transition uses unknown clips {unknown}"
                    raise ValueError(msg)
                if clips[transition.play].loop:
                    msg = f"{mob} transition clip {transition.play} loops"
                    raise ValueError(msg)
        return self


def load_model[M: BaseModel](model: type[M], path: Path) -> M:
    """Validate a JSON file against a model.

    Returns:
        M: The parsed model.

    """
    return model.model_validate_json(path.read_text(encoding="utf-8"))
