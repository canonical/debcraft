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
"""Tests for debcraft's lifecycle service."""

import subprocess

import pytest
from craft_application.models import VersionStr
from craft_cli.pytest_plugin import raises_craft_error
from craft_parts import LifecycleManager
from debcraft import errors
from debcraft.services import lifecycle


@pytest.mark.parametrize(
    ("deb_format", "version", "is_native"),
    [
        # No format nor version
        pytest.param(None, None, False, id="none-non-native"),
        # Only version
        pytest.param(None, "1.0", True, id="version-native"),
        pytest.param(None, "1.0-1", False, id="version-non-native"),
        # Only format
        pytest.param("3.0 (native)", None, True, id="format-native"),
        pytest.param("3.0 (quilt)", None, False, id="format-quilt"),
        pytest.param("3.0 (other)", None, False, id="format-other"),
        # Consistent format and version
        pytest.param("3.0 (native)", "1.0", True, id="both-native"),
        pytest.param("3.0 (quilt)", "1.0-1", False, id="both-quilt-native"),
        pytest.param("3.0 (other)", "1.0", True, id="both-other-native"),
        pytest.param("3.0 (other)", "1.0-1", False, id="both-other-non-native"),
        # Inconsistent format and version
        pytest.param(
            "3.0 (native)", "1.0-1", None, id="native-format-non-native-version"
        ),
        pytest.param("3.0 (quilt)", "1.0", None, id="quilt-format-native-version"),
    ],
)
def test_is_native_package(
    tmp_path,
    deb_format: str | None,
    version: VersionStr | None,
    *,
    is_native: bool | None,
):
    if deb_format is not None:
        format_file = tmp_path / "debian" / "source" / "format"
        format_file.parent.mkdir(exist_ok=True, parents=True)
        format_file.write_text(deb_format)

    if is_native is not None:
        assert lifecycle._is_native_package(tmp_path, version) == is_native
    else:
        with raises_craft_error(errors.DebcraftError, match="Mismatch"):
            lifecycle._is_native_package(tmp_path, version)


def test_build_environment(mocker, default_factory):
    mock_lifecycle = mocker.patch.object(
        LifecycleManager, "__init__", return_value=None
    )
    mock_result = mocker.Mock()
    mock_result.stdout = (
        "export CFLAGS='-O2 -g'\n"
        "export CXXFLAGS='-O2 -g'\n"
        "export LDFLAGS='-Wl,-Bsymbolic-functions'\n"
    )
    mocker.patch("debcraft.services.lifecycle.subprocess.run", return_value=mock_result)

    default_factory.get("project").configure(platform=None, build_for=None)
    default_factory.get("lifecycle")

    call = mock_lifecycle.mock_calls[0]
    assert list(call.kwargs["build_environment"]) == [
        "CFLAGS='-O2 -g'",
        "CXXFLAGS='-O2 -g'",
        "LDFLAGS='-Wl,-Bsymbolic-functions'",
    ]


def test_gen_dpkg_buildflags_error(mocker):
    mocker.patch(
        "debcraft.services.lifecycle.subprocess.run",
        side_effect=subprocess.CalledProcessError(
            2, ["dpkg-buildflags", "--export=sh"], stderr="dpkg-buildflags: error"
        ),
    )

    with raises_craft_error(
        errors.DebcraftCommandError,
        match="^error obtaining build flags$",
        details="`dpkg-buildflags --export=sh` failed with exit code 2",
    ) as exc_info:
        list(lifecycle._gen_dpkg_buildflags())

    error = exc_info.value
    assert isinstance(error, errors.DebcraftCommandError)
    assert error.stderr == "dpkg-buildflags: error"
