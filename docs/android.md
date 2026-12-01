# Android port

Work in progress on the `claude/android` branch.

## Decisions

- Client only: the game itself. No map editor or viewer, no dedicated
  server, no Steam.
- Touch controls in joystick style: an on-screen stick to move, buttons
  for jump and other actions, tap or hold on blocks to mine and place.
- Distribution: a sideloaded APK. No Play Store for now.
- Oldest Android version: whatever the packaging tool and OpenGL ES 3.0
  need; no extra effort for older devices.
- Packaging tool: to be chosen by which one supports Python 3.15
  (python-for-android, Briefcase or Chaquopy).

## Steps

1. Key, mouse and modifier codes that do not import glfw
   (`sch5n.client.keys`).
2. Window, input and OpenGL context behind an interface: glfw on desktop,
   SDL2 (through pygame-ce) on Android. `SCH5N_WINDOW=sdl` forces SDL on
   desktop for testing.
3. Shaders and rendering that run on both OpenGL 3.3 core and
   OpenGL ES 3.0.
4. Touch controls.
5. APK packaging.
