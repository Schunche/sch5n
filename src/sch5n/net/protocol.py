# Copyright (c) 2026 Schunche
"""Messages exchanged by the server and its clients.

Every message is a JSON object with a `type` field. Clients send
`Hello` first; the server answers with `Welcome` (the whole world) or
`Reject`. Then clients send their input every tick and the server sends
back a `Snapshot` of everything that moves every tick.
"""

from __future__ import annotations

import base64
import hashlib
import json
import zlib
from enum import StrEnum
from itertools import starmap
from typing import TYPE_CHECKING, Annotated, Literal, cast

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from sch5n.game.chat import ChatKind
from sch5n.game.config import MAX_NAME_LENGTH, Difficulty, GameMode
from sch5n.game.worldmap import MAX_COORDINATE, MAX_WAYPOINT_NAME
from sch5n.world.tilemap import CHUNK_SIZE, Chunk

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sch5n.game.content import Content
    from sch5n.world.tilemap import TileMap

PROTOCOL_VERSION = 49
"""Raised whenever messages change incompatibly."""
MAX_PING = 60_000
"""Largest round trip a client may report, in milliseconds."""
MAX_CLIENT_FRAME = 4096
"""Largest message a client may send, in bytes."""
MAX_SPREAD = 128
"""Most slots one inventory message may name."""
MAX_SERVER_FRAME = 256 * 1024 * 1024
"""Largest message a server may send, in bytes. Welcome carries the
world."""
MAX_ITEM_NAME = 64
"""Longest item name a client may send."""
MAX_WELCOME_CHUNKS = 1 << 17
"""Most chunks a welcome may carry. A world of generated land holds about
six chunks to the 32 tiles of its width, so this is a world over 600,000
tiles wide that was walked end to end (and a message of about 100 MB)."""
MAX_WELCOME_SIGNS = 1 << 17
"""Most signs a welcome may name."""
MAX_SNAPSHOT_THINGS = 20_000
"""Most creatures, dropped items, missiles or puddles one snapshot may
show, far more than the world lets live near a player."""
MAX_SNAPSHOT_TILES = 250_000
"""Most changed tiles or walls one snapshot may carry; an explosion changes
hundreds."""
MAX_SNAPSHOT_CHUNKS = 4096
"""Most chunks one snapshot may carry; a player who travels far makes a
few dozen at a time."""
MAX_SNAPSHOT_SMALL = 4096
"""Most signs, cracks, deaths or players one snapshot may list."""
MAX_LIST = 4096
"""Most entries of the short lists of the other messages (slots, ids, items,
waypoints, effects), several times what any of them holds."""
_TILES = CHUNK_SIZE * CHUNK_SIZE


class ProtocolError(ValueError):
    """A peer sent something that is not a valid message."""


class _Message(BaseModel):
    # NaN and infinity are valid JSON to Python; a position of NaN would
    # crash the physics of whoever reads it.
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


# Client to server.


class Hello(_Message):
    """First message of a client: who it is and what it runs."""

    type: Literal["hello"] = "hello"
    protocol: int
    content: str
    """`content_fingerprint` of the client's blocks and items."""
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    steam_id: int | None = Field(default=None, ge=0, lt=2**64)
    """The player's Steam id. Only believed from the host's own client;
    players joining through Steam are known by the connection."""


class InputMessage(_Message):
    """What a player does this tick. See `TickInput`."""

    type: Literal["input"] = "input"
    seq: int = Field(default=0, ge=0)
    """Counts up by one per input. Snapshots acknowledge it."""
    move_x: int = Field(default=0, ge=-1, le=1)
    jump: bool = False
    jump_held: bool = False
    sprint: bool = False
    use: bool = False
    place: bool = False
    target: tuple[int, int] | None = None
    view: tuple[int, int] | None = Field(default=None)
    ping: int | None = Field(default=None, ge=0, le=MAX_PING)
    """The client's round trip in milliseconds, for the player list."""
    """Width and height in world pixels of what the player can see. The
    server never spawns creatures inside it."""


class InventoryAction(StrEnum):
    """Something done in the inventory GUI."""

    SELECT = "select"
    """Select hotbar slot `index`."""
    SCROLL = "scroll"
    """Move the hotbar selection by `index` slots."""
    LEFT_CLICK = "left_click"
    RIGHT_CLICK = "right_click"
    CLOSE = "close"
    """The inventory was closed: the cursor and crafting stacks go back."""
    CRAFTING_LEFT_CLICK = "crafting_left_click"
    """Like `LEFT_CLICK`, on slot `index` of the crafting grid."""
    CRAFTING_RIGHT_CLICK = "crafting_right_click"
    CRAFT = "craft"
    """Take the crafting result onto the cursor."""
    CRAFT_ALL = "craft_all"
    """Craft as much as possible into the inventory."""
    STOW_CRAFTING = "stow_crafting"
    """Move slot `index` of the crafting grid into the inventory."""
    QUICK_MOVE = "quick_move"
    """Shift click slot `index`: into the open chest, onto the body, or
    between the hotbar and the rest."""
    ARMOR_CLICK = "armor_click"
    """Wear or take off armor: click slot `index` of the armor slots."""
    ARMOR_QUICK = "armor_quick"
    """Shift click armor slot `index`: the piece goes into the inventory."""
    SPREAD = "spread"
    """Share the cursor stack evenly among `slots`. See
    `Inventory.spread`."""
    SPREAD_SINGLE = "spread_single"
    """Put one item of the cursor stack into each of `slots`."""
    FILL_RECIPE = "fill_recipe"
    """Lay out recipe number `index` in the crafting grid."""
    FILL_RECIPE_ALL = "fill_recipe_all"
    """Like `FILL_RECIPE`, with as many sets as the inventory holds."""
    TRASH = "trash"
    """Destroy the stack on the cursor for good, in the trash slot."""
    DROP = "drop"
    """Throw the selected hotbar stack: `index` 1 throws one item, 0 all."""
    DROP_SLOT = "drop_slot"
    """Throw one item of inventory slot `index`, hovered in the open
    inventory."""
    DROP_SLOT_ALL = "drop_slot_all"
    """Like `DROP_SLOT`, with the whole stack."""
    DROP_CHEST = "drop_chest"
    """Throw one item of slot `index` of the open chest, if in reach."""
    DROP_CHEST_ALL = "drop_chest_all"
    """Like `DROP_CHEST`, with the whole stack."""
    DROP_CURSOR = "drop_cursor"
    """Throw one item of the stack on the cursor."""
    DROP_CURSOR_ALL = "drop_cursor_all"
    """Like `DROP_CURSOR`, with the whole stack."""
    GATHER = "gather"
    """Collect matching items into slot `index`, numbered like `slots`."""
    TAKE_ITEM = "take_item"
    """Creative only: put a full stack of the message's `item` on the
    cursor."""
    TAKE_ITEM_QUICK = "take_item_quick"
    """Creative only: like `TAKE_ITEM`, but the stack goes straight into the
    inventory."""
    SORT = "sort"
    """Merge and order the backpack. The hotbar stays as it is."""
    SORT_CHEST = "sort_chest"
    """Merge and order the open storage block, if it is in reach."""


class InventoryMessage(_Message):
    """An inventory action of the player."""

    type: Literal["inventory"] = "inventory"
    action: InventoryAction
    index: int = 0
    slots: tuple[int, ...] = Field(default=(), max_length=MAX_SPREAD)
    """Slots numbered through the inventory, then the crafting grid."""
    item: str = Field(default="", max_length=MAX_ITEM_NAME)
    """Item name for `TAKE_ITEM`."""


class ChatSend(_Message):
    """A player says something. The server cleans and limits the text."""

    type: Literal["chat"] = "chat"
    text: str


class MapPing(_Message):
    """The player pings a tile of the world map, for every player to see.

    The server limits how often.
    """

    type: Literal["map_ping"] = "map_ping"
    x: int = Field(ge=-MAX_COORDINATE, le=MAX_COORDINATE)
    y: int = Field(ge=-MAX_COORDINATE, le=MAX_COORDINATE)


class WaypointSet(_Message):
    """The player puts a named waypoint on a tile of their own map.

    A waypoint already on the tile is renamed. The server cleans the name
    and limits how many a player has.
    """

    type: Literal["waypoint_set"] = "waypoint_set"
    x: int = Field(ge=-MAX_COORDINATE, le=MAX_COORDINATE)
    y: int = Field(ge=-MAX_COORDINATE, le=MAX_COORDINATE)
    name: str = Field(max_length=MAX_WAYPOINT_NAME * 4)


class WaypointRemove(_Message):
    """The player takes the waypoint on a tile off their map."""

    type: Literal["waypoint_remove"] = "waypoint_remove"
    x: int = Field(ge=-MAX_COORDINATE, le=MAX_COORDINATE)
    y: int = Field(ge=-MAX_COORDINATE, le=MAX_COORDINATE)


class ChestOpen(_Message):
    """The player opens the storage block at a tile."""

    type: Literal["chest_open"] = "chest_open"
    x: int
    y: int


class SignWrite(_Message):
    """The player writes on the sign at a tile. The server limits the text."""

    type: Literal["sign_write"] = "sign_write"
    x: int
    y: int
    text: str


class SignEdit(_Message):
    """The player just put up the sign at a tile: open the text box."""

    type: Literal["sign_edit"] = "sign_edit"
    x: int
    y: int


class ChestClick(_Message):
    """A click on slot `index` of the open chest.

    It works like an inventory click. The server checks the index.
    """

    type: Literal["chest_click"] = "chest_click"
    index: int = Field(ge=0)
    right: bool = False
    quick: bool = False
    """Take the whole stack into the inventory, like a shift click."""


class ChestFill(_Message):
    """Lay out a smelting recipe in the open furnace's ore slot."""

    type: Literal["chest_fill"] = "chest_fill"
    item: str = Field(max_length=64)
    """The ore, as `smelting` names it."""
    maximum: bool = False
    """Fill the slot with as much as the inventory holds."""


class ChestClose(_Message):
    """The player closes the chest."""

    type: Literal["chest_close"] = "chest_close"


class LeaveBed(_Message):
    """The player gets out of bed."""

    type: Literal["leave_bed"] = "leave_bed"


class TypingState(_Message):
    """Whether the player has the chat open, for the name tag others see.

    Sent when it changes, and repeated now and then while it is on.
    """

    type: Literal["typing"] = "typing"
    typing: bool


class Goodbye(_Message):
    """The sender is leaving. Either side may send it."""

    type: Literal["bye"] = "bye"
    reason: str = ""


# Server to client.


class ChunkData(_Message):
    """One chunk of tiles: zlib compressed arrays, base64 encoded."""

    x: int
    y: int
    blocks: str
    """Little endian uint16 block ids, row by row."""
    variants: str
    """uint8 texture variants, row by row."""
    walls: str = ""
    """uint8 background wall ids, row by row. Empty when the chunk has no
    walls."""


class Welcome(_Message):
    """The client joined: its player and the world."""

    type: Literal["welcome"] = "welcome"
    player_id: int
    server_name: str
    chunks: list[ChunkData] = Field(max_length=MAX_WELCOME_CHUNKS)
    horizon: float | None = None
    """World y where the sky begins, `None` to work it out from `chunks`."""
    surface: float | None = None
    """World y of the typical ground, where the underground starts; `None`
    to use the horizon."""
    signs: list[tuple[int, int, str]] = Field(
        default=[], max_length=MAX_WELCOME_SIGNS
    )
    """The writing on every sign: `(x, y, text)`."""
    mode: GameMode = GameMode.SURVIVAL
    """How forgiving the game is, for how players move and what the screen
    shows."""
    floor: int | None = None
    """First row of the world's hard floor, `None` if it has none. See
    `TileMap.floor`; the client's prediction needs it to agree."""
    difficulty: Difficulty = Difficulty.NORMAL
    """How hard the creatures and hunger are, for showing to players."""
    cheats: bool = False
    """Whether the host may use cheat commands, for the command hints."""


class Reject(_Message):
    """The client may not join."""

    type: Literal["reject"] = "reject"
    reason: str


class SwingState(_Message):
    """An item swing in progress. See `Swing`."""

    item: str | None
    """The item in the hand; `None` for a bare hand."""
    age: int
    duration: int
    style: int = 0
    punch: bool = False


class HookInfo(_Message):
    """A grappling hook a player has out."""

    x: float
    y: float
    state: str
    """A `grapple.HookState` value."""
    vx: float = 0.0
    """Pixels per tick the hook moves, sideways. Its direction is the
    way the tip points."""
    vy: float = 0.0
    left: float = 0.0
    """Pixels it may still fly before it turns back."""
    tile: tuple[int, int] | None = None
    """The solid tile a latched hook is stuck in."""


class EffectState(_Message):
    """A status effect on a player."""

    kind: str
    ticks: int
    strength: int = 1


class PlayerState(_Message):
    """Where a player is and what it is doing."""

    id: int
    name: str = Field(max_length=MAX_NAME_LENGTH)
    x: float
    y: float
    vx: float
    vy: float
    ping: int | None = None
    """Round trip in milliseconds the player's client reports."""
    facing_left: bool
    action: str
    action_age: int = 0
    """Not sent any more, and not read: only a counter that changed every
    tick and was a tenth of a quiet snapshot."""
    swing: SwingState | None = None
    jumps: int = 0
    air_time: int = 0
    jump_hold: int = 0
    jump_speed: float = 0.0
    jump_buffer: int = 0
    """Ticks a jump pressed in the air still waits for the ground."""
    hurt_cooldown: int = 0
    """Ticks left in which creatures cannot hurt the player."""
    wall_slide: bool = False
    sleeping: bool = False
    use_cooldown: int = 0
    health: int = 20
    hunger: int = 20
    effects: list[EffectState] = Field(default=[], max_length=MAX_LIST)
    deaths: int = 0
    hook: HookInfo | None = None
    """The grappling hook the player has out, if any."""
    typing: bool = False
    """Whether the player has the chat open."""
    biome: str = ""
    """Name of the biome the player is in, empty when the world has none."""
    cave: bool = False
    """Whether the player is deep underground."""
    host: bool = False
    """Whether the player hosts the game."""
    steam_id: int | None = None
    """The player's Steam id when Steam vouches for it, so viewers can show
    their own nickname for the player."""


class ItemState(_Message):
    """A dropped item: sprite position and contents."""

    item: str
    amount: int
    x: float
    y: float


class MobState(_Message):
    """A creature."""

    id: int = 0
    """Stays the same for as long as the creature lives."""
    kind: str
    x: float
    y: float
    facing_left: bool = False
    hurt: bool = False
    roosting: bool = False
    """A bat hanging from a block."""
    health: int = 0
    """Health left. Zero means it is not told."""
    tamed: bool = False
    """A wolf that follows players."""
    baby: bool = False
    """A young creature, drawn small."""
    sitting: bool = False
    """A tamed wolf told to stay put."""
    love: bool = False
    """An adult in the mood to breed."""
    act: str = ""
    """The move a boss is making, see `mobs.ACT_WOBBLE`; empty if none."""


class PuddleState(_Message):
    """A puddle of sticky jelly."""

    x: float
    y: float
    left: int
    """Ticks until it has dried up."""


class ProjectileState(_Message):
    """An arrow in flight."""

    item: str
    x: float
    y: float
    vx: float
    vy: float
    hostile: bool = False


class DeathState(_Message):
    """Something that died this tick, for the client to show it going."""

    kind: str = Field(max_length=64)
    """Kind of creature, or `player`."""
    x: float
    y: float
    w: float = Field(ge=0, le=1024)
    h: float = Field(ge=0, le=1024)
    facing_left: bool = False
    baby: bool = False
    mob: int | None = None
    """Id the creature had."""
    player: int | None = None
    """Id of the player that died."""


class Snapshot(_Message):
    """Everything that moves, sent every tick."""

    type: Literal["snapshot"] = "snapshot"
    tick: int
    clock: int = 0
    """Ticks the day and night count, see `Game.clock`."""
    ack: int | None = None
    """`seq` of the receiver's last input the server applied, `None`
    before the first. The receiver replays its later inputs on top."""
    wind: float
    weather: str = ""
    """Kind of weather the host set, empty for natural weather."""
    difficulty: Difficulty = Difficulty.NORMAL
    """The world's difficulty now, which its host may change."""
    players: list[PlayerState] = Field(max_length=MAX_SNAPSHOT_SMALL)
    items: list[ItemState] = Field(max_length=MAX_SNAPSHOT_THINGS)
    mobs: list[MobState] = Field(default=[], max_length=MAX_SNAPSHOT_THINGS)
    projectiles: list[ProjectileState] = Field(
        default=[], max_length=MAX_SNAPSHOT_THINGS
    )
    puddles: list[PuddleState] = Field(
        default=[], max_length=MAX_SNAPSHOT_THINGS
    )
    deaths: list[DeathState] = Field(default=[], max_length=MAX_SNAPSHOT_SMALL)
    """What died since the last snapshot, near the player."""
    tiles: list[tuple[int, int, int, int]] = Field(
        default=[], max_length=MAX_SNAPSHOT_TILES
    )
    """Tiles changed since the last snapshot: `(x, y, block, variant)`."""
    walls: list[tuple[int, int, int]] = Field(
        default=[], max_length=MAX_SNAPSHOT_TILES
    )
    """Walls changed since the last snapshot: `(x, y, wall)`, 0 for none."""
    damage: list[tuple[int, int, float]] = Field(
        default=[], max_length=MAX_SNAPSHOT_SMALL
    )
    """Partially broken tiles that changed since the last snapshot:
    `(x, y, remaining durability)`, 0 once the tile is whole or out of
    sight."""
    chunks: list[ChunkData] = Field(default=[], max_length=MAX_SNAPSHOT_CHUNKS)
    """Chunks the terrain made since the last snapshot, as they are now."""
    signs: list[tuple[int, int, str]] = Field(
        default=[], max_length=MAX_SNAPSHOT_SMALL
    )
    """Signs written on or broken since the last snapshot: `(x, y, text)`,
    empty text for none."""


class StackState(_Message):
    """An item stack."""

    item: str
    amount: int
    wear: int = 0


class InventoryState(_Message):
    """The client's own inventory, sent whenever it changes."""

    type: Literal["inventory_state"] = "inventory_state"
    slots: list[StackState | None] = Field(max_length=MAX_LIST)
    cursor: StackState | None
    selected: int
    crafting: list[StackState | None] = Field(max_length=MAX_LIST)
    armor: list[StackState | None] = Field(default=[], max_length=MAX_LIST)
    stations: list[str] = Field(default=[], max_length=MAX_LIST)
    """Crafting stations in reach, which some recipes need."""


class ChestState(_Message):
    """The chest a player has open. `slots` is `None` once it closed."""

    type: Literal["chest_state"] = "chest_state"
    x: int = 0
    y: int = 0
    slots: list[StackState | None] | None = Field(
        default=None, max_length=MAX_LIST
    )
    fuel: int = 0
    """For a furnace: percent of the burning fuel left."""
    progress: int = 0
    """For a furnace: percent of the current item smelted."""


class AchievementState(_Message):
    """The client's own achievements.

    Sent on joining, and again whenever it unlocks some, with `fresh` set.
    """

    type: Literal["achievement_state"] = "achievement_state"
    unlocked: list[str] = Field(default=[], max_length=MAX_LIST)
    """Ids of every achievement the player has."""
    fresh: list[str] = Field(default=[], max_length=MAX_LIST)
    """Ids that were just unlocked, for the client to celebrate."""


class SeenState(_Message):
    """Every item the client's player has ever held, for the recipe book.

    Sent on joining, and again whenever the player holds something new.
    """

    type: Literal["seen_state"] = "seen_state"
    items: list[str] = Field(default=[], max_length=MAX_LIST)
    """Names of the items."""


class ChatMessage(_Message):
    """A line of chat, sent to everyone it concerns."""

    type: Literal["chat_message"] = "chat_message"
    kind: ChatKind = ChatKind.CHAT
    sender: str = ""
    """Name of the speaking player, or of the one who joined or left."""
    text: str = ""
    target: str = ""
    """For a whisper: name of the player it is for."""
    stamp: int = 0
    """When the line was said, in seconds since 1970; zero when unknown."""


class MapState(_Message):
    """What the client's own world map shows besides the world.

    Sent on joining, and again whenever a waypoint, the death point or the
    bed changes.
    """

    type: Literal["map_state"] = "map_state"
    explored: str | None = None
    """The land the player has seen, packed by `Explored.pack`; `None` when
    it is not sent again, because the client keeps its own."""
    waypoints: list[tuple[int, int, str]] = Field(
        default=[], max_length=MAX_LIST
    )
    """The player's waypoints: `(x, y, name)`."""
    death: tuple[int, int] | None = None
    """Tile where the player last died."""
    home: tuple[int, int] | None = None
    """Tile of the player's bed."""
    spawn: tuple[int, int] | None = None
    """Tile new players appear at."""
    rally: tuple[int, int] | None = None
    """Tile of the rally banner the world's players gather at."""


class MapPingEvent(_Message):
    """A player pinged a tile of the map, for everyone to see."""

    type: Literal["map_ping_event"] = "map_ping_event"
    x: int
    y: int
    sender: str = Field(default="", max_length=MAX_NAME_LENGTH)
    """Name of the player who pinged."""


type ClientMessage = Annotated[
    Hello
    | InputMessage
    | InventoryMessage
    | ChatSend
    | MapPing
    | WaypointSet
    | WaypointRemove
    | ChestOpen
    | SignWrite
    | ChestClick
    | ChestFill
    | ChestClose
    | LeaveBed
    | TypingState
    | Goodbye,
    Field(discriminator="type"),
]
type ServerMessage = Annotated[
    Welcome
    | Reject
    | Snapshot
    | InventoryState
    | ChestState
    | SignEdit
    | AchievementState
    | SeenState
    | MapState
    | MapPingEvent
    | ChatMessage
    | Goodbye,
    Field(discriminator="type"),
]
type Message = ClientMessage | ServerMessage

_CLIENT_MESSAGES: TypeAdapter[ClientMessage] = TypeAdapter(ClientMessage)
_SERVER_MESSAGES: TypeAdapter[ServerMessage] = TypeAdapter(ServerMessage)


def encode(message: BaseModel) -> bytes:
    """Serialize a message.

    Returns:
        bytes: UTF-8 JSON.

    """
    return message.model_dump_json().encode()


def decode_client_message(data: bytes) -> ClientMessage:
    """Parse a message sent by a client.

    Returns:
        ClientMessage: The message.

    Raises:
        ProtocolError: It is not a valid client message.

    """
    try:
        return _CLIENT_MESSAGES.validate_json(data)
    except ValidationError as error:
        msg = f"Invalid client message: {error.error_count()} errors"
        raise ProtocolError(msg) from error


def decode_server_message(data: bytes) -> ServerMessage:
    """Parse a message sent by a server.

    Returns:
        ServerMessage: The message.

    Raises:
        ProtocolError: It is not a valid server message.

    """
    try:
        return _SERVER_MESSAGES.validate_json(data)
    except ValidationError as error:
        msg = f"Invalid server message: {error.error_count()} errors"
        raise ProtocolError(msg) from error


def content_fingerprint(content: Content) -> str:
    """Hash of everything both sides must agree on: block ids and items.

    Returns:
        str: Hex digest.

    """
    blocks = sorted((block.id, block.name) for block in content.blocks)
    walls = sorted((wall.id, wall.name) for wall in content.blocks.walls)
    items = sorted(item.name for item in content.items)
    recipes = [recipe.model_dump() for recipe in content.recipes]
    smelting = [
        content.smelting[name].model_dump()
        for name in sorted(content.smelting)
    ]
    data = json.dumps([blocks, walls, items, recipes, smelting]).encode()
    return hashlib.sha256(data).hexdigest()[:16]


def _pack(array: np.ndarray) -> str:
    return base64.b64encode(zlib.compress(array.tobytes())).decode("ascii")


def _unpack(text: str, dtype: str) -> np.ndarray:
    limit = _TILES * np.dtype(dtype).itemsize
    try:
        inflater = zlib.decompressobj()
        # Bounded, so a hostile server cannot inflate a zip bomb.
        raw = inflater.decompress(
            base64.b64decode(text, validate=True), limit + 1
        )
    except (ValueError, zlib.error) as error:
        msg = "Corrupt chunk data"
        raise ProtocolError(msg) from error
    if len(raw) != limit:
        msg = "Chunk data has the wrong size"
        raise ProtocolError(msg)
    array = np.frombuffer(raw, dtype=dtype)
    return array.reshape(CHUNK_SIZE, CHUNK_SIZE).copy()


def _packed(key: tuple[int, int], chunk: Chunk) -> ChunkData:
    """Pack a chunk, or take what it was packed to if it has not changed.

    Returns:
        ChunkData: The chunk as it is now.

    """
    saved = chunk.packed
    if saved is not None and saved[0] == chunk.revision:
        return cast("ChunkData", saved[1])
    data = ChunkData(
        x=key[0],
        y=key[1],
        blocks=_pack(chunk.blocks.astype("<u2")),
        variants=_pack(chunk.variants),
        walls=_pack(chunk.walls) if chunk.walled else "",
    )
    chunk.packed = (chunk.revision, data)
    return data


def encode_chunks(
    tilemap: TileMap, keys: Iterable[tuple[int, int]] | None = None
) -> list[ChunkData]:
    """Pack chunks of a tilemap: all, or those at `keys` that exist.

    A chunk that has not changed since it was last packed is not packed
    again, so every welcome after the first is cheap, also in a big world.

    Returns:
        list[ChunkData]: The chunks.

    """
    return list(
        starmap(
            _packed,
            tilemap.chunks.items()
            if keys is None
            else (
                (key, tilemap.chunks[key])
                for key in keys
                if key in tilemap.chunks
            ),
        )
    )


def decode_chunks(chunks: list[ChunkData], tilemap: TileMap) -> None:
    """Fill `tilemap` with packed chunks.

    Raises:
        ProtocolError: A chunk is corrupt or has unknown blocks.

    """
    known = len(tilemap.blocks)
    known_walls = tilemap.blocks.wall_count()
    for data in chunks:
        blocks = _unpack(data.blocks, "<u2").astype(np.uint16)
        if blocks.size and int(blocks.max()) >= known:
            msg = "Chunk has unknown blocks"
            raise ProtocolError(msg)
        walls = _unpack(data.walls, "u1") if data.walls else None
        if walls is not None and int(walls.max()) >= known_walls:
            msg = "Chunk has unknown walls"
            raise ProtocolError(msg)
        filled = int(np.count_nonzero(blocks))
        if filled or walls is not None:
            chunk = Chunk(blocks, _unpack(data.variants, "u1"), filled)
            if walls is not None:
                chunk.walls = walls
                chunk.count_walls()
            # A renderer that cached a mesh of the chunk this one replaces
            # must see a newer revision, or it would keep the old picture.
            if (before := tilemap.chunks.get((data.x, data.y))) is not None:
                chunk.revision = before.revision + 1
            tilemap.chunks[data.x, data.y] = chunk
            if tilemap.on_chunk is not None:
                tilemap.on_chunk(data.x, data.y)
