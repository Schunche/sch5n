# To do

Queued work, in order. Done items are removed; the Android port's own
steps are in `android.md`.

1. **Android: get the APK running on a phone.** It crashed on start.
   Since the `ctypes.util` stand-in (`3563edc`) the emulator test in CI
   (`.github/workflows/android.yml`, job `smoke`) passes: the app keeps
   running and the game logs its first frame. Still to confirm on a real
   phone. No log comes from the phone: if the game crashes, it shows the
   error in a dialog with a button that copies it, to be pasted here.
2. **Boss polish: what is left.** Done: the four later bosses (Frost
   Warden, Dune Pharaoh, Bog Hag, Abyss Wyrm) have shaded art, idle, walk
   or fly and a cast animation for the windup before a volley, redrawn
   missiles, helpers that never come inside rock, a leash so a boss does
   not vanish when its player respawns far away, and no fading at dawn.
   Still to do: boss music (`client/music.py` has no fight cue), arenas
   (the fights happen wherever the call finds room), and tuning of health,
   damage and spawn counts by play (`tests/test_boss_balance.py` prints
   the worked-out fights).
3. **Needs a protocol change (the clients are only told what moves):**
   - Other players' open chests show no raised lid (only the own client
     knows which container its player has open), and other players' fishing
     lines and bobbers are not drawn (the server only counts the wait).
   - The selected hotbar slot should travel in `InputMessage` and be
     predicted locally: switching away from a latched grappling hook still
     causes a short run of small corrections.
   - Every client gets every tile change and the whole explored world in
     the welcome, so joining a very large explored world is slow; it should
     be limited to what a client can see.
4. **Small leftovers from the polish passes** (none blocks anything):
   - Creatures: walkers have no path finding (a 3 block wall stops a
     zombie, and chasers give up after a while); bees and dragonflies do not
     exist yet; projectile launches have no sound of their own, and the
     place and break sounds are the same for every material.
   - World: cave tunnels can still cut a hill clear of the land; a few
     single surface tiles touch the land only diagonally; ores in the deep
     rocks keep the grey stone square of their texture.
   - Art: armor is not drawn on the player (left on purpose so far); the
     held lopper and the tool art wait below.
   - Interface: in the pause menu's settings at 400x300 the option table
     has no room (only the page buttons and the footer show); ten hotbar
     slots at the smallest GUI size are wider than a 360 px window; at
     zoom 0.5 a runner alternates by half a screen pixel;
     other players step once per snapshot (no interpolation between them).
   - The map editor places and erases single blocks only: no undo, fill,
     brush size or wall painting.
   - Iron hammer and iron hoe have no counterpart for lead worlds (every
     other metal tool has one for each ore of its pair), so a lead world
     keeps the stone ones; pure upgrades, not on any path.

5. **Leftovers from the overnight polish** (open only; delete a line when done):
   - Multiplayer: placing and breaking blocks is not predicted (shows a
     round trip late; needs a confirm/reject message and a protocol bump);
     `tick`, `clock` and `ack` cost about 720 B/s per client in a quiet
     scene; a rejoin within 30 s of a dead connection gets "name 2".
   - Files: `write_atomic` uses one `.tmp` name per file (two instances
     saving one world can make one save fail); a read `OSError` on
     `settings.json` moves it aside as `.bad`; hostile idle sockets are
     capped at 64 but not per address; a newer settings file loses its
     unknown keys at the next save.
   - World: vaults keep the generic wall inside; ravine scenery for a
     camera far above a wide ravine floor; trees touch shrine walls in
     about 40% of shrines; old worlds regenerate unmodified chunks with
     newer texture picks (variant is taken modulo the texture count, which
     grew from 6 to 8 for many blocks).
   - Creatures: bats and spiders still pile up where walled in together;
     a boss hit while casting still slides back a little; no voice for
     creatures killed by something other than a nearby swing; keyboard
     focus in menus is silent; a boss that leaves view and returns plays
     its spawn stinger again.
   - Balance (left as is): tin axes and shovels are faster than iron ones;
     lead tools are slower than copper; charcoal burns longer than the log
     it comes from; treasure chests and fishing bypass the ore ladder;
     night pressure is still low on seeds where the quota is held.
   - Interface: the world map has no keyboard pan or touch waypoint; the
     inventory needs a mouse for inventory moves (no gamepad support at
     all); `GETTING_STARTED.md` still has two small how-to-play hints.
   - Art: plank and stone-brick back walls could use a redesign of their
     seams; sand/red sand and sandstone/red sandstone are recolours of
     each other; the full moon is dull grey under the night tint.
   - Tests: the slowest tests are bound by cave generation
     (`anchors.apply`, `caves._carved_block`, about 70 ms per chunk).

## Paused (resume here)

Work stopped on request; these are open, in this order:

- **Tool art, the rest of the set:** pickaxes are redrawn (Schun approved: head mirror-symmetric about the handle, slim, one pixel handle; made in the diamond coordinates where `x+y=15` is the handle's axis). Still to do in that style, after his go: axes (one-sided wedge), shovels (spade), loppers, the held lopper, and the shovel drawn behind the body on the step frames.
- **Texture variants:** batches 2 and 3 done (acacia planks, fence, ladder, flowers, dead bush, mushroom). Not varied on purpose: stations, chests, doors, gates, trapdoors, torches (single pieces of furniture). Left: tall grass and fern already have several.

- **Background saver:** a SIGTERM or Ctrl+C landing between `submit` marking a save running and starting its thread would leave the closing save waiting for ever (window of a few bytecodes); the dedicated server never tells a failed background save beyond its log line; chat lines are appended when a background save is asked for, not when it succeeds.
- **Old terrain versions 1 and 2:** still differ from the commits that were current (a few single tiles per hundred chunks: floating plants and mushrooms cleared on purpose by `9a1a2ff`, plants beside huts and wells); an exact copy needs the old `_decorate`, `_plants`, `_cacti`, `_extras` and `_mushrooms` kept for `version < 3`, which `tests/test_terrain_decor.py` (versions 1 and 2) would then have to leave out.
