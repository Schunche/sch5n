# Copyright (c) 2026 Schunche
"""ifaddr at the version of `uv.lock`.

python-for-android's recipe builds 0.1.7 and patches it to load a
separate `getifaddrs` library for Android before 7.0. The app needs
Android 7.0 (API 24), whose C library has `getifaddrs`. One line is
changed: it finds the C library with `ctypes.util`, which on Android
needs python-for-android's own `android` package; the app does not ship
it, so the library is opened by its Android name instead. zeroconf uses
ifaddr, and LAN discovery uses it where psutil is missing.
"""

from pathlib import Path

from pythonforandroid.recipe import PyProjectRecipe
from pythonforandroid.util import BuildInterruptingException

POSIX = Path("ifaddr", "_posix.py")
FIND_LIBC = (
    'ctypes.util.find_library("socket" if os.uname()[0] == "SunOS" else "c")'
)
"""How ifaddr finds the C library."""
ANDROID_LIBC = '"libc.so"'


class IfaddrRecipe(PyProjectRecipe):
    version = "0.2.0"
    url = (
        "https://files.pythonhosted.org/packages/source/i/ifaddr/"
        "ifaddr-{version}.tar.gz"
    )
    sha512sum = (
        "02597c0fda81addebbc52893d2f1f5a5f1e99820360202652c433b4869f75190"
        "1c0931a9fcf8cf0b1b4f1a95c438f238e5b1cfc84511785e7a2a42d5f81bb0d6"
    )

    def prebuild_arch(self, arch) -> None:
        """Open Android's C library by name, without `ctypes.util`.

        Raises:
            BuildInterruptingException: ifaddr changed that line.

        """
        super().prebuild_arch(arch)
        posix = Path(self.get_build_dir(arch.arch)) / POSIX
        source = posix.read_text(encoding="utf-8")
        if FIND_LIBC not in source:
            message = f"{POSIX} no longer finds libc the expected way"
            raise BuildInterruptingException(message)
        source = source.replace(FIND_LIBC, ANDROID_LIBC)
        source = source.replace("import ctypes.util\n", "import ctypes\n")
        posix.write_text(source, encoding="utf-8")


recipe = IfaddrRecipe()
