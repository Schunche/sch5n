# Copyright (c) 2026 Schunche
"""The game itself, as one client of a server.

Single player runs a server inside the game, connected in memory. Opening
it to the local network makes that server listen for other players too.
"""

from __future__ import annotations

import errno
import math
import time
from dataclasses import replace
from itertools import starmap
from typing import TYPE_CHECKING, ClassVar

import numpy as np

from sch5n.client import keys
from sch5n.client.achievements import ToastQueue, draw_toast, toast_height
from sch5n.client.aim import Aim, SmartAim, interactive_pick
from sch5n.client.block_hint import block_hint
from sch5n.client.boss_bar import boss_bar
from sch5n.client.camera import FLASH_SCALE, SHAKE_SCALE, Camera, quake
from sch5n.client.chat import (
    ChatBox,
    ChatFrame,
    ChatLink,
    LinkKind,
    achievement_titles,
    chat_width,
    format_line,
    wrap,
)
from sch5n.client.feedback import Feedback
from sch5n.client.fishing_view import draw_fishing
from sch5n.client.furnace_view import arrow_rect, draw_furnace, stall
from sch5n.client.hints import (
    CROWDED_STACKS,
    Controls,
    Hints,
    Situation,
    readable,
)
from sch5n.client.hud import (
    ARMOR_SLOT_NAMES,
    BOSS_BAR,
    BOSS_NAME_GAP,
    BOSS_NAME_SIZE,
    EFFECT_LABEL_SIZE,
    Hud,
    LineKind,
    SlotLook,
    TooltipLine,
    draw_boss,
    draw_breath,
    draw_vitals,
    effect_tooltip,
    item_tooltip,
    stack_title,
    vital_boxes,
    vital_tooltip,
)
from sch5n.client.hud_layout import (
    EFFECT_LABEL,
    GAP,
    DebugSpec,
    FlowItem,
    HudPlan,
    HudSpec,
    column_width,
    factor,
    plan_hud,
    reserved_column,
    scaled,
)
from sch5n.client.inventory_mouse import (
    BUTTONS,
    InventoryMouse,
    Spot,
    SpotKind,
    acts_on_world,
    craft_refusal,
    furnace_click_refusal,
    quick_move_outcome,
)
from sch5n.client.item_palette import ItemPalette
from sch5n.client.keybinds import DEFAULTS, Action, Context
from sch5n.client.mob_notes import PetNotes
from sch5n.client.motion import Motion
from sch5n.client.music import pick_track
from sch5n.client.name_tags import Look, NameTags, TagView, draw_tags
from sch5n.client.pickups import PickupFeed
from sch5n.client.placement import door_blocked
from sch5n.client.player_colors import player_color
from sch5n.client.player_list import (
    HOST_MARK,
    YOU_MARK,
    PlayerRow,
    player_rows,
)
from sch5n.client.recipe_book import RecipeBook, fill_refusal
from sch5n.client.render.batch import RGBA, rgba
from sch5n.client.render.biome_sky import dryness
from sch5n.client.render.minimap import (
    MAP_TILES,
    MiniMap,
    block_colors,
)
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.scenes.settings import (
    FOCUS_LOST_NOTE,
    STEAM_GONE,
    SettingsScene,
)
from sch5n.client.signbox import SignBox
from sch5n.client.soundscape import Soundscape, craft_sound, heard_from
from sch5n.client.touch import Hold, Tap, TouchControls, TouchOutput
from sch5n.client.trash_slot import TrashSlots
from sch5n.client.ui import (
    PANEL_PAD,
    PANEL_RADIUS,
    PANEL_TITLE,
    PLATE_ALPHA,
    Align,
    Button,
    CraftingLayout,
    InventoryLayout,
    aligned_rect,
    button_at,
    fitted_width,
    hit_button,
    plate_rect,
    wrap_to_width,
)
from sch5n.client.window import (
    CharEvent,
    FocusEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
    TouchEvent,
)
from sch5n.client.world_map import WorldMap
from sch5n.client.world_start import (
    Launch,
    WorldOptions,
    given_source,
    launch,
    plan_for,
    start_map_source,
)
from sch5n.client.world_view import WorldRenderer
from sch5n.game.chat import ChatKind, TypingGate
from sch5n.game.commands import completions, craftable
from sch5n.game.config import ShakeLevel
from sch5n.game.crafting import crafted, find_recipe
from sch5n.game.daylight import DAY_SECONDS, daylight, phase
from sch5n.game.inventory import ARMOR_PARTS, HOTBAR_SIZE, ItemStack
from sch5n.game.mobs import KINDS
from sch5n.game.player import HEAD_OFFSET, Swing
from sch5n.game.session import (
    BOSS,
    MIN_SPRINT_HUNGER,
    TickInput,
)
from sch5n.game.smelting import FUEL, FURNACE, INPUT, LIT_FURNACE
from sch5n.game.vitals import MAX_HEALTH, MAX_HUNGER, WELL_FED
from sch5n.game.worldmap import view_area
from sch5n.i18n import tr, translate_line
from sch5n.log.logger import LOGGER
from sch5n.net.client import ClientSession, SessionState
from sch5n.net.notices import describe_end
from sch5n.net.protocol import ChatMessage, InventoryAction
from sch5n.net.steam import SteamListener
from sch5n.world.save import (
    World,
    describe_save_error,
    save_world,
    unique_name,
    world_path,
)
from sch5n.world.saver import log_failed_save
from sch5n.world.tilemap import CHUNK_SHIFT
lazy from sch5n.client.scenes.menu import MainMenu
lazy from sch5n.math.rect import Rect
lazy from sch5n.net.discovery import lan_addresses

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.client.app import App
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.window import Event
    from sch5n.game.inventory import Inventory
    from sch5n.game.mobs import Mob
    from sch5n.game.player import Player
    from sch5n.net.client import ClientWorld
    from sch5n.server.server import Server

REFUSED_COLOR = (235, 60, 50)
"""Outline of a tile a block was turned down at."""
OUT_OF_REACH_COLOR = (150, 156, 178)
OUT_OF_REACH_ALPHA = 0.3
"""Outline of a tile under the mouse that is beyond the player's reach."""
HALO_WIDTH = 1.5
"""Pixels of the dark line outside a tile's outline."""
HALO_ALPHA = 0.55
"""How dark that line is: enough to read on a birch trunk or snow."""
FULL_NOTICE_TICKS = 180
"""How long "Your inventory is full" stays up."""
UNUSED_NOTICE_TICKS = 300
"""How long the reason an item did nothing stays up."""
CATCH_UP_TICKS = 180
"""How long after joining the chat lines are taken as the old log, unless
the player's own join line says it is over."""
OLD_CHAT_TICKS = 1 << 20
"""How long ago a line of the old log counts as said, so it has faded."""
WARNING_SECONDS = 1.0
"""Seconds a low bar takes to glow and fade once."""
NOTICE_TICKS = 600
"""How long a notice, like the LAN address, stays on screen."""
ERROR_HOLD_TICKS = 240
"""How long a notice of something that went wrong (a failed save) keeps the
screen to itself: a newer notice waits for it instead of hiding it."""
QUIET_SECONDS = 3.0
"""Seconds without a word from the server after which the game says it is
waiting for it, instead of just standing still."""
NOTICE_SIZE = 16
NOTICE_WRAP = 560
"""Widest a line of a notice gets, at 100%: longer ones go on a second line
instead of being cut off at the end."""
NOTICE_LINES = 3
"""Most lines of a notice."""
MIN_STACK_WIDTH = 100
"""Narrowest the stack at the top left gets beside the player, at 100%."""
SLEEP_FADE_IN = 2.5
"""Seconds in bed until the screen is dark."""
SLEEP_FADE_OUT = 0.8
"""Seconds the screen takes to light up after getting up."""
SLEEP_DARK = 0.88
"""Opacity of the dark screen at its darkest."""
SLEEP_TEXT_SHARE = 0.25
LEAVE_BED_W = 140
LEAVE_BED_H = 36
LEAVE_BED_SHARE = 0.68
"""Where the button sits, as a share of the screen height."""
DEATH_TICKS = 180
"""How long the death screen stays."""
DEATH_SIZE = 48
DEATH_CAUSE_TICKS = 20
"""How far from the death screen the chat line about it may come, in ticks."""
DEATH_FADE_IN = 0.3
"""Seconds the red and the words of the death screen take to come in."""
ARMOR_LABEL = TextStyle(
    size=14, color=rgba((220, 220, 230)), anchor=Anchor.BOTTOM_RIGHT
)
"""Style of the text above the armor slots."""
INTERACT_OUTLINE = (255, 214, 90)
MOB_DOT = (230, 60, 60)
PLAYER_DOT = (80, 220, 110)
SELF_DOT = (250, 240, 120)
PET_DOT = (110, 190, 255)
"""Minimap colour of a tamed wolf."""
PLAYER_DOT_SIZE = 3.0
"""Tiles across of a player's minimap dot; a creature's is 2."""
SELF_RING_SIZE = 4.0
"""Tiles across of the dark ring under the own dot."""
HURT_FLASH_TICKS = 12
PICKUP_SIZE = 16
PICKUP_ICON = 20
PICKUP_GAP = 4
"""Text size, icon size and spacing of the pickup popups."""
PICKUP_PLATE = 4
"""Space the dark plate of a pickup popup keeps round it."""
HURT_SHAKE = 3.0
"""World pixels the picture shakes at first when the player is hurt."""
DEBUG_SIZE = 14
"""Font size of the F3 lines."""
DEBUG_GAP = 2
"""Pixels between two F3 lines."""
DEBUG_PLATE = 6
"""Pixels the dark plate behind the F3 lines reaches past them."""
DEBUG_PLATE_ALPHA = 0.55
FURNACE_CELLS = ((0.0, 0.0), (0.0, 2.0), (2.5, 1.0))
"""Ore above fuel, with the flame between, and the result at the far end."""
FURNACE_LABELS_BESIDE = 2
"""The first labels (ore, fuel) sit beside their slots, the last below."""
FURNACE_LABEL_SIZE = 14
FURNACE_LABEL_MARGIN = 6
"""Free space between a furnace label and the frame."""
FURNACE_SLOTS = ("Input", "Fuel", "Result")
"""Names above the slots of an open furnace."""
FURNACE_HINTS = ("ore", "fuel", "result")
"""Silhouettes of the furnace slots, see `assets.SLOT_HINTS`."""
PLAYER_LIST_GAP = 4
"""Pixels between rows of the player list."""
ZOOM_LEVELS = (0.5, 1.0, 2.0, 3.0)
"""World zoom steps: whole numbers or halves, so pixels stay sharp."""
NIGHT_BELOW = 0.35
GROWL_RANGE = 22
"""Tiles from the player within which a wolf can be heard."""
GROWL_CHANCE = 0.3
"""Chance, at each look, that a wolf nearby growls."""
SPLASH_GAP = 24
"""Ticks that must pass before the player is heard splashing again."""
SPLASH_GAIN = 0.7
"""Loudness of diving in, as a share of an effect."""
SPLASH_OUT_GAIN = 0.35
"""Loudness of climbing out: only a soft drip and wash."""
HOTBAR_SOUND = "ui_hover"
"""The soft tick of the menus, which the hotbar borrows."""
HOTBAR_GAP = 3
"""Ticks between two ticks of the hotbar selection moving, so a wheel spun
fast does not chatter."""
HOTBAR_ECHO = 10
"""Ticks in which a move of the selection still counts as the answer to a key
or wheel the player used (the server confirms it, and may be far away)."""
LAVA_HEARING = 8
"""Tiles from the player within which lava bubbles can be heard."""
LAVA_BUBBLE_CHANCE = 0.5
"""Chance, at each look, that lava nearby bubbles."""
AUTOSAVE_SECONDS = 180
"""Seconds between the saves of a hosted world while it is played."""
MUSIC_CHECK = 30
"""Ticks between looks at which music should play."""
DARK_DEPTH = 8
"""Tiles under the surface from which the tip about torches may show."""
LIGHT_ITEMS = frozenset({"torch", "lantern", "campfire", "glow_crystal"})
"""What lights the way, so no tip about the dark is needed."""
MUSIC_DEPTH = 24
"""Tiles under the surface from which the cave music plays."""
"""Daylight under which the night tip is given."""
HURT_FLASH_ALPHA = 0.3
UNDERWATER_TINT = 0.35
"""Opacity of the blue veil over the screen under water."""
MIN_BOOK_WIDTH = 220
"""Narrowest recipe book worth showing."""
CHEST_COLUMNS = 9
"""Slots per row in an open chest."""
MIN_CHEST_COLUMNS = 4
"""Fewest columns a chest is squeezed to where a button is in the way."""
SCROLLBAR_WIDTH = 4
AWAY = 100_000
"""Pixels off the window that a panel put away is laid out at."""
CARET_TICKS = 30
"""Ticks the chat caret is on or off."""
SIGN_READ_TILES = 9
"""How close the player must be to read a sign's text in the world."""
SIGN_TEXT_SIZE = 12
SIGN_LINE_CHARS = 20


TOUCH_CONTROLS = Controls(
    left="Stick left",
    right="right",
    jump="Jump",
    use="Holding",
    place="a tap",
    inventory="Items",
    smart_cursor=None,
    sort=None,
    sprint=None,
    split="Long press",
    world_map="Map",
    minimap=None,
)
"""The controls the tips name with the touch controls on."""


def _count(number: int, noun: str) -> str:
    """Write a count for the F3 lines: `1 player`, `2 players`.

    Returns:
        str: The number and the noun, in the plural unless it is one.

    """
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def container_title(block: str) -> str:
    """Name an open container for its frame.

    Returns:
        str: Like `Large Chest` or `Furnace`, in the language in use; a
        burning furnace is just a furnace.

    """
    name = block.removeprefix("treasure_")
    if name == LIT_FURNACE:
        name = FURNACE
    return tr(name.replace("_", " ").title())


def with_palette_hint(lines: list[TooltipLine]) -> list[TooltipLine]:
    """Add how to take an item from the creative palette to its tooltip.

    The line goes with the description, the other how-to line, before the
    stats; the flavour stays last.

    Returns:
        list[TooltipLine]: A new list of the lines with the hint.

    """
    at = 1
    while at < len(lines) and lines[at].kind is LineKind.TEXT:
        at += 1
    hint = TooltipLine(tr("Click for a full stack. Shift click: backpack."))
    return [*lines[:at], hint, *lines[at:]]


class PlayScene(Scene):  # ruff: ignore[too-many-public-methods]
    """Plays a game served by a server, local or remote."""

    has_backdrop = True
    _book_taken: tuple[tuple[float, ...], ...] = ()
    chest_scroll: int = 0
    """Rows of a long chest scrolled past."""
    _crafting_hidden: bool = False
    """Whether a chest or furnace has taken the crafting grid's place."""
    bag_scroll: int = 0
    """Rows of the bag scrolled past, when a short window shows only some."""
    """What the recipe book was last placed around."""

    presence: ClassVar[str] = "Playing"

    def __init__(  # ruff: ignore[too-many-statements]
        self, app: App, session: ClientSession, server: Server | None = None
    ) -> None:
        """Play in a joined session.

        Args:
            app: The application.
            session: A session that has been welcomed by its server.
            server: The server running inside this game, if it hosts.

        Raises:
            ValueError: The session has not joined yet.

        """
        super().__init__(app)
        if session.world is None:
            msg = "The session has not joined a game yet"
            raise ValueError(msg)
        self.session = session
        self.server = server
        self.player_name = app.settings.player_name
        """Name joined with. Saves use it, even if the setting changes
        during the game."""
        self.world: ClientWorld = session.world
        self.tile_size = app.content.game.tile_size
        self.camera = Camera()
        self.motion = Motion(self.tile_size)
        """Draws bodies between ticks on screens that draw faster."""
        self.renderer = WorldRenderer(app)
        self.inventory_open = False
        self.mouse = InventoryMouse(session, quick=self._quick_move)
        self.debug = False
        self.chat = ChatBox()
        self.sign_box = SignBox()
        self.chat.complete = self._complete_chat
        self.chat.cheats = self.world.cheats
        self.chat.chat_keys = self._chat_keys
        self.chat.draw_icon = self._draw_chat_icon
        self.chat.labels = {
            item.name: ItemStack(item, 1).display_name
            for item in app.content.items
        }
        self.chat.titles = achievement_titles(app.content.achievements)
        self._deaths_seen = 0
        self.death_ticks = 0
        self._death_cause: tuple[int, str] | None = None
        """Tick and chat line of the player's latest death, which says what
        killed them."""
        self._death_began = -DEATH_TICKS
        """Tick the death screen last came up."""
        self._thrown_click = False
        """Whether a click threw the cursor stack and its button is still
        down, which then does nothing in the world."""
        self.minimap_open = False
        self.world_map = WorldMap(app, session, self.world)
        """The full screen map, opened with the world map key."""
        self.world_map.nicknames = self.chat.nicknames
        self._explored_at: tuple[int, int, int, int] | None = None
        """Tile area last marked as explored, so standing still costs
        nothing."""
        self._pings_heard = 0
        self._was_wet = False
        """Whether the player was in water a tick ago, to hear the splash."""
        self._splashed = -SPLASH_GAP
        """Tick of the last splash sound, so bobbing at the surface does not
        splash again and again."""
        self._hotbar_seen = 0
        """The hotbar slot that was selected a tick ago."""
        self._furnace_said: str | None = None
        """What the open furnace was last told to be stuck on."""
        self._hotbar_asked = -HOTBAR_ECHO - 1
        """Tick at which the player last asked to move the selection."""
        self._hotbar_ticked = -HOTBAR_GAP
        """Tick of the last tick sound of the selection moving."""
        self.soundscape = Soundscape(app.audio)
        """Hears the world: steps, blows, blocks, the ambience."""
        self.smart = SmartAim()
        self.fishing_tile: tuple[int, int] | None = None
        """The water the own player's line hangs in, while it does."""
        self.smart_tile: tuple[int, int] | None = None
        """The block Ctrl aims at, `None` while Ctrl is not held."""
        self.interact_tile: tuple[int, int] | None = None
        """The chest, door, station or the like a right click with Ctrl
        would use, `None` if there is none near the mouse."""
        self.sleep_fade = 0.0
        """0 awake, 1 fully dark: grows while the own player lies in bed."""
        self._sleep_chat = False
        """Whether the chat was opened by going to bed."""
        self._in_bed = False
        self.minimap: MiniMap | None = None
        self._minimap_generation = 0
        self.feedback = Feedback()
        """Signs of a refused block, a full inventory and a broken tool."""
        self.hurt_ticks = 0
        """Ticks left of the red flash after taking damage."""
        self._health_seen: int | None = None
        """Ticks left of the death screen."""
        self.book = RecipeBook(app.content)
        self.furnace_book = RecipeBook(app.content, smelting=True)
        """The smelting recipes, opened from the furnace's arrow."""
        self.palette = ItemPalette(app.content)
        """Every item, in the open inventory of a creative game."""
        self.trash = TrashSlots()
        """The slots in the open inventory that destroy what is put in."""
        self._chat_seen = 0
        self._chat_sounded = 0
        self._catching_up = True
        """Whether the chat lines coming in are the log from before this
        player joined, which stays in the history but is not popped up or
        beeped at; it ends with the player's own join line."""
        self.pet_notes = PetNotes()
        """Tells when a tamed wolf is told to stay or to follow."""
        self.name_tags = NameTags()
        """Which tags the other players have over their heads."""
        self._typing = TypingGate()
        """Tells the server when the chat opens and closes."""
        self._items_seen = 0
        """Items held a tick ago, to hear pickups."""
        self.hints = Hints(app.tick_rate, app.settings.seen_hints)
        self._bag_seen = False
        """Whether the inventory was opened in this game."""
        self._book_seen = False
        """Whether the recipe book was opened in this game."""
        self._sprinted = False
        """Whether the player ever ran with the sprint key held."""
        self._aimed = False
        """Whether the player ever held Ctrl over the world for the smart
        cursor."""
        self._map_used = False
        """Whether the player ever opened the world map."""
        self._minimap_used = False
        """Whether the player ever showed the corner map."""
        self.pickups = PickupFeed(app.tick_rate)
        """What the player picked up lately, shown beside the hotbar."""
        self.toasts = ToastQueue(app.tick_rate)
        """Achievements just unlocked, shown one at a time."""
        self._achievements = {a.id: a for a in app.content.achievements}
        self._skip_char = False
        """Ignore the character typed by the key that opened the chat."""
        self.ticks = 0
        self.notice = ""
        self.notice_ticks = 0
        self._error_hold = 0
        """Ticks left in which the notice is an error that nothing replaces."""
        self._deferred: tuple[str, int] | None = None
        """A notice that came during the hold, shown once it is over."""
        self._clicks: tuple[str | None, str | None] = (None, None)
        """What was wrong with this tick's clicks, by `_judge_clicks`."""
        self._refusal_notice = ""
        self._idle_notice = ""
        """The notice of the last refused build, to take down once a build
        after it works."""
        self._debug_text: list[str] = []
        """The F3 lines of this frame."""
        self._jump_requested = False
        self.touch = TouchControls(app.ui.config.touch, app.tick_rate)
        """The stick and buttons on the screen, shown on touch screens."""
        self.touch.scrollable = self._scrolls_at
        self._tap: tuple[tuple[float, float], Action] | None = None
        """Where the world was tapped, and the action that uses for one
        tick: `PLACE_BLOCK`, or `USE_ITEM` with a weapon."""
        self._left = False
        self._save_failed = False
        """Whether the last save did not work, so a failure is told once."""
        self._steam_listener: SteamListener | None = None
        """Lets invited Steam friends into the hosted game."""
        self.lan_note = ""
        """What to add to the LAN address: the port that was used instead,
        or that others have to type it."""
        self.save_path: Path | None = None
        """Where leaving saves the hosted world."""
        player = self.world.player
        if player is not None:
            self.camera.center_on(player.body.center)
        self.buttons: list[Button] = []
        self._build_hud()
        self.update_layout()
        app.at_exit(self.leave)
        app.at_pause(self._on_pause)

    @classmethod
    def singleplayer(
        cls,
        app: App,
        world: World | None = None,
        save_path: Path | None = None,
    ) -> PlayScene:
        """Start a game served by a server inside this one.

        Args:
            app: The application.
            world: The world to play. `None` plays the map chosen on the
                command line, or the default one.
            save_path: Where leaving saves the world. `None` never saves.

        Returns:
            PlayScene: The scene.

        """
        settings = app.settings
        if world is None:
            name = tr("{name}'s world", name=settings.player_name)
            source = start_map_source(
                name, WorldOptions(), app.options.map_path, app.content
            )
        else:
            name = world.name
            source = given_source(world)
        return cls.adopt(app, launch(plan_for(app, name, source, save_path)))

    @classmethod
    def adopt(cls, app: App, started: Launch) -> PlayScene:
        """Play a world that `launch` started, possibly on another thread.

        Returns:
            PlayScene: The scene.

        """
        scene = cls(app, started.session, started.server)
        scene.save_path = started.save_path
        if started.server.friends_open:
            scene.open_to_friends()
        if started.world.recovered:
            scene.show_notice(
                tr(
                    "{name} was damaged, so the save before it was opened",
                    name=started.world.name,
                )
            )
        return scene

    @property
    def player(self) -> Player | None:
        """The player of this client."""
        return self.world.player

    @property
    def jump_requested(self) -> bool:
        """Whether a jump will be sent on the next tick."""
        return self._jump_requested

    @property
    def can_open_to_lan(self) -> bool:
        """Whether this game hosts and does not listen yet."""
        return self.server is not None and self.server.port is None

    @property
    def lan_address(self) -> str | None:
        """Where other players join, once open to the network."""
        if self.server is None or self.server.port is None:
            return None
        addresses = lan_addresses()
        host = addresses[0] if addresses else "localhost"
        return f"{host}:{self.server.port}"

    def open_to_lan(self) -> str | None:
        """Let players on the local network join this game.

        Returns:
            str | None: The address to join, `None` if it did not work.

        """
        if self.server is None:
            return None
        if self.server.port is None:
            settings = self.app.settings
            port, announce = settings.multiplayer_port, settings.lan_announce
            self.server.max_players = settings.max_players
            self.lan_note = ""
            try:
                self.server.listen("", port, announce=announce)
            except OSError as first:
                LOGGER.info("Cannot use port %s, using another", port)
                try:
                    self.server.listen("", 0, announce=announce)
                except OSError as error:
                    self.show_notice(
                        tr(
                            "Could not open to LAN: {error}. A firewall or "
                            "security program may be blocking the game.",
                            error=error.strerror or error,
                        ),
                        error=True,
                    )
                    return None
                # Another program holds the port, or the system does not
                # let this one have it (ports below 1024, for one).
                actual = self.server.port
                if first.errno == errno.EADDRINUSE:
                    self.lan_note = tr(
                        "Port {port} is in use, so this game uses port "
                        "{actual}.",
                        port=port,
                        actual=actual,
                    )
                else:
                    self.lan_note = tr(
                        "Port {port} cannot be used, so this game uses port "
                        "{actual}.",
                        port=port,
                        actual=actual,
                    )
            if not announce:
                self.lan_note += " " + tr(
                    "It is not listed for others (LAN announce is off): "
                    "they type the address."
                )
            if not lan_addresses():
                self.lan_note += " " + tr(
                    "No network was found, so only this computer can join."
                )
            self.lan_note = self.lan_note.strip()
        address = self.lan_address
        self.show_notice(tr("Open to LAN at {address}", address=address))
        return address

    @property
    def can_invite_friends(self) -> bool:
        """Whether this game hosts and Steam runs, to invite friends."""
        return self.server is not None and self.app.steam.available

    @property
    def friends_open(self) -> bool:
        """Whether Steam friends may join this hosted game now.

        Not when Steam could not make the lobby: the world stays set to
        open (it tries again next time), but the pause menu offers to open.
        """
        return (
            self.server is not None
            and self.server.friends_open
            and not self.app.steam.lobby_failed
        )

    def invite_friends(self) -> str:
        """Open the Steam overlay to invite friends into this game.

        Opens the game to friends first, see `open_to_friends`.

        Returns:
            str: What happened, for the player.

        """
        if not self.open_to_friends():
            return tr(STEAM_GONE)
        if not self.app.steam.invite_friends():
            return tr("Steam could not open the invite window")
        return tr("Pick friends to invite in the Steam overlay")

    def open_to_friends(self) -> bool:
        """Let Steam friends join this hosted game.

        Friends join over Steam, without any port forwarding, and see
        "Join Game" in their friends list. The choice is saved with the
        world, so it opens to friends again next time.

        Returns:
            bool: Whether Steam runs and this game hosts.

        """
        steam, server = self.app.steam, self.server
        if server is None:
            return False
        server.friends_open = True
        hub = steam.hub
        if hub is None:
            return False
        if not steam.hosting:
            if self._steam_listener in server.acceptors:
                server.acceptors.remove(self._steam_listener)
            settings = self.app.settings
            server.max_players = settings.max_players
            self._steam_listener = SteamListener(hub, steam.in_lobby)
            server.add_acceptor(self._steam_listener)
            steam.host_lobby(server.name, settings.max_players)
        return True

    def close_to_friends(self) -> None:
        """Let no new Steam friends join. Those playing stay.

        Saved with the world, like `open_to_friends`.
        """
        server = self.server
        if server is None:
            return
        server.friends_open = False
        if self._steam_listener in server.acceptors:
            server.acceptors.remove(self._steam_listener)
        self._steam_listener = None
        self.app.steam.leave_lobby()

    def notify(self, text: str) -> None:
        """Show a message over the game for a while."""
        self.show_notice(text)

    def show_notice(
        self, text: str, ticks: int = NOTICE_TICKS, *, error: bool = False
    ) -> None:
        """Show a message over the game for a while.

        An `error` (something failed, and the player has to do something
        about it) is not replaced for a short time: a notice that comes
        meanwhile is shown after it, the latest one only, and it is sounded
        like any other refusal.
        """
        if self._error_hold and not error:
            self._deferred = (text, ticks)
            return
        if error:
            self.app.audio.play("deny", self.app.settings)
        self._deferred = None
        self.notice = text
        self.notice_ticks = ticks
        self._error_hold = min(ERROR_HOLD_TICKS, ticks) if error else 0

    def _tick_notice(self) -> None:
        """Let the notice run down, and show the one an error held back."""
        if self.notice_ticks:
            self.notice_ticks -= 1
        if self._error_hold:
            self._error_hold -= 1
            if not self._error_hold and self._deferred is not None:
                self.show_notice(*self._deferred)

    def leave(self, *, save: bool = True) -> None:
        """Disconnect, and stop the server if this game hosts one.

        A hosted world is saved unless `save` is off. Closing the window
        leaves this way too, saving.
        """
        if self._left:
            return
        self._left = True
        self.app.audio.music(None, self.app.settings)
        self.soundscape.stop_ambience(self.app.settings)
        if self.minimap is not None:
            self.minimap.release()
            self.minimap = None
        self.world_map.release()
        self.renderer.release()
        self.session.close()
        self.app.steam.leave_lobby()
        if self.server is not None:
            self.server.close("The host left the game")
            if save:
                self._save_telling(leaving=True)
            else:
                # No save of this game may still write the file once the
                # world is opened again, nor a queued one after this.
                self.server.saver.discard()
        self.app.cancel_at_exit(self.leave)
        self.app.cancel_at_pause(self._on_pause)

    def _save_telling(
        self, *, leaving: bool = False, background: bool = False
    ) -> bool:
        """Save the hosted world; a failure is logged and told, not raised.

        A disk that is full or cannot be written to must not take the game
        down with it: the world stays in memory, and the next save may work.
        On leaving, the main menu says what was lost.

        With `background`, the game goes on while the file is written; a
        failure is then told a little later (`_tell_background_failure`).

        Returns:
            bool: Whether it was saved (a background save: started).

        """
        try:
            self.save(background=background)
        except Exception as error:  # ruff: ignore[blind-except]
            log_failed_save("Saving the world failed", error)
            self._tell_save_failure(error, leaving=leaving)
            return False
        if not background:
            self._save_failed = False
        return True

    def save_before_leaving(self) -> str | None:
        """Save the hosted world for "Save & Quit", telling if it cannot.

        Leaving after a failed save would throw the world away. This says so
        while the player is still in the game, to free some space and try
        again, or to give the changes up on purpose.

        Returns:
            str | None: What the player should read when the save failed;
            `None` when it worked, or this game has nothing to save.

        """
        if self.server is None or self.save_path is None:
            return None
        try:
            self.save()
        except Exception as error:  # ruff: ignore[blind-except]
            log_failed_save(
                "Saving the world to %s failed", error, self.save_path
            )
            return self._save_advice(error)
        self._save_failed = False
        return None

    def _save_advice(self, error: Exception) -> str:
        """Say why the world could not be saved, and what to check.

        Returns:
            str: A sentence for the player.

        """
        return tr(
            "{problem}. Check the free disk space and the worlds folder, "
            "then try again.",
            problem=translate_line(
                f"Could not save {self.server_name}: "
                f"{describe_save_error(error)}"
            ),
        )

    def _tell_save_failure(self, error: Exception, *, leaving: bool) -> None:
        """Say the world could not be saved; once while it keeps failing."""
        if leaving:
            reason = describe_save_error(error)
            self.app.notices.append(
                f"Could not save {self.server_name}: {reason}"
            )
        elif not self._save_failed:
            self.show_notice(self._save_advice(error), error=True)
        self._save_failed = True

    def _tell_background_failure(self) -> None:
        """Tell the player about a save in the background that failed."""
        if self.server is None:
            return
        if (error := self.server.saver.take_error()) is not None:
            self._tell_save_failure(error, leaving=False)
        elif self._save_failed and not self.server.saver.failing:
            self._save_failed = False

    @property
    def server_name(self) -> str:
        """The name of the world, for messages."""
        return self.world.server_name

    def save(self, *, background: bool = False) -> Path | None:
        """Save the hosted world where it was loaded from.

        With `background`, the game does not wait for the disk.

        Returns:
            Path | None: The file, `None` if this game saves nowhere.

        """
        if self.server is None or self.save_path is None:
            return None
        if background:
            self.server.save_in_background(
                self.save_path, owner=self.player_name
            )
        else:
            self.server.save(self.save_path, owner=self.player_name)
        return self.save_path

    def save_copy(self) -> str:
        """Save the world this client sees to this computer, as a new world.

        Guests keep a full copy of the server's world, so they can save it
        without asking. Their own inventory is saved with it, under their
        own name from the settings as it was when joining (the server may
        have changed it), as that is who plays the copy in single player.

        Returns:
            str: The new world's name.

        """
        directory = self.app.worlds_dir
        name = unique_name(directory, self.world.server_name)
        save_world(
            world_path(directory, name),
            name,
            self.world.tilemap,
            {self.player_name: self.world.inventory},
        )
        return name

    def _build_hud(self) -> None:
        """Size the HUD from the current GUI settings."""
        app = self.app
        inventory = app.content.game.inventory
        self.inventory_layout = InventoryLayout.create(
            inventory.columns,
            inventory.size,
            app.ui,
            round(app.batch.ui_pixel),
            room=app.screen[0],
        )
        self._bag_full = self.inventory_layout
        self.hud = Hud(
            app.assets, app.text, app.ui, self.inventory_layout.slot_size
        )
        self._lay_out_bag()
        self._lay_out_chest()
        self._place_book()

    def _lay_out_bag(self) -> None:
        """Place the bag, the crafting grid and the armor.

        In a window too short for the open inventory's panels (a bench's
        3x3 grid under a full bag, or a chest or furnace under the grid)
        the bag shows fewer rows under the hotbar, as many as leave the
        rest on the window; the wheel over it scrolls the others. With a
        chest or furnace open the bag keeps at least two rows besides the
        hotbar; if that does not leave room, the crafting grid and the
        armor give way to the container (their slots stay as they were).
        """
        full = self._bag_full
        pinned = -(-HOTBAR_SIZE // full.columns)
        if not self.inventory_open:
            self._place_bag(full, shown=full.rows, hidden=False)
            self.bag_scroll = 0
            return
        keep = pinned + (2 if self.world.chest is not None else 1)
        plans = [(rows, False) for rows in range(full.rows, keep - 1, -1)]
        if self.world.chest is not None:
            plans += [(rows, True) for rows in range(full.rows, pinned, -1)]
        if not plans:
            self._place_bag(full, shown=full.rows, hidden=False)
        for rows, hidden in plans:
            self._place_bag(full, shown=rows, hidden=hidden)
            if self._panels_fit():
                break
        # What the fitting plan scrolls to, if it scrolls at all.
        self.bag_scroll = self.inventory_layout.scroll

    def _place_bag(
        self, full: InventoryLayout, *, shown: int, hidden: bool
    ) -> None:
        """Lay the bag out with `shown` rows, and what hangs under it.

        Args:
            full: The bag with every row.
            shown: Rows to show, the hotbar's among them.
            hidden: Whether the crafting grid and the armor are put away.

        """
        self._crafting_hidden = hidden
        self.inventory_layout = (
            replace(
                full,
                rows_shown=shown,
                pinned=-(-HOTBAR_SIZE // full.columns),
                scroll=min(self.bag_scroll, full.rows - shown),
            )
            if shown < full.rows
            else full
        )
        self._lay_out_crafting()
        self._lay_out_armor()
        if self.world.chest is not None:
            self.chest_layout = self._chest_layout_now()

    def _panels_fit(self) -> bool:
        """Tell whether the panels under the bag are on the window.

        Returns:
            bool: Whether the crafting grid, the armor and its trash slot,
            and the open chest or furnace end above the bottom edge, and
            the chest and the trash slot clear the buttons.

        """
        layout = self.inventory_layout
        limit = self.app.screen[1] - layout.border
        panels = [layout.bounds(hotbar_only=False)]
        if not self._crafting_hidden:
            panels += [
                self.crafting_layout.bounds(),
                self.armor_layout.bounds(hotbar_only=False),
            ]
            if self.trash.main is not None:
                trash = self.trash.main.bounds(hotbar_only=False)
                if any(trash.collides(r) for r in self._corner_rects()):
                    return False
                panels.append(trash)
        if self.world.chest is not None:
            area = self._chest_area()
            if area.right > self.app.screen[0] or any(
                area.collides(r) for r in self._corner_rects()
            ):
                return False
            panels.append(area)
        return all(rect.bottom <= limit for rect in panels)

    def _scroll_bag(self, dy: float) -> bool:
        """Scroll the bag's rows, if the mouse is over a bag that scrolls.

        Returns:
            bool: Whether the bag took the wheel.

        """
        layout = self.inventory_layout
        if layout.max_scroll <= 0:
            return False
        if not layout.bounds(hotbar_only=False).contains_point(
            *self._pointer()
        ):
            return False
        step = -1 if dy > 0 else 1
        self.bag_scroll = min(max(layout.scroll + step, 0), layout.max_scroll)
        self._lay_out_bag()
        return True

    def _lay_out_armor(self) -> None:
        """Place the armor slots at the right end of the crafting row.

        They stay clear of the crafting grid, which is wider at a bench.
        The trash slot under them is only there in creative.
        """
        layout = self.inventory_layout
        step = layout.slot_size + layout.padding
        count = len(self.world.inventory.armor)
        crafting = self.crafting_layout
        gap = self.app.ui.outer_padding
        right_aligned = layout.origin[0] + (layout.columns - count) * step
        left = max(right_aligned, crafting.bounds().right + gap)
        top = crafting.slot_rect(0).y
        if left + count * step - layout.padding > self.app.screen[0] - gap:
            # No room beside a wide grid (a bench on a phone held upright):
            # the row goes under it, with its label between.
            label = self.app.text.measure("Mg", self._armor_label.size)[1]
            left = right_aligned
            top = (
                crafting.bounds().bottom
                + gap
                + label
                + layout.border
                + self.app.ui.px(2)
            )
        self.armor_layout = replace(
            layout, columns=count, slot_count=count, origin=(left, top)
        )
        if self.world.mode.creative:
            self.trash.place_main(self.armor_layout, layout.padding)
        else:
            self.trash.main = None

    def _lay_out_chest(self) -> None:
        """Place the open chest again, and the recipe book around it."""
        self.chest_layout = self._chest_layout_now()
        self._place_book()

    def _chest_layout_now(self) -> InventoryLayout:
        """Find where the framed grid of an open chest or furnace goes.

        It sits right of the inventory, or in the free space under it if
        the window is too narrow for that. A big chest that does not fit in
        the height left shows only the rows that fit; the wheel scrolls
        the others. Where not even one row clears the corner button (a
        landscape phone with a bench open), the chest gets fewer columns
        until one does.

        Returns:
            InventoryLayout: The layout of the container's slots.

        """
        layout = self.inventory_layout
        if self._is_furnace():
            return self._chest_at(
                replace(layout, columns=3, slot_count=3, cells=FURNACE_CELLS)
            )
        count = (
            len(self.world.chest)
            if self.world.chest is not None
            else self.app.content.blocks.by_name("chest").spec.container
            or CHEST_COLUMNS
        )
        found = self._chest_at(
            replace(layout, columns=CHEST_COLUMNS, slot_count=count, cells=())
        )
        for columns in range(CHEST_COLUMNS - 1, MIN_CHEST_COLUMNS - 1, -1):
            if self._chest_rows_fit(found) >= 1:
                break
            found = self._chest_at(
                replace(layout, columns=columns, slot_count=count, cells=())
            )
        return found

    def _chest_rows_fit(self, chest: InventoryLayout) -> int:
        """Count the rows of a placed chest layout that clear the buttons.

        Returns:
            int: Rows that fit above the bars, zero or less for none.

        """
        left = chest.origin[0] - self._panel_pad - chest.border
        top = (
            chest.origin[1]
            - self._panel_title
            - self._panel_pad
            - chest.border
        )
        width = chest.bounds(hotbar_only=False).w + 2 * self._panel_pad
        return self._rows_fit(chest, (left, top), width)

    def _armor_extent(self) -> Rect:
        """Find the box round the armor slots and the trash slot.

        The armor row can reach past the bag's right edge.

        Returns:
            Rect: The box; empty at the bag's top left when the crafting
            grid and the armor are put away.

        """
        box = self.armor_layout.bounds(hotbar_only=False)
        if self._crafting_hidden:
            return Rect(box.x, box.y, 0, 0)
        trash = self.trash.main
        if trash is None:
            return box
        other = trash.bounds(hotbar_only=False)
        left, top = min(box.x, other.x), min(box.y, other.y)
        return Rect(
            left,
            top,
            max(box.right, other.right) - left,
            max(box.bottom, other.bottom) - top,
        )

    def _chest_at(self, shape: InventoryLayout) -> InventoryLayout:
        """Place a chest or furnace grid of a given shape.

        Returns:
            InventoryLayout: `shape` with its origin, scrolling if it
            has more rows than fit.

        """
        layout = self.inventory_layout
        bounds = layout.bounds(hotbar_only=False)
        gap = self.app.ui.outer_padding
        slots = replace(shape, origin=(0.0, 0.0)).bounds(hotbar_only=False)
        frame_w = (
            max(
                slots.w,
                self._title_width(),
                self._furnace_width(slots, shape),
            )
            + 2 * self._panel_pad
        )
        crafting = self.crafting_layout.bounds()
        extent = self._armor_extent()
        beside = max(bounds.right, extent.right)
        spots = [
            (beside + 2 * gap, bounds.y),
            (crafting.right + gap, extent.bottom + gap),
            (bounds.x, max(crafting.bottom, extent.bottom) + gap),
        ]
        if self._crafting_hidden:
            spots = [spots[0], (bounds.x, bounds.bottom + gap)]
        reserved = self._column_reserve()
        wide = [
            spot
            for spot in spots
            if spot[0] + frame_w <= self._right_limit(spot[1], reserved, gap)
        ]
        left, top = (wide or spots[-1:])[0]
        if not shape.cells:
            left, top = self._roomiest_spot(shape, wide or spots[-1:], frame_w)
            shape = self._scrolled(shape, top, left, frame_w)
        return replace(
            shape,
            origin=(
                left + self._panel_pad + layout.border,
                top + self._panel_title + self._panel_pad + layout.border,
            ),
        )

    def _rows_fit(
        self, shape: InventoryLayout, spot: tuple[float, float], width: float
    ) -> int:
        """Count the rows of a chest framed at `spot` that fit above the bars.

        The frame, `width` wide, also keeps clear of a button under it, like
        the settings button in the corner.

        Returns:
            int: Rows of slots; zero or less when not even one fits.

        """
        left, top = spot
        gap = self.app.ui.outer_padding
        bottom = self.app.screen[1] - gap
        for rect in self._corner_rects():
            if rect.right > left and rect.x < left + width and rect.y > top:
                bottom = min(bottom, rect.y - gap)
        step = shape.slot_size + shape.padding
        room = (
            bottom
            - top
            - self._panel_title
            - 2 * (self._panel_pad + shape.border)
        )
        return int((room + shape.padding) // step)

    def _roomiest_spot(
        self,
        shape: InventoryLayout,
        spots: list[tuple[float, float]],
        width: float,
    ) -> tuple[float, float]:
        """Pick the first spot with room for every row, else the best one.

        Returns:
            tuple[float, float]: Top left of the chest's frame.

        """
        for spot in spots:
            if self._rows_fit(shape, spot, width) >= shape.rows:
                return spot
        return max(spots, key=lambda spot: self._rows_fit(shape, spot, width))

    def _scrolled(
        self,
        shape: InventoryLayout,
        top: float,
        left: float,
        width: float,
    ) -> InventoryLayout:
        """Show only the rows of a chest that fit, at the scroll offset.

        Returns:
            InventoryLayout: `shape`, scrolling if it does not fit.

        """
        fit = max(1, self._rows_fit(shape, (left, top), width))
        if fit >= shape.rows:
            return shape
        scroll = min(self.chest_scroll, shape.rows - fit)
        return replace(shape, rows_shown=fit, scroll=scroll)

    def _scroll_chest(self, dy: float) -> bool:
        """Scroll the open chest's rows, if the mouse is over a long one.

        Returns:
            bool: Whether the chest took the wheel.

        """
        layout = self.chest_layout
        if self.world.chest is None or layout.max_scroll <= 0:
            return False
        if not self._chest_area().contains_point(*self._pointer()):
            return False
        step = -1 if dy > 0 else 1
        self.chest_scroll = min(
            max(layout.scroll + step, 0), layout.max_scroll
        )
        self._lay_out_chest()
        return True

    def _chest_title(self) -> str:
        """Name of the open container for its frame.

        Returns:
            str: Like `Large Chest` or `Furnace`.

        """
        tile = self.world.chest_tile
        block = None if tile is None else self.world.tilemap.get(*tile)
        info = self.app.content.blocks.get(block) if block else None
        if info is None:
            return tr("Chest")
        return container_title(info.name)

    def _title_width(self) -> float:
        """Width of the open container's title, which its frame must hold.

        Returns:
            float: Pixels.

        """
        size = self.app.ui.font(self.app.ui.button.font_size)
        return self.app.text.measure(self._chest_title(), size)[0]

    def _panel_px(self, size: float) -> float:
        """Scale a panel size meant for the 100% GUI scale, like the slots.

        Returns:
            float: Whole UI pixels, so the frame stays on the slots' grid.

        """
        layout = self.inventory_layout
        return layout.snap(size * factor(layout.unit))

    @property
    def _panel_pad(self) -> float:
        """Space between a container's frame and its slots."""
        return self._panel_px(PANEL_PAD)

    @property
    def _panel_title(self) -> float:
        """Height of the title strip of a container's frame."""
        return self._panel_px(PANEL_TITLE)

    def _is_furnace(self) -> bool:
        """Check whether the open chest is a furnace.

        Returns:
            bool: True for a smelter.

        """
        tile = self.world.chest_tile
        block = None if tile is None else self.world.tilemap.get(*tile)
        info = self.app.content.blocks.get(block) if block else None
        return info is not None and bool(info.spec.smelter)

    def _chest_area(self) -> Rect:
        """Area the open chest takes, with its frame.

        Returns:
            Rect: Screen rectangle.

        """
        area = self.chest_layout.bounds(hotbar_only=False)
        pad, title = self._panel_pad, self._panel_title
        width = max(
            area.w,
            self._title_width(),
            self._furnace_width(area, self.chest_layout),
        )
        return Rect(
            area.x - pad,
            area.y - pad - title,
            width + 2 * pad,
            area.h + 2 * pad + title,
        )

    def _furnace_width(self, area: Rect, layout: InventoryLayout) -> float:
        """Width a furnace's frame needs for its labels to stay apart.

        The result's name sits under its slot, level with the fuel's, and in
        a longer language the two would meet.

        Returns:
            float: Pixels; 0 when the open container is not a furnace.

        """
        if not self._is_furnace():
            return 0.0
        app = self.app
        margin = app.ui.px(FURNACE_LABEL_MARGIN)
        size = app.ui.font(FURNACE_LABEL_SIZE)
        result = app.text.measure(tr(FURNACE_SLOTS[2]), size)[0]
        needed = self._fuel_label_end(layout) + 4 * margin + result
        return needed - area.x - self._panel_pad

    def _fuel_label_end(self, layout: InventoryLayout) -> float:
        """Find where the name of the fuel slot ends.

        Returns:
            float: Screen x.

        """
        app = self.app
        size = app.ui.font(FURNACE_LABEL_SIZE)
        return (
            layout.slot_rect(1).right
            + layout.padding
            + layout.border
            + app.text.measure(tr(FURNACE_SLOTS[1]), size)[0]
        )

    def _lay_out_crafting(self) -> None:
        """Place the grid, whatever size the server says it has."""
        layout = self.inventory_layout
        if self._crafting_hidden:
            # Put away: far off the window, where nothing can reach it.
            layout = replace(layout, origin=(-AWAY, -AWAY))
        self.crafting_layout = CraftingLayout(
            layout, self.world.inventory.crafting_side
        )

    def _occupied(self) -> list[Rect]:
        """List what the recipe book must stay clear of.

        Returns:
            list[Rect]: The inventory, crafting, armor and chest areas.

        """
        taken = [self.inventory_layout.bounds(hotbar_only=False)]
        if not self._crafting_hidden:
            taken += [
                self.crafting_layout.bounds(),
                self.armor_layout.bounds(hotbar_only=False),
            ]
            if self.trash.main is not None:
                taken.append(self.trash.main.bounds(hotbar_only=False))
        if self.world.chest is not None:
            taken.append(self._chest_area())
        return taken

    def _column_reserve(self) -> Rect:
        """Area of the right column the open panels keep clear of.

        Returns:
            Rect: The top block with the bars and effects, and the map
            when it is open.

        """
        app = self.app
        return reserved_column(
            app.screen,
            round(app.batch.ui_pixel),
            app.ui.outer_padding,
            minimap=self.minimap_open,
        )

    def _right_limit(self, top: float, reserved: Rect, gap: float) -> float:
        """Find how far right a panel starting at `top` may reach.

        Returns:
            float: The column's left edge if the panel starts beside it,
            else the window's right edge less `gap`.

        """
        if top < reserved.bottom:
            return reserved.x - scaled(GAP, self._unit)
        return self.app.screen[0] - gap

    def _keep_book_clear(self) -> None:
        """Move the recipe book when a chest, bench or armor change the screen.

        That way it never lies under another panel.
        """
        if not self._is_furnace():
            self.furnace_book.open = False
        taken = tuple(
            (r.x, r.y, r.w, r.h)
            for r in (*self._occupied(), self._column_reserve())
        )
        if taken != self._book_taken:
            self._book_taken = taken
            self._place_book()

    def _place_book(self) -> None:
        """Put the recipe book, or the creative palette, where nothing else is.

        Beside the inventory if there is room, else below it. It never
        covers the inventory, crafting, armor, chest or settings button.
        """
        taken = self._occupied()
        gap = self.app.ui.outer_padding
        height = self.app.screen[1]
        reserved = self._column_reserve()
        inventory = self.inventory_layout.bounds(hotbar_only=False)
        beside = max(rect.right for rect in taken)
        below = max(rect.bottom for rect in taken)
        for left, top in (
            (beside + gap, inventory.y),
            # Under the bars and effects: where the column cuts the first
            # place too narrow, as in a window the size of a phone's.
            (beside + gap, max(inventory.y, reserved.bottom + gap)),
            (inventory.x, below + gap),
        ):
            right: float = self._right_limit(top, reserved, gap)
            bottom: float = height - gap
            for box in self._corner_rects():
                if box.right > left and box.bottom > top:
                    if box.x > left + MIN_BOOK_WIDTH:
                        right = min(right, box.x - gap)
                    else:
                        bottom = min(bottom, box.y - gap)
            area = (left, top, right, bottom)
            for book in (self.book, self.furnace_book):
                book.place(self.inventory_layout, area, level=below)
            self.palette.place(self.inventory_layout, area)
            creative = self.world.mode.creative
            shown = self.palette if creative else self.book
            frame = self.palette.frame if creative else self.book.rect
            if shown.usable and not any(
                frame.collides(rect) for rect in self._touch_way_out()
            ):
                break
        self.trash.place_beside(
            self.inventory_layout,
            self.palette.frame
            if self.world.mode.creative and self.palette.usable
            else None,
            self._right_limit(self.palette.frame.y, reserved, gap),
            gap,
        )

    def on_enter(self) -> None:
        """Pick up settings changed while away, like the GUI size."""
        self._build_hud()
        self.layout()

    def layout(self) -> None:
        """Place the settings button and the open chest for the window size."""
        w, h = self.app.screen
        pad = self.app.ui.outer_padding
        label = tr("Settings")
        button = button_at(
            "settings",
            label,
            (w - pad, h - pad),
            self.app.ui,
            Align.BOTTOM_RIGHT,
        )
        # Wide enough for its name, which is longer in some languages.
        wide = fitted_width(self.app.text, [label], self.app.ui)
        # The touch controls have a Menu button for it, and the Items button
        # always closes the bag that may cover that one.
        self.buttons = (
            []
            if self._touch_on
            else [
                replace(
                    button,
                    rect=aligned_rect(
                        (w - pad, h - pad),
                        (wide, button.rect.h),
                        Align.BOTTOM_RIGHT,
                    ),
                )
            ]
        )
        # The slots sit on whole UI pixels, whose size follows the height.
        self._build_hud()
        self.touch.lay_out(
            self.app.screen,
            self._unit,
            [self.inventory_layout.bounds(hotbar_only=True)],
            self.app.text,
        )

    def on_exit(self) -> None:
        """Let go of the fingers and gestures when a menu comes in front.

        The menu gets the release of a button held down, so a drag over
        slots left running would be finished by the next click back here.
        """
        self.mouse.cancel()
        self._run_touch(self.touch.release_all())

    def _over_gui(self, pos: tuple[float, float]) -> bool:
        if (
            self.inventory_open
            and self.world.chest is not None
            and self._chest_area().contains_point(*pos)
        ):
            return True
        if self.inventory_layout.bounds(
            hotbar_only=not self.inventory_open
        ).contains_point(*pos):
            return True
        return self.inventory_open and (
            self.crafting_layout.bounds().contains_point(*pos)
            or self.armor_layout.bounds(hotbar_only=False).contains_point(*pos)
            or self.book.contains(pos)
            or self.furnace_book.contains(pos)
            or self._palette_at(pos)
            or self.trash.at(pos)
            or hit_button(self.buttons, pos) is not None
        )

    def _toggle_inventory(self, *, sound: bool = True) -> None:
        # An open chest has its own lid sound, and the world map its own.
        if sound and self.world.chest is None:
            self.app.audio.play("ui_click", self.app.settings)
        self.inventory_open = not self.inventory_open
        if not self.inventory_open:
            self.palette.focused = False
            self.mouse.cancel()
            self.session.close_chest()
            self.session.inventory(InventoryAction.CLOSE)

    def _on_action(self, action: Action) -> None:  # ruff: ignore[complex-structure, too-many-branches]
        inventory = self.session.inventory
        match action:
            case Action.INVENTORY:
                self._toggle_inventory()
            case Action.JUMP:
                self._jump_requested = True
            case Action.DEBUG:
                self.debug = not self.debug
            case Action.SETTINGS:  # the Menu button of touch screens
                self._open_settings()
            case Action.MINIMAP | Action.WORLD_MAP:
                self._toggle_map(action)
            case Action.ZOOM_IN | Action.ZOOM_OUT:
                self._zoom_by(1 if action is Action.ZOOM_IN else -1)
            case Action.CHAT:
                self.chat.start()
                self._skip_char = self.app.window.text_input_active
            case Action.SORT:
                self._sort_at(self._pointer())
            case Action.DROP_ITEM:
                self._drop_item(whole=self._ctrl_held())
            case Action.HOTBAR_NEXT if not self.inventory_open:
                self._hotbar_asked = self.ticks
                inventory(InventoryAction.SCROLL, 1)
            case Action.HOTBAR_PREVIOUS if not self.inventory_open:
                self._hotbar_asked = self.ticks
                inventory(InventoryAction.SCROLL, -1)
            case _ if action.hotbar_slot is not None:
                self._pick_hotbar(action.hotbar_slot)
            case _:
                pass

    def _pick_hotbar(self, target: int) -> None:
        """Answer a number key: swap with the slot under the mouse, or select.

        With the inventory open, the slot under the mouse trades places
        with hotbar slot `target`. Without one to swap, the key selects
        the hotbar slot, as with the inventory shut.
        """
        slot = (
            self.inventory_layout.slot_at(self._pointer(), hotbar_only=False)
            if self.inventory_open
            else None
        )
        if slot is None or not self.mouse.swap_hotbar(
            slot, target, self.world.inventory
        ):
            self._hotbar_asked = self.ticks
            self.session.inventory(InventoryAction.SELECT, target)

    def _toggle_map(self, action: Action) -> None:
        """Show or hide the corner map, or open the world map.

        The world map makes the inventory give way.
        """
        if action is Action.MINIMAP:
            self.minimap_open = not self.minimap_open
            self._minimap_used = True
            return
        self._map_used = True
        if self.inventory_open:
            self._toggle_inventory(sound=False)
        self.world_map.show()

    def _on_map_event(self, event: Event) -> None:
        """Give input to the open world map, apart from the chat keys."""
        if not self.world_map.box.open:
            binds = self.app.keybinds[Context.GAME]
            if isinstance(event, CharEvent) and event.char == "/":
                self.chat.start("/")
                return
            if binds.pressed(event) is Action.CHAT:
                self.chat.start()
                self._skip_char = self.app.window.text_input_active
                return
        self.world_map.on_event(event)

    def _sort_click(self, event: MouseButtonEvent) -> bool:
        """Sort with a click bound to `Action.SORT`, middle click by default.

        Returns:
            bool: Whether the click sorted something.

        """
        binds = self.app.keybinds[Context.GAME]
        return binds.pressed(event) is Action.SORT and self._sort_at(event.pos)

    def _sort_at(self, pos: tuple[float, float]) -> bool:
        """Sort what the mouse is over: the open chest or the backpack.

        The chest is sorted whole, the inventory without its hotbar. A
        furnace is not storage and is left alone.

        Returns:
            bool: Whether there was something there to sort.

        """
        if not self.inventory_open:
            return False
        if self.world.chest is not None and self._chest_area().contains_point(
            *pos
        ):
            if not self._is_furnace():
                self.session.sort_chest()
            return True
        if self.inventory_layout.bounds(hotbar_only=False).contains_point(
            *pos
        ):
            self.session.inventory(InventoryAction.SORT)
            return True
        return False

    def _arrow_rect(self) -> Rect:
        """Find the crafting arrow, which opens the recipe book.

        Returns:
            Rect: Where it is on screen, a little generously.

        """
        arrow = self.app.assets.arrow
        return self.crafting_layout.arrow_rect(
            (arrow.width, arrow.height), self.app.batch.ui_pixel
        ).inflated(4)

    def _click_arrow(self, event: MouseButtonEvent) -> bool:
        """Open or close the recipe book with the crafting arrow.

        Returns:
            bool: Whether the click was on the arrow.

        """
        if not self._arrow_rect().contains_point(*event.pos):
            return False
        self.mouse.cancel()
        if (
            event.button == keys.MOUSE_BUTTON_LEFT
            and not self.world.mode.creative
        ):
            self.book.open = not self.book.open
            self.furnace_book.open = False
            self.app.audio.play("ui_click", self.app.settings)
        return True

    def _furnace_arrow_rect(self) -> Rect | None:
        """Find the furnace's arrow, which opens its smelting recipes.

        Returns:
            Rect | None: Where it is, a little generously; `None` when no
            furnace is open.

        """
        if not self._is_furnace():
            return None
        layout = self.chest_layout
        cell = max(1, round(self.app.batch.ui_pixel))
        rects = [layout.slot_rect(index) for index in range(3)]
        return arrow_rect((rects[0], rects[1], rects[2]), cell).inflated(4)

    def _click_furnace_arrow(self, event: MouseButtonEvent) -> bool:
        """Open or close the smelting recipes with the furnace's arrow.

        Returns:
            bool: Whether the click was on the arrow.

        """
        area = self._furnace_arrow_rect()
        if area is None or not area.contains_point(*event.pos):
            return False
        self.mouse.cancel()
        if event.button == keys.MOUSE_BUTTON_LEFT:
            self.furnace_book.open = not self.furnace_book.open
            self.book.open = False
            self.app.audio.play("ui_click", self.app.settings)
        return True

    def _on_gui_click(self, event: MouseButtonEvent) -> bool:
        """Handle a click on the inventory GUI.

        Returns:
            bool: Whether the click hit the GUI.

        """
        if (
            self._link_item(event)
            or self._sort_click(event)
            or self._click_trash(event)
        ):
            return True
        if not self.inventory_open:
            slot = self.inventory_layout.slot_at(event.pos, hotbar_only=True)
            if slot is None:
                return False
            if event.button == keys.MOUSE_BUTTON_LEFT:
                self._hotbar_asked = self.ticks
                self.session.inventory(InventoryAction.SELECT, slot)
            return True
        self.palette.focused = False
        if (
            self._click_chest(event)
            or self._click_palette(event)
            or self._click_armor(event)
            or self._click_arrow(event)
            or self._click_furnace_arrow(event)
        ):
            return True
        slot = self._slot_under(event.pos)
        if slot is not None:
            self.mouse.press(event, slot, self.world.inventory)
        elif self.crafting_layout.on_result(event.pos):
            self._click_result(event)
        else:
            return self._click_button_or_book(
                event.pos, shift=bool(event.mods & keys.MOD_SHIFT)
            )
        return True

    def _click_result(self, event: MouseButtonEvent) -> None:
        """Take the result of the crafting grid; shift takes as many as fit.

        A click the server must refuse says why and plays no craft sound.
        """
        if event.button not in BUTTONS:
            return
        shift = bool(event.mods & keys.MOD_SHIFT)
        reason = craft_refusal(
            self.world.inventory, self.app.content, everything=shift
        )
        if reason is not None:
            self.show_notice(reason, UNUSED_NOTICE_TICKS)
            self.app.audio.play("deny", self.app.settings)
        elif crafted(self.world.inventory, self.app.content):
            self._play_craft()
        self.session.inventory(
            InventoryAction.CRAFT_ALL if shift else InventoryAction.CRAFT
        )

    def _palette_at(self, pos: tuple[float, float]) -> bool:
        """Whether the creative palette is open and drawn at a position.

        Returns:
            bool: True if so.

        """
        return self._palette_shown and self.palette.contains(pos)

    @property
    def _palette_shown(self) -> bool:
        """Whether the creative palette is in front.

        It gives way to the smelting recipes.
        """
        return (
            self.inventory_open
            and self.world.mode.creative
            and not self.furnace_book.open
        )

    def _click_palette(self, event: MouseButtonEvent) -> bool:
        """Take a full stack of an item of the palette, or type a search.

        Returns:
            bool: Whether the click was on the palette.

        """
        if not self._palette_at(event.pos):
            return False
        self.mouse.cancel()
        palette = self.palette
        if event.button != keys.MOUSE_BUTTON_LEFT:
            return True
        if palette.on_search(event.pos):
            palette.focused = True
            return True
        item = palette.item_at(event.pos)
        if item is None:
            return True
        if event.mods & keys.MOD_SHIFT:
            self.mouse.begin_sweep(
                Spot(SpotKind.PALETTE, item.name), event.pos
            )
        else:
            self.session.inventory(InventoryAction.TAKE_ITEM, item=item.name)
        return True

    def _on_search_event(self, event: Event) -> bool:
        """Type into the palette's search field while it has the keys.

        Returns:
            bool: Whether the event was used.

        """
        palette = self.palette
        match event:
            case CharEvent(char=char):
                palette.search.type(char)
            case KeyEvent(
                key=keys.KEY_ESCAPE | keys.KEY_ENTER | keys.KEY_KP_ENTER
            ) if event.pressed:
                palette.focused = False
            case KeyEvent() if event.action in {keys.PRESS, keys.REPEAT}:
                palette.search.handle_window_key(
                    event.key, event.mods, self.app.window
                )
            case KeyEvent():
                pass
            case _:
                return False
        palette.refresh()
        return True

    def _link_item(self, event: MouseButtonEvent) -> bool:
        """Alt+click an item of the open inventory to link it in chat.

        Opens the chat if it is closed. Does nothing unless the inventory
        is open.

        Returns:
            bool: Whether an item was linked.

        """
        if (
            not self.inventory_open
            or event.button != keys.MOUSE_BUTTON_LEFT
            or not event.mods & keys.MOD_ALT
        ):
            return False
        stack = self._stack_at(event.pos)
        if stack is None:
            return False
        self.mouse.cancel()
        self.chat.insert_item(stack.item.name)
        return True

    def _click_button_or_book(
        self, pos: tuple[float, float], *, shift: bool = False
    ) -> bool:
        """Press the settings button, or use the recipe book.

        A recipe is laid out in the crafting grid, with as many sets as
        possible if `shift` is held.

        Returns:
            bool: Whether the click hit a button or the recipe book.

        """
        match hit_button(self.buttons, pos):
            case "settings":
                self.mouse.cancel()
                self._open_settings()
            case _:
                if self.book.on_title(pos):
                    self.book.cycle_filter()
                    self.app.audio.play("ui_click", self.app.settings)
                    return True
                smelt = self.furnace_book.entry_at(pos)
                if smelt is not None:
                    ore = self.furnace_book.entries[smelt].needs[0].choices[0]
                    reason = fill_refusal(
                        self.furnace_book.entries[smelt],
                        self.world.inventory,
                        station=False,
                    )
                    if reason is not None:
                        self.show_notice(reason, UNUSED_NOTICE_TICKS)
                        self.app.audio.play("deny", self.app.settings)
                    self.session.fill_furnace(ore.name, maximum=shift)
                    return True
                index = self.book.entry_at(pos)
                if index is not None:
                    reason = fill_refusal(
                        self.book.entries[index], self.world.inventory
                    )
                    if reason is not None:
                        self.show_notice(reason, UNUSED_NOTICE_TICKS)
                        self.app.audio.play("deny", self.app.settings)
                    self.session.inventory(
                        InventoryAction.FILL_RECIPE_ALL
                        if shift
                        else InventoryAction.FILL_RECIPE,
                        index,
                    )
                return self.book.contains(pos) or self.furnace_book.contains(
                    pos
                )
        return True

    def _drop_item(self, *, whole: bool) -> None:
        """Throw one item, or the whole stack with `whole`.

        With the inventory shut it comes from the selected hotbar slot.
        With it open and a stack on the cursor, from the cursor. Otherwise
        from the slot under the mouse, of the inventory or of the open
        chest or furnace; over an empty slot, or none, nothing is thrown.
        """
        if not self.inventory_open:
            self.session.inventory(InventoryAction.DROP, 0 if whole else 1)
            return
        if self.world.inventory.cursor is not None:
            self.session.inventory(
                InventoryAction.DROP_CURSOR_ALL
                if whole
                else InventoryAction.DROP_CURSOR
            )
            return
        pos = self._pointer()
        slot = self.inventory_layout.slot_at(pos, hotbar_only=False)
        if slot is not None:
            if self.world.inventory[slot] is not None:
                self.session.inventory(
                    InventoryAction.DROP_SLOT_ALL
                    if whole
                    else InventoryAction.DROP_SLOT,
                    slot,
                )
            return
        slot = self._chest_slot_at(pos)
        chest = self.world.chest
        if (
            slot is not None
            and chest is not None
            and slot < len(chest)
            and chest[slot] is not None
        ):
            self.session.inventory(
                InventoryAction.DROP_CHEST_ALL
                if whole
                else InventoryAction.DROP_CHEST,
                slot,
            )

    def _click_outside(self, event: MouseButtonEvent) -> bool:
        """Throw the stack on the cursor with a click beside the panels.

        The left button throws the stack, the right one a single item.

        Returns:
            bool: Whether the click threw something.

        """
        if (
            not self.inventory_open
            or self.world.inventory.cursor is None
            or event.button not in BUTTONS
            or self._over_gui(event.pos)
        ):
            return False
        self.mouse.cancel()
        # The button is still down: it must not also use the held item.
        self._thrown_click = True
        self.session.inventory(
            InventoryAction.DROP_CURSOR_ALL
            if event.button == keys.MOUSE_BUTTON_LEFT
            else InventoryAction.DROP_CURSOR
        )
        return True

    def _chest_slot_at(self, pos: tuple[float, float]) -> int | None:
        if self.world.chest is None:
            return None
        return self.chest_layout.slot_at(pos, hotbar_only=False)

    def _click_trash(self, event: MouseButtonEvent) -> bool:
        """Destroy the stack on the cursor with a click on a trash slot.

        Returns:
            bool: Whether the click hit a trash slot.

        """
        if not self.inventory_open or not self.trash.at(event.pos):
            return False
        self.mouse.cancel()
        if event.button in BUTTONS and self.world.inventory.cursor is not None:
            self.session.inventory(InventoryAction.TRASH)
            self.app.audio.play("crumple", self.app.settings)
        return True

    def _click_armor(self, event: MouseButtonEvent) -> bool:
        """Wear or take off armor with a click on an armor slot.

        Returns:
            bool: Whether the click hit an armor slot.

        """
        slot = self.armor_layout.slot_at(event.pos, hotbar_only=False)
        if slot is None or event.button not in BUTTONS:
            return slot is not None
        self.mouse.cancel()
        if (
            event.mods & keys.MOD_SHIFT
            and event.button == keys.MOUSE_BUTTON_LEFT
        ):
            self.mouse.begin_sweep(Spot(SpotKind.ARMOR, slot), event.pos)
        else:
            cursor = self.world.inventory.cursor
            if (
                cursor is not None
                and cursor.item.spec.armor != ARMOR_PARTS[slot]
            ):
                self.show_notice(
                    tr("That cannot be worn here"), UNUSED_NOTICE_TICKS
                )
                self.app.audio.play("deny", self.app.settings)
            self.session.inventory(InventoryAction.ARMOR_CLICK, slot)
        return True

    def _click_chest(self, event: MouseButtonEvent) -> bool:
        """Click a slot of the open chest.

        Returns:
            bool: Whether the click hit one.

        """
        slot = self._chest_slot_at(event.pos)
        if slot is None or event.button not in BUTTONS:
            return slot is not None
        self.mouse.cancel()
        right = event.button == keys.MOUSE_BUTTON_RIGHT
        if event.mods & keys.MOD_SHIFT and not right:
            self.mouse.begin_sweep(Spot(SpotKind.CHEST, slot), event.pos)
        else:
            inventory, chest = self.world.inventory, self.world.chest
            if self._chest_voids() and inventory.cursor is not None:
                self.app.audio.play("crumple", self.app.settings)
            self._explain_furnace_click(slot)
            self.session.click_chest(slot, right=right)
            if (
                not right
                and inventory.cursor is None
                and chest is not None
                and slot < len(chest)
                and chest[slot] is not None
            ):
                self.mouse.lift_chest(slot)
        return True

    def _explain_furnace_click(self, slot: int) -> None:
        """Say why a stack in hand does nothing on a furnace slot."""
        chest = self.world.chest
        if chest is None or not self._is_furnace() or slot >= len(chest):
            return
        reason = furnace_click_refusal(
            self.world.inventory.cursor, slot, chest[slot]
        )
        if reason is not None:
            self.show_notice(reason, UNUSED_NOTICE_TICKS)
            self.app.audio.play("deny", self.app.settings)

    def _chest_voids(self) -> bool:
        """Whether the open chest is a trash can.

        A can destroys what it is given.

        Returns:
            bool: True for a can.

        """
        tile = self.world.chest_tile
        if tile is None:
            return False
        block = self.app.content.blocks.get(self.world.tilemap.get(*tile))
        return block is not None and block.spec.voids

    def _play_craft(self) -> None:
        """Make the sound of crafting, which depends on the station."""
        recipe = find_recipe(self.world.inventory, self.app.content)
        station = None if recipe is None else recipe.station
        self.app.audio.play(craft_sound(station), self.app.settings)

    def _spot_at(self, pos: tuple[float, float]) -> Spot | None:
        """Find the slot or palette item of the open inventory at `pos`.

        Returns:
            Spot | None: What a shift click there would move, if anything.

        """
        chest = self._chest_slot_at(pos)
        if chest is not None:
            return Spot(SpotKind.CHEST, chest)
        if self._palette_at(pos):
            item = self.palette.item_at(pos)
            return None if item is None else Spot(SpotKind.PALETTE, item.name)
        armor = self.armor_layout.slot_at(pos, hotbar_only=False)
        if armor is not None:
            return Spot(SpotKind.ARMOR, armor)
        slot = self._slot_under(pos)
        return None if slot is None else Spot(SpotKind.BAG, slot)

    def _sweep_to(self, pos: tuple[float, float]) -> None:
        """Carry on a shift sweep to a new mouse position."""
        if self.mouse.sweep.active:
            shift = bool(self.app.window.held_mods() & keys.MOD_SHIFT)
            self.mouse.sweep_over(pos, self._spot_at, shift=shift)

    def _explain_refusal(self, spot: Spot) -> None:
        """Say why a shift click moves nothing, if that is so.

        Only the first slot of a sweep is tried: the moves already asked for
        are not in the client's inventory yet, so for later slots it could
        refuse what the server will move. A sweep gives one notice.
        """
        sweep = self.mouse.sweep
        if sweep.explained:
            return
        inventory, chest = self.world.inventory, self.world.chest
        furnace = chest is not None and self._is_furnace()
        stack = (
            inventory[spot.key]
            if spot.kind is SpotKind.BAG
            and isinstance(spot.key, int)
            and 0 <= spot.key < len(inventory)
            else None
        )
        moves, reason = quick_move_outcome(
            inventory,
            spot,
            chest,
            span=self._furnace_span(stack),
            furnace=furnace,
        )
        if reason is not None:
            self.show_notice(reason, UNUSED_NOTICE_TICKS)
            self.app.audio.play("deny", self.app.settings)
            sweep.explained = True
        elif moves:
            sweep.explained = True

    def _furnace_span(self, stack: ItemStack | None) -> tuple[int, int] | None:
        """Choose the furnace slots a stack may be shift clicked into.

        Returns:
            tuple[int, int] | None: Half-open slot range, `None` if the
            furnace takes no such thing, or none is open.

        """
        if stack is None or self.world.chest is None or not self._is_furnace():
            return None
        if stack.item.name in self.app.content.smelting:
            return (INPUT, INPUT + 1)
        return (FUEL, FUEL + 1) if stack.item.spec.fuel > 0 else None

    def _quick_move(self, spot: Spot) -> None:
        """Shift click a slot: ask the server to move what is in it.

        One action per slot; the server checks it like any other click.
        """
        key = spot.key
        self._explain_refusal(spot)
        match spot.kind:
            case SpotKind.BAG if isinstance(key, int):
                size = len(self.world.inventory)
                if key >= size:
                    self.session.inventory(
                        InventoryAction.STOW_CRAFTING, key - size
                    )
                else:
                    self.session.inventory(InventoryAction.QUICK_MOVE, key)
            case SpotKind.CHEST if isinstance(key, int):
                self.session.click_chest(key, quick=True)
            case SpotKind.ARMOR if isinstance(key, int):
                self.session.inventory(InventoryAction.ARMOR_QUICK, key)
            case SpotKind.PALETTE if isinstance(key, str):
                self.session.inventory(
                    InventoryAction.TAKE_ITEM_QUICK, item=key
                )
            case _:
                pass

    def _try_open_chest(self, event: MouseButtonEvent) -> bool:
        """Use the chest, door, bed or sign under the mouse, if in reach.

        With Ctrl held it is the nearest such block, or crafting station,
        around the mouse that the player can touch (`interactive_pick`).

        Returns:
            bool: Whether something was used.

        """
        if event.button != keys.MOUSE_BUTTON_RIGHT:
            return False
        return self._open_at(event.pos, smart=self._ctrl_held())

    def _open_at(self, pos: tuple[float, float], *, smart: bool) -> bool:
        """Use the chest, door, bed or sign at a window position, in reach.

        With `smart` it is the nearest such block, or crafting station,
        around it that the player can touch (`interactive_pick`).

        Returns:
            bool: Whether something was used.

        """
        player = self.player
        if player is None or self._over_gui(pos):
            return False
        wx, wy = self.camera.screen_to_world(pos, self.app.screen)
        if smart:
            aim = Aim(self.world.tilemap, player, (wx, wy), self.tile_size)
            tile = interactive_pick(aim)
        else:
            size = self.tile_size
            tile = (math.floor(wx / size), math.floor(wy / size))
        if tile is None or not player.can_reach(tile, self.world.tilemap):
            return False
        return self._use_block(tile, smart=smart)

    def _use_block(self, tile: tuple[int, int], *, smart: bool) -> bool:
        """Open or use the block at a tile, as a right click does.

        Returns:
            bool: Whether it was something to use.

        """
        block = self.world.tilemap.blocks.get(self.world.tilemap.get(*tile))
        spec = None if block is None else block.spec
        if spec is None:
            return False
        if spec.sign:
            self.sign_box.start(tile, self.world.signs.get(tile, ""))
        elif (
            spec.container is not None
            or spec.bed
            or spec.rally
            or spec.door is not None
        ):
            if door_blocked(self.world, tile):
                self.show_notice(tr("Something is in the way"))
            self.session.open_chest(*tile)
            # A door or bed leaves the panel as it is: shutting it here
            # would skip the close that returns the cursor stack and
            # shuts the open chest.
            if spec.container is not None:
                self.inventory_open = True
        elif smart and spec.station is not None:
            self.inventory_open = True  # the stations in reach are crafted at
        else:
            return False
        return True

    def _slot_under(self, pos: tuple[float, float]) -> int | None:
        """Find the slot of the open inventory at `pos`.

        Returns:
            int | None: Its number as in `Inventory.locate`, if any.

        """
        slot = self.inventory_layout.slot_at(pos, hotbar_only=False)
        if slot is not None:
            return slot
        slot = self.crafting_layout.slot_at(pos)
        return None if slot is None else len(self.world.inventory) + slot

    def _open_settings(self, told: str = "") -> None:
        self.app.switch(
            SettingsScene(self.app, back=self, in_game=True, told=told)
        )

    def _zoom_by(self, steps: int) -> None:
        """Zoom the world view in or out along `ZOOM_LEVELS`."""
        camera = self.camera
        nearest = min(
            range(len(ZOOM_LEVELS)),
            key=lambda i: abs(ZOOM_LEVELS[i] - camera.zoom_goal),
        )
        level = ZOOM_LEVELS[max(0, min(len(ZOOM_LEVELS) - 1, nearest + steps))]
        if self.app.settings.screen_shake is ShakeLevel.OFF:
            # Those who turned the motion down get the step at once.
            camera.zoom = level
        else:
            camera.zoom_to(level)

    def _complete_chat(self, text: str) -> list[str]:
        """Words that could finish a chat command.

        Returns:
            list[str]: Candidates for the last word of `text`.

        """
        players = [p.name for p in self.world.players.values() if p.name]
        return completions(
            text,
            players,
            [item.name for item in self.app.content.items],
            cheats=self.world.cheats,
            made=craftable(self.app.content),
            me=self.player_name,
        )

    def _on_sign_event(self, event: Event) -> None:
        """Type into the box of the sign being written on."""
        window = self.app.window
        done = self.sign_box.handle(
            self.sign_box.keyed(event),
            lambda: window.clipboard,
            lambda value: setattr(window, "clipboard", value),
        )
        if done is not None:
            (x, y), text = done
            self.session.write_sign(x, y, text)

    def _on_chat_event(self, event: Event) -> None:
        """Type into the open chat box."""
        if isinstance(event, CharEvent) and self._skip_char:
            self._skip_char = False
            return
        event = self.chat.keyed(event)
        if (
            isinstance(event, MouseButtonEvent)
            and event.pressed
            and event.button == keys.MOUSE_BUTTON_LEFT
            and self.inventory_open
        ):
            stack = self._stack_at(event.pos)
            if stack is not None:
                self.chat.insert_item(stack.item.name)
            return
        window = self.app.window
        text = self.chat.handle(
            event,
            lambda: window.clipboard,
            lambda value: setattr(window, "clipboard", value),
        )
        if text:
            self.session.say(text)

    def _on_sleep_event(self, event: Event) -> bool:
        """Leave the bed on the button or Escape with the chat closed.

        Returns:
            bool: Whether the event was used.

        """
        match event:
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT, pos=pos) if (
                event.pressed and self._leave_bed_button().contains(pos)
            ):
                pass
            case KeyEvent(key=keys.KEY_ESCAPE) if (
                event.pressed and not self.chat.open
            ):
                pass
            case _:
                return False
        self.session.leave_bed()
        return True

    def _scroll_books(self, dy: float) -> bool:
        """Scroll the recipe list under the mouse.

        Returns:
            bool: Whether the mouse was over a list.

        """
        mouse = self._pointer()
        if self._palette_at(mouse):
            self.palette.scroll_by(-1 if dy > 0 else 1)
            return True
        for book in (self.book, self.furnace_book):
            if book.contains(mouse):
                book.scroll_by(-1 if dy > 0 else 1)
                return True
        return False

    def _on_overlay_event(self, event: Event) -> bool:
        """Give input to the bed, sign box or chat while one is in front.

        Returns:
            bool: Whether one of them took the event.

        """
        if self.sleeping and self._on_sleep_event(event):
            return True
        if self.sign_box.open:
            self._on_sign_event(event)
            return True
        if self.chat.open:
            self._on_chat_event(event)
            return True
        if self.world_map.open:
            self._on_map_event(event)
            return True
        return self.palette.focused and self._on_search_event(event)

    @property
    def text_field(self) -> Rect | None:
        """The box being typed in, as drawn: sign, chat, waypoint, search."""
        if self.sign_box.open:
            return self.sign_box.field_rect
        if self.chat.open:
            return self.chat.field_rect
        if self.world_map.open and self.world_map.box.open:
            return self.world_map.box.field_rect
        if self.palette.focused:
            return self.palette.search.rect
        return None

    def on_event(self, event: Event) -> None:  # ruff: ignore[complex-structure]
        """Handle input."""
        if (
            self._on_focus(event)
            or self._on_touch_event(event)
            or self._on_overlay_event(event)
        ):
            return
        match event:
            case CharEvent(char="/"):
                self.chat.start("/")
                return
            case KeyEvent(key=keys.KEY_ESCAPE) if event.pressed:
                if self.inventory_open:
                    self._toggle_inventory()
                else:
                    self._open_settings()
                return
            case MouseButtonEvent() if event.pressed and self._on_gui_click(
                event
            ):
                return
            case MouseButtonEvent() if event.pressed and (
                self._try_open_chest(event) or self._click_outside(event)
            ):
                return
            case MouseButtonEvent() if not event.pressed:
                self.mouse.release(event.button, self.world.inventory)
            case ScrollEvent(dy=dy) if self.inventory_open and (
                self._scroll_books(dy)
                or self._scroll_chest(dy)
                or self._scroll_bag(dy)
            ):
                pass
            case MouseMoveEvent() if self.inventory_open:
                self.mouse.move(self._slot_under(event.pos))
                self._sweep_to(event.pos)
            case _:
                pass
        action = self.app.keybinds[Context.GAME].pressed(event)
        if action is not None:
            self._on_action(action)

    def _on_focus(self, event: Event) -> bool:
        """Open the pause menu when the window loses the focus.

        As with Escape, that stops a single player game; other players keep
        playing. Whatever panel is open stays open behind the menu, and
        getting the focus back leaves the menu open until Resume.

        Returns:
            bool: Whether the event was about the focus.

        """
        if not isinstance(event, FocusEvent):
            return False
        if not event.focused and self.app.settings.pause_unfocused:
            self._open_settings(told=tr(FOCUS_LOST_NOTE))
        return True

    def _ctrl_held(self) -> bool:
        return bool(self.app.window.held_mods() & keys.MOD_CONTROL)

    def _draw_underwater(self) -> None:
        """Tint the screen blue while the player's head is under water."""
        player = self.player
        if player is None:
            return
        size = self.tile_size
        body = player.body
        head = (
            math.floor((body.x + body.w / 2) / size),
            math.floor((body.y + HEAD_OFFSET) / size),
        )
        tiles = self.world.tilemap
        if not tiles.any_liquid(head[0], head[1], head[0] + 1, head[1] + 1):
            return
        screen = self.app.screen
        lava = tiles.blocks.id_of("lava")
        burning = tiles.get(*head) == lava
        self.app.batch.shape(
            (0, 0, screen[0], screen[1]),
            rgba((220, 70, 10) if burning else (20, 70, 160), UNDERWATER_TINT),
            pixel=0,
        )

    def _tile_under_mouse(self) -> tuple[tuple[int, int], bool] | None:
        """Find the tile under the mouse, and whether it can be used from here.

        Returns:
            tuple[tuple[int, int], bool] | None: The tile and whether it is
            within reach and in sight, `None` when the mouse is over the
            interface or there is no player.

        """
        app = self.app
        player = self.player
        mouse = self._pointer()
        if player is None or self._over_gui(mouse):
            return None
        x, y = self.camera.screen_to_world(mouse, app.screen)
        size = self.tile_size
        tile = (math.floor(x / size), math.floor(y / size))
        return tile, player.can_reach(tile, self.world.tilemap)

    @property
    def block_preview_shown(self) -> bool:
        """Whether the tiles the mouse and smart cursor aim at are outlined.

        The "Block preview" setting turns the outlines off. They are never
        drawn while a panel that takes the mouse is open: the inventory
        (with a chest, furnace, crafting or the item palette), the chat,
        a sign's text box or the world map.
        """
        return self.app.settings.block_preview and not (
            self.inventory_open
            or self.palette.focused
            or self.chat.open
            or self.sign_box.open
            or self.world_map.open
        )

    def _draw_smart_cursor(self) -> None:
        """Outline the block the smart cursor aims at, and the one it uses.

        A block turned down at a tile outlines it in red for a moment, also
        with the outlines turned off.
        """
        refused = self.feedback.refused
        if refused is not None:
            self._outline(
                refused[0], rgba(REFUSED_COLOR, self.feedback.glow())
            )
        if not self.block_preview_shown:
            return
        tile = self.smart_tile
        alpha = 0.9
        color: tuple[int, int, int] = (255, 255, 255)
        if tile is None:
            under = self._tile_under_mouse()
            alpha = 0.3
            if under is not None:
                tile = under[0]
                if not under[1]:
                    # Too far or out of sight: a cool grey, not the red of a
                    # refusal, says the hand cannot get there.
                    color, alpha = OUT_OF_REACH_COLOR, OUT_OF_REACH_ALPHA
        if tile is not None:
            self._outline(tile, rgba(color, alpha), halo=True)
        if self.interact_tile is not None:
            self._outline(
                self.interact_tile, rgba(INTERACT_OUTLINE, 0.9), halo=True
            )

    def _outline(
        self, tile: tuple[int, int], color: RGBA, *, halo: bool = False
    ) -> None:
        """Draw a border around a tile of the world.

        With `halo` a dark line runs just outside it, so the border shows on
        pale blocks and a bright sky too, not only on dark ones.
        """
        app = self.app
        size, zoom = self.tile_size, self.camera.zoom
        # The world is drawn from the snapped, shaken offset: use the same,
        # or the border sits a pixel off its tile.
        left, top = self.camera.offset(app.screen)
        rect = (
            (tile[0] * size - left) * zoom,
            (tile[1] * size - top) * zoom,
            size * zoom,
            size * zoom,
        )
        if halo:
            x, y, w, h = rect
            grow = HALO_WIDTH
            app.batch.shape(
                (x - grow, y - grow, w + 2 * grow, h + 2 * grow),
                rgba((0, 0, 0), HALO_ALPHA),
                border=grow,
                pixel=0,
            )
        app.batch.shape(rect, color, border=2, pixel=0)

    @property
    def _touch_on(self) -> bool:
        """Whether the touch controls are on, as on phones."""
        return self.app.touch.enabled

    def _held(self, action: Action) -> bool:
        """Tell whether an action is held by a key, a button or a touch.

        Returns:
            bool: True while held.

        """
        app = self.app
        binds = app.keybinds[Context.GAME]
        if binds.is_held(action, app.touch.state(app.window)):
            return True
        return self._touch_on and self.touch.held(action)

    def _pointer(self) -> tuple[float, float]:
        """Find where the player points: a finger, else the mouse.

        Returns:
            tuple[float, float]: Window coordinates.

        """
        if self._touch_on:
            aim = self.touch.aim or self.touch.pointer
            if aim is not None:
                return aim
        return self.app.window.mouse_pos

    def _show_touch(self) -> None:
        """Tell the touch controls what may be touched now.

        Menus in front of the world, and boxes typed in while the
        on-screen keyboard is up (`text_field`), take every finger as the
        mouse; the open inventory hides the controls it would cover.
        """
        overlay = (
            self.chat.open
            or self.sign_box.open
            or self.world_map.open
            or self.palette.focused
            or self.sleeping
        )
        self.touch.show(controls=not overlay, blocked=self.panels())

    def _on_touch_event(self, event: Event) -> bool:
        """Follow fingers with the touch controls, while they are on.

        The mouse events the system makes up from touches are dropped: the
        controls make their own, for fingers on the GUI.

        Returns:
            bool: Whether the event was about a touch.

        """
        if not self._touch_on:
            return False
        match event:
            case TouchEvent():
                self._show_touch()
                self._run_touch(self.touch.handle(event, self._over_gui))
                return True
            case MouseButtonEvent(touch=True) | MouseMoveEvent(touch=True):
                return True
            case _:
                return False

    def _scrolls_at(self, pos: tuple[float, float]) -> bool:
        """Whether a finger at `pos` scrolls a list by dragging.

        A hand with a stack on it is not scrolling: it drags the stack.

        Returns:
            bool: True over the lines of the open chat, a recipe list, the
            palette, a long chest or a bag that scrolls, while the
            inventory is open.

        """
        log = self.chat.log_rect
        if self.chat.open and log is not None and log.contains_point(*pos):
            return True
        if not self.inventory_open or self.world.inventory.cursor is not None:
            return False
        if self._palette_at(pos):
            grid = self.palette.grid
            return grid is not None and grid.max_scroll > 0
        for book in (self.book, self.furnace_book):
            if book.contains(pos):
                return book.max_scroll > 0
        bag = self.inventory_layout
        if bag.max_scroll > 0 and bag.bounds(hotbar_only=False).contains_point(
            *pos
        ):
            return True
        return (
            self.world.chest is not None
            and self.chest_layout.max_scroll > 0
            and self._chest_area().contains_point(*pos)
        )

    def _run_touch(self, outputs: list[TouchOutput]) -> None:
        """Do what the touches asked: start actions, tap, act as the mouse."""
        for output in outputs:
            match output:
                case Action():
                    self._on_action(output)
                case Tap(pos=pos):
                    self._on_tap(pos)
                case Hold(pos=pos):
                    self._on_hold(pos)
                case _:
                    self.on_event(output)

    def _on_hold(self, pos: tuple[float, float]) -> None:
        """Do the right click of a finger that rested on a stack.

        In the bag, the grid or a chest it lifts half of the stack the
        finger came down on, or puts one down from a stack in hand.
        """
        if not self.inventory_open:
            return
        chest = self._chest_slot_at(pos)
        if chest is not None:
            if self.mouse.hold_chest(chest):
                self.session.click_chest(chest)
                self.session.click_chest(chest, right=True)
        elif not self._palette_at(pos):
            slot = self._slot_under(pos)
            if slot is not None:
                self.mouse.hold(slot, self.world.inventory)

    def _on_tap(self, pos: tuple[float, float]) -> None:
        """Use what a quick tap on the world touched.

        Chests, doors, beds and signs open as with a right click. Otherwise
        the next tick places the held block or uses it there, or swings a
        held weapon.
        """
        if self._open_at(pos, smart=False):
            return
        held = self.world.inventory.held
        weapon = held is not None and held.item.is_weapon
        self._tap = (pos, Action.USE_ITEM if weapon else Action.PLACE_BLOCK)

    def _smart_aim(
        self, target: tuple[int, int] | None, mouse: tuple[float, float]
    ) -> None:
        """Work out what the smart cursor aims at and would use this tick.

        Sets `smart_tile` and `interact_tile`: both stay `None` unless Ctrl
        is held over the world.
        """
        self.smart_tile = self.interact_tile = None
        player = self.player
        if target is None or player is None or not self._ctrl_held():
            self.smart.reset()
            return
        self._aimed = True
        using = self._held(Action.USE_ITEM)
        placing = self._held(Action.PLACE_BLOCK) or not using
        held = self.world.inventory.held
        aim = Aim(
            self.world.tilemap,
            player,
            mouse,
            self.tile_size,
            None if held is None else held.item,
            placing=placing,
        )
        self.smart_tile = self.smart.target(aim, digging=using)
        self.interact_tile = interactive_pick(aim)
        block = (
            None
            if self.interact_tile is None
            else aim.block_at(self.interact_tile)
        )
        if (
            block is not None
            and block.spec.cooks
            and held is not None
            and held.item.spec.food
            and placing
        ):
            self.smart_tile = self.interact_tile  # raw food cooks on it

    def _input(self) -> TickInput:
        tap, self._tap = self._tap, None
        # Whatever is typed in a box must not also walk or jump.
        if (
            self.chat.open
            or self.sign_box.open
            or self.world_map.open
            or self.palette.focused
        ):
            return TickInput()
        app = self.app
        window = app.window
        mouse = self._pointer() if tap is None else tap[0]
        world_x, world_y = self.camera.screen_to_world(mouse, app.screen)
        target = (
            None
            if self._over_gui(mouse)
            else (
                math.floor(world_x / self.tile_size),
                math.floor(world_y / self.tile_size),
            )
        )
        self._smart_aim(target, (world_x, world_y))
        if self.smart_tile is not None:
            target = self.smart_tile
        # Clicks on the open inventory move stacks; clicks on the world
        # outside it still place and break blocks.
        if self._thrown_click and not any(
            window.is_mouse_down(button) for button in BUTTONS
        ):
            self._thrown_click = False
        acting = not self._thrown_click and acts_on_world(
            inventory_open=self.inventory_open,
            target=target,
            dragging=self.mouse.dragging,
        )
        move_x = int(self._held(Action.MOVE_RIGHT)) - int(
            self._held(Action.MOVE_LEFT)
        )
        tapped = None if tap is None else tap[1]
        sprint = acting and (
            self._held(Action.SPRINT)
            or (self._touch_on and self.touch.sprinting)
        )
        self._sprinted = self._sprinted or (sprint and move_x != 0)
        return TickInput(
            move_x=move_x,
            jump=self._jump_requested,
            jump_held=self._held(Action.JUMP),
            sprint=sprint,
            use=acting
            and (self._held(Action.USE_ITEM) or tapped is Action.USE_ITEM),
            place=acting
            and (
                self._held(Action.PLACE_BLOCK) or tapped is Action.PLACE_BLOCK
            ),
            target=target,
            view=self.camera.view(self.app.screen),
        )

    def _judge_clicks(self, inp: TickInput) -> tuple[str | None, str | None]:
        """Say what is wrong with the clicks of a tick, before they are sent.

        The world is judged as the player saw it when clicking: once the
        server has answered, a hosted game's world already holds the block
        that was just built, and the click would be told the spot is taken.

        Returns:
            tuple[str | None, str | None]: The reason a build is refused and
            the reason an item does nothing, if either.

        """
        player = self.player
        if player is None:
            return None, None
        feedback, world = self.feedback, self.world
        return (
            feedback.placement(world, player, inp),
            feedback.unused(world, player, inp),
        )

    def _advance(self, inp: TickInput) -> None:
        """Send input, run the hosted server, and take in what changed."""
        typing = self._typing.step(typing=self.chat.open)
        if typing is not None:
            self.session.set_typing(typing=typing)
        self._clicks = self._judge_clicks(inp)
        self.session.send_input(inp)
        if self.server is not None:
            self.server.step()
        self.session.poll()
        self._watch_silence()
        self._take_chat()
        self._take_achievements()
        self._explore()
        self._take_pings()
        self._watch_sleep()
        self._watch_fishing(inp)
        self._watch_furnace()
        self._play_sounds(inp)
        self._tick_pickups()
        self._lay_out_bag()
        if self.world.chest is None:
            self.chest_scroll = 0
        elif self._chest_layout_now() != self.chest_layout:
            self._lay_out_chest()
        self._keep_book_clear()
        if self.session.state is SessionState.CLOSED:
            if self._left:
                # The player left on purpose, and whoever did it goes on to
                # the menu; a notice here would say "Left the game" to them.
                return
            reason = describe_end(
                self.session.error or "Disconnected", joined=True
            )
            self.leave()
            self.app.switch(MainMenu(self.app, notice=reason))
            return
        app = self.app
        self.world.tick_ambience(self.camera.view(app.screen))
        self.renderer.tick(
            self.world, self.world.take_deaths(), self.camera.view(app.screen)
        )
        self.renderer.tiles.lid.tick(self.world.tilemap, self.world.chest_tile)
        self._tick_notice()
        self._watch_deaths()
        self._tick_hints()
        if self.death_ticks:
            self.death_ticks -= 1
        floor = self.world.tilemap.floor
        self.camera.ease_zoom()
        # The hard floor is the end of the world: nothing is drawn under it.
        self.camera.bottom = None if floor is None else floor * self.tile_size
        player = self.player
        if player is not None:
            # A player who died is back at spawn already; the camera stays a
            # moment to watch it fall where it died.
            held = self.renderer.deaths.held(self.world.local_id)
            self.camera.track(
                player.body.center if held is None else held,
                player.body.vx if held is None else 0.0,
                app.content.game.camera.smoothing / app.tick_rate,
                app.screen,
            )
        self.camera.settle()
        self.motion.nudge(self.world.local_id, *self.world.take_correction())
        self.motion.record(
            self.world, self.camera, self.world.ticks, self.world.local_id
        )

    def _explore(self) -> None:
        """Mark what is on screen as explored, for the world map."""
        view = self.camera.view(self.app.screen)
        area = view_area(self.camera.center, (view.w, view.h), self.tile_size)
        if area != self._explored_at:
            self._explored_at = area
            self.world.inventory.explored.mark(*area)

    def _take_pings(self) -> None:
        """Make a sound for each ping other players just placed."""
        count = self.session.ping_count
        if count > self._pings_heard:
            self.app.audio.play("ping", self.app.settings, gain=0.7)
        self._pings_heard = count

    def _tick_hints(self) -> None:
        """Let the tips follow what the player is doing.

        A tip that starts goes into this player's own chat box. It is never
        sent: other players do not see it and the chat log does not keep it.
        """
        player = self.player
        if player is None or not self.app.settings.show_hints:
            return
        if self.world_map.open or self.sign_box.open:
            return  # the chat gives way to these, so a tip would be missed
        rate = self.app.tick_rate
        self._bag_seen = self._bag_seen or self.inventory_open
        self._book_seen = self._book_seen or self.book.open
        armed = any(
            stack is not None and stack.item.name.endswith("_sword")
            for stack in self.world.inventory.slots
        )
        held = self.world.inventory.held
        shown = self.hints.tick(
            Situation(
                seconds_played=self.ticks / rate,
                night=daylight(phase(self.world.clock, rate)) < NIGHT_BELOW,
                deaths=player.deaths,
                armed=armed,
                empty=not any(self.world.inventory.slots),
                hungry=player.vitals.hunger <= MIN_SPRINT_HUNGER,
                peckish=player.vitals.hunger < WELL_FED,
                walled=player.wall_high and not player.can_wall_climb,
                controls=self._controls(),
                survival=not self._vitals_hidden,
                browsing=self._bag_seen and not self._book_seen,
                homed=self.world.inventory.home is not None,
                dark=self._in_the_dark(player),
                crowded=self.inventory_open
                and sum(s is not None for s in self.world.inventory.slots)
                >= CROWDED_STACKS,
                sprinted=self._sprinted,
                aimed=self._aimed,
                bag_open=self.inventory_open,
                rod=held is not None
                and held.item.spec.fishes
                and not self._touch_on,
                creative=self.world.mode.creative,
                map_unused=not self._map_used,
                minimap_unused=not self._minimap_used,
            )
        )
        if shown is not None:
            self.chat.add(
                ChatMessage(kind=ChatKind.TIP, text=self.hints.text),
                self.ticks,
            )
            self.app.update_settings(
                seen_hints=[*self.app.settings.seen_hints, shown]
            )

    def _in_the_dark(self, player: Player) -> bool:
        """Whether the player is underground with no torch to light the way.

        Returns:
            bool: True below `DARK_DEPTH` tiles under the surface while the
            inventory holds nothing that shines.

        """
        depth = (player.body.y - self.world.surface) / self.tile_size
        return depth > DARK_DEPTH and not any(
            stack is not None and stack.item.name in LIGHT_ITEMS
            for stack in self.world.inventory.slots
        )

    def _chat_keys(self) -> str | None:
        """Name the keys that open the chat, if the player changed them.

        Returns:
            str | None: The keys, comma separated; empty when none is
            left; `None` for the usual keys (or on a touch screen, which
            has none).

        """
        if self._touch_on:
            return None
        slots = self.app.keybinds[Context.GAME].slots(Action.CHAT)
        if (
            tuple(str(b) for b in slots if b)
            == DEFAULTS[Context.GAME][Action.CHAT]
        ):
            return None
        return ", ".join(b.label for b in slots if b)

    def _controls(self) -> Controls:
        """Name the keys the player has set, for the tips.

        Returns:
            Controls: The first binding of each action; empty for one with
            no key.

        """
        if self._touch_on:
            return TOUCH_CONTROLS
        binds = self.app.keybinds[Context.GAME]

        def name(action: Action) -> str:
            first = next((b for b in binds.slots(action) if b), None)
            return readable(first.label) if first else ""

        return Controls(
            left=name(Action.MOVE_LEFT),
            right=name(Action.MOVE_RIGHT),
            jump=name(Action.JUMP),
            use=name(Action.USE_ITEM),
            place=name(Action.PLACE_BLOCK),
            inventory=name(Action.INVENTORY),
            sort=name(Action.SORT) or None,
            sprint=name(Action.SPRINT) or None,
            world_map=name(Action.WORLD_MAP) or None,
            minimap=name(Action.MINIMAP) or None,
        )

    def panels(self) -> list[Rect]:
        """List what the open inventory shows, for the HUD to keep clear of.

        Returns:
            list[Rect]: The panels, the books, the button and the labels
            beside the slots; none while the inventory is closed.

        """
        if not self.inventory_open:
            return []
        panels = [*self._occupied(), *(b.rect for b in self.buttons)]
        if self.trash.beside is not None:
            panels.append(self.trash.beside.bounds(hotbar_only=False))
        panels.extend(
            book.rect
            for book in (self.book, self.furnace_book)
            if book.open and book.usable
        )
        if self._palette_shown and self.palette.usable:
            panels.append(self.palette.frame)
        if not self._crafting_hidden:
            panels.append(self._defense_rect())
        return panels

    def _defense_rect(self) -> Rect:
        """Area of the "Defense" text above the armor slots.

        Returns:
            Rect: Screen rectangle.

        """
        layout = self.armor_layout
        label = self._armor_label
        w, h = self.app.text.measure(self._defense_text(), label.size)
        right = layout.bounds(hotbar_only=False).right
        bottom = layout.slot_rect(0).y - layout.border - self.app.ui.px(2)
        return Rect(right - w, bottom - h, w, h)

    @property
    def _armor_label(self) -> TextStyle:
        """Style of the text above the armor slots, at the GUI scale."""
        return replace(ARMOR_LABEL, size=self.app.ui.font(ARMOR_LABEL.size))

    def _defense_text(self) -> str:
        return tr("Defense {defense}", defense=self.world.inventory.defense)

    def _flow_width(self) -> float:
        """Tell how wide the stack under the hotbar may be.

        Returns:
            float: Pixels, up to the right column.

        """
        pad = self.app.ui.outer_padding
        return (
            self.app.screen[0]
            - 2 * pad
            - scaled(GAP, self._unit)
            - column_width(self._unit)
        )

    def _flow_items(self, width: float) -> list[FlowItem]:
        """Measure what goes in the stack under the hotbar.

        That is the notice, the pickups and the player list.

        Returns:
            list[FlowItem]: What is on, in the order it is stacked.

        """
        app = self.app
        unit, size = self._unit, self._notice_size
        items: list[FlowItem] = []
        if self._player_list_shown():
            items.append(self._player_list_flow())
        if self.notice_ticks:
            lines = self._notice_lines(width)
            h = app.text.measure("Mg", size)[1]
            w = max(app.text.measure(line, size)[0] for line in lines)
            items.append(FlowItem("notice", min(w, width), 0, len(lines), h))
        if self.pickups.popups:
            icon = scaled(PICKUP_ICON, unit)
            label = scaled(PICKUP_SIZE, unit)
            w = (
                icon
                + scaled(PICKUP_GAP, unit)
                + max(
                    app.text.measure(
                        f"+{p.amount} "
                        f"{tr(self.chat.labels.get(p.item, p.item))}",
                        label,
                    )[0]
                    for p in self.pickups.popups
                )
            )
            items.append(
                FlowItem(
                    "pickups",
                    w,
                    0,
                    len(self.pickups.popups),
                    icon + scaled(PICKUP_GAP, unit),
                )
            )
        return items

    def hud_plan(self) -> HudPlan:
        """Place every part of the HUD that is on, so none covers another.

        Returns:
            HudPlan: The rectangles of this frame.

        """
        app = self.app
        text, unit = app.text, self._unit
        held = self.mouse.preview(self.world.inventory)
        held_stack = held[held.selected]
        name = text.measure(
            "Mg" if held_stack is None else stack_title(held_stack),
            scaled(app.ui.button.font_size, unit),
        )
        figure = self._figure()
        width = self._stop_short(chat_width(app.screen[0]), figure)
        player = self.player
        effects = 0 if player is None else len(player.vitals.effects)
        bosses = self._bosses()
        spec = HudSpec(
            screen=app.screen,
            unit=unit,
            pad=app.ui.outer_padding,
            hotbar=self.inventory_layout.bounds(hotbar_only=True),
            inventory_open=self.inventory_open,
            dead=bool(self.death_ticks),
            panels=[*self.panels(), *self._touch_rects()],
            keep_clear=[] if figure is None else [figure],
            name=(0.0 if held_stack is None else name[0], name[1]),
            vitals=not self._vitals_hidden,
            breath=self._breath_share() is not None,
            effects=effects,
            effect_width=max(
                scaled(EFFECT_LABEL, unit),
                text.measure("00:00", scaled(EFFECT_LABEL_SIZE, unit))[0],
            ),
            boss=self._boss_size() if bosses else None,
            minimap=self.minimap_open,
            toast=toast_height() if self.toasts.current else None,
            chat_width=width,
            chat_height=lambda room: self.chat.height(
                text, width, (self.ticks, app.tick_rate), room
            ),
            chat_top=self._touch_on,
            chat_open=self.chat.open,
            debug=self._debug_spec(),
            flow=self._flow_items(
                self._stop_short(self._flow_width(), figure)
            ),
            death=self._death_size(),
        )
        return plan_hud(spec)

    def _figure(self) -> Rect | None:
        """Find where the player's figure is on the screen at rest.

        Returns:
            Rect | None: Its box in window pixels; `None` without a player.

        """
        player = self.player
        if player is None:
            return None
        body = player.body
        zoom = self.camera.zoom
        # Not the shaken picture: the HUD must not re-wrap its text with
        # every tremor of the screen.
        left, top = self.camera.offset(self.app.screen, shaken=False)
        # While the camera watches a death, the figure is where it fell, not
        # at the spawn the player is already back at.
        held = self.renderer.deaths.held(self.world.local_id)
        x, y = (body.x, body.y) if held is None else held
        if held is not None:
            x, y = x - body.w / 2, y - body.h / 2
        return Rect(
            (x - left) * zoom,
            (y - top) * zoom,
            body.w * zoom,
            body.h * zoom,
        )

    def _stop_short(self, width: float, figure: Rect | None) -> int:
        """Narrow the top left stack so it stops short of the player.

        In a narrow window (a phone held upright, or the smallest window
        with the figure just left of the middle) the stack is wider than the
        space between the window's edge and the figure.

        Returns:
            int: Pixels, `width` unless the figure is in the way.

        """
        if figure is None:
            return int(width)
        pad = self.app.ui.outer_padding
        room = figure.x - scaled(GAP, self._unit) - pad
        # Never so narrow that a line cannot be read.
        return int(min(width, max(room, scaled(MIN_STACK_WIDTH, self._unit))))

    def _touch_rects(self) -> list[Rect]:
        """List what the shown touch controls cover.

        Returns:
            list[Rect]: Their rectangles; none without touch controls.

        """
        if not self._touch_on:
            return []
        self._show_touch()
        return self.touch.shown_rects()

    def _corner_rects(self) -> list[Rect]:
        """List the buttons the panels of the open bag keep clear of.

        Returns:
            list[Rect]: The settings button, or on touch the Items button.

        """
        return [*(b.rect for b in self.buttons), *self._touch_way_out()]

    def _touch_way_out(self) -> list[Rect]:
        """Find the touch button that closes the bag, which nothing may cover.

        The other controls hide under an open panel, so the book and the
        palette may lie over them: in a phone's window there is no room
        beside the bag otherwise.

        Returns:
            list[Rect]: The Items button; none without touch controls.

        """
        if not self._touch_on:
            return []
        return [
            b.rect
            for b in self.touch.layout.buttons
            if b.action is Action.INVENTORY and self.touch.usable(b)
        ]

    def _death_size(self) -> tuple[float, float]:
        """Size of the death message.

        Returns:
            tuple[float, float]: Width and height.

        """
        sizes = list(starmap(self.app.text.measure, self._death_lines()))
        return max(w for w, _ in sizes), sum(h for _, h in sizes)

    @property
    def _unit(self) -> int:
        """Screen pixels in one UI pixel."""
        return round(self.app.batch.ui_pixel)

    @property
    def _notice_size(self) -> int:
        """Font size of notices, tips and pickups."""
        return scaled(NOTICE_SIZE, self._unit)

    def _notice_lines(
        self, width: float, rows: int = NOTICE_LINES
    ) -> list[str]:
        """Break the notice into lines of at most `width` pixels.

        What does not fit in `rows` lines is cut with an ellipsis.

        Returns:
            list[str]: One to `rows` lines.

        """
        text, size = self.app.text, self._notice_size
        room = max(1.0, min(width, scaled(NOTICE_WRAP, self._unit)))
        lines = wrap_to_width(text, self.notice, size, room)
        if len(lines) > rows:
            rest = " ".join(lines[rows - 1 :])
            lines = [*lines[: rows - 1], text.fit(rest, size, room)]
        return lines

    def _line_height(self, size: int) -> int:
        """Height of one line of text.

        Returns:
            int: Pixels.

        """
        return self.app.text.measure("Mg", size)[1]

    def _shake(self, strength: float) -> None:
        """Shake the picture as much as the player's setting allows."""
        self.camera.kick(
            strength * SHAKE_SCALE[self.app.settings.screen_shake]
        )

    def _watch_deaths(self) -> None:
        """Show the death screen when the server counts another death."""
        player = self.player
        if player is None:
            return
        if player.deaths > self._deaths_seen:
            self.death_ticks = DEATH_TICKS
            self._death_began = self.ticks
            self.mouse.cancel()
            # The death text and the dimming would run over open panels.
            if self.inventory_open:
                self._toggle_inventory(sound=False)
            # The killing blow comes with full health again, so the drop in
            # health that makes the sound below is never seen.
            self.app.audio.play("hurt", self.app.settings)
        elif (
            self._health_seen is not None
            and player.vitals.health < self._health_seen
        ):
            self.hurt_ticks = HURT_FLASH_TICKS
            self._shake(HURT_SHAKE)
            self.app.audio.play("hurt", self.app.settings)
        self._deaths_seen = player.deaths
        self._health_seen = player.vitals.health
        if self.hurt_ticks:
            self.hurt_ticks -= 1

    def _draw_hurt(self) -> None:
        """Flash the screen red for a moment after taking damage."""
        if not self.hurt_ticks or self.death_ticks:
            return
        w, h = self.app.screen
        share = self.hurt_ticks / HURT_FLASH_TICKS
        share *= FLASH_SCALE[self.app.settings.screen_shake]
        self.app.batch.shape(
            (0, 0, w, h), rgba((200, 0, 0), HURT_FLASH_ALPHA * share)
        )

    def _death_lines(self) -> list[tuple[str, int]]:
        """List the lines of the death message.

        Returns:
            list[tuple[str, int]]: Each line and its font size.

        """
        app = self.app
        room = app.screen[0] - 2 * app.ui.px(app.ui.outer_padding)
        # The second line wraps in a window narrower than it is.
        if self.world.inventory.home is not None:
            back = tr("Back at your bed, fed and well")
        elif self.world.rally is not None:
            back = tr("Back at the rally point, fed and well")
        else:
            back = tr("Back at the start, fed and well")
        rest = wrap_to_width(
            app.text, back, self._notice_size, room
        ) + wrap_to_width(
            app.text,
            tr("You keep everything you carried"),
            self._notice_size,
            room,
        )
        cause = self._death_cause
        # The announcement comes in the tick of the death, or just around it.
        told = (
            wrap_to_width(app.text, cause[1], self._notice_size, room)
            if cause is not None
            and abs(cause[0] - self._death_began) <= DEATH_CAUSE_TICKS
            else []
        )
        return [
            (tr("You died"), app.ui.font(DEATH_SIZE)),
            *((line, self._notice_size) for line in (*told, *rest)),
        ]

    def _draw_death(self, area: Rect) -> None:
        """Dim the game and say the player died, fading away."""
        app = self.app
        rate = app.tick_rate
        # In over a moment, then out over the last second.
        appear = min(
            1.0, (DEATH_TICKS - self.death_ticks + 1) / (DEATH_FADE_IN * rate)
        )
        fade = min(1.0, self.death_ticks / rate, appear)
        w, h = app.screen
        app.batch.shape((0, 0, w, h), rgba((120, 0, 0), 0.45 * fade))
        y = area.y
        for text, size in self._death_lines():
            app.text.draw_shadowed(
                app.batch,
                text,
                (area.center[0], y),
                TextStyle(
                    size=size,
                    color=rgba(app.ui.color("text"), fade),
                    anchor=Anchor.TOP_CENTER,
                ),
            )
            y += self._line_height(size)

    def _watch_furnace(self) -> None:
        """Say why the open furnace has stopped, once for each reason."""
        chest = self.world.chest
        reason = None
        if chest is not None and self._is_furnace():
            reason = stall(
                chest.slots,
                self.app.content.smelting,
                burning=self.world.furnace[0] > 0,
            )
        if reason is not None and reason != self._furnace_said:
            self.show_notice(reason, UNUSED_NOTICE_TICKS)
            self.app.audio.play("deny", self.app.settings)
        self._furnace_said = reason

    def _watch_fishing(self, inp: TickInput) -> None:
        """Note where the own line hangs: what the server tests to count.

        The rod in hand, the place button held and water in reach aimed at.
        """
        self.fishing_tile = None
        player, held = self.player, self.world.inventory.held
        target = inp.target
        if (
            player is None
            or held is None
            or not held.item.spec.fishes
            or not inp.place
            or target is None
        ):
            return
        tilemap = self.world.tilemap
        if tilemap.get(*target) == self.app.content.blocks.id_of(
            "water"
        ) and player.can_reach(target, tilemap):
            self.fishing_tile = target
            if player.swing is None:
                # The cast is over, but the rod stays out over the water.
                spec = held.item.spec
                player.swing = Swing(
                    held.item, spec.use_time, age=spec.use_time - 1
                )

    def _play_sounds(self, inp: TickInput) -> None:
        """Play sounds for what changed near the player this tick."""
        player = self.player
        if player is None:
            return
        audio, settings = self.app.audio, self.app.settings
        renderer = self.renderer
        self.soundscape.tick(
            self.world,
            settings,
            dry=dryness(renderer.biome_sky.weights),
            snowing=renderer.snowing_here(self.world, self.camera),
        )
        for weight, where in self.soundscape.tremors:
            self._shake(
                quake(
                    weight,
                    math.dist(where, player.body.center),
                    self.tile_size,
                )
            )
        if inp.use and inp.target is not None:
            self.soundscape.blow_on_the_unbreakable(
                self.world, inp.target, settings
            )
        self._give_signs(player)
        if (
            player.in_water != self._was_wet
            and self.ticks - self._splashed >= SPLASH_GAP
        ):
            audio.play(
                "splash" if player.in_water else "splash_out",
                settings,
                gain=SPLASH_GAIN if player.in_water else SPLASH_OUT_GAIN,
            )
            self._splashed = self.ticks
        self._was_wet = player.in_water
        self._tick_music(player)
        held = sum(s.amount for s in self.world.inventory.slots if s)
        if held > self._items_seen > 0 and not self.inventory_open:
            audio.play("pickup", settings, gain=0.5)
        self._items_seen = held
        self._tick_hotbar()
        if self.session.chat_count > self._chat_sounded:
            audio.play(
                "whisper" if self._whispered_to_me() else "chat",
                settings,
                gain=0.6,
            )
        self._chat_sounded = self.session.chat_count

    def _tick_hotbar(self) -> None:
        """Tick softly as the player moves the selected hotbar slot.

        Their own key, wheel or click does; the world doing it (a respawn)
        does not.
        """
        selected = self.world.inventory.selected
        if (
            selected != self._hotbar_seen
            and self.ticks - self._hotbar_asked <= HOTBAR_ECHO
            and self.ticks - self._hotbar_ticked >= HOTBAR_GAP
        ):
            self._hotbar_ticked = self.ticks
            self.app.audio.play(HOTBAR_SOUND, self.app.settings)
        self._hotbar_seen = selected

    def _whispered_to_me(self) -> bool:
        """Tell whether someone whispered to this player just now.

        Only lines since the last chat sound count.

        Returns:
            bool: True if one did.

        """
        session = self.session
        new = min(session.chat_count - self._chat_sounded, len(session.chat))
        return any(
            message.kind is ChatKind.WHISPER
            and message.sender != self.player_name
            for message in list(session.chat)[len(session.chat) - new :]
        )

    def _give_signs(self, player: Player) -> None:
        """Tell the player of a refused build, a full pack, a broken tool."""
        audio, settings = self.app.audio, self.app.settings
        feedback, world = self.feedback, self.world
        feedback.tick()
        refusal, idle = self._clicks
        if refusal is not None:
            self.show_notice(refusal, UNUSED_NOTICE_TICKS)
            self._refusal_notice = refusal
            audio.play("deny", settings)
        elif feedback.accepted and self.notice == self._refusal_notice:
            self.notice_ticks = 0
        if idle is not None:
            self.show_notice(idle, UNUSED_NOTICE_TICKS)
            self._idle_notice = idle
            audio.play("deny", settings)
        elif feedback.fine and self.notice == self._idle_notice:
            self.notice_ticks = 0
        reach = self.app.content.game.floating_item.pickup_reach
        if feedback.full(world, player, reach * self.tile_size):
            self.show_notice(tr("Your inventory is full"), FULL_NOTICE_TICKS)
            audio.play("deny", settings)
        if feedback.chest_left(world, player):
            self.show_notice(
                tr("You walked out of reach: it closed"), UNUSED_NOTICE_TICKS
            )
            audio.play("deny", settings)
        if feedback.tool_broke(world, moving=self.inventory_open):
            audio.play("tool_break", settings)
            self.show_notice(
                tr("{tool} broke", tool=self._item_name(feedback.tool_name)),
                UNUSED_NOTICE_TICKS,
            )
        elif feedback.tool_worn:
            audio.play("deny", settings)
            self.show_notice(
                tr(
                    "{tool} is about to break",
                    tool=self._item_name(feedback.tool_name),
                ),
                UNUSED_NOTICE_TICKS,
            )
        if (
            pet := self.pet_notes.tick(
                world.mobs, player.body.center, self.tile_size
            )
        ) is not None:
            self.show_notice(pet)

    def _item_name(self, name: str) -> str:
        """Give an item's name in the language in use.

        Returns:
            str: Its display name.

        """
        return tr(self.app.content.items[name].spec.name)

    def _tick_pickups(self) -> None:
        """Note what the player gained, as popups."""
        inventory = self.world.inventory
        held: dict[str, int] = {}
        for stack in (*inventory.slots, inventory.cursor):
            if stack is not None:
                held[stack.item.name] = (
                    held.get(stack.item.name, 0) + stack.amount
                )
        self.pickups.update(held, moving=self.inventory_open)
        self.pickups.tick()

    def _draw_pickups(self, area: Rect, rows: int) -> None:
        """Draw the "+3 Dirt" lines of what was picked up, newest first.

        `rows` is how many fit in `area`.
        """
        app = self.app
        unit = self._unit
        icon_size, size = scaled(PICKUP_ICON, unit), scaled(PICKUP_SIZE, unit)
        step = icon_size + scaled(PICKUP_GAP, unit)
        colour = app.ui.color("text")
        for index, popup in enumerate(reversed(self.pickups.popups[-rows:])):
            opacity = self.pickups.opacity(popup)
            label = tr(self.chat.labels.get(popup.item, popup.item))
            top = area.y + index * step
            region = app.assets.slot_icon(
                app.content.items[popup.item], icon_size
            )
            line = f"+{popup.amount} {label}"
            style = TextStyle(
                size=size,
                color=rgba(colour, opacity),
                anchor=Anchor.MIDDLE_LEFT,
            )
            text_at = (
                area.x + icon_size + scaled(PICKUP_GAP, unit),
                top + icon_size / 2,
            )
            # A dark plate under icon and words, for a bright sky behind.
            pad = app.ui.px(PICKUP_PLATE)
            width = text_at[0] - area.x + app.text.measure(line, size)[0]
            app.batch.shape(
                (
                    area.x - pad,
                    top - pad / 2,
                    width + 2 * pad,
                    icon_size + pad,
                ),
                (0.0, 0.0, 0.0, PLATE_ALPHA * opacity),
                radius=app.ui.px(PANEL_RADIUS) / 2,
            )
            app.batch.sprite(
                app.assets.atlas,
                (area.x, top, icon_size, icon_size),
                region,
                (1.0, 1.0, 1.0, opacity),
            )
            app.text.draw_shadowed(app.batch, line, text_at, style)

    def _wolf_near(self, player: Player) -> tuple[float, float] | None:
        """Find the nearest wild wolf within earshot of the player.

        Returns:
            tuple[float, float] | None: Where it is, `None` if there is no
            wolf near.

        """
        reach = GROWL_RANGE * self.tile_size
        px, py = player.body.center
        wolves = [
            mob.body.center
            for mob in self.world.mobs.values()
            if mob.kind.name == "wolf"
            and not mob.tamed
            and math.hypot(mob.body.center[0] - px, mob.body.center[1] - py)
            < reach
        ]
        return min(
            wolves,
            key=lambda at: math.hypot(at[0] - px, at[1] - py),
            default=None,
        )

    def _lava_near(self, player: Player) -> bool:
        """Whether lava lies within hearing distance of the player.

        Returns:
            bool: True if any tile near the player is lava.

        """
        tiles = self.world.tilemap
        try:
            lava = tiles.blocks.id_of("lava")
        except KeyError:
            return False
        cx = int(player.body.center[0] // self.tile_size)
        cy = int(player.body.center[1] // self.tile_size)
        span = LAVA_HEARING
        return bool(
            (
                tiles.region(cx - span, cy - span, cx + span, cy + span)
                == lava
            ).any()
        )

    def _tick_music(self, player: Player) -> None:
        """Let the music follow the depth and the time of day."""
        if self.ticks % MUSIC_CHECK:
            return
        depth = (player.body.y - self.world.surface) / self.tile_size
        light = daylight(phase(self.world.clock, self.app.tick_rate))
        track = pick_track(underground=depth > MUSIC_DEPTH, daylight=light)
        self.app.audio.music(track, self.app.settings)
        rng = self.soundscape.rng
        if self._lava_near(player) and rng.random() < LAVA_BUBBLE_CHANCE:
            self.app.audio.play("bubble", self.app.settings, gain=0.5)
        wolf = self._wolf_near(player)
        if wolf is not None and rng.random() < GROWL_CHANCE:
            cue = heard_from(
                "growl", player.body.center, wolf, self.tile_size, 0.6
            )
            if cue is not None:
                self.app.audio.cue(cue, self.app.settings)

    def _leave_bed_button(self) -> Button:
        w, h = self.app.screen
        label = tr("Leave bed")
        # Wide enough for the label, which is long in Hungarian.
        width = min(
            fitted_width(
                self.app.text,
                [label],
                self.app.ui,
                self.app.ui.px(LEAVE_BED_W),
            ),
            w,
        )
        return Button(
            "leave_bed",
            label,
            Rect(
                w / 2 - width / 2,
                h * LEAVE_BED_SHARE,
                width,
                self.app.ui.px(LEAVE_BED_H),
            ),
        )

    @property
    def sleeping(self) -> bool:
        """Whether the own player lies in a bed."""
        player = self.world.players.get(self.world.local_id)
        return player is not None and player.sleeping

    def _watch_sleep(self) -> None:
        """Fade to dark in bed and open the chat; undo it on getting up."""
        rate = self.app.tick_rate
        if self.sleeping:
            if not self._in_bed:
                self._in_bed = True
                # Not with touch: it would bring up the on-screen keyboard.
                if not self.chat.open and not self._touch_on:
                    self.chat.start()
                    self._sleep_chat = True
            self.sleep_fade = min(
                1.0, self.sleep_fade + 1 / (SLEEP_FADE_IN * rate)
            )
            return
        self._in_bed = False
        self.sleep_fade = max(
            0.0, self.sleep_fade - 1 / (SLEEP_FADE_OUT * rate)
        )
        if self._sleep_chat:
            self._sleep_chat = False
            if self.chat.open and not self.chat.text:
                self.chat.close()

    def _draw_sleep(self) -> None:
        """Darken the screen and say how many players are in bed."""
        if not self.sleep_fade:
            return
        app = self.app
        w, h = app.screen
        app.batch.shape(
            (0, 0, w, h), rgba((4, 6, 20), SLEEP_DARK * self.sleep_fade)
        )
        if not self.sleeping:
            return
        players = self.world.players.values()
        asleep = sum(player.sleeping for player in players)
        total = len(self.world.players)
        size = app.ui.font(NOTICE_SIZE)
        style = TextStyle(
            size=size,
            color=rgba(app.ui.color("text"), self.sleep_fade),
            anchor=Anchor.CENTER,
        )
        top = h * SLEEP_TEXT_SHARE
        app.text.draw_shadowed(
            app.batch,
            tr("Sleeping... {asleep}/{total}", asleep=asleep, total=total),
            (w / 2, top),
            style,
        )
        if asleep < total:
            # The night only runs on once nobody is left up.
            line = tr("The night passes once everyone is in bed")
            app.text.draw_shadowed(
                app.batch,
                app.text.fit(line, size, w - 2 * app.ui.px(PANEL_PAD)),
                (w / 2, top + 1.5 * self._line_height(size)),
                replace(
                    style,
                    color=rgba(app.ui.color("text_dim"), self.sleep_fade),
                ),
            )
        self._leave_bed_button().draw(
            app.batch, app.text, app.ui, self._pointer()
        )

    def _look_up_nicknames(self) -> None:
        """Keep the viewer's Steam nicknames for the other players fresh."""
        world = self.world
        ids = {
            world.players[player_id].name: steam_id
            for player_id, steam_id in world.roster.steam_ids.items()
            if player_id != world.local_id and player_id in world.players
        }
        if ids:
            self.chat.nicknames.update(ids, self.app.steam.nickname)

    def _watch_silence(self) -> None:
        """Say so while a server far away has gone quiet.

        The game would freeze with no word until the connection gives up.
        """
        quiet = self.session.quiet_seconds
        if self.server is None and quiet >= QUIET_SECONDS:
            self.show_notice(
                tr(
                    "No word from the server for {seconds} s. Waiting...",
                    seconds=int(quiet),
                ),
                self.app.tick_rate,
            )

    def _is_own_death(self, message: ChatMessage) -> bool:
        """Whether a chat line announces this player's death.

        Returns:
            bool: True for a death line that starts with the player's name.

        """
        return message.kind is ChatKind.DEATH and message.text.startswith(
            f"{self.player_name} "
        )

    def _chat_line(self, message: ChatMessage) -> str:
        """Write a chat line as the chat shows it.

        Returns:
            str: The translated line.

        """
        return format_line(
            self.chat.nicknames.message(message),
            self.chat.labels,
            self.chat.titles,
        )

    def _take_chat(self) -> None:
        """Move newly received chat lines into the chat box."""
        self._look_up_nicknames()
        session = self.session
        new = min(session.chat_count - self._chat_seen, len(session.chat))
        if new > 0:
            lines = list(session.chat)[-new:]
            old = 0
            catching = self._catching_up
            if catching:
                # The log ends with the player's own join, the last one if
                # an earlier visit is in it too.
                joined = [
                    index
                    for index, line in enumerate(lines)
                    if line.kind is ChatKind.JOIN
                    and line.sender == self.player_name
                ]
                old = joined[-1] if joined else len(lines)
                self._catching_up = not joined
            for index, message in enumerate(lines):
                if index >= old and self._is_own_death(message):
                    self._death_cause = (self.ticks, self._chat_line(message))
                # A line of the old log is already faded: it only shows
                # when the chat opens, and makes no sound.
                self.chat.add(
                    message,
                    self.ticks - OLD_CHAT_TICKS if index < old else self.ticks,
                )
            if catching:
                self._chat_sounded = session.chat_count
        if self.ticks > CATCH_UP_TICKS:
            self._catching_up = False
        self._chat_seen = session.chat_count
        if session.sign_to_edit is not None:
            tile = session.sign_to_edit
            session.sign_to_edit = None
            self.sign_box.start(tile, self.world.signs.get(tile, ""))

    def _take_achievements(self) -> None:
        """Queue a toast for each achievement the server just unlocked."""
        session = self.session
        fresh = [
            name
            for name in session.new_achievements
            if name in self._achievements
        ]
        session.new_achievements.clear()
        # The fanfare goes with the toast it belongs to, not all at once
        # when several unlock together.
        chimes = sum(self.toasts.push(name) for name in fresh)
        chimes += self.toasts.tick()
        if chimes:
            self.app.audio.play("achievement", self.app.settings)
        self._keep_trophies(fresh)

    def _keep_trophies(self, fresh: list[str]) -> None:
        """Add achievements earned here to the player's list, and Steam's.

        The first time the list is kept at all, the ones this world had
        already given join it too.
        """
        trophies = self.app.trophies
        earned = fresh
        if not trophies.started:
            earned = [*self.session.achievements, *fresh]
        new = trophies.add(
            name for name in earned if name in self._achievements
        )
        self.app.steam.unlock_achievements(new)

    def tick(self) -> None:
        """Advance the game by one tick."""
        self.ticks += 1
        self._skip_char = False
        if self._touch_on:
            self._show_touch()
            self._run_touch(self.touch.tick())
        self._advance(self._input())
        self._jump_requested = False
        if self.ticks % (AUTOSAVE_SECONDS * self.app.tick_rate) == 0:
            self._autosave()
        elif self.ticks % self.app.tick_rate == 0:
            self._tell_background_failure()

    def _on_pause(self) -> None:
        """Let go of the fingers and save: the app goes to the background.

        A finger left on the stick would walk on after coming back, and
        Android may end a backgrounded app without a word.
        """
        self._run_touch(self.touch.release_all())
        # Not in the background: the system may stop the app right after.
        self._autosave(background=False)

    def _autosave(self, *, background: bool = True) -> None:
        """Save a hosted world now and then, so a crash loses little.

        The game goes on meanwhile, unless `background` is off.
        """
        if self._left or self.server is None:
            return
        self._tell_background_failure()
        self._save_telling(background=background)

    def tick_backdrop(self) -> None:
        """Keep the game going behind the settings.

        A single player game pauses. Other players keep playing, so a
        game open to the network or on another server goes on.
        """
        if self.server is not None and self.server.port is None:
            self.motion.hold()
            # The world stands still, so do its beds (wind, rain, caves);
            # they come back when the game goes on.
            self.soundscape.stop_ambience(self.app.settings)
            return
        self._advance(TickInput())

    def draw_backdrop(self) -> None:
        """Draw the world without the HUD."""
        self.motion.enabled = self.app.settings.smooth_motion
        with self.motion.shown(self.world, self.camera, self.app.tick_alpha):
            self._draw_backdrop()

    def _draw_backdrop(self) -> None:
        self.renderer.draw(self.world, self.camera)
        player = self.player
        if self.fishing_tile is not None and player is not None:
            draw_fishing(
                self.app.batch,
                self.world.tilemap,
                player,
                self.fishing_tile,
                water=self.app.content.blocks.id_of("water"),
                ticks=self.ticks,
            )
        self.renderer.draw_night(self.world, self.camera, self.world.local_id)
        self.renderer.draw_rain(self.world, self.camera)

    def _draw_books(
        self, inventory: Inventory, mouse: tuple[float, float]
    ) -> None:
        """Draw the recipe lists, or the item palette in creative."""
        app = self.app
        for book in (self.book, self.furnace_book):
            book.know(self.session.seen)
        self.book.draw(app.batch, self.hud, inventory, mouse)
        if self._palette_shown:
            self.palette.draw(
                app.batch,
                self.hud,
                mouse,
                caret=(self.ticks // CARET_TICKS) % 2 == 0,
            )
        self.furnace_book.draw(app.batch, self.hud, inventory, mouse)

    def render(self) -> None:
        """Draw the world and the HUD, bodies between their last two ticks."""
        self.motion.enabled = self.app.settings.smooth_motion
        with self.motion.shown(self.world, self.camera, self.app.tick_alpha):
            self._render()

    def _render(self) -> None:
        """Draw the world and the HUD."""
        app = self.app
        batch = app.batch
        inventory = self.mouse.preview(self.world.inventory)
        if not self.world_map.open:
            # The world map covers the whole screen, so the world behind
            # it is not worth drawing.
            self.draw_backdrop()
        batch.begin(app.screen)
        self._draw_underwater()
        self._draw_smart_cursor()
        self._draw_name_tags()
        self._draw_signs()  # in the world: the panels are drawn over them
        mouse = self._pointer()
        plan = self.hud_plan()
        self.hud.draw_inventory(
            batch,
            self.inventory_layout,
            inventory,
            mouse,
            full=self.inventory_open,
        )
        if self.inventory_open and self.inventory_layout.max_scroll > 0:
            bag = self.inventory_layout.bounds(hotbar_only=False)
            self._draw_scrollbar(
                self.inventory_layout, bag.right + app.ui.px(SCROLLBAR_WIDTH)
            )
        if plan.name is not None:
            self.hud.draw_held_name(
                batch,
                inventory,
                (plan.name, scaled(app.ui.button.font_size, self._unit)),
                app.content.items.tiers,
            )
        if self.inventory_open:
            for button in self.buttons:
                button.draw(batch, app.text, app.ui, mouse)
            self.hud.draw_crafting(
                batch,
                self.crafting_layout,
                inventory,
                crafted(inventory, app.content),
                mouse,
                arrow_lit=self.book.open
                or self._arrow_rect().contains_point(*mouse),
            )
            self._draw_armor(mouse)
            self.trash.draw(self.hud, batch, mouse)
            self._draw_chest(mouse)
            self._draw_books(inventory, mouse)
            self.hud.draw_cursor_stack(batch, inventory, mouse)
            self._draw_tooltip(mouse, late=False)
        self._draw_sleep()
        self._draw_hud(plan)
        self._draw_hurt()
        if plan.death is not None:
            self._draw_death(plan.death)
        self._draw_top_layer(plan)
        if self._touch_on:
            self.touch.draw(batch, app.text, app.ui)
            self._draw_tooltip(mouse, late=True)
        self.sign_box.draw(
            batch,
            app.text,
            app.ui,
            app.screen,
            caret=(self.ticks // CARET_TICKS) % 2 == 0,
            touch=self._touch_on,
        )
        self._draw_link_tooltip()
        self._draw_hud_tooltip(plan)
        if plan.death is None:
            self._draw_block_hint()
        if plan.debug is not None:
            self._draw_debug(plan.debug, plan.debug_lines)
        app.draw_cursor()

    def _draw_hud(self, plan: HudPlan) -> None:
        """Draw what the layout placed, under the death screen."""
        self._draw_vitals(plan)
        share = self._breath_share()
        if plan.breath is not None and share is not None:
            self._draw_breath(plan.breath, share)
        if plan.boss is not None:
            self._draw_boss(plan.boss)
        for key, area in plan.flow.items():
            if key == "notice":
                self._draw_notice(area, plan.flow_rows[key])
            elif key == "pickups":
                self._draw_pickups(area, plan.flow_rows[key])
        self._draw_maps(plan)

    def _chat_hidden(self, plan: HudPlan) -> bool:
        """Tell whether the chat lines give way to a box or the map's hint.

        Returns:
            bool: True, with the chat box shut, while a sign is written on
            where the lines are, or the map is open in a window so small
            that the lines would squeeze its key hint.

        """
        if self.chat.open:
            return False
        sign = self.sign_box.frame
        if (
            sign is not None
            and plan.chat is not None
            and sign.collides(plan.chat)
        ):
            return True
        return self.world_map.open and self.world_map.chat_in_the_way(
            plan.chat
        )

    def _draw_top_layer(self, plan: HudPlan) -> None:
        """Draw the chat, the toast and the player list over everything."""
        app = self.app
        if not self._chat_hidden(plan):
            self.chat.draw(
                app.batch,
                app.text,
                app.ui,
                ChatFrame(
                    plan.chat or Rect(0, 0, 0, 0),
                    self.ticks,
                    app.tick_rate,
                    self._pointer(),
                    hang=self._touch_on,
                    touch=self._touch_on,
                ),
                caret=(self.ticks // CARET_TICKS) % 2 == 0,
            )
        if plan.toast is not None:
            self._draw_toast(plan.toast)
        area = plan.flow.get("players")
        if area is not None:
            self.draw_player_list(area, plan.flow_rows["players"])

    def _player_list_shown(self) -> bool:
        """Tell whether the player list key is held, outside text boxes.

        Returns:
            bool: True while it is.

        """
        if self.chat.open or self.sign_box.open:
            return False
        return self._held(Action.PLAYER_LIST)

    def player_list_lines(self) -> list[PlayerRow]:
        """Describe who is playing, for the player list.

        Returns:
            list[PlayerRow]: Each player's name, whether they host, where
            they are and their round trip; this player first, then by name.

        """
        return player_rows(self.world, self.chat.nicknames.shown)

    def _player_list_columns(self, lines: list[PlayerRow]) -> tuple[int, ...]:
        """Measure the columns of the player list.

        Returns:
            tuple[int, ...]: Widest name (with its host mark), place and
            ping.

        """
        app = self.app
        size = app.ui.font(app.ui.button.font_size)
        names = max(
            app.text.measure(row.name, size)[0]
            + sum(
                app.text.measure(f" {text}", size)[0]
                for text, _color in self._player_marks(row)
            )
            for row in lines
        )
        places = max(app.text.measure(row.place, size)[0] for row in lines)
        pings = max(app.text.measure(row.ping, size)[0] for row in lines)
        return (names, places, pings)

    @staticmethod
    def _player_marks(row: PlayerRow) -> list[tuple[str, str]]:
        """Name what to write after a player's name in the list.

        Returns:
            list[tuple[str, str]]: Each mark's text and theme color; the
            host's, then "you" for the player looking at the list.

        """
        marks = []
        if row.host:
            marks.append((tr(HOST_MARK), "accent"))
        if row.you:
            marks.append((f"({tr(YOU_MARK)})", "text_dim"))
        return marks

    def _player_list_flow(self) -> FlowItem:
        """Measure the player list, which lists who is playing.

        Returns:
            FlowItem: Its width, the title strip as the header and a row
            for each player.

        """
        app = self.app
        px = app.ui.px
        size = app.ui.font(app.ui.button.font_size)
        pad = px(PANEL_PAD)
        lines = self.player_list_lines()
        columns = self._player_list_columns(lines)
        row = app.text.measure("Hg", size)[1] + px(PLAYER_LIST_GAP)
        title = app.text.measure(self._player_list_title(len(lines)), size)[0]
        return FlowItem(
            "players",
            max(
                sum(columns) + (len(columns) + 1) * pad,
                title + 2 * pad,
            ),
            px(PANEL_TITLE) + 2 * pad,
            len(lines),
            row,
            keep=1,
        )

    def _player_list_title(self, players: int) -> str:
        return tr(
            "{server}: {players} playing",
            server=self.world.server_name,
            players=players,
        )

    def draw_player_list(self, area: Rect, rows: int) -> None:
        """Show who is playing, where and their round trips, in `area`.

        `rows` is how many players fit; the others are left out.
        """
        app = self.app
        size = app.ui.font(app.ui.button.font_size)
        pad = app.ui.px(PANEL_PAD)
        lines = self.player_list_lines()
        row = app.text.measure("Hg", size)[1] + app.ui.px(PLAYER_LIST_GAP)
        self.hud.draw_panel(
            app.batch,
            area,
            app.text.fit(
                self._player_list_title(len(lines)), size, area.w - 2 * pad
            ),
        )
        names, _places, _pings = self._player_list_columns(lines)
        text = rgba(app.ui.color("text"))
        dim = rgba(app.ui.color("text_dim"))
        place_x = area.x + 2 * pad + names
        y = area.y + app.ui.px(PANEL_TITLE) + pad
        # Players that do not fit are counted in the last row, not dropped.
        more = len(lines) - rows + 1 if rows > 1 and len(lines) > rows else 0
        for line in lines[: rows - 1 if more else rows]:
            drawn = app.text.draw(
                app.batch,
                line.name,
                (area.x + pad, y),
                TextStyle(
                    size=size, color=rgba(player_color(line.color_name))
                ),
            )[0]
            for mark, color in self._player_marks(line):
                drawn += app.text.draw(
                    app.batch,
                    f" {mark}",
                    (area.x + pad + drawn, y),
                    TextStyle(size=size, color=rgba(app.ui.color(color))),
                )[0]
            app.text.draw(
                app.batch,
                line.place,
                (place_x, y),
                TextStyle(size=size, color=dim),
            )
            app.text.draw(
                app.batch,
                line.ping,
                (area.right - pad, y),
                TextStyle(size=size, color=text, anchor=Anchor.TOP_RIGHT),
            )
            y += row
        if more:
            app.text.draw(
                app.batch,
                tr("+{count} more", count=more),
                (area.x + pad, y),
                TextStyle(size=size, color=dim),
            )

    def _draw_toast(self, area: Rect) -> None:
        """Show the achievement just unlocked, in `area`."""
        shown = self.toasts.current
        if shown is None:
            return
        name, opacity = shown
        app = self.app
        draw_toast(
            app.batch,
            app.text,
            app.ui,
            app.assets,
            app.content.items,
            self._achievements[name],
            (area.right, area.y),
            opacity,
            area.w,
        )

    def _draw_name_tags(self) -> None:
        """Put the name of every other player over their head."""
        app = self.app
        world = self.world
        tags = self.name_tags.plan(
            world.players,
            world.local_id,
            TagView(self.camera, app.screen, world.tilemap, self.tile_size),
            self.chat.nicknames.shown,
        )
        draw_tags(app.batch, app.text, tags, Look(self._unit, self.ticks))

    def _draw_signs(self) -> None:
        """Write the text of the signs near the player above them."""
        player = self.player
        # The world map is over the whole screen, and the signs are not on it.
        if player is None or not self.world.signs or self.world_map.open:
            return
        size, zoom = self.tile_size, self.camera.zoom
        left, top = self.camera.offset(self.app.screen)
        reach = SIGN_READ_TILES * size
        text_size = max(10, round(SIGN_TEXT_SIZE * min(zoom, 2.0)))
        for (x, y), words in self.world.signs.items():
            cx, cy = (x + 0.5) * size, y * size
            if math.dist((cx, cy), player.body.center) > reach:
                continue
            self._draw_sign_text(
                words, ((cx - left) * zoom, (cy - top) * zoom - 4), text_size
            )

    def _draw_sign_text(
        self, words: str, anchor: tuple[float, float], text_size: int
    ) -> None:
        """Draw a sign's text in a box whose bottom middle is `anchor`."""
        app = self.app
        lines = wrap(words, SIGN_LINE_CHARS)
        line_h = app.text.measure("Mg", text_size)[1]
        width = max(app.text.measure(line, text_size)[0] for line in lines)
        sx, sy = anchor
        pad = 4
        box_h = len(lines) * line_h + 2 * pad
        app.batch.shape(
            (sx - width / 2 - pad, sy - box_h, width + 2 * pad, box_h),
            rgba(app.ui.color("button_inner"), 0.7),
            radius=3,
        )
        style = TextStyle(
            size=text_size,
            color=rgba(app.ui.color("text")),
            anchor=Anchor.TOP_CENTER,
        )
        for i, line in enumerate(lines):
            app.text.draw(
                app.batch, line, (sx, sy - box_h + pad + i * line_h), style
            )

    def _warning_pulse(self) -> float:
        """Make the glow of a low health or hunger bar rise and fall.

        Returns:
            float: 0 to 1, a slow wave; steady with the shake and flashes
            off.

        """
        if self.app.settings.screen_shake is ShakeLevel.OFF:
            return 1.0
        wave = math.sin(
            2 * math.pi * self.ticks / (WARNING_SECONDS * self.app.tick_rate)
        )
        return 0.5 + 0.5 * wave

    @property
    def _vitals_hidden(self) -> bool:
        """Whether there are no health and hunger bars: nothing can hurt."""
        return self.player is None or self.world.mode.invulnerable

    def _draw_vitals(self, plan: HudPlan) -> None:
        """Draw health and hunger, unless nothing can hurt.

        The status effects show under them either way.
        """
        player = self.player
        if player is None:
            return
        app = self.app
        vitals = player.vitals
        unit = self._unit
        if plan.vitals is not None:
            draw_vitals(
                app.batch,
                app.text,
                app.ui,
                plan.vitals,
                (vitals.health, MAX_HEALTH),
                (vitals.hunger, MAX_HUNGER),
                unit,
                self._warning_pulse(),
            )
        self.hud.draw_effects(
            app.batch,
            [
                (
                    area,
                    effect.kind.value,
                    math.ceil(effect.ticks / app.tick_rate),
                )
                for area, effect in zip(
                    plan.effects, vitals.effects, strict=False
                )
            ],
            unit,
        )

    def _breath_share(self) -> float | None:
        """Tell how much air is left, if the meter is on.

        Returns:
            float | None: The share left while it runs out under water;
            `None` when it is full or when nothing can hurt the player.

        """
        player = self.player
        if player is None or self._vitals_hidden:
            return None
        full = player.tuning.breath_ticks
        return None if player.breath >= full else player.breath / full

    def hud_tooltip(
        self, mouse: tuple[float, float], plan: HudPlan
    ) -> tuple[list[TooltipLine], Rect] | None:
        """Describe the bar or the status effect under the mouse.

        Returns:
            tuple[list[TooltipLine], Rect] | None: The lines and the place
            they keep clear of; `None` over none of them.

        """
        player = self.player
        if player is None or self.death_ticks:
            return None
        vitals = player.vitals
        if plan.vitals is not None:
            health, hunger = vital_boxes(plan.vitals, self._unit)
            if health.contains_point(*mouse):
                return vital_tooltip(
                    "health", vitals.health, MAX_HEALTH
                ), health
            if hunger.contains_point(*mouse):
                return vital_tooltip(
                    "hunger", vitals.hunger, MAX_HUNGER
                ), hunger
        for area, effect in zip(plan.effects, vitals.effects, strict=False):
            if area.contains_point(*mouse):
                return effect_tooltip(effect, self.app.tick_rate), area
        return None

    def _draw_block_hint(self) -> None:
        """Say what a right click does to the block under the mouse.

        Only for a block in reach that a click does something to, with the
        outlines on, and not while a panel takes the mouse.
        """
        if self._touch_on or not self.block_preview_shown:
            return
        tile = self.interact_tile
        mouse = self._pointer()
        if tile is None:
            under = self._tile_under_mouse()
            if under is None or not under[1]:
                return
            tile = under[0]
        tilemap = self.world.tilemap
        controls = self._controls()
        text = block_hint(
            tilemap.blocks.get(tilemap.get(*tile)),
            tr(controls.place),
            controls,
        )
        if text is not None:
            self.hud.draw_tooltip(
                self.app.batch,
                [TooltipLine(text)],
                mouse,
                self.app.screen,
            )

    def _draw_hud_tooltip(self, plan: HudPlan) -> None:
        """Name the bar or the status effect the mouse rests on."""
        if self._touch_on or plan.death is not None:
            return
        mouse = self._pointer()
        found = self.hud_tooltip(mouse, plan)
        if found is not None:
            lines, area = found
            self.hud.draw_tooltip(
                self.app.batch, lines, mouse, self.app.screen, area
            )

    def _draw_breath(self, area: Rect, share: float) -> None:
        """Show a row of bubbles while the air runs out under water."""
        draw_breath(
            self.app.batch, area, share, self._unit, self._warning_pulse()
        )

    def _draw_armor(self, mouse: tuple[float, float]) -> None:
        """Draw the worn armor, and what is defended."""
        layout = self.armor_layout
        armor = self.world.inventory.armor
        hovered = layout.slot_at(mouse, hotbar_only=False)
        for index, stack in enumerate(armor):
            self.hud.draw_slot(
                self.app.batch,
                layout.slot_rect(index),
                stack,
                layout.border,
                SlotLook(hovered=index == hovered, hint=ARMOR_PARTS[index]),
            )
        first = layout.slot_rect(0)
        self.app.text.draw_shadowed(
            self.app.batch,
            self._defense_text(),
            (
                layout.bounds(hotbar_only=False).right,
                first.y - layout.border - self.app.ui.px(2),
            ),
            self._armor_label,
        )

    def _draw_maps(self, plan: HudPlan) -> None:
        """Draw the world map, or else the corner map and the pings."""
        if self.world_map.open:
            self.world_map.draw(
                self.ticks, None if self._chat_hidden(plan) else plan.chat
            )
            return
        if plan.minimap is not None:
            self._draw_minimap(plan.minimap)
        self.world_map.draw_world_pings(
            self.camera.top_left(self.app.screen),
            self.camera.zoom,
            [
                self.inventory_layout.bounds(hotbar_only=True),
                *plan.rects().values(),
            ],
        )

    def _draw_minimap(self, area: Rect) -> None:
        """Draw the map of the surroundings in `area` of the right column."""
        player = self.player
        if player is None:
            return
        app = self.app
        if (
            self.minimap is not None
            and self._minimap_generation != app.assets.generation
        ):
            self.minimap.release()
            self.minimap = None
        if self.minimap is None:
            self._minimap_generation = app.assets.generation
            self.minimap = MiniMap(
                app.ctx,
                block_colors(
                    app.content.blocks,
                    app.assets.textures,
                    app.assets.colorkey,
                ),
            )
        size = self.tile_size
        cx, cy = (int(v // size) for v in player.body.center)
        scale = self.minimap.scale = max(1, int(area.w // MAP_TILES[0]))
        x, y, w, h = self.minimap.draw(
            app.batch,
            self.world.tilemap,
            (cx, cy),
            (area.right, area.y),
            sky_top=math.floor(self.world.horizon / size) - 1,
        )
        # The sky of the map is see-through: a frame keeps its edge visible.
        app.batch.shape(
            (x, y, w, h),
            rgba(app.ui.color("button_border")),
            border=app.ui.px(1),
        )
        half_w, half_h = MAP_TILES[0] // 2, MAP_TILES[1] // 2

        minimap = self.minimap

        def dot(
            pos: tuple[float, float],
            color: tuple[int, int, int],
            *,
            secret: bool = True,
            across: float = 2.0,
        ) -> None:
            tx = int(pos[0] // size) - cx + half_w
            ty = int(pos[1] // size) - cy + half_h
            if 0 <= tx < MAP_TILES[0] and 0 <= ty < MAP_TILES[1]:
                if secret and minimap.hidden((tx, ty)):
                    return
                app.batch.shape(
                    (
                        x + (tx + 0.5 - across / 2) * scale,
                        y + (ty + 0.5 - across / 2) * scale,
                        across * scale,
                        across * scale,
                    ),
                    rgba(color),
                )

        # Players are drawn bigger than creatures, and the own dot sits on a
        # dark ring, so none of it depends on telling red from green.
        for mob in self.world.mobs.values():
            dot(mob.body.center, PET_DOT if mob.tamed else MOB_DOT)
        for other_id, other in self.world.players.items():
            if other_id != self.world.local_id:
                dot(other.body.center, PLAYER_DOT, across=PLAYER_DOT_SIZE)
        dot(player.body.center, (0, 0, 0), secret=False, across=SELF_RING_SIZE)
        dot(player.body.center, SELF_DOT, secret=False, across=PLAYER_DOT_SIZE)

    def _bosses(self) -> list[Mob]:
        """List the bosses that are around.

        Returns:
            list[Mob]: The bosses and their heirs.

        """
        return [m for m in self.world.mobs.values() if m.kind.boss]

    def _boss_size(self) -> tuple[float, float]:
        """Size of the boss bar with its name: as wide as the right column.

        Returns:
            tuple[float, float]: Width and height.

        """
        unit = self._unit
        name = self.app.text.measure(
            tr(KINDS[BOSS].display_name), scaled(BOSS_NAME_SIZE, unit)
        )[1]
        return (
            column_width(unit),
            name + scaled(BOSS_NAME_GAP, unit) + scaled(BOSS_BAR, unit) + 4,
        )

    def _draw_boss(self, area: Rect) -> None:
        """Show the health of the boss that is around.

        Its heirs share the bar: it shows what is left of all of them. With
        several bosses it is the closest one's.
        """
        player = self.player
        bar = boss_bar(
            self._bosses(),
            player.body.center if player is not None else (0.0, 0.0),
            self.app.content.game.rules(self.world.difficulty).boss_health,
        )
        if bar is None:
            return
        kind, share = bar
        draw_boss(
            self.app.batch,
            self.app.text,
            (area, self._unit),
            (tr(KINDS[kind].display_name), share),
            self.app.ui,
        )

    def _draw_chest(self, mouse: tuple[float, float]) -> None:
        """Draw the slots of the open chest."""
        chest = self.world.chest
        if chest is None:
            return
        layout = self.chest_layout
        hovered = layout.slot_at(mouse, hotbar_only=False)
        if self._is_furnace():
            self._draw_furnace(layout, mouse)
        else:
            self.hud.draw_panel(
                self.app.batch, self._chest_area(), self._chest_title()
            )
        furnace = self._is_furnace()
        for index in layout.shown(hotbar_only=False):
            hint = FURNACE_HINTS[index] if furnace else None
            self.hud.draw_slot(
                self.app.batch,
                layout.slot_rect(index),
                chest[index],
                layout.border,
                SlotLook(hovered=index == hovered, hint=hint),
            )
        if layout.max_scroll > 0:
            self._draw_chest_scrollbar(layout)

    def _draw_chest_scrollbar(self, layout: InventoryLayout) -> None:
        """Show which rows of a long chest are in view, in the frame."""
        area = self._chest_area()
        self._draw_scrollbar(
            layout,
            area.right
            - (self._panel_pad + self.app.ui.px(SCROLLBAR_WIDTH)) / 2,
        )

    def _draw_scrollbar(self, layout: InventoryLayout, x: float) -> None:
        """Draw a thumb for the rows of a grid that are in view, at `x`."""
        slots = layout.bounds(hotbar_only=False)
        fixed = layout.pinned * (layout.slot_size + layout.padding)
        shown = layout.rows_shown - layout.pinned
        scrolling = layout.rows - layout.pinned
        room = slots.h - fixed
        height = room * shown / scrolling
        top = (
            slots.y
            + fixed
            + (room - height) * layout.scroll / layout.max_scroll
        )
        width = self.app.ui.px(SCROLLBAR_WIDTH)
        self.app.batch.shape(
            (x, top, width, height),
            rgba(self.app.ui.color("text_dim"), 0.6),
            radius=width / 2,
        )

    def _draw_furnace(
        self, layout: InventoryLayout, mouse: tuple[float, float]
    ) -> None:
        """Frame the furnace and show its fuel and progress."""
        app = self.app
        area = self._chest_area()
        self.hud.draw_panel(app.batch, area, tr("Furnace"))
        rects = [layout.slot_rect(index) for index in range(3)]
        cell = max(1, round(app.batch.ui_pixel))
        arrow = arrow_rect((rects[0], rects[1], rects[2]), cell).inflated(4)
        draw_furnace(
            app.batch,
            (rects[0], rects[1], rects[2]),
            cell,
            self.world.furnace,
            time.monotonic(),
            arrow_lit=self.furnace_book.open or arrow.contains_point(*mouse),
        )
        gap = layout.padding + layout.border
        size = app.ui.font(FURNACE_LABEL_SIZE)
        margin = app.ui.px(FURNACE_LABEL_MARGIN)
        for index, slot_label in enumerate(FURNACE_SLOTS):
            label = tr(slot_label)
            rect = rects[index]
            beside = index < FURNACE_LABELS_BESIDE
            half = app.text.measure(label, size)[0] / 2
            # A label under a slot stays inside the frame.
            below_x = min(rect.x + rect.w / 2, area.right - margin - half)
            if index == len(FURNACE_SLOTS) - 1:
                # Not under the fuel's name, which is level with it.
                below_x = max(
                    below_x, self._fuel_label_end(layout) + 3 * margin + half
                )
            app.text.draw(
                app.batch,
                label,
                (rect.right + gap, rect.y + rect.h / 2)
                if beside
                else (below_x, rect.bottom + gap + app.ui.px(8)),
                TextStyle(
                    size=size,
                    color=rgba(app.ui.color("text_dim")),
                    anchor=Anchor.MIDDLE_LEFT if beside else Anchor.CENTER,
                ),
            )

    def hovered_stack(self, mouse: tuple[float, float]) -> ItemStack | None:
        """Find the stack under the mouse in the open inventory.

        Returns:
            ItemStack | None: The stack, `None` over an empty slot, outside
            the inventory, or while the cursor holds a stack.

        """
        if self.world.inventory.cursor is not None:
            return None
        return self._stack_at(mouse)

    def _stack_at(self, mouse: tuple[float, float]) -> ItemStack | None:
        """Find the stack under the mouse in the open inventory.

        Returns:
            ItemStack | None: The stack, whatever the cursor holds; `None`
            over an empty slot or when the inventory is closed.

        """
        inventory = self.world.inventory
        if not self.inventory_open:
            return None
        chest_slot = self._chest_slot_at(mouse)
        if chest_slot is not None and self.world.chest is not None:
            return self.world.chest[chest_slot]
        slot = self.inventory_layout.slot_at(mouse, hotbar_only=False)
        if slot is not None:
            return inventory[slot]
        slot = self.crafting_layout.slot_at(mouse)
        if slot is not None:
            return inventory.crafting[slot]
        slot = self.armor_layout.slot_at(mouse, hotbar_only=False)
        if slot is not None:
            return inventory.armor[slot]
        return self._hovered_result(mouse)

    def _hovered_result(self, mouse: tuple[float, float]) -> ItemStack | None:
        inventory = self.world.inventory
        if self._palette_at(mouse):
            item = self.palette.item_at(mouse)
            return None if item is None else ItemStack(item)
        for book in (self.book, self.furnace_book):
            if book.contains(mouse):
                return book.stack_at(mouse)
        if self.crafting_layout.on_result(mouse):
            return crafted(inventory, self.app.content)
        return None

    def _draw_chat_icon(
        self,
        batch: SpriteBatch,
        name: str,
        box: tuple[float, float, float],
        alpha: float,
    ) -> None:
        """Draw an item's picture inside a chat line, in a square."""
        items = self.app.content.items
        if name not in items:
            return
        x, y, size = box
        full = self.app.assets.icons[name]
        width, height = full.width, full.height
        longest = max(width, height)
        if longest > size:
            # Shrink by a whole factor: every other pixel of a big picture.
            shrink = -(-longest // round(size))
            width, height = width // shrink, height // shrink
        else:
            factor = round(size) // longest
            width, height = width * factor, height * factor
        icon = full.drawn_at(width, height)
        batch.sprite(
            self.app.assets.atlas,
            (
                round(x + (size - width) / 2),
                round(y + (size - height) / 2),
                width,
                height,
            ),
            icon,
            (1.0, 1.0, 1.0, alpha),
        )

    def _draw_link_tooltip(self) -> None:
        """Show the tooltip of the item link under the mouse in the chat."""
        mouse = self._pointer()
        link = self.chat.link_at(mouse)
        lines = self.link_tooltip(link) if link else None
        if lines:
            self.hud.draw_tooltip(
                self.app.batch, lines, mouse, self.app.screen
            )

    def link_tooltip(self, link: ChatLink) -> list[TooltipLine] | None:
        """Describe what a chat link stands for.

        Returns:
            list[TooltipLine] | None: The lines, `None` for an unknown
            item or achievement.

        """
        content = self.app.content
        match link.kind:
            case LinkKind.ITEM if link.name in content.items:
                return item_tooltip(
                    ItemStack(content.items[link.name], 1),
                    self.app.tick_rate,
                    content,
                )
            case LinkKind.ACHIEVEMENT if link.name in self._achievements:
                achievement = self._achievements[link.name]
                return [
                    TooltipLine(tr(achievement.title), LineKind.TITLE),
                    TooltipLine(tr(achievement.description)),
                ]
            case _:
                return None

    def arrow_tooltip(
        self, mouse: tuple[float, float]
    ) -> tuple[list[TooltipLine], Rect] | None:
        """Describe the arrow under the mouse, which has no label.

        Returns:
            tuple[list[TooltipLine], Rect] | None: What the arrow of the
            crafting grid or of the furnace opens, and where the arrow is;
            `None` when the mouse is not on one. The crafting arrow does
            nothing in creative mode.

        """
        if not self.inventory_open:
            return None
        furnace = self._furnace_arrow_rect()
        if furnace is not None and furnace.contains_point(*mouse):
            return (
                [
                    TooltipLine(tr("Smelting recipes"), LineKind.TITLE),
                    TooltipLine(tr("Click to open or close the recipes.")),
                ],
                furnace,
            )
        area = self._arrow_rect()
        if self.world.mode.creative or not area.contains_point(*mouse):
            return None
        return (
            [
                TooltipLine(tr("Recipe book"), LineKind.TITLE),
                TooltipLine(tr("Click to open or close the recipes.")),
            ],
            area,
        )

    def empty_armor_tooltip(
        self, mouse: tuple[float, float]
    ) -> tuple[list[TooltipLine], Rect] | None:
        """Name the empty armor slot under the mouse, whose picture is faint.

        Returns:
            tuple[list[TooltipLine], Rect] | None: The slot's name, what
            it takes and where it is; `None` when the mouse is not on an
            empty armor slot, or the cursor holds a stack.

        """
        inventory = self.world.inventory
        if not self.inventory_open or inventory.cursor is not None:
            return None
        slot = self.armor_layout.slot_at(mouse, hotbar_only=False)
        if slot is None or inventory.armor[slot] is not None:
            return None
        return (
            [
                TooltipLine(
                    tr(ARMOR_SLOT_NAMES[ARMOR_PARTS[slot]]), LineKind.TITLE
                ),
                TooltipLine(tr("Empty. Armor goes here (shift click).")),
            ],
            self.armor_layout.slot_rect(slot),
        )

    def trash_tooltip(
        self, mouse: tuple[float, float]
    ) -> tuple[list[TooltipLine], Rect] | None:
        """Name the trash slot under the mouse; one has no label.

        Returns:
            tuple[list[TooltipLine], Rect] | None: Its name, what it does
            and where it is; `None` when the mouse is not on a trash slot.

        """
        rect = self.trash.rect_at(mouse) if self.inventory_open else None
        if rect is None:
            return None
        holding = self.world.inventory.cursor is not None
        return (
            [
                TooltipLine(tr("Trash"), LineKind.TITLE),
                TooltipLine(
                    tr("Click to destroy the stack in hand for good.")
                    if holding
                    else tr("Put a stack here to destroy it for good.")
                ),
            ],
            rect,
        )

    def _draw_tooltip(self, mouse: tuple[float, float], *, late: bool) -> None:
        """Describe what the pointer is over in the open inventory.

        With the touch controls on that is `late`, above them: what a
        finger last touched stays described, and the buttons would cover it.
        """
        if late is not self._touch_on or not self.inventory_open:
            return
        stack = self.hovered_stack(mouse)
        if stack is None:
            arrow = (
                self.arrow_tooltip(mouse)
                or self.empty_armor_tooltip(mouse)
                or self.trash_tooltip(mouse)
            )
            if arrow is not None:
                lines, area = arrow
                self.hud.draw_tooltip(
                    self.app.batch, lines, mouse, self.app.screen, area
                )
        if stack is not None:
            lines = item_tooltip(
                stack,
                self.app.tick_rate,
                self.app.content,
                worn=self._worn(stack, mouse),
            )
            if self._palette_at(mouse):
                lines = with_palette_hint(lines)
            lines.extend(self._alternatives(mouse))
            self.hud.draw_tooltip(
                self.app.batch,
                lines,
                mouse,
                self.app.screen,
                self.hovered_slot_rect(mouse),
            )

    def _alternatives(self, mouse: tuple[float, float]) -> list[TooltipLine]:
        """Name the other items that fill the ingredient under the mouse.

        The details show the first of them only.

        Returns:
            list[TooltipLine]: One line, or none for an ingredient that
            takes a single item or when the mouse is not on one.

        """
        for book in (self.book, self.furnace_book):
            found = book.need_at(mouse)
            if found is not None and len(found[0].choices) > 1:
                names = ", ".join(
                    tr(c.spec.name) for c in found[0].choices[1:]
                )
                return [TooltipLine(tr("Or: {items}", items=names))]
        return []

    def _worn(self, stack: ItemStack, mouse: tuple[float, float]) -> bool:
        """Whether a stack hovered at `mouse` is a piece of armor on the body.

        Returns:
            bool: True if it is in an armor slot.

        """
        slot = self.armor_layout.slot_at(mouse, hotbar_only=False)
        return slot is not None and self.world.inventory.armor[slot] is stack

    def hovered_slot_rect(self, mouse: tuple[float, float]) -> Rect | None:
        """Find where the slot under the mouse is, for its tooltip to keep off.

        Returns:
            Rect | None: The inside of the slot of the open inventory, the
            chest, the crafting grid, the armor, the recipe book (or an
            ingredient of its details) or the palette that `hovered_stack`
            describes; the result slot's rectangle over it; `None`
            elsewhere.

        """
        if not self.inventory_open:
            return None
        layouts: list[InventoryLayout | None] = [
            self.inventory_layout,
            self.armor_layout,
            *(book.grid for book in (self.book, self.furnace_book)),
            self.palette.grid if self._palette_at(mouse) else None,
        ]
        if self.world.chest is not None:
            layouts.insert(0, self.chest_layout)
        for layout in layouts:
            slot = (
                None
                if layout is None
                else layout.slot_at(mouse, hotbar_only=False)
            )
            if layout is not None and slot is not None:
                return layout.slot_rect(slot)
        for book in (self.book, self.furnace_book):
            need = book.need_at(mouse)
            if need is not None:
                return need[1]
        crafting = self.crafting_layout
        slot = crafting.slot_at(mouse)
        if slot is not None:
            return crafting.slot_rect(slot)
        return crafting.result_rect if crafting.on_result(mouse) else None

    def _draw_notice(self, area: Rect, rows: int = 1) -> None:
        """Draw the notice in `area`, on up to `rows` lines."""
        app = self.app
        fade = min(1.0, self.notice_ticks / app.tick_rate)
        size = self._notice_size
        shown = self._notice_lines(area.w, rows)
        style = TextStyle(size=size, color=rgba(app.ui.color("accent"), fade))
        step = app.text.measure("Mg", size)[1]
        # A dark plate keeps the accent colour readable over a bright sky.
        widest = max(shown, key=lambda line: app.text.measure(line, size)[0])
        plate = plate_rect(app.text, widest, (area.x, area.y), style, app.ui)
        app.batch.shape(
            (plate.x, plate.y, plate.w, plate.h + step * (len(shown) - 1)),
            (0.0, 0.0, 0.0, PLATE_ALPHA * fade),
            radius=app.ui.px(PANEL_RADIUS) / 2,
        )
        for number, line in enumerate(shown):
            app.text.draw_shadowed(
                app.batch, line, (area.x, area.y + number * step), style
            )

    def _clock_line(self) -> str:
        rate = self.app.tick_rate
        day_ticks = DAY_SECONDS * rate
        hours = phase(self.world.clock, rate) * 24
        day = self.world.clock // day_ticks + 1
        return f"time {int(hours):02d}:{int(hours % 1 * 60):02d}, day {day}"

    def debug_lines(self) -> list[str]:
        """Technical information shown with F3.

        Returns:
            list[str]: The lines.

        """
        app = self.app
        world = self.world
        lines = [f"{app.fps:.0f} fps, {app.frame_draw_calls} draw calls"]
        player = self.player
        if player is not None:
            body = player.body
            size = self.tile_size
            tile_x, tile_y = (int(v // size) for v in body.center)
            lines += [
                f"player {body.x:.1f}, {body.y:.1f}",
                (
                    f"tile {tile_x}, {tile_y}, "
                    f"chunk {tile_x >> CHUNK_SHIFT}, {tile_y >> CHUNK_SHIFT}"
                ),
                f"velocity {body.vx:.2f}, {body.vy:.2f}",
                self._biome_line(tile_x),
            ]
        lines += [
            (
                f"{len(world.tilemap)} tiles, "
                f"{len(world.ambience.particles)} particles, "
                f"{_count(len(world.floating_items), "item")}"
            ),
            f"wind {world.ambience.wind.strength:+.2f}",
            self._clock_line(),
            _count(len(world.mobs), "creature"),
            (
                f"{world.difficulty.label} difficulty, cheats "
                f"{"on" if world.cheats else "off"}"
            ),
            f"{world.server_name}: {_count(len(world.players), "player")}",
            (
                f"{len(world.pending)} inputs ahead of the server "
                f"(~{len(world.pending) * 1000 // app.tick_rate} ms), "
                f"{world.corrections} corrections"
            ),
            (
                f"ping {self._ping_text()}, "
                f"{len(self.session.snapshots.queue)} snapshots held "
                f"(aim {self.session.snapshots.target}), "
                f"{self.session.snapshots.late} late"
            ),
        ]
        if self.lan_address is not None:
            lines.append(f"open to LAN at {self.lan_address}")
        return lines

    def _biome_line(self, column: int) -> str:
        """Name the biome the player stands in, for F3.

        The host's server knows it from the world's terrain. A client of
        another host does not, so it names the biome the ground in view
        suggests, as the sky's colour does.

        Returns:
            str: The line.

        """
        terrain = (
            None if self.server is None else self.server.game.tilemap.terrain
        )
        if terrain is not None:
            return f"biome {terrain.biome_names(np.array([column]))[0]}"
        weights = self.renderer.biome_sky.weights
        if not weights:
            return "biome unknown"
        name = max(weights, key=lambda n: weights[n])
        return f"biome {name}? (judged from the ground in view)"

    def _ping_text(self) -> str:
        ping = self.session.ping_meter.ping
        return "unknown" if ping is None else f"{ping:.0f} ms"

    def _debug_spec(self) -> DebugSpec | None:
        """Measure the F3 lines, if they are on.

        Returns:
            DebugSpec | None: Their size, or `None` while F3 is off.

        """
        if not self.debug:
            return None
        text = self.app.text
        self._debug_text = self.debug_lines()
        sizes = [text.measure(line, DEBUG_SIZE) for line in self._debug_text]
        return DebugSpec(
            width=max((w for w, _ in sizes), default=0),
            lines=len(sizes),
            pitch=max((h for _, h in sizes), default=0) + DEBUG_GAP,
            plate=DEBUG_PLATE,
        )

    def _draw_debug(self, area: Rect, lines: int) -> None:
        """Draw the first `lines` F3 lines in `area`, bottom right.

        A translucent dark plate and a shadow keep them readable over a
        bright day sky.
        """
        app = self.app
        color = rgba(app.ui.color("text"))
        app.batch.shape(
            (area.x, area.y, area.w, area.h),
            (0.0, 0.0, 0.0, DEBUG_PLATE_ALPHA),
            radius=DEBUG_PLATE,
        )
        y = area.y + DEBUG_PLATE
        room = area.w - 2 * DEBUG_PLATE
        pitch = (area.h - 2 * DEBUG_PLATE) / max(1, lines)
        for line in self._debug_text[:lines]:
            shown = app.text.fit(line, DEBUG_SIZE, room)
            w, _ = app.text.measure(shown, DEBUG_SIZE)
            app.text.draw_shadowed(
                app.batch,
                shown,
                (area.right - DEBUG_PLATE - w, y),
                TextStyle(size=DEBUG_SIZE, color=color),
            )
            y += pitch
