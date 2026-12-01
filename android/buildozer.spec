# Buildozer settings for the Android APK of the game client.
# Build from this folder: `buildozer android debug` (see README.md).
# Paths are relative to this folder.

[app]

title = sch5n
package.name = sch5n
package.domain = io.github.schunche

# Only the entry point, main.py. p4a_hook.py adds the game package,
# assets/ and data/ from the repository before the APK is packed.
source.dir = app
source.include_exts = py

# The version of pyproject.toml.
version.regex = (?m)^version = "(.+)"
version.filename = ../pyproject.toml

# Python 3.15 comes from python-for-android pull request #3416 (pinned
# below). Not on Android: glfw, psutil, steamworks.
# Local recipes (recipes/): pygame-ce, moderngl, numpy, pydantic-core,
# zeroconf, ifaddr. The pure-Python ones are pinned to uv.lock.
requirements =
    python3==3.15.2,
    hostpython3==3.15.2,
    sdl2,
    pygame-ce,
    freetype,
    moderngl,
    numpy,
    pydantic-core,
    pydantic==2.14.4,
    annotated-types==0.8.0,
    typing-extensions==4.16.0,
    typing-inspection==0.4.5,
    platformdirs==4.14.9,
    jmespath==1.1.0,
    zeroconf,
    ifaddr

icon.filename = ../assets/textures/icon/main.png
presplash.filename = ../assets/textures/icon/main.png
android.presplash_color = #1b1b26
orientation = landscape, landscape-reverse
fullscreen = 1

# Joining and hosting games, and finding them on the local network.
android.permissions =
    INTERNET,
    ACCESS_NETWORK_STATE,
    ACCESS_WIFI_STATE,
    CHANGE_WIFI_MULTICAST_STATE

android.api = 35
# Android 7.0: what numpy and Python need.
android.minapi = 24
android.ndk_api = 24
android.ndk = 28c
android.accept_sdk_license = True
# x86_64 is for the emulator test in CI: it runs the game natively there,
# where arm64 code goes through Android's ARM translation, which lacks
# instructions real phones have. It doubles the native builds and grows
# the APK; phones use arm64-v8a.
android.archs = arm64-v8a, x86_64
android.allow_backup = True
android.debug_artifact = apk

p4a.bootstrap = sdl2
p4a.fork = T-Dynamos
p4a.branch = python_update
p4a.commit = 184bdb0aa2a856d538193a360c470f219ddc96b6
p4a.local_recipes = recipes
p4a.hook = p4a_hook.py

[buildozer]

log_level = 2
warn_on_root = 1
