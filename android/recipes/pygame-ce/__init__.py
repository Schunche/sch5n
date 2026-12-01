# Copyright (c) 2026 Schunche
"""pygame-ce for python-for-android, built the legacy setup.py way.

Based on python-for-android's `pygame` recipe. pygame-ce 2.5 builds with
meson-python by default, but its setup.py still has an Android path
(`PYGAME_ANDROID`) that compiles the modules listed in
`buildconfig/Setup.Android.SDL2.in` against the SDL2 libraries of the
SDL2 bootstrap. That template leaves `_freetype` commented out; the game
uses `pygame.freetype`, so it is turned on and linked to the `freetype`
recipe (pygame-ce issue #3265).
"""

from pathlib import Path

from pythonforandroid.logger import shprint
from pythonforandroid.recipe import CompiledComponentsPythonRecipe
from pythonforandroid.util import BuildInterruptingException

SETUP_TEMPLATE = Path("buildconfig", "Setup.Android.SDL2.in")
FREETYPE_LINE = "#_freetype src_c/freetype/"
"""The start of the commented-out line of pygame's freetype module."""
GET_VERSION = Path("buildconfig", "get_version.py")
READ_CONFIG = "config_file.read_text()"
"""How the version script reads pyproject.toml."""


class PygameCeRecipe(CompiledComponentsPythonRecipe):
    version = "2.5.8"
    url = (
        "https://files.pythonhosted.org/packages/source/p/pygame-ce/"
        "pygame_ce-{version}.tar.gz"
    )
    sha512sum = (
        "de002d1671dfbf3b695cb08ad836f182190e4d4a7d33368bbfd7c90d0702bb49"
        "2428cdf68b725ad81fecab61a72caed9b2d126e1009d4892c91fe34c9b247ccb"
    )

    site_packages_name = "pygame"

    depends = [
        "sdl2",
        "sdl2_image",
        "sdl2_mixer",
        "sdl2_ttf",
        "freetype",
        "setuptools",
    ]
    # setup.py turns the .pyx files into C with the host's Cython.
    hostpython_prerequisites = ["setuptools", "cython>=3,<3.3"]
    call_hostpython_via_targetpython = False  # Due to setuptools
    install_in_hostpython = False

    def prebuild_arch(self, arch) -> None:
        """Write the `Setup` file setup.py compiles the modules from.

        Raises:
            BuildInterruptingException: pygame-ce changed its template.

        """
        super().prebuild_arch(arch)
        build_dir = Path(self.get_build_dir(arch.arch))
        # Without pyproject.toml pip builds with setup.py, not meson. But
        # setup.py reads its version from pyproject.toml, so the version
        # script gets it written in instead.
        (build_dir / "pyproject.toml").unlink(missing_ok=True)
        get_version = build_dir / GET_VERSION
        script = get_version.read_text(encoding="utf-8")
        if READ_CONFIG not in script:
            message = f"{GET_VERSION} no longer reads {READ_CONFIG!r}"
            raise BuildInterruptingException(message)
        config = f'"[project]\\nversion = \\"{self.version}\\"\\n"'
        get_version.write_text(
            script.replace(READ_CONFIG, config), encoding="utf-8"
        )

        template = (build_dir / SETUP_TEMPLATE).read_text(encoding="utf-8")
        if FREETYPE_LINE not in template:
            message = f"{SETUP_TEMPLATE} no longer has the _freetype line"
            raise BuildInterruptingException(message)
        template = template.replace(FREETYPE_LINE, FREETYPE_LINE[1:])
        if "harfbuzz" not in self.ctx.recipe_build_order:
            # pygame's freetype module needs FreeType only.
            template = template.replace(" -lharfbuzz", "")

        bootstrap = Path(self.ctx.bootstrap.build_dir)
        libs = f"-L{self.ctx.get_libs_dir(arch.arch)}"
        mixer = self.get_recipe("sdl2_mixer", self.ctx)
        image = self.get_recipe("sdl2_image", self.ctx)
        freetype = Path(
            self.get_recipe("freetype", self.ctx).get_build_dir(arch.arch)
        )
        setup = template.format(
            sdl_includes=" ".join((
                f"-I{bootstrap / "jni" / "SDL" / "include"}",
                f"-L{bootstrap / "libs" / str(arch)}",
                libs,
                f"-L{arch.ndk_lib_dir_versioned}",
            )),
            sdl_ttf_includes=f"-I{bootstrap / "jni" / "SDL2_ttf"}",
            sdl_image_includes=" ".join(
                f"-I{d}" for d in image.get_include_dirs(arch)
            ),
            sdl_mixer_includes=" ".join(
                f"-I{d}" for d in mixer.get_include_dirs(arch)
            ),
            freetype_includes=" ".join((
                # src_c/freetype/*.h include pygame's own headers from
                # src_c, which the Android template does not add.
                "-Isrc_c",
                f"-I{freetype / "include"}",
                f"-L{freetype / "objs" / ".libs"}",
                libs,
            )),
        )
        (build_dir / "Setup").write_text(setup, encoding="utf-8")

    def get_recipe_env(self, arch) -> dict[str, str]:
        """Turn on the Android path of setup.py.

        Returns:
            dict[str, str]: The build environment.

        """
        env = super().get_recipe_env(arch)
        env["USE_SDL2"] = "1"
        env["PYGAME_CROSS_COMPILE"] = "TRUE"
        env["PYGAME_ANDROID"] = "TRUE"
        return env

    def install_python_package(
        self, arch, name=None, env=None, is_dir=True
    ) -> None:
        """Install what `setup.py build_ext` built.

        Without build isolation, so pip uses setup.py with the host's
        setuptools and Cython instead of fetching meson; without
        dependencies, as pygame-ce has none to fetch.
        """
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


recipe = PygameCeRecipe()
