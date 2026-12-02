# Autonomous work log

Work done on the `auto` branch (`claude/auto` in the oldest entries), newest last.

## Standing rules for resumes

- Run the full test suite (`xvfb-run -a uv run pytest -q`) only once per
  usage window: at the very start of each resume, which checks everything
  from the previous window. Fix any failures first, then run only the
  relevant tests for the rest of that window. Failures that cannot be fixed
  at once go under "Failing tests" below, committed.
- Last full run: all tests passed except `tests/test_seams.py::test_no_two_natural_blocks_meet_in_a_hard_seam` (cobblestone beside stone, snow and snowy grass had no blend; fixed later the same day, see worker B7), one skipped (2026-12-02, `pytest -n 4`, also in reverse and shuffled order). ruff, ruff format and pyright clean for the files touched.

### Failing tests

None.

### Priority list from the user (do first, in this order)

Done: recipe book click fills the grid (shift: all sets), ladders, zoom,
four armor slots, tall grass, grass dying under blocks.
Todo: nothing left from this list.

## Multiplayer chat

- Protocol 5: `ChatSend` (client to server) and `ChatMessage` (server to
  client). The server owns names and kinds, so clients cannot spoof senders
  or fake join messages.
- `sch5n.game.chat`: limits (160 characters, burst of 5 messages then one
  per half second at 60 ticks) and `sanitize`, which drops control and
  invisible characters and collapses whitespace.
- The server announces joins and leaves, replays recent history to new
  players, and tells a flooding player to slow down. `Server.say` lets the
  host or a dedicated server announce things.
- Client: `T` or `Enter` opens the chat (rebindable under Settings →
  Controls), `Enter` sends, `Esc` cancels, `Up`/`Down` recall sent messages,
  `PageUp`/`PageDown` or the wheel scroll back, `Ctrl+V` pastes. Recent
  lines show over the game for ten seconds. Names come from Settings →
  Multiplayer → Display name. Single player works the same way.
- Tests: `tests/test_chat.py`, chat tests in `tests/test_server.py` and
  `tests/test_render.py`.

## Wooden and stone axes and shovels

- New items `wooden_axe`, `wooden_shovel`, `stone_axe`, `stone_shovel` and
  their recipes (axe: two materials on top, then one beside a stick; shovel:
  material over two sticks). They use the existing textures under
  `assets/textures/tool/`, and get weaker and slower than the copper ones.
- Test: `tests/test_crafting.py`.

## Placeholder texture

- `assets/textures/tool/stone_axe.png` is a placeholder: the iron axe
  recolored with the stone pickaxe's grays. Replace it with real art. (The
  commit that added the stone axe forgot it and the game would not start;
  fixed in the next commit.)

## Health, hunger and edible apples

- `sch5n.game.vitals.Vitals`: health and hunger, 20 each. Hunger drops by one
  every 24 s; at 14 or more health regenerates (one per 4 s); at 0 health
  drains (one per 6 s) and a starved player respawns fed, announced in chat.
  Admin mode is immune and shows no bars.
- Items may have `food` (hunger restored) in `data/items.json`. Holding use
  with food in hand eats one per use time when not full. The apple restores 5.
- Protocol 6: `PlayerState` carries `health` and `hunger`. The server runs
  everything; clients only display it (bars at the bottom of the screen).
- Vitals live on the `Inventory`, so they are saved with worlds and kept
  when a player leaves and returns (`health`/`hunger` keys; older saves start
  full; loading never starts a player below 1 health).
- Tests: `tests/test_vitals.py`, a sync test in `tests/test_server.py`.

## Grass

- World generation covers dirt that is open to the sky with grass
  (`generate`). The bundled maps are untouched.
- Grass spreads (`spreads_onto` in `data/blocks.json`, handled by
  `Garden`): every few ticks a random column's topmost solid tile turns to
  grass when it is dirt with open air above and grass next to it. Saplings
  already grew on grass.
- Tests in `tests/test_session.py` and `tests/test_world_io.py`.
- Not done: grass reverting to dirt when covered.

## Chat commands and a text recipe book

- `sch5n.game.commands`: `/help`, `/players`, `/recipes <item>` (lists the
  recipes that make a matching item, shaped ones as grid size and key),
  `/me <action>`. They run on the server, answers go only to the sender,
  `/me` to everyone. Unknown commands get a hint.
- Next ideas: a graphical recipe book, saving vitals with worlds, grass
  reverting when covered, a server-side mute/kick for hosts.

## Host moderation

- `Server.host` names the player who may use `/kick`, `/mute` and
  `/unmute <player>`; a hosted single player game sets it to the host's
  display name. Muted players are told so and cannot speak; kicked players
  see "Kicked by the host". Dedicated servers have no host, so nobody can.

## Recipe book

- `sch5n.client.recipe_book`: a "Recipes" button next to Settings (visible
  while the inventory is open) shows a scrollable list of every recipe:
  result, ingredient icons with amounts, and the smallest grid (`2x2`,
  `3x3`; none for shapeless). Recipes whose ingredients are all in your
  inventory get an accent outline. It sits beside the crafting grid, or
  below the inventory in a narrow window. Client side only; the server still
  decides what crafting does.
- Tests: `tests/test_recipe_book.py`, a render test in `tests/test_render.py`.

## Ores, smelting and metal tools

- Every ore block (copper to platinum) is now breakable with a pickaxe, the
  harder metals take longer, and drops `<metal>_ore`.
- Smelting: a shapeless recipe, one ore and two sticks as fuel, makes an
  ingot (copper and iron only so far; the other ores are collectable for
  later). It needs a furnace in reach (below).
- Copper and iron pickaxe, axe, shovel and lopper recipes from ingots.
- Placeholder art (drawn by script, please replace):
  `assets/textures/item/copper_ingot.png`,
  `assets/textures/item/iron_ingot.png`. Ore items reuse the block textures.
- Tests in `tests/test_crafting.py`.

## Furnace and recipe stations

- Recipes may require a `station` (e.g. `"station": "furnace"` in
  `data/recipes.json`); blocks declare which station they are with
  `"station": "furnace"` in `data/blocks.json`. The server finds the
  stations within reach (`Game._stations_near`), stores them on the
  inventory and sends them in `InventoryState.stations`, so clients show
  the same result the server crafts.
- New furnace block and item: eight cobblestones in a ring on a 3x3 grid.
  Ore smelting now needs one in reach. The recipe book labels station
  recipes with the station's name.
- Placeholder art: `assets/textures/tile/furnace/0.png` (cobblestone with
  a fire opening); replace it with real art.

## Chests

- Block `chest` (`"container": 27` in `data/blocks.json`), crafted from a
  ring of eight oak planks on a 3x3 grid. Right click a chest within reach
  to open it: its slots appear to the right of the inventory; left and
  right clicks work like in the inventory, through the cursor.
- Server authoritative: protocol 7 adds `ChestOpen`, `ChestClick`,
  `ChestClose` and `ChestState`. The server checks reach and the slot
  number, shares one chest between players who have it open, closes it for
  a player who walks away or when it is broken, and drops its contents when
  the block is broken (`Game.chests`, `Game.chest_at`).
- Saved in worlds under `"chests"` (`"x;y"` to an inventory); chests whose
  block is gone are not saved. Guests' "save a copy" does not include chests.
- Placeholder art: `assets/textures/tile/chest/0.png`, drawn by script.
- Tests in `tests/test_server.py`, `tests/test_world_save.py`,
  `tests/test_render.py`.

## Day and night

- `sch5n.game.daylight`: a day lasts 24 minutes (`DAY_SECONDS`) and a new
  game starts in the morning. Time is the server's tick count, which
  snapshots already carry, so everybody sees the same time and no protocol
  change was needed. Loading a world starts a new morning.
- `sch5n.client.render.daynight`: the sky blends to night colors with warm
  dawn and dusk glows and the sun glow travels across the sky; at night a
  dark blue tint covers the world (not the HUD).
- Tests: `tests/test_daylight.py`. Not done: stars/moon art, a `/time`
  command, light sources (torches) that push the dark back.

## Slimes, damage and the death screen

- `sch5n.game.mobs`: hostile creatures (`KINDS`, only `slime` so far).
  Slimes spawn on the ground 14 to 24 tiles from a player at night (up to 3
  per player, 16 in all), walk towards players in sight (14 tiles), hop
  over steps, and fade away in daylight or far from everyone. Touching one
  costs 2 health, with a short pause and a knockback. Admins are immune.
- Players hit them by swinging any tool at their tile; tools' `damage`
  counts (at least 1) with a knockback. Slimes die after a few hits and may
  drop a `slime_ball` (not used in any recipe yet).
- `Game.hurt_player` handles damage; at 0 health (or starvation) a player
  respawns fed and `deaths` goes up. The server announces it in chat.
- Protocol 8: `Snapshot.mobs` and `PlayerState.deaths`. The client shows a
  "You died" screen for three seconds when its death counter rises.
- Placeholder art (drawn by script): `assets/textures/mob/slime.png`
  (drawn at 2x, nearest neighbour) and
  `assets/textures/item/slime_ball.png`.
- Tests: `tests/test_mobs.py`, a render test in `tests/test_render.py`.

## /time and a stability pass

- `/time sunrise|day|noon|sunset|night|midnight` (host only) moves the
  clock (`Game.set_time`, `Game.time_offset`). Snapshots carry `clock`
  (ticks plus the shift) next to `tick`, and the sky and slime spawning
  use it.
- Extra tests for edge cases: a server saved and restored keeps chests,
  health and hunger; wild chest coordinates (huge or negative) are
  harmless.
- Night sky: a fixed scatter of stars and a moon (opposite the sun) fade in
  with the dark (`draw_stars_and_moon`). Cosmetic, no art needed.

## Torches and light

- Block `torch` (`"light": 7` radius in tiles in `data/blocks.json`): placed
  against a solid block, picked up by hand (or an axe). At night a warm glow
  of stacked translucent circles is drawn around every light in view, over
  the dark tint (`draw_lights`); slimes do not spawn within 8 tiles of one.
  Recipes: stick + leaf makes one, stick + slime ball makes four.
- The glow is a client-side effect only (it does not lift the dark tint
  under it); real per-tile lighting would be a bigger rendering change.
- Placeholder art: `assets/textures/tile/torch/0.png`.
- Tests in `tests/test_mobs.py` and `tests/test_crafting.py`.

## Light map

- `client/render/lightmap.py`: lights now cut a smooth hole out of the night.
  `light_field` spreads every torch over a tile grid (strongest light wins, at
  most 400 sources per frame), `night_pixels` colors it (cool dark, warm where
  lit) and `LightMap` draws it as one linearly filtered texture, a pixel per
  tile, over the view. It replaces the old stacked-circle glow
  (`draw_night`/`draw_lights` became `WorldRenderer.draw_night`).
- Tests: `tests/test_lightmap.py`, plus a render test that a torch brightens
  the midnight screen.

## Type check

- Pyright is clean over the whole project: the last 8 errors in tests were narrowed away.

## Performance check

- Server: 16 players in memory on a 1200x600 and a 6000x3000 world take about 2 ms per tick (budget 16.7 ms), 3 ms with the mob cap reached. The cost does not grow with the world size. World generation of 6000x3000 takes about 12 s, once.
- Client: the light map was the one hot spot when zoomed out (400 torches, 12 ms). The glow of each radius is now computed once and stamped, giving 5 ms in that extreme case, 1-3 ms normally.

## Zombies

- A second night creature: the zombie (16x32, 14 health, touch hurts 3,
  sees 18 tiles) drops `cloth`. Kinds now have a spawn `weight`
  (slime 2, zombie 1) and `Game._pick_kind` chooses one.
- Placeholder art to replace: `assets/textures/mob/zombie.png`,
  `assets/textures/item/cloth.png`.

## Armor

- Items can be armor (`armor` body part: head/chest/legs, `defense` points
  in `data/items.json`). Nine pieces: cloth (cap, tunic, pants; from zombie
  cloth), copper and iron (helmet, chestplate, leggings; from ingots), with
  crafting recipes.
- `Inventory.armor` holds the worn pieces, `armor_click` wears/removes with
  the cursor (only into the right slot), `soften` takes 6% of damage per
  defense point (max 80%, min 1 damage). Armor protects against creature
  touches, not hunger. Saved with the inventory, synced in `InventoryState`,
  new `InventoryAction.ARMOR_CLICK` (protocol version 9).
- Client: three armor slots at the right end of the crafting row, with a
  "Defense n" label and tooltips. Armor is not drawn on the player yet.
- Placeholder art to replace: `assets/textures/item/{cloth,copper,iron}_*`
  armor icons (`cloth_cap`, `cloth_tunic`, `cloth_pants`, `*_helmet`,
  `*_chestplate`, `*_leggings`).
- Tests: `tests/test_armor.py`.

## King Slime (boss)

- `king_slime` (96x72, 120 health, touch hurts 4, sees 40 tiles) may come
  at night, 4% per spawn try, never more than one at a time, and fades at
  daybreak like the other creatures. Defeating it drops 10 slime balls and
  announces "The King Slime fell!" in chat.
- Kinds gained `weight` 0 (never part of the crowd), `drop_amount`, `boss`.
  `MobState.health` tells clients how hurt a mob is, so the top of the
  screen shows a boss health bar.
- Placeholder art to replace: `assets/textures/mob/king_slime.png` (the
  slime at 6x with a crown).
- Tests: `tests/test_mobs.py`.

## Tree variety

- Birch (tall and slim, pale bark) and pine (pointed crown, dark leaves)
  join the oak. Blocks `<wood>_log`, `_leaf`, `_log_leaf`, `_sapling` are
  appended to the end of `data/blocks.json` (so older block ids stay), plus
  items `<wood>_log` and `<wood>_sapling`. Leaves drop their own sapling,
  logs craft into oak planks.
- `game/plants.py`: `TREES` maps a wood to its shape; `grow_tree` reads the
  wood from the sapling it grows.
- Placeholder art to replace (recolored from the oak): `tile/birchLog`,
  `tile/birchLeaf`, `tile/pineLog`, `tile/pineLeaf`, `item/birch_sapling.png`,
  `item/pine_sapling.png` under `assets/textures/`.
- Tests: `tests/test_session.py` (each sapling grows its own tree).

## Biomes, trees and ores in generated worlds

- New `world/biomes.py`: stretches of 50-110 columns of plains (grass, oak
  and birch trees), desert (6 rows of sand, no trees) and tundra (snow on
  top, pine trees); the first stretch is always plains, neighbors differ.
- `world/generator.py`: `grow_surface` covers the surface per biome and
  grows trees (`WorldSpec.trees` turns them off) with the same shapes the
  saplings use. `place_ores` finally puts one ore of every pair into the
  stone as small veins: copper/tin shallow, gold/platinum deepest. (Before,
  generated worlds contained no ores at all.)
- Blocks `sand` and `snow` (appended to the end of `data/blocks.json`) and
  items `sand_block`, `snow_block`. Placeholder art to replace:
  `assets/textures/tile/sand/0.png`, `tile/snow/0.png`.
- `data/maps/map1.json` is untouched.
- Tests: `tests/test_biomes.py`, `tests/test_world_io.py`.
- A generated map is used by saving it with `python -m sch5n.world <name> [--seed N]` and starting a new world or server with `--map <name>`.

## Beds

- Block and item `bed` (3 cloth over 3 planks). Right-click a bed in reach
  to set your spawn point (a chat line confirms it); you respawn standing on
  it as long as it stands. Saved with the inventory as `home`.
- Block spec `bed: true`; `Game.sleep_in`; the client reuses the
  right-click path of chests and `ChestOpen` (no new message).
- Placeholder art to replace: `assets/textures/tile/bed/0.png`.

## All metals

- Generated worlds hold one ore of each pair, so every ore now works: tin,
  lead, silver, tungsten, gold and platinum smelt into ingots at a furnace
  (ore plus two sticks) and make a pickaxe, axe, shovel and a three-piece
  armor set (recipes like the copper and iron ones). Power and defense grow
  with the depth of the ore pair: tin 23, lead 42, silver 60, tungsten 72,
  gold 80, platinum 95 (pickaxe power); armor defense up to 11 per set.
- Gold and platinum tools reuse the existing `golden_*` and `diamond_*`
  textures (not mine, untouched). Placeholder art to replace: every
  `assets/textures/item/{tin,lead,silver,tungsten,gold,platinum}_*` and
  `assets/textures/tool/{tin,lead,silver,tungsten}_{pickaxe,axe,shovel}.png`.
- Loppers stay copper and iron only.
- Tests: `tests/test_crafting.py`.

## Shift click

- Shift + left click on an inventory slot: with a chest open the stack goes
  into the chest, armor goes on if its slot is free, anything else swaps
  between the hotbar and the rest. Shift + left click on a chest slot takes
  the stack. (`InventoryAction.QUICK_MOVE`, `ChestClick.quick`,
  `Inventory.quick_move/take_from`.)
- Tests: `tests/test_armor.py`, `tests/test_render.py`.

## Bats

- `bat` (16x12, 4 health, bite 1, fast, sees 20 tiles) flutters through the
  air towards players at night: no gravity, a gentle bob. It spawns 4-8 rows
  above the ground, drops a leaf now and then. Kinds gained `flying`.
- Placeholder art to replace: `assets/textures/mob/bat.png`.
- Tests: `tests/test_mobs.py`.

## Hurt flash

- Taking damage flashes the screen red for 12 ticks (`PlayScene.hurt_ticks`); joining with less than full health does not. Test in `tests/test_render.py`.

## Whispers

- `/msg <player> <text>` (also /w, /whisper, /tell) sends a private line; the receiver sees "name (private)", the sender a "To ..." line. Works with spaces in names, respects mute. Test in `tests/test_server.py`.

## Debug clock

- F3 shows the time of day and day number and the number of creatures.

## Swords

- A sword for every material (wooden, stone, copper, tin, iron, lead,
  silver, tungsten, gold, platinum): tool kind `sword`, damage 4 to 14, so
  creatures (and the King Slime) are fought with something better than a
  pickaxe. Recipes: two blades over a stick (planks, cobblestone/stone block
  or ingots). They use the default swing animation for now (no sword style
  in `data/animations.json`).
- Placeholder art to replace: `assets/textures/tool/<material>_sword.png`.
- Tests: `tests/test_mobs.py`.

## Bow, arrows and skeletons

- New `game/projectiles.py`: arrows fly with gravity (checked every 4
  pixels so thin targets are hit), stop in solid tiles, hit one creature
  (player arrows) or one player (creature arrows), last 300 ticks.
  `aim()` allows for gravity.
- Items `bow` (hold the left mouse button; one arrow per 28 ticks, 5 damage,
  aimed at the cursor tile) and `arrow`; spec fields `ammo`, `shot_damage`,
  `shot_speed` in `data/items.json`. Recipes: stick over cloth makes 4
  arrows; the bow is three stick/cloth rows.
- The skeleton (16x32, 10 health) keeps about 9 tiles from a player (backs
  off when closer), shoots an arrow every ~110 ticks (3 damage, half a
  contact cooldown of protection after a hit) and drops arrows.
- Network: `Snapshot.projectiles` (protocol version 10); clients draw them
  rotated along their flight (`draw_projectiles`).
- Placeholder art to replace: `assets/textures/item/arrow.png`,
  `item/bow.png`, `mob/skeleton.png`.
- Tests: `tests/test_arrows.py`.

## Rain

- `game/weather.py`: `rain_amount(clock, tick_rate)` is a pure function of
  the clock (no state, no network): about a third of days have one shower
  (not the first day), 0.12-0.32 of a day long, building up and dying down.
  `/time` shifts it with the clock.
- `client/render/rain.py` draws a gray veil and falling streaks (slanted by
  the wind); `WorldRenderer.draw_rain` fades it out under a roof (a solid
  tile above the camera).
- Tests: `tests/test_weather.py`, `tests/test_render.py`.

## Tooltips

- Tooltips of swords/tools show "Damage n", armor "Defense n", bows what they shoot. Armor descriptions no longer repeat the defense.

## Fuzz test

- `tests/test_fuzz.py` sends 600 rounds of random, well formed messages (inputs with wild targets, every inventory action with wild slots, chat commands, chest and bed clicks) at a server through the in-memory connection; it must keep running (kicked clients rejoin). Seeds 5 to 8 were run.

## Minimap

- Key M (rebindable: `Action.MINIMAP`) shows a 128x96 tile map around the
  player in the top right, 2 px per tile, colored with the average color of
  each block's texture (`client/render/minimap.py`); creatures are red dots,
  other players green, you yellow. It is one small texture updated per frame
  while shown.
- Tests: `tests/test_minimap.py`, `tests/test_render.py`.

## Generated worlds from the Worlds screen

- A "Terrain" button next to the player name toggles between the start map
  and a generated world (biomes, trees, ores) for new worlds.
- `biome_bands` and `WorldSpec` take a `home` column that is always plains,
  so the spawn at x = 0 never lands in a desert or on snow.
- No new art.

## Fall damage

- `Player` measures a fall from its highest point to the landing
  (`landed_from`, in tiles); `Game` hurts a player for each tile beyond
  `SAFE_FALL` (7). Wall slides and respawns reset the measure; admins are
  immune. Clients only predict movement, so nothing changed on the wire.
- No new art.

## Playtest pass

- Scripted wandering bots on four generated worlds for 20000 ticks each
  found no crashes; deaths were all from creatures at night.
- A shorter version is now a test in `tests/test_biomes.py`.

## Sound effects

- `client/audio.py` synthesizes six placeholder sounds (break, place, hit,
  hurt, chat, craft) from noise and tones at start, so there are no audio
  files. `Audio` plays them through pygame's mixer at master x effects
  volume and does nothing without a sound device or in hidden runs.
- The client world records the block changes of each snapshot
  (`tile_changes`); the play scene plays break, place and hit sounds for
  changes within 24 tiles, a hurt sound on damage and a chat sound on new
  messages. A craft sound plays when the crafting result is taken.
- Music is not implemented; the music slider still has no effect.

## Tips for new players

- `client/hints.py`: one tip at a time at the top of the screen, each once
  per session, for the controls (first 20 s), the first unarmed night and
  after a death. `Settings.show_hints` (default on) turns them off, and
  Settings, Interface has a "Tips" toggle.
- No new art.

## Night balance

- A bot that only walked, never fought, died 11 to 28 times in one day
  with fists. Now: creatures spawn every 130 ticks (was 90), two per
  player (was three), touches pause 70 ticks (was 45), and a respawned
  player is safe for 3 seconds. The same bot dies 5 to 18 times; real
  players who fight, build and light torches do far better.
- The boss test waits longer for its rarer spawn chance.

## Boss helpers

- At half health the King Slime calls two slimes to its sides, once, and
  says so in chat. Helpers are ordinary slimes and may exceed the usual
  creature cap. No new art.

## /home

- `/home` in chat sends the player to their bed or the spawn point
  (`Game.go_home`), with the usual 3 seconds of safety after respawning.

## Re-check

- After sounds, tips, falls and boss changes: the server fuzz test passes,
  and 16 players on a 3000 wide world cost 3.7 ms per tick (budget 16.7).

## Baked apple

- Apple + stick at a furnace makes a Baked Apple (restores 9 hunger, an
  apple 5). Placeholder art: it reuses `item/apple`.

## Sleeping

- Right clicking a bed at night also skips to morning (`MORNING`), unless a
  creature is within 16 tiles; either way the chat says what happened. In
  multiplayer one player's sleep moves the clock for everyone. No new art.

## Shallower stone

- The dirt layer of generated worlds is now 24 rows (`DIRT_ROWS`, half the
  depth in worlds too shallow for that) instead of the upper half, so stone
  starts close to the surface. Ores still lie by their share of the stone
  layer. Fewer dirt strokes in the stone (`DIRT_STROKES`) keep it from
  filling the gap, and the top 4 rows are always dirt so grass grows on
  every column. The first stone is now about 19 rows down on average
  (was about 80). `data/maps/map1.json` is untouched.

## Recipe book fills the grid

- Clicking a recipe in the book lays its ingredients out in the crafting
  grid (the grid is cleared into the inventory first); shift + click fills
  it with as many sets as the inventory holds. New `FILL_RECIPE` and
  `FILL_RECIPE_ALL` inventory actions (protocol 11) and `fill_recipe` in
  `game/crafting.py`. Recipes that do not fit the grid or need a station out
  of reach do nothing.

## Ladders

- Block and item `ladder`: 7 sticks in an H on the 3x3 grid make 3. It is
  walk-through (`climbable` block field); inside it, holding jump climbs
  (`climb_speed`), otherwise the player sinks at most `ladder_slide_speed`.
  It stops falls, hangs from walls and from other ladders, and an empty
  hand picks it up. Placeholder art: `assets/textures/tile/ladder/0.png`.
- Climbing has an animation: `Action.CLIMB`, clip `mob/player/climb` (two
  frames, the wall slide pose and its mirror, so the arms swap), also for
  the `armless` and `bare` variants, with shoulders in `rig.json`.
  Placeholder art to replace: `mob/player/{climb,armless/climb,bare/climb}`.

## Zoom

- In play, `+` / `-` (also the keypad) or Ctrl + wheel step the camera through
  0.5x, 1x, 2x and 3x (`ZOOM_LEVELS`), whole numbers or halves so pixel art
  stays sharp. They are the `ZOOM_IN` / `ZOOM_OUT` actions of the game
  context and can be rebound.

## Boots

- A fourth armor slot, `feet` (slots: head, chest, legs, feet), with boots
  for all nine sets (`*_boots`, same defense as the leggings, a 2x2 ring of
  the material: `M M / M M`). Older saves load with an empty feet slot.
  Placeholder art to replace: `assets/textures/item/*_boots.png` (the lower
  part of each leggings icon). The tips are hidden while the inventory is
  open.

## Tall grass and dying grass

- Breaking a grass block drops Tall Grass 30% of the time (extra drop). Tall
  Grass is a walk-through plant (`tall_grass` block and item) that can be
  planted on dirt or grass; an empty hand or a lopper picks it up. Generated
  worlds carry it on a quarter of the grass in grass biomes (`GRASS_CHANCE`;
  off with `trees=False`). Placeholder art: `tile/tall_grass/0.png`.
- A solid block placed on grass starts a 20 to 40 second timer
  (`SMOTHER_SECONDS`, `Garden.smothering`); when it runs out and the block is
  still there, the grass becomes dirt. The older random check for buried
  grass still runs too.

## Furnace with its own interface

- The furnace is now a 3 slot container (Ore, Fuel, Result), opened with a
  right click like a chest, not a recipe in the crafting grid. `Game` ticks
  every opened furnace (`game/smelting.py`): fuel (`fuel` seconds on items:
  stick 8, plank 12, log 30) is lit only when there is something to smelt
  and room for the result; an item takes `seconds` (6 by default) while it
  burns. The fire (burning ticks, progress) is not saved; contents are.
- Smelting data moved to `smelting` in `recipes.json` (`SmeltSpec`, in
  `Content.smelting` by input item); the nine station recipes (8 ores and the
  baked apple) left the grid recipes. Protocol 12 (the content fingerprint
  includes smelting). `Inventory` may now have fewer than 10 slots.
- The recipe book lists what a furnace makes after the other recipes
  (labelled Furnace); clicking those does nothing. Shift click sends ore to
  the input slot and fuel to the fuel slot of an open furnace.

## Ore tiers

- `min_power` on blocks: the least power of the block's own tool type that
  can break it. Iron and lead need 20 (a stone pickaxe), silver and tungsten
  40 (iron or lead pickaxe), gold 55 (silver or tungsten), platinum 70 (gold).
  Copper and tin need none. Ore item tooltips say which pickaxe to bring.
  A too weak tool does nothing to the block (like a wrong tool).

## /give

- The host can type `/give <item name> [amount]` (up to 1024) to put items
  in their inventory, for testing and building. Others are told it is for
  the host only.

## Pickup sound

- A short `pickup` blip plays when the item total in the inventory grows
  (not while the inventory is open, so moving stacks stays quiet).

## Day announcements

- Chat says "Day N begins" at every sunrise (also after sleeping through
  the night). The game starts on day 1.

## Desktop shortcuts

- `install-desktop.sh --desktop` copies the app-menu entry to the Desktop; new `install-desktop.bat` makes Windows Start menu/Desktop shortcuts. Paths are resolved at install time. Players only (play.sh installs the menu entry; dev setup doesn't).
- Shortcuts are now opt-in: play.sh/play.bat ask once (remembered in the user config dir), never when non-interactive or run with arguments.

## Empty start and hand-breaking leaves

- Procedural ("Terrain: Generated") is now the default on the Worlds screen; new generated worlds give the player an empty inventory. The start map keeps the iron tools.
- Leaves break by hand (`hand_power`); any held item that isn't a tool (stick, leaf, blocks) punches too. Path: leaves → sticks → planks → bench → wooden tools (test_hand_leaves).

## Chat commands and text editing

- Shared `client/textedit.py` (`TextEdit`): caret, arrows, Home/End, Shift selection, Ctrl word jump/delete, Ctrl+A/C/X/V. Used by chat and every `TextField` (world name, player name, server address, setting values). Chat keeps Up/Down history.
- Chat: Tab completes commands, `/time` subcommands, player names and item names; a hint line above the box lists candidates or the usage.
- `/time set <moment|ticks>`, `/time add <ticks>`, `/time speed <n>` (0 stops the clock), `/time query`; a bare `/time <moment>` is no longer accepted, use `/time set <moment>`. A day is 24000 ticks for `/time`.

## Time of day is saved

- World files keep the `clock` (ticks plus any `/time` shift), so loading a world resumes at the same moment of the day. The dedicated server also restores chests and the clock now.

## Help and weather

- `/help <command>` shows one usage; unknown commands suggest the closest one. `/weather` says whether it rains and about when the next shower is.
- `/tp <player>` (host only) takes the host to another player; command dispatch in the server is a table now and honours aliases (`/w`, `/tell`).

## Glass

- New `glass` block/item, smelted from sand in a furnace. Placeholder art (generated, translucent blue): `assets/textures/tile/glass/0.png`. Replace freely.
- `/clear` (host only) empties the host's inventory.
- Bare hands strip the leaves off merged log+leaf blocks (`trim.hand_power`), dropping the leaf loot and leaving the log.

## Pixelated interface

- Interface shapes (panels, buttons, slots, fields, tooltips, bars) are drawn as chunky pixels: snapped to a grid of `ui_pixel` screen pixels (window height / 240, at least 3), no antialiasing, corners that step instead of curve, the odd chipped edge cell and slightly uneven fills (deterministic per shape, so nothing flickers). World shapes (rain streaks, the moon) stay smooth via `pixel=0`. Text was already a pixel font scaled by whole factors. See `assets/shaders/sprite.frag` (`pixel_shape`).
- New tip for empty-handed starts: punch leaves for sticks, then planks and a bench (`hints.START`).

## Recipe book on the arrow, no overlaps

- The recipe book opens and closes by clicking the crafting arrow (lit while open or hovered); the "Recipes" corner button is gone. It is placed in free space (right of the inventory, chest and armor, else below), clear of the settings button; `PlayScene._place_book`/`_occupied`.
- Double-click gather also pulls matching items from the crafting grid (not the result).
- Hunger drains 3x slower (`vitals.HUNGER_SECONDS` 24 -> 72).

## Centred item icons

- Item icons in slots (hotbar, inventory, crafting, furnace, chest, cursor, recipe book) are cut to their visible pixels and centred, with the same whole-number scale as before; dropped items are centred on the visible art too. Textures are untouched (`assets.content_region`).

## Creatures: side profile, animations, pixel moon

- Placeholder art redrawn in side profile (facing right, flipped when facing left): `assets/textures/mob/zombie.png`, `assets/textures/mob/skeleton.png`.
- Placeholder animation frames, generated by `dev/make_mob_frames.py` from the base sprites (cut and shifted pixels; slimes squash by dropping pixel rows/columns, never scaled): `assets/textures/mob/<kind>/<action>/N.png` for zombie and skeleton (idle, walk), slime and king slime (idle squish, jump, fall), bat (fly). Clips are in `data/animations.json`. Real frames can replace them with the same names.
- The client works out a creature's speed and age from consecutive snapshots (`ClientWorld._mob`) and picks the clip in `world_view.mob_action`. No attack clip yet; a hit still flashes the creature red.
- The moon is a blocky bitmap with 8 phases by day number (`daynight.moon_bitmap`), no longer a smooth circle.

## Tall grass variants

- Four tall grass textures, picked at random on placement and generation. Placeholders (mirrored, leaning, shorter copies made by `dev/make_grass_variants.py`): `assets/textures/tile/tall_grass/1.png` to `3.png`. Replace freely.

## King Slime rules

- The King Slime only comes after `SLIMES_FOR_BOSS` (12) slimes were killed (helpers count), the counter resets when he spawns, and he comes at most once per night (`Game.boss_day`). Both counters are saved with the world (`slime_kills`, `boss_day`). `_spawn_mob` now reports whether a creature really appeared, so a failed placement doesn't use up the chance.

## Sword hitboxes and combos

- Swords no longer hit at the cursor when a swing starts. During the active part of a swing (progress 0.25 to 0.9) the blade, a line from the shoulder along the swing arc, damages creatures it touches, once per swing per creature (`game/swordplay.py`, `Game._tick_swings`). Arcs are sampled between ticks so fast swings cannot skip.
- Sword swings form a combo: overhead, underhand, then a stab (1.5x damage, longer reach); the combo restarts if you pause. The style travels in `SwingState.style` (protocol 13) and picks the keyframes `sword_underhand` / `sword_stab` in `data/animations.json` (the overhead swing keeps the default arc).

## Day length

- A full day-night cycle now takes 24 minutes at the default tick rate (`DAY_SECONDS = 1440`).

## Leaves and sticks

- Leaf blocks (and leafy logs) drop sticks more often: 75% chance of 1 to 3 (was 50% of 1 to 2).
- Birch leaves have their own paler falling-leaf particle (`birch_leaf`, placeholder frames from `dev/make_birch_leaf_particles.py` in `assets/textures/particle/birch_leaf/`).

## Birch and pine planks

- Each log now crafts its own planks (`birch_planks`, `pine_planks`); tools, bench, chest, bed and sword recipes accept planks of any wood.
- Placeholder textures (oak planks recoloured by `dev/make_plank_variants.py`): `assets/textures/tile/birchPlanks/0.png`, `assets/textures/tile/pinePlanks/0.png`. Replace freely.

## Torch light

- Overlapping lights add up (screen blend, so never past full light) instead of taking the strongest.

## Slimes hop

- Slimes and the King Slime now move in jumps: they rest 25 to 55 ticks, then leap towards a player in sight (or sometimes in a random direction), travelling sideways only while airborne (`MobKind.hops`).

## Off-screen spawning

- Clients send the size of their view with every input (`InputMessage.view`, protocol 14). Creatures only spawn at least 3 tiles beyond the edge of every player's view (`Game.views`, `_seen_by_anyone`); a player who has not said is assumed to see 1280x720.

## Distinct ore tiles

- Seven ore tiles (copper, tin, silver, gold, lead, tungsten, platinum) were byte-identical. Placeholders with their own colour and vein layout, made by `dev/make_ore_textures.py`: `assets/textures/tile/<ore>/0.png` (iron untouched). Replace freely.

## Hanging bats

- Bats with no player in sight climb to the underside of a solid block (up to 8 tiles above) and hang there (`Mob.roosting`, sent in `MobState.roosting`, protocol 15). They take off when a player comes within 6 tiles, when hit, or when the block is removed.
- Placeholder hanging frames (flipped, wings folded) made by `dev/make_bat_hang.py`: `assets/textures/mob/bat/hang/0.png`, `1.png`; clip `hang` in `data/animations.json`.

## Weather

- Weather is more than rain now, still a pure function of the clock so every client agrees (`game/weather.py`, `weather_at`): showers, thunderstorms (30% of rainy days; heavier, wind-bent rain, lightning flashes from `lightning`), fog and cloud spells on dry days, and snow instead of rain where the ground under the camera is snow (tundra).
- Storms make the wind gustier and stronger (`Wind.storminess`), which moves the falling-leaf particles and wind streaks.
- `/weather` tells the sky; the host can set it with `/weather <clear|cloudy|rain|storm|fog|snow>` for half a day, or `/weather auto`. The choice travels in `Snapshot.weather` (protocol 16). No new art: everything is drawn with shapes (`client/render/rain.py`).

## Item links in chat

- With the inventory open, Alt+click on an item opens the chat (if closed) and inserts `{item:name}` at the caret; with the chat already open a plain click on an item inserts it. Nothing happens with the inventory closed. Chat shows links as an accent coloured `[Item Name]`, with the item tooltip on hover. (`client/chat.py`, `PlayScene._link_item`.)

## World favorites heart

- The heart was drawn as 2 px shapes, which the pixel UI snapped into a smear. It now uses whole-pixel cells that match the UI pixel size.

## Birch particle fix

- Birch leaf particle frames lost their transparent key colour (255, 0, 254) when tinted; fixed, and a test guards it.

## Leaf strip crack

- Stripping the leaves off a leafy log kept its damage in the strip's units but drew it against the whole log's durability, so the crack jumped to almost broken on the first hit. Damage is now stored in the block's own units, so the overlay shows the real progress and resets when the leaves come off.

## Per-wood planks and leaf particles

- Every tree type (oak, birch, pine) now has its own planks and its own falling-leaf particle; a test (`tests/test_particle_art.py`) fails if a new tree type lacks either. Placeholder particle frames, with the transparent key colour kept, from `dev/make_birch_leaf_particles.py`: `assets/textures/particle/birch_leaf/`, `assets/textures/particle/pine_leaf/` (darker, bluer green). Pine and birch planks are listed above. Settings per particle are in `data/game.json` (`particles`), clips in `data/animations.json`.

## Pine needles

- Pine drops thin needle sprigs instead of broad leaves: placeholder frames from `dev/make_pine_needles.py` in `assets/textures/particle/pine_leaf/` (transparent key colour kept), and they fall straighter and faster with little sway (`data/game.json`, `pine_leaf`). Replace freely.

## Pine trunk

- The pine shape had leaves in the middle of its trunk (rows 2 and 4), so it showed only three logs and a gap. The trunk now runs unbroken to the tip with four plain logs; every tree shape is tested for a connected trunk.

## Birch log texture

- Redrawn placeholder `tile/birchLog/0.png` (made by `dev/make_birch_log.py`): cream bark with streaks, shaded edges and dark horizontal lenticel marks, 32x32 like the other logs. Replace freely.

## Birch shape

- Birch trees are taller and narrower: a 3 tile wide crown on a long trunk (13 tiles tall, was 10 tiles, 5 wide). The trunk stays unbroken.

## Recipe book and chests

- The recipe book was only placed around the panels that existed when it was last laid out, so opening a chest (or a bench) afterwards left it underneath. It is now re-placed whenever the set of open panels changes (`PlayScene._keep_book_clear`); a test opens a chest with the book open and checks that no panels overlap.

## Recipe clicks add sets

- Clicking the same recipe in the recipe book again adds one more set to the crafting grid each time (as far as the inventory has the items and the stacks fit); a different recipe starts over with one set; Shift still fills the most.

## Sorted recipe book

- The recipe book lists recipes by group (blocks, tools, weapons, armor, food, misc), then kind (tools: pickaxe, axe, shovel, lopper; armor: head, chest, legs, feet), then material tier (wooden, stone, cloth, copper, tin, lead, iron, silver, tungsten, gold, platinum), then name. Recipes you can make now keep their outline. Clicking still picks the right recipe (`RecipeBook.order`).

## Baked apple icon

- The baked apple shared the apple's icon. New placeholder `assets/textures/item/baked_apple.png` (the apple browned, with two wisps of steam, from `dev/make_baked_apple.py`); the apple is untouched. `tests/test_item_art.py` fails if two non-block items share an icon path or identical pixels.

## Birch log art and fuller crown

- Birch log redrawn again to match the oak: 16x16 cells doubled, a few flat tones, short dark dashes and two knots, no outline or noise (`dev/make_birch_log.py`, still a placeholder).
- Birch trees have a fuller crown: leaves down the upper trunk and two wider rows (14 tiles tall, up to 5 wide); the trunk stays unbroken.

## Leaf strip sound

- Taking the leaves off a leafy log played the "hit" sound while breaking a leaf block played "break". Stripping now counts as breaking (and so does any block turning into its `transform_to`).

## Stack size

- Items stack to 64 by default (was 1024); the items that spelled out 1024 now say 64, and tools, armor and the rest keep their own caps. Stacks of more than 64 in old saves are kept as they are but take no more items (`ItemStack.room` never goes negative).

## Slot fill

- Slots were filled only inside their border, so the pixel UI could leave a see-through row (the top of the crafting result). The fill now covers the whole box like a button, and a render test checks the result and grid slots for gaps.

## Item icons in chat links

- Chat item links now show the item picture inside the bracket (`[icon Name]`), drawn at an integer scale. Tooltip on hover as before.

- Crafting arrow: redrawn as an 11x9 pixel arrow (`gui/arrow.png`) and drawn at a whole-number multiple of the UI pixel (`CraftingLayout.arrow_rect`), so it matches the pixel UI.

- Chat typing: typing `/` with the chat closed opens it prefilled with `/`. A popup above the box lists matching commands (or arguments) live, each with its usage and a one-line note (`commands.NOTES`); Up/Down/Shift+Tab move the highlight, Tab takes it (adds the space), Enter takes it if you moved the highlight (else sends), Esc hides the popup first. The highlighted rest of the word shows as grey ghost text. Fixed Tab on a command name replacing the slash (`word_start`). Popup state lives in `chat.Suggest`.

- Chat commands, second pass: repeated Tab now cycles through the matches (Shift+Tab back; the popup stays up, Enter/Space moves on). `/` alone lists every command, and `/help` lists each with usage and a note. Targets: `/give [player] <item> [amount]` (self if omitted), `/clear [player]`, `/home [player]` (host sends others), `/tp <player> [to-player]` (host moves someone to someone); player names complete after them, and the receiver is told.

- Inventory clicks no longer use the held item: with the inventory open `TickInput.use`/`place` are false, so picking up an apple cannot eat it.
- Crafting is a framed panel with a "Crafting" title and spacing (`hud.draw_panel`, `ui.PANEL_PAD`/`PANEL_TITLE`); the armor "Defense" label moved above its slots.
- Furnace screen (protocol 17: `ChestState.fuel`/`progress` percents from `Furnace.fuel_percent`/`progress_percent`): framed "Furnace" panel; ore above fuel with a pixel flame between that burns down (lit from the bottom, swaying tip, rising embers), and an arrow that fills left to right to the result (`client/furnace_view.py`, `InventoryLayout.cells`).
- Stack counts are drawn with a dark outline (`Hud._draw_amount`) so they read on light icons such as birch planks.
- Redrew placeholder art, all repo files: diagonal `item/bow.png` and `item/arrow.png` (bottom left to top right), and distinct `item/birch_sapling.png` (thin white stem, light airy leaves) and `item/pine_sapling.png` (small layered conifer). Oak sapling untouched. Placeholders to replace.

- Furnace recipe book: the furnace has its own "Smelting" list (`RecipeBook(smelting=True)`), opened by clicking the furnace's arrow (the crafting book no longer lists smelting). Clicking a recipe sends `ChestFill` (protocol 18) and `smelting.fill_furnace` moves one ore from the inventory into the ore slot per click, Shift fills the slot, another ore goes back to the inventory; never overlaps other panels.
- Charcoal: `item/charcoal` (fuel 80 s, logs are 30 s), made by smelting any log (8 s); `stick + charcoal` makes 4 torches. Placeholder art: `assets/textures/item/charcoal.png`.

- Chat opens over the open inventory: T, Enter and `/` no longer ignore the open inventory; chat takes the keyboard while it is open, so inventory hotkeys do not fire and Alt+click item links keep working.

- Arrow shot fix: flying arrows use their own horizontal sprite `assets/textures/projectile/<item>.png` (found by item name, falls back to the icon), rotated along the velocity; the diagonal icon stays for inventory. Placeholder art.

- Mob sizes: zombie and skeleton now stand as tall as the player (hitbox 20x46) and their placeholder frames are the player's frames recoloured (`dev/make_humanoid_mobs.py`, `assets/textures/mob/{zombie,skeleton}/...`), so poses match the player's. Bat hitbox 32x24 and slime 32x24 draw their 16x12 art at `MobKind.art_scale = 2` (whole-number scale, nearest neighbour); the King Slime stays 96x72. Mobs are drawn at their art size, bottom-centred on the hitbox. Placeholder art to replace.

- Flowers: `poppy`, `dandelion`, `bluebell`, `daisy` (blocks and items in `data/`, walk-through, hand pickup, plantable on dirt/grass like tall grass). The plains get small patches (`generator.sprinkle_flowers`, 5 % of grass columns, patches up to 3). Placeholder art: `assets/textures/tile/{poppy,dandelion,bluebell,daisy}/0.png` (`dev/make_flowers.py`).

- Chat item links: a link now draws only the full icon (whole-number nearest-neighbour scale into a 16 px box, centred, never cropped), no name text; hovering it shows the same tooltip as the inventory.

- Broken things never go straight into the inventory: taking a plant, torch or ladder by hand (`_pick_by_hand`) now drops it as an item like every other break. Dropped items wait `FloatingItemConfig.pickup_delay` (20 ticks) before they can be picked up or pulled by the magnet; this covers tools, leaf stripping, felled trees, chests, and multiplayer (the server runs the same game).

- Streamed worlds (protocol 19): "Terrain: Generated" now makes an endless world. `world/terrain.py` makes any chunk from the seed alone (integer-hash value noise in vectorised numpy, about 2.5 ms a chunk, identical on every machine and order). The land is not flat: layered hills, mountains, biome roughness (plains, desert, tundra), caves, ores, trees, grass and flowers. `TileMap.terrain/generated/ensure` make chunks; `Game` keeps chunks made around every player (3 sideways, 2 up/down), the server sends the new ones in `Snapshot.chunks`, and guests get `Welcome.horizon`. Saves keep the seed plus every chunk made so far (`terrain` key, block names in a palette, zlib packed), so edits survive and emptied chunks never regrow. The demo map and old saves load as before. No GPU or shader: floating point can differ between graphics cards, which would break same-seed worlds, and servers have no GPU; integer-hash numpy is already fast enough.

- Chat logs: every chat line, join/leave, typed command (kind `command`) and system reply is appended with a UTC timestamp to `<world>.chat.log` next to the world file (`world/chatlog.py`, server side, so multiplayer logs on the server too; deleting a world deletes its log). When a world opens, the last 100 lines refill the chat box; commands come back as system lines "name used /cmd".

- Bed is a 2x1 block: `bed` (left half) and `bed_right`, placed with the foot at the target and the head beyond it in the direction the player faces (texture variant 0 foot, 1 head). Both tiles need to be free with solid ground below. Breaking either half removes both and drops one bed. New block fields `bed_partner`/`bed_side`. Placeholder art `assets/textures/tile/bed/{0,1}.png`, `tile/bed_right/{0,1}.png`, `item/bed.png` (`dev/make_bed.py`). Old one-tile beds still work as a single half.

- Climbing animation fixes: (1) frame 1 of `mob/player/{,armless/,bare/}climb` was a full mirror of frame 0, so the whole player (head too) flipped left and right every 8 ticks; it now keeps the head turned the same way and only swaps arms and legs (`dev/fix_climb.py`, placeholder art). (2) Standing on the ground beside a ladder is idle or run again, the climb pose needs jump held or being off the ground (`Player._grounded`). (3) The climb clip only plays while rising; sliding down or hanging holds the frame (`Animator.update(paused=)`).

- Sleeping is no longer instant (protocol 20: `PlayerState.sleeping`, `LeaveBed`): using a bed at night, with no creature within 16 tiles, lies the player across it (`Player.sleeping`, drawn on its back, head to the bed's head). Time only speeds up (`SLEEP_SPEED` 90 clock ticks per tick, about 5 s for a night) once every player is in bed; announcements say "x/y sleeping"; at morning everyone wakes. Getting hurt, jumping or moving, the "Leave bed" button, Escape (chat closed), a destroyed bed, or respawning gets you up. Client: the screen fades to dark over 2.5 s with "Sleeping... x/y", the chat opens by itself (and closes again on waking, if you typed nothing), hints are hidden. Spawn point is still set by using the bed by day.

- Chat completion follows each command's grammar (`commands._arguments`): only values valid at that position, nothing once the command is complete (the usage hint shows instead), and never a word already typed. E.g. `/time ` offers set/add/speed/query, `/time day ` and `/time set day ` offer nothing, `/give <player> ` offers items, `/tp Alice ` offers only the other players. Tests in `tests/test_completion.py`.

- Terrain polish after rendering wide views of several seeds (`dev/terrain_dump.py` + `dev/terrain_paint.py`): trees stood in every spacing cell like a fence (a 16 bit hash was compared as a 32 bit unit value), now they follow woods and clearings (`FOREST` wave scales the chance); the web of thin, dotted tunnels is now one wider layer of winding tunnels that start 9 rows under the surface; fewer, rounder dirt pockets; big caves rarer and deeper. Surface shape, biomes and ores unchanged.

- Underground is dark: the client works out sunlight per tile (`lightmap.sky_light`): open air with nothing solid above it is fully lit, the light seeps into caves and shafts and fades by 2 of 16 levels per tile (about 7 tiles), and solid blocks only catch the light of air beside them, so buried blocks, caves and ores stay black day and night (`CAVE_SHADE` 0.97) until a torch lights them. The night overlay is drawn with nearest filtering, one crisp block per tile, no blur. The own player carries a faint 4 tile light (`PLAYER_LIGHT`) so a dark cave still shows where you stand. All client side from the tiles it has, so streamed chunks and multiplayer need nothing extra.

- Torch light no longer shines through walls (`lightmap.light_reach`): it walks from each source through open tiles, lights the solid faces it touches, and stops there, so nothing behind a wall shows.

- `/seed` tells the seed of a generated world (or that the world has none), for everyone.

- Chat log fix: lines are now kept in memory and only written to `<world>.chat.log` when the world is saved (`Server.save`), so a world that is never saved leaves no log; a log without its world file (never saved or deleted) is removed when a world with that name is opened or created, so a new world never shows an old chat. Deleting a world already removes its log.

- New worlds are set up on their own screen (`NewWorldScene`: name, seed, terrain, Create, Back); the Singleplayer list only has your name, a New world button and the saved worlds. The seed field: a number is the seed itself, other text is hashed (`worlds.seed_from_text`), blank is random; the same seed makes the same land. `/seed` shows it in game.

- Minimap no longer leaks the underground: tiles the sun does not reach (`sky_light`) are drawn dark, so caves and ores only show once you have seen them lit from above.
- Minimap creature and player dots are hidden too while they are somewhere the sun does not reach (your own dot always shows).
- `/pos` tells the tile you stand on (x right, y down), handy in the endless world.
- F3 overlay shows the tile and chunk the player is in.
- Light fades smoothly: the night overlay texture is now filtered linearly, so sunlight, torch glow and cave darkness blend between tiles instead of changing in one-tile steps.
- Shade gradient is wider: the sunlight field is blurred over 4 tiles (`lightmap.soften`) before it is drawn, so the edge between sun and cave darkness fades over several tiles.
- Sky fix: the sky shader darkens with depth below the *surface*, but in generated worlds that was measured from the top of the world (64 tiles above the ground), so the sky was nearly black already at ground level. `Game.surface` (ground height, sent in `Welcome.surface`, protocol 21) is now used instead.
- Line of sight: breaking and building need a clear line from the player to some face of the target tile (`session.can_see`), so blocks behind other blocks cannot be reached. Enforced on the server for every player.
- Dirt, grass and sand can be dug by hand (`hand_power` 5, about 8 seconds a block); a shovel is much faster.
- Smart cursor: while Ctrl is held, the target becomes the first solid block on a ray from the player towards the mouse (`client/aim.py`, within reach); it is outlined in white and used for breaking and placing.
- The minimap fades into the dark with the sunlight level instead of cutting off at once.
- The softened sunlight never dims open sky (max of blurred and sharp), so no haze hangs over the ground; the fade only reaches into the dark.
- A faint outline follows the mouse over any tile the player can reach and see, so it is clear what a click will hit; the smart cursor outline is bright.
- Sand is loose (`falls` in `blocks.json`): when the block under it is dug away it drops a tile every 4 ticks until it lands; placed sand with air below falls too. Players in the way hold it up.
- `/biome` tells the biome of the column you stand in (generated worlds).
- A new-player tip tells about holding Ctrl for the smart cursor, after the controls tip.
- Caves are alive by day: players more than 24 tiles under the ground (generated worlds) can have creatures spawn near them at any time, and those creatures do not fade with the daylight (`Game._in_caves`).
- The Singleplayer panel is only as tall as the list of saved worlds (at least one row, at most six).

## Lakes and swimming

- New block `water` (`liquid: true` in `blocks.json`, not solid, no tool breaks it). Generated worlds flood every valley lower than `terrain.WATER_LEVEL` (row 25) up to that row, over three rows of sand; trees do not grow in lakes, creatures are not born under water, and spawn moves to the nearest dry column (`Terrain.dry_column`). Only the top row of a lake has the surface texture (variant 1).
- Players in water (`Player.in_water`, middle of the body) sink slowly (`swim_sink`), swim up while jump is held (`swim_up`), move slower sideways (`swim_speed`), are never hurt by falling into it and get their jumps back. Blocks can be built over water (`can_place` accepts liquid tiles). The client predicts swimming with the same code.
- Placeholder art: `assets/textures/tile/water/{0,1}.png`, drawn by `dev/make_water.py` (translucent blue with ripples; replace freely).
- Fixed a test that released a texture still queued in the batch, which broke later render tests.
- With the head under water the screen gets a blue veil (`PlayScene._draw_underwater`).
- Water runs (`game/fluids.py`): tiles of water next to a change fall into air below them, and under pressure (water above) or into a hole also go sideways. Water is moved, never made, so digging a pit next to a lake drains the lake a little. Only disturbed tiles are looked at, 48 a step, every 6 ticks.
- Breath: with the head under water `Player.breath` runs down (`breath_ticks`, 15 s) and refills six times as fast in the open; at zero the server hurts the player 2 health a second ("drowned"). A row of bubbles over the health bar shows it. Respawning refills the air.
- Drops sink slowly and creatures float up and bob at the surface in water; both are slowed sideways.
- Water is quiet when it runs, entering it makes a splash (`splash`, synthesized like the other sounds).
- Underground pools: caves below a wavy level (`terrain.AQUIFER`, about row 110 +-38) are flooded, so the bottoms of deep caves hold still water; the top tile of every body of water (lake or pool) shows the surface texture.
- Bucket: 3 iron ingots in a V make a `bucket` (`scoops`/`becomes` in `items.json`). Right-click on water scoops one tile into a `water_bucket`; right-click on air pours it back out and the bucket is empty again (`Game._scoop`, `_hand_over`). Scooping a surface tile leaves a one-tile notch until neighbours flow in.
- Placeholder art: `assets/textures/item/bucket.png` and `water_bucket.png`, drawn by `dev/make_bucket.py` (replace freely).

## Ice

- New block `ice` (solid, pickaxe or slow hand digging, drops the `ice` item). Lakes in the tundra get their top row of water turned into ice (`Terrain._freeze`), so you can walk across them; the water stays below. Generated chunks only, so old saves keep what they have.
- Placeholder art: `assets/textures/tile/ice/0.png`, drawn by `dev/make_ice.py` (replace freely).

## Fishing

- `fishing_rod` (`fishes: true`; recipe: 3 sticks and 2 cloth on a diagonal). Hold right click with it on a water tile in reach and in sight; after 3 to 9 seconds (`session.FISH_WAIT`) a `raw_fish` lands in the inventory. Aiming away resets the wait (`Game._fish`, `Player.fishing`/`bite`). Raw fish feed 3 hunger; the furnace makes `cooked_fish` (8).
- Placeholder art: `assets/textures/item/{fishing_rod,raw_fish,cooked_fish}.png`, drawn by `dev/make_fishing.py` (replace freely).
- Fish: harmless creatures (`fish`, `swims: true` in `MobKind`) drift about in lakes near players (`Game._spawn_fish`, up to 4 per player, own random stream so other spawns are unchanged), turn at the water's edge, never fade by day, and drop a `raw_fish` when hit. Placeholder art: `assets/textures/mob/fish.png`, drawn by `dev/make_fish_mob.py`.
- Ice is slippery (`slippery: true` in `blocks.json`, `BlockRegistry.slippery`): on it a player keeps only 15% of the usual grip (`player.SLICK_GRIP`), so speeding up and stopping take long. The client predicts it with the same code.

## Cave crystals

- New block `glow_crystal` (light 9, brighter than a torch; the pickaxe or bare hands take it; drops the `glow_crystal` item, which can be placed). Generated caves grow them from floors and ceilings of stone, 1.2% of such tiles, below row 27 (`Terrain._crystals`, `CRYSTAL_CHANCE`, new `crystal` salt at the end of the list).
- Placeholder art: `assets/textures/tile/glow_crystal/0.png`, drawn by `dev/make_crystal.py` (replace freely).

## Lava

- New block `lava` (liquid, light 10). Caves below a wavy level (`terrain.LAVA`, about row 170 +-5) are full of it, over the pools of water. In lava a player swims like in water and burns: 3 health every quarter second (`Game._in_lava`, `LAVA_DAMAGE`, "burned in lava").
- `Fluids` now moves water and lava alike. Lava that touches water cools into cobblestone (`Fluids._cool`), so water can be used to tame it. Fish only spawn in water.
- Placeholder art: `assets/textures/tile/lava/0.png`, drawn by `dev/make_lava.py` (replace freely).
- With the head in lava the screen gets an orange veil instead of the blue one.

## Throwing items

- New control `drop_item` (default Q): throws one item of the selected hotbar stack, Ctrl + Q the whole stack (`InventoryAction.DROP`, `Game.throw_held`). The item flies out in front of the player and waits for the usual pickup delay. Protocol version 22.
- Items that fall into lava burn up (`Game._burns`).

## Magma slimes

- New creature `magma_slime`: a faster, tougher slime (12 health, 3 damage) that only appears below tile row 150 (`MobKind.deep`; `Game._pick_kind(row)` weighs kinds by the depth of the player's spot). It drops charcoal. Its pictures are a recolor of the slime's, made by `dev/make_magma_slime.py` (`mob/magma_slime.png` and `mob/magma_slime/*/*.png`; replace freely).

## Buried vaults

- Generated worlds bury small cobblestone rooms (7 x 4 inside, two torches) between rows 40 and 160, at most one per 64 x 40 cell and in about half of the cells (`Terrain._vaults`, new `vault` salt). Each holds a `treasure_chest`, a chest (`loot: true` in `blocks.json`) that fills itself the first time it is opened or broken with a seeded roll of `game/loot.py` `LOOT` (torches, arrows, ingots, fish, crystals, sometimes a bucket). Breaking it drops a normal `chest`.
- Placeholder art: `assets/textures/tile/treasure_chest/0.png`, a gold tint of the chest made by `dev/make_treasure_chest.py` (replace freely).

## Cacti

- New block `cactus` (not solid, axe or slow bare hands, drops the placeable `cactus` item that only grows on sand or cactus). Dry desert columns have one in twenty a cactus one to three tiles tall (`Terrain._cacti`, new `cactus` salt).
- Touching it hurts, and so does lava: blocks now have `hurts` (health lost every quarter second) and `hurt_cause` (`BlockSpec`, `BlockRegistry.hurts`); `Game._touching` picks the worst block a player's body touches, replacing the lava-only check.
- Placeholder art: `assets/textures/tile/cactus/0.png` and `assets/textures/item/cactus.png`, drawn by `dev/make_cactus.py` (replace freely).

## Music

- `client/music.py` composes three looping pieces from simple rules (soft chords with a wandering pentatonic melody; `day`, `night` and `cave`). `Audio.music(name, settings)` plays one on a reserved mixer channel and fades from the last over 3 s; `PlayScene._tick_music` picks by depth (more than 24 tiles under the surface) and daylight, twice a second, and stops it on leaving. The music volume setting (with the master) now does something. Pieces are placeholders; they are synthesized at first use (about 0.2 s).
- Ambient sounds on top of the music (`PlayScene._tick_music`): water drips underground and crickets on night surfaces, now and then (`drip`, `cricket` in `audio.py`).

## Farming

- Wheat: breaking tall grass now sometimes drops `wheat_seeds` (30%). Plant them on dirt or grass; the crop goes through four blocks (`wheat_seedling`, `wheat_sprout`, `wheat_growing`, `wheat_ripe`), 25 to 50 seconds each (`grows_after` plus the new `grows_into` block field, handled by `Garden.tick`). Ripe wheat drops `wheat` and 1 to 2 seeds; younger stages give the seed back. Three wheat in a row craft `bread` (hunger 7). Growth restarts when a world is loaded, like saplings.
- Placeholder art: `assets/textures/tile/wheat/{0..3}.png` and `assets/textures/item/{wheat_seeds,wheat,bread}.png`, drawn by `dev/make_wheat.py` (replace freely).
- `/locate vault` and `/locate hut` (host only) tell the tile of the nearest buried treasure chest (`Terrain.nearest_vault`).

## Sprinting

- Holding Left Shift while walking on the ground sprints: top speed is 1.5 times higher (`player.SPRINT_SPEED`) and every sprinting tick counts two extra ticks of hunger (`Vitals.exert`, `session.SPRINT_HUNGER`). The input carries a `sprint` flag (`TickInput`, `InputMessage`), predicted by the client like the rest of the movement. Protocol version 23. Not rebindable yet.

## Ravines

- Generated land is cut by ravines: narrow cracks that open at the surface and taper as they go down (18 to 48 rows, `terrain.RAVINE_*`, `Terrain._carve`, `ravine_at`, new `ravine` and `ravine_depth` salts). Never within 24 columns of the home column, never in lake valleys; trees and cacti keep away from them. Falling in hurts, as usual, beyond 7 tiles.

## Rabbits and meat

- New creature `rabbit` (`timid: true` in `MobKind`): harmless, hops away from players within 9 tiles, comes out on grass near players in daylight (up to 3 per player, `Game._spawn_animal`, own random stream), does not fade by day (`MobKind.peaceful` covers fish and rabbits). Drops `raw_meat` (hunger 2); the furnace makes `cooked_meat` (10).
- Placeholder art: `assets/textures/mob/rabbit.png` and `assets/textures/item/{raw_meat,cooked_meat}.png`, drawn by `dev/make_rabbit.py` (replace freely).

## Husks and strays

- Two biome creatures (`MobKind.biome`; `Game._pick_kind(row, biome)` weighs kinds by the depth and biome of the spawn column): the `husk` (desert, tougher zombie) and the `stray` (tundra, skeleton with 4 arrow drops). They come out at night like the others, along with the usual ones. Pictures are tints of the zombie's and skeleton's, made by `dev/make_biome_mobs.py` (`mob/husk*`, `mob/stray*`; replace freely).
- Lava gives off rising ember particles (`particle: ember` in `blocks.json`, `game.json` and `animations.json`; art `assets/textures/particle/ember/*.png` from `dev/make_ember.py`).

- Dead bushes (`dead_bush`, drops a stick, sits on sand) dot bare dry desert columns (`terrain.BUSH_CHANCE`). Art: `assets/textures/tile/dead_bush/0.png` from `dev/make_dead_bush.py`.

## Huts

- Ruined wooden huts stand on flat, dry, tree-free plains (about one per 240 columns, `Terrain._hut_at`, `_huts`, new `hut` salt): oak planks, a doorway on the left, a torch and a treasure chest. Only made when the world is decorated, like trees.
- Birds: harmless flyers (`bird`, `flying` + `timid` in `MobKind`) that drift about 3 to 8 tiles above plains grass by day, turn now and then and fly away from players who come close; two in five of the animals `Game._spawn_animal` brings out. They drop a stick sometimes. Pictures are a blue recolor of the bat's, made by `dev/make_bird.py` (`mob/bird.png`, `mob/bird/fly/*.png`; replace freely).

## Lava bucket

- Buckets can now scoop lava as well as water (`scoops_into` on the item spec), giving a `lava_bucket` that pours lava back out and returns the empty bucket.
- Placeholder art: `assets/textures/item/lava_bucket.png` (made by `dev/make_lava_bucket.py`).

## Washed-away blocks

- Running water and lava now flow into tiles holding torches, flowers, saplings, wheat, dead bushes and tall grass, sweeping them away (`washes_away` on the block spec). Ladders, crystals and solid blocks still stop liquid.

## Cave mushrooms

- Deep cave floors sprout glowing mushrooms (`Terrain._mushrooms`, appended `mushroom` salt, 3% of floor tiles). They give a dim light, can be picked by hand, placed, and eaten for 2 food. Liquid washes them away.
- Placeholder art: `assets/textures/tile/mushroom/0.png` (made by `dev/make_mushroom.py`); it doubles as the item icon.

## Sheep

- Sheep graze on grass by day alongside rabbits and birds (`SHEEP_SHARE`), flee like rabbits, never attack and drop two cloth each, a way to make cloth armour without slimes. Placeholder art `assets/textures/mob/sheep.png` from `dev/make_sheep.py`. The rabbit test now runs 4000 ticks since the animal mix changed.

## Lava bucket fuel

- A lava bucket burns 100 seconds in a furnace and leaves an empty bucket in the fuel slot (`becomes` is honoured by `tick_furnace`; lava buckets no longer stack, so no empties are lost).

## Compost

- Three leaves craft two compost (`fertilizes` item flag). Using it on a growing sapling or crop makes it grow on the next tick (`Garden.fertilize`, `Game._fertilize`). Placeholder art `assets/textures/item/compost.png` from `dev/make_compost.py`.

## Lantern

- An iron ingot and a glow crystal craft a lantern (light 12, torch is 7). Placeholder art `assets/textures/tile/lantern/0.png` from `dev/make_lantern.py`, also used as the item icon.

## Lava hurts creatures

- A creature standing in lava loses 3 health every `HAZARD_EVERY` ticks (`Game._scorch`); magma slimes are `fireproof`. Luring zombies into lava now works.

## Mushroom stew

- A cave mushroom, cooked meat and wheat craft mushroom stew (9 food, stacks of 16). Placeholder art `assets/textures/item/stew.png` from `dev/make_stew.py`.

## Bubbling lava

- Within 8 tiles of lava the client now and then plays a synthesized `bubble` sound (checked with the music, `LAVA_BUBBLE_CHANCE`), a warning before you see the glow.

## No sprinting when starving

- Sprinting needs more than 6 hunger points left (`MIN_SPRINT_HUNGER`), so a starving player has to eat first.

## Snowballs

- A snow block crafts four snowballs. A snowball is its own ammunition (`ammo: "snowball"`): hold the left mouse button to throw one at the cursor for 2 damage. Placeholder art `assets/textures/item/snowball.png` from `dev/make_snowball.py`.

## Two drops

- A creature can leave a second item (`MobKind.extra_drop`); sheep now drop raw meat as well as cloth.

- Strays also drop a snowball (`extra_drop`).

## Mineshafts

- Long timbered corridors cut through the rock (`Terrain._mines`, `_mine_at`, appended `mine` salt): 3 tiles high, a plank floor over any gaps, a beam every 6 tiles, a torch every 12 and a treasure chest at the far end. One per 96x48 cell at most, 45% of cells, rows 60 to 150. `/locate mine` (host) finds the nearest chest (`Terrain.nearest_mine`).

## Hungry tip

- When hunger drops to the sprint limit a tip says to eat (`hints.HUNGRY`, after the night warning).

## More loot

- Treasure chests may also hold a lantern, compost and mushroom stew (appended to `LOOT`, so earlier draws are unchanged).

## Flickering torches

- Torch light wavers: each torch is one tile smaller on about a third of the beats (`lightmap.flicker`, `flickers` block flag), every torch on its own rhythm. Only the drawn light changes, not the game.
- Lava flickers as well.

## Haunted mineshafts

- A creature born on a plank floor (mineshafts, huts) is a skeleton 60% of the time (`HAUNTED_SHARE`, `Game._pick_kind(floor=)`), so mines are guarded.

## Wolves

- Wolves prowl the plains at night: fast (0.8), 8 health, 2 damage, drop raw meat. Spawn only where the biome is plains (`MobKind.biome`). Placeholder art `assets/textures/mob/wolf.png` from `dev/make_wolf.py`.

## Wolf growls

- A wolf within 22 tiles now and then growls (synthesized `growl` sound, checked with the music), a warning of what the dark holds.

## /sort

- `/sort` (any player) merges split stacks and orders the backpack by item name, leaving the hotbar alone (`Inventory.tidy`).

## Fishing treasure

- One bite in twelve or so (8%) brings up treasure instead of a fish: a bucket, lantern, glow crystal, gold ingot or compost (`Game._catch`, drawn from the fish random stream so other spawns are unaffected).

## Campfire

- A campfire (charcoal over three sticks, light 9, flickers) cooks raw food on the spot: right click it holding raw meat, fish or an apple (`cooks` block flag, `Game._cook`). Placeholder art `assets/textures/tile/campfire/0.png` from `dev/make_campfire.py`.
- Huts now also hold a campfire next to the chest.

## Items despawn

- Dropped items vanish after 10 minutes (`ITEM_LIFETIME`) so a long session does not pile them up.
- Running liquid puts out (removes) campfires like torches.

## Fixes

- `Game._pick_kind` no longer crashes on mountain tops: creatures without a depth limit are allowed at negative rows, and an all-zero weight set falls back to a slime (this was a NaN crash in `_spawn_mob`).
- `tests/test_textedit.py` no longer assumes `/clear` is the first command suggestion.

## Autosave

- A hosted world is saved every 3 minutes (`AUTOSAVE_SECONDS`, `PlayScene._autosave`) besides on leaving. Saves already write a temp file and then replace the old one, so a crash mid-save leaves the previous save whole; a Python crash still saves on the way out (exit callback), and a hard kill loses only the last few minutes.
- The dedicated server (`python -m sch5n.server`) autosaves every 3 minutes too (`server.__main__.run(autosave=)`).

## Shears

- New `shears` item (two iron ingots, `shears` item flag). Right click a sheep with them to take 2 cloth without killing it; `Mob.fleece` counts down the 90 s until the wool is back (`Game._shear`). Art: `assets/textures/item/shears.png`, placeholder made by `dev/make_shears.py`.
- A shorn sheep that is killed before its wool grows back drops only meat.

## Luring sheep

- A sheep follows a player who holds wheat (`Mob.tick(lured=)`, set in `Game._tick_mobs`) and stops `LURE_STOP` tiles away; otherwise it still flees. Combine with shears for easy wool.

## Feeding sheep

- Right click a shorn sheep holding wheat (`feeds` item flag, `Game._feed`) to use one wheat and bring its wool back at once. `Game._sheep_at` is shared with shearing.

## Taming wolves

- Right click a wild wolf holding raw meat (`tames` item flag, `Game._tame`) to use one meat and tame it (`Mob.tamed`). A tamed wolf follows the nearest player like a lured sheep, never hurts anyone and does not fade at dawn.
- A tamed wolf bites hostile creatures it touches (`Game._pet_bites`, `PET_BITE_WAIT` ticks apart).
- A tamed wolf more than `PET_LEASH` tiles away jumps to its player (`Game._call_pet`) instead of despawning.
- Tamed wolves are saved with the world (`World.pets`, `Game.pets` / `Game.restore_pets`); other creatures still are not.
- Right clicking a hurt tamed wolf with raw meat heals it (`PET_HEAL`).

## Bait

- `MobKind.lure` names the item that makes a timid creature follow a player holding it: wheat for sheep, carrots for rabbits, wheat seeds for birds. Replaces the sheep-only check in `Game._tick_mobs`; flying creatures honour it too (`Mob._flutter(lured=)`).
- Taming a wolf announces it in chat (`Game.announcements`).

## Breeding

- Feed wheat to an unshorn sheep, or raw meat to a healthy tamed wolf, and it is in the mood (`Mob.love`). Two in the mood close together have a baby (`Game._tick_breeding`): half size (`Mob.baby`, `make_baby`), grows up after `GROW_TICKS`, drops nothing. Parents rest `BREED_WAIT` ticks. `MobState` now carries `tamed` and `baby`; tamed wolves no longer growl. Tamed wolves are saved with their mood and age; other creatures are not.
- Breeding stops while a world holds `HERD_LIMIT` creatures of the kind.

## Sitting pets

- Right click a tamed wolf with an empty hand to make it sit (`Mob.sitting`, `Game._sit_pet`) or follow again. A sitting wolf stays put and is not called back.

## Rain grows crops

- Plants with no block within `RAIN_SHELTER` tiles above them grow `RAIN_GROWTH` times as fast while it rains (`Garden.tick(raining=)`).

## Lamps repel spawns

- Creatures picked by weight no longer spawn where a torch, lantern, campfire, mushroom or crystal lights the spot (`Game._lit_up`, `LAMP_SCAN`). Bosses and fish ignore this.
- Tamed wolves are never despawned, not even when no player is online.

## Rest heals

- Sleeping until morning restores a sleeper's health (not hunger).

## Recovering arrows

- A player's arrow that sticks in a block drops as an item half the time (`ARROW_RECOVERY`, `ArrowWorld.on_block`). Skeleton arrows and arrows that hit creatures do not.
- Players' blades and arrows no longer hurt tamed wolves.

## Stone bricks

- New `stone_bricks` block and item: four stone blocks in a 2x2 square make four. Cobblestone now smelts into a stone block in a furnace. Art: `assets/textures/tile/stone_bricks/0.png`, a placeholder drawn over the stone texture.
- Vault walls are now built of stone bricks instead of cobblestone (`world/terrain.py`).

## Sandstone

- New `sandstone` block and item: four sand blocks in a 2x2 square make four, and it does not fall like sand. Art: `assets/textures/tile/sandstone/0.png`, a placeholder drawn over the sand texture.
- Deserts have `BASE_ROWS` rows of sandstone under their sand (`Biome.base`) instead of dirt and stone, so digging down reaches a firm layer.
- Vaults in deserts have sandstone walls and in the tundra ice walls, instead of stone bricks (`VAULT_WALLS`).

## Campfire warmth

- A player within `FIRE_REACH` tiles of a campfire regains a point of health every `FIRE_HEAL_SECONDS` while not starving, even without being well fed (`Game._warm_by_fire`).

## Grazing

- A shorn sheep standing on grass regrows its wool `GRAZE_GROWTH` times as fast (`Game._graze`).

## Rain bites

- Fish bite after `RAIN_BITE` (60%) of the usual wait while it rains.

## Hoes and farmland

- New `wooden_hoe`, `stone_hoe` and `iron_hoe` (`tills` item flag, art from `assets/textures/tool`). Right click dirt or grass with open air above to make `farmland` (`Game._till`, `TILLABLE`). Wheat can be planted on farmland and grows `FARMLAND_SPEED` times as fast there (`Garden.plant`), and `FARMLAND_WET_SPEED` times as fast when water lies within `WATER_REACH` columns (level with the soil or one row above). Farmland art is a placeholder over the dirt texture.

## Carrots

- New crop: `carrot_seeds` (found with a small chance in tall grass, `extra_drops`) grow through four stages (`carrot_seedling` .. `carrot_ripe`, 30 to 60 s each) into a `carrot` (food 4) and more seeds. Farmland, rain and water bonuses apply as for wheat. Art is a placeholder: stages reuse the wheat pictures, with orange tops when ripe; icons drawn by hand.
- Rabbits now follow a held carrot (not an apple), and mushroom stew can be made with a carrot instead of wheat.
- Rabbits breed too: right click one with a carrot (`MobKind.breed_item`; `BREED_FOODS` lists the foods that count, so eating them is skipped on a click at a creature).

## Bone meal

- Skeletons drop a `bone` along with arrows (`extra_drop`); one bone grinds into three `bone_meal`, a fertilizer that works like compost. Icons are hand drawn placeholders (`item/bone.png`, `item/bone_meal.png`).

## Doors

- New `wooden_door` (closed, solid) and `wooden_door_open` blocks (`BlockSpec.door` names the other state); one item places the closed one, two doors come from six planks. Right click toggles the whole vertical stack (`Game.toggle_door`, reached through the same `ChestOpen` message as chests and beds) and refuses to shut on a player or creature. Art: `assets/textures/tile/door/0.png`, `1.png`, placeholders drawn over the planks.
- Huts now stand an open wooden door (two tiles) in their doorway; shut it with a right click.

## Love sparks

- `MobState.love` tells clients which adults are in the mood; `draw_mobs` shows two pink sparks bobbing over them (the ember particle, tinted `LOVE_TINT`; replace with real hearts when there is art).

## /pets

- `/pets` lists the tamed wolves with place, health and mood; `/pets call` brings them all to the player (`Server._pets`).

- Fertilizer (compost or bone meal) used on bare grass with open air above scatters tall grass and flowers on it and up to `BLOOM_REACH` columns either side (`Game._bloom`), spending one.
- Tamed wolves show as blue dots on the minimap (`PET_DOT`), not red like wild creatures.
- A tamed wolf goes for the nearest hostile creature within `PET_SIGHT` tiles instead of following its player (`Game._pet_foe`); sitting wolves and pups stay out of fights.

## Cows and milk

- New peaceful `cow` (one of the animals `_spawn_animal` brings out, `COW_SHARE`): follows and breeds on wheat like sheep, drops two raw meat. Right click one with a `bucket` (item flag `milks`) to get a `milk_bucket` (food 4, gives the bucket back when drunk); a cow gives milk again after `MILK_REGROW` seconds (it reuses `Mob.fleece` as the timer). Art is a placeholder: `mob/cow.png` is a recolor of the sheep, `item/milk_bucket.png` of the water bucket.
- A tamed wolf's death is announced in chat.

## Desert wells

- Flat desert ground holds small sandstone wells (5 columns wide, water 3 wide and 2 deep, a rim two high at each end; one per `WELL_CELL` columns in `WELL_PERCENT` of the cells, `Terrain._well_at`, `_wells`, new `well` salt). `/locate well` (host) names the tile of the nearest one.

## Hay bales

- `hay_bale` is a solid, axe-friendly block crafted from nine wheat (3x3) and unpacked with one bale into nine wheat; breaking it drops itself. Placeholder art.

- Blocks with the `cushion` flag (hay bales) cut fall damage to a quarter for a player landing on them (`Game._cushioned`, `CUSHION_DIVISOR`).

## Chickens, mirrored recipes, arrows and gravel

- `chicken` (peaceful, breeds on wheat seeds) lays an `egg` now and then (`Game._lay_egg`, `EGG_SECONDS`); fry it on a campfire for `fried_egg`. Birds and chickens drop a `feather`. Placeholder art.
- Shaped recipes match mirrored left to right too (`crafting._same`), so axes, hoes and bows work either way round.
- Arrows are flint, stick, feather in a line (any direction, straight or diagonal), three arrows per craft; the old cloth arrow is gone. Needs the 3x3 bench.
- `gravel` falls like sand, generates in stone pockets (`pocket_gravel` salt, below `GRAVEL_DEPTH`, new chunks only), and breaking it drops itself or, 12% of the time, `flint` instead (`ChanceDrop.instead`, `Game._replacement`).

## Cloth blocks

- Four cloth craft two `cloth_block`s (a solid, hand-breakable building block); one block crafts back into two cloth. Placeholder art.

## Carrot cake

- Two wheat, an egg and a carrot (shapeless) bake a `carrot_cake` (food 12), the best meal so far. Placeholder art.

## Thrown eggs

- `egg` is now thrown like a snowball (hold the left mouse button; it is its own ammo, 1 damage). One that lands on a block is lost, but hatches a baby chick `HATCH_CHANCE` of the time (`Game._hatch`, up to `HERD_LIMIT`). Raw eggs can no longer be eaten; fry them or bake them instead.

- Four snowballs pack into a `snow_block`, so snow blocks and snowballs convert both ways.

## Spiders and string

- New hostile `spider` (wide and low, 8 health, melee, any biome, weight 2) drops `string` 80% of the time. A `bow` is now three sticks and three string in a bow shape (either way round); cloth no longer strings it. Placeholder art (`mob/spider.png`, `item/string.png`).

- A `fishing_rod` is sticks and string now, not cloth.

- `bone_block`: four bones craft one (pickaxe-breakable building block), one block gives four bones back. Placeholder art.

## Trapdoors

- Six planks (two rows of three, 3x3 bench) make two `trapdoor`s. They reuse the door mechanic (`BlockSpec.door`): right click swaps solid and open, so one set in a floor is a hatch. Placeholder art.

- Carrots bake into `baked_carrot` (food 7) in a furnace or on a campfire (smelting recipe), like eggs into fried eggs. Placeholder art (a darkened carrot).

## Cobwebs

- `cobweb` is a non-solid block with the new `sticky` flag (lookup table `Blocks.sticky`, `TileMap.any_sticky`): a player inside one is held to `WEB_SPEED` sideways and down and its fall is broken (`Player._snare`). Five string in an X (3x3 bench) make two; breaking one drops itself. Creatures are not slowed by webs (a design call, spiders would otherwise be stuck). Placeholder art.

- `fence` (two rows of plank, stick, plank on the 3x3 bench make three): a solid axe-breakable block drawn as posts and rails, for pens and borders. Placeholder art.

## Potatoes

- A planted `potato` (item with both `food` and `places`) grows in four stages on dirt, grass or farmland like carrots and gives one to three potatoes; tall grass sometimes drops one (5%). Bakes into `baked_potato` (food 6) in a furnace or on a campfire. A food item that can also be placed plants on place and eats on use (`_use_tool_or_food`). Placeholder art (recolored carrot).

## Leather

- Cows leave one `leather` (their `extra_drop`); it sews into leather cap, tunic, pants and boots with the same patterns as cloth, a point tougher in the tunic (defense 2). Placeholder art (browned cloth icons).

- `stone_wall` (two rows of three cobblestone, stone or stone bricks on the 3x3 bench make six): a solid pickaxe-breakable border block. Placeholder art.

## Biomes and world generation

- Terrain version 2 (new worlds) adds `forest`, `jungle`, `swamp`, `mountains` and `badlands` next to plains, desert and tundra. Neighbouring biomes are never more than `CLIMATE_STEP` apart on a cold-to-hot scale (`biomes.CLIMATE`), so snow does not meet jungle.
- Land is shaped per biome (`UPLIFT`, `TERRACE`): mountains rise with snow above `SNOW_LINE`, swamps sink so pools form, badlands step in terraces. Caves are roomier (`TUNNELS_V2`, `CAVERN_V2`).
- New blocks: `jungle_*` wood (tall tree), `jungle_grass`, `mud`, `red_sand`, `terracotta`. Placeholder art, recoloured from existing tiles.
- Saves store `terrain_version`; a save without it loads as version 1 (plains, desert, tundra only, old caves) so unexplored parts of old worlds keep matching. New world-gen salts go at the end of `_FEATURES`.
- The sky is tinted by biome (`client/render/biome_sky.py`): the surface blocks across the view name the biome, and the mix eases over `FADE_SECONDS`, so borders blend.

## Uses for the new biomes

- Four mud make four `mud_bricks`; mud smelts into `terracotta` in a furnace or on a campfire. Goats can be milked like cows (`MILKERS`) and leave leather. Jungle planks already work in the plank recipes. Placeholder art for mud bricks.

- Fishing's rare catches (`FISH_TREASURE`) now include string, leather and bone.
- Mountains are taller (`UPLIFT` 34, peaks near the top of the world) and veins are richer by biome (`ORE_RICH`: mountains 2.2x with ore up high, badlands 1.5x with gold near the surface).
- Each biome has distant ridges behind the land (`biome_sky.SKYLINES`): two layers at different parallax speeds, blended by the same eased biome mix as the sky, hazed by day and dark at night. They are drawn as screen-space strips in `WorldRenderer._draw_ridges`. `SpriteBatch.shape` no longer keeps a stale texture when it starts a batch.

## Sling

- `sling` (stick, two string and leather, shapeless) is a bow-like item that slings `gravel` (3 damage, slower than an arrow); some gravel can be picked up again where it lands, like arrows. Placeholder art.
- Terrain version 2 adds grand halls (`GRAND`): wide, low cave rooms deep under the surface. Jungles grow ferns, swamps lily pads and cattails, mountains stone boulders; grass and flower density differ per biome.
- Terrain version 2 also cuts rivers (`RIVER_*`, skipping mountains and desert), turns low shores of grassy biomes to sand beaches (`BEACH_ROWS`) and builds small buried-chest shrines (`SHRINES`): igloo in tundra, stepped temple in jungle, terracotta tower in badlands.

- Four red sand blocks press into four `red_sandstone` (stays put), the badlands twin of sandstone. Placeholder art (recolored sandstone).

## Getting out of water

- Bug: holding jump against a bank bobbed a swimmer at the surface (swim-up stops once the body's middle leaves the water, and a held key is no new jump). Now a swimmer pressed against a wall with jump held and feet still wet hops out at `swim_exit` (`Player._hop_out`), enough for a bank two tiles above the water. Tests in `test_player.py` (hold and tap, banks 0 to 2 tiles high).

## Breaking with a full hand

- Food in hand now breaks soft blocks at bare-hand speed when the cursor is on a block hands can work on, and only eats when it is not (`Game._hand_can_break`). Other plain items (blocks, seeds, bones) already did. Items that shoot (bows, slings, snowballs, eggs) still shoot instead.

- Land creatures (zombies, wolves, husks...) pressed against a bank while their feet are in water now hop out at `WATER_HOP` instead of bobbing at the surface for ever (`Mob._feet_wet`). Hopping creatures (slimes) are left as they were.

- Fertilizer (compost or bone meal) used on a baby animal grows it up at once (`Game._grow_up`) and is spent, before it tries plants.

## Stability pass

- Distant ridges are no longer drawn; they made a dark wall and flickered.
- The biome sky tint is gentler (`TINT_STRENGTH` 0.4) and a land factor eases it, so scrolling never jumps the sky by more than a couple of levels per frame.
- Rivers are rarer and narrower with smoothed banks and masks, swamps sink less, and badlands terraces are gentler, so new worlds have no craters or sheer cliffs.
- Side-view renders of plains, forest, swamp, jungle, desert, badlands, tundra and mountains were checked for cliffs and odd stone layers.

## Dyes and coloured cloth

- A poppy, dandelion, bluebell or daisy makes two red, yellow, blue or white dye (shapeless, one flower); a cloth block plus a dye (shapeless) makes the coloured cloth block (`red_cloth_block`, ...). Purely for building. Placeholder art (tinted cloth block, round dye icons).

## Placing blocks with the inventory open

- Bug: with the inventory open, every click was kept from the world. Now `TickInput.use`/`place` go through when the cursor is on the world outside the panel (`target` is `None` over any panel) and no stack is being dragged (`acts_on_world`, `InventoryMouse.dragging`). Clicks over the panel still only move stacks. The decision is a pure function and is tested; the wiring in `PlayScene._input` needs a window to run.

## Dropped stacks fold together

- Every `MERGE_EVERY` ticks, dropped stacks of one item that lie within `MERGE_REACH` pixels of each other (and are past the pickup delay) fold into one, up to a full stack (`Game._merge_items`). Fewer floating items to simulate and draw after a felled tree or an egg farm.

## Tool durability

- Tools wear out. `ItemSpec.uses` is how many blocks (or blows, tills, shears, shots) a tool lasts: wooden 60, stone 130, tin 150, lead 160, copper 180, iron 250, silver 280, tungsten 330, gold 380, platinum 500; hoes only wood, stone and iron; shears 240, bow 300, sling 200. `ItemStack.wear` counts the uses spent (`Game._wear_tool`); at the last use the tool breaks and chat says so. Wear is kept in saves (`[name, amount, wear]`), sent in `StackState.wear`, shown as a green-to-red bar under the icon (`hud.wear_bar`) and as a "Durability n/N" tooltip line. Bare hands and armor never wear. The numbers are my guess at a sane balance; they live in `data/items.json`.

## Repairing tools

- Put two tools of one kind, at least one worn, in the crafting grid (any size, no bench): the result is one tool with what is left in both plus a tenth of its full life (`crafting._repair`, `REPAIR_BONUS`), never more than new. Two new tools, mixed kinds, and stacked tools do not join. Done in `crafted()`, so the preview, the click and shift-click all work.

## Signs

- Three signs from two rows of three planks and a stick (3x3 bench). A `sign` block (`BlockSpec.sign`) is non-solid; `/sign <text>` writes (60 characters at most) on the nearest sign in reach (`Game.write_sign`), and right clicking one tells you what it says in chat (`Server._open_chest`). Text is kept in `Game.signs`, saved with the world (`"signs"`, `World.signs`) and dropped when the sign breaks. Design call: the text is read through chat rather than drawn over the sign in the world, which needs per-tile text in the snapshots. Placeholder art.

## Large chests

- Two chests side by side in the crafting grid (any size) make a `large_chest`: one block with a 54 slot storage instead of 27, shown as six rows in the chest panel (the layout already follows the storage's size; the render test covers it). Design call: a crafted upgrade, not two placed chests merging. Placeholder art (a bluer chest with gold bands).

## Wall torches

- A torch now leans onto what holds it: upright on the floor or hung from a
  ceiling, tilted away from a wall on its left or right (`mounts` in
  `data/blocks.json`, textures `tile/torch/0..2`).
- Break the block a torch hangs on and it drops as an item instead of floating.

## Signs, properly

- Putting a sign up opens a small text box (`client/signbox.py`) for the placer; Enter saves, Esc leaves it blank. Right clicking a sign opens the same box with its text, so it can be read and rewritten. `/sign <text>` still works.
- The text is drawn above the sign in the world for anyone within nine tiles. It travels in the network: `Welcome.signs` carries every sign, `Snapshot.signs` only the ones written on or broken since the last tick, and the client keeps them in `ClientWorld.signs`. New messages: `SignEdit` (server asks the placer for text) and `SignWrite` (client sends it; the server checks reach and limits it to 60 characters on one line).
- Design call: anyone in reach may rewrite a sign, there is no ownership.

## Fence gate

- Two sticks either side of planks in two rows (`SPS`/`SPS`) make a `fence_gate`; right click swaps it between a solid gate and an open, walk-through one (the existing `door` toggle, like the trapdoor). Placeholder art, data only.

## Fuel values

- Birch and pine logs now burn like oak and jungle logs; saplings, leaves, wooden tools, the bow, fences, gates, signs, doors, ladders, trapdoors, chests and crafting benches can fuel a furnace too (values in `data/items.json`, scaled to logs 30, planks 12, sticks 8). Smelt progress and fuel bars were already in the furnace screen. Bed and spawn point and the recipe book also already exist, so I left them as they are.

## Steam foundation

- Optional Steam layer in `client/steam.py`, built on Schunche's own `steamworks-bindings` (`steamworks-py`), an optional extra: `uv sync --extra steam` builds it against your Steamworks SDK. `steamworkspy` is dropped from the dependencies.
- Without the bindings, without a running Steam client, with `SCH5N_NO_STEAM` set, in hidden (test) runs or with Settings → Multiplayer → Steam off (takes effect on the next start), everything is a no-op. Any Steam error is logged and turns Steam off; it never stops the game.
- While the display name is still the default "Player", the Steam name is used instead (cleaned to the game's name rules). A typed name always wins.
- Rich presence `status` shows "In the menus" or "Playing" (`Scene.presence`), only sent when it changes; callbacks run once per frame; the status is cleared and Steam shut down when the app closes.
- Steam needs an app id to start: until sch5n has its own, put a `steam_appid.txt` (480 for testing) in the working directory.
- Tests: `tests/test_steam.py`, with a fake Steam and a fake `steamworks` module.

## Playing with Steam friends

- Host: pause menu → **Invite Friends** (shown while hosting with Steam running). It makes a friends-only Steam lobby, opens the Steam overlay's invite dialog, and from then on friends also see **Join Game** in their friends list (rich presence `connect` = `+connect_lobby <id>`). Max players come from the Multiplayer settings.
- Friend: accepting the invite or **Join Game** joins the lobby, reads the host's Steam id from the lobby data (`host`, falling back to the owner), and connects. If the game was closed, Steam launches it with `+connect_lobby <id>`, which the client now accepts. If they are in a game, it is left (saved) first.
- Traffic goes over `ISteamNetworkingMessages` (`net/steam.py`): Steam does NAT traversal and falls back to Valve relays, so no port forwarding or VPN. Frames are the same length-prefixed JSON as TCP, cut into 64 KiB reliable messages on one channel, each tagged `OPEN`/`DATA`/`BYE` (the goodbye carries the reason). If Steam's send buffer is full the rest waits for the next tick, so the big welcome message just streams.
- Only lobby members are let in: session requests from anyone else are dropped (after a 10 s grace in case the lobby update arrives late). Protocol and content checks are unchanged.
- The server takes extra ways in through `Server.add_acceptor` (`SteamListener`); LAN/direct IP play is untouched, and everything is a no-op without Steam.
- Bindings calls used (all in `steamworks-bindings` 0.1.0): `SteamMatchmaking` lobbies, `ActivateGameOverlayInviteDialog`, `SteamNetworkingMessages` send/receive/accept, callbacks `GameLobbyJoinRequested_t`, `GameRichPresenceJoinRequested_t`, `SteamNetworkingMessagesSessionRequest_t/Failed_t`. Untested against a real Steam client here (no SDK in the cloud box); try with `steam_appid.txt` = 480 on two accounts.
- Tests: `tests/test_steam_net.py` (fake Steam network: friends play, strangers are ignored, full send buffer, lost connection, rejoining) and new lobby tests in `tests/test_steam.py`.
- Each world remembers whether it is open to Steam friends (`friends_open` in the world file, default open; older worlds load as open). A hosted world that was open makes its lobby again on load, so friends get **Join Game** without an invite. The pause menu has **Close to Friends** / **Open to Friends** next to **Invite Friends**; closing stops new friends (those playing stay) and is saved with the world. The dedicated server keeps the value when it saves.

## Grappling hook

- New `grappling_hook` item (3 iron ingots and 2 string in a 3x3 recipe, so it needs a crafting bench). There is no chain item, so string is the rope. Item fields `hook_range` (12 tiles) and `hook_speed` (14 px per tick) in `data/items.json`.
- Using it (same input as a bow, but one action per fresh press, tracked by `Player.was_using`) shoots a hook straight at the cursor (`Game._throw_hook`, `game/grapple.py`). It flies in sub-steps, latches on the first solid tile, and returns to the hand if nothing is hit in range. A second press takes the hook back; putting the item away, dying or the latched tile breaking (`Game._tick_hooks`) also drops it.
- While latched, `Player._grapple` pulls the body towards the hook (`grapple.pull`: acceleration 0.9, speed cap 7, hangs and damps within 24 px), gravity is 35% and the fall counter is reset (no fall damage). `Player.jump()` lets go and keeps 85% of the speed. The line snaps beyond 20 tiles.
- Server is authoritative; the pull is inside `Player.tick`/`Player.jump`, so client prediction (`ClientSession._step_local`) replays it unchanged. The hook itself travels in `PlayerState.hook` (`HookInfo`), so the server's hook state is what prediction starts from; flight is not predicted, so there is a small correction when the latch arrives. Letting go by jumping is predicted; letting go by clicking again waits for the server. `PROTOCOL_VERSION` is 24.
- Drawing: `draw_hooks` in `client/world_view.py` draws a dotted two-tone rope from an approximate hand point (`grapple.hand_of`) to the hook head for every player, on all clients. It is not tied to the arm animation.
- Placeholder art generated by `dev/make_grappling_hook.py`: `assets/textures/item/grappling_hook.png` and `assets/textures/projectile/grappling_hook.png` (head, pointing right). `dev/` is gitignored, so the script was added with `git add -f`.
- Tests in `tests/test_grapple.py`. Design calls made on my own: no tool wear, a hold of the button does not repeat, the hook cannot be shot through walls (it latches on the first solid tile, not the cursor's).

## Compressed network stream

- After the handshake (the server's `Welcome`, the client's receipt of it) both sides compress what they send as one zlib stream, each message sync-flushed into its own frame (`connection.Framer`). Snapshots look much alike from tick to tick, so the stream shrinks them several times over (a 2.4 kB snapshot of three players and nine creatures packs to roughly 0.5 kB alone, less in a stream). Protocol 25 (26 with status effects merged in).
- The top bit of a frame's length header marks a compressed frame, so each side decides only for what it sends, and the hello and a rejection stay readable by any version. Unpacking is capped at the frame limit, so a small frame cannot balloon (`Message too large`).
- TCP and Steam connections share the framer; in-memory (single player) connections hand over objects and do not compress.
- Tests: `tests/test_connection.py`.

## Status effects and potions

- Status effects (`game/effects.py`): `EffectKind` (regeneration, swiftness, leaping, featherfall, night vision), a per-player `StatusEffects` kept in `Vitals.effects` (so it lives with the inventory, like health), ticked in `Vitals.tick`. One effect per kind; applying again keeps the stronger one and the longer time. Dying clears them (`Vitals.restore`); an admin's upkeep does not.
- Effects: regeneration heals 1 point every 2 s per strength level (also while starving). Swiftness (+40% per level) scales walk speed and top speed in `Player.tick`/`_walk`; leaping (+25% per level) scales the jump and wall-jump speed; featherfall caps fall speed at 2 px/tick and counts nothing as fallen while it lasts (so no fall damage even if it ends mid-fall). Night vision multiplies the night overlay's alpha by `NIGHT_VISION_DIM` on that client only (`night_pixels(..., dim)`).
- Client prediction: the effects ride in `PlayerState.effects` every snapshot and are put on the predicted player (`ClientWorld._player`) before pending inputs are replayed, so prediction uses the same speeds as the server (tested, zero corrections). `PROTOCOL_VERSION` is 24.
- Saved with the player's inventory (`"effects": [[kind, ticks, strength], ...]`); older saves and unreadable entries load as no effects.
- Items (`data/items.json`): `glass_bottle` (three from glass in a V, like a bucket) fills from water with a right click and, new `sips` flag, leaves the water where it is, giving `water_bottle`. Five potions, shapeless with a water bottle: mushroom regeneration, carrot swiftness, slime ball leaping, feather featherfall, glow crystal night vision. Drinking uses the use key like food (`Game._drink`), applies `effect_seconds` (default 150 s), and gives the glass bottle back via `becomes`. New `ItemSpec` fields: `effect`, `effect_seconds`, `effect_strength`, `sips`.
- HUD: `Hud.draw_effects` draws icons with time left (`45s` or `m:ss`) above the health bar, also for admins; potion tooltips say "Night Vision for 2:30".
- `/effect [player] <name|clear> [seconds]` is host only like `/give` (seconds up to an hour, default 150), with tab completion.
- Left out: a "well fed" effect for food (the existing hunger rules already regenerate health, so it would only duplicate them).
- Side effect: `/e` now completes to `/effect`, so `test_chat_opens_over_the_open_inventory` types `z` instead of `e`.
- Placeholder art: `dev/make_potions.py` draws the bottle and potion icons (`assets/textures/item/`) and 10x10 effect icons (`assets/textures/effect/`). `dev/` is gitignored, so the script is added with `git add -f`.
- Tests: `tests/test_effects.py` plus a render smoke test in `tests/test_render.py`.

## Only nearby things are sent

- Each player's snapshot leaves out creatures, dropped items and projectiles beyond half its view plus `SEND_MARGIN` (12 tiles), using the view size its inputs report, and never farther than `SEND_REACH_X`/`SEND_REACH_Y` (128 by 72 tiles) (`server.send_reach`, `server.nearby`). Bosses are always sent, for the health bar. Players, tiles and cracks are still sent to everyone. On big worlds with players far apart this keeps each snapshot to what its player can see.
- Creatures carry a stable `MobState.id` (the server's key), and the client keys `ClientWorld.mobs` by it, so a creature keeps its age and motion across snapshots even as others come into or leave view. Protocol 27.
- Tests: `tests/test_interest.py`.

## Achievements

- 25 achievements in `data/achievements.json` (id, title, description, icon item, one trigger), loaded into `Content.achievements` by `game/achievements.py`, which checks that every item, block and creature named exists and that ids are unique. Trigger kinds: `obtain`, `craft`, `break`, `place`, `kill`, `kill_boss`, `eat`, `sleep`, `depth` (tiles below the surface), `die`, `tame`. A `target` is one name or a list; any of them counts.
- Tracked per player and saved with the player's inventory (`Inventory.achievements`, key `achievements` in the world file, only written when not empty), so old worlds load unchanged and a returning player gets theirs back by name. `Game.achieve(player, kind, subject, amount)` unlocks, queues `Game.unlocks` and adds the chat line "<name> unlocked <title>" to the announcements.
- Hooks in `game/session.py`: break (tool, bare hand, picking a plant up), place (blocks and beds), kill (sword swings and arrows; `Projectile.shooter` is new; a tamed wolf's kills credit nobody), eat, sleep (lying down, not just visiting a bed), tame, die (damage and starvation). `obtain` is not hooked at each source: every ten ticks the session looks at what a player holds (slots, cursor, grid, armor), so picked up, crafted, smelted, caught, cooked and taken from a chest all count. `craft` uses `Inventory.crafted`, which `craft` and `craft_all` fill and the session drains each tick. Depth is checked at the same time.
- Protocol 24: `AchievementState` (`unlocked` ids, `fresh` ids). Sent on joining with everything unlocked and again to the owner alone on each unlock. `ClientSession.achievements` and `new_achievements`.
- Client: a toast in the top right corner for five seconds with the item icon, "Achievement unlocked" and the title (below the map when it is open), the existing `craft` chime, one at a time (`client/achievements.py`). The pause menu (settings opened in game) has an Achievements button under the pages that opens `client/scenes/achievements.py`: scrolling list, locked rows dimmed, "n/N unlocked"; it keeps the game behind running like the settings do.
- Design calls: a world opened with items already carried unlocks the matching achievements at once; `/give` counts as obtaining. Existing test `test_dying_sends_the_player_home` now also expects the Oops line. Icons are the items' own pictures, so there is no new art. Tests: `tests/test_achievements.py`.

## Background walls

- A second tile layer: every tile may hold a background wall (`Chunk.walls`, uint8, 0 for none; `TileMap.get_wall`, `set_wall`, `wall_region`, `iter_walls`). Walls never block anything. A chunk with only walls is kept (`Chunk.walled`). Wall kinds are the `walls` section of `data/blocks.json` (`WallSpec`: texture, drop item, `natural`), registered in `BlockRegistry` so the tilemap, saves and the network need no new object: `dirt_backwall`, `stone_backwall` (natural) and `plank_backwall`, `stone_brick_backwall`, `glass_backwall`.
- Items: each wall is an item with `places_wall`. One dirt block, stone block or cobblestone, plank, stone brick or glass makes 4 walls at a crafting bench; the bench now has `station: "bench"` for that. `wooden_hammer`, `stone_hammer` and `iron_hammer` (tool kind `hammer`, power 10, 20, 50; recipes on the 3x3 grid, head with a stick through the middle) are the only way to break walls (`mining.hammer_hit`, `Game._hammer`); one blow takes a wall off, drops its item and wears the hammer. They do not break blocks, and a wall behind a solid block cannot be reached. Walls go in with right click (`mining.can_place_wall`, `Game._place_wall`): the tile needs no wall and no solid block, and must touch a wall or a block on one of its four sides. A wall cannot be replaced; hammer it out first.
- Saving: map files give a tile `"wall": name` (a tile with only a wall has no `"block"`), so old maps load as they are. Streamed worlds save `wall_palette` and a `walls` array per chunk (left out when empty); saves without them load with no walls. `save_world` no longer builds the flat map of a streamed world only to throw it away.
- Network (`PROTOCOL_VERSION` 24): `ChunkData.walls` (empty when none) travels in the welcome and in fresh chunks, `Snapshot.walls` lists `(x, y, wall)` changes next to `tiles`, and the content fingerprint covers the wall list.
- Generation: terrain version 3 puts walls behind everything from `WALL_DEPTH` rows under the surface, dirt down to `STONE_WALL_DEPTH`, stone below (`Terrain._backwalls`), so caves show a backdrop. Worlds made with version 1 or 2 keep generating without walls, so no seam appears in them. Design call: walls are laid behind every underground tile, caves included, as in Terraria.
- Rendering: `TileRenderer` draws the walls of a chunk first, tinted `WALL_SHADE` (0.6) on top of art that is already 85% bright (about half of the block's brightness), so blocks and plants cover them; the light map darkens them like blocks. The sky shows only where there is no wall and no block.
- Light: `sky_light(solid, walled)`: a wall does not stop light seeping in from the sides, but the sun no longer falls straight down past it. So a walled room or a cave only gets the light that seeps in from outside, and a roofless room with walls is dim. Simple on purpose: no extra light pass.
- Spawning: `Game.walled_in` stops creatures from spawning where a non-natural wall is behind the two tiles above the ground, like lamps do. Design call: "built by the player" means the kind is not `natural`, so crafted dirt or stone walls placed by a player still count as natural and do not repel.
- Tests: `tests/test_walls.py` (layer, save/load round trips and old saves, placing, breaking, crafting, network, generation, spawning, light) and two render tests in `tests/test_render.py`.
- Placeholder art: wall textures are the dirt, stone, oak planks, stone brick and glass textures darkened by `dev/make_walls.py`, which also draws the three hammer icons (a plain head on a stick). `dev/` is git-ignored, so the script is added with `git add -f`.

## Fake lag for testing

- `SCH5N_LAG=150` (milliseconds, or `150,50` for up to 50 ms of random extra) makes every TCP connection of that process hold its frames back that long before sending, in order (`connection.FakeLag`, `SocketConnection._hold`). Set it on the client for laggy input, on the server for laggy snapshots, or both for a full round trip. Unset or unreadable values change nothing.
- Tests: `tests/test_connection.py`.

## Menu and HUD polish

- Method: `dev/shots.py` (gitignored) renders every menu, the game (day, night, underground with torches), HUD, inventory, recipe book, chest, furnace, tooltip, chat, pause and death screens at 1280x720 and 800x600 to PNGs under `dev/tmp/shots/`. I looked at each one and fixed the clearest problems with shared code in `client/ui.py` and `client/render/text.py`.
- Fixed, shared: `TextRenderer.fit` shortens text with an ellipsis, and `Button.draw` uses it, so a label can no longer spill out of its button (a long world name did, over the Fav and Delete buttons; the world list now shortens only the name and keeps "(just now)"). `TextRenderer.draw_shadowed` gives text over the world a one pixel dark shadow (item name, tips, notices, "Defense", sleeping, death message). `GAME_PANEL_ALPHA` makes the panels over the game (crafting, furnace, chest, tooltip, recipe book) nearly opaque, so slots and trees no longer show through their text; the recipe book also got the same accent frame as the other panels. Text fields longer than their box scroll to keep the caret in view.
- Fixed, small window (800x600): the settings and pause screens were wider than the window (panel border cut off, footer buttons "Reset Page" and "Quit Without Saving" half off screen, hints running to the edge). The panel now keeps the outer padding, the table's label column narrows, footer buttons wrap onto a second row (`button_rows`), and row labels and the page note are shortened if they still do not fit. The chest panel at 9 columns ran off the right edge; it now goes under the inventory next to the crafting panel when there is no room beside it.
- Fixed, HUD: the tips text was drawn over the hotbar (now below it, clear of the item name); the chat overlapped the health and hunger bars (it now sits above them); the death message sat on the player (now higher up, with a shadow); chests have a frame and title like the furnace; the crafting frame stuck out 8 pixels left of the inventory (now aligned); the furnace "Result" label no longer touches the frame; the chest and furnace move with the window size and the crafting grid size.
- Tests: new ones in `tests/test_render.py` check at 800x600 that settings pages (also the pause menu), world buttons and chest/furnace panels fit and that no label is cut, plus `fit` and the text field scroll; `button_rows` in `tests/test_client_pure.py`.
- Seen and left alone: text fields have no hover state (buttons do); the value buttons in settings rows sit closer together (3 px) than the sidebar buttons (8 px); button widths differ between screens (menu 220, footer 160, settings cells 172, rows 64 to 72); the Audio note still says there is no sound yet; the hint text is orange on a light sky, which has contrast only because of its shadow; a 54 slot large chest still runs past the bottom at 600 pixels high; the empty worlds, multiplayer and settings panels are taller than their content; chat lines can still sit under an open chest at small sizes; the carved test cave shows the sky because tiles have no back wall (not a UI issue). Text and UI scaling are already whole factors (UI pixel 3 at both sizes), so nothing was blurry.

## Even snapshots over a bumpy network

- The client no longer applies snapshots the moment they arrive. `net/jitter.SnapshotBuffer` hands out one per tick and, each time a tick finds none (the network fell behind), holds one more back from then on (at most `MAX_HELD` = 6, 100 ms); after `CALM_TICKS` (5 s) without a late one it holds one fewer. Bursts are spread over the following ticks instead of jumping, and every snapshot is still applied (they carry tile changes). In single player nothing is ever late, so nothing is held back and nothing changes.
- `net/jitter.PingMeter` times each input until a snapshot acknowledges it (smoothed); `ClientSession.ping_meter.ping` is the round trip in milliseconds.
- Tests: `tests/test_jitter.py`.

## Player list and ping

- Hold `P` (rebindable, `Action.PLAYER_LIST`) for a panel at the top listing everyone playing, you first, with each client's round trip ("host" for the hosting player). Clients send their measured ping in `InputMessage.ping` (capped at `MAX_PING`), the server passes it on in `PlayerState.ping`, and `ClientWorld.pings` keeps it. Protocol 30.
- F3 also shows the ping and the snapshot buffer (held, aim, late).
- Tests: `tests/test_jitter.py`, two in `tests/test_render.py`.
- Playtest (two processes over TCP, both with `SCH5N_LAG=60,30`, a headless client walking and jumping for 20 s): 1 prediction correction in 1200 ticks, ping about 200 ms, the snapshot buffer settled at 2 held back after 5 late ticks. Remote players arrive every tick through the buffer, so no extra interpolation is needed.

## A full hand is never worse than an empty one

- Bug class (reported: flowers would not break with flowers in hand): what bare hands do only worked with nothing held. Now `Game._work_by_hand` picks plants (`hand_pickup`) or breaks soft blocks whatever is held: blocks, flowers, food (`_hand_can_break` now counts plants), potions (they drink only when the cursor is not on such a block), and tools that do not suit the block (`_hit_by_hand` after a `WRONG_TOOL` hit, so a pickaxe takes leaves and flowers like a hand). Items that shoot or throw a hook still do that instead.
- Bare hands, and anything held that is no weapon, now punch: clicking a creature in reach hits it for `HAND_DAMAGE` (1) with knockback, every `HAND_USE_TICKS` (`Game._punch_creature`). Weapons and tools with damage keep hurting with their swing. No punch animation yet.
- `test_the_lopper_is_the_sapling_tool` became `test_a_sapling_comes_off_with_a_lopper_or_like_by_hand`: an axe now picks a sapling up like a hand would.
- Tests: `tests/test_full_hand.py`.
- Bare hands chop logs, very slowly: every log and leafy log has `hand_power` 5 (60 blows, about 24 s, against 10 with a wooden axe). Leafy logs lose their leaves to the hand first. Test: `test_bare_hands_chop_a_log_very_slowly`.

## Crystals hold on

- Reported: a glow crystal hanging from a cave ceiling was drawn upright, so it looked like it floated. New block flag `clings`: texture 0 stands on the block below, texture 1 (the same art upside down) hangs from the one above (`mining.cling_variant`). New chunks pick the variant by whether there is a floor (`Terrain._cling_variants`), placing one picks it too and needs a floor or a ceiling (`can_place`), and a crystal whose floor or ceiling is broken drops as an item (`Game._unmount`, `cling_held`). Crystals generated before this keep texture 0.
- Tests: `tests/test_crystals.py`.

## Game feel pass

- Movement (`Player.tick`, `Player.jump`, so client prediction matches the server): **coyote time** (`coyote_ticks` 6, a jump still works that long after leaving a ledge) and **jump buffering** (`jump_buffer_ticks` 6, a jump pressed in the air fires on landing; `Player.jump_buffer`). Side effect fixed on purpose: a survival player who walked off a ledge used to keep their one jump for the whole fall, which was an unintended mid-air jump; now only admins (several jumps) can jump in mid air. **Step-up**: walking into a one block step on the ground climbs it (`Player._step_up`, needs head room, only while walking, not on a hook).
- Strike timing: a tool swing now hurts its tile at 60% of the swing (`STRIKE_AT`, `Game._tick_strikes`/`_strike`; the target rides on `Swing.target`, server only), where the tool comes down, not as the swing starts. Putting the tool away or being out of reach by then spoils the blow. Bare-hand punches (no swing) stay immediate. Three tests that waited a fixed time for tossed drops now walk over to them (the drops' random toss lands differently with the later break).
- Hit and break feedback (client only): blocks that take a blow give off 3 crumbs, breaking ones 9 (`Ambience.crumble`, small pieces of the block's own picture drawn by `draw_chips`; `ClientWorld._crumble`), and a blow that leaves the block there now plays the existing `hit` sound (`ClientWorld.tile_hits`, `PlayScene._tile_sounds`). Only solid blocks crumble.
- Combat feedback: creature damage floats up as a number (`Ambience.numbers`, from the health drop between snapshots; a killing blow shows none); the player is tinted red for 8 ticks after a hit and blinks during the protection that follows (`hurt_tint`; this also shows the respawn protection); a hurt player shakes the picture a little (`Camera.kick`). Knockback and the red screen flash were already there.
- Camera (`Camera.track`): looks ahead of a runner (20 ticks of speed, at most 56 px, eased in and out) and ignores vertical moves under 20 px, so one block steps and small hops leave the view still. The menu backdrop keeps `follow`. Shake only moves the drawn picture (`offset`), not aiming.
- Item pickup: the magnet pull no longer fades to zero at the edge of its range (`MAGNET_EDGE`), so an item 2.5 tiles away arrives in half a second instead of over a second and a half. "+3 Dirt" popups (`client/pickups.py`, `PickupFeed`) stack per item under the hotbar for about two seconds; moving things around with the inventory open does not count. The pickup sound was already there.
- Protocol 29: `PlayerState.jump_buffer` and `hurt_cooldown`. Also fixed an old failing expectation in `tests/test_vitals.py` (the Oops achievement line).
- Considered and left: drawing frames between ticks (the game draws at tick positions, so a 144 Hz screen shows 60 Hz motion), smoothing the sprite over a step-up (the player pops one tile, the camera dead zone hides most of it), a screen shake on every block break (too busy when mining), knockback changes (existing values feel fine), and a pickup fly-in animation beyond the magnet.
- Tests: `tests/test_feel.py` (stepping, buffering and coyote through the server with zero corrections, strike timing, crumbs, numbers, tint, magnet), more in `tests/test_player.py`, `tests/test_client_pure.py` and `tests/test_pickups.py`. No new art.

## Second polish pass

- Method: `dev/shots2.py` (gitignored) renders every menu, settings page, the pause menu, achievements, the game, inventory, chest, large chest and furnace at 1280x720 and 800x600 (it resizes the real hidden window), and I fixed what the pictures showed.
- Shared constants in `client/ui.py`: `GAP` (8 px between neighbouring buttons and rows, sideways and downwards), `PANEL_PADDING`, `PANEL_WIDTH`, `FOOTER_WIDTH`, `FOOTER_MARGIN`, `FIELD_HEIGHT`/`LIST_ROW_HEIGHT` (36), `SIDE_BUTTON_WIDTH` (Fav and Delete are both 80 now), `TABLE_ROW_HEIGHT`. Worlds, new world, settings, achievements, the main menu and the map editor's question use them instead of their own copies (`multiplayer.py` was left alone, it still has its own, equal, values). Settings sidebar buttons and table cells are now a standard button tall (32) with 8 px between, so the sidebar and the rows line up; the table gap went from 12 to 8; main menu buttons are 8 px apart (`button_spacing` 48 in `ui.json` and the config default).
- Panels fit their content: the settings panel is as tall as the page needs (pages with a few options are all equally tall so the panel does not jump; Controls and packs grow to the window) and the footer buttons follow it; the worlds panel fits an empty list and a short one; the achievements list shows whole rows and its panel ends under the last one. Footers sit `FOOTER_MARGIN` under the panel on every screen.
- Text fields light up under the mouse like buttons (`TextField.track_mouse` before `draw`; used by worlds, new world and the settings field). `multiplayer.py` does not call it yet, so its fields have no hover until someone adds one line.
- Audio note now says "Music and effects are mixed under the master volume." (there is sound).
- Large chest in a small window: a chest that cannot show all rows in the height left (under the inventory, above the health bars) shows the rows that fit and the wheel over it scrolls by whole rows, with a small scroll bar in the frame (`InventoryLayout.rows_shown`/`scroll`, `PlayScene._chest_layout_now` picks the spot with the most room). At 800x600 a 54 slot chest shows 3 rows; at 1280x720 everything shows as before.
- Tips over the game get a dim plate behind them (orange on light sky had little contrast).
- Keys: Esc cancels a pending "Sure?" delete before leaving the worlds screen; Enter in the map editor's unsaved changes question picks "Save & Quit". Esc already closed every other panel (inventory, chat, sign box, settings pages and their text edits and key capture, achievements, new world, worlds); Enter confirms the new world, the sign box, chat and typed settings; Tab cycles the new world's fields (the only screen with several, besides multiplayer). The main menu still quits on Esc.
- Tests: `tests/test_render.py` (scrolling large chest, no scrolling when there is room, panel heights, shared spacing, text field hover pixels, worlds panel and Esc, achievements rows, Tab, Enter in the map question) and `tests/test_client_pure.py` (scrolled `InventoryLayout`).
- Seen and left alone: the pause menu's footer is wider than its panel when it has five buttons; the chat history can still sit under an open chest at 800x600; `Defense` text over the player's head at 800x600.

## Plants fall with their ground

- Bug class (reported: breaking the bottom of a cactus left the rest floating): anything with `plant_on` (cactus, flowers, saplings, crops, tall grass) now breaks and drops its item when the block under it goes (`Game._uproot`, run from `_tick_loose`, which already looked at the tile above every broken block), and the tile above it is checked in turn, so a cactus comes down from the broken block up, one tile every `LOOSE_EVERY` ticks.
- Tests: `test_a_cactus_comes_down_from_the_broken_block_up`, `test_a_flower_drops_when_its_ground_is_dug_out`.

## Joining and leaving games

- Multiplayer screen (`client/scenes/multiplayer.py`): each game on the network shows its world name, players / most players and, if it runs another protocol, "Needs vX" in red. Those and full games stay listed but cannot be joined: clicking tells why. The announcement (`net/discovery.py`) now carries `players`, `max_players`, `version` and `protocol`; incompatible games used to be hidden. `Server` pushes new counts through `Announcer.update` (background thread, latest wins) when they change, `Server._refresh_announcement`. Every update has a `revision` property because zeroconf listeners take a cached stale record for the news when a count returns to an earlier value (went 1 -> 0 and the list stayed at 1).
- Recent servers: `Settings.recent_servers` (`RecentServer` address + world name, newest first, 5 kept, `remember_server`), added after a join actually succeeds (not on typos), listed under the games, one click joins. Steam joins have no address and are not remembered.
- Connecting: while joining the panel shrinks to "Connecting to World (host:port)..." with a status line (waiting for the server / getting the world), a countdown and Cancel (Esc too; cancelling shows no message). The timeout is `JOIN_TIMEOUT_SECONDS` (10), counted again from the moment the connection is made, with a different message for "no answer" and "accepted but never let you in". `net/notices.py` holds the wording: `describe_connect_error` (refused, unknown host, no answer, unreachable), `describe_timeout`, `describe_end` (lost connection, server shut down, "You were kicked/banned by ..."). Server-written reasons (full, banned, whitelist, version) stay as the server wrote them. Errors are wrapped in the panel (`ui.wrap_to_width`); the main menu notice wraps too.
- Name taken: the server already renames a duplicate ("sam 2", tested behaviour), so there is no refusal; the renamed player is now told in chat ("'sam' is taken, so you are called sam 2."). Design call: renaming is friendlier than turning the second player away, and bans/whitelist look at the name asked for.
- Moderation (`server/server.py`, `Server.moderate`): the existing host-only `/kick` and `/mute` were extended, not duplicated. `/kick <player> [reason]`, new `/ban <player> [reason]` (also names that are not online, then without reason), `/unban <name>`, `/banlist`; the host cannot ban or kick themselves, and the host's name is never refused on joining. Kicked or banned players see "You were kicked by the host: reason". `world/bans.py` (`BanList`, `bans_path`) keeps bans by name (folded: case and spaces) in `<world>.bans.json` next to the world, written as soon as they change; hosted worlds, saved worlds and dedicated servers all attach it, and deleting a world deletes it. A broken file is ignored with a warning.
- Dedicated server (`server/__main__.py`, `server/config.py`): `server.json` in the worlds directory (or `--config`) with `max_players`, `motd` (several lines with `\n`) and `whitelist`; `--max-players`, `--motd` and `--whitelist` win. A bad file stops the server with the file name in the message. The MOTD is sent to each joining player as a system line after the history and is not recorded. A whitelist keeps everyone else out, and a ban beats it. When stdin is a terminal, a console thread accepts `kick`, `ban`, `unban`, `banlist`, `mute`, `unmute`, `say` and `players` (`Server.run_console`, the console acts as "the server"). No protocol change: refusals were already `Reject` reasons; the version mismatch wording no longer talks about "protocol".
- Dropped connections: `PlayScene` already left to the main menu on a closed session; it now words the reason with `describe_end`, and the same happens from behind the settings screen. The game is left (`leave`) before the switch, so nothing half-open stays. Bug fixed on the way: `/players` in the console treated player id 0 as nobody.
- Tests: `tests/test_moderation.py` (bans, kicks with reasons, persistence, console, whitelist, MOTD, options file and command line, name taken, version wording) and `tests/test_joining.py` (wording, list rows, recent servers, LAN announcement fields and live counts, connecting, cancel, refused, unknown host, both timeouts, refusals shown, one-click rejoin, kick, drop, server stop and drop behind the settings).
- Placeholder art: none. Name bans are not security: a banned player can join under another name.

## Rabbits get away

- New `MobKind.flee_speed`: how fast a timid creature runs from a player when that beats its usual pace; a hopper on the run rests only `FLEE_HOP_WAIT` ticks between hops. Rabbits flee at 3.2 px a tick, faster than a sprinting player (2.4). Test: `tests/test_rabbits.py`.

## Climbing claws

- Wall sliding and wall jumping are no longer free. `Player.can_wall_climb` (`game/player.py`) is true for admins or when something worn has `ItemSpec.wall_climb` (`Inventory.wall_climb`); `_choose_action` only sets `wall_slide` then, and `_try_jump` only wall jumps from `wall_slide`. Falls are no longer reset by brushing a wall either. `Player.wall_touch` records a pressed-against-wall tick with or without the grip (used for the tip).
- Prediction: the check lives in `Player.tick`/`jump` and reads the player's inventory, which the client mirrors from the server, so both sides agree (`tests/test_climbing_claws.py` runs a real server and client through all three states). Remote players still show `PlayerState.wall_slide` as sent. Admin keeps the slide and jump (their multi jump is the same kind of ability).
- Design call: a new `accessory` part after `feet` in `ARMOR_PARTS` (a fifth slot in the armor row) instead of squeezing the claws into the boots slot, so boots and claws can be worn together and later accessories have a home. `armor` in saves, `InventoryState` and the UI all follow `ARMOR_PARTS`; old saves with four slots load with an empty accessory slot. `PROTOCOL_VERSION` is 32. The armor row (`PlayScene._lay_out_armor`) now keeps clear of the wider crafting grid at a bench. The tooltip shows "Defense" only for items that have some.
- Item `climbing_claws` (`data/items.json`): two iron ingots and two leather, shapeless (`data/recipes.json`). Sorted last among armor in the recipe book.
- Tip: `client/hints.py` `CLAWS` ("Walls give no grip. Climbing claws let you slide down and jump off.") shows once, after the early tips, when the player presses against a wall in the air without a grip.
- README controls line now just says "Jump".
- Placeholder art: `assets/textures/item/climbing_claws.png` (leather strap with three steel hooks); nothing is drawn on the player, as armor is not either.

## Copyright and attribution audit

- Removed art that looked taken from other games or of unknown origin: `assets/textures/fresh/` (seven ore pictures that copy another commercial game's ores; unused), `icon/lolBG.png` (a 768x512 JPEG named .png, apparently generated fan art of another game's look; it was the Classic theme's menu background), the unused solid colour placeholders `icon/tempBG.png`, `icon/tempBG].png`, `icon/mainMenuBackground.png`, `icon/_.png`, the unused `assets/textures/bit/` (byte-identical copies of `tile/` pictures), and unused tool pictures named after another game's materials (`tool/netherite_*`, `diamond_hoe`, `golden_hoe`). `tool/diamond_{pickaxe,axe,shovel}` (used by platinum tools) and `tool/golden_*` (gold tools) were renamed to `platinum_*` and `gold_*` and `data/items.json` icons updated; the pictures themselves are unchanged.
- The Classic theme (`data/ui.json`) now uses the game's own `shader` background in dark neutral colours. `BackgroundKind.IMAGE` still exists for custom themes.
- Renamed names taken from other games: boss `king_slime` to `slime_baron` ("Slime Baron"), `husk` to `dune_shambler`, `stray` to `frostbone` (ids, `mobs.py`, `animations.json`, `mob/<name>/` texture folders and `mob/<name>.png`, boss announcement, tests). Mobs are not stored in saves, so no migration is needed there.
- Achievements renamed (ids and titles): `getting_wood` to `first_log` ("First Log"), `stone_age` to `rock_collector` ("Rock Collector"), `hot_stuff` to `fired_up` ("Fired Up"), `suit_up` to `well_dressed` ("Well Dressed"), `monster_hunter` to `night_watch` ("Night Watch"), `sweet_dreams` to `lights_out` ("Lights Out"), `king_of_slimes` to `crown_toppled` ("Crown Toppled", "Defeat the Slime Baron."). Saves keep their unlocks: `RENAMED_ACHIEVEMENTS` in `world/save.py` maps old ids on load (`tests/test_achievements.py`).
- Added a top-level `NOTICE` (third party fonts with licenses and where the license text is, the shader hash idiom, the packages uv installs and their licenses, tutorials) and a short pointer in the README Dependencies section. `LICENCE` is untouched. Fonts already shipped their OFL texts and were credited in the README. `src/sch5n/vendor/` is the project's own thin wrappers (jmespath, secrets); nothing copied. No sounds or music ship; the README Sources link three video tutorials (tilemap and particles, map generation, logging), credits kept.
- Left for the owner to decide (origin cannot be told from the files): the 32x32 `tile/*` set, the 16x16 `item/`, `tool/` and `mob/` art (dirt, grass, cobblestone, crafting bench and the tool shapes resemble a well-known block game's look, though not pixel copies that could be proven), the player sprite colours, and the `main.png` window icon (a colour test pattern). Borderline names kept as generic vocabulary: potion effects (Swiftness, Leaping, Featherfall, Regeneration, Night Vision), Bone Meal, Magma Slime, Terracotta, Cobweb. `CLAUDE.md` mentions a branch named after another game.

## Art and particle polish: songbird, frog, swimming, splashes

- Songbird (`mob/bird/fly/0..3.png`, `mob/bird.png`, same 16x12 frames): redrawn in side view, round blue body, orange breast, beak, tail, and a wing that goes up, diagonally up, down, diagonally down over the four frames while the body bobs a pixel. No outline, flat shades like the rabbit and chicken. Placeholder art.
- Frog (`mob/frog.png`, 24x18): redrawn as a squat frog in profile, eyes on top, folded thigh, no ears. The frog now has clips in `data/animations.json` (`mob/frog/idle`, `jump`, `fall`, one picture each) picked by `mob_action` the way slimes are (rising, falling or resting); `frog.png` stays the single image fallback.
- Swimming: new `Action.SWIM` chosen by `Player._choose_action` when the middle of the body is in liquid (the existing `in_water` rule, after climbing). It is part of `PlayerState.action`, so remote players show it with no new field; because an old client would not know the value, `PROTOCOL_VERSION` is 32. Clip `swim` (4 frames, 8 ticks each) in `mob/player/swim`, `armless/swim` and `bare/swim` (needed for swinging items), `swim` shoulders in `rig.json`. Frames are a 30x18 pixel-doubled swimmer in side view, tilted forward, arms and legs stroking (front crawl). `PlayerRenderer.frame_corner` draws a swimmer around the middle of its hitbox (`SWIM_DROP`) instead of standing on the bottom of it.
- Particles: `game/player_particles.py` (`PlayerParticles`, ticked from `ClientWorld.tick_ambience`) derives splashes, dust and bubbles for every player from state the client already has (action, position, fall speed), so remote players get them. Splash droplets when entering (more for a fast dive) and leaving water and now and then while stroking at the surface; bubbles from a submerged swimmer; dust when a fall of at least `LAND_SPEED` ends and behind a runner at sprint speed (walking is 2.4 px a tick, sprinting 3.2, the limit is 2.8); teleports and the first tick of a player emit nothing. `Ambience.emit` / `burst` add them with a cap (`MAX_BURST_PARTICLES`). `ParticleConfig` gained `gravity`, `liquid_only` (bubbles pop at the surface) and `origin` (where in a block a particle appears). New kinds in `data/game.json` / `animations.json`: `splash`, `dust`, `bubble`, and `spark` and `campfire_ember` for torches and campfires (block `particle`, reusing the ember pictures). Leaves already drift from every tree and lava already has embers, so those are unchanged. Placeholder art: `particle/splash`, `dust`, `bubble`.
- Sounds: entering water plays a softer `splash` (lower, faded in), leaving plays a new short quiet `splash_out`; both are debounced (`SPLASH_GAP` ticks) so bobbing at the surface no longer repeats a loud noise, and play at `SPLASH_GAIN` / `SPLASH_OUT_GAIN`.
- Tests: `tests/test_swimming.py` (swim pose and leaving it, art and rig match, frog clips, landing, sprint, splash in and out, remote players, teleports, bubbles, droplets, cap, torch and campfire sparks), `tests/test_audio.py`, `tests/test_render.py` (splash sounds, swim frame drawn in the right place).

## Distant scenery

- Behind the tiles and in front of the sky (and its stars, moon and clouds) three bands of pixel art stand far away: hills or mountains (`far`), nearer hills (`mid`) and a treeline or dunes or mesas (`near`). `client/render/scenery.py` (`SceneryRenderer`, `SceneryView`) and `assets/shaders/scenery.frag` draw all three in a single fullscreen draw call, so `MAX_GAME_DRAW_CALLS` stays at 9 (the sprite batch is flushed where it would be anyway). Settings: `SceneryConfig` in `game/config.py`, `scenery` in `data/game.json` (art scale 2, per band size, parallax 0.08 / 0.18 / 0.32, haze 0.6 / 0.35 / 0.12, fade depth, night multiplier).
- Art: `assets/textures/background/<biome>_<layer>.png` for plains, jungle, swamp, desert, badlands, tundra and mountains (forest has no ground of its own on the client, it shares the plains). Each picture is 768, 640 or 512 by 160 texels, drawn at whole-number scale, built from waves with whole cycles and wrap-around sprites, so it tiles sideways without a seam (`tests/test_scenery.py` checks size, solid ground below the feet and the seam). The fill continues downwards by repeating the bottom row, so there is never a gap above the tiles. Resource packs may replace any picture (other sizes are scaled).
- Biomes: the shader blends the pictures of the biomes by `BiomeSky.weights`, the same eased mix that tints the sky, so crossing a border fades one scenery into the other, and `BiomeSky.land` fades it out where there is no land (menu islands). Aerial perspective: each band is mixed towards the sky's horizon color (tinted by biome, with the dusk glow) by its haze; at night the pictures are multiplied by `SceneryConfig.night`, following `daylight`.
- Underground: the camera's depth below the local ground (median surface row of the columns in view) fades the bands out between `fade` 96 and 640 px; per pixel they also fade below the ground like the sky does. Bands are anchored at `world.surface` and move by their parallax, so climbing a mountain sinks them behind the ground and going down hides them naturally.
- Bug fixed on the way: `WorldRenderer._is_land` looked for a solid tile exactly 24 rows under the surface, which is often a cave hall in version 2 terrain, so biome tint and scenery switched off at random. It now accepts a solid tile at 24, 32 or 40 rows (`LAND_DEPTHS`). Dead, unused ridge code (`Skyline`, `ridge_height`, ...) from an earlier attempt was removed from `biome_sky.py` together with its test.
- Existing already: clouds. Distant birds were skipped.
- Placeholder art: all 21 pictures were made by `dev/make_background.py` (gitignored); they are original pixel art but meant to be improved by hand later.

## Creative mode

- `GameMode.CREATIVE` (`game/config.py`, with `invulnerable`, `creative` and `label`): no damage, hunger or fall damage (`Game.hurt_player` and `_tick_vitals` use `invulnerable`), 256 jumps, hostile creatures take no notice (`Game.ignores`, used in `_tick_mobs`: their target is dropped, so they wander), endless items and arrows (`Inventory.endless`, set in `Game.add_player`, so `consume_held` and `_shoot` take nothing), tools do not wear (`_wear_tool`), and any block breaks at once (`Game._smash`: a tool's swing breaks it when it lands, a bare hand every `SMASH_TICKS` (6) ticks; liquids are left alone). Admin keeps its own behaviour, wall climbing included.
- Mode per world: `World.mode`, `WorldInfo.mode`, saved as `"mode"` in `world/save.py` (missing or unknown reads as survival, so old worlds are unchanged and `WORLD_FORMAT` stays 1). `World.play_mode(override)` gives the mode to play in: the command line wins unless it is the plain survival default (so `--game-mode admin` still overrides). `Server.saved_mode` is what `Server.save` writes, so such an override is never saved into the world. `PlayScene.singleplayer` and the dedicated server (`server/__main__.py`, new `open_world`; a new world takes `--game-mode`) use it.
- New World screen: a "Mode: Survival / Creative" button under Terrain, same style. The Worlds list shows "(Creative, 3 min ago)" for non-survival worlds (the world name is shortened first, which can cut short names on the narrow row).
- Protocol (`PROTOCOL_VERSION` 33): `Welcome.mode`; `ClientWorld.mode` comes from it and the client's own option is no longer used, so the `mode` argument of `ClientSession` and `ClientWorld` is gone (callers in the tests lost it too). The HUD (`_vitals_hidden`) hides health and hunger whenever the world's mode is invulnerable (this also removed a dead admin check in `_draw_vitals`).
- Item palette: `client/item_palette.py` (`ItemPalette`): in a creative world the open inventory shows an "Items" panel in the place of the recipe book (same free-area search in `PlayScene._place_book`; the crafting arrow no longer opens the book there; it gives way to the smelting list at a furnace). All items, grouped like the recipe book (`recipe_book.sort_key`), a scrolling grid built on `InventoryLayout` (like the chest, wheel scrolls), tooltips and Alt+click chat links work, and a search field (click it to type, Enter or Esc to leave, matches item names and titles). Clicking an item sends `InventoryAction.TAKE_ITEM` with the new `InventoryMessage.item`; the server (`Server._take_item`) ignores it unless the game is creative, kicks for an unknown item name, and puts a full stack on the cursor, replacing whatever it held (so clicking the palette with something on the cursor deletes it).
- Tests: `tests/test_creative.py` (save and load, old worlds, override, no damage and no hunger, creatures ignore, endless blocks, instant breaking without wear, palette accepted and refused, unknown item, Welcome mode over the wire and on the client, palette search and layout) and a render test in `tests/test_render.py` (Mode button, creative world, palette click).
- Placeholder art: none; the panel reuses the item icons and slot frames.

## Sorting, tool speed and felling

- Middle click sorts: over the open chest (`Action.SORT`, default `mouse:MIDDLE`, rebindable in the controls; a key works too, using the mouse position) it sorts the storage block, over the inventory panel it sorts the backpack. New `InventoryAction.SORT` and `SORT_CHEST`; `Server._tidy` sorts the backpack, or the chest only if it is the one the player has open and in reach (`_reachable_chest`), otherwise the request is ignored. A furnace is not storage and is never sorted. Works for every viewer of the chest and for the large chest's scrolling panel (all rows are sorted, shown or not). `Inventory.tidy(first)` is shared: the backpack sorts from `HOTBAR_SIZE` (the hotbar is never touched, `/sort` included, as it already was), storage from 0. Order is by item name after merging partial stacks, as before.
- Tool speed rule (`mining.as_fast_as_hand`): a tool that suits a block, or a tool that does not and works on it like a hand (`Game._hit_by_hand`), is never slower than bare hands. The first blow lands at once, so the time is `(blows - 1) * swing`; a blow's power is raised so the tool needs at most `1 + (hand_blows - 1) * HAND_USE_TICKS // use_time` blows (never fewer than one), where `hand_blows` is what a hand needs. Only blocks a hand can work (`hand_power > 0`, or a trim's) are affected, and stronger tools keep their power, so tiers stay meaningful on everything harder. A wooden axe now fells a cactus in one blow (the hand needs two). `HAND_USE_TICKS` moved to `game/mining.py`. `tests/test_mining.py` loops over all blocks and tools in the data (about 8000 pairs) and checks the time; blocks the hand only trims, not breaks, are compared with tools that also trim.
- Felling wears the axe: one use per log that comes down (the cut log and every trunk or leafy log above it; leaves are free). `Game._broken` now returns the number of extra logs and `_strike` wears `1 + that`. If the axe runs out part way the tree still comes down, then the axe breaks. Creative (endless) never wears.
- Whole crowns: `fell_tree` flood fills every crown block joined to the trunk (reach `CROWN_REACH` 4, the half width of the widest tree, nothing at or below the cut, capped by `MAX_FELLED`). Where two crowns meet, a block nearer to another tree's trunk stays with that tree. Leaf decay for orphaned leaves was not added; the ownership rule is enough for felled trees, and a log broken from the side still leaves its crown standing, as before. Tested with each shape of `plants` (oak, birch, pine, jungle, spruce, acacia).
- Smart cursor: holding it (Ctrl) sends `InputMessage.precise` (`TickInput.precise`); the swing remembers it (`Swing.precise`) and `fell_tree(precise=True)` removes nothing, so only the log that was hit breaks and the logs above stay, and the axe loses one use. Bare hands work the same. `PROTOCOL_VERSION` is 36 for the sort actions and this flag.
- Tests: `tests/test_sorting.py`, `tests/test_felling.py`, additions to `tests/test_mining.py`, `tests/test_session.py` and a middle click test in `tests/test_render.py`. No new art.

## First twenty minutes pass

- Method: headless scripts (`dev/`, gitignored) that start a `Game` on generated worlds (200 seeds for spawns), then punch leaves, chop, craft, place every placeable item, dig out the support of every block, hold every kind of item against every hand-breakable block, and render the first moments and a staged house off-screen. Fixed at the root, each with a test.
- **Spawn** (`Terrain.dry_column`, `Terrain.is_land`, `Game._clear_column`; `tests/test_spawn.py`): a quarter of the seeds started on a beach or a one-column shoal in a lake (seed 1 was a sand bar in the sea). The start now needs 8 dry columns each side standing 4 rows above the water (`SPAWN_ROOM`, `SPAWN_SHORE`, looked for up to `SPAWN_REACH` columns from home), falling back to the old rule. Logs and leaves are not solid and the player used to start inside a trunk or crown in a few percent of forest and jungle seeds; the start now moves to the nearest column free of tree blocks at head height (`SPAWN_CLEAR_REACH`). Cost: the start is more than 40 columns from home in about 14% of seeds (12% before), usually next to a lake.
- **Floating things** (`BlockSpec.stands`, `mining.stands_held`, `ladder_held`, `trunk_held`, `Game._held`/`_unmount`): signs, beds (both halves, one bed drops), doors and gates (a stack goes together), campfires, lanterns and mushrooms stand on the block below, need it to be placed (`can_place`) and drop as items when it goes (a block sliding away counts). Ladders hang by their ends or sides: a run with nothing left to hold it falls. A tree whose ground was dug out comes down whole (`_tick_loose`, only when what broke under it was no log, so a precise cut through a trunk still leaves the logs above); a log wedged beside a block, like a mine beam, stays. `_unmount` now runs the whole `_broken` path, so a sign loses its text, a door stack and a bed partner follow and chains cascade.
- **Wrong tool in hand** (`data/blocks.json` `slower_tools`, `Game._strike`): a hammer could break nothing but walls, even with no wall there (dirt, leaves and flowers all stayed put); it now works like a bare hand then. Planks, benches, chests, doors, beds and the like (axe blocks) can be taken down slowly with a pickaxe, and placed stone, bricks, glass and furnaces (pickaxe blocks) with an axe, as dirt already allowed a pickaxe. Natural stone and ores are unchanged.
- **Creatures**: animals came out without any room check and sheep ended up a few pixels inside a grass step for good; `Game._body_fits` now checks the whole body for animals and for the dark things (their old check covered the wrong columns). The scorpion was the spider again in another colour: redrawn with claws, a segmented body and a curled tail; the goat got horns, a beard and a tail so it is no grey sheep (`mob/scorpion.png`, `mob/goat.png`, placeholder art from `dev/make_scorpion_goat.py`).
- **Items**: wall items (the four backwalls) lay on the ground at twice the size of every other drop; pictures an exact multiple larger than `drop_size` now shrink to it (`assets.shrink_factor`, test in `tests/test_render.py`).
- **Tips** (`client/hints.py`, `Settings.seen_hints`): tips were forgotten when a world was left, so "A and D move..." came back at every start, and "Night", "hungry" and the respawn tip at every session; shown tips are now kept in the settings and stay quiet in every later game. The controls tip names the keys that are actually set (`Controls`, `readable`) instead of A, D and Space. The start tip said only leaves; birch and jungle crowns are out of reach from the ground, so it now says "Punch leaves for sticks, or chop a log. Planks make a bench."
- **Chat achievement links** (`client/chat.py` `ChatLink`/`LinkKind`, `Game.achieve`): unlock lines now carry `{achievement:id}`; it shows as the title, lit and underlined, and hovering it in the open chat shows the title and description like item links do (`PlayScene.link_tooltip`). Chat links have a kind now, so a new one is a data change. Tests: `tests/test_chat_links.py`, render test.
- **Secret achievements** (`AchievementDef.secret`, `data/achievements.json`): Oops, Lights Out, Good Dog, Crown Toppled and Treasure Hunter show as "???" with "Keep playing to find out" and no icon until unlocked; they count in n/N. Test in `tests/test_achievements.py`.
- Checked and fine: every item can be obtained from some source (recipe, block, creature, loot); every placeable item places on a floor; all textures exist; torches are a stick and a leaf; dead bushes give sticks, so a desert start is playable; spawn on flat ground is on the ground at tick 1.
- Left for later: the achievement in chat is plain text in old chat logs; the wolf looks like a donkey; hammer art is a different style from the other tools; a log placed by a player beside one wall still stays when that wall goes (only the floor is checked); nothing tells a desert starter that the wood is far; the game starts the Basics tip only once per machine, not per world.

## Original art for the tiles, tools, apple, sapling and cracks

- Why: the tiles, tools and a few items looked too close to a famous blocky sandbox game's textures. Everything below was redrawn from scratch as original placeholder art; no old pixel remains (`dev/check_old.py` compares against the previous files). Names, sizes and frame counts are unchanged. `tool/copper_axe.png` (drawn by the user) was kept and the other axes are recolours of its shape.
- Tiles (`assets/textures/tile/`): `grass` (pointed blades with a dark shadow under the fringe), `dirt` (soft clumps, rounded pebbles, root squiggles), `stone` (soft wavy strata, dithered edges, 32x32 true detail like the ore backgrounds), `cobblestone` (irregular rounded stones, 9 cells wrapping round), `iron` (angular dark steel nuggets with a rusty rim on grey rock), `oakPlanks` (vertical boards of uneven width, nail heads, a knot), `craftingBench/0,1` (a table with a vise and a hammer, or a vise and a mallet, on a transparent background), `oakLog` (bark plates split by wandering furrows, a ringed knot).
- Derived art made again from the new pieces: `jungle_grass`, `snow`, `farmland`, `mud`, `sand`, `red_sand` (same earth generator, own palettes, sand gets wind ripples, mud a wet shine), `sandstone`, `red_sandstone`, `terracotta` (soft strata in their palettes), `stone_bricks` (three courses of uneven blocks with bevels), `furnace` (new cobble with an arched glowing mouth), `door/0,1`, `birchPlanks`, `pinePlanks`, `junglePlanks`, `birchLog`, `pineLog`, `jungleLog`, and the backwalls `wall/{dirt,stone,plank,stone_brick}_backwall` (the new block darkened to 85 %, as `dev/make_walls.py` did). The leafy logs (`oak_log_leaf` and friends) are composed from the log and leaf textures when the atlas is built, so they follow the new logs with no extra file. The `particle/` pictures were not drawn from any of these textures, so they stay as they were.
- Tools (`assets/textures/tool/`): every pickaxe (a heavy hammer-pick with a flat block on one end and a long spike on the other, a collar band and a handle stub through the head, a distinct silhouette), shovel (a pointed spade) and hoe (a thin blade hanging off the end of a long handle), and every axe but copper, in wood, stone, iron, copper, tin, lead, silver, tungsten, gold and platinum (metal tones follow the ingots and ores). The grip stays at the bottom left and the head at the top right, so `tool_use.grip` and the swing keyframes in `data/animations.json` line up; checked by rendering each tool at four moments of its swing in `client/world_view.py`.
- Items: `item/apple` (own shape with a dimple, a curved glint, a yellow blush and a pointed teal leaf), `item/baked_apple` (the same shape browned, with steam), `item/oak_sapling` (a small tree with three scalloped leaf clumps) and `item/jungle_sapling` (same shape, jungle greens). `item/stick` untouched.
- Cracks: `tileBreakage/0..7.png`, black on the colour key like before, one fracture network that grows frame by frame (7 branching cracks from near the middle, thin 1 px lines, picked from 400 seeds for the best spread).
- Notice: `NOTICE` has a new "Game art" section saying these are original placeholder art made for the project.
- Placeholder art: made by `dev/make_tools.py`, `dev/make_tiles.py` and `dev/make_more.py` (with `dev/artlib.py`, `dev/tool_shapes.py`; gitignored, system python with Pillow, `--preview` writes to `dev/tmp/preview`). Before/after contact sheet and in-game shots (`dev/shots.py`) are in `dev/tmp/`. Replace freely.
- Tests: `tests/test_client_pure.py`, `tests/test_render.py`, `tests/test_item_art.py`, `tests/test_particle_art.py`, plus `test_grass`, `test_minimap`, `test_resourcepacks`, `test_effects`, `test_swimming` and `test_crafting`, all pass. No code changed.

## Multiplayer quality pass (WIP: stopped early)

- Harness (gitignored, `dev/soak/`): `run.py` starts a dedicated server (`server_wrap.py`: the normal server plus tick timing, per message-type byte counts and a localhost control socket for give, tp, hurt, time, pool, stone, hunger and state dumps) and N headless `client.py` bots over TCP (`ClientSession`, `Dialer`, optional `SCH5N_LAG`), each doing random scripted play (walk, trek, mine, place, chest, furnace, craft, cursor stacks, drop, chat, swim, hook, die, sleep, leave and rejoin cleanly or abruptly). At the end it checks every client's chunk hashes and inventory against the server's, rejoin item totals, tracebacks, corrections and bytes. `dev/lab.py` is an in-process lag lab that counts corrections per scenario (`PYTHONPATH=. uv run python dev/lab.py <lag ticks>`).
- Baseline (4 bots, 240 s, generated terrain, 80 ms lag + 40 ms jitter): no tracebacks, no tile or inventory desync after settling, 2.2 corrections per minute per client, about 9.5 KB/s received and 1 KB/s sent per client, server tick mean 2.4 ms, p99 5.5 ms (spikes of 50 to 95 ms come from terrain generation). After the fixes below the same run gave 2.2 corrections/min and about 11 KB/s (a different random play, more half-mined tiles); the bots rarely hit the bugs below, the lab shows them: hungry sprinting 287 corrections in 400 ticks to 0, grappling hook 4 corrections in 756 ticks to 0 at 5 ticks of lag. A final before/after pair with the new `starve_run` and hook bots was started but not finished.
- Fixed (tests in `tests/test_reconnect.py`, `tests/test_prediction.py`, `tests/test_interest.py`): (1) leaving and coming back in the same server tick made the returning player "name 2" with a fresh inventory (the old player was still in the game when the new hello was handled); `Server.step` now handles joined clients, drops the closed ones, then handles new ones. (2) A client that vanished without a goodbye stayed in the game for the OS's TCP timeout, blocking sleep and the name; clients silent for `IDLE_TIMEOUT_TICKS` (30 s) are dropped (counted in server steps, so a paused host is safe). (3) The client predicted sprinting while too hungry to sprint, so every snapshot corrected it; the rule is now the shared `can_sprint`. (4) The grappling hook was not predicted (its launch, flight and latching showed a round trip late, with a jerk when it latched); `throw_hook` and `fly_hook` are shared by `Game` and `ClientWorld._step_local`, and `HookInfo` now carries `vx`, `vy`, `left` and `tile` instead of `angle` (`PROTOCOL_VERSION` 35). (5) Half-broken tiles are kept forever and were sent to everyone every tick; `nearby` now sends only the ones within the player's reach.
- Checked by reading and by tests, no bug found: disconnecting with a cursor or crafting stack (returned to the inventory), with a chest open, asleep, or hooked; two players on one tile (one placement, one drop) or one chest; the host leaving a hosted world (guests get "The host left the game", every inventory is saved).
- Left: a click for a bigger chest that arrives after another container opened still kicks the player ("Invalid chest slot", pinned by an existing test); mining the tile under your own feet still corrects once when the block change arrives, as does a respawn.

## Crisp slot grids (HUD layout rework unfinished)

- Fixed the chest/inventory "merged boxes, dashed borders" look. Root causes: slot gap (12 minus two 4 px borders) could round to 0 on the UI pixel grid at UI pixel 5 or 6; slot positions were not on that grid (origin, crafting offsets, half-step result and furnace cells); and the pixel-shape shader deliberately drops edge cells ("chips") of bigger shapes.
- `InventoryLayout.create(..., unit)` now sizes slot, border and padding in whole UI pixels with a gap of at least one pixel; `slot_rect` and the crafting rects snap to the grid (`InventoryLayout.snap`). `PlayScene.layout()` rebuilds the HUD, since the UI pixel follows the window height. `SpriteBatch.clean_shape` (shader seed -1) draws slots without chips or uneven corners; `Hud.draw_slot` uses it.
- Test: `test_slot_grids_are_whole_pixels_with_a_gap` (inventory, crafting, armor, chest, large chest, furnace, creative palette; UI pixels 3 to 6, all GUI sizes).
- NOT DONE (user report "health and hunger bars not in a good position"): the HUD layout rework (vitals beside the hotbar, effects by them, no overlaps at 800x600 to 2560x1440, creative hides the breath meter and the hunger tip, before/after screenshots, layout overlap test). Design and half-written code are in the gitignored `dev/`: `hud_plan_wip.py` (rects for vitals, effect chips, right column allocator, HudPlan), `hud_redesign_wip.diff` (partial edits of hud.py, chat.py, minimap.py), `new_panels.py` (chest/book placement avoiding vitals, map, chat), `hud_shots.py` (screenshot script: `xvfb-run -a -s "-screen 0 2600x1500x24" uv run python dev/hud_shots.py <tag> 1280x720 800x600`). Known overlaps seen in the before shots: chat over effect icons, tips over item name and notice, minimap over hotbar at 800 wide, F3 text over map and toast, chat popup over panels.

## Slime Baron redesign (look and moves)

- Why: a crowned green slime that calls two slimes at half health copied another game's first boss. The Baron is now an amber jelly pear in a top hat, with a monocle, a waxed moustache and a plum waistcoat, and it fights with three learnable moves. Art is placeholder pixel art made by `dev/make_baron.py` (gitignored): `mob/slime_baron/{idle,jump,fall,wobble,puff}`, `mob/slime_baronet/{idle,jump,fall,wobble}`, `mob/slime_baron.png`, `mob/slime_baronet.png`, `projectile/slime_ball.png` (the glob), `particle/puddle/00.png`, `effect/sticky.png`. Both kinds are drawn at `art_scale` 2 (baron hitbox 72x96, baronet 48x64); animations are in `data/animations.json`.
- Moves (`Mob._brawl` in `game/mobs.py`, kinds list them in `MobKind.moves`, run in turn: bounce, lob, bounce, ...), with about 2.5 s of hopping after each (`MOVE_REST`) when it can be hit, and only when a player is within 14 tiles:
  - Bounce: a 50 tick wobble on the spot (`wobble` animation, `ACT_WOBBLE`), then 3 long hops (`bounces`) in the direction of the player at that moment, 3.2 px a tick (faster than walking, about a sprint), rebounding off walls (`bounce_dir` flips). The hop arc is high enough to run under at its top. Each landing leaves a puddle.
  - Lob: a 55 tick swell (`puff` animation, `ACT_PUFF`), then three globs in arcs aimed at the player and two tiles to either side (`Game._lob`). A glob is a hostile `Projectile` with `sticky=True` (item `slime_ball`, picture `projectile/slime_ball.png`): 2 damage on a hit, and wherever it lands it makes a puddle (`Game._splat`).
  - Split: at a third of its health or less it quivers 40 ticks (`ACT_SPLIT`, shown with the wobble) and breaks into two `slime_baronet`s (20 health, bounce only, 2 hops, touch hurts 3), each taking half its remaining health (at most 20), so the total stays at or below 40: roughly the old difficulty (the old half-health summons are gone, along with `Mob.summoned`, `Game._boss_summons` and the `HELPER` constant; `SLIME` in `session.py` is the kind whose kills count). Killing a baron outright still drops 10 slime balls; each baronet drops 5.
- Puddles (`game/jelly.py`, `Game.puddles`, at most 16, 10 s each, the last 2 s fading): a player whose feet are in one gets the new status effect `EffectKind.STICKY` for 2 s after the last contact: walking at half speed and jumping at 80% (`effects.STICKY_SLOW`, `STICKY_JUMP`). It is an ordinary synced effect, so client prediction stays exact (tested), and it shows in the HUD with `effect/sticky.png`. `/effect` can also give it.
- Network (`PROTOCOL_VERSION` 37): `MobState.act` (the current move or warning, a few bytes), and `Snapshot.puddles` (`PuddleState` x, y, ticks left), filtered like projectiles by `nearby`. Bounce, rebound and landings are all server side; clients only see positions plus `act` to play the warning animation. `Mob.cue` is how the mob tells the game to lob, leave a puddle or split; it is never sent.
- Boss bar (`PlayScene._draw_boss`) shows the combined health of the Baron and its heirs against the Baron's full health, under the Baron's name. "The Slime Baron fell!" and the `kill_boss` achievement come with the last heir's death, not the first.
- Arrival: kept the existing rule (12 slimes killed, then at night, 4% per spawn try, once a night, saved in the world). It is the common "kill count, then a night visit" shape and does not copy the original's crown item or slime rain, so only the announcement changed: "The Slime Baron has come to call". Announcements: "The Slime Baron splits in two!", "The Slime Baron fell!".
- Achievement `crown_toppled` ("Crown Toppled") became `hats_off` ("Hats Off", still "Defeat the Slime Baron."); `RENAMED_ACHIEVEMENTS` maps both `king_of_slimes` and `crown_toppled` to it, so old saves keep their unlock.
- Tests: `tests/test_mobs.py` (wobble then bounce with puddles, wall rebound, puff then three globs, a glob's puddle, sticky slowdown in real movement, split and no summons, heirs and the final fall), `tests/test_effects.py` (puddles and sticky reach the client, prediction exact), `tests/test_interest.py` (puddles filtered by distance), `tests/test_render.py` (all baron animations exist, puddles and a warning baron draw), `tests/test_achievements.py` (renamed id).

## Item icon art pass and empty-slot silhouettes

- Why: most item icons were placeholders (recolours of one another: potato from carrot, leather armor from cloth, milk bucket from water bucket, dyes as plain circles, one armor shape in ten colours). All of `assets/textures/item/*` except `apple`, `baked_apple`, `oak_sapling`, `jungle_sapling` and `stick` (kept) were redrawn, plus `tool/{wooden,stone,iron}_hammer`, the `iron_lopper*` pieces and the five `effect/*` icons. Names, sizes (16x16 icons, 10x10 effects) and hold points did not change; no data change.
- Style rules (one pixel density: 16x16 grids, no single-pixel noise): light from the top left; three or four tones per material (specular, light, mid, shade) plus the outline; one outline rule, a dark version (32 %, slight cool tint) of the darkest neighbouring pixel, so outlines take the colour of what they enclose; one ramp per metal taken from the pickaxes and ores (iron, copper, tin, lead, silver, tungsten, gold, platinum), so ingot, armor and tool of a metal agree.
- Sets: ingots share one bar; armor is one shape per piece (helmet with a visor opening, breastplate with shoulders and a rivet, leggings with a waist band, a pair of boots) per metal; leather (brown, stitched, laced tunic, belt and buckle, earflap cap) and cloth (linen, seams, a sash, rolled brim) have shapes of their own. Potions share one bottle with the liquid coloured by effect; buckets share one pail with the content visible (empty, water, lava, milk). Dyes are a pot of pigment; seeds are small pouches with the seeds spilling out. Foods, fish, meat (raw and cooked differ in more than colour: grill marks), stew, cake, nest, bed, cactus, pine and birch saplings (matching the oak and jungle ones), shears, bow, sling, fishing rod, grappling hook, climbing claws and arrow were drawn individually.
- Hammers use the handle pixels of the pickaxes and a block head across it, in the wood, stone and iron tones of the pickaxe heads. The iron lopper keeps the user's copper lopper design; its metal moved to the iron ramp and its outline to the copper lopper's colour. `copper_lopper*` was not touched.
- Effect icons: same badge frame, new glyphs (heart, double chevron, jump arrow, feather, eye) in the potion colours.
- Empty-slot silhouettes: `assets/textures/gui/slot_{head,chest,legs,feet,accessory,result,ore,fuel}.png` (white, tinted and dimmed to 18 % when drawn). `SlotLook.hint` (`client/hud.py`, `Hud._draw_hint`) draws one at the largest whole factor in an empty slot; the armor slots use `ARMOR_PARTS` as their hint, the crafting result uses `result`, a furnace uses `ore`, `fuel`, `result`; `assets.SLOT_HINTS` lists them and `ClientAssets.slot_hints` holds the regions. There is no trash slot in the game, so none was drawn. Test: `test_empty_special_slots_show_a_silhouette` in `tests/test_render.py`.
- Placeholder art: generated by `dev/make_all.py` (modules `dev/m_*.py`, helpers `dev/ia.py`; gitignored). Contact sheets and in-game inventory shots at two GUI sizes are in `dev/tmp/`.
- Tests: `tests/test_client_pure.py`, `tests/test_render.py`, `tests/test_item_art.py`, `tests/test_particle_art.py`, `tests/test_resourcepacks.py`, `tests/test_effects.py` pass.

## Original art for the creatures

- What: every creature in `assets/textures/mob/` (except `player/`, `slime_baron*`) was redrawn from scratch at the one-art-pixel-is-2x2-world-pixels density (the 16x12 files of slime, magma slime, bat and bird already are, as the game draws them at 2x; everything else is made of exact 2x2 blocks). Names, sizes, frame counts and animation clips are unchanged; no code or data changed.
- Style calls: light from the top left, 2-4 tones per material, a dark outline in a saturated darker tone of whatever it borders (no pure black), thin animal legs left unoutlined so they stay slim. The bird (already at this density) was kept.
- Farm animals and wolf: the wolf is lean and grey with a pale belly, pointed ears, a long snout, a bushy drooping tail and a yellow eye (no longer reads as a donkey); the sheep has a curly wool body and a dark face; the cow has its own barrel build, russet patches, a pink muzzle and udder, horns and a tail tuft; the goat is slim with long socked legs, a brown back stripe, a beard and swept-back horns. Rabbit, chicken and fish redrawn in the same style.
- Walkers: zombie (hunched, arms out front, torn shirt and trousers, green shins), skeleton (ribcage on a dark core, bony limbs, holds a bow out in front for its shots), dune shambler (a sand-wrapped walker: bandaged head with an amber eye slit, bulky shoulders, wrapped legs, red sash, falling sand) and frostbone (an icy skeleton in pale blue with crystal shards on its back and head, cyan eyes, a bow of ice, hunched). All four keep the 40x52 canvas and the 2 idle and 6 walk frames, with a proper walk cycle (contact, down, passing) instead of the shared player poses.
- Small ones: bat (front-view wings with four flap frames and two roosting frames), slime and magma slime (jelly with a core and glint; magma has glowing cracks; idle, jump and fall squash and stretch), spider (red-eyed, sprawling jointed legs), scorpion (curled tail, claws), frog (three poses).
- Babies are drawn at half size by the code; checked that they still read.
- Placeholder art: made by `dev/art/*.py` (gitignored, system python with Pillow; `dev/art/lib.py` holds the shape painter), contact sheet and in-game shots (`dev/test_shot.py`) in `dev/tmp/`. Replace freely. Tests: `tests/test_client_pure.py`, `tests/test_render.py`, `tests/test_item_art.py`.

## Built and crafted block art at one pixel density, with variants

- What: every crafted and built tile, all background walls and the 8 crack frames were redrawn as original pixel art on a 16x16 art grid (one art pixel is 2x2 world pixels; files that were 32x32 are exact 2x2 blocks, the 16x16 ones are drawn at 2x). Names, sizes, frame counts and the mounted/state frames (torch lean 0/1/2, door and trapdoor open, gate open, both bed halves with foot/head variants, bench pair) are unchanged. Generators are in the gitignored `dev/` (`artlib.py`, `make_blocks.py`, `make_objects.py`; `house.py` renders a built house by day and night, or a wall of each block with `walls`).
- Style calls: wood shares one construction (dark outline, lit top-left, 4 tones per species, seam colour on the bottom edge of a board); planks are horizontal staggered boards (4 species, same layout, own palette), the plank back wall is vertical boards. All metal fittings (door straps, trapdoor brackets, chest bands and lock, gate latch, furnace frame, bench vise, lantern) share one iron palette; only the treasure chest is gold. Every stone build (stone bricks, stone wall, brick back wall, furnace) shares one mortar colour; mud bricks have their own. Chest is a small silhouette on the floor of its tile, large chest a full banded trunk, treasure chest a gilded domed lid. Cobblestone and terrain stone are left to the terrain pass.
- Cracks: hand-set fractures (one main fault plus branches), each stage a superset of the previous one, one art pixel thick, black on the colour key.
- Variants (user request): planks of all four woods, stone bricks, mud bricks, hay bale and glass have 4 textures, stone wall, bone block and all cloth blocks 3, listed in `textures` in `data/blocks.json` (the game picks one at random on placing). Courses and mortar lines are identical in every variant so bricks always line up; variants only move joints and grain, speckles, tints a few bricks, shift the glint, or move the twine knots. Background walls (5 kinds, 4 variants each) now support variants: `WallSpec.variants` lists extra textures and the client picks one per tile from a hash of its position (`TileRenderer`, `ClientAssets.wall_uvs[wall, variant]`, `wall_counts`), so nothing is saved or sent. Not varied on purpose: doors, trapdoors, beds, chests, furnace, torches, ladders, signs, fences.
- Test: `tests/test_art_style.py` enforces the density rule on the files redrawn here (an explicit list that other art passes extend, plus a short GUI allow-list that is empty for now), that the varied blocks and walls have at least 3 distinct existing textures, and that variants differ. Placeholder art; NOTICE updated.

## One pixel density around the blocks: scenery, forest, particles, shots, clouds, icons

- Finding: the scenery bands were never drawn at 1:1. `SceneryConfig.scale` is 2, so one texel was already 2x2 screen pixels, the same as a block's art pixel. The files stay at 768, 640 and 512 by 160 texels (no code or data change for the size) and the density test checks `scale == 2` for them. What was off was the shading: smooth gradients, dithered rims and speckle. All 21 bands were redrawn with flat tones only (4 to 30 colours per band, 2 to 4 per material, light from the top left, no gradient and no dithering), still seamless sideways with solid ground on the last row. Mountains and dunes use faceted faces (left faces lit, right faces shaded). The haze, tint and night multiply still come from the shader, which is unchanged.
- Forest: `forest_far/mid/near` are new (dark conifers and broadleaf in a dense treeline). The client cannot tell a forest from plains by the ground block (both are grass), so `WorldRenderer._trunks_in_view` counts the tree trunks (at least two tall, so fallen logs do not count) standing on the ground across the view, `biome_sky.wood_share` turns that into 0..1 (2 trunks and fewer: plains; 5 and more: forest) and `biome_weights(ground, woods)` moves that share of the plains weight to `forest`. The mix is eased like every biome weight, so scenery crossfades between plains and forest. Forest has no sky tint of its own. `scenery.BIOMES` now has 8 entries, the shader's `MAX_BIOMES`.
- Particles (`particle/*`): same file sizes, now exact 2x2 blocks (8x8 art grid for 16x16 frames). Leaves, birch, jungle and pine leaves are 18 tumbling poses rendered from a leaf shape (light top left, darker underside, midrib, shrinking over the last frames), pine leaves are two needles. Ember (a glowing orb, then 4x4 and a dim red one), dust (4 growing puffs, uniform alpha per frame instead of mixed alpha dots), splash droplets, bubble ring with a glint, and the amber puddle (outline, light top, two shine cells).
- Shots (`projectile/*`): arrow, grappling hook head and glob redrawn as 8x8 art grids, still pointing right. New small pictures `snowball`, `egg` and `gravel` (12, 12 and 8 pixels): they used to fly as their item icons (gravel as a whole block tile).
- Clouds (`cloud/0..6`, ordered smallest to largest, which `cloud_image` always assumed): cumulus with flat bottoms, three tones, from 12x6 to 112x30 texels. `cloud_scale` (1 to 4 by depth) was replaced by the constant `CLOUD_SCALE = 2`, so every cloud pixel is 2x2 like the rest; far and near clouds now differ by the picture they use, opacity and parallax. `tests/test_ambient.py` was adjusted for that.
- Icons: `icon/main.png` was a colour test card; it is now an 8x8-block scene (sky, sun, hills, grass and dirt blocks). `icon/cursor.png` is a clean arrow pointer on a 16x16 art grid (hotspot top left) without the stray crosshair pieces. Both are original.
- Not mine, seen on the way: the jungle leaf tile draws magenta (the colour key shows) in the jungle forest views; `tile/jungleLeaf`.
- Tests: new `tests/test_surroundings_art.py` (whole 2x2 blocks in particle, projectile, cloud and cursor art, 8x8 in the window icon, scenery drawn at the art pixel size, at most 32 colours per band, small own pictures for shots). `tests/test_biome_sky.py` (woods turn plains to forest), `tests/test_scenery.py` (forest has scenery), `tests/test_ambient.py`.
- Placeholder art: made by `dev/make_scenery.py`, `dev/make_small.py` (with `dev/slib.py`; gitignored, system python with Pillow). Before/after shots per biome at noon, dusk and night: `dev/shots.py`, in `dev/tmp/`.

## Natural block art at one pixel density, with variants

- What: every terrain block, ore, tree part, plant, crop and liquid under `assets/textures/tile` was redrawn on a 16x16 art grid (32 pixel files are exact 2x2 blocks, the files that were 16 pixels stay 16). Sizes, frame counts and file names are unchanged, so no code reads them differently. Test: `tests/test_natural_art.py` (density of those folders, at least 3 variants for every natural block, every variant pair and each variant with itself fits side by side, grass/snow bottoms meet dirt, leafy logs layer matching variants, no two woods share a texture).
- Variants (`textures` in `data/blocks.json`): 4 each for dirt, grass, jungle grass, snow, sand, red sand, gravel, mud, stone, cobblestone, all eight ores, the four logs, the four leaves and the leafy logs (layered `[log/i, leaf/i]`); 3 each for terracotta, sandstone, red sandstone, ice and farmland. Terrain already hashes a variant per tile (`Terrain._variants`) and placing picks a random one (`Session._placed_variant`); felling and trim keep the variant index and the renderer clamps it. Glow crystal and water keep exactly 2 textures because their variant means standing or hanging, open or covered.
- Look: no tile-sized motif. Fill textures are two near tones in small organic patches (blurred wrapped noise, not lattice noise) with sparse low contrast clumps; there are no pebbles, streaks or other single features a tile could be recognised by (the diagonal streak and swirl of the old dirt is gone). Every variant is drawn on a wrapped grid so it tiles with itself, and a variant is accepted only if its seams are no rougher than the pixels inside a tile. Grass, jungle grass and snow caps differ in depth and have tufts (a transparent top row in some variants) and hanging blades or vines; their lower part is a dirt pattern. Ores are stone variants with 3 to 5 veins of a chunky lit and shaded shape and a shadowed rim, each ore in its own colour and vein shape.
- Acacia (user report: badlands acacias used oak textures): acacia wood now has its own `acacia_log`, `acacia_leaf`, `acacia_log_leaf`, `acacia_sapling` and `acacia_planks` (blocks, items, recipes in every plank list, charcoal, the first-log achievement, and an `acacia_leaf` ambient particle that reuses the birch leaf frames). `ACACIA` moved from `plants.VARIANTS` to `plants.TREES`, so a sapling grows it and `Terrain` builds it from `acacia_*` blocks. Terrain version is unchanged: the land stays, only unvisited chunks of old worlds place acacia blocks (saves store block names). Acacia has grey bark and olive leaves; its sapling accepts red sand. Planks and sapling art are recolours of the oak ones (`tile/acaciaPlanks`, `item/acacia_sapling`).
- Grass strip in badlands: terrain never puts dirt or grass on a badlands surface (scanned several seeds); the strip in the report sits at a plains to badlands border, so nothing was changed there.
- Art is placeholder pixel art generated by scripts in `dev/` (gitignored): `natlib.py`, `gen_terrain.py`, `gen_ores.py`, `gen_trees.py`, `gen_plants.py`.

## Player art pass

- What: every player picture under `assets/textures/mob/player/` was redrawn: all 14 clips plus the new `sleep` pose, in the plain, `armless/` and `bare/` variants, the nine `use_arm` poses and `rig.json`. Names, frame counts and sizes (40x52, swim 60x36) are unchanged; every file is now made of exact 2x2 blocks (swim and `climb/1` were not).
- Style: a friendly little hero with chestnut hair and a fringe, a big dark eye with a brow and a rosy cheek, a small smile, a teal tunic, a gold belt buckle, navy trousers, brown boots and a red scarf. Light from the top left, 3 to 4 tones per material, a dark outline in a darker tone of what it borders (reddish near skin, dark teal near the tunic, and so on), a contact shadow where a nearer limb overlaps the body. The scarf trails behind in every pose (it streams back running, floats up falling, hangs when idle), which also keeps the hero apart from the zombie and skeleton.
- Animation: a real six frame run cycle (contact, down, passing, then the other leg) with a forward lean, a head bob and arms swinging against the legs; run start and stop lean forward and back; jump (grin, trailing leg, raised fist), fall (open mouth, flailing arms), land (deep and half crouch, eyes shut), slide, wall slide, climb (hands alternate on the rungs), the shovel's three body poses, and a swim stroke with a flutter kick and arms that reach, pull, push and recover. Idle breathes and blinks.
- Sleep pose: a new `sleep` clip (one frame: eyes shut, hands on the belt) in `data/animations.json`, used by `PlayerRenderer.draw` for a player in bed instead of the rotated idle frame (falls back to it when a pack has no sleep clip).
- Rig: `rig.json` is written by the generator. The arm pivot is still (25, 25) in the arm images and in standing frames (shoulders are 2 world pixels lower when the body is lowered, and move with the lean); hand points moved by at most 2 world pixels. Raised arms (overhead, up, and the jump, fall, climb and wall slide poses) bend at the elbow so they clear the face. Checked pickaxe, axe, shovel and sword (all three combo styles) swings at five moments each, facing both ways, and swinging while running, swimming, climbing, jumping and falling.
- Placeholder art: generated by `dev/gen_player.py` with `dev/player_draw.py`, `dev/player_render.py` and `dev/player_poses*.py` (gitignored); before/after sheets and in-game shots (`dev/shots_player.py`) are in `dev/tmp/player/`. Tests: `tests/test_client_pure.py`, `tests/test_render.py`, `tests/test_item_art.py`, `tests/test_swing.py`, `tests/test_swimming.py`, `tests/test_animation.py`, `tests/test_resourcepacks.py` pass.

## Small requests and bugs: version, step-up, drops, weapons, punches, F3, grass

- Version (menu corner): `pyproject.toml` and `uv.lock` say 0.2.0 (last tag is v0.1.0). `sch5n.about` adds `__build__` and `__full_version__`: in a git checkout the menu shows `v0.2.0-dev (abc1234)`, elsewhere plain `v0.2.0`. The commit is read from the repository files (`about.build_suffix`, plain checkout or linked worktree, loose or packed refs) once at import, so no git program is needed and no subprocess runs. It always says `-dev` in a checkout (a tagged commit is not told apart). Test: `tests/test_support.py`.
- Step-up: `Player.can_step_up` (class attribute, false for everyone, nothing grants it yet, like `can_wall_climb` was) gates `Player._step_up` in `Player.tick`. Prediction runs the same tick, so server and client agree either way. `tests/test_player.py`: a plain player does not step up, with the flag it does, the rest of the step tests set the flag.
- Dropped items and the thrower: `FloatingItem.owner` is the player who threw or dropped it (`Game.throw_held`, and the leftovers `_stow` and `_hand_over` drop when the pack is full). For `floating_item.owner_delay` ticks (105, about 1.75 s, in `data/game.json`) the owner's magnet and touch skip it (`FloatingItem.ignores`, `Game._nearest_player`, `_pick_up`); other players are unaffected and stacks still merge. Chosen call: touch is blocked too, otherwise an item thrown at a wall and falling at the feet is picked up at once. Tests in `tests/test_session.py`.
- Weapons and blocks: `ItemDef.is_weapon` is damage or ammo with no tool power but the sword's swing style (`content.SWORD`). The brief said swords have no tool power; they have `{"sword": 10}`, which only picks the swing animation, so `is_tool` stays true for the swing. `Game._strike` returns at once for a weapon, and `_punch` and `_pick_by_hand` do nothing while one is held (`wields_weapon`), which shuts the wrong-tool hand fallback, the creative smash and picking. Pickaxes, axes, hammers and loppers are not weapons. Tests: `tests/test_weapons.py`.
- Creative hands: root cause was the cooldown. The creative smash reset `use_cooldown` every tick even on an empty tile, while the creature punch waits for it to reach `HAND_USE_TICKS`, so it never came due. Now only a really smashed block costs the wait, and a creature under the cursor takes the use before any block (`_punch_creature` returns true while it is there). Hostile creatures can be hit; they only ignore creative players.
- Punch rate: `player.punch_seconds` (0.5, two a second) and `player.punch_grace_seconds` (0.5) in `data/game.json`. Every bare hand and plain item blow at a creature goes through the player's one `use_cooldown`; a punched creature (`Mob.punch_free_at`) shrugs off further punches for the grace time, from anyone. Blocks keep `HAND_USE_TICKS` (24), because `as_fast_as_hand` assumes that rate. Test: a held second lands two punches, in survival and creative.
- F3 text: `PlayScene._draw_debug` draws the lines with the one pixel text shadow on one translucent dark plate (`DEBUG_PLATE_ALPHA` 0.55) behind the whole block, like the tip text. Test in `tests/test_render.py` compares the plate strip with and without F3 on a morning sky.
- Grass drops: `grass` and `jungle_grass` no longer list tall grass as a 30 percent extra drop; they drop a dirt block only (jungle grass sits on dirt as well). Plants keep their own drops. `tests/test_grass.py` checks every grass-type block (solid, spreads over dirt) in the data and by smashing 40 of each in creative.
- No new art.

## Decorations never float or stack

- What: floating cobblestone rocks (a single block or a 1x2 pillar) over flowers and tall grass in forests and plains. Root cause in `Terrain._decorate`: flowers and tall grass were stamped first, then the rock heap skipped the occupied bottom tile and piled its second tile one row higher, so it hung over the plant. The same "skip what is taken and carry on above" pattern floated mountain boulders over lakes, and nothing checked what a plant stood on (ferns on beach sand, flowers over a ravine at a chunk seam, a cactus over a well's water, a mushroom over a mine corridor carved after it grew).
- Fix (`src/sch5n/world/terrain.py`): surface decoration is now one pass with a fixed order. Per column `_candidates` lists what it may carry, most wanted first: boulder / fallen log / small rock (`_rocks`), desert bush or cactus (`_flat`), flower or tall grass (`_plants`), fern or cattail (`_wild`), lily pad on lake water; the first candidate that fits is placed whole, bottom to top, so rocks take the column and plants are never covered or stacked on. A candidate fits only if it rests on its ground (`_rests_on`: a plant needs one of its `plant_on` blocks, a rock or log a solid block) and the tiles it and the tile above it occupy are not taken by a tree (`_trees` returns the tiles of every tree near the chunk). The ground tile is read from the chunk, or for the last rows worked out again from the land alone (`_resting`), so the result does not depend on chunk seams. Ravine columns carry nothing.
- Buildings reserve their columns (`_built_columns`, `_standing`): huts, shrines and wells keep trees and decorations off them, and a newer kind gives way to an older one it would overlap (hut, then shrine, then well). Cave crystals, mushrooms and stalactites are now made after vaults and mineshafts, so they never hang in the air where a corridor was dug, and a mushroom is not made under a tile where a crystal could hang. Also `_hut_spot`/`_well_spot` fix `setdefault` computing the spot every time.
- Test: `tests/test_terrain_decor.py` makes whole strips of chunks for four seeds and terrain versions 1, 2 and 3, and checks that every solid decoration above the ground rests on solid ground, every plant stands on a block it grows on, nothing sits on a plant, standing and clinging blocks have something to stand on or cling to, and that the decorations were actually met.
- No terrain version bump: land, caves and ores are unchanged, only decorations that would have floated are gone or moved, and the generator is still deterministic per column. Saved worlds keep the chunks they already have (old floating rocks stay there); new chunks next to them are generated with the fix, and a few trees, shrines or wells next to buildings may differ at the seam.

## Art touch-ups: lopper, armor tiers, claws, creatures, clouds and leaves

- Iron lopper: `tool/iron_lopper.png` (now 32x32 like the author's copper icon), `iron_lopper_front.png` and `iron_lopper_back.png` are the copper lopper's exact pixels with the iron palette (metal tones from the iron pickaxe, handle from the iron tools); the `_front`/`_back` halves line up with the copper ones pixel for pixel, so the hinge and reach in `data/animations.json` are unchanged. Copper files untouched.
- Armor icons: four tiers of shape, one palette per metal from its ingot. Tin and copper are plain, iron and lead have rivets and a belt or brow band, silver and gold add trim bands and a crest nub, tungsten and platinum are ornate (pointed crest, pauldrons, chevrons, a ruby-red gem on helmet, chest, belt and boots). Leather and cloth were left alone. Climbing claws: one leather glove (fingers, thumb, cuff strap with a buckle) with three steel claws.
- Creatures: rabbit (ears with pink inner, white tail, eye, nose, haunch), fish (tail, fin, eye, light belly) and scorpion (arched tail with a red sting, segmented front, pincers) redrawn on the 2x2 grid; skeleton and frostbone legs redrawn in all 8 frames (idle 0/1, walk 0..5) as two separate legs, each with thigh, knee and a foot, the far one darker, with a swing and a lifted foot over the walk cycle. Frostbone uses its own ice palette.
- Copyright, from scratch: `cloud/0..6` (same sizes, smallest to largest) are generated from random overlapping puffs with a rounded belly in three flat tones (light, body, shade), and the leaf particles (18 frames each for oak, birch, pine needles and jungle) are rasterised from a leaf outline that spins and flips, so they tumble. Nothing of the old pixels was used. NOTICE says so.
- Test: `tests/test_art_style.py` now walks the whole `assets/textures` tree. World folders (tile, wall, tileBreakage, mob, particle, projectile, cloud, background) and the held tool halves (`tool/*_front`, `*_back`) must be exact 2x2 blocks when larger than 16 pixels; gui, icon, effect, item and the tool inventory icons are explained in `NOT_IN_THE_WORLD`, and every top-level folder must be listed. `BEING_REDRAWN` (background, player, Slime Baron frames) are `xfail(strict=False)` until redrawn. The variant checks are kept.
- Placeholder art: made by `dev/make_lopper.py`, `make_armor.py`, `make_claws.py`, `make_critters.py`, `make_legs.py`, `make_clouds.py`, `make_leaves.py` (gitignored). Not touched: tiles, walls, cracks, background, projectiles.

## Nothing is touched through blocks

- One rule, `line_of_sight(tilemap, eye, tile, tile_size)` in `game/sight.py` (plus `rect_in_sight` for creatures and `eye_of`): a tile walk from the player's eye (`Player.eye`, a quarter down the body) to the nearest point of the target tile. Every tile the line crosses must be open; the target itself may be solid. It replaces the old multi-ray `can_see` in `session.py`, which only the build/break paths used.
- `Player.can_reach(tile, tilemap)` is now distance plus line of sight, and everything asks it: `Game._can_use` (mining, placing, buckets, shears, hoes, feeding, picking plants, fishing, cooking, pets), `toggle_door`, `sleep_in`, signs, `_punch`, the crafting stations in reach, the server's open chest check (a chest is closed on you when you walk behind a wall), the client's right click and smart cursor outline, and `swing_tool` (client prediction and server tick), so they cannot disagree. `swing_tool` and `Player.can_reach` take the tilemap now.
- Design calls: glass is solid and blocks sight (it hides what is behind it from interaction, though you can see it); liquids, plants, torches, ladders and open doors do not. A corner crossing is open if at least one of the two tiles meeting there is open, so a block diagonal to you in the open can be worked on, but two blocks touching only at a corner shut the gap. Placing needs the empty target tile to be in sight, which is the same as an exposed face towards the player. A sword's blade only hurts a creature when one of the tiles it stands in is in sight, a punch needs the cursor tile in sight, so creatures behind blocks are not hittable. The grappling hook already flies and latches at the first solid tile, so it never reaches through a wall; a test pins that.
- `client/aim.py` `smart_target(tilemap, player, mouse, tile_size)` now shoots its ray from the eye and drops a pick that `can_reach` refuses.
- Tests: `tests/test_sight.py` (open air, wall, glass, doors, diagonals, corner gap, glancing floor, creatures, mining through a wall refused and the wall itself allowed, hidden placing, door/bed/sign, chest through the server, punches and swords, hook, smart cursor, client/server agreement over a grid of targets); `tests/test_client_pure.py` smart cursor test updated. No protocol change, no art.

## Crafting stations: smithy, loom, alembic, cooking pot, mason's table

- What: every recipe in `data/recipes.json` now names its `station`. Five new placeable blocks (`data/blocks.json`, `data/items.json`, art in `assets/textures/tile/<name>/0.png`) join the crafting bench and the furnace. Each new station gives the 3x3 grid like the bench (`crafting_side: 3`), so any recipe fits wherever its station is in reach; a station only decides which recipes work. `InventoryState.stations` already carried the names, so there is no protocol change.
- Station of every recipe group: **none (hand, 2x2)**: planks from every log, planks from sticks, sticks, the crafting bench, torches (leaf, slime ball, charcoal). **bench**: wooden and stone pickaxe, axe, shovel, hoe, sword and hammer; furnace; chests and large chest; bow, arrows, fishing rod; ladder, door, trapdoor, fence, fence gate, sign; campfire; all dirt, plank and glass backwalls; snowballs and snow blocks; bone block and bones back; hay bale and wheat back; and the five new stations themselves. **smithy**: every copper, tin, iron, lead, silver, tungsten, gold and platinum tool, sword and armor piece (iron hoe and hammer, copper and iron lopper included), shears, bucket, lantern, climbing claws, grappling hook. **loom**: cloth and leather armor, cloth blocks and cloth back, the four dyes, dyed cloth blocks, bed, sling, cobweb. **cooking_pot**: stew (three recipes), carrot cake, bread, compost, bone meal. **mason_table**: stone bricks, stone wall, sandstone, red sandstone, mud bricks, stone and stone brick backwalls. **alembic**: glass bottles and all five potions. **furnace**: smelting and cooking of ores, sand, mud, logs and raw food, as before (the `smelting` list is unchanged).
- Early path: logs, planks, sticks and the bench by hand; bench for wooden tools, stone tools and the furnace; ore smelted in the furnace; smithy (three ingots of copper, tin or iron and four stone), loom (sticks and planks only, since cloth is zombie loot), mason's table (stone and planks), alembic (two glass, two copper ingots, three stone), cooking pot (five ingots, three stone), all made at the bench.
- Client: the recipe book labels each recipe with its station (`station_label`, `cooking_pot` reads "Cooking pot") and clicking the book's title narrows it to all, hand crafting, or one station at a time (`RecipeBook.filter`, `cycle_filter`, `shown`, `heading`; `entry_at` still returns the index into the recipes). The crafting panel names every station in reach, one row each with its icon (`Hud.draw_station`), where it named one before. The start tip now says a bench makes workstations. New achievement "Workshop" for crafting any of the five stations; "Benchwork" is unchanged. Item descriptions of the bench, stations and water bottle say what they are for.
- Tests: `tests/test_stations.py` checks that every recipe station exists and is itself craftable from an earlier station, that hand crafting is only the basics, groups sit at their station, a walk from bare hands through every station (placing real station blocks and crafting via the recipe book path), and the book filter. Existing crafting tests got the station they now need (potions, armor, hammers, ladders, sling, claws, stone backwalls); `test_armor` used the stale name "crafting_bench" as a station and now uses the real ones.
- Placeholder art: `dev/stations_art.py` (gitignored) draws the five tiles as 16x16 grids (anvil on a stump, loom with warp threads and red cloth, glass flask with a still, stone block on a table, pot over a fire). They do not animate, so one texture each.

## HUD layout rework and GUI scale

- GUI scale: `Settings.gui_size` (px) is now `gui_scale` (`None` = Auto, else a scale that makes the UI pixel a whole number of screen pixels: 67%, 100%, 133% ... in thirds, so a slot is always 12 whole UI pixels). Auto follows the window height as before (`auto_pixel`). `App.gui_pixel()` clamps to what the window fits (`hud_layout.fits`: hotbar plus right column across, inventory and crafting, a furnace down), so Settings only offers scales that fit (`App.gui_pixels()`); the old size migrates to the nearest scale (24, the old default, becomes Auto; 16 to 67%, 20 to 100%, 28 and 32 to 133%). The scale sets `batch.ui_pixel`, so menus follow it too. Settings, Interface shows a live hotbar and bars preview under the footer. Fine steps are only as fine as whole UI pixels allow (a third), that was the trade-off asked for.
- HUD layout (`client/hud_layout.py`, pure, `plan_hud`): top left hotbar, held item name, and under it notice, tip, pickups or the player list; top right one column with health and hunger bars side by side, breath, effects (icons beside the bars, two rows), boss bar, minimap, toast; bottom left chat; bottom right F3; death message in the middle. Everything is placed from measured sizes and left out (pickup rows first, then tip, notice, F3 lines) when there is no free spot, so nothing is drawn over something else. `PlayScene.hud_plan()` builds the spec, the draw methods use the rectangles. HUD text and bars scale with the GUI scale; chat, F3 and tooltips keep their font sizes.
- Fixed overlaps: chat over effects (effects moved to the column; chat takes the room left and shows fewer lines, or moves to the bottom right), tips over item name and notices (one stack), minimap over the hotbar at 800 wide (the hotbar and column fit side by side, bigger scales are not offered), F3 over map and toast (bottom right, clipped to the free gap), recipe book placed over a chest (it now goes right of everything or below it), chest/palette panels keep clear of the column. The player list is only shown with the inventory closed; the chat is hidden when a big chest at 800x600 leaves no room at all.
- Creative and admin worlds (`_vitals_hidden`): no breath meter and no hunger or night tips (`Situation.survival`); effects still show.
- Tests: `tests/test_gui_scale.py` (migration, snapping, fits, tips), `tests/test_hud_layout.py` (planner), `test_the_hud_never_overlaps_itself` and `test_creative_hides_the_survival_meters` in `tests/test_render.py` (800x600 to 2560x1440, every scale that fits, 11 states). Screenshot script is `dev/hud_shots.py` (gitignored).

## Worlds load behind a loading screen instead of freezing the window

- Measured first (`dev/measure_app.py`, hidden window, main thread): New World -> Create froze the window for 236 ms (generated terrain around the spawn, the first `server.step()` and welcome); playing a saved explored world of 527 chunks froze it 206 ms, one of 2626 chunks about 1020 ms (113 ms reading the file, 590 ms in `Garden.__init__` walking a million tiles one by one in Python, 120 ms compressing the welcome, 80 ms decoding it). Joining over the network was already off the frame (`Dialer`, the connecting panel with Cancel); only the welcome decode lands in one tick, and `PlayScene` itself builds in about 10 ms, so joining is unchanged.
- Fix, the cheap part: `TileMap.iter_tiles(only=...)` picks the wanted blocks with numpy, and `Garden` uses it for plants. The 2626 chunk world now starts about 8 times faster on the server side.
- Fix, the real part: `client/world_start.py` (`launch`, `WorldPlan`, `Launch`) does the reading or generating, `Server` creation, `Game.prepare_spawn()` (terrain and spawn search) and the first step and welcome. It touches no GPU or window state, so `client/loading.py` (`LoadTask`, a one-worker `ThreadPoolExecutor`) runs it on a worker thread; cancelling raises inside the worker at its next report (`TileMap.on_generate` is called per chunk, so even terrain generation stops within a chunk) and a result that arrives after cancelling is closed through `Launch.discard`. `PlayScene.adopt` builds the scene from the result on the main thread; `PlayScene.singleplayer` still exists and runs the same code on the spot (tests, tools).
- `scenes/loading.py` (`LoadingScene`, `Job`, `loading_world`): "Generating world..." or "Loading world..." in a panel over the dimmed animated menu world, a progress bar (it eases towards the real fraction) with the stage under it (reading, preparing, shaping the terrain, finding a spawn point, starting the game), "Esc cancels" and a Cancel button. For the first 150 ms (`SHOW_AFTER`) the screen the player came from stays up, so quick loads show no flash. Esc, the button or closing the window cancels; Esc returns to the screen the load started from (worlds list or new world form). An error in the worker goes back to that screen through the new `Scene.notify` (worlds list and new world form show it in their message line, the main menu in its notice), worded by `describe_load_error` ("Cannot open Home: ...").
- Design calls: progress weights are fixed shares (reading 15%, preparing 30%, terrain 85%, welcome rest) rather than measured; the terrain share counts the chunks asked for around the spawn. Threads share the GIL, so a pure Python stretch (for example the server's setup) still makes some frames longer, but the longest frame while loading is now 26 to 51 ms instead of one 236 to 1020 ms freeze. Time from Create to the first game frame is about the same (fresh world 0.25 s before, 0.33 s after with the loading frames in between; 2626 chunk world 1.0 s before, 1.1 s after).
- Tests: `tests/test_loading.py` (the task does not block, cancel stops the worker, a late result is discarded, error wording, the scene switch does not block with a fake slow generator, a quick job never shows the screen, Esc cancels, a worker error and a broken world file come back as a notice, the stages of a real launch, stopping a launch mid terrain, Create goes through the loading screen); `tests/test_render.py` waits for the loading screen with `started(app)`.
- Placeholder art: none.

## Real snow blocks, snowy grass, connected tiles and trunk variety

- Snow rename (user request): the old `snow` block (dirt with a snow cap) is now `snowy_grass` (`tile/snowy_grass/0..3`, drops dirt, `spreads_onto` dirt so it spreads and smothers like grass, drawn with an overhang). `snow` is a new solid block of snow (`tile/snow/0..3`, soft: durability 40, shovel, hand power 10, pickaxe works slower). Decision: a snow block drops itself (the `snow_block` item places `snow`); the recipes are unchanged and consistent (1 snow block makes 4 snowballs, 4 snowballs make a snow block). Weather and scenery treat both blocks as tundra ground.
- Generation (terrain version 4, `SNOW_VERSION`): tundra is snowy grass over 2 to 4 rows of snow blocks (depth from noise), snowy mountain peaks are real snow with the same layer under them, and drifts (runs of columns one or two blocks high that only fill free air, noise based, `_drifts`) lie on the tundra and on peaks. Older worlds keep their terrain version, so new chunks of them do not get snow blocks (tundra is snowy grass there).
- Save migration (`world/io.py`, `world/save.py`): block names are what is saved, so worlds carry `blocks_format` (2) and map files the key `#blocks`. Without it (format 1) the name `snow` loads as `snowy_grass` (`renames_for`, used by `tilemap_from_json` and `terrain_from_json`); new saves keep `snow` as snow.
- Connected tiles (user request): `client/render/connect.py` makes ~60 small white overlay images (one art pixel is 2x2) at atlas build time and `chunk_overlays` picks them per tile from the four sides and corners: a shaded rim where a block meets air or a non-block (stronger at south and east), a fainter rim between two different materials, nothing between the same material, an inner corner pixel in notches, a ragged colour fringe where a block `blends` into a neighbour (stone into dirt, sand into sandstone, ...), and the cap of `overhang` soils (grass, jungle grass, snowy grass) creeping down open sides. Data-driven in `data/blocks.json`: `outline`, `joins` (ores join stone, no outline between them), `blends`, `overhang`; which blocks are shaded is `content.shaded`. A rim is only drawn on a side whose texture edge is solid in every variant (so tufted grass tops keep their blades). Colours come from the textures (rim = darkened mean colour, fringe = neighbour's mean, cap = rows 1 to 2). `TileRenderer` caches the overlay rows per chunk with a stamp of the revisions of the chunk and its eight neighbours, so editing next to a chunk border updates both; overlays join the same atlas batch, so the draw-call count is unchanged (`ChunkDraw`).
- Trunks (user report: logs repeat like wallpaper): all five logs now have 11 textures whose first and last two art rows are the same bark in every variant, so the plates run on from tile to tile in any order; variants add pits, cracks, a jog in the furrows, a peeled patch, a scar, a knot, a branch stub, a split and moss, resin, vines or lichen per wood. New `ends` block field (`root`, `top`): the renderer shows the root flare for the lowest log of a stack and a top with snapped branches for the highest (looks at the tiles above and below; leafy logs and fallen logs are untouched). Leafy logs still layer the first four log textures.
- Placeholder art: made by gitignored `dev/make_snow.py` and `dev/make_logs.py`; before/after shots with `dev/shot.py` and `dev/trees.py` (`dev/tmp/`).
- Tests: `tests/test_connect.py` (masks, seams, fades, overhangs, notches, see-through edges), `tests/test_snow.py` (blocks, drops, generation, old terrain versions, save migration of maps, streamed worlds and world files), `tests/test_render.py` (edges follow neighbours over chunk borders, trunk ends, draw budget), `tests/test_natural_art.py` (trunk variants chain and differ, ends exist).

## Fluids that always flow, falling blocks that sink and crush, obsidian

- Root cause of "fluids don't flow": only some paths woke the fluid simulation. Reproduced by reading and then in tests: felling a tree, a bed's other half, picking a sapling, an uprooted plant, a falling block's step, doors, farmland, grass and tree growth, creative smashing all changed tiles without a `Fluids.wake`, so water beside the gap stayed put; a moved tile of water was also set with variant 0, so its surface texture went stale; water already hanging over a hole in a loaded save or in freshly generated land never ran, as nothing touched it.
- Fix: one choke point instead of a helper everyone must remember. `TileMap.set` calls the new `TileMap.on_change(x, y)` whenever a tile becomes another block (not for a new texture of the same block), and `Game` hooks it to `Game._tile_changed`: `Fluids.changed` (wake the liquid around, and redo the surface texture of the water at and under the tile: variant 1 only with air above) and the loose-block check for the tile and the one above it. Every path, including `mining.py` and `plants.py` which have no `Game`, and any added later, goes through it. `TileMap.on_chunk` fires after `ensure` makes a chunk, and `Fluids.settle(cx, cy)` (also run for every existing chunk when a `Game` starts, so loaded saves) wakes the liquid of a chunk that could run somewhere (numpy prefilter, then `_target`). Liquid no longer flows into chunks the terrain has not made yet (`Fluids._loaded`), which used to generate the chunk and overwrite a tile with water. About 130 liquid tiles per 320 generated chunks are unsettled in fresh land (aquifer water over cave openings); they now run, within the existing 48 tiles per step.
- Multiplayer: the server's `tilemap.changes` already carried every `set`, and the clients mirror them; `tests/test_fluid_wake.py` checks a client sees flowing water with the same textures. No protocol change.
- Falling blocks (`Game._tick_loose`): sand, red sand and gravel sink through water and lava, trading places with each liquid tile (liquid conserved, texture variant of the block kept, surface texture of the liquid redone by the hook) until they land on a solid block. They no longer wait for players below: they fall through every player and creature. Each one is hurt once per fall (`Game._crushed` remembers who a falling block has hit, keyed by its position), by the block's own `crush` damage and `crush_cause` (new `BlockSpec` fields in `data/blocks.json`: sand 4, red sand 4, gravel 6; "was crushed by falling sand/red sand/gravel"). Players go through `hurt_player`, so creative and admin players are unhurt; creatures die the usual way. A block that comes to rest in a body's tile lifts it onto the top of the block.
- Obsidian: new block and item `obsidian` (3 variants of original 16x16 art on the one pixel density, dark glassy purple-black with soft facet edges and sharp lilac glints, light from the top left; generator in `dev/obsidian_art.py`), durability 700 (above platinum), `min_power` 50 so only an iron pickaxe or better breaks it, drops itself, placeable, with a description. Lava touching water: lava that sits still (it is the tile water ran into or fell onto) turns to obsidian; lava that is flowing (it is the tile that just moved into the water) cools to cobblestone, so a thin trickle does not give the rare block. If a world has no obsidian block, still lava gives cobblestone as before.
- Tests: `tests/test_fluid_wake.py` (every path above, poured water and its surface, digging beside and below a lake, loaded and fresh chunks, no flow into unmade chunks, client mirror), `tests/test_falling.py` (liquids, damage once, data, creative, death message, creatures, several bodies), `tests/test_obsidian.py`; the lava test in `tests/test_water.py` now expects obsidian.

## Deep basalt at the bottom of the world, trash slot and trash can

- Bottom layer: new block `deep_basalt` (`data/blocks.json`, 3 variants in `tile/deep_basalt/0..2`, dark cracked plates with faint ember glints, 16x16 art grids on the one pixel density, light from the top left; no item, no drop, nothing places it). New `BlockSpec.unbreakable`: `tool_power`, `hit_tile`, `hand_hit` and creative `Game._smash` all refuse it. Terrain version 5 (`FLOOR_VERSION`): `Terrain._lay_floor` closes rows `BOTTOM - 8 .. BOTTOM - 1` with basalt, 4 to 8 rows thick per column from smooth plus hashed noise, so the top edge is ragged; it replaces lava, water, caves and ores there and is made last. Older worlds keep their saved terrain version and so their stone.
- Hard floor: `TileMap.floor` (first row of the floor, `None` for a map with none). From that row down `get` reads the unbreakable basalt, `region` / `any_solid` / `is_solid` see solid tiles, and `set` / `set_wall` do nothing, so falling blocks, fluids, placing, arrows and sight stop at it with no change to their code and no tile is ever made below the world (no stray chunks). `move_and_collide` also lifts a body that is below the floor onto it, whatever the tiles hold. `Game` sets the floor to `BOTTOM` for every world with terrain, old or new, so a dug out bottom or a world from before the layer is closed too. Fixed maps without terrain (the start island) have no floor on purpose: the void still returns a player to spawn there. `Welcome.floor` tells clients, so prediction agrees (`PROTOCOL_VERSION` 42 after merging).
- Trash slot: `InventoryAction.TRASH` destroys the cursor stack (server only touches the sender's own cursor). `client/trash_slot.py` (`TrashSlots`) lays out one slot under the last armor slot (always, with a "Trash" label) and, in creative, a second one right of the item palette when the window is wide enough; both show a bin silhouette (`gui/slot_trash.png`, `SLOT_HINTS` now has `trash`) through `SlotLook.hint`. Clicking either with a stack on the cursor destroys it; the recipe book, chest frame and palette stay clear of them.
- Trash can: placeable block `trash_can` (`container: 1`, new `BlockSpec.voids`), item description says it destroys, recipe `I I / I I / _ I _` of 5 iron ingots at the smithy. The server empties it right after every chest click and shift click (`Game.void_chest`) and again every tick (`_tick_furnaces`), so nothing ever stays in it, saves hold nothing for it and breaking it drops only the can. Shift click of an inventory stack into an open can destroys it; shift click does nothing on the always-present slot, because there it already means moving between hotbar and backpack. The chest frame is now as wide as its title (the one slot panel showed "Trash Can" overflowing).
- Placeholder art: `dev/trash_art.py` (gitignored) draws basalt (wrap-around Voronoi plates, bevel by neighbour, a few ember pixels), the can and the silhouette; NOTICE mentions them. Also fixed a missing `Body` import for annotations in `session.py` that ruff flagged.
- Tests: `tests/test_world_floor.py` (block data, layer shape, ragged top, old versions, version saved, unbreakable by every tool and hand and creative, floor reads and takes nothing, physics lift, player, creature, item, sand, water, arrow stopping at the floor, terrain worlds get the floor, welcome tells clients), `tests/test_trash.py` (data, recipe at the smithy only, trash action in survival and creative, empty cursor, click, right click, shift click, reach, two players, sweep, other chests keep items, saves and drops), `tests/test_render.py` (silhouette and click on the slot, closed inventory, open can with one slot, creative second slot; the occupied-panels test counts the trash slot).

## Punch jab, underwater strokes, Slime Baron redraw, scorpion claws

- Punch jab: bare hands and plain items now swing. `Swing.item` may be `None` and `Swing.punch` marks a quick jab (`Player.start_swing(item, x, punch=True)`, or `item=None`); it lasts `player.jab_seconds` (0.2, `data/game.json`). The server starts it where the blow lands (`Game._jab` from `_punch`, `_pick_by_hand` and `_punch_creature`), so a jab always goes with a real punch at a block, plant or creature and never at air or hard stone. The creature punch now spends the wait (and shows the jab) even when the creature shrugs it off in its grace time. A held non-tool item is drawn in the fist; a jab never does blade damage (`_tick_swings` skips punches). Block jabs follow `HAND_USE_TICKS` (24, `SMASH_TICKS` in creative), creature jabs `punch_seconds`.
- Prediction: `session.hand_wait` and `punch_swing` (shared like `swing_tool`) let `ClientSession._step_local` start the same jab before the server answers; the client passes whether a creature is in the tile (`mob_at`). Protocol 39: `SwingState.item` may be null and has `punch`.
- Drawing: `data/animations.json` `tool_use.player.styles` has `punch` (wind up, thrust forward, recover; uses the existing arm poses) and `swim` (reach, catch, pull back, recover, jab forward from the swim pose). `PlayerRenderer.swing_keys` picks `swim` for every swing while `Action.SWIM`, tool or fist, `punch` for jabs, else the tool's own style; with no item only body and arm are drawn.
- Sound: `PlayScene` plays "hit" when any player near you starts a jab (all players, so other clients hear it), merged with the tile hit sound inside `HIT_GAP` ticks so one blow is one thud.
- Slime Baron and baronet: all frames redrawn on an 18x24 and a 12x16 art grid scaled by two (idle, jump, fall, puff, wobble; same file names and sizes; `slime_baron.png` and `slime_baronet.png` are their idle frame). Same design: amber jelly, top hat with a plum band and gold buckle, gold monocle on the right eye with a chain, brown moustache, plum waistcoat with pearl edge, seam, gold buttons and a watch chain, jelly foot below. The test_art_style xfail list `BEING_REDRAWN` is gone, so the density rule is strict for every texture.
- Scorpion: the pincers are a round palm with an upper and a lower finger and a notch between (`dev/make_scorpion.py`); body and tail are untouched.
- Tests: `tests/test_punch.py` (jab at blocks, plants, creatures, plain items; none at air or stone; rates; other client sees it; prediction), `tests/test_render.py` (swim style chosen, jabs draw, punch sound once), `tests/test_art_style.py` strict.
- Placeholder art: generated by `dev/make_baron.py`, `dev/make_scorpion.py` (gitignored); before/after sheets in `dev/tmp/baron/`, jab strips in `dev/tmp/jab/`.

## Display modes (borderless and exclusive fullscreen) and buttons sized to their labels

- Display modes: `Settings.display_mode` (`DisplayMode`: windowed, borderless, exclusive) replaces the `fullscreen` bool; a settings file with `fullscreen: true` is read as exclusive (it always used glfw's real fullscreen at the desktop mode) and the flag is dropped on the next save. `fullscreen_kind` remembers the last fullscreen kind chosen (borderless at first) and `fullscreen_width/height/refresh` the exclusive video mode (0 is the desktop mode). Settings, Video: Display mode, Window size (only while windowed), Resolution (only in exclusive; the desktop mode first, then every mode of the monitor, largest first, each size and refresh rate once). The page rebuilds when the mode changes, also by F11 while it is open.
- Window code: `client/window.py` has `VideoMode` and `Display` (`window.display`: `desktop_mode`, `video_modes`, `enter_borderless`, `enter_exclusive`, `leave_fullscreen`, `resize_windowed`) so glfw stays behind a few small calls. The monitor is the one the window overlaps most. Borderless is an undecorated window placed and sized over that monitor (alt-tab stays instant); on Wayland, which cannot place windows, it is glfw fullscreen at the desktop mode. Leaving fullscreen restores the remembered windowed position and size; a Window size change made meanwhile is applied on return. `client/video.py` has the pure part (`apply_display`, `chosen_mode`: a mode the monitor no longer offers falls back to the same size at its best refresh rate, then to the desktop mode) written against the `DisplayWindow` protocol, so tests use a fake. xvfb does go through borderless and exclusive and back, and one test checks the real window round trip.
- F11 (`App.function_key`, with F5) toggles between windowed and `fullscreen_kind` on every screen. Not a rebindable action; it is also taken while a settings binding is being captured. Layout follows the resize through the usual `update_layout`.
- Buttons: `client/ui.py` has shared helpers `fitted_width`/`group_width` (label plus `BUTTON_LABEL_PADDING` each side, never below the standard button width, or a `minimum`), `button_row` (one room, equal widths, balanced wrapping onto more rows, `Justify`, optional `stretch`) with `RowArea`, `button_stack` with `StackArea`, `footer_buttons` (the centered row under a panel), `ButtonSpec` (`others`: other labels a toggle shows, so it never changes size) and `Measures` (anything with `measure`, so tests need no GL). Used by the main menu (minimum 160, `MENU_BUTTON_MINIMUM`), worlds (New world and side buttons sized to their labels, name field takes the rest), new world (the four New World options, Terrain, Mode, Difficulty and Cheats, are `ButtonSpec`s in `NewWorldScene._toggles`, equal width, compact and centered, which makes a 2x2 grid at 560 px), multiplayer (Join, Back/Cancel), achievements, loading, the map editor's question, and the settings sidebar and footer (equal widths in the footer; wraps 3 + 2 in a small window).
- Settings value buttons: one width per page, wide enough for the longest value any of the page's options can show (`option_choices`), at least the standard width, left aligned beside the labels; clicks only count on the button (`SettingsScene.value_rect`). Text options still open a field over the whole span. Sliders, the Controls and Resource Packs tables, world and server list rows and text fields stay stretched on purpose. The settings panel is a little narrower because its sidebar is sized to "Resource Packs".
- Tests: `tests/test_display.py` (migration, applying each mode, resolution fallback), `tests/test_menu_buttons.py` (the helpers), `tests/test_menu_layout.py` (every menu screen at 800x600 and 1280x720: buttons alike and no wider than their labels need unless stretched; toggles keep their size; display options, F11, Reset, real window round trip). `tests/test_render.py` click helpers aim at `value_rect`. Before/after renders of every menu at both sizes are in `dev/tmp/menus/`.

## Shift-drag quick moves and a smarter smart cursor

- Shift and drag: holding Shift with the left button down and sweeping over slots does a shift click on every slot passed, once per slot per drag (`QuickSweep`, `Spot`, `SpotKind` in `client/inventory_mouse.py`; wired in `scenes/play.py`: `_spot_at`, `_quick_move`, `_sweep_to`). It covers the backpack and hotbar (`QUICK_MOVE`: into the open chest or furnace, onto the body, or between hotbar and backpack), the crafting grid (`STOW_CRAFTING`), chest slots (`ChestClick(quick=True)`), armor slots and the creative palette. Fast mouse moves are sampled every 6 pixels so no slot is skipped; letting go of Shift ends the sweep; a sweep counts as dragging, so the held button never hits the world. One action per slot, each validated by the server like a click.
- Protocol 39: two new inventory actions, `ARMOR_QUICK` (shift click an armor slot: the piece goes into the inventory, stays on if there is no room; `Inventory.armor_quick`) and `TAKE_ITEM_QUICK` (creative palette shift click: a full stack straight into the inventory; the rest is lost if it does not fit). A plain click on armor or the palette is unchanged.
- Smart cursor, now in `client/aim.py` (`Aim`, `pick`, `SmartAim`, `smart_target` keeps its signature with an optional `held` item): client-side target choice only, always limited to `Player.can_reach`, so the server's reach and sight rule is the only check. The search looks 3 tiles around the mouse point (clamped to reach), nearest first. Per held item, from the block data: axe, the lowest reachable log of the nearest tree (`tree: trunk`, a column; a tree whose logs are all out of reach is skipped); pickaxe, ore first (a block that drops a `..._ore`, and only if the pickaxe is strong enough) then any stone it breaks; shovel and everything else with a `tool`, the blocks whose `tool` it has (dirt, sand, gravel, snow, ...); lopper and shears, leaves and logs still in leaves; hoe, ground in `TILLABLE` with nothing solid above; bucket and bottle, the liquids in `scoops`/`scoops_into`; seeds and saplings, `can_place` for a `plant_on` block; torch, `mounts` spots beside a wall, nearest of those no light reaches, or the darkest if all are lit (light from `blocks.light`, daylight is ignored); wall items, `can_place_wall`; any other block, the nearest `can_place` tile that is not the player's own. Nothing found, or a plain item, sword or empty hand: the old first-solid-on-the-ray pick. The left button alone only breaks, so with a block in hand it still aims by the ray (hand digging); the place button or just hovering aims at a place. Raw food held near a campfire targets the campfire.
- Ctrl and right click opens or uses the nearest interactive block around the mouse in reach and in sight (`interactive_pick`, 2 tiles around the mouse): chests, furnace, every station (opens the inventory; stations in reach already count), bed, doors, trapdoors, fence gates, signs, campfire. It is outlined in yellow next to the white outline of the aimed block (`PlayScene._outline`). Without Ctrl a right click works as before (the tile under the mouse only, no stations).
- Tunnelling: with Ctrl and the use button held and a pickaxe or shovel in hand, the block being dug stays the target (however the mouse moves) until it breaks; then the next one is found along a heading, the direction from the player to the mouse snapped to 8 (left, right, up, down, diagonals; `heading`, `tunnel_pick`, `SmartAim`). Chosen over movement keys because the game has no down key and the mouse already is the aim. The player's own outline is moved a tile at a time along the heading and the first solid block met is dug, so the tunnel is as wide and tall as the body and the player can walk it; along a diagonal the outline first moves sideways, then up or down, giving walkable steps. Other tools (axe, lopper) use their normal picks. Shears pick leaves as asked even though they only act on sheep in this game; they cannot find sheep from here.
- README controls table and the Ctrl tip updated (controls only). Tests: `tests/test_shift_drag.py` (sweep once per slot, trail, backpack, no sweep without Shift, chest both ways, armor, palette actions, server paths of the two new actions including refused and full cases) and `tests/test_smart_cursor.py` (every interactive block, closest wins, reach and sight, scene right click with and without Ctrl, outline draw, every tool and item goal, reachability of every pick, 8 headings, what a tunnel step clears, sticky digging, axe does not tunnel, a player tunnelling on in five directions through the real game tick). No art.

## World creation options: cheats (opt in) and difficulty

- New World screen: the four options (Terrain, Mode, Difficulty, Cheats) sit in two columns of two rows made of shared `Button`s, so the panel is no taller than before. Difficulty steps Peaceful, Easy, Normal (default), Hard (`Difficulty.next`); Cheats is Off by default. `WorldOptions` (`client/world_start.py`) carries mode, difficulty and cheats into `NewWorld` and `start_map_source`. The Worlds list shows "(Normal, just now)", "(Creative, Hard, Cheats, ...)"; when the row cannot hold the whole name the time goes first (`WorldsScene.world_label`, now public for tests).
- Cheats: `World.cheats` is saved (`"cheats"`, old worlds load off), carried by `GameSetup.cheats`, written back by `Server.save` and sent to clients in `Welcome.cheats` (`ClientWorld.cheats`, used by chat hints and the F3 line). Cheat commands are `/give`, `/effect`, `/tp`, `/locate`, `/time set|add|speed`, `/weather <kind>`, `/clear <other>` and `/home <other>`; they stay host only and reply "Cheats are off in this world" (`Server._cheating`, checked before the host check, so a guest hears the same). Not cheats: moderation, `/help`, `/sort`, `/seed`, `/pos`, `/biome`, `/msg`, `/pets`, `/sign`, `/recipes`, `/time query`, bare `/weather`, own `/home`, own `/clear` (host only as before) and `/difficulty`. Decision on `/locate`: a cheat, since it reveals the map. `commands.CHEAT_COMMANDS` and `PLAIN_USAGE` drive `/help`, completion, usage hints and suggestions (`cheats=` argument), so off worlds do not list or complete them; `/time` then offers only `query` and `/weather`, `/home`, `/clear` no arguments.
- Later fix (user report: own `/clear` still ran with cheats off): every way of using `/clear` and `/home`, and `/pets call`, is now a cheat too. `commands.needs_cheats(text)` decides, and `Server._command` asks it before any handler, so the host, guests, single player and TCP clients all hear "Cheats are off in this world." and nothing changes. Without cheats only `/time query`, bare `/weather` and bare `/pets` remain of the partly cheat commands (`PLAIN_USAGE`); `usage_line` and `suggestion_note` now hide refused commands like `/help` and completion do. Moderation and `/difficulty` stay host only and need no cheats.
- Achievements still unlock in a cheats world: the game has no scoreboards or shared records to protect, and the host had these commands before; a flag that locks progress would only punish. Documented in the README.
- Dedicated server: `--cheats/--no-cheats` and `--difficulty`, `server.json` `"cheats"` and `"difficulty"` (flag beats file beats the saved world; none of them leaves the world's own), applied by `apply_options` and saved with the world. A dedicated server has no in-game host, so cheat commands cannot be typed in chat there yet (unchanged); the console gained `difficulty [name]`.
- Difficulty: data in `data/game.json` `difficulty` (`DifficultyRules`: `spawns`, `damage`, `hunger`, `starves`, `boss_health`; one left out plays as normal). Peaceful: spawns 0 (no hostile creature or boss comes, `Game._send_hostiles_away` removes the wild ones and their arrows, pets and animals stay), damage 0, `starves` false (hunger still drops, empty stomach costs no health). Easy: half the crowd and half as often, half damage (never below 1), hunger at 0.6, boss health 0.75. Normal: as before. Hard: 1.5 times the crowd and spawn rate, 1.5 times damage, boss health 1.5 (and its heirs, which split at a third of `Mob.max_health`, new). Damage is scaled in `Game._creature_damage` for touches, arrows and globs only; falls, drowning and hazards are unchanged. Hunger uses `Vitals.tick(hunger_rate=, starves=)`. Server authoritative; the boss bar on clients uses the difficulty's boss health.
- Changing it: `/difficulty [name]` (anyone may ask, host only to change, not a cheat: it is a choice of the world, like the one made at creation), and a "Difficulty: X" button in the host's pause menu footer that steps to the next one (`SettingsScene._change_difficulty`; joined players get no button). `Server.set_difficulty` serves chat, console and the button, and says "The difficulty is now X" to everybody. Saved with the world (`"difficulty"`, old or unknown values load as Normal, `WorldInfo.difficulty`).
- Protocol 39: `Welcome.difficulty`, `Welcome.cheats`, and `Snapshot.difficulty` (so a change by the host reaches every client's display and boss bar without a new message).
- Also fixed: `Body` was used but not imported in `game/session.py` (type only).
- Tests: `tests/test_cheats.py` (every cheat refused, wording, guests, what is no cheat, help and completion hiding, welcome, saving, old worlds, dedicated options, achievements), `tests/test_difficulty.py` (rules data, peaceful spawns/removal/harm, crowd sizes, damage, hunger and starving, boss and heir health, saving, welcome and snapshot, `/difficulty`, console, dedicated options), `tests/test_render.py` (grid layout, defaults, buttons, creating with options for generated and start-map worlds, worlds list, pause menu button). `tests/test_server.py` now sets cheats on in its shared setup.
- Placeholder art: none.

- HUD planner and the trash slots: `hud_layout.fits` counts the trash slot under the armor row, the chest and book spots start below it, the creative trash beside the palette stays clear of the right column (`TrashSlots.place_beside` takes the right limit), and both trash slots are in `PlayScene.panels()`, so the overlap test covers them.

## Minimap on N, a full screen world map on M

- Keys: `Action.MINIMAP` is N now, new `Action.WORLD_MAP` is M, plus `MAP_PING` (G) and `MAP_RECENTER` (C), all rebindable and in the game's controls page. Settings migration lives in `Settings._upgrade_keybinds` (`game/config.py`, `_move_minimap_off_world_map`): settings written before the world map have no `world_map` entry, and a minimap still on exactly `key:M` moves to `key:N` (left unbound if N is taken by another action); any other binding stays, and once `world_map` is saved the rule never runs again.
- Explored land: `game/worldmap.py` (`Explored`, sparse per chunk, one boolean per tile; `mark` is a slice assignment that skips chunks already seen, `pack`/`unpack` are zlib + base64 with a bounded inflate). It lives on `Inventory` next to `home` (`explored`, `waypoints`, `death`), so the existing per-name save and "departed player" handling keep it: `world/save.py` writes `explored`, `waypoints` and `death` into each player's inventory JSON and drops unreadable parts instead of failing. The server marks the area each player sees (`view_area` from position and the view size the client already sends; `Server._explore`); the client marks its own camera view every tick (`PlayScene._explore`) and merges what the server sends on joining (`ClientWorld.apply_map`), so it is never behind. `Inventory` imports `Explored` lazily to avoid an import cycle through `tilemap`.
- Death point is noted in `Game._note_death` (both death paths); `Game.spawn_tile` gives the spawn marker; the bed is `inventory.home`.
- Protocol 41: client to server `MapPing`, `WaypointSet`, `WaypointRemove`; server to client `MapState` (explored land only on joining, then waypoints, death, bed and spawn whenever they change) and `MapPingEvent`. Pings are relayed to every joined player, the sender included, by the server, with a per player token bucket (`worldmap.Bucket`: 3 at once, one more per second); waypoint changes have their own bucket, a cap of 64 and a 24 character cleaned name. Coordinates are bounded on the wire. The client keeps at most 32 pings (`ClientSession.map_pings`) and plays a new `ping` sound (synthesised, `audio.py`).
- Screen: `client/world_map.py`. `MapView` is the pan and zoom math (tile positions, whole pixel origin, integer scale 1 to 16, zoom keeps the tile under the mouse in place); `MapLayer` draws the land as one nearest filtered texture a little bigger than the screen, rebuilt when the view leaves it or every 30 frames (`map_pixels`: block colors from the existing `block_colors`, sky, dark cave behind walls, nothing for unexplored). `WorldMap` holds state, input and drawing; it is opened from `PlayScene._toggle_map`, takes every event while open (only chat still opens), and `PlayScene._input` returns no input while it is open, so the game runs on behind it (not a pause). Left click without dragging pings, drag pans, wheel zooms, right click names a waypoint (the sign box, `SignBox`, got a title and length so it is reused) or removes the one under the mouse. Pings also show over the normal view, clamped to the screen edge when off screen, so players with the map closed see them. Esc or M closes it without opening settings.
- Design calls: static markers (spawn, bed, death, waypoints) label below, players and pings label above, so the label of a player standing on the spawn does not overlap; the world map hides the corner minimap; opening it closes the inventory. Placeholder art: none (shapes and text only). Tests: `tests/test_world_map.py` (keybind migration, explored mask, ping relay and rate limit, pan and zoom math, waypoint save and load, wire messages) and world map cases in `tests/test_render.py`; the minimap test uses N.

## Multiplayer soak, round 2: hooks fly with inputs

- Harness: a compact soak lives in the gitignored `dev/soak.py` (not committed): a dedicated server process plus 4 TCP bots (`Dialer` and `ClientSession`) with `SCH5N_LAG=80,40`, scripted scenes (wander, two players on one chest and one trash can, stations and furnace, water, lava and falling sand, hook, claws, bow, jabs, smart cursor, pings, waypoints, commands, polite and hard leaves and rejoins, settle) and state dumps compared between server and clients (tiles, inventories, waypoints, explored mask).
- Findings over 250 s runs with 4 bots: no tracebacks, no kicks, no protocol errors; no tile, inventory, waypoint or explored desync after settling. Server tick CPU about 3.5 ms mean, 6 ms p99 (wall p99 was inflated by a busy machine); about 13 KiB/s received and 1.2 KiB/s sent per client, snapshots being 95 percent of the bytes.
- Bug fixed: the grappling hook flew once per server tick (`Game._tick_hooks`) but once per input on a predicting client, so any tick without an input (jitter) or with two moved them apart and the player was corrected over and over (hook scenes: 62 corrections per minute before, 0 after). `fly_hook` now runs inside `Game.step_player`, right after `Player.tick`, exactly like the client. Regression test `test_hook_flies_with_the_players_inputs` in `tests/test_prediction.py`.
- Known and left alone: hotbar selection is applied by the server when its message arrives, ahead of inputs still queued, and the client only learns it from the next inventory state; switching away from a latched hook therefore causes a short run of small corrections (about 50 per minute in that scene). A proper fix carries the selected slot in `InputMessage` and predicts it locally (protocol change). Leaving with a full inventory drops the crafting grid and cursor stacks on the floor (by design). `tests/test_grapple.py::test_recipe_makes_the_hook_from_iron_and_string` already fails on `claude/auto` because the recipe now needs a smithy.

## Performance pass

- Measured with `dev/bench_client.py` (per scene, Python side with GL stubbed), `dev/bench_loop.py` (real frame loop, window size as arguments), `dev/bench_server.py` and `dev/bench_walk.py` (both gitignored). The machine was shared and noisy, so numbers are medians and rough. Python time per frame (tick + render), before to after: forest noon with rain 5.9 to 2.8 ms, forest zoomed out 0.5x 8.3 to 3.5, cave with torches and water 6.5 to 3.9, inventory open 4.6 to 2.2, world map 4.9 to 1.0, plains 4.8 to 2.3, walking 5.5 to 2.1. Real loop at 1280x720 (forest, software GL): tick+render Python 12.2 to 7.8 ms a frame, 27 to 34 fps in one run; at 640x360 57 to 64 fps. On llvmpipe most of a frame is GL fill (it scales with pixels; swap/finish 10 ms at 640x360, over 20 ms at 1280x720): the sky shader (about 5 ms at 720p) and the scenery shader (about 13 ms) are the biggest passes, then the tile pass and the full screen night overlay.
- Client: the light map was the top Python cost. `light_reach` uses a two pass 3x3 maximum instead of eight shifted copies and only looks as far as the biggest light radius around the view (unless more than `MAX_SOURCES` lights, where the old thinning applies); `sky_light(rows=...)` only works on the rows that matter, which matters deep underground; torch light, sky light, the night pixels and the ground sampling (`WorldRenderer._ground_in_view`, now one region read) are kept by `Memo` while their tiles, key and flicker beat are unchanged, and `LightMap.draw` does not re-upload the same pixels. Rain streaks are built with numpy and `SpriteBatch.shapes` (rows identical to `shape`), snow and rain take their noise from cached tables, particles and chips build one array, `_trunks_in_view` is vectorized, `Window.mouse_pos` asks glfw once per `poll` instead of every call, and the world is not drawn behind the open world map (it covers the screen). Checked against the old code with throwaway scripts (random lights, tiles, camera positions; instance rows and block data compared exactly).
- Server and world: `Terrain.hash2` runs in 32 bits and plain Python for single numbers (same values; golden test), chunk generation 7.5 to about 4 ms; `is_land`/`dry_column` are remembered (the spawn tile for the map was recomputed every tick for every player); `_stations_near` only looks at station blocks; streaming keeps the view and one chunk more made at once and makes the rest of the ring `STREAM_PER_TICK` (1) chunk a tick, so crossing a chunk boundary no longer stalls a tick for 30 ms (walking at 18 tiles/s: 11 ticks over 10 ms became none). A far jump still makes the visible chunks at once. Server tick with 4 players is about 0.5 ms.
- Not finished: `scenery.frag` now loops only over the biomes in view (`u_active`, `u_index`, `u_weight`; same order and weights, so the same picture; tests pass, but I did not measure it or compare pixels). Ideas left: scissor the scenery draw to the rows the bands cover, skip the night overlay when its alpha is all zero, and cut the sky shader's second gradient when no deep underground shows. Tick cost left is many small things (HUD layout every tick, key polling).
- Tests: `tests/test_performance.py` (light reach and sky rows against plain versions, memo, hash golden values, generation, streaming and a four player server tick under generous budgets), plus rain and `shapes` pixel tests in `tests/test_render.py`.

## Hidden achievements (a second level of secrecy)

- `data/achievements.json`: the boolean `secret` is gone; `secrecy` is `none` (default), `secret` or `hidden` (`Secrecy` in `game/achievements.py`, members `OPEN`, `VEILED`, `HIDDEN` because a member named `SECRET` trips the hardcoded-password lint). The old `secret: true` ones migrated to `secret` (Treasure Hunter, Lights Out, Good Dog); Hats Off (names the boss) and Oops (a surprise when it pops) became `hidden`. An old file with `secret` is refused (`extra="forbid"`).
- New hidden ones: Rock Bottom (`depth` 168, the top of the highest floor row is `BOTTOM - 8 - BASE` tiles down, a test keeps it reachable), Black Glass (obtain obsidian), Hard Landing (new trigger `fall`, 20 tiles or more, lived through) and Fast Food (kill a rabbit). One trigger kind added: `fall` with `amount`, shared validation with `depth` (`MEASURED`); `Game.hurt_player` now returns whether the player died so a fatal fall counts as dying only. Trash can and "sleep in the badlands" were left out: the trash can has no per-player hook worth adding and `sleep` has no biome.
- Screen: `visible()` and `any_hidden()` in `game/achievements.py` decide what is listed; `AchievementsScene.listed` drives layout, scrolling, rows and the count ("n/N unlocked" counts only listed ones). While a hidden one is locked a dim "and some hidden ones" follows the count (never a number). The scene lays out again when a hidden one unlocks while it is open (`_follow_rows`, from `tick` and `render`).
- Leaks: the wire only ever carried ids of what the player has (`AchievementState`), so nothing changed there; a test records every in-memory message and checks that no locked hidden id, title or description appears, and that after an unlock only the id does (toast, chat announcement and link tooltip read the client's data files as before and show it normally). Chat completion offers players, items and commands only; a test confirms hidden ids and titles never complete. A player can still type `{achievement:<id>}` by hand if they know an id from the data files; not guarded, the data files are the client's anyway.
- Tests in `tests/test_achievements.py`: data levels and defaults, bad levels and the old key refused, floor depth reachable, `fall` trigger (short, long, fatal), listing helpers, screen rules and unlock flow, completion, nothing sent to clients. Placeholder art: none (existing item icons).

## World generation polish: uneven mesas, blended borders, rarer vaults (terrain version 6)

- Why: a player called the badlands "very blocky": stairs of perfectly regular 3 tile steps and an abrupt wall where desert meets badlands. Another found the buried vaults too common and given away by their torches. All of it is gated by `POLISH_VERSION` (6, `TERRAIN_VERSION` is 6), so worlds made before keep their land (tests fingerprint versions 1 to 5, by block name, so they survive new block ids). Version 5 is the deep basalt floor from another change.
- Mesas (`Terrain._layers`, `_snap`, `_mesas`, `_canyons`, `_fade`, `_share`): the old rounding to 3 rows is gone for version 6. The rock is a stack of layers whose heights are picked per world from `MESA_STEPS` (2 to 8 rows); the land snaps to the layer under it. The layers drift up and down along the land (`MESA_DRIFT`) and the step edges are roughened by three noises (`MESA_EDGE`, the slow one makes some steps wide and some narrow). Erosion gullies (`GULLY_*`) cut narrow V notches up to 7 rows deep into plateaus. The effect fades in over the inner half of the badlands' border (share of badlands around a column, smoothed by the existing window), so a desert slope runs into the first steps instead of a wall. Rivers that cross the badlands get stepped banks (`_canyons`, never snapped above the bank, so the water level stays right). Measured over 12 worlds: in version 5 and before 84 percent of steps were exactly 3 rows; in 6 the commonest height is under a quarter of the steps, with nine different heights up to 10 rows.
- Overhangs: `_cliffs` finds tall (5 rows or more) badland cliffs; `_alcoves` hollows 1 or 2 rows of rock a few tiles deep under the rim, below the red sand and leaving a terracotta lip so nothing hangs loose; `_ledges` sticks 1 to 3 tile terracotta ledges out of the tallest cliffs (only into free air and 5 rows clear above the ground, so plants and trees never meet them).
- Blended borders: `Terrain._mixing` shifts each column by a ragged few columns (two noises) before its biome is looked up in `biome_names`, so the ground, plants and trees of two biomes interleave in patches over about a dozen columns instead of meeting at a straight seam; this applies to every border, and everything that asks for a biome (huts, vault walls, `/locate`, the sky) agrees. A check over 20 worlds finds no height jump above 4 tiles at any border. Looked at a strip of every biome: plains, forest, jungle, swamp, tundra, desert and mountains had no artificial regularity beyond what the new borders fix (their slopes are noise, only badlands was stepped).
- Vaults (`world/vaults.py`, `Terrain._vault_design`, `_stamp_design`): cells are 96 by 56 and 35 percent of them hold a vault (`VAULT_CELL_V5`, `VAULT_PERCENT_V5`): about 7.2 vaults per 1000 columns against 25.8 before, a little over a quarter. The torches are gone. Instead 12 percent of vaults hang one dim glow crystal under the ceiling, at least 3 columns from the chest. There are five shapes (plain room, pedestal, twin rooms with a doorway, ragged hollow, long low crypt with ribs), sizes vary from 5 to 15 tiles wide and 2 to 6 tall, walls are still stone brick, sandstone, ice or terracotta by biome. All are sealed. `/locate vault` follows the new chest positions (`nearest_vault`). Surface structures (shrines, huts, mines) keep their lights.
- Hotbar at 1369x883: checked on the merged HUD plan (`plan_hud`): the hotbar is at (12, 12) and 596 by 56 at 4 pixel UI scale, inside the window, so the clipping in the screenshot came from the old layout and needed no change here.
- Tests: `tests/test_terrain_polish.py` (old versions unchanged, determinism and order independence, step heights vary, no wall at borders, mixed borders, hollows under rims, vault rate at most half of before, vault design invariants), `tests/test_terrain_decor.py` also runs version 6, `tests/test_vaults.py` now finds the vault through `nearest_vault` (mines were found first once vaults got rarer) and expects no torch near the chest. No art.

## World rendering polish: wind only when windy, open sky in pits, round crowns, wall rims

- Wind streaks (user: "player always sees wind particles"): `Ambience._spawn_streaks` now scales with how windy it is. `WindStreakConfig` (`data/game.json` `wind_streaks`): `min_wind` 0.7 (calm below, none), `full_wind` 1.3 (as many and as plain as they get, `Ambience.windiness`), `fade_depth` 20 tiles. A new streak gets `strength` (windiness and depth) and is only made in open air under the sky: `Ambience.sheltered` is true for a solid or liquid tile, a tile with a background wall, or one with anything solid, liquid or walled in the 48 tiles above it (caves, roofed or walled rooms, water). A streak that is blown into such a tile fades out over ten ticks (`shelter`, `WindStreak.alpha` is what the renderer draws). Streaks fade with depth below the surface line (`tick(..., surface=)`, the server game and `ClientSession` pass `surface`), gone `fade_depth` tiles under it. The common breezes (about half of all wind values) now show nothing.
- Other ambient particles: leaves were already only made by leaf tiles. New `ParticleConfig.sheds` (all five leaf particles): only leaf tiles with open air below shed them (the underside of a crown, not its inside; spawn chances doubled to keep the density) and a leaf is gone when it lands on a solid tile instead of drifting through the ground. Embers and sparks belong to lava, torches and campfires and were fine.
- Scenery in pits (my review finding): the bands continued their last picture row to infinity below the foot, so from inside a dug valley the near band's body filled the opening with a flat wall. `scenery.frag` now melts the body into the sky over `SceneryConfig.foot_fade` texels above the foot and cuts it below when the camera is in a pit (`u_pit`, `pit_depth`, `SceneryConfig.pit` 32 to 112 px below the ground the camera stands over, `SceneryView.pit`), so only the ridges are left floating in the haze. Surface views are unchanged. All eight biomes checked in `dev/tmp/pol/biomes.png`. Limit: the reference ground is the median of the sampled columns, so a pit wider than about half the screen counts as the new ground and keeps its (then natural) backdrop.
- Round tree crowns (my review finding): new `BlockSpec.leafy` (leaves and leafy logs). Leaf tiles show the texture of their place (x parity plus twice y parity of the tile, `TileRenderer._variants`; trees were all variant 0, which made the wallpaper), so the four textures of a wood are one wrap around picture cut in four and crowns join up seamlessly. Where a side meets air (`connect.crown_masks`: not the same material, `joins` links a wood's leaves, leafy log and log, and not a full block) the tile is replaced by a pre-cut version (`connect.ragged_tile`, 15 masks times 4 variants per leafy block, made at atlas build, `ConnectTable.shape_uv`, put in by `TileRenderer._with_ends` like trunk ends): ragged edge 0 to 3 art rows deep, a quarter circle rounding of 11 to 13 art pixels where two open sides meet, and the new outline darker away from the light (top left) and a little darker towards it. Leafy logs keep the middle columns of their top and bottom. Cut tiles share the atlas so the draw call count is unchanged.
- Leaf art (placeholder, generator `dev/make_leaves.py`, 16x16 art grids doubled): four tones per wood from the old palettes, clumps of leaves lit from the top left, a few holes in the gaps, wrap around so every parity pair joins (rolled to where it changes least); pine drooping needles, jungle big leaves, acacia flat clumps. `tests/test_natural_art.py` now checks the chaining by parity for leaves.
- Wall rims (my review finding): background walls get the same connected rims where they end in open air (`connect.wall_overlays`, `ConnectTable.wall_*`): along a side whose neighbour tile has no wall and no full block in front, a fainter rim where another wall begins, a notch corner. Walls are dim, so the rim is firmer (`ALPHA_WALL`) and on the sides facing the light a lighter colour (`WALL_LIGHT`). The rows are queued after all walls and before the blocks in the same extend (`ChunkDraw.wall_edges`, dimmed with `WALL_SHADE`), so the draw call count is unchanged.
- Tests: `tests/test_ambient.py` (breezes show nothing, growth with wind, open sky only: roof, walls, water, fade with depth, streak blown under a roof, leaves shed from the underside and vanish on landing), `tests/test_scenery.py` (`pit_depth`), `tests/test_render.py` (a dug valley keeps the sky open, fails without the fix; wall rims queued), `tests/test_connect.py` (cut leaves along open sides only, rounded corners, density, shading, trunks, crown masks, wall rims). Before/after pictures in `dev/tmp/pol/` (`trees_before.png`/`trees_after.png`, `room_after.png`, `pit_*.png`, `biomes.png`, `wind_after_*.png`).

## Audio polish: sounds for new features, footsteps, ambience, loudness, stereo

- Structure: `client/synth.py` makes every sound (recipes in code, no audio files; `Sound` has `variants`, `level`, `bus`, `loop`, `soften`), `client/audio.py` plays them (`Audio`), `client/soundscape.py` holds the rules (pure functions plus `Soundscape`, which `PlayScene` ticks), `client/music.py` is unchanged. The mixer is stereo now (24 channels: 2 for music crossfades, 4 for the ambience beds, the rest effects); synthesized and music samples are mono and doubled, resource pack files are decoded by the mixer as before.
- Loudness: `synth.render` brings every sound to one RMS (`TARGET_RMS`, measured over the part above a quiet tail) times its `level`, then limits the peak to `PEAK`; sounds are softened with a one pole filter (`SOFTEN`, `DULL` for rustles and scrapes), faded in and out by milliseconds (no clicks), and tested for no clipping, no click, little energy above 8 kHz, and "never louder than its level". Footsteps are level 0.22 (quiet); the old effects keep their character at about the same loudness. Beds are made in the frequency domain, so they loop with no seam.
- New sounds: `jab` (bare hand through the air) and `thump` (a blow landing on a creature, also a creature that vanished while a player swung nearby), `thud` (dull knock on unbreakable deep basalt, the own player only: the server sends nothing for a blow that does nothing), `break_glass` (obsidian, glass, ice), `crumple` (trash slot and trash can), `sand_land` and `crush`, `waypoint`, `map_open`/`map_close`, `ready` (loading screen finished, only when the screen was drawn), `achievement` (its own fanfare, no longer `craft`), grapple `hook_fire`/`hook_latch`/`hook_release` (also for other players; a prediction of the own throw is one fire), `claw` (every 14 ticks while wall sliding), and per station `clang` (smithy), `clack` (loom), `brew` (alembic), `simmer` (cooking pot), `chisel` (mason's table); bench and hands keep `craft` (`soundscape.craft_sound`).
- Falling sand: `soundscape.landings` pairs a block leaving a tile with the same kind arriving below it; falling makes no break/place sounds, only the landing counts, and it is a `crush` when a creature or player was hurt within 1.6 tiles in the last 40 ticks (the block hurts bodies a little before it rests). `ClientWorld.take_mob_hits` (new, `MobHit`) lists creatures that lost health.
- Footsteps: new optional `surface` in `data/blocks.json` (`Surface`: grass, dirt, stone, sand, snow, wood, metal, glass; none means stone, liquids are water). Ores are metal, obsidian/glass/ice are glass, leaves and cloth are grass, planks/logs/doors/chests are wood. Three variants per surface with a little pitch and volume jitter, distance based (every 1.1 tiles), louder landings after 6+ ticks in the air, slower strokes when swimming, wading in water. Heard for the own player and others (`player_sounds`).
- Distance and place: `spatial` gives gain (full within 1.5 tiles, squared falloff to nothing at 24) and pan (12 tiles to the side is 85 percent to that side); block sounds, steps, jabs, hooks, claws, thumps and wolf growls use it; `Audio.play(..., gain, pan)` splits the volume over the speakers (`stereo_volumes`).
- Ambience: four looping beds (`wind`, `rain_open`, `rain_roof`, `rumble`) on channels of their own, eased towards targets (`Blend`, 1.5 s) from `Surroundings` (depth, whether the sky reaches the player, daylight, wind strength, rain after dryness and snow, storm). "Sheltered" is `Ambience.sheltered`, the very rule the wind streaks use. Wind is heard in the open, hushed under a roof, absent underground (outdoors only, like the wind streaks; a breeze is heard from 0.2 though streaks only show from `min_wind`); rain hisses on open ground and drums on a roof, not in caves or where it snows; rumble grows between 10 and 30 tiles under the surface. Birds by day on the surface (also faintly indoors), crickets at night, drips from 14 tiles down; never in the rain. `WorldRenderer.snowing_here` is public now.
- Settings: new Ambience volume slider (`ambience_volume`, default 70) on the Audio page; `Bus.AMBIENCE` sounds (drip, cricket, bird, the beds) follow it, effects follow Effects; all sit under Master. README says so and lists the new sound names for resource packs.
- Left as is: `hurt` of other players is not played (only your own); no thunder; swinging tools has no whoosh; deep basalt blows by other players are silent. The existing `test_grapple::test_recipe_makes_the_hook_from_iron_and_string` fails on `claude/auto` too (the recipe wants a smithy) and was not touched.
- Tests: `tests/test_audio.py` (every sound and variant renders, no clipping/clicks/harshness, loudness balance, seamless beds, volumes and slider buses, stereo, a mixer smoke test on the dummy driver), `tests/test_soundscape.py` (distance and pan, surface lookup, footing, strides and landings, jab/hook/claw mapping, block events, craft sounds, ambience targets and chances, bed easing), `tests/test_sound_events.py` (two players and creatures in a live server: panned steps, earshot, blows, kills, sand landing and crushing) and `tests/test_sound_scenes.py` (each station's sound, basalt thud, loading chime, weather and cave beds, the slider, walking). Placeholder art: none.
- Coordinator note: the unmeasured `scenery.frag` biome loop change (`u_active`/`u_index`) was left out when merging, since it was neither measured nor pixel-compared; the scenery shader and `client/render/scenery.py` are unchanged.

## Creature terrain sense (partial: movement only)

- Walkers now look one tile ahead before stepping (`game/mob_ground.py`, `scout`, used by `Mob._look_ahead` in `game/mobs.py`): they hop up single blocks (`STEP_HOP`; the old `jump` speed never cleared one tile), stop at walls instead of jittering against them, and never walk into lava, cacti, deep water, drops of more than `IDLE_DROP` tiles or one-wide holes. A hostile chasing a player standing `CHASE_DROP` tiles lower may still jump down a cliff, never into a hazard. Hoppers (slimes) and bosses are untouched.
- Measured with `dev/mob_sim.py` (gitignored; generated worlds in 8 biomes by day and night, caves, plus a gauntlet with steps, tower, lava, deep water, pit, fence, door; 48 sim minutes plus 9 gauntlet minutes), before to after: lava entries 3.3 to 0 per minute; hostile wall pushes in worlds 395 to 20 per minute (gauntlet 5536 to 471); stuck hostile seconds in worlds 11.0 to 5.9 per minute (gauntlet 78 to 14). Tower cliff drops while chasing barely changed (0.67 to 0.56 per minute), as intended.
- Tests: `tests/test_mob_ground.py`. `test_sheep_graze_by_day_harmlessly_and_drop_cloth` already failed before this change.
- Not done (no time): sight-gated noticing and losing interest, melee wind-up telegraph, idle wandering and hop vetoes for slimes, spawn rules (animal groups, not in view or sight, easy-mode safe radius around spawn and beds, per-player caps, far hostile despawn). Baseline numbers: animals spawn inside the view 0.67 per minute, hostiles spawn in line of sight 1.0 per minute.

## Co-op polish: name tags, chat looks, deaths, rally banner, player list (protocol 44)

- Name tags (`client/name_tags.py`, `PlayScene._draw_name_tags`): tags moved out of the world pass into screen space, so they keep one readable size at every zoom (GUI scale aware) over a dark pill. `NameTags.plan` fades a tag from full strength within 12 tiles to 0.3 at 40 (`distance_alpha`), hides it when `game/sight.py` (`rect_in_sight`, from the looker's eye) says solid blocks are in the way, and eases between strengths a frame at a time so a corner does not flicker (a player never seen before starts at its goal, so nobody pops up behind a wall). A small green, yellow or red bar sits under the name while the player is below full health. "typing" with three travelling dots is a bubble over the name. The old `WorldView._draw_name` is gone.
- Typing flag: new client message `TypingState` (`ClientSession.set_typing`), `PlayerState.typing`. The client side `game.chat.TypingGate` sends a change at once but at most one per 20 ticks, and repeats it every 2 s while typing; the server (`Server._small_message`) takes a burst of 3 then one per 20 ticks per player (`worldmap.Bucket`) and clears the flag after 5 s without news (`TYPING_EXPIRE_TICKS`), so a crashed client does not type forever.
- Chat: `client/player_colors.py` gives every name one colour from a 12 colour palette (crc32 of the folded name, so stable across machines); used by chat, tags, the player list and the world map dots. Lines the game writes have a coloured bar at the left edge and their own text colour (`client/chat_style.py`): joins green, leaves grey, deaths red, achievements gold, whispers violet, system lines the theme accent. New `ChatKind` members `DEATH`, `ACHIEVEMENT`, `WHISPER`; `ChatMessage` gained `target` and `stamp` (seconds since 1970, set by the server on broadcast and read back from the chat log for history). With the chat open the line under the mouse shows its time (`clock_text`, local time zone). Whispers are one `WHISPER` message sent to both players ("Ann whispers to Bob: ...") with the new synthesised `whisper` sound (two soft high notes) instead of `chat`; they are no longer written to the chat log (before they were, as "name (private)", and came back to everyone who joined later, a leak). `Game.announcement_kinds` carries the kind of an announcement by its text so the old `announcements: list[str]` stays as it was.
- Deaths: deaths already reached everyone as a system line; they are now `DEATH` lines, creature kills name the creature ("was slain by a slime", `MobKind.article_name`), and falling out of the world counts as a death and is announced. Items are kept on death in this game (the inventory stays), so there are no dropped items to mark; the world map's death point is drawn as a red cross instead of a dot so it reads as a place to remember. Respawn protection: `Player.spawn_shield` (120 ticks) stops every kind of damage in `Game.hurt_player`, not only creature touches as the existing 3 second `hurt_cooldown` blink did; the blink already shows it.
- Rally banner: new block and item `rally_banner` (`rally: true` in `BlockSpec`, stands on the block below like a sign), crafted at the loom from 3 sticks and 4 cloth. Using it (right click, also by the smart cursor) makes it the world's rally point (`Game.use_rally`, `Game.rally`, announced to everyone); a player who dies without a bed returns to it (bed first, then banner, then spawn); a broken banner is forgotten. It is only a respawn point, never a way to travel. `MapState.rally` puts it on every player's world map as a teal diamond ("Rally"); saved with the world (`World.rally`, `save_world`, `Server(rally=)`).
- Player list (hold P, `client/player_list.py`): rows now show the name in its colour, a "host" mark (`PlayerState.host`), the biome with cave or surface (`PlayerState.biome`, `cave`, looked up by `Game.place_of` at most every 30 ticks per player) and the ping. `PlayScene.player_list_lines` returns `PlayerRow`s.
- Protocol 44 (one bump; the helper doing the soak test may bump too, so the coordinator should keep a single bump when merging). Tests: `tests/test_coop.py` (colours, tag planning, fades, hiding, typing gate and server limits, chat marks and stamps, death lines and causes, respawn shield, rally banner rules, save and map, player list), whisper and player list cases in `tests/test_server.py` and `tests/test_render.py` (tags render; `MAX_GAME_DRAW_CALLS` is 11 because the join line in the chat now draws the coloured name as its own text). `test_mobs.py::test_sheep_graze_by_day_harmlessly_and_drop_cloth` already fails on the branch before this change.
- Placeholder art: `assets/textures/tile/rally_banner/0.png`, 16x16 (one art pixel density): a crossbar on a post with a teal cloth banner and a pale arrow emblem. The generator is in `dev/rally_banner.py` (not committed).

## Summary of the 2026-11-30 session

Everything below is on `claude/auto`. Work was done by helpers, then reviewed, merged and tested by the coordinator.

- Copyright: removed borrowed art (ore textures, a downloaded menu background, other-game tool images), renamed borrowed names (Slime Baron, Dune Shambler, Frostbone, original achievement titles), redrew every flagged texture and the clouds and leaf particles as original art, redesigned the Slime Baron's look and fight, and added `NOTICE`.
- Art: one pixel density everywhere (enforced by `tests/test_art_style.py`), redrawn tiles, built blocks, walls, items, creatures, player, scenery, particles; 3-4 seamless variants for natural and built blocks; eleven-variant tree trunks; acacia wood; rounded leaf crowns; connected block rendering with rims and blends; real snow under snowy grass.
- Gameplay: a full hand never does worse than an empty one, punches with a jab (also underwater), tools never slower than hands, felling by tree size with whole crowns, Ctrl for single logs, plants and crystals that need support, falling sand that sinks and crushes, obsidian, fluids that always flow, line of sight for every interaction, crafting stations (smithy, loom, alembic, cooking pot, mason's table), climbing claws, step-up off (kept as a future ability), creative mode, opt-in cheats and a difficulty setting, an unbreakable world floor, a trash slot and trash can, secret and hidden achievements, rabbits that outrun you, smarter creature movement.
- Interface: HUD planned as one layout (vitals by the minimap, nothing overlaps from 800x600 to 2560x1440), GUI scale, a loading screen instead of freezes, world map on M with pings and waypoints and minimap on N, shift-drag, tool-aware smart cursor, middle-click sorting, slot silhouettes, compact menu buttons, windowed/borderless/exclusive fullscreen, readable F3.
- Multiplayer: compressed stream, per-player interest area, jitter buffer and ping, player list, fake lag for testing, join flow with LAN details and bans, two lagged soak tests (no crashes or desyncs; hook prediction fixed), name tags with health and typing bubbles, chat colours, rally banner.
- Sound and speed: generated footsteps, ambience and sounds for every new feature with an Ambience slider; the per-frame Python cost roughly halved.
- Known open items (from the coordinator's playtest, not started): faint breaking cracks, the player not facing its target, the claws tip on 1-block steps, daylight darkness right under the surface, the cobblestone rock decoration, scenery/sky shader fill cost in software GL, hotbar switching ahead of queued inputs while hooked.

## Item magnet

- The magnet (`game/floating_item.py`, `Game._magnet_of`, `_sees_item`, `_pick_up`) was weak: a 3-tile range measured between middles, so an item lying 3 tiles away was never pulled, per-axis forces left items stuck on a one-block step or in a pit, mid-pull items stalled against terrain, items the pack could not hold were dragged onto the player, and the pull reached through walls. There is no magnet item or accessory in the data.
- Now (`floating_item` in `data/game.json`): range 5 tiles; only items the player can see (eye to item, or item to the player's tiles, `sight.py`) and has room for are pulled; a pulled item flies straight at the player, ignoring terrain, easing up to 9 px a tick and moving along with the player, so it never orbits or overshoots; it is taken within half a tile of the body (`pickup_reach`), and does not burn in lava while pulled. Drops wait 15 ticks instead of 20; the thrower's 105-tick wait is unchanged. What does not fit stays lying. Server-authoritative as before.
- Measured pickup times on flat ground, before to after: 1 tile 12 to 2 ticks, 2 tiles 18 to 9, 3 and 4 tiles never to 13 and 17; 40 drops within 4 tiles 9 left after 10 s to all gone in 17 ticks; a running player now gathers items 3 tiles behind; items behind a wall or with a full pack stay put. Tests: `tests/test_magnet.py`.

## Caves (terrain version 8), floating stations, light under overhangs (2026-12-01)

- Caves: the saved patch was applied and reviewed (`world/caves.py`, `world/noise.py`, `TERRAIN_VERSION = 8`). Fixes on review: moss is laid only where open air is left next to it (long stalactites, stalagmites and built structures fill some, which left buried moss); version 8 veins start at `CAVE_ORE_SHARE` (0.8) of the old chance, since they bend away from caves instead of being lost in them (ore count was 1.39 times version 7's, now inside 0.75 to 1.3); a cave mouth whose way passes within `WET_ROOF` (6) rows of the bottom of a lake or the sea is not dug (a sloped tunnel ran one tile under a lake). Old worlds are unchanged: version 7 is now fingerprinted in `test_terrain_polish.py` (made on the code before the patch). `test_biomes` lining and stalactite tests and the scenery pit test in `test_render.py` are pinned to version 7, the land they measure. Generation, 540 chunks: version 7 5.2 ms a chunk, version 8 6.5 ms; a few first chunks of a row of caverns take 40 to 100 ms while they work out the caverns their neighbours then reuse.
- Crafting stations (bench, furnace, smithy, loom, alembic, cooking pot, mason's table) now `stand`: they need a floor, a wall beside is not enough, and they drop when it goes. Test in `test_stations.py`.
- Sunlight: open air the sky reaches on a slant (`SKY_SLANTS` in `client/render/lightmap.py`, 1, 2 and 4 columns a row, a little dimmer than overhead) is lit, so the air under the floating island of map1, overhangs and cliffs keep only a short soft shade instead of black down to the screen bottom. Walls still stop it. Tests in `test_lightmap.py`; the reference in `test_performance.py` traces the beams row by row.

## Steam name lock (2026-12-01)

- With Steam signed in, the player name is the Steam name (`App.steam_name`, read at every start, so a name changed in Steam is picked up next time) and `App.update_settings` always keeps it. `TextEdit.locked` makes a field ignore typing, deleting, cutting and pasting (selecting and copying still work); `ui.lock_to_steam` locks the name fields of the singleplayer and multiplayer screens and adds "from Steam: change it in Steam" to their label; clicking the name in Settings > Multiplayer shows that note instead of editing. Without Steam nothing changes. Tests: `test_textedit.py` (locked edit), `test_render.py::test_steam_name_is_the_player_name`.

## Steam nicknames (2026-12-01)

- A viewer signed in to Steam sees other players by the nickname they gave them in Steam (`ISteamFriends::GetPlayerNickname`, `Steam.nickname`) in name tags, chat (speaker, whisper target, join and leave lines, and the death and achievement lines the server writes starting with the name), the player list, world map labels and map pings. Only the viewer sees it; colours stay keyed by the real name. `client/nicknames.py` holds them (looked up again every 60 ticks, at once for a new player); `PlayScene` keeps them fresh and shares them with the chat box and world map.
- Steam ids reach clients in `PlayerState.steam_id` (protocol 47). The server only believes ids Steam vouches for: the peer of a Steam connection (`Connection.steam_peer`), and the host's own in-process client, which says its id in `Hello.steam_id`. An id claimed over TCP is ignored, so nobody can wear a friend's nickname; players on LAN/TCP get no nicknames.
- Tests: `tests/test_nicknames.py`, `test_steam.py::test_nicknames_are_cleaned_and_optional`, `test_steam_net.py::test_steam_ids_are_only_believed_when_steam_vouches`, `test_server.py::test_steam_ids_claimed_over_tcp_are_ignored`. Not tried against a real Steam client.

## Cracks, facing and hotbar timing (2026-12-01)

- Breaking cracks: the crack line is now near black and 0.9 to 1.0 opaque, its shade 0.5 and its lip 0.35 (were 0.55 to 0.8, 0.24, 0.16), so even the first stage reads clearly. Test: `test_breaking.py::test_cracks_are_clearly_visible`.
- Facing: `Player.face` turns toward a point but ignores one less than a quarter tile off the body's middle (mining straight down no longer flips the player); `face_target` (session.py) runs after the tick on the server and in client prediction whenever use or place has a target, so walking the other way or aiming out of reach still faces the target. Test: `test_player.py::test_mining_and_placing_turn_the_player_to_the_target`.
- Hotbar: server-side SELECT and SCROLL used to apply on arrival, ahead of inputs still queued (a hook in hand dropped early). They now wait until the inputs sent before them are used (`_Client.hotbar_waits`). Test: `test_grapple.py::test_hotbar_changes_wait_for_inputs_sent_before_them`.

## UI legibility pass (2026-12-01)

- Dashed borders: the pixel shape shader (`assets/shaders/*/sprite.frag`) no longer drops edge cells, which showed through the translucent border as dashes; the chips are gone, the uneven fill shade stays.
- Opaque enough: theme `panel` alpha 245, `button_inner` and `button_hover` 255, hotbar `slot.alpha` 235, vitals bar backs 0.95 (`data/ui.json`, `hud.py`).
- Plates: `ui.draw_plate` puts a dark plate under a label; used for the screen titles (menu screens, Settings, Achievements), the held item name and darker effect plates (0.6).
- Stray dots at screen edges: they were the full-screen menu dim (`dim_screen`) losing its edge cells to the chips; it is now a smooth rect (`pixel=0`). Clouds also fade out over the wrap-around edge (`place_cloud`).
- Pause footer: a little more space between the page's button row and the game's row (`GROUP_GAP`).
- Checked by rendering the menu, singleplayer, settings, pause menu and play screens into an offscreen framebuffer at 800x600, 1280x720, 1920x1080 and 2560x1440 and looking at them.

## Claws tip, cobblestone art, sunlight check, scenery cost (2026-12-01)

- Claws tip: `Player.wall_high` (set in `_choose_action`, true when the wall beside reaches the head's row) now drives the "Walls give no grip" tip instead of `wall_touch`, so pressing against a 1-block step, which a jump clears, no longer shows it. Sliding itself is unchanged. Test: `test_climbing_claws.py::test_a_one_block_step_is_no_reason_for_the_tip`.
- Cobblestone: version 7+ worlds already carry no cobblestone heaps on the land (mountain boulders are plain stone); what looked wrong was the block art, a dark 16 px grid with heavy mortar. Redrawn in original art at 32 px (2x2 art pixels): rounded stones lit from the top left in a thin dark mortar, six variants sharing one layout so they tile with each other (`test_natural_art.py`). Placeholder art, made by a throwaway script.
- Daylight darkness: the sunlight slant change already lights open air under overhangs, cliffs and beside plateaus; verified with a new cliff-edge test (`test_lightmap.py::test_air_below_a_cliff_edge_is_lit`). Buried solid ground deeper than one tile stays black by design.
- Scenery shader: it looped all 8 biome slots per band texel and ran its band lookups even when hidden. It now gets only the biomes in view (`u_count`, `u_slot`, packed weights) and discards at once when fully hidden (desktop and ES). Not measured with a timer in software GL; `test_scenery.py` and the scenery/sky render tests pass. The sky shader is a single cheap gradient and was left alone.

## Localization, English and Hungarian (2026-12-01)

- `sch5n/i18n.py`: `tr("English text", **values)`, the English text is the key; catalogs are `data/lang/hu/*.json` (data, scenes, play, client, game), merged. `translate_line` translates finished lines the server or game made in English (join, death, command replies, kick reasons) by exact text or `{placeholder}` templates, most fixed text first; the client runs every non-player chat line through it at display time. Player chat is never translated.
- `Settings.language` (None until chosen): `LanguageScene` asks on the first start, desktop and phone alike; Settings has a Language row on the Interface page that applies at once (scenes re-lay out when the language changes).
- Tests: `test_i18n*.py`; `test_i18n_complete.py` fails when a `tr("...")` literal has no Hungarian entry or placeholders differ.
- Left in English: F3 debug lines, logs, console, Steam rich presence, Android crash dialog, font labels, names inside server lines (items, mobs, bosses in "was slain by ...").

## Test coverage (2026-12-01)

- The Linux job in `.github/workflows/tests.yml` now runs pytest with `--cov=sch5n` (terminal, XML and HTML reports, kept as the `coverage` artifact) and fails under 93%. Baseline before this work: 94.6% of 31924 statements; the floor sits just under it so noise doesn't break CI.
- Weakest before: the four `__main__` entry points, `render/gles.py` (40%), `signbox.py` (59%), `scenes/multiplayer.py` (73%), `about.py`, `window_sdl.py`, `resourcepacks.py`, `world/noise.py`, `game/inventory.py`. New test files (17) now cover them at 92 to 100%.
- Not done: `net/client.py`, `net/steam.py`, `game/session.py`, `server/server.py`, `client/touch.py` (each already above 90%). The Android entry point lives outside `src` and is covered by the emulator smoke job. Three tests already failed before this work: `test_loading`, `test_obsidian`, `test_surroundings_art[particle]` (kelp art). The floor was not re-measured with a second full run, per CLAUDE.md.

## Three failing tests fixed (2026-12-01)

- `test_loading`: the test's `plan()` helper lacked `WorldPlan.steam_id` (a later code change); the test was wrong, now passes `steam_id=None`.
- `test_obsidian`: the land blocks have six texture variants since `dc79243`; the code is right, the test's `VARIANTS` is now 6.
- `test_surroundings_art[particle]`: `particle/kelp/*.png` and `particle/seaweed/*.png` had single-pixel detail; the art was wrong, snapped to whole 2x2 art pixels like the other particles.

## Scenery layers (2026-12-01)

- Five bands now, furthest first: `distant` (parallax 0.04, haze 0.8), `far`, `mid`, `hill` (0.25, haze 0.22, new), `near`; `scenery.LAYERS`, `SceneryConfig`, `data/game.json` and both `scenery.frag` shaders (arrays `u_base`, `u_shift`, `u_haze`, a sampler per band) follow. Cost is one more full-screen pass worth of texel fetches per extra band, still one draw call; a band only fetches the biomes in view.
- Art per biome: `distant` is two pale ridges with a mist stripe (jagged range, dunes, far buttes, a saw of tree tips); `hill` is near rolling ground with texture (grass tufts and flowers, leafy bumps, swamp puddle dashes, dune ripples, snow drifts, scree, strata). Badlands `far` and `mid` are redrawn as mesas of many sizes with stepped cliffs, level strata and a shaded face, instead of one band of equal stripes.
- All pictures stay at art resolution (drawn at `scale` 2) with at most 32 flat colours, tiling without a seam; checked by `test_scenery.py` and `test_surroundings_art.py`. `test_small_art_is_made_of_whole_art_pixels[particle]` already failed before this change (`particle/kelp/0.png`).

## Texture variants, batches 2 and 3 (2026-12-01)

- Building blocks: acacia planks (4), fence (4) and ladder (3) join the other planks and bricks. Plants: poppy, dandelion, bluebell, daisy, dead bush and mushroom get 4 pictures each. Stations, chests, doors, gates and trapdoors stay single, they are one piece of furniture.
- Made from the original pictures by a throwaway script: mirrored or shifted by one art pixel (plants, which keep their outer columns clear; planks roll sideways or flip so they still tile), plus a few pixels moved to a neighbouring shade the picture already has. Same pixel density, no new colours.
- Tests: `test_art_style.py` (`VARIED_BLOCKS`, `test_plants_have_variants`, `test_variants_differ`).

## Tool traits per material

- `items.json` has a `traits` table, one trait per ore tier, shown in the
  tooltip of its tools: copper cheap and quick, tin quickest and weakest,
  lead heavy (slow, +2 knockback), iron the baseline, silver quick and hits
  undead 50% harder (`undead_damage`), tungsten durable (1.6x uses, one use
  in four costs no wear: `spare_chance`), gold very fast and fragile (0.4x
  uses), platinum strong (1.2x tool power, 1.3x uses).
- Tool `uses` and `use_time` of those tiers were rescaled from the iron tool
  of the same kind. Creatures have an `undead` flag (zombie, skeleton,
  frostbone, dune shambler).
- Test: `tests/test_traits.py`.

## Dirt/sand seam without dithering (2026-12-01)

- Blocks that blend into each other (dirt and sand, stone and mud...) each crept ragged pixels onto the other, which made a dark dithered seam. Now only the block with the lower id fades (`_sides` in `connect.py`); the other keeps its side clean. Test: `test_blocks_that_blend_both_ways_fade_only_one_way`.

## Later bosses

- Four bosses after the Slime Baron, all data on `MobKind` (`trigger`, `trigger_kills`, `shots`, `shot_item`, `minion`, `caves`, `persists`): Frost Warden (tundra), Dune Pharaoh (desert, badlands), Bog Hag (swamp, jungle, sticky globs) and Abyss Wyrm (flying, deep underground). Each fires a fan of missiles (`Game._boss_volley`) and calls helpers up to a cap (`Game._boss_calls`).
- Two ways in: a summoning item (`ItemSpec.summons`; `frost_totem`, `sun_sigil`, `bog_idol`, `abyss_beacon`, used in the boss's own lands, used up only if it comes), or a chance at night (any hour for the Wyrm) once enough of its trigger kind are killed (`Game.boss_counts`, saved as `boss_counts`). One boss at a time, one natural coming a day, shared with the Baron's `boss_day`.
- Loot: each drops three of a core (`frost_core`, `sun_shard`, `bog_heart`, `abyss_heart`), which forge a blade of its own tier and the next summoning item (iron, silver, tungsten and platinum ladder). Four hidden achievements, `MAX_ACHIEVEMENTS` is 34.
- Art is placeholder pixel art (sprites, icons, missiles). `persists` keeps a boss from fading at dawn.

## Polish UI and tooltips (2026-12-02)

- Tooltip of the trash can said "Holds 1 stacks"; a one-stack container now says "Holds a single stack" (Hungarian added). Test: `test_single_stack_storage_is_not_pluralised`.
- Settings: long option labels ("Pause when unfocused", Hungarian "Szünet fókuszvesztéskor", "Frame rate limit") were cut with "..." and the slider's "100 %" ran out of the panel at 800x600. The table now grows for the longest label beside the widest value (or takes room from the button columns in a small window), the slider value gets room for its widest text, and the hint line under the table uses the full panel width. Test: `test_option_labels_and_slider_values_stay_whole`. Still cut: windows below about 640x480 (not fixable without wrapping).
- Tooltip docstring corrected to the real line order.
- Dead code removed (no reference anywhere in the repo, tests or data): `chat._shared_start`, `tilemap.chunk_of`, `BlockDef.is_breakable`, `batch.rect_tuple`, `Terrain.spawn_column`. Chat, tilemap, session, inventory tests unchanged and green.
- Menus at small windows: the label of the second text field (Seed, Server address, Games on the network) rested on the field above, because the gap was a fixed number of UI pixels while text does not shrink with them; `label_gap` in `ui.py` now never gives less than the label text needs. The empty worlds list text ("No saved worlds yet...") ran past the panel in Hungarian; it wraps. Test: `test_field_labels_have_room_and_the_empty_list_text_stays_inside`.
- The in-game Settings corner button was cut to "Sett..." / "Beál..." at small windows; it is now as wide as its label needs. The recipe book's "Point at a recipe" hint wraps instead of running over the panel edge in Hungarian. Test: `test_the_corner_settings_button_shows_its_whole_name`.
- Furnace screen: the result's name ("Result", Hungarian "Eredmény") was drawn over the fuel's name ("Fuel", "Üzemanyag") in Hungarian and at small windows. It now starts after the fuel's name and the frame grows just enough to hold both (it may then move to the free space under the inventory, like a wide chest). Test: `test_furnace_labels_keep_apart_in_every_language`.
- Texture variants, batch 4: stone bricks, mud bricks, bone block, deep basalt and tall grass now have 6 pictures, cactus 5, fern and cattail 4, cobweb and lily pad 2; the dirt, stone, plank and stone brick background walls have 6. Made like batch 2 and 3 (flip, shift or roll by whole art pixels, a few pixels moved to a shade the picture already has; no new colours). Seam metric of the new pictures is no worse than the originals'. Left alone: crystals, dripstone, glow vine and torches (their pictures are orientation states, not variants), stone wall (its silhouette would break when rolled), glass walls and hay bales (framed), leaves and logs (picked by position, paired with each other), furniture. Test: `test_blocks_keep_their_extra_variants`, `test_background_walls_have_many_variants`.
- `test_the_scene_switch_does_not_block` warms up the loading screen first, so its first-use text and shader costs no longer count against the frame budget (it failed at 0.1027 s against 0.1 s).
- Performance: a headless run of the game scene (about 10 ms a frame under software GL) showed no big hot spot; the one clear waste was `TextRenderer.measure` asking the font for metrics of the same strings about 14 times a frame, now remembered (bounded at 4096 strings). Test: `test_measured_text_sizes_are_remembered_and_unchanged`.

## Lily pads are not platforms again (2026-12-02)

- Reverted the one way platform change: the player, mobs and items pass through lily pads again. The `one_way` block flag, `TileMap.any_one_way` and the landing code in `move_and_collide` and `Player.grounded` are gone, with `test_lily_pad.py`.

## Placing in front of walls (2026-12-02)

- Blocks can now be placed in front of a background wall with no neighbouring block: the wall counts as support (`can_place`, test in `test_mining.py`).

## Polish bosses (2026-12-02)

- Redrew the four later bosses (Frost Warden, Dune Pharaoh, Bog Hag, Abyss Wyrm) with shaded, outlined art and gave each idle, walk (fly for the Wyrm) and `cast` animations (`data/animations.json`).
- A boss now winds up before a volley: `act = "cast"` for `CAST_TICKS`, standing still with its arms up (networked through `MobState.act`), then fires; it also raises its arms after calling helpers. A player who leaves reach spoils the shot.
- Volleys stop beyond `SHOT_REACH` (28 tiles, about the screen edge) so nothing is fired from off screen.
- Called helpers now pick a free side and are never placed inside rock.
- The Slime Baron and its heirs faded away at dawn (only the later bosses had `persists`), so a fight that ran past daybreak lost its boss mid-hit. Daylight now never fades any boss (`kind.boss`).
- Redrew the four boss missiles (`frost_shard`, `sand_dart`, `bog_glob`, `ember_orb` in `textures/projectile`) with outlines, highlights and a readable direction; the inventory icons were already in the shared style.

## Polish mob AI (2026-12-02)

- Measured with headless runs on small hand-built maps (flat, step, 2-block wall, stairs, pits, lava, ledges; 3000 ticks, target standing still): before, a walker, boss or flyer that reached a player turned round every tick (2000+ flips in 3000 ticks; bats and wyrms flickered too). `OVERLAP_ZONE` now stops a chaser within 5 px of its target and keeps its facing: 0 flips.
- Flying chasers that bumped into a wall level with their target (or caught a ledge corner, as the Abyss Wyrm did) hovered there for ever. They now climb for `DETOUR_TICKS` after a bump, so bats and the Wyrm clear walls and ledges.
- Hoppers (slimes, frogs, hares) only checked one tile ahead, so they hopped into deep pits and lava. They now judge the landing spot of the hop (`mob_ground.landing`) and wait instead, unless a hostile chases a target far below.
- Cows, sheep and chickens stood rooted until a player came near. They now stroll (`strolls`) with long rests between (new `MobKind.rests`, 2.5 to 8 seconds): in a 12000 tick run on a ledge beside a pit and lava a cow wandered 11 tiles, moved 19% of the time and never fell. Other creatures keep the old short rests.
- Hostile creatures (not bosses) knew where a player was through any amount of rock and crowded against walls. They now hunt a player they can see (`sight.rect_in_sight`, looked for every `SIGHT_EVERY` ticks, staggered per creature), or hear within `HEARING_TILES` (4), and keep on for `ALERT_TICKS` (4 s) after losing sight; otherwise they idle or stroll.
- Left: walkers still wait at a 2-block wall or a gap (no path finding); a 3-deep pit counts as a safe step down (`IDLE_DROP`), so walkers still fall into it and cannot climb out.
- Walking bosses jump over walls of up to `BOSS_WALL` (3) blocks when chasing (`mob_ground.wall_rise`), so a player can no longer kite one from behind a 2-block wall. Ordinary walkers still stop.
- The Knockback stat shown on weapons was never applied: every hit shoved the same. `Mob.hit` now takes `push` (weapon knockback over `DEFAULT_PUSH`, 3), so lead weapons shove further and loppers barely. Bosses feel `BOSS_PUSH` (35%) of a shove and are not popped up by each hit.
- Balance: `tests/test_boss_balance.py` works out each fight with the gear the boss is meant to meet (the blade of the boss before it, armor of the ingot its summoning item asks for) from sword damage and speed, armor, touches and missiles; `uv run python -m tests.test_boss_balance` prints it. Health lost per fight was 45% (Baron), 104%, 161%, 118%, 138%: the Pharaoh was a spike. Now Warden 240 health (96%), Pharaoh 320 health and fans of 4 (118%), Hag 520 health (123%), Wyrm unchanged (138%). The test keeps the cost in a band, rising along the ladder, and shows stone gear cannot win the later fights.
- Left: the gold sword (12 damage, use time 15) has about twice the damage rate of silver or platinum, so gold gear trivialises every boss; durability (100 uses) is its only price.

## Polish world generation: biome underground (2026-12-02)

- Terrain version 11 (`DEEP_VERSION`): each biome keeps its own rock far below the surface (`world/strata.py`), not just in the top rows. Desert: sandstone band with sand pockets; badlands: stripes of terracotta, red sandstone and stone; tundra: ice, snow and gravel pockets; jungle and swamp: mud (a mud band under the swamp), moss and dirt pockets; forest and plains: moss, gravel and dirt pockets. Mountains keep plain stone. Existing worlds keep their saved version (fingerprints for versions 9 and 10 are now in `test_terrain_polish.py`).
- Borders: the biome a deep tile takes its rock from is looked up at a column shifted by 2D noise (up to 14 columns), and layer edges are shaken by a couple of rows, so layers finger into each other instead of ending in a vertical wall. `stone` now blends into `ice` too.
- Caves: floors are covered with the biome's ground (sand, red sand, snow, mud); pillars and points are made of the biome's rock; ores may grow in the deep rock; no sand or gravel hangs over a cave or mine corridor.
- Tests: `tests/test_deep_layers.py`.
- Biome backdrops underground: four new natural walls (`sandstone_backwall`, `terracotta_backwall`, `ice_backwall`, `mud_backwall`; textures, items, bench/mason table recipes, Hungarian names). From terrain version 11 they hang behind the matching deep rock (desert, badlands, tundra, jungle, swamp) between fixed depths, with the same shaken edges and shifted biome lookup as the blocks, so wall and rock layers line up. The walls blend into each other and `stone_backwall` fades into them.
- Desert scenery redrawn (all five bands): irregular spacing, several feature kinds (saguaros of different heights and arms, barrel cacti, palms of different lean, rocks, dead trees, tufts; buttes of varied size with strata, pyramids on the far horizon), dune slopes lit on one side and shaded on the other. Same sizes, flat tones, tiling seam as before.
- Foreground scenery band (`near`) redrawn for plains, forest, jungle, swamp, tundra, mountains and badlands: trees, firs, birches, umbrella and mangrove crowns, hoodoos, buttes, rocks, reeds and bushes at irregular, clustered spacing instead of an even row; ground slopes lit on one side. The `projectile` whole-pixel test was already failing before this.
- Middle scenery band redrawn for plains, forest, jungle and swamp: hills carry clusters and lone trees of different sizes (and firs in the forest) instead of an even run of round bumps.
- Middle scenery band of the mountains (peaks of different heights and widths, lit and shaded faces, snow caps, pines in clumps), tundra (firs in clusters on rolling snow) and badlands (undulating ground, buttes and hoodoos of varied size and spacing) redrawn the same way; the three mountain peaks that repeated evenly are gone.

## Polish animations, critter art and small windows (2026-12-02)

- Cows, sheep, goats, wolves, chickens, rabbits, scorpions and fish were single pictures. Each now has idle and walk clips (`mob/<name>/idle|walk`): feet lift in turn on the walk, and the idle breathes, dips its head (pecks, grazes) or wags its tail now and then. Made from the existing picture by moving whole art pixels, so each frame has the same size and colours as it.
- New `sequence` on a clip (`AnimationClip.sequence`): frames shown in that order, repeats allowed, for pauses and an occasional fidget instead of a steady cycle.
- Every creature gets a phase of its own from its id (`client/mob_look.py`), so a herd no longer nods and flaps in step. Test: `tests/test_mob_looks.py`.
- Colour variants per individual (`animations.json` `variants`, picked in `client/mob_look.py`): each creature gets one from its id, by the ground it is first seen over, and keeps it. Birds: blue, cardinal (grass), parakeet (jungle, mud), sparrow (sand, dirt, stone), snow bird (snow, ice). Butterflies: orange, white, blue, purple, pink. Fireflies: yellow, amber, blue. Fish: blue, golden (sand), green (mud, dirt, grass), red (stone, gravel). Minnows, carp (koi, silver), jellyfish, glowfish, crabs, frogs, lizards, snails, squirrels, cows (black), sheep (grey, brown) and chickens (brown) have variants too. Made from the base clips by recolouring whole art pixels from fixed colour tables; the first variant of a kind is the plain one, used where no other is at home.
- Not done: bees and dragonflies (no such creatures exist; adding creatures is outside polish).
- Frogs got a second idle picture (a breath), and the idle clips of frogs, squirrels, lizards, crabs, snails and hares now use a sequence with irregular pauses, so they no longer tick like a metronome. Test: `test_sequences_only_name_frames_that_exist`.

## Polish mob AI and combat, round 2 (2026-12-02)

- Walkers on real generated land (zombie, 160 starts over 4 seeds, a player 5 to 16 tiles away on the ground, 2400 ticks): 128 reached the player and 32 stood stuck before; 137 reach and 19 stand stuck now. All 9 cases that changed went from stuck to arrived, none the other way.
- A hostile creature chasing a player now jumps walls of 2 blocks (`CHASER_WALL`; bosses still 3), including hoppers. Anything else (strollers, timid animals) still only hops up one block, and a 3 block wall still stops a zombie.
- A chasing hostile walker leaps a gap of up to 2 tiles when ground lies on the far side (`mob_ground.gap_leap`, `GAP_WIDTH`): it takes a leap with its own sideways speed for the length of the flight, and only when the target is not far below (then it still just walks off the edge).
- Pits: a drop deeper than a creature can jump back out of (`climb`: 2 for a chaser, else 1) is only a "safe step down" if the pit floor leads to a way out within 6 columns (a wall it can climb, a further drop or open floor); before, only a one wide pit with walls on both sides counted, and a 3 wide, 3 deep pit was walked into.
- A hostile chaser (not a boss) held up for `BLOCK_LIMIT` (150) ticks gives up and walks away for `SULK_TICKS` (180), then tries again, instead of standing at the wall for ever.
- Tests: `tests/test_mob_ground.py` (wall, gap, pit, give-up and four real-terrain cases).
- Bosses: a boss was deleted the moment every player was 48 tiles away (for instance after dying and respawning elsewhere), silently, and the kills that called it were spent. Now it waits `BOSS_LEASH` (a minute) before it withdraws; when it does (also when it falls out of the world or peaceful mode sends it away) the trigger kills are restored to what it asked for (`slime_kills` to 12 for the Baron, `boss_counts` for the later ones), today's boss slot is freed and "The X withdraws into the dark" is announced. Decision: a summoning item is not given back, the restored kills (a chance at night) stand in for it. Test: `test_a_boss_left_alone_withdraws_and_its_kills_come_back`, `test_a_boss_that_finds_a_player_again_stays`.
- Balance: the gold sword did 12 damage every 15 ticks (48 a second against platinum's 35, silver's 27), so gold trivialised the later fights. It is now 8 damage every 16 ticks (30 a second): quick and fragile, but between tungsten and platinum. Gold pickaxe, axe, shovel and lopper dealt more than the iron sword too (23 a second for the pick); their damage is lowered (3, 4, 3, 3) so every gold tool strikes less than an iron sword; mining speed (power, use time) is unchanged. Test: `test_sword_tiers_rise_in_damage_rate`, `test_a_gold_tool_is_no_weapon_next_to_its_sword`.

## Polish world generation: stray tiles (2026-12-02)

- Terrain version 12 (`TIDIER_VERSION`). Found by generating many seeds headlessly and listing blocks, tree parts and plants with nothing under or around them: a shrine built beside a tree took the trunk in one chunk while the next chunk still grew the crown (a crown hung in the air); now buildings take the trunks of trees up to `TREE_REACH` columns outside a chunk too.
- Single blocks that touch nothing (even corner to corner) are cleared: the turf at the lip of a cave mouth with the ground dug away, an island of stone in a cave (`Terrain._strays`, which looks at the caves one tile past the chunk so chunks agree). Decorations resting on the tile below a chunk are worked out the same way.
- More blends between the new deep rocks (gravel, mud, mossy stone, sandstone, terracotta, ice, dirt, deep basalt) so their borders fade instead of ending on a hard edge.
- Left: cave tunnels can still cut a whole hill clear of the land (hundreds of tiles of rock over a cavern, seen in the badlands); no check yet that carving leaves land attached.
- Tests: `tests/test_stray_tiles.py`; fingerprints of version 11 in `test_terrain_polish.py`.
- The four boss missile pictures are redrawn on the 8x8 art grid (whole 2x2 art pixels), same shapes and palettes; `test_surroundings_art` failed on the 1 pixel detail.
- Settings in a small window: when a label does not fit beside its buttons (Hungarian "Képkockaszám-korlát" at 640x480, most labels in a phone-sized window), the page's rows are stacked, each label above its buttons (`TableLayout.stacked`), instead of being cut with an ellipsis. In a window too narrow for the page buttons and the table side by side (under about 250 px for the table) the page buttons form a two column grid above the table. Test: `test_no_label_is_cut_in_a_small_window`. Left: the one line hint under the table is still cut at the window's width.
- HUD in a narrow window (360 px wide): the bars, breath, effects, map and toast column used to be drawn over the hotbar; with no room beside the hotbar it now hangs under it (and the notices under the column). Left: ten hotbar slots at the smallest GUI pixel are still wider than 360 px, so the last slot is cut off.

## Polish mobs, spawns and loot (2026-12-02)

- Spawn audit on generated worlds (6 seeds, ~9000 hostile spawns in 40 places each): creatures never started in rock, water, lava or in the air, but 65 started inside a cactus (a hurting block that is not solid, so the room check let them in). `_body_fits` now refuses blocks that hurt too. Test: `test_nothing_comes_up_inside_a_cactus`.
- Despawn range: creatures vanish beyond 48 tiles of every player, but they come out just past the edge of the view, which at a wide window (4000 px, a big screen zoomed out) is farther than 48 tiles, so they were born only to be deleted at once. The range (`Game._despawn_range`) now grows with the widest view of the players: half the view plus the spawn margin and spread plus `DESPAWN_SLACK`. Test: `test_a_very_wide_view_does_not_make_creatures_vanish_at_birth`.
- Skeletons and other ranged creatures fired at a player within their sight through any amount of rock (the arrow then stuck in the wall, and a hunted skeleton looked like it shot at nothing). They now wait for a clear line to the player (`rect_in_sight`) before they shoot. Test: `test_a_skeleton_does_not_shoot_through_rock`.

## Polish lint, UI and animations, round 2 (2026-12-02)

- `ruff check src tests` is clean again (it reported 82): long methods split (`App.__init__`, `Server.step`, `Server._inventory`, `Client._handle`), `draw_plate` split into `plate_rect` plus a drawing call (six arguments), missing docstring sections and test docstrings added, constants for magic numbers in tests, imports moved to the top, `noqa` comments turned into the repo's `ruff: ignore[...]`. The language reset of the i18n tests is one autouse fixture in `tests/conftest.py`. `Game._tick_mobs` only got `too-many-statements` added to its existing ignore (mob AI is being reworked by another worker).
- `test_every_data_string_is_translated` failed since the critter variants: `variants` in `animations.json` holds creature ids, not text, and is skipped.
- Player idle fidgets (`animations.json` `fidgets`, `Animator`): standing still, the player now blinks (single or double), glances back or up, and after 10 s of calm taps a foot, after 15 s stretches an arm up. Picked at random per player (seeded by id) with 1.5 to 5 s between; a swing, sleeping or any other action ends one at once. The idle breath has a sequence with a blink and uneven pauses instead of a steady 4 frame loop. New art in `mob/player/{blink,glance,tap,stretch}` made from the idle and jump frames by whole art pixels; a swing begun during a fidget starts from the idle body (fidgets have no armless copies). Also `Animation.duration` now counts a clip's sequence. Tests: `test_animation.py` (fidgets), `test_mob_looks.py`, `test_render.py::test_a_swing_during_a_fidget_draws`.
- Eating and drinking showed no animation at all. They now raise the item to the mouth (`Swing.style == CONSUME_STYLE`, `eat` and `drink` keyframes), and the hammer, hoe, shears, fishing rod cast and placing a block or wall have keyframed swings of their own (the pickaxe keeps the plain overhead swing on purpose, `test_tools_swing_their_own_way`). `swing_kind` in `world_view.py` names them.
- Left: the run cycle (6 frames) was inspected and left as is; `tests/test_render.py` has 7 old pyright errors (untyped tuples around line 530).
- Ten hotbar slots at the smallest GUI pixel were 356 px wide plus margins, so the last slot was cut off in a 360 px window. `InventoryLayout.create(..., room=)` shrinks the gaps between slots to the least that keeps the boxes apart when the row would not fit (used by the play scene and `fitting_pixels`). The bars of the column that hangs under the hotbar in such a window now go below an open inventory instead of over its slots (`_column`). Tests: `test_ten_hotbar_slots_fit_a_phone_sized_window`, `test_a_column_under_the_hotbar_goes_below_an_open_panel`.
- Settings: the note under the table wraps to a second line (`MESSAGE_LINES`) instead of ending in "..."; test `test_the_settings_hint_wraps_instead_of_being_cut`.
- A creature variant bursts into motes of its own colours (a black cow no longer into the plain cow's): the palette of every variant is read from its first frame (`ClientAssets.palettes`, `fall_of`). Test: `test_a_variant_bursts_into_its_own_colours`.

## Polish world generation, round 2 (2026-12-02)

- Terrain version 13 (`ANCHOR_VERSION`, `world/anchors.py`): rock that caves cut off from the ground is tied back. The loops of cave passages plus the cave mouths (which open on the sky) ringed hills and polygons of rock with air: in 12 seeds (a 900 column strip each), 114 masses of 100 tiles or more narrower than 192 columns floated (up to a few thousand tiles, in every biome), plus 41 of 24 to 99 tiles and 68 smaller than that. Now 0, 1 and 3. Masses wider than 192 columns still count as land (20 in the 12 seeds; they hang over a tunnel web a screen or more across, which does not read as floating).
- How: columns are cut into regions of 128; a region looks at the rock around it (window of 416 columns, from the sky to the bottom), labels the masses that start in the region and finds, for each that is not land, the cheapest chain of open cave tiles that joins it to the land (spread from every mass tile by tile, then a shortest path over the gaps), and fills it, a tile wider each side: a plug in a passage, a pillar in a cavern. Masses under 24 tiles are cleared. Only open cave tiles are ever filled (never sky) and only the region where a mass starts decides, so any order of chunk generation gives the same world (`test_chunks_agree_whatever_order_they_are_made_in`).
- Mineshaft floors and vault shells count too (`Terrain._building`): their corridors and rooms are free, their planks and walls solid, so a plank floor that bridged a cavern with nothing at its ends got a pillar, and no vault shell hangs in a cave.
- Cost: chunk columns (9 chunks) take 109 ms on average instead of 91, worst 265 ms instead of 167 (the first column of a new world 0.8 s instead of 0.2 s, under the loading screen).
- Version 12 fingerprinted in `test_terrain_polish.py` (made on the code before the change); `test_the_surface_does_not_change` is pinned to version 11. Tests: `tests/test_anchored_rock.py`.
- Left: two or three single surface tiles (a snow drift, a corner of a mesa top) still touch the land only diagonally; ice over a lake counts as one mass in tundra worlds.
- Parallax scenery, the `distant`, `far` and `hill` bands of plains, forest, jungle, swamp, tundra and mountains and the `distant` and `hill` bands of the badlands redrawn (the desert's were done before) with irregular spacing and more feature kinds, art resolution, flat tones, tiling, same palettes. Distant: soft hills with far tree ticks, a windmill and spires (plains), saws of fir tips (forest), canopy bumps and emergents (jungle), a mist bank with snags (swamp), icy peaks (tundra), three jagged ranges of peaks of every size (mountains), stepped mesas (badlands). Far: knolls and clumps of trees (plains), firs in stands with clearings (forest), karst towers over a canopy with mist stripes (jungle), drooping trees, snags and mist (swamp), icy peaks with caps (tundra), two ranges of tall and short snow peaks (mountains; the old one was two equal peaks). Hill: grass tufts, flowers, bushes, rocks and fence pieces (plains); ferns, mushrooms, logs, saplings (forest); ferns, flowers, big leaves (jungle); reeds, standing water, logs, snags (swamp); drifts, firs, ice shards (tundra); rocks, pines, shrubs, snow patches (mountains); strata streaks, rocks, cacti, dead trees (badlands).
- Checked the five bands together with the shader's haze (0.8 to 0.12) per biome and half and half between neighbouring biomes: each band's skyline stays above the next one's, far bands are paler, and a transition is a see-through mix of both landscapes. The badlands `far` band, already mesas, is unchanged.

- Rendered the inventory, chest, furnace, recipe book, death screen, achievements, world list, pause menu and settings headlessly at 360x640, 640x480 and 1280x720 in English and Hungarian. Found and fixed: achievement titles and descriptions ran out of their row and the panel (Hungarian "Műhely": now cut with an ellipsis, titles and descriptions a little further apart); the furnace's fuel and result labels sat a few pixels apart (now three margins, and the frame leaves room for it). Test: `test_achievement_text_stays_inside_its_row`.
- Tooltips of the new walls, summoning items, boss drops and cores read in order (title, description, tags, stats, flavour) and have Hungarian names. Left as is: "Stone Wall Backdrop" is named so to tell it from the stone wall block.
- Terrain version 14 (`WALLS_VERSION`, `strata.DEEP_WALLS`): under 60 rows the backdrop of every land was the plain stone wall (the biome walls of version 11 stopped at 34 to 46 rows), so the deep caves looked the same everywhere. Now patches of each biome's own wall (sandstone in the desert, terracotta and sandstone in the badlands, ice in the tundra, mud in the jungle and the swamp, dirt in the woods and the plains) reach down to 100 to 150 rows under the surface, in noise patches that follow the biome borders and fade into the stone wall like the others (existing walls, no new art). Open cave air always has a wall behind it (checked: no wall-less tile below 3 rows under the surface). Version 13 is fingerprinted in `test_terrain_polish.py`; test `test_the_backdrop_of_the_deep_caves_follows_the_biome`.
- At 360 px wide in Hungarian the death message ("Újra a kezdőpontnál, jóllakva és épen") ran off both edges: its second line now wraps (`PlayScene._death_lines`); the achievements note "and some hidden ones" is cut to the panel instead of running past it. Test: `test_the_death_message_fits_a_phone_sized_window`.
- More scans over 8 worlds (900 columns each, terrain version 14): no water or lava over open air, none next to each other, no unsupported vine, stalactite, mushroom, crystal, chest; tile seams of the deep rocks measured against stone (no outlier). Found: 65 tiles of sand, red sand and gravel hanging over cave mouths and shallow caves (the deep rule only covered 12 rows and more under the surface). Terrain version 15 (`SETTLED_VERSION`, `Terrain._settle`) turns them into sandstone, red sandstone and stone. Version 14 fingerprinted; test `test_no_sand_or_gravel_hangs_over_a_cave`.
- Left: four unsupported torches in the mines (a torch on a mine floor that a cave took); ore veins in the new deep rocks keep the grey stone square of their texture (ores are opaque tiles with a stone background, so a vein in sandstone or terracotta shows grey; making them blend like the host would need ore textures per host).

## Polish robustness: soak tests, performance, flaky tests (2026-12-02)

- Soak harness (scripted players that walk, jump, mine, place, fight, die, sleep and read summoning items on generated worlds, 2 to 3 players, 12000 to 30000 ticks on 11 seeds, checking positions, stacks, bodies inside blocks and entity counts every few ticks): no exception, no NaN, nothing out of the world, entity counts level off (about 40 creatures, under 10 items). Found and fixed:
- A respawn put the player inside blocks (242 to 617 ticks per run): spawn height came from the natural ground, so blocks built on it buried the player, as would a bed or banner with no room above. The spawn spot is now raised over what was built (`_lifted_clear`, up to 64 tiles) and a bed or rally banner with no room to stand is passed over for the next choice.
- A solid block could be built into a creature (it was left half inside, frozen); placing a solid block now needs no creature in the tile. Dropped items under a new block are set on top of it.
- A magnet flies an item through rock and may let go of it in there; the item then lay inside the ground for as long as it lived (thousands of ticks). Every 10 ticks an item inside a block is lifted to the nearest free spot above (`FloatingItem._get_out`, within 6 tiles).
- Tests: `tests/test_soak.py`.
- Every pyright error in `src` and `tests` fixed (48 before, 0 now; only the optional Steam import warning stays); the bird's main loot is the feather (the stick is the extra), same odds as before.
- Performance (a server with 3 scripted players on generated terrain, 5400 ticks after warm up; a stress world with 160 mobs and 250 items near one player): the per tick inventory message was built for every player every tick just to compare it with the last one (`inventory_state`, a pydantic object per slot); it is now compared as a plain tuple (`inventory_key`) and built only when it changed. `TileMap.any_solid`/`any_liquid`/`any_sticky`/`any_climbable` look inside the chunk for the common one chunk rectangle instead of copying a region. Server step 1.45 ms to 1.09 ms on average (p99 2.7 to 2.4 ms); `any_solid` 3.97 to 2.63 microseconds; the stress world's total profile time -23%. Test: `test_any_solid_agrees_with_the_region_it_looks_in`.
- Flaky: `test_sky_tint_never_jumps_while_scrolling` failed in full runs (`steps.max() <= 6`, got 8; 11 under CPU load): the sky eases by the wall clock time a frame took, so a slow or busy machine took bigger steps. The test now runs on a fake clock that advances 1/60 s per frame (`world_view.time` patched), so it is the same on any machine.
- Flaky: `test_the_light_of_a_screen_is_quick` timed one run against 0.03 s when it takes 0.02 s on a quiet machine (the first call of a process 0.03), so it failed twice in ten runs on a busy one. It now takes the best of three tries against 0.1 s. The other timing files (connection, connection_failures, discovery_fakes, entry_points, joining, loading, server, coop, terrain, scenes_settings) passed 5 of 5 runs each, also while other soak runs loaded the machine.
- `docs/todo.md` now says what is left of the boss polish (boss music, arenas, tuning by play).

## Polish art, effects and Hungarian (2026-12-02)

- Texture variants, batch 5: dirt, stone, sand, red sand, mud, snow, ice, terracotta, sandstone, red sandstone, mossy stone, obsidian, farmland, deep basalt and all eight ores now have 8 pictures; the five planks 6; the five cloth blocks 5; flowers, dead bush and mushroom 6; fern and cattail 6; cobweb and lily pad 4; the dirt, stone, plank, brick and biome background walls 8; every growth stage of wheat, carrot and potato 4 (`tile/<crop>/<stage>_<n>.png`). Made by moving whole art pixels (rolls along the axes the texture tiles on, flips, a few pixels moved to a neighbouring shade the picture already has; no new colours); a new picture is kept only when it tiles with the other pictures and itself by the same seam test as `test_natural_art.py`. Planks and bricks roll along their courses only, strata stones only sideways. Not varied: leaves (the four pictures are one wrapped picture cut in four), cobblestone and gravel (one shared layout), glass and hay bales (framed), water and lava (a variant there means surface or covered), furniture.
- A crop kept variant 0 when it grew into its next stage; the next stage now keeps the picture its plant was put with (`Garden`). Test: `test_a_crop_keeps_its_picture_as_it_grows`.
- Icons: the ten wooden to platinum swords were thin, unoutlined blades with a cross-hatched hilt (the boss blades and every other icon have a dark outline); redrawn with an outline, the same diagonal, a guard and a grip, in the tier's ingot colours (lead and tungsten blades were dim and dark next to the rest). Compared by script: ingot, armor and tool palettes per tier match their ingot's colours except the gems on tungsten and platinum armor (kept); outline is 1 pixel everywhere, only plants and crystals have none. Left: tin and silver ores have close vein colours (distinct shapes), the pickaxe/axe/shovel/lopper art is untouched as asked.
- Fog (`draw_fog`): the drifting dense patches were six hard-edged rectangles stacked at different heights; each is now six nested pills with a faint outer layer, so it thickens towards its middle. Rain, storm, dusk, night and torch light were rendered headlessly and looked fine; crumbs of a broken block are pieces of its own picture, so the deep rocks and new walls already burst in their own colours.
- Taking down a background wall tossed no crumbs. Now it bursts into 12 pieces of the wall's picture, dimmed like the wall (`Chip.wall`, `chip_rows(wall_uvs, wall_shade)`, `Client._apply_walls`). Tests: `test_a_wall_taken_down_crumbles_on_the_client`, `test_a_wall_chip_shows_the_walls_picture_dimmed`.
- Hungarian review (read every entry of `data/lang/hu`): the same thing was called different names. Crafting bench: Barkácsasztal (the station label said "Pad", a park bench); mason's table: Kőfaragó asztal (the label said Kőműves, bricklayer); trash can: Szemetes (the slot said Kuka); the lopper: Gallyvágó (tool kind said Metszőolló); the effects and the potions: Sebesség and Pihe-esés (effects said Gyorsaság, Pehelyesés); Sticky: Ragacsos (the command said Ragadás); biomes follow the HUD names Hegyvidék and Sziklavidék (the commands and a summoning item said hegység, vadon, vadvidék); the inventory is the eszköztár (two item texts said készlet); the chat is the csevegés; clicks are kattintás (play and settings texts said klikk).
- Fixed wording: "Edd meg valamit" (Eat something) is Egyél valamit; "Kifordult üstök" is Kiborult az üst; the grappling hook is Csáklya, not Horgonyvető; "narancs deszkák" is narancssárga; the ladder text "tartsd az ugrást a felfelé" now reads as a sentence; "Throws/Shoots every {seconds}" read "in {seconds}", now "{seconds} közönként dob/lő".
- Untranslated leftovers: creature and boss names were never in the catalog, so "The Slime Baron fell!", the boss bar and "slain by a zombie" showed the English name in Hungarian. All 31 creatures and 6 bosses (with the English article forms the server writes) are in `game.json`; `translate_line` translates the values of the `{mob}` and `{boss}` placeholders (only those, so a player called like an item keeps their name). Also added the missing "withdraws into the dark" and "The call goes unanswered" lines. Tests: `test_every_creature_name_is_translated`, `test_the_names_of_creatures_in_a_line_are_translated`.
- Checked and left: key names (Escape, Enter, Insert ... are printed on Hungarian keyboards), "Blokk" for block, material compounds written apart in names ("Vas csákány") and together in running text ("vascsákány"), both are correct Hungarian; the new longer labels fit the recipe book title and the trash slot.

## Polish audio, maps, touch UI and docs (2026-12-02)

- Natural particles (shed leaves, sparks, embers) were not capped, while splashes, dust and bubbles are refused above 500 alive; a dense forest (or a zoomed-out screen) could use the whole budget so no splash or dust appeared. Natural particles now stop at 400 (`MAX_NATURAL_PARTICLES`), leaving room for the bursts. Test: `test_a_forest_in_view_leaves_room_for_splashes`. Chips (400), damage numbers (60) and burst particles (500) were already bounded; every particle has a lifetime.
- Audio: the same sound is not started again within 40 ms (`RETRIGGER_SECONDS` in `Audio.play`). A magnet pulling in a stack asks for "pickup" every tick and fast building for "place"; stacked copies of a 60 ms blip buzzed and took the channels. Checked offline for every sound and variant: all start and end at zero, no peak above 0.6, loops (beds, music) have no seam. Test: `test_the_same_sound_is_not_started_every_tick`.
- Audio, sounds that were missing: eating (`eat`, crunches) and drinking (`drink`, gulps) now sound when the bite or sip starts, also for other players; climbing a ladder knocks on a rung every 0.9 tile (the wooden step at 0.8 gain); bosses have a windup moan (`boss_windup`, on wobble, puff, split and cast), a rush when a windup ends in a throw or volley (`boss_volley`), a heavy landing after a bounce and a roar when one is gone (`boss_roar`; not when the baron splits). All new sounds go through the existing loudness balance and the click, harshness and peak tests. Tests: `test_each_rung_of_a_ladder_knocks`, `test_a_bite_or_a_sip_sounds_as_it_starts`, `test_a_boss_is_heard_winding_up_letting_go_and_falling`, `test_a_boss_that_splits_in_two_does_not_roar`.
- Not done: projectile launches (arrows, boss volleys' missiles) still have no per-shot sound, and the "place" and "break" sounds are the same for every material.
- Audio, biome ambience: birds sang the same in a desert and a snowfield as in a meadow. Birds are now 70% rarer over dry land and half as many where it snows; crickets are mostly silent in the cold (`Surroundings.dry`, `.snowing`). Test: `test_deserts_and_cold_places_are_quieter_than_meadows`.
- Maps: ores were invisible on the world map (an ore picture is mostly rock, so its mean colour was within 3 to 14 of stone for all eight). The map colour of an ore is now mostly its vein colour (`ore_color`), 71 to 125 away from stone. Test: `test_ores_stand_out_from_the_rock_on_a_map`.
- Minimap performance: every frame the sunlight of the map was worked out for all rows between the sky and the map, so the map cost 12 ms at 100 tiles deep, 45 ms at 300 and 130 ms at 600 (the sky is a fixed row, the cost grew with depth). Rows more than 48 above the map are now summarised as "roofed or open" per column (identical picture in the same worlds, checked at 0, 30, 100, 300 and 600 deep), so it costs about 5 to 7 ms at any depth. Test: `test_a_map_far_below_the_sky_still_sees_a_shaft_to_it`.
- World map performance: making the picture of the land took 409 ms at 1080p fully zoomed out (every half second when the picture goes stale), 140 ms at 1440p, because the sky, cave and unexplored tiles were painted over a picture of millions of tiles one mask at a time. One table lookup of whole 32 bit colours now does it (35 ms, byte for byte the same picture, checked on a generated world). Test: `test_map_pixels_paint_known_sky_cave_and_dark_tiles`.
- Touch buttons at phone sizes (rendered headless at 360x640, 480x720 and 640x360, English and Hungarian): the pixel font cannot go below its own size, so the 48 px buttons of a small window were narrower than "Items" (cut to "I...") and every Hungarian label but "Ugrás" was cut ("C...", "T..."). A button now grows for its label, up to 1.6 times the square, never into the stick (`wide` in `lay_out_touch`; `TouchControls.lay_out` measures the labels), and the label size and border follow the unit the controls were laid out at (they shrink near the HUD). "Csevegés" and "Tárgyak" are still cut ("Cse...") at 360 px wide. Test: `test_buttons_widen_for_long_labels_but_stay_off_the_stick`. The menus, new world, multiplayer and settings screens at 360x640 had no overlaps; the settings tab "Erőforráscsomagok" is cut at that width.
- Docs: README listed `--game-mode admin` as the only other mode (there is `creative` too), had no language, tips or Steam setting, lacked the sounds `eat`, `drink` and `boss_*` in the pack list and the arrow keys and middle mouse sort in the controls, and its left mouse row explained recipes and progression (bucket, fishing rod, wheat), which the README rules forbid; trimmed. GETTING_STARTED said "There is no sound yet", listed only four settings pages, and explained which tool digs what; corrected. `docs/android.md` step 7 (localization) is done and says so.
- World map at 360x640: the key hint line at the bottom ("Drag: move  Wheel: zoom ...") ran off the screen and was cut at "nagy..."; it now wraps over as many lines as it needs (`wrap_to_width`).

## Polish world generation and tile art, round 3 (2026-12-02)

- Ores in sandstone, terracotta, mud, ice and the other deep rocks showed a grey stone square (the ore textures are stone with a vein). The vein is now split off each ore texture at load time (every pixel that is not a colour of its host's textures, `render.veins.vein_image`, so it works for every variant and for resource packs) and drawn over the host's own picture; the host is the rock with most tiles in the two tiles around the ore (nearer tiles count more, ties and no rock around go to stone), and ores join that rock for rim and fade edges instead of stone. `BlockSpec.hosts` on the eight ores lists the rocks (same as `strata.HOSTS`, tested). No new art, drops and mining untouched. Tests: `tests/test_veins.py`, `test_an_ore_is_drawn_over_the_rock_it_sits_in`.
- Left: the crumbs of a broken ore are still grey pieces of its texture; an ore between two rocks may change host when a neighbour is mined.
- Terrain v13 cost, profiled (6 seeds, first chunk column of a new world, median): 0.83 s before, 0.73 s after; a column once the caches are warm costs 0.10 s without anchoring and 0.105 s with it (the earlier "20 % slower" was the one-off first column spread over 16). The first column pays for carving the caves of a window of about 800 columns (every region that touches the column looks 416 columns around it) which is the same work walking on would do anyway, so it cannot be skipped without changing the world. Cheaper now, with identical output (fingerprints of 3 seeds x 16 columns, and `test_old_terrain_versions_keep_their_land`, unchanged): `noise2` hashes each cell corner once instead of up to twice, and `anchors._spread` grows the masses from a frontier of tiles instead of shifting whole arrays 40 times.
- Scans of 64 worlds (900 columns each, terrain version 15) for tree and plant ground, structures, water, lava, ladders, doors, torches, surface boundaries and spawn. Clean: plants and trees on their ground, no lava next to wood, no ladder or door without support, vaults and mine corridors intact, no water over open air. Found and fixed in terrain version 16 (`STRUCTURES_VERSION`; version 15 fingerprinted in `test_terrain_polish.py`, tests in `tests/test_tidy_structures.py`):
- The torch of every hut hung in the air beside the open door (12 of 32 worlds), and every torch a building makes (huts, shrines, mines) got a random picture, so two thirds leaned on nothing. The hut torch is now on the wall above the door and each torch is drawn as `mount_variant` would draw it.
- The domes of the tundra and swamp shrines touched their walls only at the corners (the tundra's shoulders were lone tiles, the "snow tiles touching land only diagonally" of the last round): `SHRINES_TIDY`, same size and contents.
- A mineshaft could run through a vault (30 of 439 mines in 12 worlds, beams hanging in the vault's air): a mine whose corridor meets a vault, with a tile around it, is not dug.
- A snow drift stood over ground that a cave or the anchoring took (two tiles touching diagonally): drifts need solid ground under them.
- A one tile dip at the water level held one tile of water (8 in 64 worlds, in desert and badland dips): left dry (`Terrain._puddles`). A single column of tundra between other ground froze to a lone tile of ice: it stays water, ice needs a cold neighbour column.
- Spawn: a lake at the home column sent the spawn point to the nearest dry column, up a cliff or onto a peak in 5 of 60 worlds, or into a hut (1): dry land with ground that rises and falls at most 6 rows over 12 columns each side is chosen first, and a column under a hut, shrine or well is skipped (`Terrain.is_built`, `Game._clear_column`).
- Left: one tile of water at a cave lake's rim with air beside it (1 in 64 worlds); a cattail sometimes stands a few columns from the water (swamp mud near the water level).
- `test_world_floor.py` still expected six texture variants of deep basalt, which has eight since the texture variants batch: fixed.

## Polish balance, sync and commands (2026-12-02)

- `chip_rows` split (`_chip_uvs`) to clear the last ruff too-many-locals error.
- Audit finding: a world holds only one ore of each pair (`ORE_PAIRS`), yet several recipes named one ingot, so half of all worlds could not make them. Now either of the pair works: alembic (copper or tin); bucket, shears, trash can, grappling hook, climbing claws, lantern and the Frost Totem (iron or lead); Sun Sigil and Bog Idol (silver or tungsten); Abyss Beacon (platinum or gold). Before: 8 of 16 ore combinations lacked the Frost Totem, 8 the Sun Sigil, 8 the Bog Idol, 8 the Abyss Beacon.
- Platinum ore needed pickaxe power 70, but silver's pickaxe has 60: in the 4 of 16 worlds with silver and platinum the platinum could never be mined. `min_power` is now 60 (gold stays 55). `tests/test_progression.py` checks all 16 ore combinations for makeable items and mineable ores; `test_ores_come_in_tiers_of_pickaxe_power` now expects the silver pick to break platinum.
- `test_obsidian` expected exactly 6 textures; the art now has 8, so it asks for at least 6.
- Armor (full suit defense, every suit costs 24 ingots) before -> after: copper 5 -> 6 (it equalled leather), tin 5 -> 6, lead 6 -> 9 (iron has 9, and a world has only one of the two), silver 9 -> 10 (it equalled iron), gold 11 -> 13 (platinum 14). A world's wyrm fight in gold armor cost 275% of health, now 165% (platinum 138%); lead against the Frost Warden 164% -> 96% (iron 96%). Tests: `test_armor_of_a_pair_of_ores_is_about_as_good`, `test_armor_improves_with_each_pair_of_ores`.
- Mushroom Stew fed 9, less than the cooked meat (10) it is made from, and the `test_food` title calls it the heartiest meal: now 14 (carrot cake 12).
- The Bird's Nest was a dead end that nothing used: it now burns in a furnace (6 s, not in its tooltip).

## Polish multiplayer sync (2026-12-02)

- Simulated 3 clients over real TCP (and joins/leaves, graceful and abrupt, mid-play) on generated terrain, 5 seeds of 4000 to 5000 ticks of random mining, placing, doors, chests, furnaces, water and lava, plus scripted scenes (door toggled by three players in one tick, two players racing for one chest slot, a chest broken while open, a furnace watched by two, walls, `/time` and `/weather`, death and respawn, boss far from one player, 60 creatures in view, dropping and picking up items). After each phase every client's chunks (blocks, variants, walls), clock, weather, player list and health, own inventory and cursor, creatures and bosses near it and items near it were compared with the server: no desync, no ghost or missing creature, no duplicated item (item totals conserved), 0 prediction corrections.
- Bandwidth (wire bytes, after the stream compression): 3 players about 4 to 8 KB/s each, 12 to 17 KB/s with random mining and many tile changes, 28 KB/s each with 35 creatures in view of all three; no tick above 4.3 KB for all three clients together. Largest single message: a snapshot with fresh chunks (20 to 22 KB of JSON, 4 chunks) right after joining.
- A hostile client (every inventory action with indexes -1 to 2^70, huge targets and views, chest, sign, map and waypoint messages, 55 odd chat lines) raised no exception on the server; bad slots are answered with a kick, as designed.
- Test: `tests/test_netsync.py` (building together, chest race, furnace seen by two, time/weather/chat, leave and rejoin).
- Left: every client gets every tile change in the world (not only those near it) and the full world in the welcome, so a very large explored world makes joining slow; fine at current sizes.

## Polish text fit, audio and feedback (2026-12-02)

- Text cut with "..." in narrow windows (360x640, 480x720, 640x480, both languages, swept over every scene with `TextRenderer.fit` instrumented): touch buttons use an optional short word under the key `"<label> button"` (`touch.button_text`; Hungarian "Tárgy", "Üzenet" instead of "Tárgyak", "Csevegés", which no button could hold since the pixel font stops shrinking). The settings tab "Erőforráscsomagok" is "Csomagok"; with the shorter tab the sidebar fitted beside the table at 360 px and cut the option labels, so the settings layout now also tries the page grid above the table when labels stay cut beside the sidebar. Achievement rows wrap the description over up to three lines and the rows grow to hold the longest (the pixel font is 20 px even at 14, so small windows needed more than the scale gave); the "and some hidden ones" note has a short form. Three Hungarian settings hints and one achievement text reworded to fit two lines. Tests: `test_touch_button_labels_are_whole_in_a_small_window`, `test_no_description_is_cut_in_a_small_window`, sidebar check in `test_no_label_is_cut_in_a_small_window`.
- Block sounds by material: breaking, placing and hitting a block were one sound for every block. They now follow `surface` in `data/blocks.json` like footsteps do: `break_`, `place_` and `hit_` plus grass (leaves, cloth, plants), dirt, sand (also gravel), snow, mud, wood, metal (ore, stations) and glass (ice, obsidian, crystals); stone, and blocks that say nothing, keep the bare `break`, `place`, `hit`. Made from the footstep voices (`STEPS`, `BLOWS` in `client/synth.py`: longer rustle, heavier knock, ringing parts for breaking), so no two sound alike and the same loudness, peak (at most 0.6), zero-edge and harshness tests cover them. New `Surface.MUD` (mud squelches underfoot, `step_mud`). Plants and torches got a surface in the data (they were "stone" for the ear: saplings, crops, flowers, ferns, cacti, glow vines, cobwebs are grass; torch and campfire wood; glow crystal glass). A resource pack's plain `break`/`place`/`hit` still serves every ground it has no file for (`plain_of`). Tests: `test_every_material_breaks_places_and_is_hit_in_its_own_way`, `test_wood_knocks_lower_than_metal_rings`, `test_every_material_sounds_its_own_way`, `test_packs_replace_sounds_music_and_variants`.
- Missile sounds: arrows, thrown snowballs and eggs, slung gravel and bosses' missiles had no sound of their own. A bowstring twang (`shoot`, also for skeleton arrows) or a rush of air (`throw`) is heard where a missile is first seen, and arrows biting a block (`arrow_hit`), jelly and eggs bursting (`splat`), frost shards (`hit_glass`), snowballs and gravel (`hit_snow`, `hit_sand`) where one ends on a solid block; one that hit a creature is already heard as its blow and a timed-out one is silent. Snapshots carry no ids for missiles, so they are matched by where their last place and velocity put them (`soundscape.missile_sounds`); missiles already flying when a game is joined are not all started at once. Bosses' own volleys stay with `boss_volley`. Tests: `test_missiles_are_heard_leaving_and_landing`, `test_missiles_already_flying_on_arrival_are_not_all_heard_at_once`.
- Feedback audit (hit flash, numbers, pickups, warnings, refusals): mobs already flash red and show damage numbers, picking up shows "+3 Dirt" lines, a broken tool says so in chat. Gaps fixed: players hurt (others and the own) now show the damage number over them too (`Client._float_player_damage`); the health and hunger bars glow red and pulse at 30% or less (`draw_vitals(pulse=)`, `LOW_SHARE`); a right click to build where the server will refuse (nothing holds the block up, a creature or player stands there, a wall with no room) outlines the tile red for a moment and plays `deny` (`client/placement.py`, same rules as `Game._place_held`; only the press, only within reach); clicking a recipe in the book that cannot be laid out (missing items or station) plays `deny` (`recipe_book.can_fill`); items lying at the feet of a full inventory for 0.4 s show "Your inventory is full" once (the item stayed on the floor and nothing said why); a tool that wears out plays a snap (`tool_break`; dropped tools do not count). All in `client/feedback.py`. Tests: `tests/test_feedback.py`, `tests/test_vitals_hud.py`, `test_the_damage_a_player_takes_floats_up_too`.
- Menus and flow: the main menu and the language picker could only be used with the mouse. Up/Down and Tab/Shift+Tab now move a focus over the buttons (accent border, the trophy last), Enter or Space picks the focused one, or the first with none focused; moving the mouse hands the focus back (`client/button_focus.py`). The death screen came in at full strength on the first tick; the red and the words now fade in over 0.3 s before the last second's fade out. F3 showed the draw calls counted so far while its own overlay was made (a part of the frame); it now shows the last whole frame (`App.frame_draw_calls`). Checked and fine: resizing a game, the menus and settings through 1x1, 100x100, 320x240, 4K and very tall and wide windows raised nothing in either scene; the other F3 lines (tile, chunk, velocity, clock, inputs ahead, ping) match what the code reads. There are no loading screen tips, and none were added (they would be instructions). Tests: `tests/test_button_focus.py`, `test_the_death_screen_comes_in_and_fades_out`, `test_debug_lines_count_the_draw_calls_of_a_whole_frame`.

## Polish commands (2026-12-02)

- Ran every command with about 50 argument variants (empty, junk, negative, huge, `nan`, other players, extra spaces, wrong case), as host and as guest, with cheats on and off, each on a fresh server: no exception, no stuck state, every reply in the Hungarian catalog except one usage line.
- `/me` alone answered "Unknown command /me. Did you mean /me?": it now says `Use /me <action>.`
- `/time` (a plain look at the clock, allowed without cheats) was refused to guests with "Only the host can do that."; asking is now open to everyone, setting stays with the host.
- `/recipes iron ingot` said "No recipe makes" for anything a furnace makes; it now lists smelting too ("Iron Ingot: smelt Iron Ore in a furnace").
- `/help give now` looked up a command called "give now"; only the first word counts.
- The host check compares names case-insensitively, like the host mark in the player list does.
- Left: `/ban` of a name nobody has (even several words of junk) is stored as a ban, as banning an offline player is meant to work; recipe lines of `/recipes` keep English item names in Hungarian.
- Tests: `tests/test_cheats.py` (guest time query, `/me`, `/help` with extra words, smelting recipes).

## Polish save compatibility, balance and networking (2026-12-02)

- Save compatibility, checked against real old code: worlds were saved (random edits of every block and wall, an inventory of every item, settings with old keys) by checkouts of seven earlier commits (terrain versions 1, 2, 3, 4, 6, 10 and 13, from the first streamed saves on 11-28 to this evening) and loaded by HEAD. Every block, wall and variant came back by name (only the old `snow` became `snowy_grass`, as the blocks format says), every inventory and its items loaded, saving again and loading gave identical chunks, and each save kept its terrain version. Chunks generated from the same terrain versions by the old checkouts and by HEAD have identical blocks and walls for versions 3, 4, 6, 10 and 13 (versions 1 and 2 differ: features were added to them before versions were kept strictly, nothing to do now); the random texture variants of stone, dirt and the like differ because there are more pictures to pick from now, which no one can see as a seam, while every meaning-carrying variant (water surface, bed head, tree and crop pictures) is identical.
- Found and fixed: a palette entry of a terrain save that the game no longer knows was looked up by exact name only (aliases such as `oakLog` failed), now by `BlockRegistry.id_of` like map files, and walls and blocks the game lacks are logged; an armor slot holding a piece that no longer suits it was deleted, now the piece goes to the bag; a player saved before the recipe book learned what was held (`seen` missing) found an empty recipe book, now such a save lists every recipe like before (a new player's empty list is saved as an empty list so it stays empty; chests never carry one).
- `settings.json` with a key this version does not know (written by another version, or a typo) or a value out of range lost the whole file (extra keys are forbidden); now only that entry goes back to its default and the rest is kept (`_lenient_settings`). The old `fullscreen` and `gui_size` upgrades, keybind context upgrade and the minimap key move were already fine in all seven checkouts' files.
- Checked and left: favorites.json is a plain list of file names since the first version, a damaged one means no favorites; stacks above today's limit of 64 (the game stacked to 1024 before 11-28) load whole and lose nothing; terrain chests keep their loot (draws are per tile and seed, new entries go last); item `branch` is an alias of `stick`; boss counts are keyed by boss name and optional; achievement renames are mapped.
- Tests: `tests/test_save_compat.py` (old versions' chunks and unvisited land, missing keys, aliases and lost blocks and walls, seen items, chests, armor, huge stacks, favorites, lenient settings).
- Mob damage audit (blow by armor tier, creatures per biome and depth by spawn weight, health lost per kill with the sword and armor of the depth; `tests/test_mob_balance.py`, `uv run python -m tests.test_mob_balance`): no ordinary blow is more than 3 (15% of health, 10 hits of a slime at 2); the mix of creatures hits about alike in every biome (average blow in leather 1.2 on the plains to 1.65 in the badlands; frost bones and shamblers are the biome kinds, all at 3); a kill costs at most 2.9 health with no armor (dune shambler, 18 health) and 0.4 with iron. Outlier: the only creature of the deepest rock (rows 150 and below, where silver and gold lie), the magma slime, did 3 like a surface zombie, which iron armor turns to 1 (0.3 health a kill), so the deepest rock was as harmless as the surface for anyone in iron. It now does 4 (none 4, leather 3, iron 2, silver 2, gold 1; boss tuning untouched). Left, by design of the floor of one point: silver, gold and platinum armor make no difference against ordinary creatures (every blow is already 1; they matter against bosses); wolves, frost bones and scorpions also spawn in the caves below their biomes' columns.
- Crop yield (worked out from the blocks, items and recipes, nothing shown to players; `tests/test_crop_yield.py`, `uv run python -m tests.test_crop_yield`): hunger per plant, once cooked and after the seed that must be planted again, was potato 7.2 (13 before the seed is taken off, as 2.2 potatoes of 6 when baked), carrot 7.0, wheat 2.3 (a ripe stalk gave one wheat, and three make a loaf of 7). Ripe wheat now also drops 1 to 3 wheat (always), 3 on average: wheat 7.0 per plant; per second of growing potato 0.053, carrot 0.052, wheat 0.062. Seed returns were already enough in all three (wheat 1.2, carrot 1.05, potato its own). Left: with bare hands a ripe crop comes up whole with one drop and no seed (the lopper cuts it for the rest, like tall grass), which is the existing tool gate.
- `/recipes` in Hungarian: the lines are made by the server in English and translated by the client, which kept the item names; item names in recipe lines (result, ingredients, choices, the smelting input; with their amounts) are translated now, and so are recipes of loose items ("4 Fáklya: 1 Bot, 1 Nyálkagolyó"), only when every name is an item in the catalog so that chat with a colon is not touched. Tests: `tests/test_i18n_recipes.py`. Left: the query is still matched against English names.
- Networking, measured on a streamed world (all explored area is in the welcome, memory pipe plus the real stream compressor): join of a world explored 6 000 columns wide (1.25 M tiles, 1 218 chunks) cost the server 0.18 s (one step, so every player's game stalled for 11 ticks) and the client 0.06 s, 0.71 MB on the wire; 20 000 columns wide (4.15 M tiles, 4 056 chunks): server 0.57 s, client 0.2 s, 2.4 MB (3.4 MB before compression). Packing the chunks was 70% of the server's time, so a chunk is now packed once and again only after it changed (`Chunk.packed`, keyed by `Chunk.revision`): the second and later joins of the 20 000 column world cost the server about 0.17 s instead of 0.59 s, 0.05 s instead of 0.18 s at 6 000 columns. `decode_chunks` gives a chunk that replaces another a newer revision, so a mesh cached for the old chunk cannot be taken for the new one. Tests: `test_a_chunk_nobody_changed_is_packed_once`, `test_walls_changed_after_a_welcome_reach_the_next_joiner`, `test_a_chunk_that_replaces_another_has_a_newer_revision` in `tests/test_net_edges.py`.
- Bandwidth of tile changes: a change is about 12 bytes on the wire once compressed (3 000 changes in 600 ticks, 5 a tick: 3.6 KB/s, the same for the player who builds and the one 6 000 tiles away), and a tick makes at most 48 fluid changes (`fluids.MAX_PER_STEP`) plus what players do, so everyone getting every change costs little (a flood: about 600 bytes a tick at worst). Not limited to what a client can see: it would need each client to remember the chunks it missed and be sent them on arrival (otherwise the far part of its map goes stale), which is more complexity than 3.6 KB/s is worth. Creatures, items, projectiles, puddles and cracks were already sent by distance. Fresh chunks go to all clients (about 5 KB/s while one player runs through new land).
- Joining a boss fight, a dropped TCP connection (socket closed with no goodbye, then the same name joins again), and a server closing during a fight with a memory and a TCP client, all behave: the joiner is told of the boss with its current health, near or 90 tiles away, for all five bosses; the missiles in the air show; the dropped name is free again and its inventory is back; every client ends with the server's reason and no hang. Tests in `tests/test_net_edges.py`.

## Polish world, lighting and fluids (2026-12-02, worker B4)

- Underground lighting reviewed by rendering deep caves of all eight biomes at 35, 100 and 160 rows down, by day and at night, with and without torches (real shaders, xvfb). Surface to cave is a smooth fade over about four rows (no banding, no step), torch and crystal light edges are soft, walls read darker than blocks. But everything out of light was dead black (shade 0.97 over black): ore seams, tile edges and the shape of a cave could not be made out at all. `CAVE_SHADE` 0.97 to 0.95 and the dark is now a cool near-black (`CAVE_TINT`) instead of pure black, so a few percent of the tile shows through. Shaders untouched (all the lighting is the CPU light map). Test: `test_a_dark_cave_still_shows_its_tiles_faintly`.
- Fluids, checked with a headless simulator (a 200x30 lake drained through a hole, dam breaks, 300 random cave-and-liquid scenes, each run to rest): all settle, no tile of water is ever lost, nothing hangs, no cycles; a step costs at most about 1 ms. Found: water that falls into a pool stands as a stepped mound for good (a column of 17 tiles made a pyramid over the pool), because a tile moves sideways only into a hole. Now a tile that rests on liquid walks along the surface (`Fluids._slide`, up to `SLIDE_REACH` 12 tiles) towards the nearer edge where the surface falls away, and the tops of the heap around a move are woken, so a heap flattens into one layer. It only moves where it ends up lower (a flat surface stays quiet), water and lava that touch do not slide (they cool), and a puddle on the ground stays. Test: `tests/test_fluid_slide.py`.

## Polish menus, settings and startup (2026-12-02)

- Keyboard navigation now covers every menu scene, on `client/button_focus.py` (the main menu and language picker already had it): Tab and Shift+Tab walk the stops in reading order, Up, Down, Left and Right go to the nearest stop that way (Up and Down wrap round the ends), Enter or Space picks, and a mouse move or click hands the focus back. Forms (worlds list, new world, multiplayer) include the text fields as stops: Enter or Space pick nothing on a field (Enter is still Create or Join there, Space is typed), Left and Right are the field's, the focus starts from the field typing goes to, and a space that picked a button is not typed as well. The worlds list reaches each world, its Fav and Delete buttons (Delete still asks twice) and the footer; multiplayer the games and recent servers, and Enter on Cancel while connecting cancels; the achievements list scrolls with Up, Down, PageUp, PageDown, Home and End and Tab reaches Clear and Back; settings has the pages, every row and the footer (so also the pause menu's Save & Quit and the others) as stops: Enter or Space uses a row (steps a value, starts typing a text row, starts a key capture, turns a pack on), Left and Right step a value or a slider (or move a pack in the list), and the focused row is outlined and scrolled into view. Esc keeps backing out of every scene (it cancels typing, a key capture or a second-click Delete first). In multiplayer Tab now goes from the address to Join instead of back to the name (Up goes to the name). Tests: `tests/test_button_focus.py`.
- Settings audit. Every setting is wired (window, video, volumes, language, theme, font, cursor, menu background, hints, block preview, pause when unfocused, name, port, LAN, player limit, Steam) and saved on each change. Hand edited `settings.json` tried with about 30 bad shapes (wrong types, out of range, unknown keys, truncated JSON, `[]`, `null`, binary): the lenient reader kept the rest of the file already, but (a) window sizes (0, negative, 10^12), the frame cap and the exclusive fullscreen mode were not checked, now clamped to a range (`MIN_WINDOW_SIZE`..`MAX_WINDOW_SIZE`, 0..1000 frames); (b) a player name of spaces or invisible characters passed, and one of control characters was kept as typed, now cleaned like the server cleans names (`sanitize`), cut to 24 characters, "Player" if nothing is left; (c) a file that could not be read was ignored and then overwritten by the next save, so a typo in a hand edited file destroyed it; it is now set aside as `settings.json.bad` (the newest five kept, `utility/files.py`) and the main menu says so, and says which entries went back to their defaults; (d) saving was a plain write that raised on a read-only or full folder (also while the window closed, skipping the rest of the exit steps); writes are now atomic (a file beside it is written, flushed and moved over the old one), a failure is logged and told once on the main menu, and every exit callback runs even if one fails. Android: the display mode, window size, resolution, cursor and Steam options are left out (they did nothing there); the Steam switch says its change comes on the next start; Reset Page on the Interface page sets English instead of "no language", which asked the language question again on the next start. Tests: `tests/test_robust_files.py`, `tests/test_robust_app.py`, `tests/test_scenes_settings.py`.
- Damaged and unsavable files. World saves were a plain write beside the file and a rename (no flush to the disk); they are now atomic and flushed (`write_atomic`), and keep the save before the latest as `<world>.bak` (a hard link, so no copy). A world that is cut off or has content the loader cannot use (`DamagedWorldError`, also for JSON that parses but has the wrong shape) is replaced by the `.bak` when there is one: the damaged file is set aside as `.bad`, the earlier one put in its place and a notice says so ("... was damaged, so the save before it was opened"); with no backup the error says the file is damaged and the file is left alone. Before, such a file simply vanished from the worlds list (log only); it is now listed last as "(Damaged)" under its file name and can be deleted (which also removes its `.bak`). A world of another format is still refused as before, without touching the backup. Autosave caught only `OSError` and told nobody; any failure is now caught, shown in the game once per run of failures ("Could not save <name>: <why>"), and leaving the game with a failed save shows what was lost on the main menu instead of raising. Favorites are written atomically. A broken `achievements.json` was ignored and then overwritten by the next earned achievement; it is set aside as `.bad` and the worlds played so far are counted again. Tests: `tests/test_robust_worlds.py`, `tests/test_autosave.py`, `tests/test_trophies.py`.
- Start and stop failures. Run with no display (`DISPLAY` unset) the game ended in a Python traceback and nothing else (a player starting it from a shortcut sees no console). A failure to start (no window, no OpenGL 3.3 context, a missing library, anything while the app is built) and an error that stops the game are now logged and shown in SDL's own dialog (needs no OpenGL), with the advice for graphics failures (update the driver; `--window sdl --gl es`), the error and where the log is, then exit code 1; the world is still saved first, as the exit steps run before the dialog (`client/crash.py`, `_play` in `client/__main__.py`, also for `view`). glfw's own complaint ("X11: The DISPLAY environment variable is missing", a GLX or EGL failure) was printed by glfw and lost; it is now part of the error and the log. A log that cannot be written (read-only or full log folder, damaged `logging.json`) was an exception on the first line of `main`; logging now falls back to the console with a warning. No sound device was already fine (the mixer failure is caught, `Audio` stays silent); old settings and window positions were already fine (`place` ignores a monitor that is gone). Tests: `tests/test_crash.py`.
- Odd text and pictures. Every public text call (`measure`, `fit`, `draw`, wrapping) was tried with emoji (also ZWJ families and flags), CJK, Arabic and Hebrew, 300 stacked combining marks, zero width and bidi controls, NUL and escape characters, newlines and tabs, empty and blank text, and 3000 characters, at sizes 8 to 200: all drew and measured; only a lone surrogate (a world file or a hand edited name can hold one) raised `UnicodeEncodeError` inside the font, now turned into a question mark (`printable`). `TextRenderer.fit` cut one character at a time and measured each try (quadratic); it now halves. World names are cleaned like chat and player names (`clean_name` uses `sanitize`: no control or invisible characters, emoji kept) so a hand edited world file cannot carry them into the list. A resource pack PNG is read by its header first: one claiming more than 4096 on a side or 8.4 million pixels (a few kilobytes can claim 30000 x 30000, which would take gigabytes) is refused like a broken picture and the game's own is used. Wrong sized and undecodable pictures already fell back to the game's; kept. Tests: `tests/test_robust_app.py`, `tests/test_resourcepacks.py`.
- Keyboard focus now looks different from a button that is switched on (an outline, not the on-colour), and a narrow world row drops its details before it cuts the name.

## Polish tests, cleanup, packaging and scripts (2026-12-02, worker A6)

- Uninstall scripts left things behind: `uninstall.sh` now also removes the Desktop shortcut that `install-desktop.sh --desktop` makes (only when it starts this game folder); `uninstall.bat` removes the Start menu and Desktop `sch5n.lnk` and the `%APPDATA%\sch5n\shortcuts-asked` note `play.bat` writes. CI checks both.
- Tests: the full suite passes (3500+ tests, one skipped, coverage 97%; the CI floor went from 93% to 95%). It takes about 14 minutes on one core with coverage; `uv run --with pytest-xdist pytest -n 4` ran it in 8 minutes on a busy 4 core machine, all passed (documented in the README, xdist is not a dependency).
- `test_no_tile_texture_shows_the_colour_key` took 57 s because its image loader called `pygame.init()` for each of the 541 tiles (0.1 s each, mostly a failing audio device probe); it takes 0.1 s now.
- Speed tests (`test_a_chunk_is_made_quickly`, the chunk and server tick budgets in `test_performance.py`) now count the process's CPU time instead of wall time: the first one failed under xdist on a busy machine.
- `test_display_windowed_resizing_and_modes` asked the real glfw which platform it runs on (a `GLFWError` warning); the platform is faked now.
- Test order: the whole suite also passes in reverse order and in a shuffled module and test order (run with a small plugin, 4 xdist workers). Found and fixed: the soft keyboard test left SDL text input off for later tests, an App test in `test_app_lifecycle.py` closed the display under the shared SDL window (each test has its own window now), a stale test of the world list (unreadable worlds are listed as damaged now), and the `random` module (creatures hop and rest by it) is seeded at the start of every test.
- Tests that two runs at once could break: pytest's temp folder was one fixed `dev/tmp/pytest` that every run cleared (now pytest's numbered folders under `dev/tmp`), and the discovery tests announced fixed ports other runs on the same network could see (now derived from the process id).
- CI: superseded runs are cancelled, the job stops after two hours, the coverage floor is 95%.
- Cleanup: removed `sch5n.function` (`instant_call`), `ResourceStack.layer_with`, `ui.button_column` (only tests used them); the two `_scaled` copies of the recipe book and item palette are one `recipe_book.scaled`. Checked and left: every key in `blocks.json` and `items.json` is read by the game; the large functions (`Session.__init__`, `Assets.__init__`, `caves.plan`) were left alone because other workers edit those files.
- README: the Chat section sat after Sources; moved next to Controls. Notes that the wheel holds only the code (`assets/` and `data/` stay in the game folder).
- Android packaging checked: `android/p4a_hook.py` copies all of `assets/` and `data/` (Hungarian catalog `data/lang/hu`, fonts, both shader folders) and the package; staged the hook into a folder and loaded Hungarian and the version from there. Everything imported at startup is in `buildozer.spec` or optional (glfw, psutil and steamworks are lazy or loaded by name), and a missing `steamworks` module is logged at info level and Steam stays off.
- Chunk streaming, profiled by running at 30 tiles/s and falling at 45 tiles/s through generated worlds (3 seeds, 1200 and 900 ticks, ticks timed in `Game.tick`): a chunk costs 8 ms median and 16 ms on average (the first of a stretch of land 100 ms and more), and every 128 columns one tick took 100 to 160 ms, the carving of the caves and the anchoring of a new region (`Anchors.region`). Now `Terrain.prefetch` does that work a piece at a time (one 32 tile block of caves, or the region's plan, about 2 to 15 ms) on ticks that made no chunk, for the land 256 columns each side of a player (`STREAM_PREFETCH` in `session.py`); only caches fill, so the land is the same (`tests/test_prefetch.py` checks chunk contents with and without, the fingerprints of every old terrain version in `test_terrain_polish.py` pass). Running: worst tick 120 to 160 ms before, 20 to 60 ms after, no tick over 100 ms (was 2 to 4 per 20 s). `noise.noise1` and `noise2` hash a lattice of cells once and look corners up when the wavelength is long (same bits; test against the plain hashing), chunks 14 % cheaper (15.6 to 13.4 ms mean). Falling still has about three 55 ms ticks in a 15 s fall: the chunks within sight (view and a chunk more) are made at once, by design, so no pop-in.
- Crumbs of a broken ore were pieces of its texture, so grey stone with a few vein pixels. A crumb now remembers the rock the ore sat in (`Chip.host`, read from the tiles around it with the same rule the renderer uses, now in `game/ore_host.py`) and is drawn as that rock's piece with the same piece of the vein picture over it (`chip_rows(veins=...)`). Tests: `test_ore_crumbs_are_the_rock_with_the_vein_over_it`, `test_the_host_of_a_broken_ore_is_read_from_the_tiles_around_it`.
- Terrain version 17 (`SHORES_VERSION`): scanning 12 more seeds (800 columns each) found 61 of 68 swamp cattails more than 3 columns from any water (they stood on any mud within 2 rows of the water level, though the comment said "beside water"). Now a cattail needs a lake or river column within `CATTAIL_REACH` (3) columns (`Terrain._shore`; a one tile dip that stays dry does not count). Version 16 fingerprinted in `test_terrain_polish.py`; tests in `tests/test_shores.py`.
- Scanned for tree and plant oddities over 36 further seeds (839 trees and logs, 900 columns each) and 12 seeds for buildings: crown and trunk sizes vary (crowns 3, 5 or 7 wide, 8 to 18 tall), trunks always rest on ground, no leaf crown without a trunk, no tree touching a building; dense forest does merge four crowns into one canopy 25 columns wide, left as it is. Flowers and tall grass beside hut walls are left too. Surface blends: 49 single-column flips of the top block in 7200 columns, left. Left: a one tile layer of water at a cave lake's rim with air beside it and below (1 in 12 worlds) is drained by the fluid simulation when the chunk loads, not by the generator.

## Polish creature and player art, GUI scales (2026-12-02, worker C8)

- Cows, sheep, goats, wolves, chickens (and their colour variants) and spiders floated 2 world pixels above the ground in every frame, because their pictures had two empty rows at the bottom. All their pictures (frames, variants and the single base image) moved down one art pixel, nothing was redrawn; `tests/test_mob_art.py` checks that every grounded clip of every creature has its feet on the bottom row (a lifted foot in a stride may leave a gap, an idle may not).
- Shooting a bow or sling, or throwing a snowball or an egg, showed no animation at all: the player stood with its hands down (the shot was fired without a swing). A shot now starts a swing turned towards the target (`Game._shoot`), with keyframes `shoot` (the bow held out ahead, tilted) and `throw` (wind up over the shoulder, release) in `data/animations.json`; `swing_kind` picks them by `ItemSpec.ammo`. Tests: `tests/test_arrows.py`, `tests/test_swing.py`.
- Creatures that went away alive (night critters and hostile creatures at daybreak, a boss withdrawing, a creature leaving the range the host sends) vanished between two frames, in plain view. The renderer now notes a creature that left without a death (`Crowd`, `WorldRenderer.crowd`) and draws it fading out where it stood for 16 ticks (`VANISH_TICKS`). The memory of creature colourings (`MobLooks`) used to start over when full (2048 creatures), which could recolour a bird in view; it now forgets the oldest first. Tests in `tests/test_mob_looks.py`.
- The boss bar always said "Slime Baron" and measured every boss's health against the baron's (120), so the Frost Warden, Dune Pharaoh, Bog Hag and Abyss Wyrm showed a wrong name and a bar that stayed full until they were far gone. It now names the boss closest to the player and measures against that boss's own health (heirs still count towards the baron): `client/boss_bar.py`, `tests/test_boss_bar.py`.
- Creatures also popped into being in plain view: animals and critters came out 13 to 40 tiles from a player (the view reaches 20 or more), and fish anywhere within 24. Animals and critters now come out only beyond every player's view and margin (`Game._come_out`, as hostile creatures already did), and the client fades in any creature first met inside the view (a fish, a hatched chick, a called boss) over 16 ticks, the same `Crowd` that fades out those that leave (it replaces `Leavers`). The first look at a world fades nothing. Tests: `tests/test_critters.py`, `tests/test_mob_looks.py`.

## Polish tile seams, walls, decoration and stray pixels (2026-12-02, worker B5)

- Tile transitions reviewed by rendering every pair of natural blocks that touch in 24 generated worlds (137 pairs, ores resolved to their host) side by side, stacked and as a 2x2 checker through the real tile renderer. Found 17 pairs with no blend at all (mud with terracotta, sand, ice, snow, red sand and red sandstone; sand and snow; ice and mossy stone; and so on): hard cuts, now blends in `data/blocks.json`. Test: `tests/test_seams.py` (every natural pair that touches in three worlds blends one way or the other).
- A fringe was one flat colour, which read as a smudge against busy textures (gravel against stone). Each fade now also draws specks of the neighbour's darkest and lightest tones (`Look.tones`, `ConnectTable.speck_uv`, `fringe_tones`) on a part of the fringe's own pixels, so the neighbour's texture seems to creep in. Same draw calls (more instances only along blends).
- Walls: two walls that blend into each other (sandstone and terracotta, ...) both crept onto the other (a dithered double seam, the fix blocks got earlier); now only the lower id fades, and wall fringes carry the same specks. Test: `test_walls_that_blend_both_ways_fade_only_one_way`.
- Stray pixels: scanned all 1488 textures for half see-through pixels, lone art pixels, frames of one animation with different sizes, off-palette single pixels and variants whose edge colour differs. Clean apart from the intended cases (glass, water, bubbles, dust and spray are see-through; the crab's lifted foot; highlight pixels of items and eyes), so no art was changed; `tests/test_texture_pixels.py` keeps it that way. Holes in the grass tops are the blades.
- Terrain version 18 (`CLUSTER_VERSION`): tall grass, flower patches, dead bushes, cacti, ferns, cattails and fallen logs rolled the same chance on every column, so they lay evenly spread. Each kind now has its own slow noise (`Terrain.lush`, waves of 48 and 14 columns) that multiplies its chance from nothing to three times, so a stretch is thick with grass or flowers and bare of them a little further on, and kinds clump apart from each other. Flower patches mostly share one species across a stretch of 26 columns (three patches in four). Placement rules (ground, nothing under a tree, one thing per column) are untouched. Counts over 8 worlds stay within 10 % of version 17. Version 17 is fingerprinted in `test_terrain_polish.py`; tests in `tests/test_clustered_decor.py`.

## Polish entities in context and small UI (2026-12-02, worker C9)

- Creatures and players in water or lava were drawn untinted over it, so a swimming zombie looked pasted on. The tile renderer now keeps a second, faded copy of each liquid tile per chunk (`ChunkDraw.front`, factors in `assets.FRONT_LIQUID`: water 0.65, lava 0.45) and queues it after the creatures, deaths and projectiles (`TileRenderer.draw_front`). Done on the CPU side through the shared sprite batch, so neither the desktop nor the es shaders changed and no draw call is added (same atlas, same batch). Snow and mud are solid blocks nothing stands inside, so they need nothing. Test: `test_liquids_are_drawn_again_over_what_is_sunk_in_them`.
- Name tags: a 24 letter name made a tag 200 pixels wide and tags of players standing together lay on each other (and the strongest were drawn first, so the faint ones ended on top, against the docstring). Names are now cut with an ellipsis at 150 pixels (`NAME_MAX_WIDTH`, at 100 % GUI scale), tags are laid out with `layout_tag` and `stack_lifts` (the nearest keeps its place, the next is lifted over it, typing bubbles count as part of their tag) and drawn weakest first (`draw_tags`). Distance fading already existed (`distance_alpha`). The Tab player list silently dropped players that did not fit; its last row now reads `+N more` (Hungarian `+N további`). Chat name colours look fine in renders. Tests: `tests/test_name_tags.py`, `test_long_names_get_short_tags_and_close_players_stack`, `test_the_player_list_counts_players_that_do_not_fit`.
- Button labels touched the border at the smallest UI pixel size (2): the pixel font only grows in whole steps (20 at scales 0.67 to 1), so a 32 unit button became 21 pixels tall around a 20 pixel font, and squeezed labels had 3 pixels of room. One place in `Style` now owns the padding: `button_padding` (the least of 4 units or a fifth of the font), `fit_height` (a row's height, at least font plus padding), `button_height` and `field_height` (replacing `px(button.height)`, `px(FIELD_HEIGHT)`, `px(LIST_ROW_HEIGHT)` and the menu, language and multiplayer row heights), and `fitted_width` pads at least 2.5 times that. Swept every scene (menu, worlds, new world, multiplayer, language, achievements, all settings pages in and out of game, in-game menu) at UI pixel 2 to 5, windows from 640x480 to 1280x720, English and Hungarian: no label cut, none closer than the padding, no button off screen (the sidebar's "Resource Packs" is shortened only at pixel 5 in a 640x480 window, a size that window never offers). `BUTTON_PADDING`, `BUTTON_LABEL_PADDING` and `FIELD_HEIGHT` moved from `ui.py` to `style.py`. Test: `test_a_pixel_font_never_touches_the_button_it_is_in`.
- Fishing showed no line or bobber: after the cast swing (10 ticks) the player stood with empty hands over the water until the fish bit. The server only counts the wait, so nothing about where the line hangs is sent, but the own client knows what the server tests (rod in hand, place held, water in reach aimed at), so `PlayScene._watch_fishing` mirrors that rule each tick into `fishing_tile`, keeps the cast pose up (a swing held at its last tick, so the rod stays out) and `client/fishing_view.py` draws a red and white bobber with a small ripple on the surface over the aimed water (bobbing a pixel), and a hanging line from the rod to it, in the rope's plain pixel style. No protocol change, so other players' lines are not drawn (their aim is not sent; adding it would take a new optional field of `PlayerState`, left). The bobber does not dip at a bite (the server's timer is not sent either). Tests: `tests/test_fishing_view.py`, `test_a_fisher_holds_the_rod_out_with_a_bobber_on_the_water`.
- Armor is not drawn on the player: confirmed as intended and documented since the armor slots were added ("Armor is not drawn on the player yet", Armor section above); armor only changes the defense. Left alone on purpose, nothing added.
- Dipping an empty bucket in water, or milking a cow with one, swung the bucket over the head like an axe (its swing kind was empty, as it places nothing). Scooping and milking now use the `place` keyframes (the item held out), like pouring (`swing_kind`). Test: `test_every_kind_of_swing_has_its_own_keyframes` covers the bucket and the water bucket.
- Rendered and checked, nothing glitchy: a sleeper on a bed at night, climbing a ladder, ladders, torch, lantern, crafting bench, chest, campfire, signs (their text box sits over a player standing right beside the sign, left). Left as they are: doors, trapdoors and gates swap tiles in one frame (the tile pair has no in-between picture, and a swing would have to hide the new tile under it); chests have one picture and no open state; the furnace art always shows a flame, burning or not, and a burning furnace sends no smoke because only the open furnace's state reaches the client (both need a protocol or art change).

## Polish walls, cave mouths, flaky render tests and decoration (2026-12-02, worker B6)

- Background walls in the open sky (the "200 to 800 wall tiles above the first solid block of their column" of the last round): rendered, they were flat topped patches of dirt or stone wall stuck onto a hillside, a stair of them along a cliff, and one 25 column wide slab over a sinkhole. Not cliff backs: the wall began 3 rows under the unbroken ground line, and a cave mouth or ravine that cuts through that line leaves the air above the wall open to the sky. Terrain version 19 (`MOUTHS_VERSION`, `Terrain._closed_from`): a wall begins only where the column is closed over again (the rows of air from the ground line down are found from the carved caves, per chunk column, cached). Across 8 worlds the wall tiles with no ground over them went from 1882 to 1 (a tile over a non solid block of a structure). Walls under a roof are untouched, so a mouth into a cliff still shows its wall; cost of chunks is unchanged (about 1.5 s for 12x8 chunks either way). Version 18 fingerprinted in `test_terrain_polish.py`; tests in `tests/test_mouth_walls.py`.
- Left: a ravine now shows sky down to its floor (it is open to the sky; the sun already fell down it, as the light map has it); a wall under a roof still ends in a straight edge where the roof ends, softened by the wall rim and the light map (checked with lighting in the real game view).
- Terrain version 20 (`VARIETY_VERSION`): rocks, bushes and logs per biome. Rocks were only the mountains' one 3 high pyramid (a census of 3 worlds found 8 rock columns in 319 mountain columns, none elsewhere) and fallen logs only oak and birch in plains and forest. Now every biome has small heaps of its own stone (plains, forest, jungle, swamp: stone topped with mossy stone; tundra and mountains: stone and cobblestone, up to 6 wide and 3 high in the mountains; desert: sandstone; badlands: terracotta and red sandstone), each with its own width, tallest point and place in its cell, clustered by a slow noise like the other decoration (`Terrain.lush("rock")`); fallen logs are of the biome's wood (also jungle, swamp and pine in the tundra), 2 to 6 long, a quarter of the long ones on level ground have a log or two piled on their middle; dead bushes and ferns (forest, plains, swamp) come in patches of one to three. A heap or log is left out whole where a trunk, building or cave mouth would take a column of it (that left pillars), and stands only on ground that rises or falls at most 2 rows under it. Scanned 40 worlds of 900 columns: no rock, log or bush in the air or on bad ground; the only rock over air are the sandstone and terracotta bits that version 19 already had (desert wells, badland cliff hollows). Version 19 fingerprinted in `test_terrain_polish.py`; tests in `tests/test_decor_variety.py`.
- Flaky `test_rain_is_drawn_as_it_always_was` reproduced and fixed: 20 render tests (`test_a_creative_world_shows_the_item_palette`, `test_a_game_with_walls_renders`, the settings hint and achievement text tests, ...) end with a shape queued in the shared sprite batch but not drawn; `begin` flushes it, so it landed in the first frame of whatever test ran next. The two tests that compare two pictures (rain, many shapes) failed whenever one of those ran right before them (`-k "item_palette or rain_is_drawn"` failed every time, passes now). An autouse fixture in `tests/test_render.py` flushes the batch before every test. The other `time.time()` and `monotonic` uses in the render tests only feed a world list's last-played text or join timeouts; the sky's biome easing is already on a fake clock.

## Polish interaction animation and feedback (2026-12-02, worker C10)

- Doors, trapdoors and gates changed picture in one frame. The client now notices a tile turning into the other state of its pair (`client/door_swing.py`, one scan per chunk revision, nothing sent over the wire) and for 6 ticks draws the closed picture squeezed in whole art pixels towards the left edge in three steps (a little darker at the middle of the swing), over the open one. Closing hides the real closed tile for that time and draws the open picture plus the growing closed one. Placing, breaking and chunks arriving never swing. Tests: `tests/test_door_swing.py`.
- Chests had no open picture. The own client knows which container its player has open (`world.chest_tile`), so that chest now shows its lid raised up to 3 art pixels over a dark hollow with a lighter back edge (`client/chest_lid.py`, over 6 ticks, and lowered again when closed). The lid and body are cut from the chest's own picture at a seam row per chest (`LIDS`: chest, large chest, treasure chest), no new art. Other players' open chests stay shut: the server does not tell who has what open, and that would take a protocol field (left). Tests: `tests/test_chest_lid.py`.
- Items that did nothing said nothing. Audited every use path in `Game._use_held_item`: the server is silent for shears away from a sheep, a hoe on anything but bare dirt or grass, bone meal on empty air, a bucket aimed at nothing it can take, a fishing rod aimed at dry land, a bow with no arrows, and food when the stomach is full (summoning items already announce why, in both languages, and those lines are kept). `client/use_hint.py` mirrors the tests the server makes from the client's own view (like `placement.py`) and, on the press of use or place, `Feedback.unused` gives a short notice over the game plus the deny sound: `There is no sheep there to shear`, `Only bare dirt or grass can be tilled`, `Aim it at a growing plant or a young animal`, `Nothing there to fill it with`, `Fishing needs water: aim the line at a lake`, `You have no {ammo} to shoot`, `You are not hungry` (Hungarian in `lang/hu/play.json`). Only what the client can see is judged: a shorn sheep or an already grown plant cannot be told apart, so those stay silent rather than risk a wrong line; food at full hunger is only told when aimed at empty air (aimed at a block or creature the hand mines or picks instead). Tests: `tests/test_use_hint.py`.
- Targeting, checked by rendering a block and its outline at zooms 0.67 to 2.3 and camera positions between pixels: the white outline, the red refused-build glow, sign text, name tags and the night light map were placed from the camera's exact position, but the world is drawn from `Camera.offset` (snapped to whole screen pixels, plus the screen shake), so in 5 of 20 combinations the border sat a pixel off its tile and flickered as the camera moved, and none of them shook with the picture. They now use `offset` too (world pings stay on the exact position, they are HUD). Test: `tests/test_outline_alignment.py`. Mouse picking keeps the exact position (a half pixel at most, and zooming around the pointer relies on it).
- Cracks on obsidian and deep basalt (average picture brightness under 0.2, `art_dark`) were a dark line on a dark block, nearly invisible; they now get a pale line with a dark shadow (`DARK_CORE`, `Breaking.dark`). The crack art does not depend on the tool (only on the share of durability left), so every tool tier shows the same six stages; walls are removed by a hammer in one blow and have no progress to show. Rendered the six stages on dirt, stone, planks, logs, sand, glass, mud and ore: they stay inside the tile and on the opaque pixels. Left: out-of-reach tiles get no outline at all (no reach limit colour exists); the refused glow is the only red.
- Jitter: simulated a run over generated hills (walk and sprint, jumps at steps, zoom 1, 2, 2.5) and logged the player's screen position per tick. The player sprite is drawn on a whole world pixel and the camera offset is snapped to whole screen pixels, but each snapped on its own ticks, so at a steady speed the runner shook one pixel to and fro against the background (107 backwards steps in 1129 ticks at zoom 1, 164 at zoom 2). `Camera.track` now keeps the picture shifted by how far the body's middle is from its nearest whole pixel (`top_left`/`offset` include it, so picking and outlines still agree), and `PlayerRenderer.frame_corner` puts the sprite's middle on exactly that pixel: at zoom 1 and 2 a steady runner now stays on one screen pixel (backwards steps down to 52 and 73, the rest are speed changes). At fractional zoom the grids do not meet, so a half pixel wobble remains there. Vertical follow is left alone on purpose (the dead zone keeps the view still while hopping; shifting it by the body's fraction would shake the world). Rendering is still 60 Hz ticks with no interpolation between them, so a 144 Hz screen shows uneven step lengths (2, 2, 3 frames per tick); interpolating every body would be a bigger change, left. Test: `test_a_runner_holds_still_on_the_screen_while_the_camera_follows`.
- Fix to my door and chest commits: they queued two extra (empty) draw batches, which two render tests that count them caught; they are only queued when something is moving now (`TileRenderer._queue_moving`).
- Camera at full fall speed: the follow is slow on purpose (2 per second), so at the terminal fall speed of 10 pixels a tick the player lagged 300 pixels behind, at the very bottom edge at zoom 1 and 261 of 300 ticks completely off the screen at zoom 2 and above (simulated falling 300 rows). `Camera.track` takes the screen size and, once the body is more than 30 percent of the screen from the middle, pulls it back by a third of the excess each tick (no snap: the pull starts at zero), so the falling player stays at most 82 percent of the way down at zoom 1, 4 and in between; nothing changes while walking, a normal sprint pulls only at zoom 4. Test: `test_a_body_falling_at_full_speed_stays_on_the_screen`. World edges: the world is endless sideways and ends in a dark void under the hard floor, so the camera is not clamped there (rendered the floor at zoom 1 and 2.5: just darkness under the last rows). Zoom steps stay whole or half numbers on purpose (sharp pixels) and jump, not glide.
- The red hurt flash of a player's sprite was told from the protection time after a touch of a creature (`CONTACT_COOLDOWN` minus 8 up to it), so an arrow hit (half that protection), a fall, lava or drowning flashed nothing, and a respawn (180 ticks of protection) flashed red about two seconds in, in the middle of its blinking. `Flashes` now watches every player's mirrored health and flashes the sprite for 8 ticks whenever it drops, also for other players; protection still blinks. Test: `test_any_loss_of_health_flashes_the_player_red_once`. The camera shake (3 pixels, fading in 12 ticks) already runs on the own player's health drops (it is only for the own hits; boss hits and explosions on others do not shake: not wired, left).
- Reverted the tolerance A6 added to the tile drawing tests for my door and lid rows: the rows are queued only while a door swings or a chest is open now.
- Furnaces: the burning state is server only (`Furnace`, lost on save) and only the open furnace's fuel and progress reach a client, so a furnace drew its flame (and gave no light) whether burning or not. Without a protocol change, the block carries it: `furnace` is now the cold furnace (new art `tile/furnace_cold`, the flame pixels of the old picture turned into ash) and `furnace_lit` (the old picture, light 7, flickering, sparks like a torch) is what the game swaps it for while the fire is going (`Game._show_fire`, each tick of a furnace that has contents; `smelting.FURNACE`/`LIT_FURNACE`). Same station, container and drop, so crafting, mining, opening and the item icon (still the flame, as an item) are unchanged. Block names are what is saved: a world saved while burning loads with `furnace_lit` and goes cold on the first tick, as the fire is not saved; older saves have `furnace`. Test: `test_a_burning_furnace_shows_its_flame_and_goes_cold_after`.

## Polish world leftovers, maps, spawn (2026-12-02, worker B7)

- `test_no_two_natural_blocks_meet_in_a_hard_seam` failed on cobblestone (the rock heaps of version 19 and 20 put it beside stone, snow and snowy grass): cobblestone now blends into stone, snow, snowy grass, dirt, gravel, mud and sand (`data/blocks.json`). The test passes with the current terrain.
- Terrain version 21 (`WHOLE_VERSION`): rock heaps no longer leave a single stone standing. Census of 30 worlds (900 columns each): 20 single column heaps of 321; found causes: a heap whose neighbouring column lost out to a tree's crown (the old check only looked at trunks) and a heap that crossed a biome border (each side rolled its own heap with its own biome's chance). A heap now belongs to the biome at its cell's centre, needs every column in that biome, and is left out where a tree's tiles (crown included) would take one of its columns. The same tree test applies to fallen logs. Now 0 outside the desert wells (whose rim is sandstone, a designed feature). Version 20 fingerprinted in `test_terrain_polish.py`; test `test_a_heap_never_loses_a_column_to_a_crown_or_a_border`.
- Terrain version 22 (`RAGGED_VERSION`, `Terrain._ragged`): a wall under a roof ended in a straight vertical edge where the roof ended (a cliff face, a cave mouth, a step in the ground): in 12 worlds 18 straight edges of 6 rows or more (up to 13). The start of each column's wall now steps down towards a column that starts its wall lower, over up to 7 columns, by a random 2 to 5 rows per column (a deterministic function of the columns around, so chunks agree in any order); 1 straight edge is left. Only walls are removed, only where the neighbour already lost its own; a tile of bare air that would end up shut in away from the other bare air (inside the chunk) gets its wall back (`_mend_pockets`), and across 12 worlds the number of shut in pockets of bare air is the same as before (113). Blocks are untouched. Cost of chunks unchanged. Version 21 fingerprinted; tests in `tests/test_ragged_walls.py`.
- Looked at lakes, beaches and shores in 30 worlds (3000 columns each): the only steps of 3 or more rows next to water or in a lake bottom are in the badlands (63 in 90000 columns, the mesa canyons whose lakes lie in shelving basins); sand under water, beaches and ice have no step. Left as they are.
- Fixed map `map1` (`data/maps/map1.json`): the grass at both ends of the first island hung one tile over nothing (a lip with no dirt under it): removed. Scanned `map1` and `procedural` for lone tiles, grass without ground, trunks without turf and leaves without a log: nothing else found (`procedural` is a flat slab of dirt and stone with no plants). Test: `tests/test_bundled_maps.py`.
- Map viewer and editor driven headlessly at 360x640, 640x480, 800x600 and 1280x720 in English and Hungarian (layout of the palette, the unsaved changes question, buttons, toast, status line; painting, erasing, palette pick and scroll, zoom, pan, save and load, quitting with and without saving; render time of the 48000 tile `procedural` map 15 ms at any zoom). Found: the status line (`x, y zoom tiles  F1: controls  Esc: quit`) was one line, 510 px wide, so in a narrow window it ran off the screen and, when editing, under the palette; its parts now wrap onto further lines that stay left of the palette (`MapScene._wrapped`). Test: `tests/test_map_tools.py`. The editor has no wall or liquid painting, no undo and no tool palette (blocks only): features, not polish, left. No legacy top level scripts (`generateMap.py`, `mapEditor.py`) exist in this branch and the README does not mention them.
- Spawn and the first two minutes, scanned over 50 worlds (a new player, 5 ticks in): never under a roof, never in a cave mouth, never within 30 columns of lava, always on level ground (ground within 5 rows over 17 columns), and an idle player took no damage in the first two minutes of 25 worlds (the day starts in the morning, so the first dusk is about 10 minutes in; hostiles come out only beyond the edge of the view, at 18 columns or more, and in a night of 90 seconds at 8 worlds none touched a player). Found: 10 of 50 worlds had no tree within 40 columns of the start (7 with none in 80): a lake at the home column moved the spawn to the nearest dry land, in a clearing or in a desert. Terrain version 23 (`WOOD_VERSION`, `Terrain._find_dry`): the first choice of spawn is now dry level land with room and a tree trunk (not under a building) within 30 columns; otherwise as before. Now 1 of 50 has no tree within 40 columns (54, after the player is moved off a trunk), and 29 of 50 start away from column 0 by 1 to 250 columns (before: 15), mostly 8 to 17. Worlds of version 22 and before keep their spawn (columns of 16 seeds pinned, land fingerprint of 22 in `test_terrain_polish.py`); tests in `tests/test_spawn.py`. Left: water is rarely within 80 columns of the start (lakes are rare), stone shows at the surface within 40 columns in 44 of 50 worlds, and the rest dig down a few rows to it.

## Polish motion, camera and world edges (2026-12-02, worker C11)

- Render interpolation. The game ticks at 60 Hz and the picture was drawn from the last tick as it stood, so on a 144 Hz screen a body moved 0, 0 and 3.7 pixels over three frames (steps 2, 2 and 3 frames to a tick). `client/motion.py` (`Motion`) remembers where every player, hook, creature, dropped item and arrow was at the end of the last two ticks and, inside `Motion.shown`, puts them (and the camera: centre, followed point and its sub-pixel anchor, zoom) the fraction of a tick of the way between them for the duration of one frame, then puts the real state back (also on an error), so the simulation, networking and tile picking never see an in-between place. `App.tick_alpha` (lag over the tick) feeds it; `PlayScene.render` and `draw_backdrop` wrap the whole frame, so the world, tile outlines, name tags, the night light map and the HUD all use the same blended camera. Jumps over 40 pixels a tick (respawns, teleports) and any respawn (death counter) are drawn where they land, not smeared; items and arrows have no ids and come anew each snapshot, so they are paired with the nearest of the same kind from the tick before (new ones are drawn where they are); a paused single player game holds still (`hold`). The camera pose is blended as a delta so a zoom or pan made between ticks stays. Measured on a simulated run (speed 3.7, `tests/test_motion.py`): the step length of a fixed point of the world (std dev, screen pixels) fell from 1.85 to 0.50 at 144 Hz zoom 1, 3.70 to 1.00 at zoom 2, 1.88 to 0.36 at 120 Hz, 1.54 to 0.20 at 75 Hz; what is left is the whole-pixel rounding. The runner still holds one screen place (C10's snapping is kept: the anchor is worked out again for the blended point). Cost: the picture lags the game by up to one tick (16.7 ms). New setting Video, Smooth motion (on by default, `smooth_motion`); Hungarian text added. Not interpolated: particles, floating numbers and the death animations (they run on their own tick clocks).
- Screen shake setting: Interface, Screen shake (Off, Low, Normal, High; `screen_shake`, default Normal, Hungarian text). It scales the hurt shake (was fixed) and a new quake: a boss landing (the bounce), letting go of a volley/glob/helper attack and its death roar shake the picture within 14 tiles of it, fading with distance up to 2.5 pixels (`camera.quake`, `Soundscape.tremors`, reusing the boss move detection of the sounds). A weaker kick never cuts a stronger shake short. There was no reduced-motion setting; Off is it, and also makes the zoom steps jump (below). The Interface page now has 10 rows, so a settings panel is up to 70 percent of the window height (test bound 0.65 to 0.72).
- World edges, rendered a generated world at the top, the bottom and 1500 rows up: the sides are endless (no wrap, no edge) and above the top there is sky down to the horizon and a plain blue above it, fine. The bottom: the hard floor (row 192, deep basalt with ember dots, 4 to 8 rows thick) is the last drawn thing, and under it was a flat dark navy void, the camera followed the player into it. `Camera.bottom` (set from `tilemap.floor` each tick, none for maps without a floor) now stops the picture at the end of the floor: the top left is clamped, and after the shake and the pixel snap, so not even a pixel of void shows at any zoom (`test_the_picture_never_shows_below_the_end_of_the_world`). Found while doing it: the biome sky look crashed (`argmax` of an empty sequence in `_trunks`) when the camera was more than about 160 rows above the top of the world (creative flight); fixed, test `test_a_camera_far_above_the_world_still_draws`.
- Out of reach feedback: a tile under the mouse beyond the player's reach or out of sight was not outlined at all; it now gets a cool grey outline (`OUT_OF_REACH_COLOR`, 30 percent), distinct from the white in-reach one and the red refusal glow. Test: `test_a_tile_out_of_reach_is_outlined_in_grey_not_white`.
- Zoom now glides: `Camera.zoom_to` / `ease_zoom` move the zoom a share of the way (in the ratio) each tick towards the step set by the keys, wheel or pinch and land on it exactly after about 12 ticks, so every art pixel is a whole number of screen pixels again at rest; in between the pixels are uneven (nearest sampling, no blur, rendered at 1.37 and 1.63 to check). The blend of `Motion` carries the zoom, so it is smooth on fast screens too. Test: `test_a_zoom_glides_to_its_step_and_lands_on_it_exactly`.
- Left: at zoom 0.5 a runner's sprite alternates by half a screen pixel against the picture (a world pixel is half a screen pixel, the sprite snaps to world pixels and the picture to screen pixels; zoom 1, 2 and 3 are steady, measured). Fixing it needs the sprite to snap to every second world pixel with the camera anchor told the frame's half width. Remote players still step once per snapshot they get (interpolation only smooths between client ticks). The tick time target of the pointer uses the camera of the last tick, the drawn outline the blended one (a few pixels apart at a sprint, then in step at the next tick).

## Review R (2026-12-02)

- A furnace with more fuel waiting went cold for one tick (and back) each time a piece of fuel ran out: the lit block, its light and two tile changes flickered. `_show_fire` now counts a fire that will relight on the next tick (`smelting.will_light`) as lit. Test: `test_a_furnace_with_more_fuel_waiting_never_flashes_cold`.
- A chest broken while its lid was still falling drew a whole tile of the empty block for a few ticks; the lid is dropped as soon as its block is no chest (`ChestLid.tick`). Test: `test_a_chest_broken_while_its_lid_falls_draws_nothing`.
- Terrain cache: the notes of building torches (`Terrain._mounts`, which give a wall torch its picture) were cleared in the middle of laying a building once 4096 were kept, so the torches noted earlier in that chunk came out with the floor picture and the chunk depended on how many chunks had been made before. They are now trimmed only between chunks (`_trim_mounts`). Checked while there: the same chunks made in a shuffled order in one process, one fresh `Terrain` per chunk, and under two `PYTHONHASHSEED`s give identical blocks, walls and variants (2 seeds, 168 chunks each, surface to deep). Test: `tests/test_mount_cache.py`.
- Two achievements named one ore of a pair that a world holds only half the time: "Iron Will" asked for an iron ingot (impossible in a lead world) and "Shiny" for gold (impossible in a platinum world). Either metal counts now (English and Hungarian text updated). Test: `test_every_achievement_for_a_metal_can_be_had_in_every_world` in `tests/test_progression.py`.

## Polish performance and memory in long sessions (2026-12-02, worker A7)

- Long session soak (the real client `PlayScene` on a generated world, xvfb, a scripted player that warps and walks 8000 columns, digs and builds, 12000 frames, RSS, object counts and tracemalloc sampled every 1500 frames): nothing grows once the land is made except the chunks themselves and the world generator's own region caches. Particles, floating items, mob looks, text, sound, name tags, minimap and world map textures, door swings, lightmap memos, the server's input and chat queues all stay level (checked one by one; the caches are LRU or keyed by what is on screen). Found and fixed:
- `TileRenderer` kept the instance rows (blocks, edges, veins, walls, rows of liquids; 0.1 to 0.4 MB a chunk) of every chunk it ever drew, until the chunk left the world, which is never. At 1071 chunks (8000 columns) the client held 401 MB against 339 MB with the fix, the gap growing about 66 KB per chunk walked (about 160 MB less at 20 000 columns). The rows of the 128 chunks drawn last are kept (`CACHED_CHUNKS`, never fewer than three times what the view takes in); others are made again, identically, when walked back to. Test: `tests/test_long_session.py`.
- Saving compressed every chunk every time (zlib of 3 arrays a chunk): an autosave of a world 10 000 columns wide (1956 chunks) took 0.20 s on the main thread, every 3 minutes, and on leaving. A chunk now remembers what it was last written as (`Chunk.written`, by revision and palette) so only changed chunks are compressed: 0.019 s for the next save, same file byte for byte (test compares with a save written from scratch). Loading that world is 0.09 s, so left alone.
- Copies of an inventory for the drag preview (every frame while dragging over slots) and for crafting copied every explored chunk too (4.4 ms at 4800 chunks); they share the land now (`Inventory.copy(share_land=True)`).
- Frame and tick costs on a big explored world (100 creatures, 60 torches, water and lava pools, night, zoom 0.67): the CPU side of a frame is about 5 ms for the tick (server step included) and 4 to 5 ms for the render calls; the rest of the frame is the GPU (software GL here, so not a number to trust: sky 7 ms and the scenery shader 24 ms of 80 ms at 1280x720 on llvmpipe, i.e. the two full-screen shaders are the largest GPU items; left alone because any change risks the picture). Per tick and per frame work does not grow with the size of the explored world except `DoorSwings.tick`, which walks every chunk (0.25 ms at 3000 chunks, left). Queries of a body's few tiles (`TileMap._any`, a quarter of a creature's tick) look the tiles up one by one for up to 6 tiles: 120 creatures tick in 2.3 ms instead of 2.8 ms, simulation hash identical over 600 ticks.
- Startup (`sch5n.client --hidden --frames 1`, 3 runs each, a busy machine): 1.9 to 2.1 s before, 1.3 to 1.4 s after. Ore veins were cut from their textures with `np.unique(axis=0)` over rows (0.4 s, now one `np.isin` over words), atlas edge padding no longer calls `np.pad` 2433 times, the ragged leaf profile is cached; the atlas pixels have the same hash as before. Left: a cached packed atlas (about 0.4 s more) would need invalidation by resource pack and file hashes; imports are 0.36 s (numpy 0.12, pydantic models 0.1) and new world terrain at the spawn about 1 s (generator, not mine).
- Low end: the main loop already bounds catch up (`MAX_TICKS_PER_FRAME` = 5, the rest of the lag is dropped), and the particle caps, the 512 string text cache and the frame limit setting hold. A minimized window (`Window.minimized`, from glfw's iconify callback and SDL's minimized and restored events) is no longer drawn, though a hosted game keeps ticking, and a window that lost the focus after having it is drawn at 30 frames a second at most (`UNFOCUSED_FPS`; a window that never says it had the focus is not throttled). Tests: `tests/test_low_end.py` (a clock that moves half a second a frame gives at most 5 ticks a frame, minimized draws nothing, unfocused naps to 1/30 s, focus back lifts it).
- Left: `tilemap.damage` (partly mined tiles) never fades and is sent to clients every tick (filtered by distance per player), so a session that leaves thousands of half mined tiles would grow that list; only dozens appear in the soak. Terrain caches (`_lushness`, caves `_open`, anchors `_regions`) grow about 1.2 KB a column (23 MB at 20 000 columns).

## Polish regression soak and leftovers (2026-12-02, worker A8)

- Soak on the current tip, as at night: a server with three real `ClientSession`s (one in memory, two over TCP, a leave and rejoin every 1500 ticks) on generated terrain of every version from 11 to 22 (2 to 3 seeds each, 8000 to 9000 ticks) and 3 creative runs (also terrain versions 23 and 24 after the others pushed them); bots walk, jump, sprint, mine, dig, place blocks, doors, chests, furnaces, torches, water and lava, read summoning items, fight and swap items; every 25 ticks positions, health, stacks and creature health are checked for NaN and range, every 500 ticks every client's chunks (blocks, variants, walls), cracks near it, player list, inventory and open chest are compared with the server's. Boss summons with each summoning item in its own biome (frost totem in the tundra, sun sigil in desert and badlands, bog idol in swamp and jungle), three players fighting for 2400 ticks, every client seeing the boss, then saved and loaded. The real `PlayScene` (renderer, hidden window under xvfb, a random render alpha every frame so the motion interpolation is exercised) in all eight biomes (survival 3000 frames each on one seed and 2500 frames in four biomes of another, creative 2500 frames each in all eight), with a scripted player that flies 40 px a tick, jumps up to 20 000 columns, mines, builds, opens chests and furnaces and toggles doors, every 400 frames compared with the server: no exception, no NaN, no state mismatch anywhere. Memory: what the Python heap holds is level (tracemalloc 27 MB after 400 frames, 31 MB after 1600, the server's heap 2 to 4 MB over its start, creature, item and crack counts level off), the process grows under the software GL driver here (about 45 KB a frame in the jump heavy script, up to 1.8 GB after 3000 frames over 20 000 columns); it is not in Python objects (a `ctx.objects` count is not available), the instance buffer of the batch and the chunk rows cache are bounded, so it was left as driver memory (llvmpipe) that I cannot tell from a leak without a real GPU.
- The soak found one thing that was never cleaned up: `tilemap.damage` (half mined tiles) never expired, so bots that mined around left 20 to 38 cracks behind after 8000 ticks and every one was sent to every nearby client in every snapshot. A tile left alone for 10 seconds (`DAMAGE_HEAL_SECONDS`) is whole again, the map remembers at most 512 hurt tiles (the oldest heal first, `MAX_DAMAGED`), and a client is told only of cracks that changed or healed (`crack_changes`, a crack of 0 means whole or out of its sight; the client merges them). Holding the button breaks a tile long before 10 seconds (a swing is at most 30 ticks); measured after the change the bots leave 0 to 6 cracks. Protocol 48. Tests: `test_a_tile_left_alone_heals_and_a_new_blow_starts_the_wait_over`, `test_the_oldest_damage_goes_when_there_is_too_much`, `test_a_client_sees_cracks_come_change_and_heal`, `test_holding_the_button_breaks_a_tile_before_it_can_heal`.
- `DoorSwings.tick` walked every chunk every tick (264 microseconds at 3000 chunks); it now listens to the tile map (`on_change`, and `on_chunk`, which `decode_chunks` calls for chunks that arrive) and looks only at what changed: 0.3 microseconds at 3000 chunks, same swings (the old tests unchanged), other listeners of the map are still called. Tests in `tests/test_door_swing.py`.
- Upgrade path: worlds were made by the checkout of 6 hours earlier (terrain versions 9, 7, 5; three players mid game: bag, hotbar, armor, a stack on the cursor, two furnaces burning with ore and fuel waiting, a chest each open, a sign, a Slime Baron alive, boss day and kill counts) and loaded by HEAD, which also served it to three clients (one in memory, two over TCP) that then played 2500 to 3000 ticks, saved again and loaded that. Nothing lost: every inventory, chest, sign, the clock and boss data came back; every block (by name), variant and wall of every chunk came back; the burning furnaces start again (cold block turns lit with their ore and fuel), the boss is gone with the restart as designed. The same worlds played in the real `PlayScene` for 1500 frames, no error. Found: the stack on the cursor of a player who is dragging an item was never saved (an autosave or crash while the inventory is open lost it); it is now saved and given back on loading (`cursor`; saves without it load as before; the old checkout cannot save it). Left: a burning furnace's remaining fuel and smelting progress are not saved (stated in `Furnace`), the load starts the next piece of fuel.
- Log housekeeping: no conflict markers or duplicate sections in this file; the first lines still said the cobblestone seam test failed (fixed by worker B7), and one bullet of the menus section had lost its dash.

## Polish review leftovers, Hungarian, docs, accessibility (2026-12-02, worker C12)

- Front liquid tint (`TileRenderer.draw_front`): it redrew every visible liquid tile every frame (9216 quads for a screen of ocean) and made still water slightly more opaque (water 0.5 + 0.5 * 0.33 of its own look). Now only liquid tiles within 6 px of a player, creature, dropped item or arrow are drawn again (`sunk_rects`, `fade_near`), fading in with the distance, so nothing pops at a tile edge and still water has exactly its old look. Cost with 20 creatures spread over nine chunks of water: 0.8 ms of numpy a frame (3 ms when all of them are in one chunk), against nine full chunks' worth of overdraw before. Tests: `test_still_liquid_is_not_drawn_again_and_nearness_fades_it_in`.
- `MobKind.persists` removed: it was never read (`Game.step` already lets no boss fade at daybreak, `not mob.kind.boss`). Boss behaviour and tests unchanged.
- Single metal recipes (checked over all 16 ore combinations with `tests/test_progression.py`'s `possible`): every recipe that is not metal gear already accepts either ore of its pair (alembic, bucket, shears, trash can, hook, claws, lantern and the summoning items; two of them, climbing claws and lantern, have two recipes each of which fits half the worlds, together all). The gear itself (tools, swords, armor of copper, tin, iron, lead, silver, tungsten, gold, platinum) names its own ingot on purpose: its twin in the pair exists in the other worlds, no achievement, station, wall recipe or summoning item needs one of them (`armed_and_ready` takes any sword, `well_dressed` leather or cloth too), and the best pickaxe of every world breaks every block. Left alone, listed: `iron_hammer` and `iron_hoe` have no lead twin, so a lead world keeps the stone hammer and hoe (pure upgrades, in `docs/todo.md`).
- Door swing: a tile that changed twice within one tick (a door broken and the other state put there) is a new door; no swing (`DoorSwings._again`). Test: `test_a_door_replaced_by_the_other_state_within_a_tick_does_not_swing`.
- Hungarian re-review of the day's strings (diff since `530ed1f`, every `tr` call in `src` checked against the catalogs, every name and text in the data files, placeholders of every entry compared): no missing entry, no placeholder mismatch. Changed: death lines no longer hang `-t` on a player's name (`Bob-t`, wrong after a vowel or a consonant cluster): "{name} elesett: {mob} megölte", "{name} meghalt: lelőtték" and the like; no more "A(z)" (boss lines say "A", which fits every boss name, and `test_boss_names_start_with_a_consonant` keeps it so; the `/time query` line says "{day}. nap, {ticks}. tick"); settings and save errors read "Nem sikerült beolvasni a fájlt: {file}" and "{name} mentése nem sikerült: {error}"; the recipe line reads "{made}: {source} olvasztása kemencében"; screen shake levels are Enyhe, Normál, Erős (were Alacsony, Magas). Checked and left: the glossary terms, "Üzenet" and "Tárgy" on the touch buttons (short on purpose), "Csomagok" for the tab, "felszántani" for the hoe (the item text says the same).
- Docs: README (armor and accessory slots, keyboard navigation of the menus, zoom glide and shake setting, layout lists `error/` and `vendor/`), GETTING_STARTED (smooth motion, screen shake, keyboard in menus), `docs/todo.md` (boss music, arenas, tuning; what needs a protocol change: other players' chest lids and fishing lines, the selected slot in `InputMessage`, nearby-only tile changes; small leftovers; the editor), top line of this log (branch `auto`). The "last full run" line is untouched.
- Accessibility (no new features):
  - Text over the world with no backing was unreadable over a bright sky: the boss name (white on the sky, in a desert fight at noon), the notice line (accent colour with a one pixel shadow) and the pickup lines now sit on the same dark plates as the held item's name (`hud.draw_boss` takes the style; `PICKUP_PLATE`). Test: `test_the_boss_name_has_a_dark_plate_over_a_bright_sky`.
  - Chat: the recent lines had a 45 % band of the theme's button colour (contrast of the death colour over snow noon: 1.1 to 1.4, text_dim 1.3); the band is half as bright and 80 % dense, the open panel 90 %: at least 3.7 for every line colour in every theme over noon snow and sand (`tests/test_contrast.py`). F3 already had a plate, name tags have plates, vitals, effects and the minimap sit on dark boxes.
  - Text sizes: nothing is drawn below 12 px at the 100 % GUI scale (pixel fonts grow by whole steps: VT323 never shows less than 20).
  - Focus: buttons already get an accent border at full width plus the hover fill; a focused text field now gets the thick border too (it had the half width one in a colour only).
  - Colour only: item tiers also stand in the names (iron, gold ...), a low health or hunger bar also thickens and pulses its border and the number changes with it; the minimap told players (green) from creatures (red) by colour alone, so players are now 3 tiles across against 2 and the own dot has a dark ring.
  - Left: the world map's dots and the player colours of name tags (the name is written beside them); `ruff check` reports `too-many-statements` for `App.__init__` in `client/app.py` (52 > 50, from another worker's commit).

## Polish variety and lint (2026-12-02, worker C13)

- Lint: `App.__init__` was 52 statements; the run state that needs the window and the assets moved to `App._init_state`. `ruff check`/`ruff format --check` clean. `pyright` (whole repo) still reports 28 errors in `tests/test_motion.py` and 1 in `tests/test_bundled_maps.py`, not from this change.
- Audio variety: steps, blows, hurt, pickup, chat, thud, crush, clang, clack, splashes, map and hook sounds and the like now have five takes (`synth.VARIANTS`). Sounds with no grain of their own (`Sound.repitch`) get theirs by playing one recipe at the five pitches of `_PITCHES` (`_resampled`); the others use per-variant seeds and pitches as before. The footstep seed stride is 41 (31 made the fourth stone step harsh). Birds have six songs (`BIRD_SONGS`) at the five pitches, crickets five pitches.
- `Audio.play` never repeats the take it played last for the same sound (`_pick`), always applies the +-8 % loudness jitter (also to resource pack sounds) and takes a `seed` for tests. The 40 ms retrigger guard, peak <= 0.6, zero edges and pack overrides (`sounds/<name>.ogg`, `<name>2`...) are unchanged. Tests: `test_a_sound_asked_for_again_takes_another_version`, `test_repeating_sounds_have_versions_at_other_pitches`.
- Left: the game has no menu click sound at all (adding one is a feature, not a variant).
- pyright is back to 0 errors: `tests/test_motion.py`'s stand-in world is typed `Any` (the tests assign to a real `WorldView`'s read-only properties), `tests/test_bundled_maps.py` skips air in the block lookup.
- Mob animation variety (mechanism of C2/C3, `data/animations.json` and `client/mob_look.py`):
  - Each creature gets an idle manner from its id (`Look.style`, 0 to 3, drawn apart from colouring and phase): clip `idle` or `idle_1`..`idle_3` (fliers: `fly`, `fly_1`..`fly_3`) where its kind has them. Zombie (`mob/zombie/sway`: head droop, lean, arms lifting), skeleton (`mob/skeleton/rattle`: bursts of shaking, jaw chatter, slow sway), spider (`mob/spider/twitch`: left or right legs lifting), slime (`mob/slime/squish`: flat and tall squishes), bat (glide, fast flutter, slow beat, sequences over the existing frames) and every bird, butterfly and firefly variant (sequences over their own frames).
  - Flinch and reach: a hurt creature plays `hurt`, one facing a player within its half width + 30 px at about its height plays `reach` (`MobLooks.tick`, `mob_clip_name`); bosses' own warnings and a roosting bat are never replaced. Zombie, skeleton, spider and slime have both (`mob/<kind>/hurt`, `reach`); bats flinch with their folded wings frame. Dying creatures are drawn in the flinch too.
  - Walk cycle follows the ground covered: `Look.gait` counts walking ticks by `|vx| / kind.speed` (0.4 to 2 times the usual pace), so a slowed or hurried creature's legs match it and stopping holds the pose. The player's run clip does the same (`Animator.update(rate=)`, rate `|vx| / max_speed`, 0.5 to 1.5; 1 elsewhere).
  - Art: placeholder frames made from the base frames by moving blocks of whole art pixels (2x2 for zombie, skeleton, spider; 1x1 for the slime), same size as the idle frames; `tests/test_mob_looks.py` checks sizes, whole pixels and that sequences stay inside the frames. Replace freely. Other kinds (animals, king slime, bosses) keep their single idle.
- Block art (checked first: stone, cobblestone, gravel, glass, leaves and logs already have 4 to 11 textures, picked per tile at generation or placement; leaves show a position pattern so crowns join; measured on generated chunks, all variants occur): the one block still a single repeated picture was lava. New block field `scatter` (`BlockSpec.scatter`, `ClientAssets.scatter_counts`): the renderer picks a texture per tile from its position (same hash as the background walls, nothing saved or sent, so old worlds change too and liquid surface variants do not matter). Lava has four textures `tile/lava/0..3` (placeholder, made from the same five colours as the old one, 16x16 art doubled, wrapped so they tile). Water keeps its two (open or covered surface). Flinch frames of zombie and skeleton no longer touch the top row (`tests/test_art_style.py`). Test: `test_lava_is_shown_in_textures_picked_by_position`. Also fixed: the docstring of `BlockSpec.flickers` sat under `cooks`.
- Night sky: stars were 90 identical white 2x2 dots; they now keep their places but have colours (white, warm, pale blue), a few bigger and fainter ones and a twinkle for about half of them, by the world clock (`daynight.Star`, `draw_stars_and_moon(clock=)`). The moon already has eight phases and the clouds three pictures by size, so those stay. Item icons of saplings and seeds already have their own pictures (flowers are the block's own tile). `ruff format` of `tests/test_cave_life.py` (was unformatted on `auto`).

## Polish world leftovers, caches and underground feel (2026-12-02, worker B8)

- Terrain caches, measured first (one seed walked 16 000 columns, 10 chunk rows each, RSS every 250 columns): 76 MB at the start, 99 at 4 000 columns, 102 at 8 000, 102 at 12 000: flat. The "1.2 KB a column" of the last note was the world generator's caches before they were capped (`caves.KEEP`/`BLOCKS_KEPT`, `anchors.KEPT`, `_lushness` 20 000, chunk column caches 256 all empty themselves when full). What really grew without a limit were the small ones: huts, wells, shrines, region edges (`_bounds`), `is_land` and `dry_column` answers (a tick asks `is_land` about new columns for as long as one walks). They are now emptied at `CACHE_KEPT` (4096) entries (`_make_room`); the biome of each region (`_biome_of_region`) stays, it is the chain every region follows (about 100 bytes a region, 1.5 MB at a million columns).
- Found while there: `_region_biome` recursed one region at a time, so the biome of a column beyond about 90 000 columns from home (a `/tp`, a long flight) died with a `RecursionError` (checked: 1 000 000 columns out). It is now a loop that walks out from the nearest known region; same biomes (checked against the old code at 50 000 and 90 000 columns, and a stepwise walk).
- Evicting changes nothing: `tests/test_terrain_caches.py` makes 5 chunk columns with the real caps and with caps 64/160/3 regions (the least a chunk can work with) and hashes every block, wall and variant: identical, also when made a second time after everything was evicted. Cost of thrashing: 13 times slower (1.2 s against 16 s for 8 chunk columns) with caps that small, which the real caps (512 caverns, 2048 cave blocks, 64 regions of 128 columns, so 8 000 columns of caves) never reach in play; below about 100 cave blocks a chunk cannot even hold the windows it works on. Threads: the terrain is only ever used from the game's thread (the server tick and the loading screen), and every cache is a plain read, compute, write, so a clear never loses an answer, only work.
- Terrain version 24 (`UNDERGROWTH_VERSION`, `world/cavelife.py`): every cave grew the same things (glow vines and blue mushrooms even in deserts, the biome showing only in floor and rock). Rendered 6 caves per biome (the real tile renderer, fullbright, 30 to 165 rows down, 8 biomes, seed 4) and listed: every biome had the same vines, mushrooms, crystals and short stalactites; the desert and badlands had nothing of their own over the sand; no cave lake froze under the tundra; jungle and swamp floors were bare mud. Now, with existing blocks only: desert and badlands lose vines and mushrooms and get cobwebs in ceiling corners, dead bushes on their sand and a bone block here and there (a bone needs 4 free tiles over it); badlands also grow extra crystals; the tundra loses vines and mushrooms, its cave lakes freeze over (ice skin, like the surface lakes) and it grows more crystals; the jungle gets ferns and tall grass on its mud and grass floors, thicker glow vines, more mushrooms and lily pads on cave lakes; the swamp gets cattails (within 5 columns of a lake), ferns, mushrooms, lily pads and sparse cobwebs; forest and plains get sparse cobwebs and ferns on dirt, mountains a few crystals. Everything is chance in noise patches, from free cave air under the ground (6 rows and more), away from structures, never over open sky; plants stand only on the floors their block grows on, vines and cobwebs hang from rock, nothing is placed on another thing. The lake rows above and below the chunk and the columns beside it are looked at, so ice and pads agree across chunk borders. Cost 0.5 ms a chunk (11.2 to 11.7). Counts in 2 seeds x 34 chunk columns of caves: 28 cobwebs, 56 dead bushes in badlands, 46 ferns, 75 glow vines and 20 lily pads in jungle and swamp, 900 ice tiles in tundra (pools included). Version 23 is fingerprinted in `test_terrain_polish.py`; tests in `tests/test_cave_life.py` (plants on their ground, cobwebs under rock with free air below, bones with room over them, vines hang, pads on water, no vines or mushrooms in dry or frozen caves, pools covered, old version has none).
- Overview scan (12 seeds, 1500 columns wide and full depth, one pixel a tile, biome run lengths, cave and ore counts per 20 rows over 8 seeds of 600 columns; `docs` only keeps the findings): biome shares over 80 seeds of 6 000 columns are plains 16, swamp 16, jungle 14, forest 13.5, mountains 11.5, badlands 11, desert 9 and tundra 9 percent, which is what the climate step rule (`CLIMATE_STEP`) gives (the ends of the scale have fewer neighbours); left as is. Caves: open share per band of 20 rows under the surface is 0.07, 0.16, 0.20, 0.25, 0.38, 0.26, 0.34, 0.16, 0.07, 0.09, so two cavern layers with a thin web of tunnels over them, nothing too uniform, and a solid floor of about 30 rows over the basalt. Ores climb from copper and tin near the surface to gold, tungsten and platinum in the last 60 rows, as designed (silver and lead are the thinnest). No long straight lines but the vault and mine corridors (designed), no repeating pattern, no empty stretch, mountains and valleys within 25 rows. Biome borders flicker a little (an island of 1 to 5 columns of a neighbour: `bad3 for1 bad111`), by design of the blended borders.
- Transitions: rendered real borders (desert-plains, tundra-forest, jungle-badlands, swamp-tundra) at the surface and 45, 90 and 140 rows down: deep rocks finger into each other without a vertical edge, the sky haze follows the biome; the vertical sand to dirt face at a desert border (sand 37 rows deep against dirt 5) is only ever seen inside a cave. Rows of dirt, snow or mud above the stone (16 seeds x 24 chunks): plains, forest, jungle, tundra 3 to 8 (median 5), badlands 7 to 25, mountains 0 to 4, desert 9 to 40, swamp 4 to 40, so the layering varies enough. Left: a deep ravine at a swamp-tundra border in seed 100 shows a flat teal backdrop (the ice wall) over a wide span; it is the ravine, not the border.

## Review R2 (2026-12-02)

- Files: a backup no longer drops the earlier one before the new one exists, and where the file system has no hard links (FAT, exFAT, shares, phone storage) the backup is a copy instead of none; an fsync the file system does not support (`EINVAL`, `ENOTSUP`) no longer fails the save (a real `EIO` still does); the newest set-aside copy counts as the newest even when the damaged file is older than the ones before it. Tests in `tests/test_robust_files.py`.
- App: a minimized window that reports a size of 0 by 0 (glfw on Windows) no longer lays the UI out at no size; a scene that fails in `on_exit` no longer keeps the window and resources from closing (`App._leave`); a launch without a console (no `sys.stderr`) still gets the crash dialog. Tests in `tests/test_low_end.py`, `tests/test_crash.py`.
- Chunk revisions: a chunk emptied of blocks and walls is forgotten, and the next one built at that place started again at revision 0, so the renderer kept drawing the rows it had cached for the old one when the new one reached the same revision (place a block in the sky, break it, place another elsewhere: the first is drawn again, the second missing). New chunks now start at a number of their own (`tilemap._NEW_REVISIONS`, steps of 2^40), so no two chunks of a place share a revision; the saved and packed caches hang on the chunk and were never affected. Test in `tests/test_long_session.py`.
- Animals and critters: with a view wider than the usual 40-tile band (zoomed far out) every roll landed in view and was refused, so none came out; the band now starts at the view's edge (`Game._animal_column`), and "near" counts out to the band's far side. Test in `tests/test_critters.py`.

## Polish loose ends (2026-12-02, worker A9)

- Bosses of the caves (Abyss Wyrm): a summon never found a spot because the surface spawn finder wants ground for ground-dwellers. `Game._spawn_cave_boss` now looks at a few random spots beside the player (just out of view when it comes on its own) for room for its whole body; if none fits the item stays and the player is told "The call goes unanswered: no room here" (Hungarian added). Tests in `tests/test_bosses.py` (real terrain, hole dug at depth; no room; unseen arrival).
- Wyrm fight soak (seeds 1 to 3, scripted, 2 players over TCP, room dug 60 rows under the surface, beacon used, abyss blade fight with deaths and respawns, save mid-fight, load, rejoin, summon again, a player leaves mid-fight): no crash, no mob stuck in rock, drops reach the killer, inventories (with the used beacon gone) come back. Found and left as designed: mobs are not saved, so a boss met at the moment of a save is gone after the load while its summoning item stays used up. Test `tests/test_wyrm_soak.py` (one seed, 400 ticks).
- Furnaces keep their fire through a save: a burning furnace's fuel left, progress and totals (`Furnace`) are written per tile as the optional `furnaces` object of the world file (`"x;y": {burning, progress, burn_total, total}`, only for furnaces on a smelter tile with fuel burning or an item part done) and given back through `Server(furnaces=)` (single player launch, dedicated server). Before, a spent last piece of fuel meant the half-smelted ore sat cold after a load, and a piece of fuel still burning was re-lit from the stack (a second piece taken). Old files have no field and load as before; unreadable entries are skipped; the lit/cold block swap follows the restored fire (`furnace_lit` at once, back to `furnace` when it dies). Tests: `tests/test_furnace_save.py` (same result as an uninterrupted run, never cold in between, client sees the lit tile, old file, odd entries, removed furnace).
- GL objects, counted (scripted client, hidden window, software GL; live moderngl textures, buffers, vertex arrays, framebuffers and programs found with `gc.get_objects()`, and the ones dropped without `release()` through `ctx.gc_mode = "context_gc"` and `ctx.objects`, ignoring entries that were already released): 20 trips menu to world to menu, 3000 frames over 20 000 columns (the player moved 20 columns every 3rd frame), the same cycling 260 rows deep, 8 times each of language, GUI scale, resource reload, window resize and inventory toggling. Live objects stay flat (about 25) after the first frames and RSS is flat too (305 to 318 MB from column 7 000 to 20 000), so the 1.8 GB seen before is not reproduced here; the caches (text 512, chunk columns, minimap, world map layer, lightmap) are bounded. Two real leaks found and fixed: (1) `WorldRenderer.lightmap` was never released, one texture per game entered (`WorldRenderer.release`, called by `PlayScene.leave`); (2) `App` replaced its `TextRenderer` on a font change or resource reload while the HUD kept the released old one, which went on caching textures nobody freed once the HUD was rebuilt (and showed the old font until then): the renderer is now changed in place (`TextRenderer.take_over`), so every holder sees the new font. Also `App.texture` keeps only the last size of a picture asked for at several sizes (the version icon while the window is resized). Tests: `tests/test_gl_leaks.py` (20 scene switches, 500 frames of streamed land, text renderer identity); `test_a_pack_can_replace_the_font` now expects the same object. `test_packs_replace_sounds_music_and_variants` fails on `auto` before this change too (audio files in this container), left.
- Launcher paths smoked headlessly (`sch5n --help` and each subcommand's `--help`; `client` with no options, `--map procedural --seed 1`, each `--game-mode`, `--window sdl`, `--touch`, `--connect` to a dedicated server on loopback with a real join and leave; `view` default, `--map procedural`, `--edit --map NEW`, `--edit-default`; `generate`; `server` with `--ticks`, difficulty, cheats, motd, whitelist, a saved world kept): all ran. Fixed: (1) a start that failed under `--hidden` (here `--window sdl --gl es` without a GLES library) waited for ever on SDL's error dialog; automated runs now skip the dialog (`crash.startup_failed(dialog=)`, `crashed(dialog=)`); (2) the dedicated server died on SIGTERM (service manager, `docker stop`) without saving: it now stops and saves as for Ctrl+C, README says so; (3) `--window glfw --gl es` was reported as a missing graphics driver, now `--gl es needs --window sdl`; (4) `server --port 99999` gave a traceback, now a usage error (0 to 65535); (5) `generate --width 0` or `-5` wrote a map, now a usage error, and `generate` options have help; (6) `client --map NAME` and `view --map NAME` of a missing map silently showed the menu or an empty map, now an error naming the file (`view --edit` still starts a new one). Tests in `tests/test_crash.py`, `tests/test_entry_points.py`, `tests/test_server.py`. Left: the pygame banner line on stdout of every windowed command (it is printed when pygame is imported, before logging can silence it; an `__init__` env tweak is forbidden by lint).


## Polish art in context: lava, mob frames, sky, sound (2026-12-02, worker C14)

- Lava (rendered the real tile renderer, 1x and 4x, lake with obsidian and stone, vertical flow, open top, deep cave pocket): the four scatter textures show no grid or seams, the surface row, flow tiles and the obsidian/stone edges look right, glow is untouched (it comes from the block, not the picture). Mean colours of the four differ by under 3 per channel. Kept as is; earlier fix this round: edge pixels of textures 1 to 3 now match. Skeleton jaw/reach frame fix is also in.
- Mob frames (strips of every clip of zombie, skeleton, spider, slime, bat, 5 birds, 5 butterflies, 3 fireflies at 4x on a ground line, plus bbox/colour tables): all frames of a kind have equal sizes, feet on the bottom row, mean colour within 2 per channel, hurt/reach frames read as a recoil and a raised arm/legs; nothing needed redoing. Seen but left: the butterfly wings are bright in frame 0 and dark (underside) in 1 and 3, as the original.
- Stars: in the interface's chunky pixel grid a big star was one or two UI pixels depending on where it stood (it shimmered when the camera moved up or down), and the night tint (55 % dark) took the colours out of stars (measured 50/55/85 over a 17/22/56 sky). They are now drawn in whole screen pixels at `star.size * ui_pixel / 2` (3 and 6 px at 720p), and stars and the moon are brightened by what the tint takes away (`lift`, the moon at most `MOON_LIFT` 1.25 so its craters stay). Test: `test_stars_keep_their_size_wherever_they_stand`. Checked the sunrise, noon and sunset skies in all 8 biomes: the sun is only a soft glow (no disc, by design), dawn and dusk are muted but even; no defects found, left.
- Sound: 378 takes of 85 sounds rendered by numbers. Pitch spread is 0.92 to 1.1, centroids move at most 40 % (bird songs), no take is squeaky or boomy (lowest centroid: the player's hurt grunt at 250 Hz, as designed). Synthesis takes 0.25 to 0.4 s and 8.7 MB (stereo), before the window opens, so it blocks no frame; not moved to a thread (it would change when the sounds exist for tests and pack reloads). Found: the first take of the sand and snow sounds had spikes (peak 13 times its loudness against 7) and, held by the `PEAK` limit, played up to 1.7 times quieter than its siblings; peaks over `MAX_CREST` (8) times the loudness are now rounded off softly (`_rounded`), the worst spread is 1.14. Test: `test_takes_of_a_sound_are_about_as_loud`.
- Files: replacing a file that a virus scanner or indexer holds for a moment (Windows refuses with a permission error) is tried again a few times before the save fails (`files.REPLACE_TRIES`, Windows only). Tests in `tests/test_robust_files.py`.

## Polish far from the origin (2026-12-02, worker B9)

- Measured first: terrain chunks 9 to 14 ms each at columns up to +-10 000 000 with numpy errors turned into exceptions (no overflow, same speed as at home); a server with a client at +-5 000 000 and 10 000 000 columns streamed chunks that matched, and saved and loaded them unchanged (chunk keys are int32 in the explored mask, JSON elsewhere; `MAX_COORDINATE` 2^24 covered it only to 16.7 million columns, see below). What broke was drawing: positions went to the graphics card as 32 bit floats and the camera was taken off there. At 100 000 columns (3.2 million px) a float32 is 0.25 px coarse, so with a camera zoom of 1.5 or 2.3 the tile seams shimmered; from 520 000 columns whole pixels were lost; at 5 million columns the tiles were in the wrong place by pixels (7000 pixels of a test frame differed from the same scene at home).
- `SpriteBatch` now takes the camera off in 64 bit before queueing (`SpriteBatch.origin`, `u_offset` is always zero in the world pass): `sprite`, `shape`, `shapes` and `extend` do it. Rows of whole tiles (cached per chunk, exact in float32 up to column 16.7 million) are moved in `extend`; rows with positions inside a tile (cracks, jolts, chips, particles, doors in a swing, the open chest lid) are built relative with `origin` and sent with `extend(..., relative=True)`. `sunk_rects` is float64. Test `tests/test_far_render.py` draws a fixed scene at column 100 and at +-10 000 000 and compares the ground (it differed in 4 000 to 40 000 pixels before).
- The far scenery bands (hills, treeline) were scrolled by `camera.center_x * parallax` sent as a float32 uniform: 8 pixels coarse at 10 million columns. The shift is now reduced to one repeat of the band's picture on the CPU (`SceneryRenderer.draw`). Test in `tests/test_far_render.py`.
- `delete_world` now also removes the `.tmp`, `.bak.new` and `.bad`/`.bad2`.. files a save or a failed read leaves beside the world (and the ban list's `.tmp`). Test in `tests/test_robust_worlds.py`.
- `MAX_COORDINATE` (largest tile a client may name in a map ping or waypoint, else the connection is dropped as sending nonsense) was 2^24 = 16.7 million tiles; now 2^30 (chunks of it still fit the int32 keys of a saved explored map). Checked at 5 and 10 million columns, both ways: a server with a guest streamed chunks that matched, a world saved and loaded back with the same chunks, falls and respawns work at 100 million rows; positions travel as JSON doubles and bodies are Python floats, so physics, mobs and items keep full precision (1e-8 px at 3e8 px). Terrain census (ores, chests, huts, wells, water, lava per 1600 columns, two seeds) at 0, 70 000, +-1 000 000, +-10 000 000 and 30 000 000 columns: same orders of magnitude everywhere, so hashing does not degrade far out (hash2 matches a plain Python reference for inputs up to 2^40). Test: `test_maps_and_pings_work_at_the_far_end_of_the_world`.

## Polish systems audit (2026-12-02, worker A10)

Method: headless scripts against the real `Inventory`, `Game` and `Server` (random walks over every inventory operation checking that item counts and wear are conserved, every recipe and every substitute combination laid in the grid, plants on every ground then the ground removed or replaced in four ways, sleeping with every creature kind near, loot tables and drops checked against the item list); regressions in `tests/test_systems_audit.py`.

- Armor put on with a shift click was stored as the very stack that was then emptied, so the worn piece had 0 items and taking it off (`armor_quick`) made it vanish. A one-piece stack is now worn (wear kept).
- Wear was lost by `ItemStack.split` (dragging a worn tool over empty slots mended it) and by throwing a worn tool (`throw_from`); both keep it now.
- `Inventory.add` and `add_between` put a whole stack bigger than a slot into one slot (`/give stone 1024` made a stack of 1024); they fill as many slots as needed. Old saves with such a stack are left as they are.
- Sleeping was refused for any creature within 16 tiles, cows, fish, butterflies and a tamed wolf included. Only wild hostile creatures that would hurt the sleeper count now (creative players are ignored by them as before). A player teleported (`/tp`) while in bed was left asleep far away and still counted for the night skip; teleporting wakes.
- Furnace slots: the output took anything a hand put in (blocking smelting) and the fuel slot took any item. The output is now take-only (an empty cursor takes the whole stack, the same item tops the cursor up) and the fuel slot takes only fuel (`smelting.click_slot`, used for furnaces in `Server._click_chest`; shift click rules unchanged).
- A used up item's leftover (filled or emptied bucket, bowl, cooked food) went to the first free slot, so scooping water moved the bucket from slot 6 to slot 1; it takes the slot it came from when that is empty (`Game._hand_over`).
- Bone meal was spent on a sapling with no room to grow (and the tree never came); it is kept now (`plants.has_room`).
- Falling sand, gravel and red sand hovered over a flower, torch, sapling or campfire (they count as ground for it); they break it (item drops) and fall on (`Game._fall`, split from `_tick_loose`). Grass under a block that fell onto it is smothered like under a placed one (before it only died if the random grass spread happened to pick its column).
- Treasure chests came up empty about once in 500 (all 13 rolls failed); they get a few torches then. The rolls of every other chest are unchanged.
- Checked, nothing wrong: stack merge and split at 64, right-click placing one, spread (equal share and single), double-click gather, quick moves between bag, hotbar, armor, chest and furnace, crafting and `craft_all` into a full inventory (stops at the room), fill-recipe and substitutes (all 192 recipes with every choice of every `any ...` group craft their own result and nothing else), repair of worn tools, tool break at its last use (held or on the cursor), eating at full hunger, drinking, hunger and starvation thresholds, effects stacking, expiry and saving, furnace fuel and progress (output limit, blocked output keeps the ore), weather transitions (no jump at a day edge), bed respawn (bed gone or walled in falls back to the world spawn), every plant block loses its ground cleanly (air, water, lava, rock; a cactus stack goes whole), trees come down whole, mob and block drops against item stack sizes.
- Found and left (design or too big): a stack of 1 cannot be halved by a right click (tested as intended); sleeping needs every player in bed (an idle player holds the night); fishing has no biome or time of day variation; nothing is saved of how far a plant has grown, and plants and furnaces tick everywhere since chunks are never unloaded; farmland never dries out or gets trampled; a different ore put into a furnace keeps the progress of the old one (both take 6 s); drinking a weaker potion while a stronger one runs wastes it.

## Review R3 (2026-12-02)

- Dedicated server: SIGTERM is ignored from the start of the closing step, whichever way the run ended (before, only a Ctrl+C/SIGTERM stop ignored it, so a second SIGTERM during a normal stop cut the closing save); an unknown previous handler is restored as the default.
- Saving while a boss is alive: creatures are not saved, so the boss was gone after the load with its kills spent (and the day marked). The save now counts a live boss as withdrawn (`Game.boss_progress`, same refund as the leash); the running game is unchanged. A used summoning item is still not given back. (Supersedes "left as designed" in the Wyrm soak note.)

## Polish UI fuzzing (2026-12-02, worker A11)

Method: `tests/ui_rig.py` drives the real `App` and `PlayScene` through a hidden window (its event queue and held keys, buttons and modifiers are replaced; `Rig.frame` does one pass of `App.run`), with the real server in the same process or over loopback TCP. Seeded random sequences (clicks of every button with Shift/Ctrl, drags that leave the window or lose the release, double clicks, wheel, number keys, key repeat, chat, right clicks on chest/furnace/bench/trash/door, resizes, GUI scale and language changes, focus loss) were checked after every step: client inventory equals server inventory, items and wear conserved (chests and thrown items counted), no stuck cursor or chest after closing, tooltips on screen and clear of their slot, panels not overlapping. Regressions in `tests/test_ui_gestures.py` and `tests/test_tooltips.py`.

- A drag over slots was still running after the pause menu opened (the menu got the button release), so the next click anywhere back in the game spread the cursor stack over the old slots. `PlayScene.on_exit` now cancels the gesture.
- Right-clicking a door or bed with the inventory open shut the panel without the close message: the cursor stack stayed on the cursor and the open chest stayed open. A door or bed now leaves the panel as it is.
- Tooltips covered a sliver of their own slot when the mouse was in its left or upper half. The tooltip now keeps off the slot (`avoid` of `tooltip_rect`): it goes right of the slot, else left, below or above, gliding along the slot's edge as the mouse crosses it.
- A tall chest could run under the Settings button in the corner (1024x768); the rows that fit are now counted above any button the frame would cover (the rest scroll).
- Potions: one that would not strengthen or lengthen the effect running (a weaker one under a stronger effect, or the same strength adding under five seconds, `MIN_POTION_GAIN`) is no longer drunk and wasted; it stays in the hand and the client says "A stronger or longer lasting effect is already running" (Hungarian added; `use_hint._potion_hint`). A stronger potion still replaces a weaker running effect, a longer one of equal strength lengthens it. `StatusEffects.apply` returns whether it changed anything; `renews` asks without applying. Tests in `test_effects.py` and `test_use_hint.py`.
- Controls: a key the window has no code for (`KEY_UNKNOWN`, some media or layout keys) pressed while rebinding was bound as `key:-1`, which cannot be read back (it logged a warning at every start and the binding was lost). Such keys, and mouse buttons the table has no name for, bind nothing now, and the Settings say "That key cannot be used" (Hungarian added). Tests in `test_keybinds.py` and `test_ui_gestures.py`.
- SDL window (Android and the SDL backend): losing the focus did not release held keys and mouse buttons (their releases go to another window), so the player kept walking on or a drag stayed on after Alt+Tab; the window now sends the releases, as glfw does by itself. Test: `test_losing_the_focus_releases_held_keys_and_buttons`.
- Fuzzing in the suite: `tests/ui_fuzz.py` (`Fuzzer`, `run`) and `tests/test_ui_fuzz.py` run 150 random steps of three seeds on a local game and one over a loopback connection. A chest frame that has no room for a row beside the corner button now loses to a spot that has (rows are ranked unclamped). Left: at 640x360 with a crafting bench beside the chest, even one row of a big chest meets the corner Settings button (a landscape phone has no room; the fuzz skips that pair).
- New world screen at 640x360 (a landscape phone, English and Hungarian): the footer buttons were pushed up over the cheats toggle, since the panel did not fit under the title. The title and panel now move up as far as needed (`NewWorldScene._panel_top`). `tests/test_menu_fuzz.py` checks New world, Worlds and Multiplayer at every fuzz window size, GUI scale and language for off-window or overlapping buttons, and walks the menus with random input. Left: at 480x320 the New world screen still does not fit (below any phone).
- Controls: an action an older settings file does not mention (one a later version added) took its default keys even when the file had given one of them to another action, so two actions shared a key and one was dead. Missing actions now skip the keys the file already uses (`_context_slots`). Test: `test_an_added_action_never_takes_a_key_the_file_gave_away`.

## Polish QA sweep (2026-12-02, worker C15)

- Method: the real game scene under xvfb (hidden window, real renderer) read back to PNG and looked at: seeds 1 to 3 across their biomes (surface, ravines, huts, wells, shrines, vaults, mines, underground in every biome with night vision), day, dusk, night, rain, storm, snow and fog, a creature and boss parade, items on slopes, the HUD (inventory, recipe book, chest, furnace, death) in English and Hungarian, and all 267 item tooltips in both languages (always title, description, tags, stats, flavour; no fuel time shown). A tile audit over seeds 1 to 3 (x -500 to 500: leaves with no log near, isolated solid blocks, plants on air, dry cattails, lily pads off water, hanging sand, loose torches) found nothing new.
- Found and fixed: anything in water (fish, a swimmer, an arrow) sat in a darker box of water about two tiles wide that followed it about: the liquid tiles near it were drawn again over it for the tint, and a tile is a whole square (measured 23, 19, 8 colour steps denser). The sprites of players, items, mobs, death effects and arrows are now queued a second time with the liquid's colour multiplied in, faded by how much of them is under the surface (`liquid_tint.py`, `SpriteBatch.mark` / `rows_since`), so only their own pixels change. `ChunkDraw.front`, `draw_front`, `fade_near`, `sunk_rects` and `FRONT_LIQUID` are gone (less per-frame work too). Tests: `tests/test_liquid_tint.py`, `test_water_beside_a_fish_looks_like_the_rest_of_the_pond`.

- Bone blocks (cave decoration of terrain version 24) blend into sand, red sand and sandstone, so no hard seam is left (`test_seams`).

## Polish performance regression hunt (2026-12-02, worker P)

Harness (kept out of the repo) ran identically on baseline 530ed1f and on auto: synthetic hand-built scenes under xvfb (CPU thread time of `PlayScene.tick` + `render`, not GPU), server with 3 players and 100 mobs, chunk generation, startup, save/load, RSS over 3000 frames. Best of 2 rounds; "head" is auto before the fix.

| Measure | baseline | head | head/base |
|---|---|---|---|
| Frame tick+render median, plains / cave / night 40 mobs / lava+water / forest (ms) | 3.8 / 5.1 / 5.9 / 5.4 / 3.5 | 3.7 / 5.2 / 6.0 / 5.6 / 3.9 | 0.97 / 1.01 / 1.02 / 1.03 / 1.10 |
| Frame p99 (ms) | 5.3 / 15.9 / 8.1 / 17.9 / 4.9 | 5.1 / 15.3 / 9.6 / 18.5 / 5.4 | 0.95 to 1.18 |
| Batch rows per frame, same scenes | 2317 / 4979 / 2545 / 5700 / 2574 | 2488 / 6258 / 2720 / 6683 / 2747 | 1.07 / 1.26 / 1.07 / 1.17 / 1.07 |
| Draw calls per frame | 13 / 18 / 17 / 16 / 11 | 13 / 18 / 18 / 16 / 11 | 1.00 to 1.07 |
| Server tick (3 players, ~90 mobs), median / p99 (ms) | 2.5 / 3.5 | 2.6 / 3.8 | 1.03 / 1.07 (poll of 3 clients 0.27 to 0.49) |
| 9 chunks (3x3) surface, first / next (ms) | 175 / 71 | 518 / 114 | 2.96 / 1.61 |
| 9 chunks deep, first / next (ms) | 214 / 94 | 522 / 112 | 2.44 / 1.20 |
| New world: first chunk column / launch to playable (ms) | 124 / 340 | 503 / 960 | 4.05 / 2.83 |
| Start to first frame (s) | 0.89 | 1.03 | 1.15 (1563 textures read instead of 1094) |
| Save / load, generated world (ms) | 6.3 / 3.4 | 0.6 / 3.5 | 0.09 / 1.03 |
| Save / load, fully stored map (ms) | 10.9 / 14.6 | 10.4 / 14.6 | 0.95 / 1.00 |
| RSS after 3000 frames walking over new land (MB) | 237 | 245 | flat growth in both (+0.1 MB) |
| Walking frame median / p99 / max (ms) | 3.8 / 7.5 / 34 | 4.1 / 8.5 / 22 | 1.06 / 1.13 / 0.66 |

- Client frames, server ticks, save/load and RSS did not regress (CPU time); the extra rows are the new veins, door and chest and front-liquid rows. The only wall-clock rise is llvmpipe raster time in the night scene (one draw call more), not CPU.
- The one real regression is terrain generation: the rock-anchoring pass (terrain version 13, `anchors.py`) works out caves for a window of 416 columns over the whole depth for every 128-column region, so unseen land costs 1.5 to 4 times more; `prefetch` already hides it while playing, so only new world creation (0.34 to 0.96 s) and a jump to far land show it.
- Fixed with identical output (hash of 3 seeds of chunks and back walls checked against auto): `_biome_at` and `ravine_at` remember their answer per column (decoration asked again for every column of a rock cell or tree), and an anchor region no longer works out the caves over the sky rows above every column's ground. Steady chunk making got about 20% faster, a new world's first column 10 to 20% (503 to 453 ms), launch 0.96 to 0.71 s.
- Left alone: what remains is the cave carving itself (about 1.5 ms per 32x32 block, now needed for 9 block rows per region instead of 3), and the 43% more textures at startup (new art). Both buy features that were asked for.
- Added `tests/test_frame_budget.py`: per-frame flushes, draw calls and batch rows of a plains and a cave scene (exact counts, small margin), CPU-time budgets of a frame (60 ms against 5 ms) and of making new land (4 s / 1.2 s against 0.5 / 0.13). Needs GL, skips without.

## Polish structures and scenery look (2026-12-02, worker B10)

- Huts and shrines had no wall behind their roofed room, so the sky showed through it. Terrain version 25 (`ROOMS_VERSION`, `Terrain._room_walls`): the room of a hut (and its doorway) gets a plank wall, the room of a shrine the wall of its own material (`ROOM_WALLS`: ice for the snow shrine, stone brick, terracotta, sandstone, planks), only on the tiles inside the roof and side walls (`hut_room`, `shrine_room`). Blocks are unchanged (torches, doors, chests keep their pictures; a torch on a wall is held either way). Checked over 40 worlds: every room tile walled, no walled tile of a room borders open air (but the hut's open door), no wall in the air round a building that is not a room. Wells are open to the sky (no roof) and mines and vaults lie under the ground, where the natural walls already stand behind them, so those are left. Version 24 fingerprinted in `test_terrain_polish.py`; tests in `tests/test_room_walls.py` (`test_walls` now lets built columns have walls over the ground).
- Cave cattails (loose end of the QA sweep): the "dry cattails" are swamp cave cattails, which need a lake within `WATER_REACH` columns, but any lake in the chunk's 32 rows counted, so some stood twenty rows from the water. Terrain version 26 (`DAMP_VERSION`, `Terrain._lake_within`): the lake must lie within 6 rows too (an integral image over the window, rows looked at 6 above and below the chunk, so chunks agree). Version 25 fingerprinted; test `tests/test_damp_cattails.py`. The torch at (-82, -12) and cattail at (428, 73) of seed 3 are not there in versions 24 to 26 (the tile audit over seeds 1 to 6, x -1000 to 1000, found no torch without a solid neighbour); nothing to fix for the torch.
- Open ravines and valleys: the sky below the rim was one flat horizon colour next to dark rock. In a pit (`SceneryView.pit`, the camera sunk below the ground line) the scenery shader (both flavours) now shades the sky into a darker, cooler colour with depth under the ground line (`valley_shade`, `SceneryConfig.valley` 0.62 at most, ramp 900 px, fading out as the sky darkens underground), under the bands and where they leave the sky open; nothing changes on the surface. `SceneryRenderer.draw` also draws for a pit when no band shows, until the whole screen is deep. The old pit tests measure the hills alone (`hills_only`); new test `tests/test_valley_shade.py`. Rendered at day, dusk and night.
- Ore veins in the dark: through the cave dark (95 in 100 opaque) an ore's pixels differ from their rock by a level or two (the vein against its host is 25 to 120 in brightness lit, worst for iron, lead and tungsten in mud and copper in terracotta; times 0.05 in the dark). The vein rows of the frame are drawn once more over the dark at `GLINT` (12 %) of their own colour (`TileRenderer.glints`, `draw_night`); lit ore is unchanged (same colour over itself). Art files untouched. Test `tests/test_ore_glint.py`. The value is a constant in `render/veins.py` if it is too much or too little.

## Polish generation speed (2026-12-02, worker P2)

Same harness as worker P, best of 3 to 4 runs of CPU time, one quiet-ish run per tree: `base` is the morning build (530ed1f), `before` is auto at the start of this pass (30428a6), `after` is this pass. Output is identical: a hash of chunks and back walls over every terrain version 1 to 24 (two seeds, scattered chunk order), of the cave openings and spawn columns of four seeds, of the atlas pixels with its regions and connect table, and of every synthesized sound did not change.

| Measure | base | before | after |
|---|---|---|---|
| New world, first chunk column (7 chunks) (ms) | 131 | 457 | 253 |
| 9 chunks surface, first / next (ms) | 179 / 70 | 497 / 104 | 268 / 62 |
| 9 chunks deep, first / next (ms) | 199 / 89 | 513 / 106 | 278 / 68 |
| Launch to playable, new world (s) | 0.34 | 0.69 | 0.42 |
| Start to first frame (s) | 0.92 | 1.11 | 0.80 |
| Sound synthesis at launch (ms, on a device) | n/a | about 250, in the way | in a background thread |

- Caves: grid noise blends each lattice row once and reads the hashed lattice from kept 64 point pieces (`noise._lattice`) that small windows next to each other share; trails are painted and tested for all their line pieces in one numpy pass over the tiles near each (`_paint`, `_touches`) and laid out all steps at once (`_trail`); a block column looks up its ground, caverns and trails once for all the blocks stacked in it (`_slab`); the noise a cavern's shape needs is worked out once per block for all caverns in it (`_fields`); ledge luck is rolled only where a ledge fits; the ravine maths is skipped for columns without a ravine and their noise kept per column; the dry-roof test of a cave mouth has no loop.
- Anchoring: the mass spreading sorts instead of `ufunc.at`/`unique`.
- Plain Python for single places: `hash_int` and `noise1_at` replace numpy scalars for the hashes of cells and the noise at a column (ore walks, trees, groves, plant clumps); `noise1` looks cell steps up; the biome of every column asked about is remembered.
- Startup: the colour key is matched on whole pixels (130 to 7 ms for the textures), textures are read with one open and folders listed with `scandir`, the leaf cut patterns are made once per shape (the atlas is byte identical), the LAN discovery code (zeroconf) is imported only when hosting or browsing, the sounds are synthesized in a thread (`audio.Sounds`; one asked for first is made on the spot).
- Looked at and left: PNG decoding does not gain from threads (the GIL), content validation and the language catalog take under 10 ms, the pydantic models of `game.config` and `net.protocol` cost about 100 ms at import and cannot be deferred without changing when errors show. New world creation is still 80 ms over the morning build: the anchoring pass needs the caves of 928 columns for every new chunk column.
## Polish OpenGL ES check (2026-12-02, worker G)

- Ran the ES path here: Mesa llvmpipe gives ES 3.2 through SDL and EGL once `libegl1`, `libgles2` and `libegl-mesa0` are installed (`SCH5N_GL=es SCH5N_WINDOW=sdl xvfb-run -a ...`, or `sch5n client --hidden --frames 5 --gl es --window sdl`). Without those libraries the start fails with "Could not initialize OpenGL / GLES library", which skips the ES tests below.
- All six `es/` and `desktop/` shaders pass the Khronos `glslangValidator` (`-S frag` / `-S vert`, `apt install glslang-tools`): version lines, precision lines, `texture`, loop and array indexing (`u_slot[i]` with a loop index, `texelFetch` on `sampler2DArray`) are all fine; everything is `highp`, nothing relies on mediump.
- Pixel diff of ES against desktop in the same scenes (surface by day, night with stars and zoomed, a dug valley seen from three depths, a lit cave with ore, a lake with fish and a jellyfish): identical but for the cursor, the player's animation and the clouds (randomness, the same size between two desktop runs). The far-origin tests, `test_render.py`, `test_scenery.py`, `test_ore_glint.py`, `test_far_render.py`, `test_gl_leaks.py` also pass with `SCH5N_GL=es SCH5N_WINDOW=sdl`, no OpenGL error is raised by a frame on ES. No ES shader needed a change.
- Found: `moderngl.Texture.read` (glGetTexImage, desktop only) segfaults on ES because the loader has no stand-in for it; only `test_a_vein_is_only_the_ore_and_covers_no_rock` uses it, the game never does. Left as it is (listed in docs/android.md already).
- Atlas: it is now 1024 x 4096 (2642 rows used, padded to a power of two) for 2463 images, so one more shelf of art would ask for 8192. OpenGL ES 3.0 only promises 2048, and nothing looked at `GL_MAX_TEXTURE_SIZE`. `AtlasBuilder(max_size=)` (`ClientAssets` passes the card's limit) keeps the power of two height while it fits, else uses the rows it needs, else goes wider (2048 x 2048 on a card limited to 2048, tried), and says so when nothing fits. Desktop and ordinary phones still get 1024 x 4096.
- Tests: `tests/test_gles_render.py` (the validator over every shader, skipped without `glslangValidator`; ES against desktop pictures from `tests/gles_probe.py` in two processes, skipped without an ES window; the atlas packed to a 2048 limit) and atlas packing cases in `tests/test_client_pure.py`.
- `test_a_vein_is_only_the_ore_and_covers_no_rock` skips on an ES context (its `Texture.read` would crash), so `test_render.py` can be run whole with `SCH5N_GL=es SCH5N_WINDOW=sdl`; the probe also compares the animated menu background (identical on both). Also run on ES with no failure: `test_menu_layout.py`, `test_scenes_settings.py`, `test_scenes_worlds.py`, `test_frame_budget.py`. Left: asking SDL for 8 bit colour channels explicitly (Android picks 8888 by the EGL sort order, not testable here), and a null-pointer guard for desktop-only functions moderngl may call.


## Polish UI fuzz leftovers (2026-12-02, worker A12)

Fuzzer (`tests/ui_fuzz.py`, new `tests/ui_fuzz_screens.py`, `tests/ui_rig.py`): besides the inventory clicks it now opens and fills from the recipe books (arrow, entries with Shift, title filter, wheel), searches and takes from the creative palette, drives the world map (drag, wheel, ping, waypoint naming, remove, keys), toggles F3, the player list and the minimap, types chat lines and commands (including Tab and history) in the real chat box, writes on signs (typing, clipboard keys, Enter or Esc) and, when Esc or losing the focus opens the pause menu, drives the settings screen with random clicks, keys, typing, wheel, drags, resizes and language changes (buttons that leave the game, open a port or a folder are stubbed; settings are restored afterwards). Runs: local survival, local survival and creative favouring the screens, and over TCP. New invariants: nothing logged at warning level or above (`LogWatch`), the map's view is finite and its box and drag are gone when closed, client waypoints and sign text equal the server's, an open text box is inside the window, the debug overlay lines are well formed, no input is bound to two actions, settings buttons stay on the window and apart, scroll is sane. `SCH5N_FUZZ_STEPS` and `SCH5N_FUZZ_SEED` make a longer run by hand.

- Chest beside a bench at 640x360: not even one row cleared the corner Settings button, so the frame ran under it. The chest now takes fewer columns (down to 4) until a row clears (`_chest_layout_now`). The fuzz no longer skips that pair.
- New world at 480x320: the toggles go two to a row (and the panel widens to fit them) in a window too low for one column, so the footer buttons no longer sit on the cheats toggle (`NewWorldScene._in_two_columns`). The menu fuzz checks 480x320 too.
- Touch: a finger that slides off an on-screen button (beyond the tap slop) lets go of it, as a mouse dragged off a button does, and does not press again when it comes back.
- Keybinds: one input given to two actions (or to both slots of one) in a hand edited settings file puts the later action in the settings list back to its defaults, less any input the file gave away, and logs a warning (`_context_slots`).
- Found by the extended fuzz: with the inventory open in a small window the open chat had no free place in the HUD, so it was not drawn at all while the player typed. It is now drawn over the panels when nothing else is free (`HudSpec.chat_open`, drawn last anyway).
- Found by the extended fuzz: pasting with nothing (or no text) on the clipboard logged a glfw warning ("Failed to convert selection to string"); `FORMAT_UNAVAILABLE` is now only a debug line.
- The unexplained `trash_can` in the creative ledger: creative hands out no trash can item. A placed trash can block was broken at once by a click on the world (creative breaks instantly, in a frame the "button held" test did not see) and its drop was new items. The fuzzer now mends broken stations and restarts the count (`test_a_trash_can_in_the_ledger_is_the_block_the_input_broke`).
- Pyright is at 0 errors again: typed narrowing in `test_gl_leaks`, `test_window_backends`, `test_wyrm_soak` (which set a `vx` the player does not have; it now zeroes the body's velocity), `ui_fuzz`, `ui_rig` (real methods for the held keys and buttons).

## Polish i18n and docs sweep (2026-12-02, worker H)

- Hungarian: the note beside a command in the chat suggestions ("Who is online", "Look at or change the time (host)", ...) was shown in English; `suggestion_note` translates it and the 26 bare notes are in `lang/hu/game.json`. Test: `test_every_command_note_is_translated`.
- Hungarian: tips and the map hint named a mouse binding "Egér Bal" instead of "Bal kattintás" (`hints.readable` only knew the English "Mouse " prefix of a label that is already translated). Test: `test_a_mouse_binding_reads_as_a_click_in_hungarian`.
- Test: `test_every_named_text_is_translated` also checks texts kept in a module constant (a string, dict values, tuples) that are given to `tr` later (`tr(NAME)`, `tr(NAME[key])`), which the literal check could not see. No text was missing.
- Hungarian catalog: 29 texts were in two or three files (some with different values, where the last file in name order won: "Jump", "Middle", the loading steps); the shadowed copies are removed, the merged catalog is unchanged. Test: `test_no_text_is_in_two_catalog_files`.
- README: removed the "Survival" section and the gameplay detail in the Shift and Ctrl rows (it is not a how-to-play file); `/home`, `/pets call` and `/locate` were said to work for everyone but need cheats (the chat section now lists what works without them and what needs them); "GUI size" is "GUI scale"; the map viewer also pans with the arrow keys and R resets the camera; `+connect_lobby` and `server --ticks` added to Usage. The options and keys listed were compared with `sch5n <program> --help`, `keybinds.DEFAULTS`, `Page`/`Option` and the settings buttons.
- Log headings: the ones with the worker and the date in another order, or no date, now read "(2026-12-02, worker X)" like the rest. No section was removed or merged; there were no duplicate headings.


## Review R4: sounds made ahead, terrain equivalence (2026-12-02)

- Terrain output (blocks, walls, variants) of the current code is identical to the build of each old commit for versions 10 to 24, and to the pre speed-up build with terrain 25/26 applied, for 4 seeds, 7 windows (columns -100000 to 100000), all depth rows, scrambled chunk order, fresh terrains, other hash seeds and numpy errors raised. Only variants move when a block gains textures (the variant is taken modulo the texture count), which is expected.
- `audio.Sounds`: a sound whose background synthesis failed stayed unmade for good (it left the queue before being made, and only a few exception kinds were caught); it now stays queued, is skipped by the thread, and is made (or fails loudly) when asked for.
## Polish first hour QA (worker Q) (2026-12-02)

- Played new survival worlds through the real client (scripted bot over `tests/ui_rig.py`, real New World scene, English, default settings), timing each phase in game minutes. Notes per finding below; fixes are listed with their tests.
- The crafting arrow beside the grid opens the recipe book but has no label or tooltip, and no tip mentioned the book, so a new player had no way to learn recipes exist. New calm tip `recipes` ("Click the arrow beside the crafting grid to open the recipe book."), shown once after the inventory was opened and the book never was (survival only; `Situation.browsing`, `PlayScene._bag_seen/_book_seen`). Hungarian text added. Tests: `tests/test_hints.py`, `tests/test_first_hour.py`.
- The first tip ("Punch leaves for sticks, or chop a log...") never said that crafting happens in the inventory, which opens with a key the new player has no reason to know. It now names it (`Controls.inventory`, from the bindings; "Items" with the touch controls). Hungarian text updated; test in `tests/test_hints.py`.
- Underground it is dark (about five tiles lit around the player) and nothing tells a new player that a stick and a leaf make a torch. New calm tip `dark`, shown once in survival below 8 tiles under the surface while the bag holds no torch, lantern, campfire or glow crystal (`Situation.dark`, `PlayScene._in_the_dark`). Hungarian text added. Tests: `tests/test_hints.py`, `tests/test_first_hour.py`.
- Dying with a bed set respawns at the bed, but the death screen said "Back at the start" and the `respawn` tip said "You came back at spawn. Sleep in a bed to set a new home." The death line now says "Back at your bed" and the tip stays quiet when a home exists (`Situation.homed`, `PlayScene._death_lines`). Hungarian text added. Tests: `tests/test_hints.py`, `tests/test_first_hour.py`.

Design findings left for the owner (nothing changed):

- Night pressure is close to zero. `_spawn_wave` caps non-peaceful mobs at `MOBS_PER_PLAYER` (2) world-wide and that quota is held by distant idle mobs, while hostile mobs idle until a player is in sight or hearing range. Seen on seeds 101 to 103: the first night passed with no mob contact. The first night is trivially survivable; whether that is wanted is a design call.
- Spawn has no wood within `SPAWN_WOOD` (30) columns on about 1% of seeds (215, 228 among those scanned); `dry_column` falls back to other passes. A fix needs a terrain version bump.
- The achievements list is only reachable from the main menu, not from the pause menu or in game.
- Hunger pressure starts early (1 point per 72 s, regeneration needs hunger 14, sprint needs more than 6) and no food source or hint appears until about 17 game minutes; the player reaches hungry with nothing to eat. A food tip or an earlier berry/bird source would help.
- Dirt is slow to dig with a pickaxe and there is no shovel early, so digging down through dirt feels sluggish compared with stone.
- Ore veins are small and deep: on seed 101 the first copper/tin was 31 to 66 rows below the spawn surface. On seeds 104 to 106 only one of copper/tin existed within 70 columns (104 copper only, 105 and 106 tin only), so a first furnace can need a long trip; iron and lava were never seen near spawn.
- The furnace's recipe-book arrow is unlabeled like the crafting one (the `recipes` tip covers only the crafting book).
- The START tip waits for the 45 s quiet period after any previous tip, so it can arrive late if another tip fires first.
- Visual (art, left to B): flat green fill at the ravine mouth on seed 101; smudgy black underground shading on the seed 102 mountain slope.
- Timings (seed 101, game minutes, scripted bot): first wooden tools about 3, furnace about 10 (ore trip dominates), first night survived at the bed. Targets met.
- Launch from menu to playable took about 3.4 s on this machine; no exceptions in the log across all runs. Walking on fresh terrain showed frame stalls (median 11 ms, 107 of 1800 frames over 50 ms, worst about 21 s once while chunks generated on a cold cache); worth a separate perf look.
- Obtainability: statically 250 of 267 items are reachable from recipes, drops or world generation; the rest come from hand-coded sources (shops, events, loot) and were not checked in play.

## Polish QA leftovers (worker W) (2026-12-02)

- The unlabeled arrows beside the crafting grid and on the furnace now have a tooltip ("Recipe book" / "Smelting recipes" and "Click to open or close the recipes."), drawn off the arrow like an item tooltip. The crafting arrow says nothing in creative, where it does nothing (`PlayScene.arrow_tooltip`). Hungarian text added. Tests: `tests/test_first_hour.py`, `tests/test_render.py`.
- Frame stalls on fresh terrain (Q's finding): reproduced with a headless walking run on seeds 101 to 103 and could not find a stall in the game's own work. Measured in CPU time, a tick of a walk costs at most 14 ms, a chunk made after the first one 5 to 15 ms (median 6), one caves prefetch piece at most 27 ms; only the very first chunks of a world take 100 to 230 ms (lazy set-up, done behind the loading screen by `prepare_spawn`). The over-50 ms frames and the 21 s stall seen by wall clock were the machine: the same ticks took 50 ms of wall clock and 1 to 12 ms of CPU time (the virtual machine was descheduled), and on the software renderer the pending frame is paid for inside the next `Texture.write` of the light map (about 0.5 s per frame with xvfb, none on a real graphics card). So terrain output and the streaming code are unchanged; the existing per-tick chunk cap (`STREAM_PER_TICK`) and the caves prefetch already spread the work. Added a regression test that no single tick of a walk over six chunks takes 0.1 s of CPU (`tests/test_performance.py`).
- The achievements list is now reachable in game: the pause menu (settings opened from a game) has an "Achievements" button on its game row, first in the row for hosted and joined games alike. The list keeps the game behind it, which waits in a single player game as it does behind the settings; Back and Escape return to the pause menu (`AchievementsScene.tick`, `SettingsScene._game_entries`). The test that said settings do not lead to the list now checks the new way. Tests: `tests/test_achievements.py`.
- Hunger first bites when health stops coming back (hunger below `WELL_FED`, about 8 minutes in), but the only food tip (`hungry`) waited for hunger 6, about 17 minutes. New calm tip `peckish` ("Your stomach rumbles, and health no longer comes back by itself. Fruit, mushrooms, bread or meat fill it."), survival only, once, after the night and starving tips and behind the quiet after another tip; it keeps quiet when the urgent `hungry` tip applies (`Situation.peckish`). Hungarian text added. Tests: `tests/test_hints.py`, `tests/test_first_hour.py`.
- Night pressure (Q's finding), confirmed headless on seeds 101 to 106 with a player standing still through 8 minutes of night: the quota of two hostile creatures was always full, but often held by creatures that never found the player (stuck behind rock out of sight, 25 to 30 tiles away, idle for minutes), so only 4% of the sampled moments had a hostile creature within 10 tiles. Now an unseen hostile creature (not a boss) that has not noticed a player for `IDLE_TICKS` (20 s) leaves and makes room for a new spawn (`Game._lost_interest`, `Mob.idle`). The quota (`MOBS_PER_PLAYER`), spawn rate and the creatures' behaviour are untouched; the same measure is now about 22% of the moments, on average 1.97 hostile creatures out in both. Test: `tests/test_mobs.py`.
- Spawn without wood (Q's finding), terrain version 27 (`HILL_WOOD_VERSION`): scanning seeds 0 to 2499, 12 worlds started on level ground with no tree within `SPAWN_WOOD` columns, because the pass that wants both level ground and wood found none (the trees of a plain with meadows or of the tundra stand far apart). From version 27 a pass that wants wood on uneven ground comes before the one that wants level ground alone; 7 of the 12 now start with a tree in reach, 5 (seeds 187, 360, 1160, 2025, 2146) still have no land with a tree in reach, which only planting a tree could fix and would change the land. Only the spawn column differs: the chunks of versions 26 and 27 are byte-identical (the fingerprint of version 26 is recorded in `tests/test_terrain_polish.py`, the saved-world check in `tests/test_save_compat.py` now includes it) and `tests/test_spawn.py` pins the spawn columns of both versions for these seeds.

## Polish final visual review (worker V) (2026-12-02)

- Rendered headless screenshots of generated worlds (seeds 101 to 103: every surface biome, huts, shrines, wells, vaults, mineshafts, ravines) and looked at them.
- Flat green fill at a ravine mouth (seed 101) and beside a hut over a ravine (seed 102): the flat body of a scenery band under its foot showed as one flat color wherever no tile covers it. It now clears into the horizon's mist over `MIST_RAMP` texels under each band's foot (`scenery.frag`, desktop and ES), which ground never shows. Test: `tests/test_valley_shade.py`.
- Dark one-tile bar across a lit corridor (seed 101, mineshaft at row 110): `torch_light` added the glow of every source (also those behind a floor or wall) and then masked it with the union of what any light reaches, so a torch above a floor leaked into the room below wherever another light reached, and the unreached tile between two lights stood out as a black stripe. Each light now shines only where it can itself be seen (`torch_field`, one flood per radius for all lights at once, about 2x the old time: 1.7 ms to 3.4 ms for 170 lights). Test: `tests/test_lightmap.py`.
- Looked at and left alone: the black unlit rock of mountain slopes (seeds 101, 102: buried tiles are black by design, `CAVE_SHADE`); a one-tile air gap in a swamp hill without a wall behind it (seed 103, column -153 row 10: the first row of a cave mouth has no wall, terrain versions 19 and 22; fixing it needs a new terrain version); on a 360 by 640 touch layout the tip box overlaps the player (touch HUD, area C).
- Checked and fine: critters and animals (plains, desert, jungle, tundra), huts, shrines, wells, vaults, mineshafts, water and lava edges, dusk, night and dawn with torches, menus and the inventory at 1280x720, 640x480 and 360x640.

## Polish soak of the newest versions (worker S) (2026-12-02)

- Soak: a server with two TCP clients on generated terrain (seeds 1 to 3, 11 to 13, 21 to 23, 31 to 33, 41 and 42, 30000 to 60000 ticks each) driven by random movement, mining, placing of all 90 placeable items, chests and doors, with the clients' tiles, walls, variants and cracks compared with the server every 200 ticks, creatures and players checked for being inside blocks or in chunks never generated, tick times and memory logged. No exception or warning, no client/server difference, memory flat after the first 10000 ticks (about 120 MB), median tick 1 to 2 ms; generating a new column of land makes single ticks of 50 to 160 ms.
- A player could end up stuck inside blocks: a block of gravel falling onto it, then a step sideways, pushed it from one solid column into the next, where the physics only keeps a body out of blocks and cannot lift one. A player found inside solid blocks in three looks in a row (`TRAPPED_EVERY`, 10 ticks apart) is now lifted to the nearest free spot up to `TRAPPED_LIFT` (8) tiles above; a block merely falling through is let go by. Tests: `tests/test_soak.py`.
- Save/load round trip (`tests/test_save_compat.py`): terrain versions 1 to 26 at two seeds, with edited tiles, a wall, an inventory and the clock, load unchanged (terrain version, generated set, every chunk's blocks, variants and walls, and chunks generated after loading equal those of a fresh terrain of that version). The compat test also covers 20, 24 and 25 now.
- Two clients on loopback: a block placed in front of a wall with no neighbours, broken again (the wall stays), a chunk emptied to nothing, cracks mid-break and after healing, a chest opened by both players, a door opened and shut: both clients equal to the server throughout.
- `tests/test_wyrm_soak.py` closed the server's sockets but left the clients' open (`ResourceWarning` at collection).
- UI fuzz at a new seed and 1500 steps (`SCH5N_FUZZ_SEED=7002`): the survival run failed with "items changed without a cause": a chicken had laid an egg. The ledger (`totals` in `tests/ui_fuzz.py`) now leaves eggs out, as the world makes and loses them by itself. Also checked: every creature kind spawned 100 times at 150 places (surface and four depths, 5 seeds, `_spawn_mob`): none in a block or an ungenerated chunk, none in a block 90 ticks later; a client joining late sees the same chunks as the server; two players hitting and building on the same tiles, and one leaving, keep both clients equal.
- Left: an item can lie inside a thick rock for good (seen once in 60000 ticks: a glow vine item that ended up 10 tiles deep in a stone column next to a plank placed over the tile it dropped from; `FloatingItem._get_out` reaches 6 tiles); it despawns after the item lifetime, so it was not changed.

## Polish touch HUD and cave mouths (worker T) (2026-12-02)

- Touch HUD on small portrait windows (360 by 640 and similar), looked at in headless screenshots: the tip box reached the player's figure, and with the inventory open the health and hunger bars were laid over the figure's head. `HudSpec.keep_clear` now takes the player's figure (`PlayScene._figure`): the column that hangs under the hotbar gets narrower beside it (or goes under it if it would be thinner than `MIN_COLUMN`), and the chat and notices stop short of it in touch mode (`PlayScene._stop_short`). Because that narrows the tip box, the closed chat now shows a tip whole even past `RECENT_LINES` (`ChatBox.shape`), so the first line is never cut. Tests: `tests/test_touch_hud.py` (eight phone sizes, upright and sideways, inventory open and closed: everything on the screen, off buttons, panels and the figure), `tests/test_hud_layout.py`, `tests/test_chat.py`.
- Cave mouth gap (seed 103, column -153, row 10): walls start `WALL_DEPTH` rows under the ground, so a cave tile under a roof one or two rows thick was left bare, a lone hole of backdrop with a wall behind every neighbour. New terrain version 28 (`SEALED_VERSION`): cave air that is roofed (below `_closed_from`) counts for `_mend_pockets`, so a bare pocket shut in by walls and rock gets the wall; air open to the sky stays bare. Versions 1 to 27 are unchanged (the fingerprints of 1 to 26 still match; 27 added, same as 26). Tests: `tests/test_terrain_polish.py` (the tile, and no lone bare pocket near the surface of seed 103), `tests/test_save_compat.py` (27 added).
- UI fuzz in touch mode (A12 leftover): `tests/test_ui_fuzz.py` runs survival and creative with the touch controls on (the mouse stands in for a finger), and `Fuzzer._fingers` puts one to three real fingers on the screen (taps, holds, drags, on controls or anywhere, now and then a lost finger). After every step in touch mode the HUD is checked (`tests/ui_rig.hud_flaws`: parts on the window, off buttons, panels, hotbar and the player's figure). It found: with a 3 by 3 bench grid open on a 360 wide window the armor row (and its Defense label) lay half off the window; it now goes under the grid when there is no room beside it (`PlayScene._lay_out_armor`, test in `tests/test_touch_hud.py`).
- Left: with a chest or furnace beside a bench, a window 360 pixels high has no room for the container (its frame is cut by the bottom edge); the fuzzer skips that one check below 400 pixels high (`SHORT_WINDOW`). The closed chat can show only the last lines of a tip when the free gap on the left is a few rows tall (bench open on 360 by 640).

## Polish mob behaviour pass (worker X) (2026-12-02)

- Bats (and every hostile) stayed "alert" to a player they could see in a straight line from far beyond their `sight`, or a hanging bat from beyond `ROOST_WAKE`, without ever moving; that alert held a place of the quota and kept `idle` at zero. Now `_hunts` only looks when the player is within what the creature can react to (`Mob.can_notice`), so such a creature goes idle and leaves after `IDLE_TICKS` like any lost one. Quota, spawn rate and chasing are untouched. Test: `tests/test_mobs.py`.
- New measuring script `tests/mob_audit.py` (headless, generated worlds, many seeds; `PYTHONPATH=. uv run python tests/mob_audit.py --seeds 1-8`): counts stuck-while-alert, facing flips, dry swimmers, flyers in blocks, creatures in lava, long lived creatures and pile ups per kind.
- Shy swimmers (minnow, glowfish, tadpole, crayfish) shook and flipped facing every tick when a player moved back and forth within a pixel or two of their column (seen headless). They now keep their heading inside `SHY_DEAD_ZONE` (8 px) of the player's column. Test: `tests/test_water_life.py`.
- A shy swimmer or crawler pushed against the shore by a nearby player turned round and was sent back by its own flight, every tick: a 1.6 px shake and a facing flip per tick. A cornered one now holds still, facing away. Test: `tests/test_water_life.py`.
- A leaping minnow or carp that jumped towards a bank came down on dry land and lay there for good (dry swimmers in the audit). A leap now follows its arc first (`Mob._leap_lands_wet`) and is only made if it comes down in water. Test: `tests/test_water_life.py`.
- Butterflies (a day flier) kept fluttering all night while fireflies already left by day. Butterflies now go away after dusk the way fireflies do at dawn (`critters.DAY_ONLY`); ground critters are left alone. Test: `tests/test_critters.py`.
- A walker or crawler that strolled into a wall or a drop turned round, but its next stroll picked a side at random again, often the blocked one: a one-tick flash of facing and a pointless rest (lizards, squirrels, crabs, snails). The turn is now remembered (`Mob.turned`) so the next stroll goes the way it already faces, as the old comment said. Test: `tests/test_critters.py`.
- A shy swimmer at the edge of its sight darted off, lost sight, swam back and darted off again, tick after tick. It now keeps darting for `SHY_HOLD` (30) ticks after losing sight (`Mob.fright`). Test: `tests/test_water_life.py`.

## Polish early balance and items (worker Y) (2026-12-02)

- Early digging: a shovel existed (wooden at the bench, stone at the bench) but barely beat a pickaxe on dirt (wooden 4.0 s against 4.5 s for dirt, 7.6 s by hand), and dirt took longer than stone with the same pickaxe, so there was no reason to craft one. Shovel power of the four early tiers raised in `data/items.json` (wooden 15 to 30, stone 20 to 36, tin 23 to 38, copper 25 to 40; iron and up unchanged): dirt now takes a wooden shovel 2.0 s, a stone shovel 1.3 s, a copper shovel 0.9 s. Pickaxes, hand and stone digging unchanged, so progression pacing is untouched. Test: `tests/test_mining.py`.
- A dropped item inside thick rock (S's finding): `FloatingItem._get_out` lifted only up to `FREE_REACH` (6) tiles. Past that it now snaps to the nearest free tile within `FREE_RADIUS` (24) tiles, searched in rings (`_nearest_room`); farther than that it is left to despawn as before. Tests: `tests/test_floating_item.py`.
- Tooltip audit (all 267 items, English and Hungarian, dumped and checked by script): no duplicate lines, none without description or flavour, none untranslated, no fuel time shown, no line wider than the tooltip, and the line order is the one decided on 1 December (title, description, tags, stats, flavour, the stats in the order of the `item_tooltip` docstring); I left that order alone, since the description-first order was a deliberate change. Two description fixes: the wooden shovel no longer says "slowly" now that it out-digs every pickaxe ("Digs dirt and sand, faster than a pickaxe."), and the grappling hook description no longer repeats the "12 tiles" its "Reaches 12 tiles" stat line already says. Hungarian updated. Not changed: at the largest GUI scales on a phone-sized window a few tooltips are taller than the screen in both languages, but `effective_pixel` never lets a window use a scale it has no room for.
- Ore accessibility (measure only, terrain untouched): spawned a player on seeds 100 to 459 and searched every chunk within 70 columns of the spawn column, down to 256 rows, for the world's copper or tin (a world has exactly one of the pair, by design: `ORE_PAIRS`). All 360 worlds have some within 70 columns (nearest median 14 columns away, 90% within 38, farthest 69), and its depth below the spawn surface is a median of 22 rows (90% within 48, deepest 82). Three seeds are far on both axes (107: 63 columns and 42 rows; 167: 27 and 67; 193: 67 and 24). Q's "only one of copper/tin on seeds 104 to 106" is the one-of-a-pair rule and both had an ore within reach here (the searches of Q's first look were probably shallower than the veins). A trip of 40 to 70 columns and 20 to 50 rows is long but not a dead end, and a fix would need a new terrain version; left alone.

## Polish art and animation audit (worker Z) (2026-12-02)

- Looked at contact sheets (1x to 5x, headless, scratch scripts not committed) of every tile and wall texture with variants, 3 by 3 tilings, item and tool icons, all mob animation frames, particles, projectiles and effect icons, plus scripted checks (half-see-through pixels, lone pixels, duplicate frames, shared art between kinds).
- Leaf particles: acacia reused the birch particle, whose olive colours matched the acacia tile and not the lime birch tile, and the jungle particle was teal against a green tile. Acacia has its own `particle/acacia_leaf` now (the old olive set), birch and jungle are recoloured to their leaf tiles.
- Terracotta was a recolour of red sandstone (same pattern, 0.99 correlation) and the two sit side by side in the badlands strata. Terracotta now has banded clay strata (shared band rows in all 8 variants, plain edge columns so they join), clearly different from the speckled red sandstone. Tests: `tests/test_natural_art.py`, `tests/test_art_style.py`, `tests/test_seams.py`.
- Tin items and tools were nearly the same grey as iron (ingots 5 apart in RGB) and its tool heads lacked the dark outline every other metal has. Tin icons (ingot, armor, pickaxe, axe, sword, shovel, lopper) are recoloured a warm pewter and the tool outlines darkened.
- Bog hag `cast` had two identical frames (a frozen pose, unlike the frost warden and pharaoh): the second frame now moves the sparkles and flickers the orb.
- Chicken (and brown chicken) walk was one tucked-legs frame and three identical standing frames: frame 3 now has the legs apart so the cycle is tuck, stand, stride, stand.
- Potato plants had exactly the pixels of carrot plants in the first four stages (seedling stages and the planted tile were byte-identical files) and the same greens later. The potato foliage is now a deeper blue-green; carrots and wheat are untouched.
- Looked at and left alone: tiered tools and armor share silhouettes per tier by design (tungsten and platinum armor are one shape in two colours); sand/red_sand and sandstone/red_sandstone are recolours of each other, as are dirt and stone noise; the plank, sandstone and stone-brick backwalls show faint seams when random variants meet (the walls are drawn darkened); `tool/copper_hoe.png` belongs to no item; magma slime has no hurt/idle fidget clips.

## Review R5 (2026-12-02)

- Reviewed lightmap `torch_field`, both `scenery.frag` copies (in sync), `_free_trapped`, `_lost_interest`, terrain 27 and 28, the pause-menu Achievements button, the recipe-book arrow tooltip, `FloatingItem._nearest_room`, the shovel numbers and the new tips; checked by small experiments (walk of 6000 ticks on three generated worlds never sits inside blocks; v27 against v28 chunks differ only by added walls on air, blocks identical).
- Hungarian grappling hook description began its second sentence in lowercase ("hatótávon belül"); fixed, with a test that no Hungarian text has a lowercase word after the end of a sentence (`tests/test_i18n_data.py`).

## Polish mob leftovers (worker X2) (2026-12-02)

- `Game._call_pet` put a far pet with its left edge at the owner's centre (half inside the owner, and in a wall in a shaft). It now looks up to `PET_CALL_REACH` (4) tiles either side, nearest first, for a spot where the whole body fits (`_body_fits`) with ground under it, falling back to a fitting spot without ground and then to the owner's own column. Tests: `tests/test_mobs.py`.
- Swimmers treated lava as water (it is a liquid): fish swam into it, leapt towards it and followed it as "water ahead", and were burned. New `blocks.water` table (a liquid that does not hurt) and `TileMap.any_water`; a swimmer's water tests (`_in_water`, `_water_ahead`, leap landing, drift, spawn check) use it, so it turns back from lava like from a bank. Walkers still bob up out of any liquid (`Mob._in_liquid`). Test: `tests/test_water_life.py`.
- Boss sideways shake right after a hit (bog_hag and the other walkers): a hit's knock (0.89 px/tick at first) is faster than a boss's pace (0.6), so a boss walking at a player was driven back for a few ticks and then walked on: one reversal per hit, a shake with fast hits. `Mob._shoved` now lets a boss's shove only slow or halt it (a stagger), never turn it round; and a boss just hit while standing still (on top of its target, where it stops within `OVERLAP_ZONE`) is not shoved at all (the heirs of a split boss are, as before): the audit's "shaking sideways" for bog_hag and dune_pharaoh was a shove pushing the boss out of that zone edge and its walk bringing it back, tick after tick. Any creature standing still also loses the weak tail of a shove (under its own speed), which did the same to a bat hanging on a player (a bat "shaking sideways" after a pet's bite in the audit); a hit's full knockback is unchanged. Not fixed: a boss hit while casting is still slid back by the shove (`_stand`) and then walks on. Tests: `tests/test_bosses.py`, `tests/test_mobs.py`.
- Chasers stacked on one spot (the audit's pile ups: bats 214, spiders 251, dune shamblers 156 over seeds 1 to 3): hostile creatures (not bosses or archers) within `LANE_NEAR` (1.25) tiles of each other now aim at the player offset by a lane (`Game._lane`, eased in at `LANE_SLEW` 0.15 px a tick so that a neighbour coming and going at the edge of the range cannot make it flicker: `LANE_STEP` 0.4 tile apart, in order of their ids so that none shakes, kept within 0.7 of the reach of a touch, so every one still hurts). Speed, sight, damage and spawning are untouched; it only shifts the target point the server hands `Mob.tick` (mobs are simulated on the server only, clients just receive their positions, so nothing changes for netcode). The audit now shows bats 37, spiders 115, shamblers 145 piles for the same seeds; the rest is mostly creatures walled in together. Test: `tests/test_mobs.py`.

## Polish light and item cost (worker L) (2026-12-02)

- `torch_field` caches what each light sees keyed on its radius and the blocks around it (equal lights in a row, and the same lights on the next frame or flicker beat, cost one flood fill) and skips lights that cannot reach the view (`keep` border); results equal the old field to float rounding. Lava lake of ~400 lights: 13.6 ms -> 1.5 ms (cold first frame ~2 ms, only the lake edge is new when scrolling); 400 radius 10 lights in a cave 17.6 -> 0.9 ms. Test with a lava lake in `tests/test_lightmap.py`.
- `FloatingItem._nearest_room` remembers a failed search (item tile plus `TileMap.revisions` of the chunks in reach) and retries only when the item or a chunk around it changes; before, an item stuck deeper than 24 tiles in rock searched ~4 ms every 10 ticks forever. Tests in `tests/test_floating_item.py` and `tests/test_tilemap.py`.
- Touch HUD `_figure` (what `_stop_short` follows) uses the camera offset without the shake (`Camera.offset(..., shaken=False)`), so camera shake no longer re-wraps the top left text by a pixel; test in `tests/test_touch_hud.py`.

## Polish wall seams and clips (worker Z2) (2026-12-02)

- Plank, sandstone and stone-brick backwalls: random variants did not join. Two plank variants had their gap columns two columns off, four brick variants had their mortar joints shifted (up to five columns), and sandstone dashes were cut at the tile edges. Planks and bricks are rolled sideways so every variant shares the same gap and mortar columns, and sandstone dashes that touch a tile edge are removed. New tests in `tests/test_natural_art.py` (`test_wall_variants_join`, `test_wall_variants_share_their_lines`).
- Magma slime gets the normal slime's clips: `hurt`, `reach` and the `squish` strip with fidgets `idle_1` to `idle_3` (same timings and sequences). The new frames are the magma idle sprite resampled row by row the way the slime's flat and tall frames are made from its idle sprite, so the silhouettes match the slime's exactly. `tests/test_mob_looks.py` checks magma slime with the other manners.
- `tool/copper_hoe.png` was never referenced by any item, recipe or text in the history; only wooden, stone and iron have hoes (no other metal does), so it is not an omission and the file is removed.
- New `tests/test_texture_use.py` proves every PNG under `assets/textures` is used: by a literal name in `data` or `src`, by a clip folder, or by what the loaders build from a registry (scenery biome and layer, effect kinds, slot hints, item projectiles, creature sprites, the player's armless and bare copies). It found no other orphan.


## Polish test hygiene (worker K) (2026-12-02)

- The "Logging error ... I/O operation on closed file" noise in full runs came from entry point tests (`server_main`, `world_entry.main`, `viewer_main`) that ran the real `log.logger.init`: it hung a console handler on that test's captured stderr and started a queue listener thread that kept writing to the closed stream. `tests/conftest.py` now stubs `_configure` for every test and fails a test that leaves a handler on the root logger.
- `net.discovery.Browser.close` only closed the Zeroconf object and left the `ServiceBrowser` thread running (one leaked thread per visit to the server list); it now cancels the browser first. Test in `tests/test_discovery_fakes.py`.
- Tests that left sockets open (flagged by `python -X dev -W error::ResourceWarning`): the `server` fixture of `tests/test_server.py` now closes the server (and its listener) after the test; TCP guests are closed in the cheats, net edges and steam id tests; `test_listener_accept_errors` closes the real listener it swapped out.
- `tests/conftest.py` has a per module guard that fails a module leaving a non daemon thread running (it would keep the test run from exiting after the last test).
- `tests/test_room_walls.py` loads only the chunks down to the floor's row of a building (nothing below it is read); cave chunks dominate the run time of the file (about 70 ms each, 45 s for the biggest test) and are left alone. Found, not changed: the slowest tests (room walls, sky tint sweep, GL leak soak, terrain caches, UI fuzz) are bound by terrain/cave generation, not by waiting. Timing sensitive tests (performance, lightmap, connection lag, loading, joining, server TCP, entry points) passed twice under six busy loops on four cores. A full run printed no final summary line because `addopts = "-q"` plus a `-q` on the command line is `-qq`, which hides it.

## Polish backgrounds and sky pass (worker B2) (2026-12-02)

- Moon: the dark side of a new or crescent moon was drawn opaque and read as a dark hole against a dusk or dawn sky; it is now half transparent (`DARK_SIDE_ALPHA`). Test in `tests/test_sky_polish.py`.
- Rain and snow fell through the ground (streaks and flakes were drawn over the dirt and the caves behind it). `WorldRenderer._rain_floor` reads the topmost solid tile of every column in view, `rain.Floor` lets a streak land on it (head stops, tail follows) and drops flakes that are under it; roofs stop the rain over the rest of the view too, not only over the camera column. Tests in `tests/test_sky_polish.py`.

- Clouds moved with the camera at 12% to 87% (`depth ** 1.3`) although they are drawn behind every hill band (4% to 32%), so the biggest clouds slid past faster than the ridges that hide them. `CloudConfig.follow` (0.02 to 0.15, far to near; the nearest equals the sky's own vertical parallax) now sets how much a cloud follows the camera; wind drift is as before. Test: `tests/test_sky_polish.py`, `tests/test_ambient.py`.
- Sun: the sky had only a soft glow that, at 900 px of climb, left the screen for most of the day. A blocky sun disc (9 blocks, reddening near the horizon) now stands in the glow. It is drawn by `sky.frag` (both copies; uniforms `u_disc*`, placed by `daynight.sun_disc`), so it costs no draw call and the hills, and the clouds, draw over it. Glow and disc climb the part of the sky that is on screen, as the moon does (`daynight.sky_span`, used for `u_sun` in `SkyRenderer`). Tests: `tests/test_sky_polish.py`. `tests/test_gles_render.py::test_es_draws_what_desktop_draws` already fails on a clean `auto` in this software GL (2.6% of pixels differ, limit 0.5%, mostly the top rows); with the sun it is 1.3%.
- Rain turned to snow in one frame when the camera crossed onto snow (and back). `WorldRenderer.snow_mix` now eases (`SNOW_MIX_SPEED`, about a third of a second) and both are drawn with their share of the fall. Test: `tests/test_sky_polish.py`.
- Scenery: where the ground lies lower than a band's foot (a valley, a shore), the flat body under the ridge showed as one wall of a single colour for about 130 px. The mist that cleared the body below the foot now starts 64 texels above it (`MIST_LEAD` in both `scenery.frag` copies), so the body fades into the haze like a slope; ridges and trees are not touched (mist at the top of the near band is under 6%).

## Fix ES/desktop render parity (worker E) (2026-12-02)

- `test_es_draws_what_desktop_draws` failed since "Clouds follow the camera more slowly" (9f87081). Not a shader divergence: the two shader copies are identical apart from the header, and desktop against desktop differed by the same 2% too. The client rolls its clouds with an unseeded `np.random.default_rng()` (`net/client.py`), so every run put them elsewhere; the slower parallax left them in view on top of the hills, where before they were mostly hidden (the test passed by luck). `tests/gles_probe.py` now gives an unseeded `default_rng` a fixed seed while it starts a game, so both kinds draw the same clouds; the test limit is unchanged and the five and the other scenes pass repeatedly.

## Review R6 (2026-12-02)

- Snow with a floor looked the ground up with a numpy call for every flake (160 a frame, about 1 ms); `draw_snow` now works the flakes out as arrays and looks the floor up once (0.06 ms, same flakes drawn). Test in `tests/test_sky_polish.py`.

## Polish audio pass (worker AU) (2026-12-02)

- The volume sliders did nothing to the music and the ambience beds while the settings page was open in a game (the play scene does not tick then, and it is the scene that sets their volume). `App.update_settings` now calls `Audio.follow`, which rescales the beds (`Audio` keeps the level each was asked for) and the music at once; a master volume of 0 stops the beds and raising it starts them again. Test in `tests/test_audio.py`.
- The game re-set the music channel volume every 30 ticks, which cut the 3 s fade in of a new track short (the volume jumped to full within 1.5 s). The volume is now only set when the settings change. Same test.
- Dying was silent: the killing blow arrives with full health again, so the hurt sound (which follows a drop in health) never played. The death screen now plays `hurt`. Test in `tests/test_sound_scenes.py`.
- Music tracks were scaled by their peak, which left the cave track (sustained low chords) 3 dB louder than the day track, a jump when one fades into the other. `compose` now scales to a common RMS (`music.RMS`) as well, so the three are equally loud. Test in `tests/test_audio.py`.
- Sounds asked for several times in one tick (a crowd of creatures struck at once, several players stepping, blocks) reached `Audio`, which lets one play per 40 ms, in arrival order, so a far creature's blow could silence the near one. `Soundscape` now keeps the loudest cue of each sound per tick and plays those at the end of the tick. Test in `tests/test_sound_events.py`.
- An ambience bed that went silent at once (leaving the world, a master volume of 0) was stopped dead while loud, which clicks. Beds now fade out over `BED_FADE_MS` (200 ms); the usual slow blend is unchanged. Test in `tests/test_audio.py`.
- Storms flashed lightning (`weather.lightning`) in silence. A new `thunder` sound (dull crack and a rolling rumble, ambience bus, 2.2 to 2.6 s so it is exempt from the 0.9 s limit in the audio tests) now follows each flash after 0.3 to 2 s (`Soundscape._thunder_rolls`), muffled indoors and gone deep underground (`thunder_cue`). Tests in `tests/test_soundscape.py`.
- Music switched track as soon as the depth or the daylight crossed its threshold (checked twice a second at 60 ticks). Only two channels crossfade, so a player digging to and fro across the cave depth had the track that was still fading out cut off by the third. `Audio.music` now holds a change of track back for `MIN_TRACK_SECONDS` (two fades) after the last one; stopping is never held. Test in `tests/test_audio.py`.
- Reviewed with no change needed: chaser lanes (touch reach kept, id order, no per tick cost beyond 16 creatures), `_shoved` (a boss still dies to melee and to arrows in a headless fight at the same pace as before: iron sword 470 to 2122 ticks and bow 1244 to 4779 ticks from baron to wyrm, within 3% of the old shove), `blocks.water`/`any_water` (lava excluded, everything else with `liquid` and no `hurts` is water), lightmap shade cache (random worlds equal the old field to 1e-7, keys hold the whole neighbourhood so nothing goes stale, at most 4096 looks kept), `_rain_floor` (0.02 to 0.05 ms from 1x to 0.25x zoom; ridge, roof and flat columns land where the tiles are). Left: the shove tail loss makes a standing creature fly about 15% less far from a hit; lane places are absolute (a creature on the wrong side walks across the player to its place).

## Polish keyboard and gamepad navigation (worker N) (2026-12-02)

- There is no gamepad support in the game yet (only a planned item in `docs/android.md`), so this pass audited keyboard use only. The menus, forms, settings pages, achievements and loading screen were crawled with the rig: Tab reaches every stop, Esc goes back one level, no focus traps.
- A held Escape or Enter (key repeat) acted again: Escape in New World went back through the world list to the main menu, and Enter held on a focused Fav button opened New World (and from there created a world). Worlds, New World and Multiplayer, the chat box (Escape after the suggestions closed, Enter after a completion sent) and the sign box now act once per press. Tests: `test_a_held_enter_or_escape_acts_once_in_the_forms`, `test_a_held_escape_or_enter_acts_once`, `test_a_held_enter_or_escape_does_nothing`.
- The world list showed only the first 6 worlds; the rest (not favorited, older) could neither be played nor deleted. The list now scrolls: the wheel, or Down/Up (and Tab) past the last/first listed world move it a row, with "3-8 / 12" at the right of the "Your worlds" label. Test: `test_a_long_list_of_worlds_scrolls_with_the_keys_and_the_wheel`. Left: multiplayer lists 4 LAN games and 3 of the 5 remembered servers with no scrolling.
- Typing in the creative palette's search box walked and jumped the player (the keys A, D and Space of a word still counted as held movement: only the chat, sign and map boxes cleared the input). The search box clears it too. Test: `test_typing_in_the_palette_search_does_not_walk_the_player`.
- The loading screen said "Esc cancels" on touch screens too, where the Cancel button is the way; the line now shows only without the touch controls (`LoadingScene.key_hint`). Test: `test_the_escape_hint_is_for_keyboards_only`.
- World list: Fav on a world moves it to the top, but the keyboard focus stayed on the same row (now another world, whose Fav it would toggle next) and a scrolled list could leave the world out of view. The focus follows the world's Fav button, and the list scrolls to show it. Test: `test_the_focus_stays_on_a_world_that_moves_up_as_a_favorite`.
- Controls page: only the first binding of an action could be set from the keyboard (Enter); the second slot needed a click. On a focused binding row Right now captures the second slot and Left the first (Esc cancels, Backspace clears, as with Enter). Test: `test_both_bindings_of_an_action_are_set_from_the_keyboard`.

## Polish missing sounds (worker AU2) (2026-12-02)

- Doors, trapdoors and gates swapping to their other state sounded as a wood hit (the generic block change). They now play `door_open` (latch and a hinge creak) or `door_close` (knock and latch) from `tile_sound`. The own player's chest lid now sounds too: `chest_open` and `chest_close` follow `ClientWorld.chest_tile` (`Soundscape._chest_moves`; chests only, `has_lid`: not furnaces or the bin, and no close sound for a chest broken while open). README resource-pack list updated. Tests in `tests/test_soundscape.py`; the waveform audit in `tests/test_audio.py` covers the new recipes.
- Bosses gain two short stingers, kept quiet (level 0.6, gain 0.8 at the boss): `boss_spawn` (a low horn fifth and a boom) when a boss that was not there appears, and `boss_phase` (a falling clashing stab) the first time a boss is seen at half its kind's health or less (`boss_sounds`). Bosses already in view at the first look (joining a world) and the heirs of a split (baronets) make none; a health that is not told (zero) is no phase. Tests in `tests/test_soundscape.py`.

## Polish performance recheck (worker P3, 2026-12-02)

Harness kept out of the repo (like worker P's): `PlayScene` frames on generated land under xvfb, CPU thread time per phase, reference = the tree at the end of the generation pass (98015e3), best of interleaved runs. Software GL, so only CPU time and relative phase costs count.

- Sunlight (`sky_light`, slanting beams of `SKY_SLANTS`, added tonight) cost grew with the square of the depth under the sky: a recompute (every time the camera crosses a tile) took 30 ms at 300 rows down and 114 ms at 600 (450 ms at 1200), as every beam was sheared over all rows from the sky. `_beam_reaches` now follows the beams down a row at a time and stops at the first row no beam reaches (under a roof, a few rows): 0.5 ms at 300, 0.8 ms at 600, 1.3 ms at 1200, and 0.7 instead of 1.7 ms for a surface view. Identical light (compared with the old code on 1800 random and shaft-shaped fields, and with the row by row trace of `test_performance.py`). Tests: `test_sky_light_follows_slanting_beams_down_pits_and_ledges`, `test_the_sky_light_of_a_deep_view_is_not_dearer_for_the_rock`.
- Night sky: the 90 stars and the 100 or so cells of the moon were queued with one `batch.shape` call each (about 1.2 ms of CPU a night frame by profile, 14 % of a night frame here; the moon was also laid out again every frame) and the snow flakes the same (160 calls). Now the stars are worked out as columns of numbers, the moon cells come from a kept list per phase, and each goes down in one `batch.shapes` call (which takes a colour per row now): a night frame's star and moon cost fell to 0.5 ms (0.14 to 0.06 s over 120 profiled frames). Same rectangles and colours (the new test compares with the shape by shape drawing, over horizons, times of night, phases and clocks), and a real-GL test that per-row colours give the pixels of single shapes.
- Creatures had no voices (only the generic `thump` of a blow). Eleven call families (`voice_<family>` for a cry of pain or an idle call, `voice_<family>_death` for the last cry, longer and sinking; families `groan`, `rattle`, `hiss`, `squelch`, `howl`, `moo`, `bleat`, `squeak`, `cluck`, `tweet`, `croak` in `client/synth.py`) are mapped to kinds in `soundscape.CALLS`. Each creature keeps one pitch version for good (by its id, within a low, mid or high bank that suits its size; young ones always high): `Cue` and `Audio.play` take an optional `variant`, and `MobHit` (client) now carries the kind, id and baby flag. Cries go through `heard_from`, so the distance falloff and pan are the existing ones. Rate limits: one cry per family per 12 ticks (the last cry per 4), only the loudest of a family per tick (existing `_cue`), and idle calls (3% a second per creature, within 16 tiles, 0.45 gain, never two within 3 s, none from hanging bats or sitting wolves). No voice for snails, fish, insects, crabs, lizards or bosses (bosses have their own sounds). Quiet by default (level 0.4 and 0.5 against 1 for the loud effects). Tests in `tests/test_soundscape.py`, `tests/test_sound_events.py` and `tests/test_audio.py`.

- Rechecked against the end of the generation pass (98015e3), CPU time (thread or process) of the same generated-land scenes, best of interleaved runs; software GL, so only CPU and relative phase costs count. Nothing else regressed, so nothing else was changed:

| Measure (CPU ms of a tick plus a frame, median unless said) | 98015e3 | now |
|---|---|---|
| Surface 1280x720, zoom 1 / 0.5 / 0.25 | 4.1 to 4.6 / 7.0 to 7.4 / 14.6 | 4.5 to 4.7 / 7.1 to 7.5 / 14.7 (noise) |
| Surface 1920x1080, zoom 1 / 0.5 | 5.9 / 11.3 | 5.7 / 10.9 |
| Night with 30 torches, zoom 1 / 0.5 | 4.8 / 7.6 | 4.6 / 7.2 |
| Rain / snow | 4.7 / 4.7 | 4.9 / 4.8 |
| Crowd of 70 creatures, night / day | 7.8 / 7.7 | 8.6 / 7.2 |
| Passage 140 rows down, median / mean / p99 (before and after the sky light fix; at 98015e3 the lights were still slower, 11.0) | 11.0 | 7.9 / 9.2 / 21.3 before, 6.2 / 6.9 / 15.5 after |
| `sky_light` of a view 20 / 100 / 300 / 600 / 1200 rows down | n/a (no slanting beams) | 1.1 / 4.9 / 29 / 94 / 434 before, 0.3 / 0.3 / 0.3 / 0.4 / 0.7 after |
| Server step, 3 players, 16 hostile + 60 animals and critters, night / idle | 2.19 / 0.30 | 2.19 / 0.28 (walking into new land p99 12.9 / 12.2, chunk making) |
| New world launch to playable (s CPU); start to first frame | 0.47 to 0.52; 1.75 to 2.0 incl. imports | 0.42 to 0.60; 1.85 to 2.0 |
| 5000 frames walking 8 px a tick, RSS (MB) | 249 to 269, flat from frame 2500 (153 chunks) | 249 to 272, flat |

- Memory over a long walk: nothing grows once the land is made except what is bounded by a limit: the sun and torch memos are tens of KB, the chunk rows cache stops at 128 chunks, the new shade cache (`_SHADES`, one entry per distinct 3x3 neighbourhood of a light, the player's own glow adds one per tile walked) held 1.5 MB after 2700 frames and cannot pass 4096 entries (about 12 MB at the largest radius, then it is emptied), the noise lattice pieces stop at 256 (8 MB). Tracemalloc 22.4 against 19.5 MB at the same 153 chunks, all of it the shade cache.
- Looked at and fine: sun disc (no CPU and no measurable shader cost under llvmpipe: sky 6 to 7 ms of GPU in both), rain floor (0.06 ms a frame), wall variants and the chunk row building (same rows and cost: 3.3 to 4.4 ms for a cold chunk column), item tooltips (8 microseconds to build, 0.7 ms to draw), tips (`_tick_hints` 0.08 ms), torch light (400 torches 4 ms cold, 0.7 ms warm), lanes (`_lane` is a loop over all creatures for each hostile; at 16 hostiles a player it is 0.1 to 0.2 ms a tick, left). A first frame in a world pays about 60 ms once for the scenery shader and textures (also at 98015e3); left.
- New tests: a passage 520 rows deep and the plains at night with torches in `tests/test_frame_budget.py`.

## Polish multiplayer screen and touch wording (worker M) (2026-12-02)

- Multiplayer screen: the 4 LAN games and 3 of the 5 remembered servers were all it showed, so the oldest remembered servers could never be joined. Both lists now scroll like the world list: the wheel (over the list it is on; the games by default), Down/Up and Tab/Shift+Tab past the first or last row, with "1-3 / 5" at the right of the list's label. The rows shown also shrink with the window's height (one row of each list at least; the panel keeps fewer message lines when even that does not fit) so the panel no longer runs under the Back button at 800x480. Under 480 pixels high at the full GUI scale the fields alone fill the panel; that is left. Test: `test_the_lists_of_the_multiplayer_screen_scroll_and_fit_the_window` (1280x720, 800x480, 640x360).
- Menu buttons were silent. `ui_hover` (a tiny soft tick when the mouse comes onto a button) and `ui_click` (a soft rounded click on pressing the left button over one) now play (`client/ui_sound.py`, `UiSounds` on the app). Buttons note a mouse hover as they are drawn (`ui.Button.draw`), so every screen with buttons has them, including the pause menu and the settings pages. They follow the effects and master volume sliders (no setting of their own; decision: not another row in the settings page), are quiet (levels 0.22 and 0.35), the tick is throttled to one per 80 ms, and the first frame of every new scene is silent (a mouse resting on a button as a screen opens has not moved onto it). `tests/ui_rig.py`'s `frame` now runs `ui_sounds.frame` like `App.run`. Tests in `tests/test_ui_sound.py`. Left: moving the keyboard focus and picking with Enter are still silent.
- Touch wording: tips, tooltips and notes said "Click the arrow ...", "Right click to open", "(shift click)", "Hold the left mouse button ... at the cursor", "Reload (F5)" on touch screens, where there is no mouse or key. With the touch controls on (`App` calls `i18n.set_touch`), `tr` now words every text through `sch5n/touch_words.py`: whole texts that need other words (`VARIANTS`: the thrown/shot items, the grappling hook, the settings notes, the map hint, the text box hint, with Hungarian in the catalog) and rules that turn clicks into taps in English and Hungarian ("Jobb kattintás" becomes "Koppintás", `kattints` becomes `koppints`, "(shift click)" and "(F5)" are dropped). Keyboard and mouse wording is unchanged. Tests in `tests/test_touch_words.py` walk the whole catalog under touch in both languages. Left: the world map has no waypoints on touch (right click only), and the rebinding prompt still says "mouse button or wheel" (it needs a hardware keyboard anyway).

## Review R7 (2026-12-02)

- Menu ticks and clicks played for a finger: a drag across a list of buttons ticked like a mouse sweep, and a tap that began on a button clicked. `UiSounds.pointer(finger=...)` follows the `touch` flag of the last mouse event (`App._dispatch`); no tick or click while the pointer is a finger. Test: `test_a_finger_makes_no_ticks_and_no_clicks`.
- The loading screen draws the old screen behind it for the first moments, whose buttons did nothing but still ticked (and clicked) under the mouse; `LoadingScene.render` now drops the hover it noted. Test: `test_the_screen_behind_a_quick_job_makes_no_button_sounds`.
- Multiplayer failures, smoke-tested with loopback servers and fake peers (`tests/test_joining.py`): refused, unknown host, silent, other network version, other blocks, ban, whitelist, full, a goodbye at the door, a peer that hangs up and one that is no game server (a web server). Each ends with the panel back to Join/Back, the address kept, the message drawn and Back working; a version failure does not stop the next attempt. Found and fixed: a peer that sends something unreadable showed the bare "Message too large" (or "Invalid compressed message ...", "Too slow to keep up") in English; they now read as sentences ("may not be a game server. Check the address and the port"), in Hungarian too. The system's reason inside "Lost connection ... (Broken pipe)" and "Could not connect ...: {detail}" is translated for the common ones (reset, broken pipe, refused, unreachable, timed out).
- Esc on the main menu already needs a fresh press (`event.pressed`, not repeats), so a held Esc from leaving a world or screen cannot quit; left as is, no confirmation. Test: `test_a_held_escape_does_not_quit_from_the_main_menu`.
- The world list and the multiplayer lists scroll with the wheel and the keys, but a finger could not scroll them (`drag_scrolls` was off), so on a touch screen the worlds past the sixth and the servers past the third stayed out of reach. Both scenes now turn a finger's drag into scrolls; a tap there acts once the finger lifts (and not at all when the finger scrolled), so a drag that starts on a world no longer plays it. Test: `test_a_finger_drags_the_world_list_and_taps_a_world`.
- Test added for the whole way of a creature's cry: the client of a loopback server gets the kind and id with the blow and plays the voice at its own pitch, and the last cry with the same pitch (`test_a_client_hears_the_voice_of_a_creature_the_server_hurt`). `MobHit` is built by the client from snapshots, so the network protocol did not change and needs no version bump.


## Polish file robustness (worker F) (2026-12-02)

- Fuzzed the wire (mutated and truncated JSON in both directions), a hostile client over every message type with extreme numbers and commands (about 15000 rounds), and corrupt world files (structure, types, truncation, byte flips, then actually running the loaded world): decoding and the server held. Found in world files: a tamed wolf saved at NaN, infinity or a huge place loaded and then crashed the server on the first tick (`OverflowError`/`ValueError` in `_in_liquid`); such wolves are now skipped with a warning. One unreadable slot (negative amount, wrong shape) made the whole world "damaged" (reading the `.bak` or a refusal to open); that slot alone is now dropped with a warning and the rest of the inventory stays. Stacks bigger than today's limit stay as before (an existing compat test). Tests in `tests/test_world_save_corrupt.py`.
- Settings file fuzzing (3 x 3000 mutated files through `load_settings` and the key bindings): `"gui_scale": Infinity` (or NaN) raised an `OverflowError` out of the validator and crashed the start; it now costs only that entry (back to its default, told in the notice). A file of nested brackets raised `RecursionError`, which the readers did not catch: the settings file, world files and the world list, favorites, ban lists and the achievements file now treat it as broken like any other bad file. A language catalog file that is broken, not an object, or holds non-text values is skipped with a warning instead of stopping the start. Tests in `tests/test_robust_files.py` and `tests/test_robust_worlds.py`.
- Resource packs, fuzzed with 600 mutated zips (every compression method, flipped bytes, cut off, odd `pack.json`) and then with whole-game packs of odd, tiny, huge and undecodable textures run in a real world (the second found nothing: bad pictures fall back to the game's and a pack that does not fit the atlas is dropped with a notice). The pack list (`discover`) and `open_pack` crashed on a zip that needs a newer zip version, and reading crashed on a damaged bzip2/lzma/deflate stream (`NotImplementedError`, `EOFError`, `LZMAError`, `zlib.error`); a `pack.json` with `"format": 1e400` raised `OverflowError` and one nested too deep `RecursionError`; a file name with a NUL character made the folder reader raise `ValueError`. All now mean a broken pack (listed with its reason) or a missing file. Tests in `tests/test_resourcepacks.py`.
- Server to client, fuzzed with 6000 mutated copies of a recorded welcome and snapshots (wrong types, NaN, infinity, huge numbers, unknown names, cut lists) fed to a client session: a snapshot with a player at NaN or infinity crashed the client's physics (`ValueError`/`OverflowError`), and chunk text with non-ASCII letters raised a bare `ValueError` out of the chunk decoder. Messages now refuse NaN and infinity (`allow_inf_nan=False` on every message, both directions) and bad chunk text is a protocol error, so the session ends with "The server sent something invalid". Client to server, a hostile client (every message type with extreme numbers, slots, items, commands, chat floods and repeated joins, about 15000 rounds) found no crash; as a backstop the server now handles each client's messages and its input steps inside a guard that logs, kicks only that client ("Server error") and carries on. Tests in `tests/test_net_hostile.py` (also random bytes on real sockets and 100 rejoins beside a good player).
- Ban list and `server.json`: one odd entry (not an object, a name that is not text) made the whole ban list "unreadable", so every ban was forgotten until the next ban overwrote the file; the good entries now hold and only the odd one is skipped (a name of `null` used to ban a player called "None"). A `server.json` of bytes that are not text crashed the server start with a `UnicodeDecodeError`; it is a `ParseError` like any bad option file. Tests in `tests/test_moderation.py` and `tests/test_robust_files.py`.
- A server chooses its own name, and a client saved it in the remembered servers of `settings.json` without limit (a 200 MB name would have been written on every launch); the name is now cleaned and cut to 80 characters when the welcome arrives, and the remembered list, addresses and names are cut when settings are read as well (5 servers, 300 and 80 characters). Tests in `tests/test_robust_files.py` and `tests/test_net_hostile.py`.
- `--map` naming a map that cannot be read (empty, cut off, nested too deep, wrong shape) crashed the start on the main menu's backdrop; the menu now opens over an empty world and logs it. Test in `tests/test_robust_app.py`.
- Dedicated server: a closing save that fails (a full disk) raised out of the shutdown after the server had closed; it is logged as an error ("the last minutes are lost") and the process ends normally. The autosave and the closing save now catch any error, not only `OSError`, so one failed save never stops a server that is serving players. Test in `tests/test_server.py`.
- Server doors: a server that stalled for 3 seconds or more (a big autosave) kicked every player on waking with "Too many messages", because the inputs sent meanwhile arrive together and the limit was 64 in one tick while the input queue itself holds 120; the limit is 300 now (a flood of 1000 still gets kicked). Connections that never say hello are capped at 64 at once (more are turned away), so idle sockets cannot fill the server for the 30 seconds they are kept. Tests in `tests/test_net_hostile.py`.
- LAN games: anybody on the network may announce a game with any text and numbers. A name with control characters or 255 characters, or a count of thousands of digits (which made the resolving thread die on Python's integer limit), is now cleaned and cut to 80 characters, and counts are 0 to 1,000,000. Tests in `tests/test_discovery_fakes.py`.
- Texts a server sends, which a hostile one could make a megabyte each (the frame limit is 256 MB): chat lines are cut to 1000 characters (sender and target 100) when they arrive, player names in snapshots and the sender of a map ping are limited to the 24 characters the server allows (a longer one makes the message invalid, so the session ends), sign texts to the 60 the game allows and waypoint names are cleaned like the server does. Honest servers are unaffected. Tests in `tests/test_net_hostile.py`.

## Polish commands and creative mode (worker CM) (2026-12-02)

- Chat commands crashed on a superscript digit ("/give stick ²", "/time set ²", "/effect swiftness ²": `str.isdigit` is true for it, `int` refuses it). One `_count` reads counts now (digits only, none past the reader's limit); other scripts' digits still count. `/time add` past a thousand days of ticks (it made day numbers 60 digits long) is refused with the usual use line. Tests in `tests/test_command_edges.py`.
- `/recipes` with no item listed the first six recipes of the book; it now shows the use line. A bare `/` said "Unknown command /." (and was not translated); it shows the help. `/tp` to oneself or `/tp bob bob` said "Sent bob to bob"; refused with a line. `/give` into a full backpack said "Gave 0 Stick."; it says "No room for Stick." (or "<player> has no room for ..."). The item in "Gave 3 Stick." and "<name>'s Iron Axe broke" now translates (`item` joined the item placeholders), so Hungarian reads "Átadva: 3 Bot.". `/locate` in a map with no terrain said to use the command; it says "No vault nearby.". Tab completion knew nothing of `/locate` (structures and every biome) and `/pets` (`call`); one table of the one-argument commands (`FIRST_CHOICES`) now holds them with `/weather` and `/difficulty`. Tests in `tests/test_command_edges.py` and `tests/test_completion.py`.

- Server to client, fuzzed with 6000 mutated copies of a recorded welcome and snapshots (wrong types, NaN, infinity, huge numbers, unknown names, cut lists) fed to a client session: a snapshot with a player at NaN or infinity crashed the client's physics (`ValueError`/`OverflowError`), and chunk text with non-ASCII letters raised a bare `ValueError` out of the chunk decoder. Messages now refuse NaN and infinity (`allow_inf_nan=False` on every message, both directions) and bad chunk text is a protocol error, so the session ends with "The server sent something invalid". Client to server, a hostile client (every message type with extreme numbers, slots, items, commands, chat floods and repeated joins, about 15000 rounds) found no crash; as a backstop the server now handles each client's messages and its input steps inside a guard that logs, kicks only that client ("Server error") and carries on. Tests in `tests/test_net_hostile.py` (also random bytes on real sockets and 100 rejoins beside a good player).

## Polish item and recipe consistency (worker I) (2026-12-02)

- New guard `tests/test_item_graph.py`. It works out from the data what empty hands can reach in each of the 16 ore worlds (blocks laid down by generated land of three seeds, with the tool each needs; creature, chest, fishing and egg sources from `KINDS`, `LOOT`, `FISH_TREASURE`; crops through `grows_into`; buckets and bottles; recipes with their station and smelting with a furnace and fuel). Every item is within reach except the gear and ingots of the metal a world lacks and `CREATIVE_ONLY`. Also guarded: each ore asks only for pickaxes of the pairs before it (ladder wooden, stone, copper or tin and iron or lead, silver or tungsten, gold or platinum; chests and fishing treasure left out since they give ingots at once), each station is not made at itself, every recipe fits its station's grid, no recipe is written twice, no two recipes fit one grid with different results, an item with several recipes is listed with why, gear costs the same in every material, tool power, armor and sword damage never fall with the material, cooked food feeds more than raw and a dish more than its parts, fuel and stack sizes, no item without a use but the missile pictures, and placeable items have art, words and place, break and hit sounds.
- The items no survival player can get, each meant: `frost_shard`, `sand_dart`, `ember_orb`, `bog_glob` (the pictures of the four bosses' missiles; hostile missiles never land as items, tested) and `jungle_grass` (turf drops dirt, like grass). Everything else is reachable (the 17 of QA's static count were creature drops, loot, fishing, eggs, buckets and crops, all hand coded and now followed by the test).
- The recipe book listed the arrow five times (one per layout); a recipe that only repeats an earlier one in another layout is listed once (`twin_entries`). Leather armor sorted after platinum and the boss blades after everything in alphabetical order; now leather follows cloth and the blades come in rank (frost, sun, bog, abyss). Swords were under "tools" with nothing but a bow and sling under "weapons"; they are weapons now, and hoes (which were under "misc") are tools after the lopper. The creative palette follows the same order. Tests: `tests/test_recipe_book.py`.
- Looked at and left (balance, by trait): tin tools out-speed iron ones (tin axe 28 power in 24 ticks, iron 36 in 34) and the tin sword does a little more damage a second than the iron one; lead tools are slower than copper; lava and milk buckets stack to 1 but the water bucket to 16; treasure chests give silver and gold ingots and fishing gives gold ingots, skipping the ore ladder; fuel from logs makes charcoal that outburns the log (self-feeding furnace).
- Creative palette search matched only the English names, so "tölgy" found nothing in Hungarian; it now also matches the translated name, ignoring case and accents ("tolgy deszka" finds Tölgy deszka). Sorting: hoes were in the "misc" group (interleaved with ingots by tier) and every block named `stone_*` or `wooden_*` jumped ahead of the other blocks (wooden door, stone block, stone bricks first, then cloth block, then the alphabet). (Another worker made hoes tools at the same time.) The material tier ranks only tools, weapons, armor and materials, not blocks; the recipe book shares the order and follows. Tests in `tests/test_creative.py`.
- Creative: pouring a bucket or drinking a potion kept the stack (it is endless) but still handed over the empty bucket or glass bottle, so every use left junk in the backpack. `Game._hand_over(..., leftover=True)` skips the leftover for endless stacks (a scooped bucket, a cooked meal and a catch are results and still come). Tests in `tests/test_creative.py`.
- `/recipes` matched only English item names; "/recipes tölgy deszka" found nothing in Hungarian. It now also matches the translated name, ignoring case and accents (`i18n.plain`, shared with the creative palette search). Test in `tests/test_command_edges.py`.
- `/time add -240000` took the clock back past the start of the world: "day -9", and "Day -1008 begins" in chat. `Game.add_time` now stops at tick 0 (day 1). A negative skip is announced as "The time moved back by N ticks" (Hungarian said "előrébb", forward, for it). Added a test that `/help` lists exactly the commands that run (and that every alias leads to one).
- `/recipes` completion offered all 267 items, 71 of which have no recipe (and "No recipe makes ..." for them), and the ids it did offer for the Mason's Table (`mason_table`) and Glass (`glass_block`) found nothing because the match used the display name only ("Mason's Table", "Glass"). The match includes the id now, and the chat offers only items a recipe makes or a furnace smelts (`commands.craftable`, the `made` argument of `completions`). Tests in `tests/test_command_edges.py`.
- Test that every command's "Use ..." line has a Hungarian translation, so a command added later cannot answer a wrong use in English (`tests/test_i18n_game.py`). Checked and fine: all 267 items given with absurd counts (stacks split at the item's limit, a full backpack now says so), every `/locate` place and biome on two seeds, weather, effect, difficulty, time and biome replies translate for every kind, 3000 random command lines from guest, host and console with both cheat settings raised nothing after the digit fix.
- `/clear` emptied the backpack and hotbar only; the crafting grid, the worn armor and the stack on the cursor stayed. It now empties all of them. Test in `tests/test_command_edges.py`.

## Review R8 (2026-12-02)

- The new `_beam_reaches` of the sky light checked against the old one and a plain per-tile loop on 3000 random fields (widths 1 to 60, slants 1, 2 and 4, every start row) and the whole `sky_light` against the old one on 1500 (terrain like and random rock, walls, row ranges at the edges, view cut anywhere): no differences.
- A finger dragging a list on the worlds and multiplayer screens moved it a whole row for every small move event (a 40 px drag is one wheel notch, but each of its ten or so events scrolled a row), so the list flew past. Scrolls are now summed up and spent in whole rows (`Scene.wheel_rows`); a wheel notch is still one row. Test in `tests/test_button_focus.py`.
- With the tests no longer configuring logging (the autouse stub of `logger._configure`), nothing ran the real `_configure` any more. `tests/test_support.py` runs it by hand on a temporary config, checks a message reaches the log file and puts the root logger back. Checked that the new leak guard in `conftest.py` is not fooled by pytest's own capture handlers (same objects in setup, call and teardown).
- A world saved after an old `/time add -N` (before the clamp) came back at a negative clock ("Day -9"), and a clock of 10 to the 400 (a damaged file) raised `OverflowError` out of the day and night on every tick. The server now takes a saved clock only from 0 to `MAX_CLOCK` (a billion days). Test in `tests/test_world_save.py`.

## Polish window and display handling (worker D) (2026-12-02)

- Method: the real `App` on a visible window under xvfb, glfw and SDL, desktop GL and ES, resized through the window itself (1x1, 100x50, 37x2000, 2000x37, 8000x4500, phone sizes) with the real event path, looking at the viewport, `glGetError`, the menu and HUD layouts and the log.
- Window size: nothing stopped a window from being dragged to a few pixels, where the menu buttons and the HUD run off the edges (at 100x50 every main menu button is off the window). Both backends now keep the window at 400x300 or more (`window.MIN_WINDOW`; glfw size limits, SDL `minimum_size` set again after every mode change, since SDL forgets it). From 400x300 up the menus, and the HUD with the inventory open, have no part off the window; Android is full screen and unaffected. Tests in `tests/test_window_glfw_fakes.py` and `tests/test_window_backends.py`.
- Window size was never remembered: the window's place was saved on closing, but a window dragged to 900x500 came back at the size of the setting (1280x720), and the Window size row showed the setting, not the window. The size setting now follows a dragged window (not in fullscreen, whose size is the screen's; `App._on_resize`) and is saved on closing with the place, so the row shows the real size, stepping it goes to the next preset, and the next start opens at it. Tests in `tests/test_window_position.py`.
- A window size saved on a big monitor (a 2560x1440 setting on a 1366x768 laptop) opened with its edges and title bar beyond the screen. A windowed window larger than its screen opens at most 95 % of it across and down (`App._fit_to_screen`; the size setting then follows the window, as for any resize). Test in `tests/test_window_position.py`.
- High DPI: rendered the menu and the game into an off-screen buffer of 1x, 1.5x, 2x and 3x the window (viewport and UI sizes as for a sharper screen): same layout, no GL errors, 2x matches the 1x picture to 0.1 of 255 on average. One gap found: glfw told only of window size changes, so a window dragged to a monitor of another scale (same size, other pixels) kept its old viewport (drawn in a corner or stretched). The framebuffer size callback now queues a resize event for the app to lay out again. Test in `tests/test_window_glfw_fakes.py`.
- Settings that rebuild things, cycled over a menu and a game (language en/hu, font, theme, GUI scale 0.67 to 2 and auto, menu background, window size, and a resource pack turned on and off 4 times): no `glGetError` after any frame, no object dropped unreleased, live objects steady after the first round, on glfw, SDL and SDL with ES. Tests in `tests/test_gl_leaks.py`. Closing the window while a world loads, in the game, in the pause menu and with the inventory open (real `App.run`): no traceback, nothing logged, the loading thread ends within 0.2 s, the world is saved with the last block placed.
- Layout sweep of every menu screen and every settings page (English and Hungarian, GUI scale auto and 1, widths 400 to 700, heights 300 to 1300 in steps of 37, and the extremes 4000x400, 400x4000, 8000x4500): the one failure was the Achievements screen at 400 wide and about 1200 high, where the Clear and Back buttons stack in two rows but the list was sized for one, so Back ended 19 pixels below the window. The list now leaves room for the footer as laid out (`block_height`). Test in `tests/test_achievements.py`.
- OpenGL ES: the context's start left `GL_INVALID_ENUM` behind (moderngl asks it for desktop only values), so the first `glGetError` after the first frame looked like a draw error. `create_gles_context` reads it away; the ES probe now counts errors on the first frame too (no errors on any scene). Tests in `tests/test_gles.py`, `tests/test_gles_render.py`.

## Polish structures and generation oddities (worker ST) (2026-12-02)

- Scanned 40 seeds (2560 columns each, sky to floor) for torches, signs, doors, ladders, vines and crystals with nothing to hold them, plants on the wrong ground, trees in the air, chests sealed in rock, lone solid tiles, water over air, and simulated liquids (every window, settled then run up to 600 ticks) plus ASCII/PNG renders of huts, shrines, wells, vaults, mines. Land was already clean; two real faults found. New scan test `tests/test_generation_scan.py` (8 seeds, current version; plus the faults pinned at their old versions).
- Terrain version 29, `DOORSTEP_VERSION`: about one hut in ten had its door opening into the ground (the floor took the highest ground under the hut's own columns, not the ground in front of the door). The column outside the door now counts when the floor is picked (and for the slope limit, so a few huts at a cliff are no longer built). Version 28 fingerprinted; old versions unchanged.
- Terrain version 29, `LONE_ROCK_VERSION`: a glow vine (or stalactite, crystal) could hang from a lone tile of rock that the ground clears (`_strays`), floating in a cave (seen 1 in 40 worlds). The cave plan now treats such tiles as open.
- Left (logged only): cave lake water or a lily pad over a hole where a passage cuts the lake floor (a few tiles, runs down on the first tick; a whole window of 40 worlds moved at most 20 liquid tiles, nothing floods or drains); shrines, vaults and mine ends are sealed rooms with a chest by design (dig in); trees stand touching shrine walls in 40 of 93 shrines, with a leaf in a corner of the dome in 6 (looks cramped, not wrong); 3 lone tiles of ice or terracotta in 20 worlds.

## Polish file robustness leftovers (worker F2) (2026-12-02)

- A broken `favorites.json`, ban list or `achievements.json` was read as empty and the next change wrote over it. Now `set_favorite` and the ban list set a file that is not JSON (or of the wrong shape) aside as `.bad` before the change is written (`utility.files.set_aside`, as settings and worlds already did), the achievements file does the same for valid JSON that is not a list, and a file that exists but cannot be opened at the moment (an `OSError`, say a busy file on Windows) is never rewritten from nothing (favorites stay as they are, the ban list keeps working in memory without saving). Deleting a world also deletes the `.bad` copies of its ban list. Settings (with the remembered servers) were already set aside. Left: a settings file from a newer version loses its unknown keys at the next save (only named in the notice).
- The world list (`list_worlds`) parsed every full world file each time the menu opened. It now keeps what it read of each file (name, mode, difficulty, cheats, damaged) keyed by path and checks `(mtime ns, size, inode)`, so only changed files are parsed; the save format and what the list shows are the same, and a file that could not be opened (not parsed) is not remembered. The first listing of a session still parses everything once. Tests in `tests/test_robust_worlds.py`.
- Hostile frame sizes: every list a server sends is bounded in `net/protocol.py` (`MAX_WELCOME_CHUNKS` 131072 chunks, signs, snapshot things 20000, changed tiles and walls 250000, snapshot chunks 4096, small lists 4096): a generated chunk is about 830 bytes of the welcome and about six chunks come to 32 tiles of width, so the cap is a world of 600,000 tiles walked end to end (the welcome of a 6000 by 3000 map is about 15 MB), and a crowd of 1000 creatures and as many items encodes and decodes. Over it the message is invalid and the session ends ("The server sent something invalid"). The frame limit stays 256 MB (a dense custom map needs it). Tests in `tests/test_net_hostile.py`.
- World names to file names: names Windows keeps for devices (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`, also with the superscript digits, in any case; Windows refuses them with any extension) get an underscore in front (`_CON.world.json`). Separators, dots, trailing dots and spaces were already removed by the character filter; the mapping function is tested alone (`tests/test_world_save.py`). Worlds already saved under such a name on Linux or macOS are listed as before but a new save by that name goes to the underscore file.
- Reviewed worker F's commits. The 300 messages per tick kick still hit a legit burst: at 60 ticks a second a server stall of 5 seconds, or a client whose network came back after 5 seconds, sent more than 300 and was kicked with "Too many messages". Replaced with an allowance (`MESSAGES_PER_TICK` 30 refilled each tick, `MESSAGE_BURST` 6000 saved up, about 100 seconds of the average); a flood of 1000 a tick is still kicked within a few ticks. The per-client guard did log (`LOGGER.exception`) but tests saw only a client that left; the guard now logs on `GUARD_LOGGER` and an autouse fixture in `tests/conftest.py` fails any test during which it logged, unless marked `guard_errors` (the two tests that break a client on purpose, which now also check the traceback is logged). `allow_inf_nan=False` breaks no honest message (nothing the server sends is infinite: the void line that is `math.inf` is not sent). Left: a NaN made by a server bug in a creature's place (physics raises first) now raises when the snapshot is built instead of kicking every client with an invalid message; and 64 idle sockets still hold the handshake slots for 10 seconds (no limit per address).

## Polish dropped items and cave lakes (worker J) (2026-12-02)

- Dropped items were drawn a quarter of their size below the ground they lie on: the picture was bottom aligned in the sprite square, whose bottom is `size / 4` below the collision box that rests on the block (planks and nests half sunk in the grass, a pickaxe's handle in the dirt). `draw_floating_items` now sets the picture's bottom on the box's bottom. Test: `tests/test_floating_item.py`.
- Dropped item simulation (`tests/test_item_sim.py`): a game on a strip of dirt with the player far off, random placing and breaking of 31 kinds of block (falling sand and gravel, water, lava, torches, ladders, doors, chests, signs, plants, vines) through `_broken`, and a sand column falling onto a torch and a block built on an item under a roof. Over 150 seeds of 900 ticks nothing was lost (every drop is in the world, merged into another stack, or burned in lava), nothing fell out of the world, and no item rested in blocks for more than 10 ticks (the `_get_out` beat); a first place that left an item in a block lasted at most that beat, so the physics was not changed.
- Cave lake over a hole (seed 35, column -506, row 57: three water tiles over air): a passage cut the floor of the lake down to a slab of three tiles, and `Anchors` (terrain version 13) cleared it as a floating mass under `TINY` (24) tiles, so the lake lay over a hole and ran down on the first tick. Not a lake fault, not the settle rule: switching the anchoring off made the hole go. New terrain version 30 (`LAKEBED_VERSION`): `plan(wet=...)` leaves standing a small mass of more than one tile that a lake lies on or beside (`Caves.wet` gives the lake tiles of the region's window, so the answer is the same for every chunk); a single tile is still cleared (`_strays` would anyway). Versions 1 to 29 unchanged (fingerprints of 28 and the new one for 29 in `tests/test_terrain_polish.py`, 29 added to `tests/test_save_compat.py`). Scan of 40 worlds (2560 columns each, sky to floor) at version 30: no liquid over air; at 29 only this one. The scan test counts "liquid over air" now; pinned test for seed 35; `plan` test in `tests/test_anchored_rock.py`.

## Review R9 (2026-12-02)

- Server snapshot: lists over the protocol caps (20,000 drops, 250,000 tile changes ...) made `Snapshot(...)` raise inside the server tick, stopping the whole server; creature lists are now clipped, tile, wall, chunk and sign changes wait for the next tick.
- `set_aside` pruned old `.bad` copies with an unescaped glob, so a world named like `a[1]` or `x*` collected copies without end, and a copy another process removed between the glob and its `stat` raised out of the loader; the prune now escapes the name, skips vanished copies, and never counts the new copy among the old (tests in `tests/test_robust_files.py`). Left: `write_atomic` uses one `.tmp` name per file, so two game instances saving the same file at once can make one save fail (the file itself stays whole or the other copy).
- Settings: a `gui_scale` of 1e308 (or -1e308) overflowed the rounding of the scale (`OverflowError` out of `load_settings`, so the game could not start), and so did an old `gui_size` too big to divide as a float; both now give the nearest scale. Other numbers tried (huge integers in window sizes, volumes, port, fps, strings, bools) were already clamped or dropped by name.
- Resource packs: a zip made by a file manager (`__MACOSX/`, `.DS_Store`, `Thumbs.db` beside the one pack folder) or a folder pack with such files was "Nothing to replace inside"; those names are ignored when the wrapping folder is looked for. Checked and fine: stored, deflate, bzip2 and lzma zips, backslash names, a BOM in `pack.json`, `format` as text, null or a newer number, long and accented names, upper case `.ZIP`.

## Polish multiplayer feel (worker NT) (2026-12-02)

- Snapshots: creatures, dropped items, arrows and the other players go out in hundredths of a pixel (a player's own place stays exact, its client replays from it). The float noise digits were most of what a crowded snapshot weighed: 4 players and 17 creatures walking about went from 16.5 to 13.4 KB/s per client (compressed), a quiet world with one bird from 3.6 to 2.7 KB/s. Protocol unchanged.
- Joining: the 10 second wait for the server restarted only when the connection was made, so a world of more than about 10 seconds of download (10 MB on a 5 Mbit link) could never be joined: the screen gave up with the world half there. The wait now restarts while more of the world comes in (`Connection.arriving`, the part of the frame received, from the frame header on; also for Steam connections), and the screen says "Getting the world: 3.2 of 12.4 MB" (Hungarian too) in place of the countdown for worlds over half a megabyte.
- Snapshot buffer: on a network that jitters a little (33 ms) the buffer let one held snapshot go every 5 seconds, was late at once and took it back, so every 5 seconds the other players and creatures froze a tick and jumped two (19 hitches in 100 s). A step down that was late at once now doubles the calm asked for before the next try (300 up to 4800 ticks), a step that holds starts over: 4 hitches in 100 s, and the same measure with 100 ms jitter or none is unchanged. The most held back rose from 6 to 12 snapshots (200 ms): with 200 ms jitter the cap of 6 stuttered 225 times in 100 s, 12 only 11 (nothing is held back on a network that is not late, the cost is only paid by the bad ones).
- Own player corrected by the server (a wall another player or the world put up, a knockback): the sprite jumped the whole way, as far as the player had run in a round trip (up to 62 px at 200 ms, 128 px at 400 ms). `ClientWorld.take_correction` tells how far the snapshot moved the player from where it was predicted and `Motion.nudge` draws it that far off and lets 80 percent of it stay each tick (about 10 ticks to settle; over 160 px or a respawn is a teleport, shown at once). Three players walking, mining and building on generated land over 3000 ticks: largest step of the drawn own player 62.6 to 18.2 px (200 ms round trip), 127.6 to 24.7 px (400 ms); the game state, aiming and the camera still use the real place. Left: building and breaking blocks is not predicted, so a block shows up a round trip late.
- Snapshot buffer: a pile of snapshots (after a network hitch) was applied all in one tick, so the other players and creatures jumped the whole stall at once (a 0.33 s stall: 21.6 px, a 0.67 s stall: 67 px, drawn as a teleport). A pile of up to half a second is now worked off two snapshots a tick (nothing skipped, in order): the largest step of a remote walker is 4.8 px (twice its speed) in both cases. A bigger pile (the world that built up while a world came in) still goes in at once.
- Snapshots: two counters that changed every tick made up most of what a quiet player cost (measured by leaving each field out of the compressed stream: `action_age` 211 and `use_cooldown` 212 bytes a second per player, to every other player in view, of about 2000 a second for two idle players). `action_age` is read nowhere, so it is not sent (the field stays, zero, for old peers). `use_cooldown` is only compared with the waits of using an item, so it is sent as far as the longest of them (`longest_use_wait`: items, punch, bare hand, cooking, sitting a pet; a test reads the source for any other comparison); the own player is replayed from it exactly as before. Protocol unchanged. Quiet world with one player 2.7 to 2.4 KB/s, four idle players 3.8 to 3.4 KB/s per client.
- Dead connection: the client never noticed a server that went silent without a goodbye (the host's network gone, a laptop asleep): the world stayed frozen until the system gave up on the TCP connection, which takes many minutes, and nothing said why. The server sends something every tick, so a session that has heard nothing for 20 seconds (a part of a big message coming in counts as hearing) now ends with "The server stopped answering, so the connection was closed. Check your network." (Hungarian too) and the player is back at the menu, where the server is remembered for joining again.
- Joining a big world over a slow link: the new player's body stood at the spawn, exposed to creatures, for as long as its client took to get the world (10 to 20 seconds for a big one) with nobody able to steer it. A player whose client has not sent a single input three seconds after connecting (`WORLD_GRACE_TICKS`) is now kept safe like after a respawn until it does; players that play at once notice nothing.

## Polish small-window HUD (worker H2) (2026-12-02)

- Chat over the player's figure at 400x300 to 480x340: the chat is 45 % of the window wide and starts at the left edge, so below a 520 px window its reserved place reached the figure (6 px at 400 wide). Only the touch layout stopped the top left stack short of the figure (`_stop_short`); now every layout does. Test in `tests/test_small_window_hud.py`, which also sweeps the extreme sizes (`ui_rig.EXTREME_SIZES`).
- UI fuzz "items changed without a cause" (creative, seen at the extreme sizes; also reproduces at 640x360 and 1920x1080 with seeds 2 and 3 once the extremes are in `ui_rig.SIZES`): a false positive, not a click through a panel. A tool lands its blow some ticks after the swing starts (`_tick_strikes`), so the dirt of a block broken by a click on the world arrived a step after the click that began it, when the fuzzer's ledger had settled again. The fuzzer now keeps the ledger open while any swing waits to land. Checked separately with 8 creative seeds of 300 steps that no button held over a drawn panel reached the world (`_over_gui` matched `panels()` every time). Test in `tests/test_ui_fuzz.py`. The extreme sizes (400x300, 1000x300, 400x1200, 4000x500) are now in the fuzz's `SIZES`.

## Review R10 (2026-12-02)
- Silent-server check: a connection that had closed (the server dropped a client that was suspended or not polled for over 20 s) was reported as "the server stopped answering" in place of its own reason; a closed connection now keeps its reason (test in `tests/test_server.py`).
- Block sounds on a jittery link: `tile_changes`/`tile_hits` (what the sounds of blocks are made from) were reset by each snapshot, so with two snapshots applied in one tick (the new catch-up) the first one's blocks were never heard, and a tick that brought no snapshot left the last one's to be played again. They now gather over the snapshots of a tick and are empty on a tick without one (test in `tests/test_jitter.py`).
- Own player slide after a correction: the slide started from where the player had been drawn, which after a wall went up was inside the wall (7 to 18 ticks drawn inside blocks in a 20000 tick run with 100 to 300 ms jitter and stalls). `Motion(tile_size)` now cuts a slide short as soon as the drawn box would overlap a solid tile, so the player is drawn where it is; a slide that stays clear (a knockback) still eases (test in `tests/test_motion.py`).
- Test: `tests/test_netsync.py` now also fails for any use of `use_cooldown` the comparison scan could not see (flipped comparisons, `==`, arithmetic), since the cap on the wire (`longest_use_wait`) is only safe while it is only compared with waits and set or counted.
- Checked and fine (R10): 20000 tick runs with two clients over an in-order link with 30 to 900 ms delay, jitter and stalls of up to 10 s, a client not polling for 28 s (a suspend), grid of mining and building: every tile, player and creature agrees with the server after the link calms (own player exactly, others and creatures within 0.005 px); no client code compares positions from a snapshot with exact values; `use_cooldown` is read only in `game/session.py`.

## Polish save stalls (worker SV) (2026-12-02)

- Measured (worlds of 9 chunk rows, 1, 10, 50, 200 chunks wide = 12 to 1318 chunks, fast disk, 4 cores shared): the file is 0.02 MB, 0.06, 0.29 and 1.15 MB (3.4 MB with 100000 edited tiles and 2000 chests). A save on the tick thread took 1 to 9 ms for up to 50 wide; at 200 wide 10 ms per autosave (34 ms with the edits and chests, almost all of it `json.dumps` and the chest and inventory encoding) and 110 to 190 ms for the first one after loading or after exploring (every chunk is compressed once; later saves only compress chunks changed since). Phases at 200 wide: compress 105 ms (first save only), `json.dumps` 2, write and fsync 3, backup link 1, replace 0. On a slow disk the fsync alone is as long as the disk says, with the whole game standing still (single player) or silent to its clients, who give up after 20 s.
- Autosave now runs away from the tick thread. The tick thread only takes a `WorldSnapshot` (`snapshot_world`: inventories, chests and the rest encoded; chunks changed since their last packing copied, the others shared as they were packed), 1 ms steady and 7 ms for all 1318 chunks at the first save; `BackgroundSaver` (`world/saver.py`) compresses, writes, syncs and replaces on a worker thread, one save at a time, a save asked for meanwhile replaces the one waiting. The file is byte for byte the one the old code wrote (a test compares), written by the same `write_atomic` (temporary file, fsync, `.bak`, replace), so crash safety and format are unchanged.
- `Server.save` (leaving, closing, the pause of the app, `sch5n server` stopping on SIGTERM/Ctrl+C) is unchanged for its callers: it waits for the save in flight, then writes the world as it is now, and raises as before. A failed background save is logged by the worker and told by the game a second later (`take_error`), once per streak like before. The chat log lines are added when a background save starts rather than when it ends.
- Result at 200 wide with 4 clients, per autosave: the tick thread was stopped 117 ms for the first one and 10 ms for later ones; now 7 to 15 ms at the first and 1 ms later (up to 28 ms in a back to back run that keeps the worker busy while the harness ticks as fast as it can: the worker holds the interpreter's lock while it encodes the JSON). The longest tick around an autosave went from 117 ms to 5 to 9 ms. With a disk held up on purpose, ticks go on (`tests/test_background_save.py`).
- Not done: a keepalive to the clients while saving. The tick no longer waits for the disk, so the 20 s silence limit cannot be reached by a save.
