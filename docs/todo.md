# To do

Queued work, in order. Done items are removed; the Android port's own
steps are in `android.md`.

1. **Android: get the APK running on a phone.** It crashed on start.
   Since the `ctypes.util` stand-in (`3563edc`) the emulator test in CI
   (`.github/workflows/android.yml`, job `smoke`) passes: the app keeps
   running and the game logs its first frame. Still to confirm on a real
   phone. No log comes from the phone: if the game crashes, it shows the
   error in a dialog with a button that copies it, to be pasted here.
2. **Localization.** All player-facing text
   translatable (menus, HUD, tips, chat lines from the game, settings,
   achievements, item and block names). English and Hungarian only, for
   now. On the first launch, on desktops and phones, the game asks which
   language to use; the choice is saved and Settings can change it.
3. **Lock the player name to the Steam name.** With Steam signed in
   (desktop only), the in-game name is the Steam name and cannot be
   changed in the game; the name field says why. A changed Steam name is
   picked up on the next start.
4. **Show players by their Steam nickname.** When the viewer and another
   player are both signed in to Steam and the viewer has a Steam nickname
   for that player, the viewer sees that nickname wherever the player's
   name shows (name tag, chat, player list, map, join and death lines).
   Only the viewer sees it. Desktop only.
5. **Test coverage.** `pytest-cov` is a dependency but nothing measures
   coverage. Have the Linux test job in `.github/workflows/tests.yml`
   (already under `xvfb-run`, so the OpenGL tests count) report coverage
   per module and keep the report as an artifact. Then find the important
   code with little or no coverage (network, saving and loading, touch
   input, the SDL window backend, the Android entry point) and add tests
   for it. Once the numbers settle, set a floor so CI fails when coverage
   drops.
6. **More bosses.** Add bosses beyond the Slime Baron. Find out first
   what the game already has (boss data, the boss bar, summoning, arenas,
   music, drops), then add several, each tied to a biome or depth, with
   its own attack patterns, a summoning item or condition, a death
   animation (bosses already get a bigger one), and loot that unlocks
   something. Ask the user for the line-up before building it.

## Paused (resume here)

Work stopped on request; these are open, in this order:

- **Steam name lock (to-do 3), started, untested.** Saved as
  `docs/wip/steam-name-lock.patch` (applies on `auto` with `git apply`):
  `App.steam_name` set at start and always used as the player name,
  `App.update_settings` keeps it, `TextEdit.locked`, `ui.lock_to_steam`
  locks the name fields of the worlds and multiplayer screens with the
  label note "from Steam: change it in Steam", and the settings screen
  refuses to edit the name with that note. Still to do: tests (locked
  `TextEdit` in `test_textedit.py`; with `app.steam_name` set, the fields
  are locked, `update_settings(player_name=...)` keeps the Steam name, the
  settings click shows the note), run the relevant tests, commit, delete
  the patch.
- **Tool art: waiting for the user's go.** Retry sheet (iron and copper
  pickaxe, axe, shovel, lopper) was shown; on approval draw every
  material in that style, the held lopper, and the shovel drawn behind
  the body on the step frames. Earlier redraws (eb6d1e0 and two style
  directions) were rejected: keep shapes unmistakable (T-shaped pick,
  one-sided wedge axe, spade shovel), held size like the sword, clean
  1px lines.
- **Tool traits per material: waiting for the user's yes.** One trait
  per ore for all its tools (copper cheap and quick, tin quickest and
  weakest, lead heavy, iron baseline, silver quick, tungsten durable,
  gold very fast and fragile, platinum strong); optional silver bonus
  against undead needs an undead flag on creatures.
- **Backgrounds:** distant layers are dull (flat red band, mesas as plain
  stripes at one distance): more layers with haze, texture on near
  hills, variety per biome.
- **Texture variants, batches 2 and 3:** building blocks, then plants.

