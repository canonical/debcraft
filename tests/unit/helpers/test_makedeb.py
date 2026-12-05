#  This file is part of debcraft.
#
#  Copyright 2026 Canonical Ltd.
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

"""Tests for debcraft's makedeb helper."""

import subprocess

from craft_cli.pytest_plugin import raises_craft_error
from debcraft import errors
from debcraft.helpers import makedeb


def test_run_ar_error(mocker, tmp_path):
    for name in ("prime", "control", "deb", "output"):
        (tmp_path / name).mkdir()
    project = mocker.MagicMock()
    project.get_package.return_value = mocker.MagicMock(version="1.0")
    mocker.patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(
            1, ["ar", "rc", "foo_1.0_amd64.deb"], stderr="ar: error"
        ),
    )
    deb_list = []

    with raises_craft_error(
        errors.DebcraftCommandError,
        match="^cannot create deb package foo_1.0_amd64.deb$",
        details="failed with exit code 1",
    ) as exc_info:
        makedeb.Makedeb().run(
            project=project,
            package_name="foo",
            arch="amd64",
            prime_dir=tmp_path / "prime",
            control_dir=tmp_path / "control",
            deb_dir=tmp_path / "deb",
            output_dir=tmp_path / "output",
            deb_list=deb_list,
        )

    error = exc_info.value
    assert isinstance(error, errors.DebcraftCommandError)
    assert error.stderr == "ar: error"
    assert deb_list == []
