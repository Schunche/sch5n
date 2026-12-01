# Copyright (c) 2026 Schunche
"""numpy at the version of `uv.lock`.

python-for-android's recipe (a meson build from the git tag) builds
v2.3.0; only the version changes.
"""

from pythonforandroid.recipes.numpy import NumpyRecipe


class NumpyLockedRecipe(NumpyRecipe):
    version = "v2.5.5"


recipe = NumpyLockedRecipe()
