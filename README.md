# sch5n

Experimental software

**New to Python? Read [GETTING_STARTED.md](GETTING_STARTED.md)**: download,
double click `play.bat` (Windows) or run `./play.sh` (macOS, Linux), and play.

## Run

The launchers `play.bat` and `play.sh` install [uv](https://docs.astral.sh/uv/)
if needed and start the game; arguments are passed on (`./play.sh view --edit --map mymap`).
`uninstall.bat` and `uninstall.sh` remove the user's settings, logs and,
when confirmed, worlds, uv and the game folder; `--yes` confirms all but
removing uv.

The first time `play.sh` runs on Linux in a terminal it asks whether to add an
apps menu entry and a Desktop shortcut, and remembers the answer; without a
terminal, or with arguments (dev use), it asks nothing and adds nothing.
`play.bat` asks once, a single question, for the Start menu and Desktop
shortcuts. On Linux the taskbar icon comes from a desktop entry: run
`./install-desktop.sh` yourself to add it, and again after moving the game
folder; `./install-desktop.sh --desktop` also adds a Desktop shortcut. On
Windows, `install-desktop.bat` adds the Start menu and Desktop shortcuts. The
shortcuts start the normal game, never the dev tools.

### Python 3.15

For development, install [uv](https://docs.astral.sh/uv/), then:

    uv sync --python 3.15
    uv run sch5n

`uv build` builds the wheel and source distribution. Both hold only the
code (`src/sch5n`): `assets/` and `data/` stay in the game folder, so run the
game from it, or point `SCH5N_ASSETS` and `SCH5N_DATA` at them.

[android/README.md](android/README.md) builds an Android APK.

## Usage

    sch5n                       # play (same as `sch5n client`)
    sch5n client --map procedural --seed 1
    sch5n client --game-mode admin   # creative or admin replaces a world's own mode
    sch5n client --connect 192.168.1.20  # join a server right away
    sch5n client +connect_lobby ID   # join a Steam friend's lobby (Steam passes this for invites)
    sch5n server                # dedicated server, no window (see below)
    sch5n server --ticks 600    # stop after 600 ticks (automated runs)
    sch5n view --map procedural # look at a map (default: map1)
    sch5n view --edit --map mymap  # edit a map; a new name starts an empty one
    sch5n generate mymap --seed 42 --width 300 --height 160
    sch5n client --window sdl   # SDL window instead of glfw (or SCH5N_WINDOW=sdl)
    sch5n client --window sdl --gl es  # OpenGL ES, as on Android (or SCH5N_GL=es)
    sch5n client --touch        # touch controls, the mouse as one finger (on Android always)
    sch5n client --frames 600 --hidden   # no window, quit after 600 frames (automated runs)

Prefix with `uv run` when the virtual environment is not activated.

On Windows, when no window with OpenGL 3.3 can be opened (a virtual machine
without a graphics driver, say), the client fetches ANGLE once (three DLLs from
a pinned `kivy-deps.angle` release on PyPI, checked by SHA-256, kept in the
per-user data folder) and starts again with `--window sdl --gl es`, so
Direct3D's software renderer (WARP) does the drawing. The restarted game has
`SCH5N_ANGLE` set to the folder; the code is `client/software_gl.py`.

### Multiplayer

One server runs the game; any number of clients play in it. The server owns
the world, the players, their inventories, mining and dropped items. Every
tick each client sends its input and the server sends back what moved.
Leaves, clouds and wind streaks are drawn by each client, blown by the
server's wind.

Clients predict their own player, so lag doesn't make walking, jumping or
swinging feel slow. Each input moves the player right away with the same
code the server runs, and is numbered. The server applies each player's
inputs one per tick, in order, and every snapshot says which input it has
reached. The client then puts its player where the server has it and
replays the inputs still on their way. Normally that lands exactly where
the player already was; when it doesn't, like when another player built a
wall in the way, the server's version wins. Breaking blocks, items and
other players still arrive with the lag. F3 shows how many inputs are on
their way and how often a prediction was corrected. `SCH5N_LAG=150` (or
`150,50`, with up to 50 more at random) delays everything a process sends by
that many milliseconds, to try this out.

- **Singleplayer** lists your saved worlds and creates new ones (generated,
  or from the start map: the `--map` map, or `map1`), then runs a server
  inside the game, connected in memory.
- **Open to LAN** (Esc in a singleplayer game) makes that server accept
  players from the network and announce itself there (mDNS / zeroconf). The
  address to join is shown in the game and on the F3 screen. A singleplayer
  game pauses while the settings are open; once open to the network it
  keeps running.
- **Multiplayer** in the main menu lists the games found on your network
  (world, players / most players, version; games of another version or
  full ones are shown but cannot be joined) and joins one, or the address
  you type (`host` or `host:port`; Ctrl+V pastes). The servers you joined
  last are listed under "Recent servers" for one-click rejoining.
  Connecting shows a cancellable "Connecting to ..." screen that gives up
  after 10 seconds, and failures say why: refused, no answer, other
  version, server full, banned, kicked.
- **`sch5n server`** runs a dedicated server without a window, OpenGL or
  pygame, for example on a headless machine:

      sch5n server --port 47315 --map map1 --name "My server"
      sch5n server --no-lan   # do not announce it on the local network
      sch5n server --host 127.0.0.1 --game-mode creative --seed 7

  It prints the address to join when it is ready. Ctrl+C (or SIGTERM, as a
  service manager sends) stops and saves it. The world is saved under the
  server's name and continued on the next start; `--map` only seeds a new one, and
  `--worlds-dir` saves elsewhere. `--host` limits which address it listens on
  (every interface by default), `--game-mode` is the mode of a new world (a
  saved one keeps its own unless this names another) and `--seed` repeats a
  run's random events. Port 47315 is the default (`--port 0` picks a free
  one); players on other networks need it forwarded on the server's router.
  `sch5n server --help` lists every option.

  Options go in `server.json` in the worlds directory (or `--config
  FILE`): `{"max_players": 8, "motd": "Welcome!", "whitelist": ["alice",
  "bob"]}`, all optional. `--max-players`, `--motd` and `--whitelist NAME
  ...` override it. The message of the day shows in chat to each player
  who joins (`\n` starts a new line); with a whitelist only those names
  join. `"difficulty"` and `"cheats"` (or `--difficulty` and
  `--cheats`/`--no-cheats`) set those for the world and are saved with it.
  The file is plain JSON (no comments), and a key that is not an option
  stops the server with a message naming the valid ones.
  Type `kick`, `ban`, `unban`, `banlist`, `mute`, `unmute`, `say`,
  `players` or `difficulty [name]` in the server's terminal (`help` lists
  them). The host of a game runs
  `/kick <player> [reason]`, `/ban <player> [reason]`, `/unban <name>` and
  `/banlist` in chat. Bans are by name, ignoring case, and are kept in
  `<name>.world.bans.json` next to the world file.

#### Saving

Worlds are saved with their blocks and every player's inventory, explored
map, death point and waypoints (players get theirs back by name), in your
user data directory:
`~/Library/Application Support/sch5n/worlds` on macOS,
`~/.local/share/sch5n/worlds` on Linux,
`C:\Users\<you>\AppData\Local\Schunche\sch5n\worlds` on Windows. The
host's in-game settings have **Save & Quit** (the main menu then says
"Saved <world>") and **Quit Without Saving** (it asks "Sure?" first);
closing the window saves too, and a hosted or dedicated world is also saved every 3 minutes. A save writes beside the file and then replaces it (the previous one stays as `.bak`), so a crash or a full disk leaves the old world whole; when a save fails, **Save & Quit** stays in the game and says why, and the log has the system's reason on one line. Guests get **Save World Copy**, which saves
the world as they see it (their copy is complete and up to date) as a new
world of their own, with their inventory.

Players who leave and come back with the same name get their inventory
back while the server runs. Clients must run the same game version and
data; others are turned away with a reason. Messages are length prefixed
JSON over TCP, validated on arrival; a client that sends something invalid
or too large is disconnected, the server goes on.

### Controls

Default game controls:

| Input | Action |
| --- | --- |
| A / D or the arrow keys | Move |
| Left Shift (held) | Sprint (rebindable like the rest; Ctrl, the smart cursor, is not) |
| Space | Jump |
| Left mouse | Use the held item: hold it to mine, swing or eat. Blocks are within reach up to `player.reach` (5) tiles away and need a clear line of sight: nothing behind another block can be broken or built on. With a fishing rod held on water it casts |
| Right mouse | Place the held block; on a chest, open it; on a bed, set your spawn point. Food in hand: hold the left mouse button to eat |
| T / Enter | Chat (Enter sends, Esc cancels, Up/Down recall your messages, PageUp/PageDown scroll). `/help` lists the commands (see Chat); `/sort` tidies your backpack |
| Wheel, 1-0 | Select hotbar slot |
| = / - (or Ctrl + wheel) | Zoom the world in or out: 0.5x, 1x, 2x or 3x (the picture glides between them; with shake and flashes off it jumps) |
| Middle mouse | With the inventory open, sort the backpack or the open chest under the mouse |
| Q | Throw one item of the held stack (Ctrl + Q throws the whole stack); it flies out in front of you and cannot be picked up at once. With the inventory open, it throws from the inventory, chest or furnace slot under the mouse instead |
| N | Show or hide the minimap (the surface around you; the underground stays hidden, creatures in red, other players in green) |
| M | Open the world map: everything you have explored, with players (named), spawn, bed and your last death. The game keeps running behind it, but the world gets no input. Drag to move it, the wheel (or the zoom keys, = and -) zooms in whole steps (a crisp picture), C centers it on you. Left click (or G) pings: every player sees the marker, with your name, for 10 seconds, and hears a sound (the marker also shows at the screen edge when the map is closed). Right click names a waypoint of your own (Enter saves, Esc cancels); right click on one removes it. Esc or M closes it |
| Ctrl (held) | Smart cursor: aims near the mouse at what the held item works on, within reach and in sight, and outlines it (white); right click uses the nearest thing that opens, outlined yellow. Holding the left button with a pickaxe or shovel keeps digging along one of eight directions, snapped from the player towards the mouse |
| Tab | Inventory: left click picks up / swaps / merges, right click splits / places one, shift + click moves a stack (into a chest, onto the body, or between hotbar and the rest); hold shift and drag the left button over slots to do it to every slot passed (also takes armor off, and in creative fills the inventory from the palette). Armor and the accessory go in the slots beside the crafting grid. Click the arrow beside the crafting grid to open the recipe book (the furnace's arrow opens its smelting recipes) |
| Esc | Close inventory, open settings |
| F3 | Debug info |
| F5 | Reload the resource packs (see Resource packs) |
| F11 | Switch between the window and fullscreen (the kind chosen last in Settings; borderless at first) |

Menus work from the keyboard too: Up and Down (or Tab and Shift+Tab) move a
highlighted focus over the buttons, Left and Right (and Up and Down) go to the
nearest one in that direction, Enter or Space picks it and Esc goes back. Moving or clicking
the mouse hands the focus back. In forms (worlds, new world, multiplayer) the
text fields are stops of the focus as well.

Touch controls (Android, or `--touch`): the stick at the bottom left walks
(pushed up it jumps, pulled past its rim it sprints), the buttons at the
bottom right jump, open the inventory, drop, open the map, the chat and
the menu.
Holding a finger on the world uses the held item there; a quick tap places
the held block or opens what it touches. Tapping a hotbar slot selects it,
and two fingers pinch to zoom. Sizes, opacity and the buttons are set in
`data/ui.json` (`touch`). Menus take taps as clicks, and a finger dragged up
or down scrolls the settings and achievements.

The map viewer pans with WASD or the arrow keys, zooms with the wheel and puts the camera back with R. With `--edit`,
left/right mouse place/erase, Ctrl+S saves (a message says whether it
worked) and Ctrl+Z undoes the last stroke, a press of the mouse to its
release (50 are kept). Click a block in the palette on the right to pick it (the wheel
scrolls the palette while the mouse is over it), or step through the blocks
with Q/E. Viewing and editing share one set of controls. F1 opens the
settings. Esc quits; with unsaved changes it, like closing the window, first
asks to **Save & Quit**, **Quit Without Saving** or **Keep Editing**.

#### The default map (developers only)

`data/maps/map1.json` seeds new worlds and servers and is the main menu
background, so it is protected. `--edit` refuses it. Only while developing
(a git checkout, or `SCH5N_DEV=1`; see below) can it be changed:

    ./play.sh view --edit-default

Everywhere else `--edit-default` and `--overwrite-default` don't exist and
the map is never written.

Each save that changes it first copies the previous version to
`data/maps/backups/` (ignored by git). To restore one, copy it back over
`data/maps/map1.json`. `sch5n generate map1` likewise needs
`--overwrite-default`.

### Chat

Every line, command and reply is also appended with a timestamp to `<name>.world.chat.log` next to the world file `<name>.world.json` (on the server in multiplayer), and the last 100 lines come back when the world is opened again.

New worlds are set up on the New World screen: terrain, mode, difficulty (Peaceful, Easy, Normal, Hard; the host can change it later from the pause menu or with `/difficulty`) and cheats. Cheats are off unless you turn them on, and are saved with the world. Without them the cheat commands are refused, hidden from `/help` and from completion. Cheats do not affect achievements.

`T`, Enter or `/` opens the chat (`/` prefills it). Lines starting with `/` are commands (`/help`
lists them); typing `/` pops up a live list of commands (with usage), then players and
items; Up/Down/Shift+Tab move the highlight, Tab or Enter takes it, Esc hides
it, and grey ghost text previews the completion. Without cheats everyone has `/help`, `/players`, `/seed`, `/pos`, `/biome`, `/pets`, `/sign <text>`, `/recipes <item>`, `/me <action>`, `/msg <player> <text>`, `/sort`, `/time query`, `/weather` and `/difficulty` (the last one only changes anything for the host). With cheats on, the host also has `/time set <moment|ticks>`, `/time add <ticks>`, `/time speed <n>`, `/give [player] <item> [amount]`, `/effect [player] <name|clear> [seconds]`, `/clear [player]`, `/home [player]`, `/tp <player> [to-player]`, `/locate <vault|hut|mine|well|shrine|biome-name>` and `/pets call`, and `/weather <clear|cloudy|rain|storm|fog|snow|auto>` sets the sky (`/weather` alone tells it). Weather also changes by itself: showers, storms, fog and cloud, with snow in cold places. Every text input supports arrows,
Home/End, Shift selection, Ctrl+arrows and Ctrl+Backspace/Delete for words,
and Ctrl+A/C/X/V; chat history is on Up/Down. With the inventory open, Alt+click
an item to put a link to it in the chat (a plain click does it once the chat
is open); everyone sees it as `[Item Name]` with a tooltip on hover.

Each player name keeps one colour in the chat, over the player's head, on the map and in the player list. Lines the game writes (joins, leaves, deaths, achievements, whispers) have a coloured bar at their left edge, and with the chat open hovering a line shows the time it was said. Holding P shows the player list: each player's ping, biome and whether they are in a cave or on the surface, with the host marked. Name tags over other players stay one size at every zoom, fade with distance, hide behind solid blocks and show "typing" while the player has the chat open; the client tells the server about that with a small, rate limited flag.

### Settings

The settings screen (main menu, Esc in game, F1 in the map tools) has a page
per topic:

- **Video**: display mode, window size, VSync, frame rate limit, smooth
  motion. Smooth motion (on by default) draws bodies and the camera between
  their last two game ticks, so a screen that does not refresh 60 times a
  second (144 Hz, say) shows even steps; the game itself still runs at 60
  ticks a second, and the picture lags the game by up to one tick. The display
  mode is windowed, borderless fullscreen (an undecorated window over the
  monitor at its desktop mode, quick to switch away from) or exclusive
  fullscreen (the game owns the monitor and sets the resolution and refresh
  rate picked under Resolution; the desktop mode unless chosen otherwise).
  Going back to windowed restores the window's size and position. Settings
  files from before this have `fullscreen`, which becomes exclusive.
- **Audio**: master, music, effects and ambience volume, on sliders you
  click or drag. Every sound is generated in code (no audio files ship);
  effects follow the effects slider, the weather, birds, crickets and cave
  sounds follow the ambience slider, and everything sits under the master.
  Sounds from other players and creatures fade with distance and come from
  their side (stereo).
- **Interface**: language (English or Magyar; the game asks on the first
  start), theme, menu background, GUI scale, font, cursor, block preview,
  shake and flashes (Off, Low, Normal or High: how hard the picture shakes
  and flashes when you are hurt or a boss lands or lets go of an attack near
  you; Off also makes the zoom steps jump instead of glide),
  pausing when unfocused and the short tips for new players. The menu background is either the
  game world (a live world behind the main menu, the paused game behind the
  in-game settings) or the theme's background. Fonts are listed under
  `fonts` in `data/ui.json`: VT323 (default), Jersey 10 and Pixelify Sans,
  pixel fonts shipped with the game; Arial, from the computer (Liberation
  Sans or Arimo stand in where Arial is not installed, as their letters
  have Arial's sizes); and Classic, pygame's built in font. Add one by
  putting it, with its license, in
  `assets/fonts` and listing it there.
  The cursor is the game's or the system's normal pointer.
  Block preview turns the outline of the tile under the mouse (and of what
  the smart cursor aims at) on or off; it is never drawn while the
  inventory, chat or another panel is open.
  Pause when unfocused (on by default) opens the pause menu when the window
  loses the focus, as on switching to another window or minimizing it; in a
  single player game that stops the world until you click Resume. Turn it
  off to keep the game running in the background. In multiplayer only the
  menu opens; the game goes on.
- **Resource Packs**: pictures and sounds to use in place of the game's,
  see [Resource packs](#resource-packs). Click a pack to turn it on or off,
  **Up / Down** (left or right click) to change its priority, **Open
  Folder** to show where packs go.
- **Multiplayer**: **Your name** (other players see it); the **Port**
  (47315 by default) that **Open to LAN** listens on and that addresses
  without a port join; **Show on network**, whether your hosted game is
  announced there; **Max players**, the most players, you included, it
  admits; and **Steam**, which turns the optional Steam integration (your
  Steam name, friends joining through a lobby) on or off. `SCH5N_NO_STEAM=1`
  keeps it off. Click the name or port, type, then press Enter. Changes
  count from the next game you host or join. `sch5n server` takes its port
  from `--port` instead.
- **Controls**: the bindings of what you are in. The game and the map
  viewer (also when editing) each have their own, and each can only be
  changed from inside it. Click a slot,
  then press a key, mouse button or wheel direction, with modifiers if you
  like (Ctrl+S). Esc cancels, Backspace, Delete or right click clears. Esc,
  F5 and F11 cannot be rebound.

Click a value for the next option, right click for the previous one.
**Reset Page** restores the defaults of the page you are on; where that would lose controls, a name and port or the packs in use, it asks "Sure?" first.

Every program uses the same settings. They are saved immediately to
`settings.json` in your user config directory (e.g.
`~/Library/Application Support/sch5n/settings.json` on macOS,
`~/.config/sch5n/settings.json` on Linux), which overrides
`data/settings.json`.

The game cursor is the operating system cursor showing
`assets/textures/icon/cursor.png`, so it never lags. Setting `cursor_color` in
`settings.json` (e.g. `[255, 120, 120]`) hides it and has the game draw the
image tinted with that color instead. The System cursor is always the
operating system's normal pointer.

### Resource packs

A resource pack is a folder or a `.zip` file that replaces some of the
game's pictures and sounds. Put packs in the `resourcepacks` folder of the
game's user data (the settings page has **Open Folder**; `dev/user/data/
resourcepacks` while developing), then turn them on under **Settings,
Resource Packs**. Changes apply at once, no restart needed.

Packs can be stacked. The one on top of the list wins; whatever it does not
have comes from the next one down, and finally from the game itself. A pack
that cannot be loaded is turned off, and the settings page says why. A file of a
pack that cannot be used (a damaged picture, a sound the game cannot play, an
animation with the wrong number of frames) is named there too, and the game's
own is used in its place; the log has the same notes.

Edited a pack while the game runs? Press **F5** (anywhere, or **Reload** on
the settings page) to load the packs again.

A pack mirrors the game's `assets` folder:

    my_pack/
        pack.png             optional: shown in the list
        pack.json            optional: {"name": "...", "description": "...", "format": 1}
        textures/tile/stone.png
        textures/item/...
        textures/mob/...
        sounds/break.ogg
        music/day.ogg

- **Textures** use the same paths and names as `assets/textures`, without
  anything else needed. They can be any size (16x16 is typical): tiles are
  enlarged by whole factors and cropped to fit, never blurred.
- **Animations** (numbered frames like `textures/mob/chicken/walk/0.png`) are taken
  whole from one pack, the first one with exactly as many frames as the
  game's. Packs with another count of frames are ignored for that animation.
- **Fonts**: a file in `fonts/` named like one of the game's fonts
  (`VT323.ttf`, `Jersey10.ttf`, `PixelifySans.ttf`) replaces it.
- **Rigs** (`textures/mob/player/rig.json`) can be replaced too, which a
  differently shaped player needs.
- **Sounds** replace the effects `break`, `place` and `hit` (stone, and
  everything that says nothing), the same by what a block is made of
  (`break_grass`, `break_dirt`, `break_sand`, `break_snow`, `break_mud`,
  `break_wood`, `break_metal` and `break_glass`, likewise `place_...` and
  `hit_...`; a pack's plain `break` serves every one it has no file for),
  `thud`, `thump`, `jab`, `ui_hover`, `ui_click`, `door_open`, `door_close`, `chest_open`, `chest_close`, `hurt`, `splash`, `splash_out`, `bubble`, `growl`,
  `chat`, `whisper`, `pickup`, `ping`, `craft`, `clang`, `clack`, `brew`, `simmer`,
  `chisel`, `eat`, `drink`, `shoot`, `throw`, `arrow_hit`, `splat`, `deny`, `tool_break`, `boss_windup`, `boss_volley`, `boss_roar`, `boss_spawn`, `boss_phase`, `crumple`, `sand_land`, `crush`, `waypoint`, `map_open`,
  `map_close`, `ready`, `achievement`, `hook_fire`, `hook_latch`,
  `hook_release`, `claw`, the footsteps `step_grass`, `step_dirt`,
  `step_stone`, `step_sand`, `step_snow`, `step_mud`, `step_wood`,
  `step_metal`, `step_glass` and `step_water`, the creature calls `voice_<family>` and `voice_<family>_death` (families `groan`, `rattle`, `hiss`, `squelch`, `howl`, `moo`, `bleat`, `squeak`, `cluck`, `tweet`, `croak`), and the ambience sounds `drip`, `cricket`,
  `bird` and `thunder`. The ambience beds that loop under them are `wind`,
  `rain_open`, `rain_roof` and `rumble` (a bed should loop without a seam).
  **Music** replaces the tracks `day`, `night` and `cave`, which loop.
  Use `.ogg`, `.wav`, `.flac` or `.mp3`. Add variants as `hit2.ogg`,
  `hit3.ogg` and so on: one of them is played at random. Anything a pack leaves out is
  still made by the game.
- A zip may hold everything in one folder (as downloads of code hosting
  sites do); it is found all the same. Files larger than 64 MB are ignored.

Look at `assets/textures` for the names of every texture.

### Themes

Themes live in `data/ui.json`: Dusk (default), Forest, Ocean,
Ember and Classic (the original look). A theme sets the GUI colors and the
menu background: an animated, pixelated shader in three colors
(`assets/shaders/*/background.frag`), an image, or a solid color. Add your
own by copying an entry.

## Dependencies

- [Python 3.15](https://www.python.org/)
    - [glfw](https://pypi.org/project/glfw/): window and input
    - [moderngl](https://moderngl.readthedocs.io/): rendering
    - [pygame-ce](https://www.pyga.me): image loading and text rendering
    - [numpy](https://numpy.org/), [pydantic](https://docs.pydantic.dev/)
    - [zeroconf](https://pypi.org/project/zeroconf/): finding games on the
      local network (with [psutil](https://pypi.org/project/psutil/), or
      [ifaddr](https://pypi.org/project/ifaddr/) on Android, listing the
      network interfaces)
    - [platformdirs](https://pypi.org/project/platformdirs/): the user's
      folders; [jmespath](https://jmespath.org/): queries on JSON data
    - Optional: `steamworks-bindings` (`uv sync --extra steam`), for Steam
- Fonts, each under the SIL Open Font License 1.1, whose license file in
  `assets/fonts` must ship with it:
  [VT323](https://fonts.google.com/specimen/VT323) by Peter Hull,
  [Jersey 10](https://fonts.google.com/specimen/Jersey+10) by Sarah Cadigan-Fried
  and [Pixelify Sans](https://fonts.google.com/specimen/Pixelify+Sans) by
  Stefie Justprince. Pixel fonts are drawn at their native size, where one
  font pixel is one screen pixel, and enlarged by whole factors with hard
  edges, so they stay crisp. Arial is not shipped (its license forbids it);
  the game uses the one installed on the computer.
- Third party files keep their own licenses, which `LICENCE` does not
  change: the fonts above (see `NOTICE` and the `-OFL.txt` files) and the
  packages `uv` installs (MIT, BSD-3-Clause and LGPL-2.1, listed in `NOTICE`).

## Layout

    assets/              what draws the game
        textures/        images
        shaders/         GLSL shaders, the same files in two versions:
            desktop/     OpenGL 3.3 core (`#version 330 core`)
            es/          OpenGL ES 3.0 for Android (`#version 300 es`), same body plus precision lines
        fonts/           pixel fonts and their licenses
    data/                what defines the game: rules, blocks, items, animations, UI style, default settings (JSON)
        lang/            translations, one folder per language (`hu`); English is the text in the code and data
        maps/            bundled maps, and the ones made with the editor
    dev/                 ignored by git: everything the game writes while developing
        user/            settings, logging config, logs and worlds
        tmp/             temporary files of the tests
    src/sch5n/           source code only
        game/            game rules: player, inventory, mining, items, particles (no GL, no window)
        world/           chunked tilemap, map files, world generator
        net/             protocol, TCP and in-memory connections, LAN discovery, client session
        server/          the authoritative game server and `sch5n server` (no GL, no window)
        client/          glfw window, scenes, HUD
            render/      texture atlas, instanced sprite batch, text
        error/, math/, log/, utility/, vendor/, ...
    tests/

The sky behind the world is a shader too (`assets/shaders/*/sky.frag`): a
smooth gradient from a bright horizon to a deep blue zenith with a soft
sun glow and a blocky sun disc, moving with slight parallax, that turns dark navy deep
underground. Its colors, sun and sizes are under `sky` in `game.json`.

In front of it stand five bands of distant hills, mountains and trees
(`assets/shaders/*/scenery.frag`, textures in `assets/textures/background`,
named `<biome>_<distant|far|mid|hill|near>.png`). They repeat sideways, move at different
speeds, follow the biome the camera is in, take on the colors of the sky
and the time of day, and fade out underground. Their speeds, haze and sizes
are under `scenery` in `game.json`.

The game logic runs at a fixed tick rate and never touches the window or
OpenGL, so it can be tested directly. Rendering packs every texture into one
atlas and draws all sprites with instancing; tiles are cached per chunk, so a
frame is a handful of draw calls.

### Where the game writes

Players' settings, worlds, logging configuration (`logging.json`, written
with the defaults on first start) and logs go to their user directories,
so they survive updates. While developing, nothing is written outside the
game folder: all of it goes to `dev/user/` instead, and the tests keep
their temporary files in `dev/tmp/`. A git checkout counts as developing;
`SCH5N_DEV=1` or `SCH5N_DEV=0` decides explicitly.

Each start logs to `latest.log.jsonl` in the logs directory. The previous
one is renamed after when it was written (`2026-11-27_16-26-17.log.jsonl`)
and only the ten newest of those are kept. If another program of the game
is still writing `latest.log.jsonl`, the new one adds to it instead.

## Tests

    uv run pytest                 # logic tests; rendering tests are skipped without a display
    xvfb-run -a uv run pytest     # everything, headless
    xvfb-run -a uv run --with pytest-xdist pytest -n auto   # the same on every core

The full suite takes several minutes on one core. `pytest-xdist` is not a
dependency; `--with` borrows it for one run, and each worker gets its own
temporary folder under `dev/tmp/pytest`.

The suite runs on every push (`.github/workflows/tests.yml`).

## Sources

- [Tilemap & particles](https://www.youtube.com/watch?v=2gABYM5M0ww)

- [Map generation](https://www.youtube.com/watch?v=Pgt82G4Jxac)

- [Logging](https://www.youtube.com/watch?v=9L77QExPmI0)
