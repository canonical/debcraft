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

"""Debcraft strip helper."""

import pathlib
import subprocess
from typing import Any

from craft_cli import emit

from debcraft import errors
from debcraft.elf import elf_utils

from .helpers import Helper


class Strip(Helper):
    """Debcraft strip helper.

    The strip helper will:
    - Scan part install dir for ELF files
    - Split debug symbols into separate debug packages (not currently implemented)
    - Call the strip tool on the installed ELF files
    """

    def run(self, *, install_dir: pathlib.Path, **kwargs: Any) -> None:  # noqa: ARG002
        """Strip installed files in the given package.

        :param install_dir: the directory containing the files to be stripped.
        """
        installed_elf_files = elf_utils.get_elf_files(install_dir)

        for elf_file in installed_elf_files:
            rel_path = elf_file.path.relative_to(install_dir)
            # Match dh_strip: executables are stripped without
            # --strip-unneeded; shared libraries must keep it.
            # Like dh_strip, executables are identified by permission bits
            # since PIE executables have ELF type ET_DYN.
            args = ["strip", "--remove-section=.comment", "--remove-section=.note"]
            if not elf_file.path.stat().st_mode & 0o111:
                args.append("--strip-unneeded")
            args.append(elf_file.path)
            try:
                emit.progress(f"Strip binary: {rel_path!s}")
                subprocess.run(args, check=True, stderr=subprocess.PIPE, text=True)
            except subprocess.CalledProcessError as error:
                raise errors.DebcraftCommandError.from_called_process_error(
                    f"cannot strip {rel_path!s}", error
                ) from error
