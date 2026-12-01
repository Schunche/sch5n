# To do

Queued work, in order. Done items are removed; the Android port's own
steps are in `android.md`.

1. **Android: get the APK running on a phone.** It crashes on start; the
   emulator test in CI (`.github/workflows/android.yml`, job `smoke`)
   shows the app's log.
2. **Merge `android` into `auto`, then localization on `auto`.** Switch
   the branch rule in `CLAUDE.md` to `auto`. All player-facing text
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
