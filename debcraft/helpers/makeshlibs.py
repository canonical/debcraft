#  This file is part of debcraft.
#
#  Copyright 2025 Canonical Ltd.
#
#  This program is free software: you can redistribute it and/or modify it
#  under the terms of the GNU General Public License version 3, as
#  published by the Free Software Foundation.
#
#  This program is distributed in the hope that it will be useful, but WITHOUT
#  ANY WARRANTY; without even the implied warranties of MERCHANTABILITY,
#  SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.
#  See the GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License along
#  with this program.  If not, see <http://www.gnu.org/licenses/>.

"""Debcraft makeshlibs helper service."""

import functools
import pathlib
import shutil
import subprocess
from typing import Any, cast

from craft_cli import emit

from debcraft import errors, models, util
from debcraft.elf import get_elf_files

from .helpers import Helper


class Makeshlibs(Helper):
    """Debcraft makeshlibs helper.

    The makeshlibs helper will:
    - Scan prime dir for ELF shared libraries
    - Create a shlibs file listing the shared libraries
    """

    def run(
        self,
        *,
        prime_dir: pathlib.Path,
        control_dir: pathlib.Path,
        state_dir: pathlib.Path,
        project: models.Project,
        package_name: str,
        arch: str,
        **kwargs: Any,  # noqa: ARG002
    ) -> None:
        """Create a list of shared libraries present in this package."""
        shlibs_file = control_dir / "shlibs"
        package = project.get_package(package_name)
        version_raw = cast(str, package.version or project.version)
        version = self._get_shlibs_friendly_version(version_raw)
        arch_triplet = util.get_arch_triplet()
        lib_dirs = _get_lib_dirs(arch_triplet)

        primed_elf_files = []
        for lib_dir in lib_dirs:
            primed_elf_files.extend(
                get_elf_files(prime_dir / lib_dir.lstrip("/"), recursive=False)
            )

        primed_shlibs = [x for x in primed_elf_files if x.libname and x.ver]

        if not primed_shlibs:
            emit.debug(f"no primed shlibs in package {package_name}")
            return

        arch_shlibs = [elf for elf in primed_shlibs if elf.arch == arch]
        if not arch_shlibs:
            return

        # Write shlibs file
        dedup: set[tuple[str, str]] = set()
        with shlibs_file.open("w", encoding="utf-8") as f:
            for elf in arch_shlibs:
                # Deduplicate multiple occurrences of the same library
                if (elf.libname, elf.ver) in dedup:
                    continue

                dedup.add((elf.libname, elf.ver))
                emit.progress(
                    f"Shared library in {package_name}: {elf.libname}.so.{elf.ver}"
                )
                f.write(f"{elf.libname} {elf.ver} {package_name} (>= {version})\n")

        triggers_file = control_dir / "triggers"
        triggers_file.write_text("activate-noawait ldconfig\n")

        # Copy to helper state
        state_shlibs_file = state_dir / f"{package_name}:{arch}.shlibs"
        shutil.copy(shlibs_file, state_shlibs_file)

    @staticmethod
    def _get_shlibs_friendly_version(version: str) -> str:
        """Strip any revision values from a package version.

        See Debian Policy 8.6.4 for the source of this logic. But in short,

        - shlib files should not contain revisions, and instead prefer the upstream version
        - the "revision" is separated from the version by the _final_ hyphen
        - if the version string ends with a tilde, prefer the revision despite previous points
        """
        upstream, sep, rev = version.rpartition("-")
        if not sep or rev.endswith("~"):
            return version
        emit.debug(
            f"Stripping revision '-{rev}' from package version {version!r} for shlibs"
        )
        return upstream


@functools.lru_cache
def _get_lib_dirs(arch_triplet: str) -> list[str]:
    """Obtain a list of paths used by the dynamic linker to find libraries."""
    lib_dirs = {
        "/lib",
        "/usr/lib",
        f"/lib/{arch_triplet}",
        f"/usr/lib/{arch_triplet}",
        "/usr/local/lib",
    }

    try:
        output = subprocess.run(
            ["ldconfig", "-vNX"], capture_output=True, text=True, check=True
        ).stdout
    except subprocess.CalledProcessError as err:
        raise errors.DebcraftCommandError.from_called_process_error(
            "cannot query ldconfig for library directories", err
        ) from err
    except FileNotFoundError as err:
        raise errors.DebcraftError(
            f"cannot query ldconfig for library directories: {err}"
        ) from err

    for line in output.splitlines():
        if line.startswith("/"):
            lib_dirs.add(line.split(":")[0].strip())

    return sorted(lib_dirs)
