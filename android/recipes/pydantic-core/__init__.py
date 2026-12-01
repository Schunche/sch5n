# Copyright (c) 2026 Schunche
"""pydantic-core at the version pydantic in `uv.lock` pins.

python-for-android's recipe builds 2.41.4 from a GitHub archive; this
one is the same with the version of the lock and the PyPI sdist. Rust
builds it: `rustup` must be on the PATH, and the recipe adds the Android
target (`aarch64-linux-android` for arm64-v8a) itself.
"""

from pythonforandroid.recipe import RustCompiledComponentsRecipe


class PydanticCoreRecipe(RustCompiledComponentsRecipe):
    version = "2.50.5"
    url = (
        "https://files.pythonhosted.org/packages/source/p/pydantic_core/"
        "pydantic_core-{version}.tar.gz"
    )
    sha512sum = (
        "f16a3e123caa037afe2bb96adaa39ba067f37ae9fc43e3ce2ad407943cb91fde"
        "7c62d1f25a34b497bb8cac0a0fb69dce6f16afb0562dc85255d9207fd18e122c"
    )
    site_packages_name = "pydantic_core"


recipe = PydanticCoreRecipe()
