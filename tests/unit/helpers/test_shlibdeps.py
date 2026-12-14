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

"""Tests for debcraft's shlibdeps helper."""

import pathlib
import subprocess
import textwrap

import pytest
from craft_cli.pytest_plugin import raises_craft_error
from debcraft import errors
from debcraft.elf import ElfFile, ElfLibrary
from debcraft.helpers import shlibdeps

_SHLIBS_CONTENT = "libssh2 1 libssh2-1t64 (>= 1.11.0)\n"

_SYMBOLS_CONTENT = textwrap.dedent(
    """\
    libssh2.so.1 libssh2-1t64 #MINVER#
    * Build-Depends-Package: libssh2-1-dev
     libssh2_agent_connect@Base 1.2.3
     libssh2_agent_get_identity_path@Base 1.9.0
     """
)


@pytest.fixture
def fake_library_map(mocker) -> shlibdeps._LibraryMap:
    libmap = mocker.MagicMock()
    libmap.soname_to_package = {"libssh2.so.1": "libssh2-1t64"}
    return libmap


@pytest.fixture
def fake_ldconfig_output() -> str:
    return (
        "99 libs found in cache `/etc/ld.so.cache'\n"
        "\tlibfoo.so.1 (libc6,x86-64) => /usr/lib/x86_64-linux-gnu/libfoo.so.1.0\n"
        "\tlibbar.so.2 (libc6,x86-64) => /lib/x86_64-linux-gnu/libbar.so.2.0\n"
        "\tlibbaz.so.3 (libc6,x86-64) => /usr/lib/libbaz.so.3\n"
    )


def test_librarymap(mocker, tmp_path, fake_ldconfig_output):
    libfoo_list = tmp_path / "libfoo1:amd64.list"
    libfoo_list.write_text("/usr/lib/x86_64-linux-gnu/libfoo.so.1.0\n")

    libbar_list = tmp_path / "libbar2:amd64.list"
    libbar_list.write_text("/bin/bar\n/usr/lib/x86_64-linux-gnu/libbar.so.2.0\n")

    libbaz_list = tmp_path / "libbaz3-1t64:amd64.list"
    libbaz_list.write_text("/usr/lib/libbaz.so.3\n")

    mock_res = mocker.MagicMock()
    mock_res.returncode = 0
    mock_res.stdout = fake_ldconfig_output

    mocker.patch("debcraft.helpers.shlibdeps._DPKG_INFO_DIR", tmp_path)
    mock_run = mocker.patch("debcraft.helpers.shlibdeps.subprocess.run")
    mock_run.return_value = mock_res

    libmap = shlibdeps._LibraryMap(arch="amd64")

    assert libmap.soname_to_package == {
        "libfoo.so.1": "libfoo1",
        "libbar.so.2": "libbar2",
        "libbaz.so.3": "libbaz3-1t64",
    }


def test_sonamemap_load_packaged_shlibs(mocker, tmp_path, fake_library_map):
    shlibs_file = tmp_path / "libssh2-1t64:amd64.shlibs"
    shlibs_file.write_text(_SHLIBS_CONTENT)

    soname_map = shlibdeps._SonameMap(fake_library_map)

    state_dir_map = {"package-name": tmp_path}
    soname_map.load_packaged_shlibs(state_dir_map)
    assert soname_map.get("libssh2.so.1") == "libssh2-1t64 (>= 1.11.0)"


def test_sonamemap_load_deb_info_shlibs(mocker, tmp_path, fake_library_map):
    shlibs_file = tmp_path / "libssh2-1t64:amd64.shlibs"
    shlibs_file.write_text(_SHLIBS_CONTENT)
    mocker.patch("debcraft.helpers.shlibdeps._DPKG_INFO_DIR", tmp_path)

    soname_map = shlibdeps._SonameMap(fake_library_map)

    soname_map.load_deb_info_shlibs("libssh2.so.1", "amd64")
    assert soname_map.get("libssh2.so.1") == "libssh2-1t64 (>= 1.11.0)"


def test_symbolsmap_from_deb_info_symbols(mocker, tmp_path, fake_library_map):
    symbols_file = tmp_path / "libssh2-1t64:amd64.symbols"
    symbols_file.write_text(_SYMBOLS_CONTENT)
    mocker.patch("debcraft.helpers.shlibdeps._DPKG_INFO_DIR", tmp_path)

    symbol_map = shlibdeps._SymbolMap(fake_library_map)

    symbol_map.load_deb_info_symbols("libssh2.so.1", "amd64")
    assert symbol_map.get(("libssh2.so.1", "libssh2_agent_connect@Base")) == (
        "libssh2-1t64",
        "1.2.3",
    )
    assert symbol_map.get(("libssh2.so.1", "libssh2_agent_get_identity_path@Base")) == (
        "libssh2-1t64",
        "1.9.0",
    )


def test_run(mocker, tmp_path):
    ef = ElfFile(
        path=pathlib.Path("/usr/bin/foo"),
        is_dynamic=True,
        arch="amd64",
        needed=[
            ElfLibrary("libfoo.so.2", "libfoo", "2"),
            ElfLibrary("libbar.so.1", "libbar", "1"),
        ],
    )

    mocker.patch(
        "debcraft.elf.elf_file._read_undefined_symbols",
        return_value={"foo_init@Base", "bar_init@Base", "bar_run@Base"},
    )
    mocker.patch("debcraft.helpers.shlibdeps._DPKG_INFO_DIR", tmp_path)
    mocker.patch("debcraft.helpers.shlibdeps.get_elf_files", return_value=[ef])
    fake_libmap = mocker.patch("debcraft.helpers.shlibdeps._LibraryMap")
    fake_libmap.return_value.soname_to_package = {
        "libfoo.so.2": "libfoo2",
        "libbar.so.1": "libbar1",
    }

    # libfoo only has a .shlibs file
    libfoo_shlibs = tmp_path / "libfoo2:amd64.shlibs"
    libfoo_shlibs.write_text("libfoo 2 libfoo2-1t64 (>= 2.1.0)\n")

    # libbar has both .shlibs and .symbols files
    libbar_shlibs = tmp_path / "libbar1:amd64.shlibs"
    libbar_shlibs.write_text("libbar 1 libbar1 (>= 1.1.0)\n")
    libbar_symbols = tmp_path / "libbar1:amd64.symbols"
    libbar_symbols.write_text(
        textwrap.dedent(
            """\
        libbar.so.1 libbar1 #MINVER#
        * Build-Depends-Package: libbar-dev
         bar_init@Base 1.0.0
         bar_run@Base 1.0.5
        """
        )
    )

    prime_dir = tmp_path / "prime"
    prime_dir.mkdir()

    helper = shlibdeps.Shlibdeps()
    helper.run(
        package_name="pkgname",
        arch="amd64",
        prime_dir=prime_dir,
        state_dir=tmp_path,
        state_dir_map={"pkgname": tmp_path},
    )

    shlibs_file = tmp_path / "shlibdeps"
    shlibs = shlibs_file.read_text()
    assert shlibs == "libbar1 (>= 1.0.5)\nlibfoo2-1t64 (>= 2.1.0)\n"


@pytest.mark.parametrize(
    ("pkgname", "shlibs", "result", "deps"),
    [
        ("name", {"libfoo.so.2": "libfoo2 (>= 2.1)"}, True, {"libfoo2 (>= 2.1)"}),
        ("name", {"libbar.so.1": "libbar1 (>= 1.0)"}, False, set()),
        ("libfoo2", {"libfoo.so.2": "libfoo2 (>= 2.1)"}, True, set()),
    ],
)
def test_add_packaged_shlibs_deps(pkgname, shlibs, result, deps):
    helper = shlibdeps.Shlibdeps()
    helper._packaged_shlibs = shlibs

    lib = ElfLibrary("libfoo.so.2", "libfoo", "2")
    pkg_deps: set[str] = set()

    res = helper._add_packaged_shlibs_deps(pkgname, lib, pkg_deps)
    assert res == result
    assert pkg_deps == deps


@pytest.mark.parametrize(
    ("pkgname", "shlibs", "deps"),
    [
        ("name", {"libfoo.so.2": "libfoo2 (>= 2.1)"}, {"libfoo2 (>= 2.1)"}),
        ("name", {"libbar.so.1": "libbar1 (>= 1.0)"}, set()),
        ("libfoo2", {"libfoo.so.2": "libfoo2 (>= 2.1)"}, set()),
    ],
)
def test_add_deb_info_shlibs_deps(pkgname, shlibs, deps):
    helper = shlibdeps.Shlibdeps()
    helper._deb_info_shlibs = shlibs

    lib = ElfLibrary("libfoo.so.2", "libfoo", "2")
    pkg_deps: set[str] = set()

    helper._add_deb_info_shlibs_deps(pkgname, lib, pkg_deps)
    assert pkg_deps == deps


@pytest.mark.parametrize(
    ("undefined", "libsyms", "versions"),
    [
        (
            {"foo_init", "foo_run"},
            {
                ("libfoo.so.2", "foo_init"): ("libfoo2", "2.1"),
                ("libfoo.so.2", "foo_run"): ("libfoo2", "2.3"),
            },
            {"libfoo2": {"2.1", "2.3"}},
        ),
        (
            {"foo_init", "foo_run"},
            {
                ("libbar.so.1", "bar_init"): ("libbar2", "1.0"),
            },
            {},
        ),
    ],
)
def test_add_deb_info_symbol_deps(undefined, libsyms, versions):
    helper = shlibdeps.Shlibdeps()
    helper._deb_info_symbols = libsyms

    lib = ElfLibrary("libfoo.so.2", "libfoo", "2")
    pkg_versions: dict[str, set[str]] = {}

    helper._add_deb_info_symbol_deps(lib, undefined, pkg_versions)
    assert pkg_versions == versions


def test_librarymap_ldconfig_error(mocker):
    mocker.patch(
        "debcraft.helpers.shlibdeps.subprocess.run",
        side_effect=subprocess.CalledProcessError(
            1, ["ldconfig", "-p"], stderr="ldconfig: error"
        ),
    )

    with raises_craft_error(
        errors.DebcraftCommandError,
        match="^ldconfig failed$",
        details=r"^Command `ldconfig -p` failed with exit code 1\.$",
    ) as exc_info:
        shlibdeps._LibraryMap(arch="amd64")

    error = exc_info.value
    assert isinstance(error, errors.DebcraftCommandError)
    assert error.stderr == "ldconfig: error"
