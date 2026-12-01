# Copyright (c) 2026 Schunche
"""zeroconf at the version of `uv.lock`, as pure Python.

python-for-android's recipe builds 0.24.5. zeroconf compiles parts of
itself with Cython when it can; `SKIP_CYTHON` leaves them as Python, so
nothing is compiled for the host by mistake.
"""

from pythonforandroid.recipe import PyProjectRecipe


class ZeroconfRecipe(PyProjectRecipe):
    version = "0.154.0"
    url = (
        "https://files.pythonhosted.org/packages/source/z/zeroconf/"
        "zeroconf-{version}.tar.gz"
    )
    sha512sum = (
        "c510662aa41eec5704362f66ebd215c4976f1de4425ee1f66197a3047e15e77d"
        "8a75af033f5b76ca99d6e9ebf06f4a8221af96af516cad42a68429fd4930b3b1"
    )
    depends = ["ifaddr"]

    def get_recipe_env(self, arch, **kwargs) -> dict[str, str]:
        """Leave the Cython modules as Python.

        Returns:
            dict[str, str]: The build environment.

        """
        env = super().get_recipe_env(arch, **kwargs)
        env["SKIP_CYTHON"] = "1"
        return env


recipe = ZeroconfRecipe()
