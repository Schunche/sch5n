# Copyright (c) 2026 Schunche
"""The authoritative game server.

The server owns the world. Every tick it applies an input of each
connected player, advances the game and sends every client a snapshot.
Clients connect in memory (the player hosting a single player game) or
over TCP. It imports nothing that needs a window, so it runs headless.
"""

from __future__ import annotations

import difflib
import time
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import cached_property
from itertools import islice
from typing import TYPE_CHECKING, Protocol

import numpy as np

from sch5n.game.chat import (
    CHAT_HISTORY,
    TYPING_BURST,
    TYPING_EXPIRE_TICKS,
    TYPING_MIN_GAP,
    ChatKind,
    RateLimit,
    sanitize,
)
from sch5n.game.commands import (
    ALIASES,
    DAY_TICKS,
    MAX_TIME_SPEED,
    PLACES,
    TIMES,
    needs_cheats,
    quoted,
    run_command,
    usage,
)
from sch5n.game.config import MAX_NAME_LENGTH, MAX_PLAYERS, Difficulty
from sch5n.game.crafting import craft, craft_all, fill_recipe
from sch5n.game.daylight import DAY_SECONDS, phase
from sch5n.game.effects import (
    MAX_EFFECT_SECONDS,
    POTION_SECONDS,
    EffectKind,
    format_duration,
)
from sch5n.game.inventory import MAX_CRAFTING_SIDE, ItemStack
from sch5n.game.mobs import KINDS as MOB_KINDS
from sch5n.game.session import (
    DEFAULT_VIEW,
    SPAWN_SHIELD_TICKS,
    Game,
    GameSetup,
    TickInput,
    longest_use_wait,
    teleport,
)
from sch5n.game.smelting import FUEL, INPUT, click_slot, fill_furnace
from sch5n.game.weather import KINDS, rain_amount
from sch5n.game.worldmap import (
    PING_BURST,
    PING_REFILL_TICKS,
    WAYPOINT_BURST,
    WAYPOINT_REFILL_TICKS,
    Bucket,
    Waypoint,
    clean_waypoint_name,
    view_area,
    with_waypoint,
)
from sch5n.log.logger import LOGGER
from sch5n.net.connection import Listener, SocketConnection, local_pair
from sch5n.net.protocol import (
    MAX_CLIENT_FRAME,
    MAX_SNAPSHOT_CHUNKS,
    MAX_SNAPSHOT_SMALL,
    MAX_SNAPSHOT_THINGS,
    MAX_SNAPSHOT_TILES,
    PROTOCOL_VERSION,
    AchievementState,
    ChatMessage,
    ChatSend,
    ChestClick,
    ChestClose,
    ChestFill,
    ChestOpen,
    ChestState,
    DeathState,
    EffectState,
    Goodbye,
    Hello,
    HookInfo,
    InputMessage,
    InventoryAction,
    InventoryMessage,
    InventoryState,
    ItemState,
    LeaveBed,
    MapPing,
    MapPingEvent,
    MapState,
    MobState,
    PlayerState,
    ProjectileState,
    PuddleState,
    Reject,
    SeenState,
    SignEdit,
    SignWrite,
    Snapshot,
    StackState,
    SwingState,
    TypingState,
    WaypointRemove,
    WaypointSet,
    Welcome,
    content_fingerprint,
    decode_client_message,
    encode_chunks,
)
from sch5n.plural import counted
from sch5n.world.bans import BanList, fold
from sch5n.world.biomes import BIOMES
from sch5n.world.chatlog import COMMAND, append_line, read_recent
from sch5n.world.save import WorldSnapshot, snapshot_world
from sch5n.world.saver import BackgroundSaver
lazy from sch5n.net.discovery import Announcer

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.game.death import Death
    from sch5n.game.inventory import Inventory, Slot
    from sch5n.game.mobs import PetState
    from sch5n.game.player import Player
    from sch5n.game.smelting import Furnace
    from sch5n.net.connection import Connection, LocalConnection
    from sch5n.net.protocol import ClientMessage, ServerMessage
    from sch5n.world.tilemap import TileMap

    type ServerSide = Connection[ServerMessage, ClientMessage]
    type ClientSide = Connection[ClientMessage, ServerMessage]

SEND_REACH_X = 128 * 32
"""Most pixels left and right of a player within which creatures, items
and projectiles are sent to it: the widest view, a 4K screen zoomed out.
Closer for smaller views, see `send_reach`."""
SEND_REACH_Y = 72 * 32
"""Pixels up and down, likewise."""
SEND_TILE = 32
"""Pixels in a tile, for the reaches below."""
WIRE_DECIMALS = 2
"""Decimals of the places and speeds of creatures, items, arrows and other
players on the wire. A hundredth of a pixel is far below what a screen shows,
and the digits float noise leaves behind (`515.7000000000013`) cost the
stream most of what a crowded snapshot weighs."""
SEND_MARGIN = 12 * 32
"""Pixels beyond the edge of a player's view within which things are still
sent, so they do not pop in at the edge."""


class _Placed(Protocol):
    @property
    def x(self) -> float: ...
    @property
    def y(self) -> float: ...


MAX_RAIN_LOOKAHEAD = 10
"""Days `/weather` looks ahead."""
CHEATS_OFF = (
    "Cheats are off in this world. They are chosen when a world is created."
)
"""What a cheat command answers in a world without cheats."""
MAX_GIVE = 1024
"""Most items one `/give` hands over."""
WEATHER_WORDS = {
    "clear": "clear",
    "cloudy": "cloudy",
    "rain": "rainy",
    "storm": "stormy",
    "fog": "foggy",
    "snow": "snowy",
}
"""How each kind of weather reads in "The weather is ...", as it is typed in
`/weather`: the sky is "rainy", not "rain"."""
MAX_TIME_SKIP = DAY_TICKS * 1000
"""Most ticks one `/time add` moves the clock, either way."""
MAX_CLOCK = DAY_TICKS * 10**9
"""Latest clock a saved world may come back at: a number too big for the
day and night to be worked out would stop every tick."""
MAX_HANDSHAKES = 64
"""Connections that may be waiting to say hello at once; more are turned
away, so sockets that never speak cannot fill the server."""
HELLO_TIMEOUT_TICKS = 600
"""Clients that do not say hello within this many ticks are dropped."""
IDLE_TIMEOUT_TICKS = 1800
"""Players whose client sends nothing for this many ticks are dropped. A
client sends input every tick, so silence means the connection died
without a goodbye, as when a laptop loses its network."""
WORLD_GRACE_TICKS = 180
"""Ticks a joined player may go without a single input before the body is
kept safe, for a client that is still getting a big world."""
CONSOLE_USAGE = {
    **{
        name: usage(name).removeprefix("/")
        for name in (
            "kick",
            "ban",
            "unban",
            "banlist",
            "mute",
            "unmute",
        )
    },
    "say": "say <text>",
    "players": "players",
    "difficulty": usage("difficulty").removeprefix("/"),
}
"""The commands of the dedicated server's console and how they are typed."""
CONSOLE_HELP = "Commands (Ctrl+C stops the server and saves the world):"
CONSOLE_HINT = "Type help for the commands; Ctrl+C stops the server and saves."
MAX_REASON_LENGTH = 80
"""Longest reason given for a kick or a ban, in characters."""
PLACE_EVERY = 30
"""Ticks between looks at which biome and depth each player is in."""
MESSAGES_PER_TICK = 30
"""Messages a client may send on average each tick, over twenty times what
one sends (an input a tick and now and then another)."""
MESSAGE_BURST = 6000
"""Messages a client may have saved up, a hundred seconds of the average
above. A server that stalls for a big save, or a client whose network did,
gets every input sent meanwhile at once: more than `MAX_QUEUED_INPUTS`, and
nobody is kicked for it. A client sending more than the average for longer
than that is flooding."""
INPUT_BACKLOG = 4
"""With more inputs than this waiting, two are used per tick."""
MAX_QUEUED_INPUTS = 120
"""Older inputs beyond this are dropped; the client gets corrected."""
SERVER_SETUP = GameSetup(host_player=False)
GUARD_LOGGER = LOGGER.getChild("guard")
"""Where the failures are logged that cost a client its place instead of
stopping the server. The tests treat anything logged here as a failure."""


class Acceptor(Protocol):
    """A way for players to connect besides TCP, like Steam."""

    def accept(self) -> list[ServerSide]:
        """Take the players that connected since the last call."""
        ...

    def close(self) -> None:
        """Accept nobody new."""
        ...


def _change_hotbar(inventory: Inventory, message: InventoryMessage) -> None:
    """Select or scroll the hotbar as a message asks."""
    if message.action is InventoryAction.SELECT:
        inventory.select(message.index)
    else:
        inventory.scroll(message.index)


@dataclass(slots=True)
class _Client:
    """A connection and, once joined, its player."""

    connection: ServerSide
    connected_at: int
    """Server tick of the connection."""
    silent: int = 0
    """Ticks since a message of the client last arrived."""
    allowance: int = MESSAGE_BURST
    """Messages the client may still send in one tick; see
    `MESSAGE_BURST`."""
    player_id: int | None = None
    name: str = ""
    local: bool = False
    """Whether the client runs in this process: the host's own."""
    steam_id: int | None = None
    """The player's Steam id when Steam vouches for it: through a Steam
    connection, or the host's own client saying so."""
    inputs: deque[InputMessage] = field(default_factory=deque)
    """Inputs not applied yet, oldest first."""
    received: int = -1
    """`seq` of the newest input received."""
    hotbar_waits: deque[tuple[int, InventoryMessage]] = field(
        default_factory=deque
    )
    """Hotbar changes that wait for the inputs sent before them, each with
    the `seq` of the last of those."""
    ack: int | None = None
    """`seq` of the newest input applied."""
    sent_damage: dict[tuple[int, int], float] = field(default_factory=dict)
    """The cracks the client has been told of, by tile."""
    sent_inventory: tuple[object, ...] | None = None
    """What `inventory_key` said of the inventory last sent."""
    chest: tuple[int, int] | None = None
    """Tile of the storage block the player has open."""
    sent_chest: ChestState | None = None
    muted: bool = False
    chat_limit: RateLimit = field(default_factory=RateLimit)
    chat_warned: bool = False
    """Whether the player was told to slow down since a message last got
    through: once is enough, more lines would only fill their chat."""
    ping_limit: Bucket = field(
        default_factory=lambda: Bucket(PING_BURST, PING_REFILL_TICKS)
    )
    """Limits the map pings the player places."""
    waypoint_limit: Bucket = field(
        default_factory=lambda: Bucket(WAYPOINT_BURST, WAYPOINT_REFILL_TICKS)
    )
    """Limits how fast the player changes waypoints."""
    typing_limit: Bucket = field(
        default_factory=lambda: Bucket(TYPING_BURST, TYPING_MIN_GAP)
    )
    """Limits how fast the player says they start and stop typing."""
    typing_left: int = 0
    """Ticks until the player stops showing as typing unless they say so
    again."""
    sent_marks: MapState | None = None
    """What the map was last told, without the explored land."""
    explored_at: tuple[int, int, int, int] | None = None
    """Tile area last marked as seen, so standing still costs nothing."""
    ended: bool = False
    """The client left, or the server sent it away."""
    ping: int | None = None
    """Round trip the client last reported, in milliseconds."""
    record: Callable[[str], None] | None = None
    """Writes what the server tells this client to the chat log."""


def _reject(client: _Client, reason: str, name: str = "") -> None:
    address = client.connection.address
    who = f"{name} ({address})" if name else address
    LOGGER.info("Rejected %s: %s", who, reason)
    client.ended = True
    client.connection.send(Reject(reason=reason))
    client.connection.close(reason)


def _seconds(stamp: str) -> int:
    """Read a time of the chat log.

    Returns:
        int: Seconds since 1970, zero if the text is no time.

    """
    try:
        return int(datetime.fromisoformat(stamp).timestamp())
    except ValueError:
        return 0


def _count(word: str) -> int | None:
    """Read a whole number typed in chat.

    Returns:
        int | None: The number, `None` if the word is not made of digits
        (a superscript two looks like one to `str.isdigit` but is no
        number) or has too many to read.

    """
    if not word.isdecimal():
        return None
    try:
        return int(word)
    except ValueError:
        return None


def _not_a_number(text: str, wanted: str) -> str:
    """Tell that a number was missing or was not one.

    Returns:
        str: The reply, ending with how to use the command.

    """
    if not text:
        return f"Add a number. Use {wanted}."
    return f"{quoted(text)} is not a number. Use {wanted}."


def _unknown_player(words: str, wanted: str) -> str:
    """Tell that no player here goes by the name a command was given.

    Returns:
        str: The reply, ending with how to use the command.

    """
    if not words:
        return f"Name a player first. Use {wanted}."
    return (
        f"Nobody is called {quoted(words.split(maxsplit=1)[0])}. Use {wanted}."
    )


def _unexpected(words: str, wanted: str) -> str:
    """Tell that a command was given more than it takes.

    Returns:
        str: The reply, ending with how to use the command.

    """
    return f"Unexpected {quoted(words)}. Use {wanted}."


def _loggable(text: str) -> str:
    """Take what is private out of a command line before it is kept.

    The chat log is read back to everyone who joins, and the server log is
    read by whoever runs the server, so a whisper is kept as the bare
    command, without who it went to or what it said.

    Returns:
        str: The line to keep.

    """
    word = text.removeprefix("/").split(" ", maxsplit=1)[0].lower()
    if ALIASES.get(word, word) == "msg":
        return f"/{word}"
    return text


def _tell(client: _Client, text: str) -> None:
    if client.record is not None:
        client.record(text)
    client.connection.send(ChatMessage(kind=ChatKind.SYSTEM, text=text))


def _kick(client: _Client, reason: str) -> None:
    LOGGER.info("Kicking %s: %s", client.name or "a client", reason)
    client.ended = True
    client.connection.send(Goodbye(reason=reason))
    client.connection.close(reason)


def _sent_away(verb: str, actor: str, reason: str) -> str:
    """Say who sent a player away, and why, for the one sent.

    Returns:
        str: Like `Kicked by the host: griefing`.

    """
    by = "the host" if actor else "the server"
    reason = sanitize(reason, MAX_REASON_LENGTH)
    return f"{verb} by {by}" + (f": {reason}" if reason else "")


def _stack_state(slot: Slot) -> StackState | None:
    if slot is None:
        return None
    return StackState(item=slot.item.name, amount=slot.amount, wear=slot.wear)


def _click_grid(inventory: Inventory, message: InventoryMessage) -> None:
    """Click a slot of the crafting grid.

    A click beyond the grid is ignored: the grid shrank while the click was
    on its way.
    """
    if message.index >= len(inventory.crafting):
        return
    if message.action is InventoryAction.CRAFTING_LEFT_CLICK:
        inventory.left_click(message.index, crafting=True)
    else:
        inventory.right_click(message.index, crafting=True)


def _arrange(
    inventory: Inventory,
    message: InventoryMessage,
    content: Content,
    *,
    creative: bool,
) -> None:
    """Move many items at once. Slots that no longer exist are ignored.

    Only creative games have a trash slot; survival has the trash can.
    """
    match message.action:
        case InventoryAction.CRAFT:
            craft(inventory, content)
        case InventoryAction.CRAFT_ALL:
            craft_all(inventory, content)
        case InventoryAction.STOW_CRAFTING:
            inventory.stow_crafting(message.index)
        case InventoryAction.GATHER:
            inventory.gather(message.index)
        case InventoryAction.TRASH:
            if creative:
                inventory.cursor = None  # destroyed for good
        case InventoryAction.FILL_RECIPE | InventoryAction.FILL_RECIPE_ALL:
            fill_recipe(
                inventory,
                content,
                message.index,
                maximum=message.action is InventoryAction.FILL_RECIPE_ALL,
            )
        case _:
            single = message.action is InventoryAction.SPREAD_SINGLE
            inventory.spread(message.slots, single=single)


def _near[T: _Placed](
    x: float, y: float, reach: tuple[float, float], things: Sequence[T]
) -> list[T]:
    return [
        thing
        for thing in things
        if abs(thing.x - x) <= reach[0] and abs(thing.y - y) <= reach[1]
    ]


def crack_changes(
    sent: dict[tuple[int, int], float], now: list[tuple[int, int, float]]
) -> list[tuple[int, int, float]]:
    """Find what a client must be told about cracks, and note it was told.

    Args:
        sent: The cracks the client knows, replaced by `now`.
        now: Every crack the client should see.

    Returns:
        list: The cracks that are new or worse, and `(x, y, 0.0)` for each
        one the client knows that is gone or out of its sight.

    """
    if not sent and not now:
        return []
    changes = [(x, y, left) for x, y, left in now if sent.get((x, y)) != left]
    here = {(x, y) for x, y, _ in now}
    changes.extend((x, y, 0.0) for x, y in sent if (x, y) not in here)
    sent.clear()
    sent.update({(x, y): left for x, y, left in now})
    return changes


def send_reach(view: tuple[int, int]) -> tuple[float, float]:
    """How far from a player things are sent, for its view size.

    Returns:
        tuple: Pixels left and right, and up and down: half the view and
        a margin, at most `SEND_REACH_X` and `SEND_REACH_Y`.

    """
    margin = SEND_MARGIN
    return (
        min(SEND_REACH_X, view[0] / 2 + margin),
        min(SEND_REACH_Y, view[1] / 2 + margin),
    )


def nearby(
    snapshot: Snapshot,
    x: float,
    y: float,
    reach: tuple[float, float],
    tile_size: int = SEND_TILE,
) -> Snapshot:
    """Leave out what is beyond `reach` of `x`, `y`, in pixels.

    That is creatures, items, projectiles and puddles, and the cracks of
    tiles that were hurt but never finished: they stay in the world for
    good, so telling them all to everyone every tick would grow without end.

    Bosses are always sent: their health bar shows from anywhere. So are
    the deaths of players, who are back at spawn by then: the one who died
    watches its own fall, and there are few.

    Returns:
        Snapshot: What a player standing there gets.

    """
    return snapshot.model_copy(
        update={
            "mobs": [
                mob
                for mob in snapshot.mobs
                if MOB_KINDS[mob.kind].boss or _near(x, y, reach, [mob])
            ],
            "items": _near(x, y, reach, snapshot.items),
            "projectiles": _near(x, y, reach, snapshot.projectiles),
            "damage": [
                crack
                for crack in snapshot.damage
                if abs((crack[0] + 0.5) * tile_size - x) <= reach[0]
                and abs((crack[1] + 0.5) * tile_size - y) <= reach[1]
            ],
            "puddles": _near(x, y, reach, snapshot.puddles),
            "deaths": [
                death
                for death in snapshot.deaths
                if death.player is not None or _near(x, y, reach, [death])
            ],
        }
    )


def death_state(death: Death) -> DeathState:
    """Describe a death for the clients.

    Returns:
        DeathState: The message part.

    """
    return DeathState(
        kind=death.kind,
        x=death.x,
        y=death.y,
        w=death.w,
        h=death.h,
        facing_left=death.facing_left,
        baby=death.baby,
        mob=death.mob,
        player=death.player,
    )


def _stack_key(slot: Slot) -> tuple[str, int, int] | None:
    return None if slot is None else (slot.item.name, slot.amount, slot.wear)


def inventory_key(inventory: Inventory) -> tuple[object, ...]:
    """Boil an inventory down to what `inventory_state` would say of it.

    Building the message for every player every tick only to find it equal
    to the last one costs far more than comparing these.

    Returns:
        tuple: Equal for two moments exactly when their states are equal.

    """
    return (
        tuple(_stack_key(slot) for slot in inventory),
        _stack_key(inventory.cursor),
        inventory.selected,
        tuple(_stack_key(slot) for slot in inventory.crafting),
        tuple(_stack_key(slot) for slot in inventory.armor),
        frozenset(inventory.stations),
    )


def inventory_state(inventory: Inventory) -> InventoryState:
    """Describe an inventory for its owner.

    Returns:
        InventoryState: The message.

    """
    return InventoryState(
        slots=[_stack_state(slot) for slot in inventory],
        cursor=_stack_state(inventory.cursor),
        selected=inventory.selected,
        crafting=[_stack_state(slot) for slot in inventory.crafting],
        armor=[_stack_state(slot) for slot in inventory.armor],
        stations=sorted(inventory.stations),
    )


def _rounded(value: float) -> float:
    return round(value, WIRE_DECIMALS)


def for_others(state: PlayerState) -> PlayerState:
    """Shorten the numbers of a player for the other players to see.

    The player itself gets them exactly: its client replays its inputs from
    them and must land where the server does.

    Returns:
        PlayerState: The state with places and speeds rounded.

    """
    return state.model_copy(
        update={
            "x": _rounded(state.x),
            "y": _rounded(state.y),
            "vx": _rounded(state.vx),
            "vy": _rounded(state.vy),
        }
    )


def player_state(  # ruff: ignore[too-many-arguments]
    player_id: int,
    player: Player,
    ping: int | None = None,
    place: tuple[str, bool] = ("", False),
    *,
    host: bool = False,
    steam_id: int | None = None,
    use_cap: int | None = None,
) -> PlayerState:
    """Describe a player for everyone.

    `place` is the biome and whether the player is deep underground, `host`
    whether the player hosts the game, `steam_id` the Steam id Steam vouches
    for. `use_cap` is the longest wait the ticks since the player last used
    an item are compared with (see `longest_use_wait`): a player who stood
    still for minutes is told no more than that, so the number does not
    change, and cost bytes, in every snapshot.

    Returns:
        PlayerState: The description.

    """
    body = player.body
    swing = player.swing
    hook = player.hook
    return PlayerState(
        id=player_id,
        ping=ping,
        name=player.name,
        x=body.x,
        y=body.y,
        vx=body.vx,
        vy=body.vy,
        facing_left=player.facing_left,
        action=player.action.value,
        swing=None
        if swing is None
        else SwingState(
            item=None if swing.item is None else swing.item.name,
            age=swing.age,
            duration=swing.duration,
            style=swing.style,
            punch=swing.punch,
        ),
        jumps=player.jumps,
        air_time=player.air_time,
        jump_hold=player.jump_hold,
        jump_speed=player.jump_speed,
        jump_buffer=player.jump_buffer,
        hurt_cooldown=player.hurt_cooldown,
        typing=player.typing,
        biome=place[0],
        cave=place[1],
        host=host,
        steam_id=steam_id,
        wall_slide=player.wall_slide,
        sleeping=player.sleeping,
        use_cooldown=player.use_cooldown
        if use_cap is None
        else min(player.use_cooldown, use_cap),
        health=player.vitals.health,
        hunger=player.vitals.hunger,
        effects=[
            EffectState(kind=e.kind.value, ticks=e.ticks, strength=e.strength)
            for e in player.vitals.effects
        ],
        deaths=player.deaths,
        hook=None
        if hook is None
        else HookInfo(
            x=hook.x,
            y=hook.y,
            state=hook.state.value,
            vx=hook.vx,
            vy=hook.vy,
            left=hook.left,
            tile=hook.tile,
        ),
    )


class Server:
    """Runs a game for any number of clients. Call `step` every tick."""

    _echo: Callable[[str], None] | None = None
    """Hears what the server announces while the console runs a command, so
    the operator sees it too."""

    def __init__(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
        self,
        content: Content,
        tilemap: TileMap,
        setup: GameSetup = SERVER_SETUP,
        name: str = "sch5n server",
        inventories: dict[str, Inventory] | None = None,
        chests: dict[tuple[int, int], Inventory] | None = None,
        clock: int = 0,
        slime_kills: int = 0,
        boss_day: int = -1,
        boss_counts: dict[str, int] | None = None,
        pets: list[PetState] | None = None,
        signs: dict[tuple[int, int], str] | None = None,
        rally: tuple[int, int] | None = None,
        furnaces: dict[tuple[int, int], Furnace] | None = None,
    ) -> None:
        """Start the game. Nobody can join over the network until `listen`.

        `setup.host_player` is ignored: every player joins as a client.
        Players named in `inventories`, from a saved world, get theirs back
        when they join.
        """
        self.content = content
        self.name = name
        self.max_players = MAX_PLAYERS
        """Players admitted; later ones are told the server is full."""
        tilemap.changes = []
        tilemap.wall_changes = []
        tilemap.fresh = []
        self.game = Game(
            content,
            tilemap,
            replace(setup, host_player=False),
        )
        if inventories:
            self.game.restore_inventories(inventories)
        if chests:
            self.game.chests.update(chests)
        # A clock before day 1 comes from `/time add` of versions that let it
        # run back; one past the limit from a damaged file.
        self.game.time_offset = max(0, min(clock, MAX_CLOCK))
        self.game.slime_kills = slime_kills
        self.game.boss_day = boss_day
        self.game.boss_counts = dict(boss_counts or {})
        self.game.rally = rally
        self.game.restore_pets(pets or [])
        if signs:
            self.game.signs.update(signs)
        self.game.restore_furnaces(furnaces or {})
        self.fingerprint = content_fingerprint(content)
        self.clients: list[_Client] = []
        self.host = ""
        """Name of the player who may kick and mute, empty for nobody."""
        self._places: dict[int, tuple[int, tuple[str, bool]]] = {}
        """Where each player was last looked up, and when."""
        self.chat_log: deque[ChatMessage] = deque(maxlen=CHAT_HISTORY)
        """Everything said lately, oldest first. New players get it."""
        self._unsaved_chat: list[tuple[str, str, str]] = []
        """Chat lines not written yet: they go to the log on saving."""
        self.chat_path: Path | None = None
        """File every chat line is appended to, `None` to keep none."""
        self.listener: Listener | None = None
        self.announcer: Announcer | None = None
        self.acceptors: list[Acceptor] = []
        self.friends_open = True
        """Whether Steam friends may join, saved with the world."""
        self.saved_mode = setup.mode
        """Mode written to the save: the world's own, which a command line
        option playing it in another mode does not change."""
        self.bans = BanList()
        """Names that may not join. See `attach_bans`."""
        self.whitelist: frozenset[str] = frozenset()
        """Folded names that may join, empty to let everybody in."""
        self.motd = ""
        """Shown in chat to each player who joins; `\n` starts a new line."""
        self._announced = (0, 0)
        """Player counts the network was last told."""
        """Other ways in, like Steam. See `add_acceptor`."""

    @cached_property
    def _use_cap(self) -> int:
        """Ticks since the last use that players are told exactly, no more."""
        return longest_use_wait(self.content)

    @property
    def port(self) -> int | None:
        """TCP port, `None` while not listening."""
        return None if self.listener is None else self.listener.port

    @property
    def player_count(self) -> int:
        """Players in the game."""
        return len(self.game.players)

    def listen(
        self, host: str = "", port: int = 0, *, announce: bool = True
    ) -> int:
        """Accept players over the network, and announce the game.

        Raises `OSError` when the port is taken or the address invalid.

        Args:
            host: Interface address; empty for every interface.
            port: TCP port; 0 picks a free one.
            announce: Make the game visible on the local network.

        Returns:
            int: The port listened on.

        """
        if self.listener is not None:
            return self.listener.port
        self.listener = Listener(host, port)
        LOGGER.info("%s listening on port %s", self.name, self.listener.port)
        if announce:
            self._announced = (self.player_count, self.max_players)
            self.announcer = Announcer(
                self.name, self.listener.port, *self._announced
            )
        return self.listener.port

    def attach_bans(self, path: Path) -> None:
        """Keep the bans in a file, next to the saved world.

        Bans are saved as soon as they change, not with the world.
        """
        self.bans = BanList(path)

    def set_whitelist(self, names: Sequence[str]) -> None:
        """Let only these players join. No names lets everybody in."""
        self.whitelist = frozenset(fold(name) for name in names if fold(name))

    def add_acceptor(self, acceptor: Acceptor) -> None:
        """Accept players through `acceptor` too, until `stop_listening`."""
        self.acceptors.append(acceptor)

    def connect_local(self) -> ClientSide:
        """Connect a client in memory, like the host of a single player game.

        Returns:
            ClientSide: The client's end of the connection.

        """
        ends: tuple[
            LocalConnection[ClientMessage, ServerMessage],
            LocalConnection[ServerMessage, ClientMessage],
        ] = local_pair()
        client_end, server_end = ends
        self.clients.append(
            _Client(
                server_end,
                self.game.ticks,
                local=True,
                record=self._record_reply,
            )
        )
        return client_end

    def _handshakes(self) -> int:
        """Count the connections that have not said hello yet.

        Returns:
            int: How many there are.

        """
        return sum(1 for c in self.clients if c.player_id is None)

    def _accept(self) -> None:
        while (
            self.listener is not None
            and (sock := self.listener.accept()) is not None
        ):
            if self._handshakes() >= MAX_HANDSHAKES:
                LOGGER.info("Too many connections waiting; turned one away")
                sock.close()
                continue
            connection: ServerSide = SocketConnection(
                sock, decode_client_message, MAX_CLIENT_FRAME
            )
            LOGGER.info("Connection from %s", connection.address)
            self.clients.append(
                _Client(connection, self.game.ticks, record=self._record_reply)
            )
        for acceptor in self.acceptors:
            for connection in acceptor.accept():
                self.clients.append(
                    _Client(
                        connection, self.game.ticks, record=self._record_reply
                    )
                )

    def _unique_name(self, wanted: str) -> str:
        name = sanitize(wanted, MAX_NAME_LENGTH) or "Player"
        # Names differing in case alone would be told apart by nobody, and
        # a command on one (`kick alice`) would hit the other.
        taken = {fold(c.name) for c in self.clients if c.player_id is not None}
        candidate, number = name, 2
        while fold(candidate) in taken:
            suffix = f" {number}"
            candidate = name[: MAX_NAME_LENGTH - len(suffix)] + suffix
            number += 1
        return candidate

    def _hello(self, client: _Client, hello: Hello) -> None:
        if hello.protocol != PROTOCOL_VERSION:
            newer = hello.protocol < PROTOCOL_VERSION
            _reject(
                client,
                "This server runs "
                + ("a newer" if newer else "an older")
                + " version of the game (network version "
                f"{PROTOCOL_VERSION}, yours is {hello.protocol}). "
                + (
                    "Update your game to join."
                    if newer
                    else "Ask the host to update, or use the same version."
                ),
            )
            return
        if hello.content != self.fingerprint:
            _reject(
                client,
                "The server has different blocks or items than you. "
                "Everyone needs the same game data.",
            )
            return
        wanted = sanitize(hello.name, MAX_NAME_LENGTH) or "Player"
        refusal = self._refusal(wanted)
        if refusal:
            _reject(client, refusal, wanted)
            return
        client.name = self._unique_name(wanted)
        client.steam_id = client.connection.steam_peer or (
            hello.steam_id if client.local else None
        )
        client.player_id = self.game.add_player(client.name)
        # Both sides speak this protocol now, so the rest is compressed.
        client.connection.compress()
        client.connection.send(
            Welcome(
                player_id=client.player_id,
                server_name=self.name,
                chunks=encode_chunks(self.game.tilemap),
                horizon=self.game.horizon,
                surface=self.game.surface,
                signs=[
                    (*tile, text)
                    for tile, text in self.game.sign_texts().items()
                ],
                mode=self.game.setup.mode,
                floor=self.game.tilemap.floor,
                difficulty=self.game.difficulty,
                cheats=self.game.setup.cheats,
            )
        )
        LOGGER.info(
            "%s joined from %s (%d/%d online)",
            client.name,
            client.connection.address,
            self.player_count,
            self.max_players,
        )
        client.connection.send(self._achievement_state(client))
        self._send_seen(client)
        self._send_map(client, first=True)
        for line in self.chat_log:
            client.connection.send(line)
        self.broadcast(ChatMessage(kind=ChatKind.JOIN, sender=client.name))
        if client.name != wanted:
            _tell(
                client,
                f"{quoted(wanted)} is taken, so you are called {client.name}.",
            )
        for line in self.motd.split("\n"):
            if text := sanitize(line):
                client.connection.send(
                    ChatMessage(kind=ChatKind.SYSTEM, text=text)
                )

    def _refusal(self, name: str) -> str:
        """Check whether a player may join.

        The host of a game is never refused.

        Returns:
            str: Why the player may not, empty if they may.

        """
        if self.host and fold(name) == fold(self.host):
            return ""
        ban = self.bans.get(name)
        if ban is not None:
            suffix = f": {ban.reason}" if ban.reason else "."
            return f"You are banned from this server{suffix}"
        if self.whitelist and fold(name) not in self.whitelist:
            return (
                "You are not on this server's whitelist. "
                "Ask the host to add your name."
            )
        if self.player_count >= self.max_players:
            return "The server is full. Try again later."
        return ""

    def _achievement_state(
        self, client: _Client, fresh: Sequence[str] = ()
    ) -> AchievementState:
        """Describe the achievements of a joined client.

        Returns:
            AchievementState: Every id it has that the game lists, in the
            game's order, and the `fresh` ones among them.

        """
        if client.player_id is None:
            return AchievementState()
        have = self.game.players[client.player_id].inventory.achievements
        return AchievementState(
            unlocked=[a.id for a in self.content.achievements if a.id in have],
            fresh=list(fresh),
        )

    def _send_seen(self, client: _Client) -> None:
        """Tell a joined client every item its player has ever held."""
        if client.player_id is None:
            return
        inventory = self.game.players[client.player_id].inventory
        inventory.seen_fresh = False
        client.connection.send(SeenState(items=sorted(inventory.seen)))

    def _send_unlocks(self) -> None:
        """Tell players about the achievements they just unlocked."""
        for client in self.clients:
            if client.player_id is None or client.ended:
                continue
            player = self.game.players[client.player_id]
            fresh = [a.id for who, a in self.game.unlocks if who is player]
            if fresh:
                client.connection.send(self._achievement_state(client, fresh))
        self.game.unlocks.clear()

    def attach_chat_log(self, path: Path, world_file: Path) -> None:
        """Keep the chat in a file next to the saved world.

        Its latest lines come back into the chat box.

        Lines wait in memory until the world is saved (`save`), so a world
        that is never saved leaves no log. A log without its world file is
        stale, from a world that was deleted or never saved, and goes.

        Commands and what the server told players come back as system
        lines, so history shows what happened without repeating it. Tips
        belong to one player's own game and never come back.
        """
        self.chat_path = path
        if not world_file.exists():
            path.unlink(missing_ok=True)
        for stamp, kind, sender, text in read_recent(path, CHAT_HISTORY):
            when = _seconds(stamp)
            if kind == ChatKind.TIP:
                continue
            if kind == COMMAND:
                line = ChatMessage(
                    kind=ChatKind.SYSTEM,
                    text=f"{sender} used {text}",
                    stamp=when,
                )
            else:
                try:
                    line = ChatMessage(
                        kind=ChatKind(kind),
                        sender=sender,
                        text=text,
                        stamp=when,
                    )
                except ValueError:
                    continue
            self.chat_log.append(line)

    def _record(self, kind: str, sender: str, text: str) -> None:
        if self.chat_path is not None and kind != ChatKind.TIP:
            self._unsaved_chat.append((kind, sender, text))

    def _record_reply(self, text: str) -> None:
        self._record(ChatKind.SYSTEM.value, "", text)

    def broadcast(self, message: ChatMessage) -> None:
        """Show a line of chat to every joined player, and remember it."""
        if not message.stamp:
            message = message.model_copy(update={"stamp": int(time.time())})
        self.chat_log.append(message)
        self._record(message.kind.value, message.sender, message.text)
        for client in self.clients:
            if client.player_id is not None and not client.ended:
                client.connection.send(message)

    def say(self, text: str, kind: ChatKind = ChatKind.SYSTEM) -> None:
        """Announce something to everyone, as the server."""
        text = sanitize(text)
        if text:
            self.broadcast(ChatMessage(kind=kind, text=text))
            if self._echo is not None:
                self._echo(text)

    def _chat(self, client: _Client, message: ChatSend) -> None:
        text = sanitize(message.text)
        if not text:
            return
        if not client.chat_limit.allow(self.game.ticks):
            if not client.chat_warned:
                client.chat_warned = True
                client.connection.send(
                    ChatMessage(
                        kind=ChatKind.SYSTEM,
                        text="You are sending messages too fast.",
                    )
                )
            return
        client.chat_warned = False
        if text.startswith("/"):
            self._record(COMMAND, client.name, _loggable(text))
            LOGGER.info("%s used %s", client.name, _loggable(text))
            self._command(client, text)
            return
        if client.muted:
            _tell(client, "You are muted.")
            return
        LOGGER.info("<%s> %s", client.name, text)
        self.broadcast(ChatMessage(sender=client.name, text=text))

    def _moderate(self, client: _Client, command: str, argument: str) -> None:
        """Kick, ban, mute or unmute a player, if the sender is the host."""
        if self._host_only(client):
            self.moderate(
                command,
                argument,
                client.name,
                lambda text: _tell(client, text),
            )

    def moderate(
        self,
        command: str,
        argument: str,
        actor: str,
        reply: Callable[[str], None],
    ) -> None:
        """Run a moderation command for the host or the console.

        These are `kick`, `ban`, `unban`, `banlist`, `mute` and `unmute`.
        The host runs them in chat, the dedicated server's operator in the
        console. Callers check the permission.

        Args:
            command: The command, without the slash.
            argument: What was typed after it: a player, and for kicking
                and banning a reason.
            actor: Name of the host, empty for the console.
            reply: Takes the lines for the one who ran the command.

        """
        who = " ".join(argument.split())
        if command == "banlist":
            reply(self._ban_summary())
            return
        if not who:
            reply(f"Name a player first. Use {usage(command)}.")
            return
        if command == "unban":
            lifted = self.bans.unban(who)
            reply(
                f"{who} is not banned."
                if lifted is None
                else f"{lifted.name} may join again."
            )
            return
        target, rest = self._split_player(who)
        if command == "ban":
            self._ban(who if target is None else target, rest, actor, reply)
            return
        if target is None:
            reply(f"Nobody is called {quoted(who)}.")
            return
        if self._protected(target.name, actor, reply):
            return
        if command == "kick":
            _kick(target, _sent_away("Kicked", actor, rest))
            self.say(f"{target.name} was kicked")
        else:
            target.muted = command == "mute"
            done = "muted" if target.muted else "unmuted"
            self.say(f"{target.name} was {done}")

    def _protected(
        self, name: str, actor: str, reply: Callable[[str], None]
    ) -> bool:
        """Refuse to act on the one who acts, or on the host.

        Returns:
            bool: Whether the player is protected, after telling `reply`.

        """
        if actor and fold(name) == fold(actor):
            reply("You cannot do that to yourself.")
        elif self.host and fold(name) == fold(self.host):
            reply("That is the host.")
        else:
            return False
        return True

    def _ban(
        self,
        who: str | _Client,
        rest: str,
        actor: str,
        reply: Callable[[str], None],
    ) -> None:
        """Ban a player who is here, or a name that is not.

        A banned player here is sent away.
        """
        target = who if isinstance(who, _Client) else None
        name = who.name if isinstance(who, _Client) else who
        if self._protected(name, actor, reply):
            return
        reason = sanitize(rest, MAX_REASON_LENGTH) if target else ""
        if not self.bans.ban(name, reason):
            reply(f"{name} is banned already.")
        elif target is None:
            reply(f"{name} is banned. They are not online.")
            if " " in name:
                reply(
                    "All of that was taken as the name: a reason can only be"
                    " given for a player who is here."
                )
        else:
            _kick(target, _sent_away("Banned", actor, reason))
            self.say(f"{name} was banned")

    def _ban_summary(self) -> str:
        """Describe the bans in a line.

        Returns:
            str: Who is banned and why.

        """
        if not self.bans.bans:
            return "Nobody is banned."
        return "Banned: " + ", ".join(
            f"{ban.name} ({ban.reason})" if ban.reason else ban.name
            for ban in self.bans.bans
        )

    def run_console(self, text: str) -> list[str]:
        """Run a command typed in the dedicated server's console.

        Returns:
            list[str]: What to show the operator.

        """
        lines: list[str] = []
        self._echo = lines.append
        try:
            self._run_console(text, lines)
        finally:
            self._echo = None
        return lines

    def _run_console(self, text: str, lines: list[str]) -> None:
        command, _, argument = text.strip().removeprefix("/").partition(" ")
        command = ALIASES.get(command.lower(), command.lower())
        match command:
            case "kick" | "ban" | "unban" | "banlist" | "mute" | "unmute":
                self.moderate(command, argument, "", lines.append)
            case "difficulty" if argument.strip():
                self.set_difficulty(argument.strip().lower(), lines.append)
            case "difficulty":
                lines.append(
                    f"The difficulty is {self.game.difficulty.label}."
                )
            case "say" if not argument.strip():
                lines.append(f"Use {CONSOLE_USAGE["say"]}.")
            case "say":
                self.say(argument)
            case "players":
                names = [
                    c.name for c in self.clients if c.player_id is not None
                ]
                lines.append(
                    f"{len(names)}/{self.max_players} players: "
                    + ", ".join(names)
                    if names
                    else "Nobody is online."
                )
            case "":
                pass
            case "help" | "?":
                lines.append(CONSOLE_HELP)
                lines.extend(f"  {line}" for line in CONSOLE_USAGE.values())
            case _:
                lines.extend((f"Unknown command '{command}'.", CONSOLE_HINT))

    def _whisper(self, client: _Client, argument: str) -> None:
        """Tell one player something in private: `/msg <player> <text>`."""
        if client.muted:
            _tell(client, "You are muted.")
            return
        words = " ".join(argument.split())
        lowered = words.lower()
        names = sorted(
            (c for c in self.clients if c.player_id is not None),
            key=lambda c: len(c.name),
            reverse=True,
        )
        target = next(
            (
                c
                for c in names
                if lowered == c.name.lower()
                or lowered.startswith(c.name.lower() + " ")
            ),
            None,
        )
        text = sanitize(words[len(target.name) :]) if target else ""
        if target is None:
            _tell(client, _unknown_player(words, usage("msg")))
        elif not text:
            _tell(
                client,
                f"Write a message after the name. Use {usage("msg")}.",
            )
        elif target is client:
            _tell(client, "You cannot whisper to yourself.")
        else:
            LOGGER.info("%s whispered to %s", client.name, target.name)
            line = ChatMessage(
                kind=ChatKind.WHISPER,
                sender=client.name,
                target=target.name,
                text=text,
                stamp=int(time.time()),
            )
            target.connection.send(line)
            client.connection.send(line)

    def _set_time(self, client: _Client, argument: str) -> None:
        """Change the time, if the sender is the host.

        `/time set|add|speed|query`; a bare moment such as `/time day` is not
        accepted, it needs `set`. Only `query` works without cheats, and
        anyone may ask.
        """
        word, _, rest = argument.strip().lower().partition(" ")
        rest = rest.strip()
        if not word:
            word = "query"
        # Anyone may look at the time; only the host changes it.
        if word != "query" and not self._host_only(client):
            return
        action = {
            "set": self._time_set,
            "add": self._time_add,
            "speed": self._time_speed,
            "query": self._time_query,
        }.get(word)
        if action is None and word in TIMES:
            _tell(client, f"Did you mean /time set {word}?")
        elif action is None:
            _tell(
                client,
                f"Unknown time option {quoted(word)}. Use {usage("time")}.",
            )
        if action is None:
            return
        action(client, rest)

    def _time_set(self, client: _Client, text: str) -> None:
        if text in TIMES:
            self.game.set_time(TIMES[text])
        elif (ticks := _count(text)) is not None:
            # A number past the day goes round, and the reply says where.
            text = str(ticks % DAY_TICKS)
            self.game.set_time(int(text) / DAY_TICKS)
        else:
            wanted = f"/time set <{"|".join(TIMES)}|ticks>"
            _tell(
                client,
                f"{quoted(text)} is not a time of day or a number of ticks. "
                f"Use {wanted}."
                if text
                else f"Say what time to set. Use {wanted}.",
            )
            return
        self.say(f"The time was set to {text}")

    def _time_add(self, client: _Client, text: str) -> None:
        try:
            ticks = int(text)
        except ValueError:
            _tell(client, _not_a_number(text, "/time add <ticks>"))
            return
        # A number past the limit would make days of absurd length.
        if abs(ticks) > MAX_TIME_SKIP:
            _tell(
                client,
                f"{quoted(text)} is out of range. Use /time add <ticks>. "
                f"A day is {DAY_TICKS} ticks.",
            )
            return
        self.game.add_time(ticks / DAY_TICKS)
        back = "back " if ticks < 0 else ""
        unit = "tick" if abs(ticks) == 1 else "ticks"
        self.say(f"The time moved {back}by {abs(ticks)} {unit}")

    def _time_speed(self, client: _Client, text: str) -> None:
        wanted = f"/time speed <0 to {MAX_TIME_SPEED:g}>"
        try:
            speed = float(text)
        except ValueError:
            _tell(client, _not_a_number(text, wanted))
            return
        if not 0 <= speed <= MAX_TIME_SPEED:
            _tell(client, f"{quoted(text)} is out of range. Use {wanted}.")
            return
        self.game.time_scale = speed
        self.say(f"Time now passes at speed {speed:g}")

    def _time_query(self, client: _Client, _text: str) -> None:
        game = self.game
        rate = game.config.tick_rate
        moment = int(phase(game.clock, rate) * DAY_TICKS)
        day = game.clock // (DAY_SECONDS * rate) + 1
        _tell(
            client,
            f"It is {moment} ticks into day {day}; speed {game.time_scale:g}.",
        )

    def _host_only(self, client: _Client) -> bool:
        """Check the sender is the host, telling them if not.

        Returns:
            bool: Whether the sender may go on.

        """
        if self.host and fold(client.name) == fold(self.host):
            return True
        _tell(
            client,
            "Only the host can do that."
            if self.host
            else "Nobody here is the host: only the server's console can"
            " do that.",
        )
        return False

    def _cheating(self, client: _Client) -> bool:
        """Check the world has cheats on, telling the sender if not.

        Every command goes through here first when `needs_cheats` calls it
        a cheat, before the host check, so a guest hears the same answer.

        Returns:
            bool: Whether the cheat may go on.

        """
        if self.game.setup.cheats:
            return True
        _tell(client, CHEATS_OFF)
        return False

    def _split_player(self, argument: str) -> tuple[_Client | None, str]:
        """Take a leading player name off an argument.

        Returns:
            tuple[_Client | None, str]: The player, if the argument starts
            with one who is here, and what is left.

        """
        words = " ".join(argument.split())
        lowered = words.lower()
        names = sorted(
            (c for c in self.clients if c.player_id is not None),
            key=lambda c: len(c.name),
            reverse=True,
        )
        for other in names:
            name = other.name.lower()
            if lowered == name:
                return other, ""
            if lowered.startswith(name + " "):
                return other, words[len(name) + 1 :]
        return None, words

    def _give(self, client: _Client, argument: str) -> None:
        """Give items: `/give [player] <item> [amount]`, to oneself if none."""
        if not self._host_only(client):
            return
        target, rest = self._split_player(argument)
        target = target or client
        words = rest.split()
        amount = 1
        if words and (count := _count(words[-1])) is not None:
            words.pop()
            if count < 1:
                _tell(
                    client,
                    f"The amount must be at least 1. Use {usage("give")}.",
                )
                return
            amount = min(count, MAX_GIVE)
        name = "_".join(words).lower()
        items = self.game.content.items
        if target.player_id is None or not words:
            _tell(client, f"Name an item first. Use {usage("give")}.")
            return
        if name not in items and "_".join(words[:-1]).lower() in items:
            _tell(client, _not_a_number(words[-1], usage("give")))
            return
        if name not in items:
            asked = " ".join(words)
            close = difflib.get_close_matches(name, [i.name for i in items], 1)
            _tell(
                client,
                f"No item called {quoted(asked)}. Did you mean {close[0]}?"
                if close
                else f"No item called {quoted(asked)}.",
            )
            return
        item = items[name]
        left = self.game.players[target.player_id].inventory.add(
            ItemStack(item, amount)
        )
        given = amount - (left.amount if left else 0)
        if not given:
            _tell(
                client,
                f"No room for {item.spec.name}."
                if target is client
                else f"{target.name} has no room for {item.spec.name}.",
            )
            return
        stack = counted(given, item.spec.name)
        if target is client:
            _tell(client, f"Gave {stack}.")
        else:
            _tell(client, f"Gave {stack} to {target.name}.")
            _tell(target, f"You were given {stack}.")

    def _effect(self, client: _Client, argument: str) -> None:
        """Give an effect: `/effect [player] <name> [seconds]`, or `clear`."""
        if not self._host_only(client):
            return
        target, rest = self._split_player(argument)
        target = target or client
        words = rest.split()
        seconds = POTION_SECONDS
        if len(words) > 1 and (count := _count(words[-1])) is not None:
            words.pop()
            if count < 1:
                _tell(
                    client,
                    "The time must be at least 1 second. "
                    f"Use {usage("effect")}.",
                )
                return
            seconds = min(count, MAX_EFFECT_SECONDS)
        name = "_".join(words).lower()
        kinds = {kind.value: kind for kind in EffectKind}
        if target.player_id is None or not words:
            _tell(client, f"Name an effect first. Use {usage("effect")}.")
            return
        if name != "clear" and name not in kinds:
            if len(words) > 1 and "_".join(words[:-1]).lower() in kinds:
                _tell(
                    client,
                    f"{quoted(words[-1])} is not a number of seconds. "
                    f"Use {usage("effect")}.",
                )
                return
            _tell(
                client,
                f"No effect called {quoted(" ".join(words))}. "
                f"Try {", ".join((*kinds, "clear"))}.",
            )
            return
        effects = self.game.players[target.player_id].vitals.effects
        if name == "clear":
            effects.clear()
            mine, theirs = "Your effects were cleared.", "Effects cleared"
        else:
            kind = kinds[name]
            effects.apply(kind, seconds * self.game.config.tick_rate)
            mine = f"You have {kind.label} for {format_duration(seconds)}."
            theirs = f"{kind.label} for {format_duration(seconds)}"
        if target is client:
            _tell(client, mine)
            return
        _tell(client, f"{target.name}: {theirs}.")
        _tell(target, mine)

    def _teleport(self, client: _Client, argument: str) -> None:
        """Move a player: `/tp <player>` goes there, `/tp <who> <player>`."""
        if not self._host_only(client):
            return
        first, rest = self._split_player(argument)
        second, extra = self._split_player(rest) if rest else (None, "")
        who, target = (first, second) if rest else (client, first)
        wanted = usage("tp")
        if first is None or (rest and second is None):
            problem = _unknown_player(rest, wanted)
        elif extra:
            problem = _unexpected(extra, wanted)
        else:
            problem = ""
        if problem or who is None or target is None:
            _tell(client, problem or f"Use {wanted}.")
            return
        if who.player_id is None or target.player_id is None:
            return
        if who is target:
            _tell(client, "That would send a player to themselves.")
            return
        players = self.game.players
        teleport(players[who.player_id], players[target.player_id])
        if who is client:
            _tell(client, f"Went to {target.name}.")
        else:
            _tell(client, f"Sent {who.name} to {target.name}.")

    def _clear(self, client: _Client, argument: str = "") -> None:
        """Empty an inventory: `/clear [player]`, one's own if none.

        A cheat, like every way of using it.
        """
        found, rest = self._split_player(argument)
        target = found or client
        if not self._host_only(client):
            return
        if (argument.strip() and found is None) or rest:
            _tell(
                client,
                _unexpected(rest, usage("clear"))
                if found is not None
                else _unknown_player(rest, usage("clear")),
            )
            return
        if target.player_id is None:
            return
        inventory = self.game.players[target.player_id].inventory
        # Everything carried: the backpack, the crafting grid, what is
        # worn and what the cursor holds.
        for slots in (inventory.slots, inventory.crafting, inventory.armor):
            slots[:] = [None] * len(slots)
        inventory.cursor = None
        if target is client:
            _tell(client, "Your inventory was cleared.")
            return
        _tell(client, f"Cleared the inventory of {target.name}.")
        _tell(target, "Your inventory was cleared.")

    def _sort(self, client: _Client) -> None:
        """Tidy the backpack: `/sort` merges stacks and orders them."""
        if client.player_id is None:
            return
        self.game.players[client.player_id].inventory.tidy()
        _tell(client, "Your backpack was sorted.")

    def _weather(self, client: _Client, argument: str = "") -> None:
        """Say what the weather is, or, for the host, change it.

        `/weather` tells; `/weather <clear|cloudy|rain|storm|fog|snow>` sets
        it for half a day and `/weather auto` gives it back to nature.
        """
        word = argument.strip().lower()
        if word:
            if not self._host_only(client):
                return
            if word not in {*KINDS, "auto"}:
                _tell(
                    client,
                    f"{quoted(word)} is not a kind of weather. "
                    f"Use {usage("weather")}.",
                )
                return
            self.game.sky.set("" if word == "auto" else word, *self._rate())
            _tell(
                client,
                "The weather is natural again."
                if word == "auto"
                else f"The weather is now {WEATHER_WORDS[word]}.",
            )
            return
        rate = self.game.config.tick_rate
        clock = self.game.clock
        now = self.game.sky.now(clock, rate)
        if self.game.sky.override or now.rain > 0:
            kind = self.game.sky.override or ("storm" if now.storm else "rain")
            _tell(client, f"The weather is {WEATHER_WORDS[kind]}.")
            return
        parts = [
            name
            for name, amount in (("foggy", now.fog), ("cloudy", now.cloud))
            if amount > 0
        ]
        step = max(1, DAY_SECONDS * rate // 48)
        for ahead in range(
            step, DAY_SECONDS * rate * MAX_RAIN_LOOKAHEAD, step
        ):
            if rain_amount(clock + ahead, rate) > 0:
                hours = ahead / (DAY_SECONDS * rate) * 24
                _tell(
                    client,
                    f"It is {parts[0] if parts else "clear"}. "
                    f"The next rain is in about {hours:.0f} hours.",
                )
                return
        _tell(
            client,
            f"It is {parts[0] if parts else "clear"}, and no rain "
            "is coming soon.",
        )

    def _difficulty(self, client: _Client, argument: str) -> None:
        """Say how hard the world is, or, for the host, change it.

        Changing it is no cheat: it is a choice the host made when making
        the world, and may make again.
        """
        word = argument.strip().lower()
        if not word:
            _tell(client, f"The difficulty is {self.game.difficulty.label}.")
            return
        if not self._host_only(client):
            return
        self.set_difficulty(word, lambda text: _tell(client, text))

    def set_difficulty(self, word: str, reply: Callable[[str], None]) -> None:
        """Change how hard the world is, for the host or the console.

        Callers check the permission. `reply` hears of a word that names no
        difficulty; everybody hears of the change.
        """
        try:
            difficulty = Difficulty(word)
        except ValueError:
            reply(
                f"{quoted(word)} is not a difficulty. "
                f"Use {usage("difficulty")}."
            )
            return
        self.game.difficulty = difficulty
        self.say(f"The difficulty is now {difficulty.label}")

    def _rate(self) -> tuple[int, int]:
        return self.game.clock, self.game.config.tick_rate

    def _go_home(self, client: _Client, argument: str = "") -> None:
        """Send a player to their spawn: `/home`, or `/home <player>`.

        A cheat, like every way of using it.
        """
        target = client
        if argument.strip():
            if not self._host_only(client):
                return
            found, rest = self._split_player(argument)
            if found is None or rest:
                _tell(
                    client,
                    _unexpected(rest, usage("home"))
                    if found is not None
                    else _unknown_player(rest, usage("home")),
                )
                return
            target = found
        if target.player_id is None:
            return
        self.game.go_home(self.game.players[target.player_id])
        if target is client:
            _tell(client, "You are home.")
            return
        _tell(client, f"Sent {target.name} home.")
        _tell(target, "You were sent home.")

    def _command(self, client: _Client, text: str) -> None:
        if needs_cheats(text) and not self._cheating(client):
            return
        command, _, argument = text.removeprefix("/").partition(" ")
        command = ALIASES.get(command.lower(), command.lower())
        handlers = {
            "kick": lambda: self._moderate(client, command, argument),
            "mute": lambda: self._moderate(client, command, argument),
            "unmute": lambda: self._moderate(client, command, argument),
            "ban": lambda: self._moderate(client, command, argument),
            "unban": lambda: self._moderate(client, command, argument),
            "banlist": lambda: self._moderate(client, command, argument),
            "time": lambda: self._set_time(client, argument),
            "give": lambda: self._give(client, argument),
            "effect": lambda: self._effect(client, argument),
            "home": lambda: self._go_home(client, argument),
            "clear": lambda: self._clear(client, argument),
            "sort": lambda: self._sort(client),
            "tp": lambda: self._teleport(client, argument),
            "weather": lambda: self._weather(client, argument),
            "difficulty": lambda: self._difficulty(client, argument),
            "msg": lambda: self._whisper(client, argument),
            "seed": lambda: self._seed(client),
            "pos": lambda: self._position(client),
            "biome": lambda: self._biome(client),
            "pets": lambda: self._pets(client, argument),
            "sign": lambda: self._sign(client, argument),
            "locate": lambda: self._locate(client, argument),
        }
        handler = handlers.get(command)
        if handler is not None:
            handler()
            return
        if command == "me" and client.muted:
            _tell(client, "You are muted.")
            return
        names = [c.name for c in self.clients if c.player_id is not None]
        result = run_command(
            text,
            client.name,
            names,
            self.content,
            cheats=self.game.setup.cheats,
        )
        for line in result.private:
            self._record_reply(line)
            client.connection.send(
                ChatMessage(kind=ChatKind.SYSTEM, text=line)
            )
        if result.public:
            self.say(result.public)

    def _position(self, client: _Client) -> None:
        """Tell a player the tile they stand on: x to the right, y down."""
        if client.player_id is None:
            return
        center = self.game.players[client.player_id].body.center
        size = self.content.game.tile_size
        x, y = (int(v // size) for v in center)
        _tell(client, f"You are at x {x}, y {y}.")

    def _sign(self, client: _Client, argument: str) -> None:
        """Write the text on the nearest sign in reach."""
        if client.player_id is None:
            return
        text = argument.strip()
        if not text:
            _tell(
                client, f"Say what to write on the sign. Use {usage("sign")}."
            )
            return
        player = self.game.players[client.player_id]
        if self.game.write_sign(player, text):
            _tell(client, "You wrote on the sign.")
        else:
            _tell(client, "No sign within reach.")

    def _pets(self, client: _Client, argument: str) -> None:
        """List the tamed wolves, or `/pets call` them over (a cheat)."""
        if client.player_id is None:
            return
        player = self.game.players[client.player_id]
        pets = [m for m in self.game.mobs.values() if m.tamed]
        if not pets:
            _tell(client, "You have no tamed wolves.")
            return
        size = self.content.game.tile_size
        if argument.strip().lower() == "call":
            for pet in pets:
                pet.body.x, pet.body.y = player.body.x, player.body.y
                pet.body.vx = pet.body.vy = 0.0
            _tell(
                client,
                "Called a wolf to your side."
                if len(pets) == 1
                else f"Called {len(pets)} wolves to your side.",
            )
            return
        for pet in pets:
            x, y = (int(v // size) for v in pet.body.center)
            mood = "sitting" if pet.sitting else "following"
            _tell(
                client,
                f"{"Pup" if pet.baby else "Wolf"} at x {x}, y {y}: "
                f"{pet.health}/{pet.kind.health} health, {mood}.",
            )

    def _locate(self, client: _Client, argument: str) -> None:
        """Point to the nearest vault, hut, mine, well, shrine or biome."""
        if not self._host_only(client):
            return
        if client.player_id is None:
            return
        terrain = self.game.tilemap.terrain
        what = argument.strip().lower()
        if not (what in PLACES or what in BIOMES):
            _tell(
                client,
                f"{quoted(what)} is not a place or a biome. "
                f"Use {usage("locate")}."
                if what
                else f"Name a place first. Use {usage("locate")}.",
            )
            return
        if terrain is None:
            _tell(client, f"No {what} nearby.")
            return
        size = self.content.game.tile_size
        cx, cy = self.game.players[client.player_id].body.center
        column, row = int(cx // size), int(cy // size)
        try:
            if what in BIOMES:
                found = terrain.nearest_biome(column, what)
                _tell(client, f"Nearest {what}: x {found}.")
                return
            x, y = (
                terrain.nearest_hut(column)
                if what == "hut"
                else terrain.nearest_well(column)
                if what == "well"
                else terrain.nearest_shrine(column)
                if what == "shrine"
                else terrain.nearest_mine(column, row)
                if what == "mine"
                else terrain.nearest_vault(column, row)
            )
        except LookupError:
            _tell(client, f"No {what} nearby.")
            return
        _tell(
            client,
            f"Nearest {what} {"water" if what == "well" else "chest"}: "
            f"x {x}, y {y}.",
        )

    def _biome(self, client: _Client) -> None:
        """Tell which biome a player stands in."""
        terrain = self.game.tilemap.terrain
        if client.player_id is None:
            return
        if terrain is None:
            _tell(client, "This world has no biomes.")
            return
        center = self.game.players[client.player_id].body.center
        column = int(center[0] // self.content.game.tile_size)
        name = terrain.biome_names(np.array([column]))[0]
        _tell(client, f"You are in the {name}.")

    def _seed(self, client: _Client) -> None:
        """Tell the seed a generated world was made from."""
        terrain = self.game.tilemap.terrain
        _tell(
            client,
            f"Seed: {terrain.seed}"
            if terrain is not None
            else "This world was not generated from a seed.",
        )

    def _inventory(self, client: _Client, message: InventoryMessage) -> None:
        if client.player_id is None:
            return
        player = self.game.players[client.player_id]
        inventory = player.inventory
        index = message.index
        match message.action:
            case InventoryAction.SELECT | InventoryAction.SCROLL:
                if client.inputs:
                    # Inputs sent before this are still queued: they were
                    # made with the old slot (a hook in hand, say).
                    client.hotbar_waits.append((client.received, message))
                else:
                    _change_hotbar(inventory, message)
            case InventoryAction.LEFT_CLICK | InventoryAction.RIGHT_CLICK if (
                0 <= index < len(inventory)
            ):
                click = (
                    inventory.left_click
                    if message.action is InventoryAction.LEFT_CLICK
                    else inventory.right_click
                )
                click(index)
            case (
                InventoryAction.DROP
                | InventoryAction.DROP_SLOT
                | InventoryAction.DROP_SLOT_ALL
                | InventoryAction.DROP_CHEST
                | InventoryAction.DROP_CHEST_ALL
                | InventoryAction.DROP_CURSOR
                | InventoryAction.DROP_CURSOR_ALL
            ):
                self._throw(client, message)
            case (
                InventoryAction.QUICK_MOVE
                | InventoryAction.ARMOR_CLICK
                | InventoryAction.ARMOR_QUICK
                | InventoryAction.SORT
                | InventoryAction.SORT_CHEST
            ):
                self._move_or_wear(client, inventory, message)
            case (
                InventoryAction.CRAFTING_LEFT_CLICK
                | InventoryAction.CRAFTING_RIGHT_CLICK
                | InventoryAction.CRAFT
                | InventoryAction.CRAFT_ALL
                | InventoryAction.STOW_CRAFTING
                | InventoryAction.GATHER
                | InventoryAction.FILL_RECIPE
                | InventoryAction.FILL_RECIPE_ALL
                | InventoryAction.SPREAD
                | InventoryAction.SPREAD_SINGLE
                | InventoryAction.TRASH
            ):
                self._craft(client, inventory, message)
            case InventoryAction.CLOSE:
                self.game.return_cursor_stack(player)
            case InventoryAction.TAKE_ITEM | InventoryAction.TAKE_ITEM_QUICK:
                self._take_item(
                    client,
                    inventory,
                    message.item,
                    quick=message.action is InventoryAction.TAKE_ITEM_QUICK,
                )
            case _:
                _kick(client, "Invalid inventory slot")

    def _craft(
        self, client: _Client, inventory: Inventory, message: InventoryMessage
    ) -> None:
        """Run an action on the crafting grid or the recipes."""
        match message.action:
            case (
                InventoryAction.CRAFTING_LEFT_CLICK
                | InventoryAction.CRAFTING_RIGHT_CLICK
            ) if 0 <= message.index < MAX_CRAFTING_SIDE**2:
                _click_grid(inventory, message)
            case (
                InventoryAction.CRAFTING_LEFT_CLICK
                | InventoryAction.CRAFTING_RIGHT_CLICK
            ):
                _kick(client, "Invalid inventory slot")
            case _:
                _arrange(
                    inventory,
                    message,
                    self.game.content,
                    creative=self.game.creative,
                )

    def _tidy(
        self,
        client: _Client,
        inventory: Inventory,
        action: InventoryAction,
    ) -> None:
        """Sort the backpack (not the hotbar) or the storage block open.

        A chest is only sorted if it is the one the player has open and it
        is in reach; otherwise the request is ignored, like any click the
        server finds pointless. A furnace is not storage: its slots mean
        something, so it stays as it is.
        """
        if action is InventoryAction.SORT:
            inventory.tidy()
            return
        chest = self._reachable_chest(client)
        if chest is not None and not self._smelter_open(client):
            chest.tidy(0)

    def _take_item(
        self,
        client: _Client,
        inventory: Inventory,
        name: str,
        *,
        quick: bool = False,
    ) -> None:
        """Put a full stack of an item on the cursor, in creative worlds.

        With `quick` the stack goes into the inventory instead, as far as
        it fits. Other modes ignore the request, like any click the server
        finds pointless; a name that is no item sends the client away.
        """
        if not self.game.creative:
            return
        items = self.game.content.items
        if name not in items:
            _kick(client, "Unknown item")
            return
        item = items[name]
        stack = ItemStack(item, item.spec.max_stack)
        if quick:
            inventory.add(stack)
        else:
            inventory.cursor = stack

    def _move_or_wear(
        self, client: _Client, inventory: Inventory, message: InventoryMessage
    ) -> None:
        """Shift click a slot, click an armor slot, or sort."""
        if message.action in {
            InventoryAction.SORT,
            InventoryAction.SORT_CHEST,
        }:
            self._tidy(client, inventory, message.action)
        elif message.action is InventoryAction.ARMOR_CLICK:
            inventory.armor_click(message.index)
        elif message.action is InventoryAction.ARMOR_QUICK:
            inventory.armor_quick(message.index)
        else:
            chest = self._reachable_chest(client)
            span = None
            if chest is not None and self._smelter_open(client):
                stack = (
                    inventory.slots[message.index]
                    if 0 <= message.index < len(inventory)
                    else None
                )
                span = self._smelter_span(stack)
                if span is None:
                    return
            inventory.quick_move(message.index, chest, span)
            if client.chest is not None:
                self.game.void_chest(client.chest)

    def _smelter_open(self, client: _Client) -> bool:
        if client.chest is None:
            return False
        block = self.game.content.blocks.get(
            self.game.tilemap.get(*client.chest)
        )
        return block is not None and block.spec.smelter

    def _smelter_span(self, stack: ItemStack | None) -> tuple[int, int] | None:
        """Choose the furnace slots a stack may be shift clicked into.

        Returns:
            tuple[int, int] | None: Half-open slot range, `None` if the
            furnace takes no such thing.

        """
        if stack is None:
            return None
        if stack.item.name in self.game.content.smelting:
            return (INPUT, INPUT + 1)
        if stack.item.spec.fuel > 0:
            return (FUEL, FUEL + 1)
        return None

    def _reachable_chest(self, client: _Client) -> Inventory | None:
        """Find the chest a player has open, if it is in reach.

        Returns:
            Inventory | None: The contents, `None` if the chest is gone or
            too far.

        """
        if client.player_id is None or client.chest is None:
            return None
        player = self.game.players[client.player_id]
        if not player.can_reach(client.chest, self.game.tilemap):
            return None
        return self.game.chest_at(*client.chest)

    def _open_chest(self, client: _Client, message: ChestOpen) -> None:
        if client.player_id is not None:
            player = self.game.players[client.player_id]
            if self.game.toggle_door(player, (message.x, message.y)):
                return
            if self.game.sleep_in(player, (message.x, message.y)):
                _tell(
                    client,
                    "Your spawn point is set to this bed."
                    if player.sleeping or self.game.is_night()
                    else "Your spawn point is set to this bed. "
                    "You can sleep in it at night.",
                )
                return
            if self.game.use_rally(player, (message.x, message.y)):
                return
            if self.game.sign_text((message.x, message.y)) is not None:
                return  # the client opens its own text box
        client.chest = (message.x, message.y)
        if self._reachable_chest(client) is None:
            client.chest = None

    def _click_chest(self, client: _Client, message: ChestClick) -> None:
        chest = self._reachable_chest(client)
        if chest is None or client.player_id is None:
            return
        if message.index >= len(chest):
            _kick(client, "Invalid chest slot")
            return
        inventory = self.game.players[client.player_id].inventory
        if message.quick:
            inventory.take_from(chest, message.index)
            return
        chest.cursor, inventory.cursor = inventory.cursor, None
        if self._smelter_open(client):
            click_slot(chest, message.index, right=message.right)
        elif message.right:
            chest.right_click(message.index)
        else:
            chest.left_click(message.index)
        chest.cursor, inventory.cursor = None, chest.cursor
        if client.chest is not None:
            self.game.void_chest(client.chest)

    def _throw(self, client: _Client, message: InventoryMessage) -> None:
        """Throw items of a slot, a chest slot or the cursor.

        A slot that does not exist or is empty throws nothing, and so does
        a chest that is shut or out of reach.
        """
        if client.player_id is None:
            return
        player = self.game.players[client.player_id]
        action, index = message.action, message.index
        match action:
            case InventoryAction.DROP:
                self.game.throw_held(player, whole=index == 0)
            case InventoryAction.DROP_SLOT | InventoryAction.DROP_SLOT_ALL:
                self.game.throw_from(
                    player,
                    player.inventory,
                    index,
                    whole=action is InventoryAction.DROP_SLOT_ALL,
                )
            case InventoryAction.DROP_CURSOR | InventoryAction.DROP_CURSOR_ALL:
                self.game.throw_cursor(
                    player, whole=action is InventoryAction.DROP_CURSOR_ALL
                )
            case _:
                chest = self._reachable_chest(client)
                if chest is not None:
                    self.game.throw_from(
                        player,
                        chest,
                        index,
                        whole=action is InventoryAction.DROP_CHEST_ALL,
                    )

    def _fill_furnace(self, client: _Client, message: ChestFill) -> None:
        """Put ore from the inventory into the open furnace's ore slot."""
        chest = self._reachable_chest(client)
        if chest is None or client.player_id is None or client.chest is None:
            return
        block = self.game.content.blocks.get(
            self.game.tilemap.get(*client.chest)
        )
        if block is None or not block.spec.smelter:
            return
        inventory = self.game.players[client.player_id].inventory
        fill_furnace(
            chest,
            inventory,
            self.game.content,
            message.item,
            maximum=message.maximum,
        )

    def _chest_state(self, client: _Client) -> ChestState | None:
        """Work out what to tell a client about its chest.

        Returns:
            ChestState | None: The message, `None` if there is nothing new.

        """
        chest = self._reachable_chest(client)
        if chest is None or client.chest is None:
            client.chest = None
            state = ChestState()
        else:
            x, y = client.chest
            fire = self.game.furnaces.get((x, y))
            state = ChestState(
                x=x,
                y=y,
                slots=[_stack_state(slot) for slot in chest],
                fuel=fire.fuel_percent if fire else 0,
                progress=fire.progress_percent if fire else 0,
            )
        previous = client.sent_chest
        if state.slots is None:
            client.sent_chest = None
            return None if previous is None else state
        if state == previous:
            return None
        client.sent_chest = state
        return state

    def _chest_message(
        self,
        client: _Client,
        message: ChestOpen | ChestClick | ChestFill | ChestClose,
    ) -> None:
        match message:
            case ChestFill():
                self._fill_furnace(client, message)
            case ChestOpen():
                self._open_chest(client, message)
            case ChestClick():
                self._click_chest(client, message)
            case ChestClose():
                client.chest = None

    def _map_marks(self, client: _Client) -> MapState:
        """Describe what a player's map shows besides the land.

        Returns:
            MapState: Waypoints, death point, bed, rally banner and
            spawn; no land.

        """
        inventory = self.game.players[client.player_id or 0].inventory
        return MapState(
            waypoints=[(w.x, w.y, w.name) for w in inventory.waypoints],
            death=inventory.death,
            home=inventory.home,
            spawn=self.game.spawn_tile(),
            rally=self.game.rally_tile(),
        )

    def _send_map(self, client: _Client, *, first: bool = False) -> None:
        """Tell a client about its map.

        All of it goes on joining, later only what changed.
        """
        if client.player_id is None:
            return
        marks = self._map_marks(client)
        if not first and marks == client.sent_marks:
            return
        client.sent_marks = marks
        if first:
            land = self.game.players[client.player_id].inventory.explored
            marks = marks.model_copy(update={"explored": land.pack()})
        client.connection.send(marks)

    def _explore(self, client: _Client, player: Player) -> None:
        """Mark what the player can see around them as explored."""
        area = view_area(
            player.body.center,
            self.game.views.get(client.player_id or 0, DEFAULT_VIEW),
            self.content.game.tile_size,
        )
        if area != client.explored_at:
            client.explored_at = area
            player.inventory.explored.mark(*area)

    def _small_message(
        self,
        client: _Client,
        message: SignWrite
        | LeaveBed
        | MapPing
        | WaypointSet
        | WaypointRemove
        | TypingState,
    ) -> None:
        """Handle the small things a joined player does."""
        player = self.game.players[client.player_id or 0]
        match message:
            case SignWrite():
                self.game.write_sign_at(
                    player, (message.x, message.y), message.text
                )
            case LeaveBed():
                self.game.wake(player)
            case MapPing():
                self._ping(client, message)
            case WaypointSet() | WaypointRemove():
                self._waypoint(client, message)
            case TypingState():
                if client.typing_limit.allow(self.game.ticks):
                    player.typing = message.typing
                    client.typing_left = (
                        TYPING_EXPIRE_TICKS if message.typing else 0
                    )

    def _ping(self, client: _Client, message: MapPing) -> None:
        """Show a player's map ping to everyone, unless they ping too fast."""
        if not client.ping_limit.allow(self.game.ticks):
            return
        event = MapPingEvent(x=message.x, y=message.y, sender=client.name)
        for other in self.clients:
            if other.player_id is not None and not other.ended:
                other.connection.send(event)

    def _waypoint(
        self, client: _Client, message: WaypointSet | WaypointRemove
    ) -> None:
        """Add, rename or remove a waypoint of a player's own map."""
        if client.player_id is None or not client.waypoint_limit.allow(
            self.game.ticks
        ):
            return
        inventory = self.game.players[client.player_id].inventory
        if isinstance(message, WaypointRemove):
            inventory.waypoints = [
                w
                for w in inventory.waypoints
                if w.tile != (message.x, message.y)
            ]
            return
        added = Waypoint(
            message.x, message.y, clean_waypoint_name(message.name)
        )
        changed = with_waypoint(inventory.waypoints, added)
        if changed is None:
            _tell(
                client,
                "You have too many waypoints. Remove one first: right "
                "click it on the map.",
            )
        else:
            inventory.waypoints = changed

    def _handle(self, client: _Client, message: ClientMessage) -> None:
        joined = client.player_id is not None
        match message:
            case Hello() if not joined:
                self._hello(client, message)
            case InputMessage() if joined:
                if message.seq <= client.received:
                    _kick(client, "Inputs out of order")
                    return
                client.received = message.seq
                client.inputs.append(message)
            case InventoryMessage() if joined:
                self._inventory(client, message)
            case ChatSend() if joined:
                self._chat(client, message)
            case ChestOpen() | ChestClick() | ChestFill() | ChestClose() if (
                joined
            ):
                self._chest_message(client, message)
            case (
                SignWrite()
                | LeaveBed()
                | MapPing()
                | WaypointSet()
                | WaypointRemove()
                | TypingState()
            ) if joined:
                self._small_message(client, message)
            case Goodbye():
                client.ended = True
                client.connection.reason = message.reason or "Left"
                client.connection.close(client.connection.reason)
            case _:
                _kick(client, f"Unexpected {message.type} message")

    def _receive_safely(self, client: _Client) -> None:
        """Handle what a client sent, dropping it if that goes wrong."""
        try:
            self._receive(client)
        except Exception:
            # Whatever one client's message does wrong costs that client
            # its place, not everybody the game.
            GUARD_LOGGER.exception(
                "Dropping %s: handling it failed", client.name
            )
            _kick(client, "Server error")

    def _receive(self, client: _Client) -> None:
        connection = client.connection
        messages = connection.receive()
        client.silent = 0 if messages else client.silent + 1
        client.allowance = min(
            MESSAGE_BURST, client.allowance + MESSAGES_PER_TICK
        ) - len(messages)
        if client.allowance < 0:
            _kick(client, "Too many messages")
            return
        for message in messages:
            if client.ended:
                return
            self._handle(client, message)
        waited = self.game.ticks - client.connected_at
        if client.player_id is None and waited > HELLO_TIMEOUT_TICKS:
            _kick(client, "Did not say hello")
        elif (
            client.player_id is not None and client.silent > IDLE_TIMEOUT_TICKS
        ):
            _kick(client, "Connection timed out")

    def _drop_closed(self) -> None:
        remaining: list[_Client] = []
        left: list[str] = []
        for client in self.clients:
            if not client.connection.closed:
                remaining.append(client)
                continue
            if client.player_id is not None:
                self.game.remove_player(client.player_id)
                left.append(client.name)
                LOGGER.info(
                    "%s left (%s)",
                    client.name,
                    client.connection.reason or "disconnected",
                )
        self.clients = remaining
        for name in left:
            self.broadcast(ChatMessage(kind=ChatKind.LEAVE, sender=name))

    def _step_players(self) -> None:
        """Step each player once per input its client sent.

        Inputs queue up, one is used per tick: the server then simulates a
        player exactly like its client predicts it. After a lag spike two
        are used per tick until the backlog is gone. A player whose input
        did not arrive in time waits for it.
        """
        for client in self.clients:
            if client.player_id is None:
                continue
            try:
                self._step_client(client, client.player_id)
            except Exception:
                # Whatever one client's input does wrong costs that client
                # its place, not everybody the game.
                GUARD_LOGGER.exception(
                    "Dropping %s: its input failed", client.name
                )
                _kick(client, "Server error")

    def _step_client(self, client: _Client, player_id: int) -> None:
        """Step one player on the inputs its client sent."""
        if (
            client.ack is None
            and self.game.ticks - client.connected_at > WORLD_GRACE_TICKS
        ):
            # Its client is still getting the world, which takes a while
            # over a slow link, and creatures would otherwise have a go at
            # the body standing at the spawn.
            self.game.players[player_id].spawn_shield = SPAWN_SHIELD_TICKS
        if client.typing_left > 0:
            client.typing_left -= 1
            if client.typing_left == 0:
                self.game.players[player_id].typing = False
        queue = client.inputs
        while len(queue) > MAX_QUEUED_INPUTS:
            queue.popleft()
        count = 2 if len(queue) > INPUT_BACKLOG else 1
        for _ in range(min(count, len(queue))):
            message = queue.popleft()
            self.game.step_player(
                player_id,
                TickInput(
                    move_x=message.move_x,
                    jump=message.jump,
                    jump_held=message.jump_held,
                    sprint=message.sprint,
                    use=message.use,
                    place=message.place,
                    target=message.target,
                ),
            )
            if message.view is not None:
                self.game.views[player_id] = message.view
            self._explore(client, self.game.players[player_id])
            if message.ping is not None:
                client.ping = message.ping
            client.ack = message.seq
            self._release_hotbar(client)
        if not queue:
            self._release_hotbar(client, everything=True)

    def _release_hotbar(
        self, client: _Client, *, everything: bool = False
    ) -> None:
        """Apply the hotbar changes whose earlier inputs are all used."""
        if client.player_id is None:
            return
        inventory = self.game.players[client.player_id].inventory
        waits = client.hotbar_waits
        while waits and (everything or (client.ack or -1) >= waits[0][0]):
            _change_hotbar(inventory, waits.popleft()[1])

    def _places_of_players(self) -> dict[int, tuple[str, bool]]:
        """Look up the biome and depth of every player, now and then.

        Returns:
            dict[int, tuple[str, bool]]: By player id, as of at most
            `PLACE_EVERY` ticks ago.

        """
        ticks = self.game.ticks
        places: dict[int, tuple[str, bool]] = {}
        for player_id, player in self.game.players.items():
            when, place = self._places.get(
                player_id, (-PLACE_EVERY, ("", False))
            )
            if ticks - when >= PLACE_EVERY:
                when, place = ticks, self.game.place_of(player)
            places[player_id] = place
            self._places[player_id] = (when, place)
        self._places = {
            player_id: self._places[player_id] for player_id in places
        }
        return places

    def _snapshot(self) -> Snapshot:
        game = self.game
        tilemap = game.tilemap
        # What does not fit under the protocol's caps waits for the next
        # tick, so a snapshot is never refused and nothing is lost.
        changes = tilemap.changes or []
        tilemap.changes = changes[MAX_SNAPSHOT_TILES:]
        changes = changes[:MAX_SNAPSHOT_TILES]
        wall_changes = tilemap.wall_changes or []
        tilemap.wall_changes = wall_changes[MAX_SNAPSHOT_TILES:]
        wall_changes = wall_changes[:MAX_SNAPSHOT_TILES]
        fresh = tilemap.fresh or []
        tilemap.fresh = fresh[MAX_SNAPSHOT_CHUNKS:]
        fresh = fresh[:MAX_SNAPSHOT_CHUNKS]
        signs = game.sign_changes
        game.sign_changes = signs[MAX_SNAPSHOT_SMALL:]
        signs = signs[:MAX_SNAPSHOT_SMALL]
        deaths, game.deaths = game.deaths, []
        pings = {
            client.player_id: client.ping
            for client in self.clients
            if client.player_id is not None
        }
        places = self._places_of_players()
        hosts = {
            client.player_id
            for client in self.clients
            if client.player_id is not None
            and self.host
            and fold(client.name) == fold(self.host)
        }
        steam_ids = {
            client.player_id: client.steam_id
            for client in self.clients
            if client.player_id is not None
        }
        return Snapshot(
            tick=game.ticks,
            clock=game.clock,
            wind=game.ambience.wind.strength,
            weather=game.sky.override,
            difficulty=game.difficulty,
            players=[
                player_state(
                    player_id,
                    player,
                    pings.get(player_id),
                    places[player_id],
                    host=player_id in hosts,
                    steam_id=steam_ids.get(player_id),
                    use_cap=self._use_cap,
                )
                for player_id, player in game.players.items()
            ],
            items=[
                ItemState(
                    item=floating.stack.item.name,
                    amount=floating.stack.amount,
                    x=_rounded(floating.sprite_rect.x),
                    y=_rounded(floating.sprite_rect.y),
                )
                for floating in game.floating_items[:MAX_SNAPSHOT_THINGS]
            ],
            mobs=[
                MobState(
                    id=mob_id,
                    kind=mob.kind.name,
                    x=_rounded(mob.body.x),
                    y=_rounded(mob.body.y),
                    facing_left=mob.facing_left,
                    hurt=mob.hurt > 0,
                    roosting=mob.roosting,
                    health=mob.health,
                    tamed=mob.tamed,
                    baby=mob.baby > 0,
                    sitting=mob.sitting,
                    love=mob.love > 0,
                    act=mob.act,
                )
                for mob_id, mob in islice(
                    game.mobs.items(), MAX_SNAPSHOT_THINGS
                )
            ],
            projectiles=[
                ProjectileState(
                    item=arrow.item,
                    x=_rounded(arrow.x),
                    y=_rounded(arrow.y),
                    vx=_rounded(arrow.vx),
                    vy=_rounded(arrow.vy),
                    hostile=arrow.hostile,
                )
                for arrow in islice(
                    game.projectiles.values(), MAX_SNAPSHOT_THINGS
                )
            ],
            puddles=[
                PuddleState(x=puddle.x, y=puddle.y, left=puddle.ticks)
                for puddle in game.puddles[:MAX_SNAPSHOT_THINGS]
            ],
            deaths=[
                death_state(death) for death in deaths[:MAX_SNAPSHOT_SMALL]
            ],
            tiles=changes,
            walls=wall_changes,
            signs=signs,
            damage=[(x, y, left) for (x, y), left in tilemap.damage.items()],
            chunks=encode_chunks(tilemap, fresh),
        )

    def step(self) -> None:
        """Accept, read input, advance the game one tick, send the result."""
        self._accept()
        # Players who left go before new ones are welcomed, so a player who
        # comes straight back is not told their name is taken.
        for client in [c for c in self.clients if c.player_id is not None]:
            self._receive_safely(client)
        self._drop_closed()
        for client in [c for c in self.clients if c.player_id is None]:
            self._receive_safely(client)
        self._drop_closed()
        self._refresh_announcement()

        self._step_players()
        self.game.tick_world()
        self._say_announcements()
        self._send_unlocks()
        for client in self.clients:
            if client.player_id is None or client.ended:
                continue
            if self.game.players[client.player_id].inventory.seen_fresh:
                self._send_seen(client)
        self._offer_signs()

        snapshot = self._snapshot()
        others = {state.id: for_others(state) for state in snapshot.players}
        for client in self.clients:
            if client.player_id is not None:
                self._send_tick(client, client.player_id, snapshot, others)
        for client in self.clients:
            client.connection.flush()

    def _say_announcements(self) -> None:
        """Tell everyone what the game announced this tick."""
        for text in self.game.announcements:
            self.say(
                text, self.game.announcement_kinds.get(text, ChatKind.SYSTEM)
            )
        self.game.announcements.clear()
        self.game.announcement_kinds.clear()

    def _send_tick(
        self,
        client: _Client,
        player_id: int,
        snapshot: Snapshot,
        others: dict[int, PlayerState],
    ) -> None:
        """Send one player what is around them and what they carry.

        `others` holds each player as the other players are told of them.
        """
        player = self.game.players[player_id]
        body = player.body
        reach = send_reach(self.game.views.get(player_id, DEFAULT_VIEW))
        near = nearby(
            snapshot, body.x, body.y, reach, self.content.game.tile_size
        )
        client.connection.send(
            near.model_copy(
                update={
                    "ack": client.ack,
                    "damage": crack_changes(client.sent_damage, near.damage),
                    "players": [
                        state if state.id == player_id else others[state.id]
                        for state in near.players
                    ],
                }
            )
        )
        key = inventory_key(player.inventory)
        if key != client.sent_inventory:
            client.connection.send(inventory_state(player.inventory))
            client.sent_inventory = key
        chest_state = self._chest_state(client)
        if chest_state is not None:
            client.connection.send(chest_state)
        self._send_map(client)

    def _refresh_announcement(self) -> None:
        """Tell the network how many players there are, when it changes."""
        counts = (self.player_count, self.max_players)
        if self.announcer is not None and counts != self._announced:
            self._announced = counts
            self.announcer.update(*counts)

    def _offer_signs(self) -> None:
        """Open the text box of whoever just put up a sign."""
        for player_id, (x, y) in self.game.new_signs:
            for client in self.clients:
                if client.player_id == player_id:
                    client.connection.send(SignEdit(x=x, y=y))
        self.game.new_signs.clear()

    @cached_property
    def saver(self) -> BackgroundSaver:
        """Writes the world files `save_in_background` asks for."""
        return BackgroundSaver()

    def save(self, path: Path, owner: str | None = None) -> None:
        """Save the world, with every player's inventory, as `self.name`.

        Waits for a save that runs in the background first, so the file
        ends up as the world is now.

        `owner` is the host of a single player world.
        """
        snapshot = self._snapshot_world(owner)
        self.saver.run_now(lambda: snapshot.write(path))
        self._write_chat()

    def save_in_background(self, path: Path, owner: str | None = None) -> None:
        """Save the world without stopping the game: for autosaves.

        Only a quick copy of what changed is made here; compressing and
        writing happen on another thread, one save at a time. A save asked
        for while one runs replaces the one waiting. A failure is logged
        and told by `saver.take_error`. `save` waits for it.

        `owner` is the host of a single player world.
        """
        snapshot = self._snapshot_world(owner)
        self.saver.submit(lambda: snapshot.write(path))
        self._write_chat()

    def _snapshot_world(self, owner: str | None) -> WorldSnapshot:
        """Copy the world as it is, for a world file.

        Returns:
            WorldSnapshot: The world, to write whenever.

        """
        slime_kills, boss_counts, boss_day = self.game.boss_progress()
        return snapshot_world(
            self.name,
            self.game.tilemap,
            self.game.inventories(),
            owner,
            self.game.chest_contents(),
            self.game.clock,
            slime_kills,
            boss_day,
            self.game.pets(),
            self.game.sign_texts(),
            self.game.rally_tile(),
            friends_open=self.friends_open,
            mode=self.saved_mode,
            difficulty=self.game.difficulty,
            cheats=self.game.setup.cheats,
            boss_counts=boss_counts,
            furnaces=self.game.furnace_fires(),
        )

    def _write_chat(self) -> None:
        """Add the chat lines that waited for a save to the log."""
        if self.chat_path is not None:
            for kind, sender, text in self._unsaved_chat:
                append_line(self.chat_path, kind, sender, text)
            self._unsaved_chat.clear()

    def stop_listening(self) -> None:
        """Stop accepting and announcing. Connected players stay."""
        if self.announcer is not None:
            # Its goodbyes take a moment: not on the thread that draws.
            self.announcer.close(wait=False)
            self.announcer = None
        if self.listener is not None:
            self.listener.close()
            self.listener = None
        for acceptor in self.acceptors:
            acceptor.close()
        self.acceptors.clear()

    def close(self, reason: str = "The server closed") -> None:
        """Say goodbye to everyone and stop."""
        LOGGER.info(
            "Closing the server (%s); %d connected", reason, len(self.clients)
        )
        for client in self.clients:
            client.connection.send(Goodbye(reason=reason))
            client.connection.close(reason)
        self._drop_closed()
        self.stop_listening()
