# Copyright (c) 2026 Schunche
"""moderngl at the version of `uv.lock`, without glcontext.

python-for-android's recipe builds 5.10.0. moderngl lists glcontext as
a dependency, but the game makes its OpenGL ES context itself
(`sch5n.client.render.gles.create_gles_context` passes its own loader to
`moderngl.init_context`), so the package is installed without it.
"""

from pythonforandroid.logger import shprint
from pythonforandroid.recipes.moderngl import ModernGLRecipe


class ModernGLSdistRecipe(ModernGLRecipe):
    version = "5.13.0"
    url = (
        "https://files.pythonhosted.org/packages/source/m/moderngl/"
        "moderngl-{version}.tar.gz"
    )
    sha512sum = (
        "8531a96256428512c6e634a86ea0cb98d1adbde0e6cab224f8a3406dd0ca211c"
        "8eba6593edfc29141f04ff756382f462e8bce9d0ef6c5404b116d7f6f08f6a64"
    )

    def install_python_package(
        self, arch, name=None, env=None, is_dir=True
    ) -> None:
        """Install what `setup.py build_ext` built, without glcontext."""
        if env is None:
            env = self.get_recipe_env(arch)
        shprint(
            self._host_recipe.pip,
            "install",
            self.get_build_dir(arch.arch),
            "--no-deps",
            "--no-build-isolation",
            "--compile",
            "--target",
            self.ctx.get_python_install_dir(arch.arch),
            _env=env,
        )


recipe = ModernGLSdistRecipe()
