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

The first time `play.sh` runs in a terminal (and `play.bat` on Windows) it asks
whether to add an apps menu entry and a Desktop shortcut, and remembers the
answer; without a terminal it adds nothing, and launches with arguments (dev
use) never ask. On Linux the taskbar icon comes from a desktop entry; run
`./install-desktop.sh` yourself to add it, and again
after moving the game folder. `./install-desktop.sh --desktop` also adds a
Desktop shortcut. On Windows, `install-desktop.bat` adds Start menu and Desktop
shortcuts. The shortcuts start the normal game, never the dev tools.

### Python 3.15

For development, install [uv](https://docs.astral.sh/uv/), then:

    uv sync --python 3.15
    uv run sch5n

`uv build` builds the wheel and source distribution.

## Usage

    sch5n                       # play (same as `sch5n client`)
    sch5n client --map procedural --seed 1
    sch5n client --game-mode admin   # unlimited jumps; survival is the default
    sch5n client --connect 192.168.1.20  # join a server right away
    sch5n server                # dedicated server, no window (see below)
    sch5n view --map procedural # fly over a map (default: map1)
    sch5n view --edit --map mymap  # edit a map
    sch5n generate mymap --seed 42 --width 300 --height 160

Prefix with `uv run` when the virtual environment is not activated.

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
their way and how often a prediction was corrected.

- **Singleplayer** lists your saved worlds and creates new ones (from the
  `--map` map, or `map1`), then runs a server inside the game, connected
  in memory.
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

  Ctrl+C stops and saves it. The world is saved under the server's name
  and continued on the next start; `--map` only seeds a new one, and
  `--worlds-dir` saves elsewhere. Port 47315 is the default; players on
  other networks need it forwarded on the server's router.

  Options go in `server.json` in the worlds directory (or `--config
  FILE`): `{"max_players": 8, "motd": "Welcome!", "whitelist": ["alice",
  "bob"]}`, all optional. `--max-players`, `--motd` and `--whitelist NAME
  ...` override it. The message of the day shows in chat to each player
  who joins (`\n` starts a new line); with a whitelist only those names
  join. Type `kick`, `ban`, `unban`, `banlist`, `mute`, `unmute`, `say` or
  `players` in the server's terminal. The host of a game runs
  `/kick <player> [reason]`, `/ban <player> [reason]`, `/unban <name>` and
  `/banlist` in chat. Bans are by name, ignoring case, and are kept in
  `<world>.bans.json` next to the world file.

#### Saving

Worlds are saved with their blocks and every player's inventory (players
get theirs back by name), in your user data directory:
`~/Library/Application Support/sch5n/worlds` on macOS,
`~/.local/share/sch5n/worlds` on Linux,
`C:\Users\<you>\AppData\Local\Schunche\sch5n\worlds` on Windows. The
host's in-game settings have **Save & Quit** and **Quit Without Saving**;
closing the window saves too, and a hosted or dedicated world is also saved every 3 minutes. Guests get **Save World Copy**, which saves
the world as they see it (their copy is complete and up to date) as a new
world of their own, with their inventory.

Players who leave and come back with the same name get their inventory
back while the server runs. Clients must run the same game version and
data; others are turned away with a reason. Messages are length prefixed
JSON over TCP, validated on arrival; a client that sends something invalid
or too large is disconnected, the server goes on.

### Survival

Health and hunger are shown at the bottom (the saved world keeps them). Eat
food (apples) by holding the left mouse button with it in hand. At night
slimes, zombies, bats, wolves (on the plains) and arrow-shooting skeletons come out (skeletons also haunt mineshafts), and rarely the King Slime (swords hit hardest; a bow shoots arrows at the cursor while you hold the left mouse button); torches keep
them away and light the dark. Defeated creatures drop slime balls (torches),
cloth (armor, beds) and more. Smelt ore in a furnace (right click it: ore, fuel such as sticks, planks or logs, and the ingots come out) and craft
tools and armor of copper, iron and the other metals; wear armor in the three
slots next to the crafting grid. A bed is two tiles wide (foot where you click, head the way you face; breaking either half drops one bed). Right click it to set where you respawn; at night, with no creature within 16 tiles, you lie down, the screen fades, and once everyone is in bed the night runs by fast. Getting hurt, moving, the Leave bed button or Esc gets you up; the chat opens while you sleep. Below ground it is dark: sunlight only reaches open air, so caves and ores stay black until you light them with torches (you carry a faint light of your own).
Worlds made by `python -m sch5n.world` have plains, desert and snow biomes,
trees, and one ore of every pair; use one with `--map <name>`, or pick
"Terrain: Generated" on the Worlds screen to start a fresh one: that world is endless, with hills, mountains, caves, biomes and ores made chunk by chunk as you walk (the same land for the same seed, whichever way you go) and saved with your edits. Falls of more
than 7 tiles hurt (one health per extra tile; admins are immune). Weather
changes by itself (showers, thunderstorms with lightning, fog, cloud, snow in
cold places; rain stops under a roof) and a day lasts 24 minutes. Short tips appear for
new players (turn them off in Settings, Interface). Sound
effects are generated placeholders that follow the master and effects
volume; music is composed from a few rules (day, night and cave pieces that fade into each other) and follows the master and music volume.

#### What generated worlds hold

Valleys fill with lakes (frozen over in the snow) that you can swim in; you
hold your breath under water, and a bucket carries it (lava too). Fish live in lakes and
bite on a fishing rod. Dig down to find caves with glowing crystals and edible mushrooms, pools of
water and, deepest of all, lava that burns players, items and creatures (water turns it to cobblestone) and
magma slimes. A lantern (iron ingot and glow crystal) lights further than a torch. Small cobblestone vaults with treasure chests lie buried (the
host can use `/locate vault`, `/locate hut`, `/locate mine` or `/locate well`). Deserts grow cacti that prick and hold small sandstone wells with water; tall grass gives
seeds for wheat, and three wheat bake into bread; carrot seeds (found in tall grass) grow into carrots, and a hoe (wooden, stone or iron) tills dirt and grass into farmland where crops grow twice as fast, or three times with water nearby; compost (three leaves make two) or bone meal (grind a skeleton's bone) makes a sapling or crop grow at once (on bare grass it scatters flowers), and rain makes crops under open sky grow twice as fast. Six planks make two wooden doors: right click to open or close them (a stack of two makes a doorway that creatures cannot pass while shut). Spiders (night and caves) drop string, and three string with three sticks make a bow. Potatoes (found in tall grass) plant and grow like carrots and bake well. Cows and goats leave leather for leather armor and can be milked, chickens lay eggs (throw one to maybe hatch a chick, or fry it), and a sling (stick, two string, leather) slings gravel. Building extras: fences, stone walls, trapdoors (right click to open), hay bales (softening a fall), cloth blocks, bone blocks, mud bricks and red sandstone; a cobweb (five string in an X) holds anyone who walks into it. Swimmers pressed against a bank hop out of the water. Arrows are flint, stick and feather in a line (any direction, three per craft; flint comes from breaking gravel, feathers from birds and chickens), and recipes also work mirrored. Chickens lay eggs that fry into a meal. Four stone blocks make four stone bricks, and four sand blocks four sandstone (which does not fall), cobblestone smelts into stone, and nine wheat pack into a hay bale (one bale unpacks again, and landing on one softens a fall). A campfire (charcoal over three sticks) slowly mends anyone sitting close to it, and cooks raw meat, fish and apples when you right click it holding them. Mushroom stew (mushroom, cooked meat, wheat) fills you best, and snowballs (from snow blocks) can be thrown. About half of the arrows you shoot into blocks can be picked up again. Rabbits, birds, sheep and cows roam the grass by day (right click a cow with a bucket for milk) (sheep drop cloth, or give it to shears, and follow you while you hold wheat; rabbits follow a carrot and breed on one and birds seeds; rabbits meat; hold raw meat and right click a wolf to tame it; feed two sheep wheat, or two tamed wolves meat, and they have a baby). Water and lava run downhill,
and sand falls. All of this is made when the land is first generated, so a
world saved before it was added only shows it in places you have not been to.

### Controls

Default game controls:

| Input | Action |
| --- | --- |
| A / D | Move |
| Shift (held) | Sprint: run half as fast again on the ground, at the price of getting hungry sooner (not with 6 hunger or less left) |
| Space | Jump (wall jump while sliding on a wall) |
| Left mouse | Use the held item: shovel for dirt, pickaxe for stone (it digs dirt too, slower), axe for trees (a broken log fells the tree above it), lopper for leaves (the axe cuts them too, slower). Blocks are within reach up to `player.reach` (5) tiles away and need a clear line of sight: nothing behind another block can be broken or built on. Bare hands dig dirt, grass and sand slowly. Sand falls when what holds it up is gone. Valleys hold lakes: you swim (jump rises, you sink slowly) and can build over water; a bucket (3 iron ingots in a V) scoops and pours it; a fishing rod (sticks and cloth) catches fish (and now and then treasure) while held on water; seeds from tall grass grow into wheat for bread |
| Right mouse | Place the held block; on a chest, open it; on a bed, set your spawn point. Food in hand: hold the left mouse button to eat |
| T / Enter | Chat (Enter sends, Esc cancels, Up/Down recall your messages, PageUp/PageDown scroll). `/help` lists the commands; `/home` takes you to your bed or spawn; `/sort` tidies your backpack; `/pets` lists your tamed wolves, `/pets call` brings them to you |
| Wheel, 1-0 | Select hotbar slot |
| + / - (or Ctrl + wheel) | Zoom the world in or out: 0.5x, 1x, 2x or 3x |
| Q | Throw one item of the held stack (Ctrl + Q throws the whole stack); it flies out in front of you and cannot be picked up at once |
| M | Show or hide the minimap (the surface around you; the underground stays hidden, creatures in red, other players in green) |
| Ctrl (held) | Smart cursor: aims at the closest block towards the mouse, within reach, and outlines it |
| Tab | Inventory: left click picks up / swaps / merges, right click splits / places one, shift + click moves a stack (into a chest, onto the body, or between hotbar and the rest). Armor goes in the three slots right of the crafting grid. The Recipes button lists every recipe |
| Esc | Close inventory, open settings |
| F3 | Debug info |

The map viewer pans with WASD and zooms with the wheel. With `--edit`,
left/right mouse place/erase and Ctrl+S saves; a message says whether it
worked. Click a block in the palette on the right to pick it (the wheel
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

### Settings

The settings screen (main menu, Esc in game, F1 in the map tools) has a page
per topic:

- **Video**: windowed or fullscreen, window size, VSync, frame rate limit.
- **Audio**: master, music and effects volume, on sliders you click or
  drag. There is no sound yet; the values are stored for later.
- **Interface**: theme, menu background, GUI size, font and cursor. The
  menu background is either the game world (a live world behind the main
  menu, the paused game behind the in-game settings) or the theme's
  background. Fonts are listed under `fonts` in `data/ui.json`: VT323
  (default), Jersey 10 and Pixelify Sans, pixel fonts shipped with the
  game; Arial, from the computer (Liberation Sans or Arimo stand in where
  Arial is not installed, as their letters have Arial's sizes); and Classic,
  pygame's built in font. Add one by putting it, with its license, in
  `assets/fonts` and listing it there.
  The cursor is the game's or the system's normal pointer.
- **Resource Packs**: pictures and sounds to use in place of the game's,
  see [Resource packs](#resource-packs). Click a pack to turn it on or off,
  **Up / Down** (left or right click) to change its priority, **Open
  Folder** to show where packs go.
- **Multiplayer**: your display name; the port (47315 by default) that
  **Open to LAN** listens on and that addresses without a port join;
  whether your hosted game is listed on the network; and the most players,
  you included, it admits. Click the name or port, type, then press Enter.
  Changes count from the next game you host or join. `sch5n server` takes
  its port from `--port` instead.
- **Controls**: the bindings of what you are in. The game and the map
  viewer (also when editing) each have their own, and each can only be
  changed from inside it. Click a slot,
  then press a key, mouse button or wheel direction, with modifiers if you
  like (Ctrl+S). Esc cancels, Backspace or right click clears. Esc itself
  cannot be rebound.

Click a value for the next option, right click for the previous one.
**Reset Page** restores the defaults of the page you are on.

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
that cannot be loaded is turned off with a note in the log.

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
- **Animations** (numbered frames like `textures/tool/.../0.png`) are taken
  whole from one pack, the first one with exactly as many frames as the
  game's. Packs with another count of frames are ignored for that animation.
- **Fonts**: a file in `fonts/` named like one of the game's fonts
  (`VT323.ttf`, `Jersey10.ttf`, `PixelifySans.ttf`) replaces it.
- **Rigs** (`textures/mob/player/rig.json`) can be replaced too, which a
  differently shaped player needs.
- **Sounds** replace the effects `break`, `place`, `hit`, `hurt`, `splash`,
  `drip`, `bubble`, `growl`, `cricket`, `chat`, `pickup` and `craft`.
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
(`assets/shaders/background.frag`), an image, or a solid color. Add your
own by copying an entry.

## Dependencies

- [Python 3.15](https://www.python.org/)
    - [glfw](https://pypi.org/project/glfw/): window and input
    - [moderngl](https://moderngl.readthedocs.io/): rendering
    - [pygame-ce](https://www.pyga.me): image loading and text rendering
    - [numpy](https://numpy.org/), [pydantic](https://docs.pydantic.dev/)
    - [zeroconf](https://pypi.org/project/zeroconf/): finding games on the
      local network
- Fonts, each under the SIL Open Font License 1.1, whose license file in
  `assets/fonts` must ship with it:
  [VT323](https://fonts.google.com/specimen/VT323) by Peter Hull,
  [Jersey 10](https://fonts.google.com/specimen/Jersey+10) by Sarah Cadigan-Fried
  and [Pixelify Sans](https://fonts.google.com/specimen/Pixelify+Sans) by
  Stefie Justprince. Pixel fonts are drawn at their native size, where one
  font pixel is one screen pixel, and enlarged by whole factors with hard
  edges, so they stay crisp. Arial is not shipped (its license forbids it);
  the game uses the one installed on the computer.

## Layout

    assets/              what draws the game
        textures/        images
        shaders/         GLSL shaders
        fonts/           pixel fonts and their licenses
    data/                what defines the game: rules, blocks, items, animations, UI style, default settings (JSON)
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
        math/, log/, utility/, ...
    tests/

The sky behind the world is a shader too (`assets/shaders/sky.frag`): a
smooth gradient from a bright horizon to a deep blue zenith with a soft
sun glow, moving with slight parallax, that turns dark navy deep
underground. Its colors, sun and sizes are under `sky` in `game.json`.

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

The suite runs on every push (`.github/workflows/tests.yml`).

## Sources

- [Tilemap & particles](https://www.youtube.com/watch?v=2gABYM5M0ww)

- [Map generation](https://www.youtube.com/watch?v=Pgt82G4Jxac)

- [Logging](https://www.youtube.com/watch?v=9L77QExPmI0)
### Chat

Every line, command and reply is also appended with a timestamp to `<world>.chat.log` next to the world file (on the server in multiplayer), and the last 100 lines come back when the world is opened again.

`T`, Enter or `/` opens the chat (`/` prefills it). Lines starting with `/` are commands (`/help`
lists them); typing `/` pops up a live list of commands (with usage), then players and
items; Up/Down/Shift+Tab move the highlight, Tab or Enter takes it, Esc hides
it, and grey ghost text previews the completion. The host has `/time set <day|night|ticks>`, `/time add <ticks>`,
`/time speed <n>` and `/time query`, `/give [player] <item> [amount]`, `/effect [player] <name|clear> [seconds]`, `/clear [player]`, `/home [player]` and `/tp <player> [to-player]`, and `/weather <clear|cloudy|rain|storm|fog|snow|auto>` sets the sky (`/weather` alone tells it). Weather also changes by itself: showers, storms, fog and cloud, with snow in cold places. Every text input supports arrows,
Home/End, Shift selection, Ctrl+arrows and Ctrl+Backspace/Delete for words,
and Ctrl+A/C/X/V; chat history is on Up/Down. With the inventory open, Alt+click
an item to put a link to it in the chat (a plain click does it once the chat
is open); everyone sees it as `[Item Name]` with a tooltip on hover.
