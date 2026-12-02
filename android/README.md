# Android APK

A debug APK of the game client, built with
[python-for-android](https://github.com/kivy/python-for-android) through
[Buildozer](https://github.com/kivy/buildozer) (SDL2 bootstrap). Android
7.0 (API 24) or newer, arm64 devices (the APK also holds x86_64 code, for
the emulator). Sideloaded; not on the Play Store.

## What is here

- `buildozer.spec`: the build settings.
- `app/main.py`: the entry point the APK runs; it starts the game like
  `sch5n`.
- `p4a_hook.py`: puts `src/sch5n`, `assets/` and `data/` (and the
  package version) next to `main.py` before the APK is packed.
- `recipes/`: local python-for-android recipes: pygame-ce, and moderngl,
  numpy, pydantic-core, zeroconf and ifaddr at the versions of `uv.lock`.

Python 3.15 comes from python-for-android pull request #3416 (fork
`T-Dynamos`, branch `python_update`), pinned to a commit in
`buildozer.spec`.

## Requirements

Linux or macOS, with:

- Python 3.12 or newer for Buildozer (any one; not the game's `.venv`).
- A JDK (17 or newer), git, zip, unzip, autoconf, automake, libtool,
  pkg-config, cmake, patch.
- [rustup](https://rustup.rs) on the `PATH`, for pydantic-core.
- About 15 GB free: the Android SDK and NDK go to `~/.buildozer`, the
  build to `android/.buildozer`.
- Network access to the hosts the build downloads from: `dl.google.com`
  (SDK and NDK), `github.com` (python-for-android, and sources of
  Python and the C libraries), `www.openssl.org`,
  `download-mirror.savannah.gnu.org` (FreeType), PyPI, Maven
  (`maven.google.com`, `repo.maven.apache.org`), `services.gradle.org`,
  and `static.rust-lang.org` / `static.crates.io`.

## Build

    python3 -m venv --system-site-packages ~/.venvs/buildozer
    ~/.venvs/buildozer/bin/pip install buildozer cython
    cd android
    ~/.venvs/buildozer/bin/buildozer android debug

Buildozer installs python-for-android's own dependencies with
`pip install --user`, which a virtual environment refuses unless it sees
the system site packages, hence `--system-site-packages`.

The first build downloads the SDK and NDK and accepts the SDK license,
then compiles Python and every recipe; later builds reuse them. The APK
lands in `android/bin/`, named
`sch5n-<version>-<architectures>-debug.apk`.

After changing a recipe, rebuild it with
`buildozer android p4a -- clean_recipe_build <recipe>`; `buildozer
android clean` starts over.

## Build on GitHub

`.github/workflows/android.yml` builds the APK on GitHub Actions for every
push to `auto` or `android` that changes the game or the build, and on
demand (Actions tab, "Android APK", "Run workflow"). The APK is the
`sch5n-<branch>-android-apk` artifact at the bottom of the run's page
(slashes in a branch name become dashes; from the `android` branch it
is just `sch5n-android-apk`), a zip with the APK inside, kept for 30
days.

The builds sign with a debug key kept in the Actions cache, so a new APK
installs over the last one as an update. GitHub drops a cache unused for
a week; the next build then makes a new key, and that one APK has to be
installed after uninstalling the old app (which removes its worlds).

After the build, a second job starts the APK on an Android emulator for
90 seconds and fails if the app is gone by then. Its log (the app's
output is tagged `python`) is in the job's output and, with a
screenshot, in the `...-smoke` artifact.

## Install

With the phone connected over USB and USB debugging on:

    adb install -r bin/sch5n-*-debug.apk

or `buildozer android deploy run logcat`. Without adb, copy the APK to
the phone and open it there; Android asks to allow installing apps from
that source.

The game's output goes to the log: `adb logcat -s python`.

## On the device

The APK unpacks the game into the app's private folder
(`/data/user/0/io.github.schunche.sch5n/files/app`). Settings, worlds and
logs go where platformdirs puts them on Android, all private to the app:

- settings: `.../shared_prefs/sch5n/`
- worlds and resource packs: `.../files/sch5n/`
- logs: `.../cache/sch5n/log/`

Uninstalling the app removes them.

The app always shows the touch controls. The settings leave out what a
phone has no use for: display mode, window size, resolution, cursor and
Steam.

## Not on Android

glfw (the window is SDL), psutil (LAN discovery lists the network
interfaces with ifaddr instead), Steam.
