# Copyright (c) 2026 Schunche
"""ifaddr at the version of `uv.lock`.

python-for-android's recipe builds 0.1.7 and patches it to load a
separate `getifaddrs` library for Android before 7.0. The app needs
Android 7.0 (API 24), whose C library has `getifaddrs`, so 0.2.0 runs
unchanged. zeroconf uses it, and LAN discovery uses it where psutil is
missing.
"""

from pythonforandroid.recipe import PyProjectRecipe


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


recipe = IfaddrRecipe()
