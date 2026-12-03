# Android port

Work in progress; the APK is built from the `auto` and `android` branches.

## Decisions

- Client only: the game itself. No map editor or viewer, no dedicated
  server, no Steam.
- Touch controls in joystick style: an on-screen stick to move, buttons
  for jump and other actions, a hold of the finger on the world to mine or
  use the held item, a quick tap to place a block or open what it touches.
- Distribution: a sideloaded APK. No Play Store for now.
- Packaging tool: python-for-android through Buildozer, with its SDL2
  bootstrap. It is the only tool that ships the SDL activity pygame-ce
  needs and has recipes for moderngl, numpy and pydantic-core. Its
  Python 3.15 support is an open pull request (kivy/python-for-android
  #3416), so the build pins that branch or a local recipe; pygame-ce gets
  a local recipe (pygame-ce 2.5.x, built the legacy setup.py way).
  Fallback if that stalls: Chaquopy, which has Python 3.15 but no SDL.
- Minimum Android version: 7.0 (API 24), what numpy and Python need.

## Steps

1. Key, mouse and modifier codes that do not import glfw
   (`sch5n.client.keys`).
2. Window, input and OpenGL context behind an interface: glfw on desktop,
   SDL2 (through pygame-ce) on Android. `SCH5N_WINDOW=sdl` forces SDL on
   desktop for testing.
3. Shaders and rendering that run on both OpenGL 3.3 core and
   OpenGL ES 3.0.
4. Touch controls. The SDL window delivers fingers as `TouchEvent`s
   (window.py) and marks the mouse events SDL makes up from them. Touch is
   one more source of the game's `Action`s (`client/touch.py`): the stick,
   the buttons and fingers on the world hold or start actions that the play
   scene reads next to the keybinds, so a controller can later do the same
   and hide them. On desktops `--touch` turns them on, with the mouse as one
   finger; multi-touch is tested with made up events.
5. APK packaging.
6. Later: controller (gamepad) support, on desktop and on phones
   (Bluetooth or USB controllers). Through SDL's game controller API, which
   works on both; the glfw window would read glfw's gamepad state.
   Buttons and sticks become a binding device next to keys, mouse and
   wheel, so they map to the same actions and can be rebound. The
   on-screen touch controls hide while a controller is in use.
7. Done: localization. All player-facing text is translatable (English and
   Hungarian for now, `data/lang`). On the first launch, on desktops and
   phones, the game asks which language to use; Settings can change it
   later. The touch buttons grow a little for long labels at small
   windows.

## Trying OpenGL ES on a desktop

`sch5n client --window sdl --gl es` (or `SCH5N_WINDOW=sdl SCH5N_GL=es`)
opens an ES 3.x context through SDL and EGL, the way Android does. On
Linux it needs Mesa's EGL and GLES libraries (Debian and Ubuntu:
`libegl1`, `libgles2`, `libegl-mesa0`); under `xvfb-run` Mesa's llvmpipe
gives ES 3.2. `tests/test_gles_render.py` draws a few scenes with both
kinds and compares them, and runs the Khronos `glslangValidator` (package
`glslang-tools`) over the shaders; both skip when their tool is missing.
Texture sizes are the main thing a desktop does not show: ES 3.0 only
promises 2048, so the atlas packer takes `GL_MAX_TEXTURE_SIZE` into
account (`AtlasBuilder.max_size`).

## Known gaps

- moderngl calls a few more desktop-only GL functions without checking
  them (`glDrawBuffer` for framebuffers without a colour attachment,
  `glGetTexImage` in `Texture.read`, `glPolygonMode`). The game uses none
  of these paths today; `render/gles.py` would need stand-ins if it does.
- psutil has no Android build; without it, LAN discovery reads the
  network interfaces with `ifaddr`. Finding games on the network may still
  need a Wi-Fi multicast lock on Android (through pyjnius), untested.
- pygame-ce cannot find system fonts on Android; the game bundles its
  fonts already.
