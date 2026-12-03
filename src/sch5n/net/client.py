# Copyright (c) 2026 Schunche
"""The client's end of a game: talks to a server and mirrors its world.

The mirror has the same shape as `Game` where drawing needs it
(`tilemap`, `players`, `floating_items`, `ambience`, `horizon`), so the
world renderer draws either. Leaves, clouds and wind streaks are cosmetic
and simulated here, blown by the server's wind.

The client's own player is predicted: every input moves it right away,
with the same code the server runs. Each snapshot says which inputs the
server has applied; the player is put where the server has it and the
newer inputs are replayed on top. As long as nothing unforeseen happens,
like another player building a wall in its way, the result is exactly
where the server will put it, so lag delays only what others do.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum
from time import monotonic
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.ambient import Ambience, nearest
from sch5n.game.chat import CHAT_HISTORY, MAX_CHAT_LENGTH, sanitize
from sch5n.game.config import DEFAULT_PORT, MAX_PORT, MAX_SERVER_NAME
from sch5n.game.content import AIR
from sch5n.game.death import PLAYER, Death, note
from sch5n.game.effects import Effect, EffectKind
from sch5n.game.floating_item import FloatingItem
from sch5n.game.grapple import Hook, HookState
from sch5n.game.inventory import (
    CRAFTING_SIDE,
    MAX_CRAFTING_SIDE,
    Inventory,
    ItemStack,
)
from sch5n.game.jelly import Puddle
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.ore_host import ore_host
from sch5n.game.player import Action, Player, Swing
from sch5n.game.player_particles import PlayerParticles
from sch5n.game.projectiles import Projectile
from sch5n.game.session import (
    MAX_SIGN,
    can_sprint,
    face_target,
    fly_hook,
    mob_at,
    punch_swing,
    swing_tool,
    throw_hook,
)
from sch5n.game.water_particles import WaterParticles
from sch5n.game.worldmap import Explored, Waypoint, clean_waypoint_name
from sch5n.i18n import tr
from sch5n.log.logger import LOGGER
from sch5n.net.connection import SocketConnection
from sch5n.net.jitter import PingMeter, SnapshotBuffer
from sch5n.net.notices import SILENT, describe_connect_error
from sch5n.net.protocol import (
    MAX_PING,
    MAX_SERVER_FRAME,
    PROTOCOL_VERSION,
    AchievementState,
    ChatMessage,
    ChatSend,
    ChestClick,
    ChestClose,
    ChestFill,
    ChestOpen,
    ChestState,
    Goodbye,
    Hello,
    InputMessage,
    InventoryAction,
    InventoryMessage,
    InventoryState,
    LeaveBed,
    MapPing,
    MapPingEvent,
    MapState,
    ProtocolError,
    Reject,
    SeenState,
    SignEdit,
    SignWrite,
    Snapshot,
    TypingState,
    WaypointRemove,
    WaypointSet,
    Welcome,
    content_fingerprint,
    decode_chunks,
    decode_server_message,
)
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sch5n.game.content import Content
    from sch5n.game.inventory import Slot
    from sch5n.game.session import TickInput
    from sch5n.math.rect import Rect
    from sch5n.net.connection import Connection
    from sch5n.net.protocol import (
        ClientMessage,
        DeathState,
        HookInfo,
        MobState,
        PlayerState,
        ServerMessage,
        StackState,
    )

    type ClientSide = Connection[ClientMessage, ServerMessage]

CONNECT_TIMEOUT = 5.0
"""Seconds to wait for a server to accept the connection."""
SILENCE_TIMEOUT = 20.0
"""Seconds without a word from the server after which it is taken to be
gone. It sends something every tick, so silence this long is a connection
that died without a goodbye, as when the network of a laptop goes: the
world would stay frozen until the system gave up on the connection, which
can take many minutes."""
MAX_SHOWN_PINGS = 32
"""Most pings remembered at once."""
MAX_VARIANT = 255
"""Variants are stored as uint8."""


MAX_LINE = 1000
"""Longest chat text taken from a server, in characters. The server limits
what players say far below this."""
MAX_SPEAKER = 100
"""Longest sender or target of a chat line taken from a server."""


def _trimmed(message: ChatMessage) -> ChatMessage:
    """Cut what a server says in chat to what can be shown.

    Returns:
        ChatMessage: The message, itself if it is short enough.

    """
    if (
        len(message.text) <= MAX_LINE
        and len(message.sender) <= MAX_SPEAKER
        and len(message.target) <= MAX_SPEAKER
    ):
        return message
    return message.model_copy(
        update={
            "text": message.text[:MAX_LINE],
            "sender": message.sender[:MAX_SPEAKER],
            "target": message.target[:MAX_SPEAKER],
        }
    )


def parse_address(
    text: str, default_port: int = DEFAULT_PORT
) -> tuple[str, int]:
    """Split `host:port`. The port is optional; IPv6 hosts use brackets.

    An address without a port gets `default_port`.

    Returns:
        tuple[str, int]: Host and port.

    Raises:
        ValueError: The text is not an address.

    """
    text = text.strip()
    if "://" in text:
        msg = tr("Type just the host and port, like example.org:47315")
        raise ValueError(msg)
    if text.startswith("["):
        host, closed, rest = text[1:].partition("]")
        if not closed:
            msg = tr("The address is missing a closing ]")
            raise ValueError(msg)
        if rest and not rest.startswith(":"):
            msg = tr("The port must be a number from 1 to {max}", max=MAX_PORT)
            raise ValueError(msg)
        port_text = rest.removeprefix(":")
    elif text.count(":") == 1:
        host, _, port_text = text.partition(":")
    else:
        host, port_text = text, ""
        if text.count(":") > 1 and not _is_ipv6(text):
            msg = tr("Put an IPv6 address in brackets, like [::1]:47315")
            raise ValueError(msg)
    host = host.strip()
    if not host:
        msg = tr("Type the address of a server")
        raise ValueError(msg)
    port_text = port_text.strip()
    if not port_text:
        return host, default_port
    if (
        not (port_text.isdigit() and port_text.isascii())
        or not 0 < int(port_text) <= MAX_PORT
    ):
        msg = tr("The port must be a number from 1 to {max}", max=MAX_PORT)
        raise ValueError(msg)
    return host, int(port_text)


def _is_ipv6(text: str) -> bool:
    """Whether `text` is an IPv6 address, scope (`%eth0`) allowed.

    Returns:
        bool: True for an address that needs no brackets to be read.

    """
    try:
        ipaddress.IPv6Address(text)
    except ValueError:
        return False
    return True


MOB_MATCH_DISTANCE = 64.0
LOVE_SHOWN = 1
CRUMBS_HIT = 4
"""Crumbs a block gives off when it is hit but holds."""
CRUMBS_BROKEN = 22
"""Crumbs a block bursts into when it breaks."""
CRUMBS_WALL = 12
"""Crumbs a background wall bursts into when it is taken down."""
"""Ticks of mood a client gives a creature the server says is in love."""
"""Pixels a creature may move in a tick and still be the same one."""


def _hook(info: HookInfo) -> Hook:
    """Rebuild a hook from what the server says of it.

    Returns:
        Hook: The hook, flying the way it was.

    """
    return Hook(
        info.x,
        info.y,
        info.vx,
        info.vy,
        HookState(info.state),
        info.left,
        info.tile,
    )


class Dialer:
    """Connects to a server in the background, so the screen stays live."""

    def __init__(self, host: str, port: int) -> None:
        """Start connecting."""
        self.host = host
        self.port = port
        self._lock = threading.Lock()
        self._socket: socket.socket | None = None
        self._error: str | None = None
        self._cancelled = False
        threading.Thread(
            target=self._connect, name="sch5n-connect", daemon=True
        ).start()

    def _connect(self) -> None:
        try:
            sock = socket.create_connection(
                (self.host, self.port), timeout=CONNECT_TIMEOUT
            )
        except (OSError, UnicodeError) as error:
            if isinstance(error, UnicodeError):
                # A host like "." or an empty label is no name at all; the
                # resolver's own error for that is not an OSError.
                error = socket.gaierror(socket.EAI_NONAME, str(error))
            LOGGER.info(
                "Could not connect to %s:%s: %s", self.host, self.port, error
            )
            with self._lock:
                self._error = describe_connect_error(
                    error, self.host, self.port
                )
            return
        with self._lock:
            if self._cancelled:
                sock.close()
                return
            self._socket = sock

    @property
    def error(self) -> str | None:
        """Why connecting failed, once it did."""
        with self._lock:
            return self._error

    def take(self) -> ClientSide | None:
        """Take the connection, once established.

        Returns:
            ClientSide | None: The connection, `None` while connecting or
            after failing.

        """
        with self._lock:
            sock, self._socket = self._socket, None
        if sock is None:
            return None
        return SocketConnection(sock, decode_server_message, MAX_SERVER_FRAME)

    def cancel(self) -> None:
        """Give up, closing the connection if it gets established."""
        with self._lock:
            self._cancelled = True
            sock, self._socket = self._socket, None
        if sock is not None:
            sock.close()


def _stack(content: Content, state: StackState | None) -> Slot:
    if state is None:
        return None
    return ItemStack(content.items[state.item], state.amount, state.wear)


def _world_map(content: Content, welcome: Welcome) -> TileMap:
    """Make the empty map of a welcome, with the floor the server has.

    Returns:
        TileMap: The map, ready for the welcome's chunks.

    """
    tilemap = TileMap(content.blocks)
    tilemap.floor = welcome.floor
    return tilemap


@dataclass(frozen=True, slots=True)
class MapPingMark:
    """A ping a player placed on the map."""

    x: int
    y: int
    sender: str
    tick: int
    """Server tick it arrived at."""


MAX_MOB_HITS = 32
"""Most blows on creatures kept for the sounds."""


@dataclass(frozen=True, slots=True)
class MobHit:
    """A blow that landed on a creature, for the sounds. World pixels."""

    x: float
    y: float
    killed: bool = False
    kind: str = ""
    """Name of the creature's kind, for its voice."""
    mob: int = 0
    """Its id, which keeps its voice the same from one cry to the next."""
    baby: bool = False


@dataclass(frozen=True, slots=True)
class Roster:
    """What snapshots say about each player, by id, besides where they are."""

    pings: dict[int, int | None] = field(default_factory=dict)
    """Round trip of each player's client, in milliseconds."""
    places: dict[int, tuple[str, bool]] = field(default_factory=dict)
    """Biome and whether deep underground."""
    hosts: set[int] = field(default_factory=set)
    """Players who host the game."""
    steam_ids: dict[int, int] = field(default_factory=dict)
    """Steam ids Steam vouches for."""

    @classmethod
    def of(cls, states: Iterable[PlayerState]) -> Roster:
        """Read the roster off the players of a snapshot.

        Returns:
            Roster: Everyone in it.

        """
        listed = list(states)
        return cls(
            {state.id: state.ping for state in listed},
            {state.id: (state.biome, state.cave) for state in listed},
            {state.id for state in listed if state.host},
            {
                state.id: state.steam_id
                for state in listed
                if state.steam_id is not None
            },
        )


class ClientWorld:
    """What a client knows of the server's world."""

    rally: tuple[int, int] | None = None
    """Tile of the rally banner of the world."""
    mob_hits: list[MobHit]
    """Blows on creatures not heard yet, see `take_mob_hits`."""
    deaths: list[Death]
    """What died and was not shown going yet, see `take_deaths`."""

    @property
    def pings(self) -> dict[int, int | None]:
        """Round trip of each player's client, in milliseconds, by id."""
        return self.roster.pings

    def __init__(self, content: Content, welcome: Welcome) -> None:  # ruff: ignore[too-many-statements]
        """Build the world from the server's welcome.

        A `ProtocolError` from `decode_chunks` means the world data is
        invalid.
        """
        self.content = content
        self.config = content.game
        self.mode = welcome.mode
        """Game mode of the server, as its welcome said."""
        # Difficulty is kept up to date by the snapshots; cheats never change.
        self.difficulty = welcome.difficulty
        self.cheats = welcome.cheats
        self.local_id = welcome.player_id
        # A server chooses this text; it is shown and remembered.
        self.server_name = sanitize(welcome.server_name, MAX_SERVER_NAME)
        self.tilemap = _world_map(content, welcome)
        decode_chunks(welcome.chunks, self.tilemap)
        bounds = self.tilemap.bounds()
        self.horizon = (
            welcome.horizon
            if welcome.horizon is not None
            else (bounds[1] if bounds else 0) * self.config.tile_size
        )
        """World y of the top of the world, where the sky begins."""
        self.surface = (
            welcome.surface if welcome.surface is not None else self.horizon
        )
        """World y of the ground, below which the sky darkens."""
        self.ambience = Ambience(self.config, np.random.default_rng())
        self.player_particles = PlayerParticles(
            self.ambience, self.config.tile_size
        )
        self.water_particles = WaterParticles(
            self.ambience, self.config.tile_size
        )
        self.players: dict[int, Player] = {}
        self.floating_items: list[FloatingItem] = []
        self.projectiles: dict[int, Projectile] = {}
        """Arrows in flight, as of the last snapshot."""
        self.puddles: list[Puddle] = []
        self.tile_changes: list[tuple[int, int, int, int]] = []
        """`(x, y, old, new)` blocks of the last snapshot, for sounds."""
        self.tile_hits: list[tuple[int, int]] = []
        """Tiles that were hurt but held, in the last snapshot."""
        self.mob_hits, self.deaths = [], []
        self.mobs: dict[int, Mob] = {}
        self.inventory = Inventory(self.config.inventory.size)
        self.inventory.endless = self.mode.creative
        self.ticks = 0
        self.clock = 0  # ticks that tell the time of day
        self.weather = ""
        """Weather the host set, empty when it is natural."""
        self.prediction = True
        """Move the own player right away instead of waiting for the
        server."""
        self.pending: deque[tuple[int, TickInput]] = deque()
        """Inputs sent but not applied by the server yet, by `seq`."""
        self.chest: Inventory | None = None
        """The chest this player has open, as the server shows it."""
        self.chest_tile: tuple[int, int] | None = None
        self.furnace = (0, 0)
        """Percent of fuel left and of the item smelted, if it is a furnace."""
        self.signs: dict[tuple[int, int], str] = {
            (x, y): text[:MAX_SIGN] for x, y, text in welcome.signs if text
        }
        """The writing on signs, by tile."""
        self.roster = Roster()
        """What the snapshots say about each player besides where they are:
        round trip, biome and who hosts."""
        self.corrections = 0
        """Times the prediction differed from the server, for debugging."""
        self._slipped = (0.0, 0.0)
        """How far the server moved the own player from where it was, since
        `take_correction`."""

    def apply_map(self, state: MapState) -> None:
        """Take over what the server says of this player's world map.

        Raises:
            ProtocolError: The explored land cannot be read.

        """
        inventory = self.inventory
        if state.explored is not None:
            try:
                # What the player saw here already stays: the client marks
                # it too and may be ahead of what the server saved.
                inventory.explored.merge(Explored.unpack(state.explored))
            except ValueError as error:
                msg = "The explored map is invalid"
                raise ProtocolError(msg) from error
        inventory.waypoints = [
            Waypoint(x, y, clean_waypoint_name(name))
            for x, y, name in state.waypoints
        ]
        inventory.death = state.death
        inventory.home = state.home
        self.rally = state.rally

    @property
    def player(self) -> Player | None:
        """The player of this client, once the server has sent it."""
        return self.players.get(self.local_id)

    def _player(self, state: PlayerState) -> Player:
        player = self.players.get(state.id)
        if player is None:
            inventory = self.inventory if state.id == self.local_id else None
            player = Player(
                self.config,
                inventory or Inventory(self.config.inventory.size),
                (state.x, state.y),
                self.mode,
                name=state.name,
            )
        body = player.body
        body.x, body.y, body.vx, body.vy = state.x, state.y, state.vx, state.vy
        player.name = state.name
        player.facing_left = state.facing_left
        player.action = Action(state.action)
        player.jumps = state.jumps
        player.air_time = state.air_time
        player.jump_hold = state.jump_hold
        player.jump_speed = state.jump_speed
        player.jump_buffer = state.jump_buffer
        player.hurt_cooldown = state.hurt_cooldown
        player.typing = state.typing
        player.wall_slide = state.wall_slide
        player.sleeping = state.sleeping
        player.use_cooldown = state.use_cooldown
        player.vitals.health = state.health
        player.vitals.hunger = state.hunger
        player.vitals.effects.replace(
            Effect(EffectKind(e.kind), e.ticks, e.strength)
            for e in state.effects
        )
        player.deaths = state.deaths
        player.hook = None if state.hook is None else _hook(state.hook)
        if state.swing is None:
            player.swing = None
        else:
            held = state.swing.item
            player.swing = Swing(
                None if held is None else self.content.items[held],
                state.swing.duration,
                state.swing.age,
                state.swing.style,
                punch=state.swing.punch,
            )
        return player

    def apply_snapshot(
        self, snapshot: Snapshot, *, more: bool = False
    ) -> None:
        """Take over what moved.

        `tile_changes` and `tile_hits` tell what the snapshots of the last
        tick changed; `more` says this one comes in the same tick as one
        applied just before, so theirs are kept.

        Raises:
            ProtocolError: The snapshot names unknown blocks or items.

        """
        predicted = self._predicted_position()
        # Players are updated in place, so what they had is kept aside.
        had = {
            pid: (p.vitals.health, p.deaths) for pid, p in self.players.items()
        }
        try:
            players = {
                state.id: self._player(state) for state in snapshot.players
            }
            items = [
                FloatingItem(
                    ItemStack(self.content.items[item.item], item.amount),
                    (item.x, item.y),
                )
                for item in snapshot.items
            ]
        except (KeyError, ValueError) as error:
            msg = f"Invalid snapshot: {error}"
            raise ProtocolError(msg) from error
        known = len(self.content.blocks)
        decode_chunks(snapshot.chunks, self.tilemap)
        for x, y, text in snapshot.signs:
            if text:
                self.signs[x, y] = text[:MAX_SIGN]
            else:
                self.signs.pop((x, y), None)
        if not more:
            self.tile_changes = []
            self.tile_hits = []
        for x, y, block, variant in snapshot.tiles:
            if not 0 <= block < known or not 0 <= variant <= MAX_VARIANT:
                msg = "Unknown block"
                raise ProtocolError(msg)
            old = self.tilemap.get(x, y)
            self.tile_changes.append((x, y, old, block))
            if block == AIR:
                self._crumble((x, y), old, CRUMBS_BROKEN)
            self.tilemap.set(x, y, block, variant)
        self._apply_walls(snapshot.walls)
        try:
            mobs = {
                state.id: self._mob(state, self.mobs.get(state.id))
                for state in snapshot.mobs
            }
        except KeyError as error:
            msg = f"Unknown creature {error}"
            raise ProtocolError(msg) from error
        self._note_mobs(mobs, snapshot.deaths)
        self._float_player_damage(had, players)
        self.mobs = mobs
        self.projectiles = {
            index: Projectile(
                state.item,
                state.x,
                state.y,
                state.vx,
                state.vy,
                0,
                hostile=state.hostile,
            )
            for index, state in enumerate(snapshot.projectiles)
        }
        self.puddles = [
            Puddle(state.x, state.y, state.left) for state in snapshot.puddles
        ]
        self.players = players
        self.roster = Roster.of(snapshot.players)
        self.floating_items = items
        self._note_hits(snapshot.damage)
        self._take_damage(snapshot.damage)
        self.ambience.wind.strength = snapshot.wind
        self.ticks = snapshot.tick
        self.clock = snapshot.clock
        self.weather = snapshot.weather
        self.difficulty = snapshot.difficulty
        self._reconcile(snapshot.ack, predicted)

    def _crumble(
        self,
        tile: tuple[int, int],
        block: int,
        count: int,
        *,
        hit: bool = False,
    ) -> None:
        """Toss crumbs out of a solid tile; air, water and plants make none.

        Those of a `hit` fly towards the nearest player, who must have hit
        it; a broken tile bursts apart.
        """
        blocks = self.tilemap.blocks
        if block != AIR and blocks.solid[block]:
            size = self.config.tile_size
            centre = ((tile[0] + 0.5) * size, (tile[1] + 0.5) * size)
            self.ambience.crumble(
                tile,
                block,
                self.tilemap.get_variant(*tile),
                size,
                count,
                hitter=nearest(
                    (p.body.center for p in self.players.values()), centre
                )
                if hit
                else None,
                host=ore_host(blocks, self.tilemap, tile, block),
            )

    def _apply_walls(self, walls: list[tuple[int, int, int]]) -> None:
        """Take over the walls that changed; one pulled down crumbles.

        Raises:
            ProtocolError: A wall the content does not know.

        """
        known = self.content.blocks.wall_count()
        for x, y, wall in walls:
            if not 0 <= wall < known:
                msg = "Unknown wall"
                raise ProtocolError(msg)
            if wall == 0:
                self._crumble_wall((x, y), self.tilemap.get_wall(x, y))
            self.tilemap.set_wall(x, y, wall)

    def _crumble_wall(self, tile: tuple[int, int], wall: int) -> None:
        """Toss crumbs out of a background wall that came down."""
        if wall:
            size = self.config.tile_size
            self.ambience.crumble(tile, wall, 0, size, CRUMBS_WALL, wall=True)

    def _take_damage(self, cracks: list[tuple[int, int, float]]) -> None:
        """Take over the cracks that changed; 0 left means a tile is whole."""
        damage = self.tilemap.damage
        for x, y, left in cracks:
            if left > 0:
                damage[x, y] = left
            else:
                damage.pop((x, y), None)

    def _note_hits(self, cracks: list[tuple[int, int, float]]) -> None:
        """Find the tiles that took a blow but held, and crumble them."""
        damage = self.tilemap.damage
        hits = [
            (x, y)
            for x, y, left in cracks
            if 0 < left < damage.get((x, y), left + 1)
        ]
        self.tile_hits.extend(hits)
        for tile in hits:
            self._crumble(tile, self.tilemap.get(*tile), CRUMBS_HIT, hit=True)

    def _float_damage(
        self, before: dict[int, Mob], after: dict[int, Mob]
    ) -> None:
        """Let the damage each creature took float up from it."""
        for mob_id, mob in after.items():
            old = before.get(mob_id)
            if old is not None and mob.health < old.health:
                self.ambience.float_number(
                    str(old.health - mob.health),
                    (mob.body.center[0], mob.body.y),
                )

    def _float_player_damage(
        self, had: dict[int, tuple[int, int]], after: dict[int, Player]
    ) -> None:
        """Let the damage each player took float up from them.

        `had` is each player's health and deaths a snapshot ago. A player
        who died and came back at full health, or was only just seen, shows
        nothing.
        """
        for player_id, player in after.items():
            old = had.get(player_id)
            if old is None or player.deaths != old[1]:
                continue
            lost = old[0] - player.vitals.health
            if lost > 0:
                self.ambience.float_number(
                    str(lost),
                    (player.body.center[0], player.body.y),
                    of_player=True,
                )

    def _note_mob_hits(
        self, before: dict[int, Mob], after: dict[int, Mob]
    ) -> None:
        """Note the blows that landed on creatures: those that lost health.

        Deaths are noted by `_note_deaths`, whatever killed the creature.
        """
        for mob_id, old in before.items():
            mob = after.get(mob_id)
            if mob is not None and mob.health < old.health:
                self.mob_hits.append(
                    MobHit(
                        *mob.body.center,
                        kind=mob.kind.name,
                        mob=mob_id,
                        baby=bool(mob.baby),
                    )
                )
        del self.mob_hits[:-MAX_MOB_HITS]

    def _note_mobs(
        self,
        mobs: dict[int, Mob],
        deaths: list[DeathState],
    ) -> None:
        """Compare the creatures with those of the last snapshot.

        Damage floats up, blows and deaths (of any cause, near the player,
        as the server tells them) are noted for the sounds, and what died is
        kept to be shown going.
        """
        self._float_damage(self.mobs, mobs)
        self._note_mob_hits(self.mobs, mobs)
        self._note_deaths(deaths)

    def _note_deaths(self, deaths: list[DeathState]) -> None:
        """Keep what died, with the creature as it was last seen.

        Raises:
            ProtocolError: A death names an unknown creature.

        """
        for state in deaths:
            if state.kind != PLAYER and state.kind not in KINDS:
                msg = f"Unknown creature {state.kind!r}"
                raise ProtocolError(msg)
            seen = None if state.mob is None else self.mobs.get(state.mob)
            note(
                self.deaths,
                Death(
                    state.kind,
                    state.x,
                    state.y,
                    state.w,
                    state.h,
                    facing_left=state.facing_left,
                    baby=state.baby,
                    mob=state.mob,
                    player=state.player,
                    seen=seen,
                ),
            )
            if state.mob is not None and state.kind != PLAYER:
                if seen is not None and seen.health > 0:
                    # The killing blow took what health was left.
                    self.ambience.float_number(
                        str(seen.health), (state.x + state.w / 2, state.y)
                    )
                self.mob_hits.append(
                    MobHit(
                        state.x + state.w / 2,
                        state.y + state.h / 2,
                        killed=True,
                        kind=state.kind,
                        mob=state.mob,
                        baby=state.baby,
                    )
                )
        del self.mob_hits[:-MAX_MOB_HITS]

    def take_deaths(self) -> list[Death]:
        """Hand over what died and was not shown going yet.

        Returns:
            list[Death]: The deaths, oldest first.

        """
        deaths, self.deaths = self.deaths, []
        return deaths

    def take_mob_hits(self) -> list[MobHit]:
        """Hand over the blows on creatures that nobody has heard yet.

        Returns:
            list[MobHit]: The blows, oldest first.

        """
        hits, self.mob_hits = self.mob_hits, []
        return hits

    @staticmethod
    def _mob(state: MobState, before: Mob | None = None) -> Mob:
        """Build a creature, with its speed and age if it was seen before.

        Returns:
            Mob: The creature.

        """
        mob = Mob(KINDS[state.kind], (state.x, state.y))
        if (
            before is not None
            and before.kind is mob.kind
            and abs(before.body.x - state.x) < MOB_MATCH_DISTANCE
            and abs(before.body.y - state.y) < MOB_MATCH_DISTANCE
        ):
            mob.body.vx = state.x - before.body.x
            mob.body.vy = state.y - before.body.y
            mob.age = before.age + 1
        mob.facing_left = state.facing_left
        mob.hurt = 1 if state.hurt else 0
        mob.roosting = state.roosting
        mob.tamed = state.tamed
        mob.sitting = state.sitting
        mob.love = LOVE_SHOWN if state.love else 0
        mob.act = state.act
        if state.baby:
            mob.baby = 1
            mob.body.w, mob.body.h = (size // 2 for size in mob.kind.size)
        if state.health > 0:
            mob.health = state.health
        return mob

    def _predicted_position(self) -> tuple[float, float] | None:
        player = self.player
        if player is None or not self.prediction:
            return None
        return (player.body.x, player.body.y)

    def _reconcile(
        self, ack: int | None, predicted: tuple[float, float] | None
    ) -> None:
        """Replay the inputs the server has not applied yet."""
        pending = self.pending
        while pending and ack is not None and pending[0][0] <= ack:
            pending.popleft()
        player = self.player
        if player is None or not self.prediction:
            return
        for _, inp in pending:
            self._step_local(player, inp)
        if predicted is not None and predicted != (
            player.body.x,
            player.body.y,
        ):
            self.corrections += 1
            self._slipped = (
                self._slipped[0] + predicted[0] - player.body.x,
                self._slipped[1] + predicted[1] - player.body.y,
            )

    def take_correction(self) -> tuple[float, float]:
        """Take how far the server moved the own player since last asked.

        For drawing: the player is shown easing to where it is instead of
        jumping there.

        Returns:
            tuple[float, float]: Pixels it was drawn right and down of where
            it is now, `(0.0, 0.0)` when nothing was corrected.

        """
        slipped, self._slipped = self._slipped, (0.0, 0.0)
        return slipped

    def _step_local(self, player: Player, inp: TickInput) -> None:
        """Move the own player like the server's `Game.step_player`."""
        if player.sleeping:
            return
        if inp.jump:
            player.jump()
        size = self.config.tile_size
        held = player.inventory.held
        pressed = inp.use and not player.was_using
        player.was_using = inp.use
        if held is not None and held.item.spec.hook_range > 0:
            throw_hook(player, held.item, inp, size, pressed=pressed)
        else:
            creature = (
                inp.target is not None
                and mob_at(self.mobs, inp.target, size) is not None
            )
            if not punch_swing(player, inp, self.tilemap, creature=creature):
                swing_tool(player, inp, self.tilemap, size)
        player.tick(
            self.tilemap,
            inp.move_x,
            jump_held=inp.jump_held,
            sprint=can_sprint(player, inp),
        )
        face_target(player, inp, size)
        fly_hook(player, self.tilemap, size)

    def predict(self, seq: int, inp: TickInput) -> None:
        """Apply an input to the own player now, before the server does."""
        player = self.player
        if player is None or not self.prediction:
            return
        self.pending.append((seq, inp))
        self._step_local(player, inp)

    def apply_inventory(self, state: InventoryState) -> None:
        """Take over the server's view of this player's inventory.

        Raises:
            ProtocolError: The inventory names unknown items.

        """
        inventory = self.inventory
        try:
            slots = [_stack(self.content, slot) for slot in state.slots]
            cursor = _stack(self.content, state.cursor)
            crafting = [_stack(self.content, slot) for slot in state.crafting]
            armor = [_stack(self.content, slot) for slot in state.armor]
        except KeyError as error:
            msg = f"Unknown item {error}"
            raise ProtocolError(msg) from error
        grids = {CRAFTING_SIDE**2, MAX_CRAFTING_SIDE**2}
        if len(slots) != len(inventory) or len(crafting) not in grids:
            msg = "The inventory has the wrong size"
            raise ProtocolError(msg)
        inventory.slots = slots
        inventory.cursor = cursor
        inventory.crafting = crafting
        if len(armor) == len(inventory.armor):
            inventory.armor = armor
        inventory.stations = frozenset(state.stations)
        inventory.select(state.selected)

    def apply_chest(self, state: ChestState) -> None:
        """Take over the server's view of the open chest.

        Raises:
            ProtocolError: The chest names unknown items.

        """
        if state.slots is None:
            self.chest = None
            self.chest_tile = None
            self.furnace = (0, 0)
            return
        try:
            slots = [_stack(self.content, slot) for slot in state.slots]
        except KeyError as error:
            msg = f"Unknown item {error}"
            raise ProtocolError(msg) from error
        chest = Inventory(len(slots))
        chest.slots = slots
        self.chest = chest
        self.chest_tile = (state.x, state.y)
        self.furnace = (state.fuel, state.progress)

    def tick_ambience(self, view: Rect | None) -> None:
        """Move leaves, clouds and wind streaks with the server's wind.

        Splashes, dust and bubbles come from how the players moved, and
        from the life in the water.
        """
        self.player_particles.tick(self.players, self.tilemap)
        self.water_particles.tick(self.mobs, self.tilemap, view)
        self.ambience.tick(
            self.tilemap,
            view,
            self.config.tile_size,
            self.ambience.wind.strength,
            surface=self.surface,
        )


class SessionState(StrEnum):
    """Where a client session is."""

    JOINING = "joining"
    PLAYING = "playing"
    CLOSED = "closed"


class ClientSession:
    """A client connected to a server. Call `poll` every tick."""

    def __init__(
        self,
        connection: ClientSide,
        content: Content,
        name: str,
        steam_id: int | None = None,
    ) -> None:
        """Say hello to the server.

        Args:
            connection: Connection to the server.
            content: Game data; it must match the server's.
            name: Player name.
            steam_id: The player's Steam id, which only the server running
                in this process believes.

        """
        self.connection = connection
        self.content = content
        self.state = SessionState.JOINING
        self.error: str | None = None
        """Why the session closed, for the player."""
        self.world: ClientWorld | None = None
        self._seq = 0
        self.snapshots = SnapshotBuffer()
        """Snapshots that came in, applied one per tick."""
        self._heard = monotonic()
        """When the server last sent anything."""
        self._arriving: tuple[int, int] | None = None
        self.ping_meter = PingMeter()
        self.chat: deque[ChatMessage] = deque(maxlen=CHAT_HISTORY)
        """Chat lines received, oldest first."""
        self.chat_count = 0
        self.achievements: set[str] = set()
        """Ids of the achievements the player has unlocked."""
        self.seen: set[str] = set()
        """Names of the items the player has ever held."""
        self.new_achievements: list[str] = []
        """Ids unlocked since the screen last looked, to celebrate."""
        self.spawn: tuple[int, int] | None = None
        """Tile new players appear at, for the world map."""
        self.map_pings: list[MapPingMark] = []
        """Pings players placed lately, oldest first."""
        self.ping_count = 0
        """Pings received so far; tells the screen a new one came."""
        self.sign_to_edit: tuple[int, int] | None = None
        """A sign the player just put up, whose text box should open."""
        """Lines received so far; tells the screen something new came."""
        connection.send(
            Hello(
                protocol=PROTOCOL_VERSION,
                content=content_fingerprint(content),
                name=name,
                steam_id=steam_id,
            )
        )
        connection.flush()

    @property
    def quiet_seconds(self) -> float:
        """Seconds since the server last sent anything, while playing.

        Returns:
            float: Zero before the world is here and once the session ends.

        """
        if self.state is not SessionState.PLAYING:
            return 0.0
        return monotonic() - self._heard

    @property
    def arriving(self) -> tuple[int, int] | None:
        """How much of the world has come, and how big it is, in bytes.

        `None` before the first of it and once the world is here.
        """
        return self.connection.arriving if self.world is None else None

    def _end(self, reason: str) -> None:
        LOGGER.info("The session ended: %s", reason)
        self.state = SessionState.CLOSED
        self.error = reason
        self.connection.close(reason)

    def _handle(self, message: ServerMessage) -> None:
        match message:
            case Welcome() if self.world is None:
                self.world = ClientWorld(self.content, message)
                self.state = SessionState.PLAYING
                self.connection.compress()
            case Snapshot() if self.world is not None:
                self.ping_meter.acked(message.ack)
                self.snapshots.push(message)
            case InventoryState() if self.world is not None:
                self.world.apply_inventory(message)
            case ChestState() if self.world is not None:
                self.world.apply_chest(message)
            case SignEdit() | AchievementState() | SeenState():
                self._take_player_state(message)
            case MapState() | MapPingEvent() if self.world is not None:
                self._take_map(message, self.world)
            case ChatMessage() if self.world is not None:
                self.chat.append(_trimmed(message))
                self.chat_count += 1
            case Reject() | Goodbye():
                self._end(message.reason or "Disconnected")
            case _:
                msg = f"Unexpected {message.type} message"
                raise ProtocolError(msg)

    def _take_player_state(
        self, message: SignEdit | AchievementState | SeenState
    ) -> None:
        """Take in what the server says about the player themselves."""
        match message:
            case SignEdit():
                self.sign_to_edit = (message.x, message.y)
            case AchievementState():
                self.achievements = set(message.unlocked)
                self.new_achievements.extend(message.fresh)
            case SeenState():
                self.seen = set(message.items)

    def _take_map(
        self, message: MapState | MapPingEvent, world: ClientWorld
    ) -> None:
        """Take in what the server says about the world map."""
        if isinstance(message, MapPingEvent):
            self.map_pings.append(
                MapPingMark(message.x, message.y, message.sender, world.ticks)
            )
            del self.map_pings[:-MAX_SHOWN_PINGS]
            self.ping_count += 1
        else:
            world.apply_map(message)
            self.spawn = message.spawn

    def _closed(self) -> bool:
        # A method, so type checkers do not keep the state narrowed across
        # `_handle`, which may close the session.
        return self.state is SessionState.CLOSED

    def poll(self) -> None:
        """Handle what the server sent."""
        if self.state is SessionState.CLOSED:
            return
        messages = self.connection.receive()
        if self._gone(heard=bool(messages)):
            return
        try:
            for message in messages:
                self._handle(message)
                if self._closed():
                    return
            self._apply_snapshots()
        except ProtocolError as error:
            self._end(f"The server sent something invalid: {error}")
            return
        if self.connection.closed:
            self._end(self.connection.reason or "Disconnected")

    def _apply_snapshots(self) -> None:
        """Apply the snapshots due this tick, in order."""
        world = self.world
        if world is None:
            return
        taken = self.snapshots.take()
        if not taken:
            # Nothing new: what the last tick changed has been heard.
            world.tile_changes = []
            world.tile_hits = []
        for index, snapshot in enumerate(taken):
            world.apply_snapshot(snapshot, more=index > 0)

    def _gone(self, *, heard: bool) -> bool:
        """Note whether the server said anything, and give up on a silent one.

        Part of a message coming in counts as a word, so a big world that
        is slow to arrive is not mistaken for a server that is gone.

        Returns:
            bool: Whether the session ended for the silence.

        """
        now = monotonic()
        arriving = self.connection.arriving
        if heard or arriving != self._arriving:
            self._heard = now
        self._arriving = arriving
        if (
            self.state is not SessionState.PLAYING
            # A connection that closed has its own reason, as when the
            # server dropped a client that did not poll for a long while.
            or self.connection.closed
            or now - self._heard <= SILENCE_TIMEOUT
        ):
            return False
        self._end(SILENT)
        return True

    def send_input(self, inp: TickInput) -> None:
        """Tell the server what the player does this tick."""
        if self.state is not SessionState.PLAYING:
            return
        self._seq += 1
        if self.world is not None:
            self.world.predict(self._seq, inp)
        self.ping_meter.sent(self._seq)
        self.connection.send(
            InputMessage(
                seq=self._seq,
                move_x=inp.move_x,
                jump=inp.jump,
                jump_held=inp.jump_held,
                sprint=inp.sprint,
                use=inp.use,
                place=inp.place,
                target=inp.target,
                view=(
                    None
                    if inp.view is None
                    else (round(inp.view.w), round(inp.view.h))
                ),
                ping=(
                    None
                    if self.ping_meter.ping is None
                    else min(MAX_PING, round(self.ping_meter.ping))
                ),
            )
        )
        self.connection.flush()

    def set_typing(self, *, typing: bool) -> None:
        """Tell the server whether the player has the chat open."""
        if self.state is SessionState.PLAYING:
            self.connection.send(TypingState(typing=typing))

    def leave_bed(self) -> None:
        """Get up from the bed."""
        if self.state is SessionState.PLAYING:
            self.connection.send(LeaveBed())
            self.connection.flush()

    def inventory(
        self,
        action: InventoryAction,
        index: int = 0,
        slots: tuple[int, ...] = (),
        item: str = "",
    ) -> None:
        """Do something in the inventory."""
        if self.state is SessionState.PLAYING:
            self.connection.send(
                InventoryMessage(
                    action=action, index=index, slots=slots, item=item
                )
            )

    def sort_chest(self) -> None:
        """Ask to sort the open chest."""
        self.inventory(InventoryAction.SORT_CHEST)

    def open_chest(self, x: int, y: int) -> None:
        """Ask to open the storage block at a tile."""
        if self.state is SessionState.PLAYING:
            self.connection.send(ChestOpen(x=x, y=y))

    def write_sign(self, x: int, y: int, text: str) -> None:
        """Write text on the sign at a tile."""
        if self.state is SessionState.PLAYING:
            self.connection.send(SignWrite(x=x, y=y, text=text))

    def ping_map(self, x: int, y: int) -> None:
        """Ping a tile of the map for every player to see."""
        if self.state is SessionState.PLAYING:
            self.connection.send(MapPing(x=x, y=y))

    def set_waypoint(self, x: int, y: int, name: str) -> None:
        """Put a named waypoint on a tile of the player's own map."""
        if self.state is SessionState.PLAYING:
            self.connection.send(WaypointSet(x=x, y=y, name=name))

    def remove_waypoint(self, x: int, y: int) -> None:
        """Take the waypoint on a tile off the player's own map."""
        if self.state is SessionState.PLAYING:
            self.connection.send(WaypointRemove(x=x, y=y))

    def click_chest(
        self, index: int, *, right: bool = False, quick: bool = False
    ) -> None:
        """Click a slot of the open chest."""
        if self.state is SessionState.PLAYING:
            self.connection.send(
                ChestClick(index=index, right=right, quick=quick)
            )

    def fill_furnace(self, item: str, *, maximum: bool = False) -> None:
        """Lay out a smelting recipe in the open furnace."""
        if self.state is SessionState.PLAYING:
            self.connection.send(ChestFill(item=item, maximum=maximum))

    def close_chest(self) -> None:
        """Close the open chest."""
        if self.state is SessionState.PLAYING:
            self.connection.send(ChestClose())
        if self.world is not None:
            self.world.apply_chest(ChestState())

    def say(self, text: str) -> None:
        """Say something in chat. Empty text is not sent."""
        text = sanitize(text, MAX_CHAT_LENGTH)
        if text and self.state is SessionState.PLAYING:
            self.connection.send(ChatSend(text=text))
            self.connection.flush()

    def close(self) -> None:
        """Leave the game."""
        if self.state is not SessionState.CLOSED:
            self.connection.send(Goodbye(reason="Left the game"))
            self._end("Left the game")
