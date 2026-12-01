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
3. **Creature terrain sense** (movement only so far, see the log): hoppers
   and fliers still ignore cliffs and water when wandering.
4. **Cave carving can strand land.** Caves may still cut a hill clear of
   the ground in places the anchoring pass (terrain version 13) does not
   reach; no check yet for every case.

## Paused (resume here)

Work stopped on request; these are open, in this order:

- **Tool art: waiting for the user's go.** Retry sheet (iron and copper
  pickaxe, axe, shovel, lopper) was shown; on approval draw every
  material in that style, the held lopper, and the shovel drawn behind
  the body on the step frames. Earlier redraws (eb6d1e0 and two style
  directions) were rejected: keep shapes unmistakable (T-shaped pick,
  one-sided wedge axe, spade shovel), held size like the sword, clean
  1px lines.
- **Texture variants:** batches 2 and 3 done (acacia planks, fence, ladder, flowers, dead bush, mushroom). Not varied on purpose: stations, chests, doors, gates, trapdoors, torches (single pieces of furniture). Left: tall grass and fern already have several.

