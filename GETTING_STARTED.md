# Getting started

This guide is for playing the game without knowing anything about Python or
programming. You don't need to install Python yourself: the game's
launcher sets up everything it needs on its own.

## What you need

- **Windows 10 or 11**, **macOS** or **Linux**.
- **A graphics card or chip that supports OpenGL 3.3.** Almost every computer
  from the last ten years does. Keep its drivers up to date.
- **An internet connection the first time** you start the game. It downloads
  about 400 MB once (its own copy of Python and the libraries the game uses).
  After that it works offline.

## 1. Download the game

1. Open the game's page on GitHub.
2. Click the green **Code** button, then **Download ZIP**.
3. Find the ZIP in your Downloads folder and extract it:
   - **Windows:** right click it, choose **Extract All...**, then **Extract**.
   - **Linux:** right click it and choose **Extract Here**, or run
     `unzip` on it.

You now have a folder with the game in it. You can move it anywhere you like,
for example to your Documents.

## 2. Start the game

### Windows

1. Open the game folder.
2. Double click **`play.bat`**.
   - Windows may warn you, because the file came from the internet. If it
     says *"Windows protected your PC"*, click **More info**, then
     **Run anyway**. If it shows *"Open File - Security Warning"*, click
     **Run**.
   - If you can't see the `.bat` ending, look for the `play` file whose type
     is *Windows Batch File*.
3. A black window opens and shows what is being downloaded. The first start
   takes a few minutes; later starts take a few seconds.
4. The game window opens. Leave the black window open while you play: it
   closes by itself when the game does.

### macOS

1. Open **Terminal** (in Applications > Utilities), type `cd ` (with a
   space), drag the game folder into the window and press Enter.
2. Type this and press Enter:

   ```sh
   ./play.sh
   ```

3. The first start downloads what the game needs and takes a few minutes;
   later starts take a few seconds. If macOS refuses to run the file because
   it came from the internet, run `xattr -dr com.apple.quarantine .` in the
   game folder first. On a Mac **Cmd** works wherever the game says **Ctrl**.
   Its window has no Dock icon of its own: it shows Python's.

### Linux

1. Open a terminal in the game folder. In most file managers you can right
   click inside the folder and choose **Open in Terminal**.
2. Type this and press Enter:

   ```sh
   ./play.sh
   ```

3. The first start downloads what the game needs and takes a few minutes;
   later starts take a few seconds.

## 3. Play

In the main menu, click **Singleplayer**. Type your name first: other
players see it when you open your world to them. Then click **New world**,
give it a name, choose its terrain, mode, difficulty and cheats, and click
**Create**; or click one of your saved worlds to continue it.
Every menu also works from the keyboard: the arrow keys or Tab move between
the buttons and Enter or Space picks the highlighted one.

| Input | Action |
| --- | --- |
| A / D or the arrow keys | Walk |
| Space | Jump. Hold it to jump higher |
| Left mouse button | Use the item in your hand; hold it to mine, swing or eat. You can reach blocks up to 5 tiles away |
| Right mouse button | Place the block in your hand, or open a chest, a bed or a crafting station you point at |
| Left Shift (held) | Sprint |
| N, M | Show the minimap; open the map of what you have explored |
| T or Enter | Chat with the other players. Enter sends, Esc closes it. Type `/help` for commands |
| Mouse wheel, 1 to 0 | Choose a hotbar slot |
| = and -, or Ctrl + mouse wheel | Zoom the world in or out |
| Tab | Open the inventory. Point at an item to see what it does. Left click picks up or swaps items, right click takes half or puts one down. The arrow beside the crafting grid opens the recipe book |
| Esc | Close the inventory, open the settings |
| F3 | Show technical information |

### Saving

Press **Esc** and click **Save & Quit** to save your world and go back to
the main menu, or **Quit Without Saving** (click it twice) to throw away what you did
since the last save. Closing the game window saves too. The game also saves by itself every few
minutes. If the world cannot be saved (the disk is full, or the worlds
folder cannot be written to), **Save & Quit** stays in the game and says why,
so you can free some space and try again; the world is only lost if you
choose **Quit Without Saving** or close the window.

Worlds are kept in your user folder, so they stay when you update the game:

- **Windows:** `C:\Users\<you>\AppData\Local\Schunche\sch5n\worlds`
- **macOS:** `~/Library/Application Support/sch5n/worlds`
- **Linux:** `~/.local/share/sch5n/worlds`

### Settings

Open **Settings** from the main menu, or press **Esc** in the game. Pick a
page on the left:

- **Video:** window size, fullscreen, VSync, the frame rate limit and smooth
  motion (even movement on screens faster than 60 Hz).
- **Audio:** master, music, effects and ambience volume. The game makes its
  own sounds and music, so no sound files are needed.
- **Interface:** language (English or Magyar), colour theme, what the menus
  show behind them, the size of the interface, the font, whether the mouse
  pointer is the game's or your computer's usual one, how hard the screen
  shakes (or not at all) and the short tips.
- **Resource Packs:** pictures and sounds to use in place of the game's.
- **Multiplayer:** your name, the port, whether your game is shown on the
  network and how many players may join it.
- **Controls:** click a key on the right, then press the key or mouse button
  you want instead. Esc cancels, right click clears.

Settings are saved as soon as you change them, in your user folder, so they
stay when you update the game:

- **Windows:** `C:\Users\<you>\AppData\Local\Schunche\sch5n\settings.json`
- **macOS:** `~/Library/Application Support/sch5n/settings.json`
- **Linux:** `~/.config/sch5n/settings.json`

Delete that file to go back to the default settings.

## Playing together

Everyone needs the same version of the game.

### On the same network (home, LAN party)

1. One player starts a **Singleplayer** game, presses **Esc** and clicks
   **Open to LAN**. The game shows an address like `192.168.1.20:47315`.
2. The others click **Multiplayer** in the main menu and type their name.
   The game appears under *Games on your network*; click it. If it doesn't show up, type the
   address into **Server address** and click **Join**.

When the player who opened the game quits, the game ends for everyone.
The world is theirs: it is saved on their computer. Anyone else can keep a
copy: press **Esc** and click **Save World Copy**. The copy appears under
**Singleplayer**, with your inventory, to play on your own or open to LAN.

Windows may ask whether Python may use the network the first time. Allow it
on **private networks**, or others can't join.

### A server that keeps running

A **dedicated server** runs the game without a window, so it can keep going
on a spare computer while players come and go. In a command window in the
game folder (see [The map tools](#the-map-tools) for how to open one):

```bat
play.bat server
```

On Linux: `./play.sh server`. It shows the port players need. Close it with
**Ctrl+C**; it saves the world and continues it the next time it starts.
Players join through **Multiplayer**, like above.

To play with friends over the internet instead, the server's router must
forward TCP port 47315 to the server computer, and the others join with the
router's public address. How to forward a port depends on the router; look
up its manual.

## The map tools

The game comes with a map viewer that can also edit maps. Start it with
`view` after the launcher's name, and add `--edit` to change the map.

- **Viewing:** look at a whole map. WASD to move, mouse wheel to zoom.
- **Editing** (`--edit`): change a map. The same controls, and: left click
  places, right click erases, Ctrl+S saves (a message says whether it
  worked), Ctrl+Z undoes the last stroke, Esc quits. Click a block in the
  list on the right to pick it, and use the mouse wheel over the list to
  scroll it; Q and E pick the previous or next block. With unsaved changes,
  Esc or closing the window asks whether to save them first.

On **Windows**, open the game folder, click the address bar at the top of the
window, type `cmd` and press Enter. A black window opens in the game folder.
Then type one of these and press Enter:

```bat
play.bat view --map map1
play.bat view --edit --map mymap
play.bat view --map procedural
```

On **macOS** and **Linux**, in the terminal:

```sh
./play.sh view --map map1
./play.sh view --edit --map mymap
```

Maps are in `data/maps`. Editing a map name that doesn't exist yet,
like `play.bat view --edit --map mymap`, starts a new, empty map. To play on it, start
the game with `play.bat client --map mymap` and create a new world under
**Singleplayer** with its terrain set to **Start map**: it starts from that
map.

The default map, `map1`, is the start map of new worlds unless you name
another, and the background of the main menu, so it can't be changed.
Edit a map with another name instead.

## Updating

Download the new ZIP and extract it, just like the first time. You can delete
the old folder. Your settings and worlds are kept, as they live in your user
folder.
Maps you made are inside the old folder's `data/maps`: copy them over
first.

## Removing the game

Close the game, then:

- **Windows:** double click **`uninstall.bat`** in the game folder.
- **macOS** and **Linux:** run `./uninstall.sh` in the game folder.

It shows what it will remove and asks whether to go ahead. That removes
your settings and logs; then it asks about each of these:

1. Your saved worlds. Say no to keep them, for example to play them again
   after downloading the game later.
2. **uv** and the Python it downloaded. Say no if you use uv for anything
   else, or aren't sure.
3. The game folder itself.

Answering no to one of these skips just that step.

## Problems

**The game window doesn't open, and the black window mentions OpenGL or
"Could not create a window".**
Your graphics drivers are probably out of date. Install the latest driver
from your graphics card maker (NVIDIA, AMD or Intel) and try again. Remote
desktop sessions and some virtual machines don't offer OpenGL 3.3 at all.
On Windows the game then helps itself: it downloads a software renderer
once (about 9 MB, kept in `%LOCALAPPDATA%\Schunche\sch5n`, taken from the
`kivy-deps.angle` package on PyPI and checked against a fixed hash) and
starts again with it. That works without a graphics card but is slower, so
lower the window size or the GUI scale if it feels sluggish. If the
download is blocked (no internet, a proxy or a company network), connect to
another network once and start the game again.

**The black window closes immediately.**
Start it from a command window so the message stays visible: open `cmd` in
the game folder as described in [The map tools](#the-map-tools) and type
`play.bat`.

**"uv is not recognized" or "uv: command not found".**
The launcher installed uv, but your computer hasn't noticed yet. Log out and
back in (or restart), then start the game again.

**"uv could not be installed".**
The launcher's one-time download of uv failed. Check your internet
connection and start it again. On Linux and macOS it needs `curl` or `wget`:
install one with your package manager if the launcher says neither is there.

**"The game's files are not here".**
The launcher was started from inside the ZIP or copied out of its folder.
Extract the whole ZIP first, then start `play.bat` or `./play.sh` in the
folder it made.

**The first start fails while downloading.**
Check your internet connection and start the game again. Whatever finished
downloading is kept, so the second try is shorter. Some antivirus programs
or company networks block the download; try another network.

**macOS and Linux: "Permission denied" when running `./play.sh`.**
Make it runnable with `chmod +x play.sh`, then try again.

**Others can't find or join my game.**
Check that you are on the same network, and that Windows allowed Python on
private networks (search the Start menu for *Allow an app through Windows
Firewall*, find Python, tick **Private**). Some networks, like guest or
school Wi-Fi, keep devices apart; nothing can be done about those.

**Linux: errors about `libGL` or `GLX`.**
Install your distribution's Mesa OpenGL packages, for example
`sudo apt install libgl1-mesa-dri libglx-mesa0` on Ubuntu or Debian.

**Something else.**
The game writes a log to
`C:\Users\<you>\AppData\Local\Schunche\sch5n\Logs` on Windows or
`~/Library/Logs/sch5n` on macOS or `~/.local/state/sch5n/log` on Linux. `latest.log.jsonl` is the log of the
last start; the ones before it are named after when they were written, like
`2026-11-27_16-26-17.log.jsonl`. When you report a problem, include the log
of the start that went wrong and what you were doing.

## What is all this?

The game is written in **Python**, a programming language. Running a Python
program normally means installing Python and the libraries the program uses,
in the right versions. The launchers use a tool called **uv** to do that for
you: it downloads a private copy of Python and the libraries into its own
folder, without touching anything else on your computer, and then starts the
game.
