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

"""Debcraft error definitions."""

import shlex
import subprocess

from craft_cli import CraftCommandError, CraftError
from typing_extensions import Self


class DebcraftError(CraftError):
    """Failure in a Debcraft operation."""


class DebcraftCommandError(DebcraftError, CraftCommandError):
    """Failure of a command run by Debcraft."""

    @classmethod
    def from_called_process_error(
        cls, message: str, error: subprocess.CalledProcessError
    ) -> Self:
        """Create the error from a failed command, keeping its stderr.

        :param message: The error message to show to the user.
        :param error: The error raised for the failed command.
        """
        command = shlex.join(str(arg) for arg in error.cmd)
        return cls(
            message,
            stderr=error.stderr,
            details=f"Command `{command}` failed with exit code {error.returncode}.",
        )


class FeatureNotImplementedError(DebcraftError, NotImplementedError):
    """Attempt to use an unimplemented feature."""

    def __init__(self, msg: str) -> None:
        super().__init__(f"Command or feature not implemented: {msg}")
