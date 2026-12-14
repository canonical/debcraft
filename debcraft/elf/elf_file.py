#  This file is part of debcraft.
#
#  Copyright 2016-2026 Canonical Ltd.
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

"""Helpers to parse and handle ELF binary files."""

import pathlib
import subprocess
from dataclasses import dataclass, field
from typing import Any, cast

from elftools.common.exceptions import ELFError
from elftools.elf import dynamic, elffile
from typing_extensions import Self

from debcraft import errors


@dataclass(frozen=True)
class ElfLibrary:
    """Representation of an ELF dynamic library."""

    soname: str
    libname: str
    ver: str

    @classmethod
    def from_name(cls, name: str) -> Self:
        """Create a ElfLibrary instance from a shared library name.

        :param name: The shared library name.

        :return: A newly created ElfLibrary instance.
        """
        if ".so." not in name:
            return cls(soname=name, libname=name, ver="")

        libname, ver = name.split(".so.", maxsplit=1)
        return cls(soname=name, libname=libname, ver=ver)


@dataclass
class ElfFile:
    """ELF files."""

    path: pathlib.Path
    is_dynamic: bool = False
    libname: str = ""
    ver: str = ""
    arch: str = ""
    needed: list[ElfLibrary] = field(default_factory=list)

    @classmethod
    def is_elf(cls, path: pathlib.Path) -> bool:
        """Determine whether the given file is an ELF file.

        :param path: Path to the file to be verified.
        :return: True if the file is an ELF file, False otherwise.
        """
        if not path.is_file():
            return False

        with path.open("rb") as file:
            return file.read(4) == b"\x7fELF"

    @classmethod
    def from_path(cls, path: pathlib.Path) -> Self:
        """Represent the given file as an ElfFile.

        :param path: The path of the file to represent.

        :return: A newly created ElfFile instance.
        """
        with path.open("rb") as file:
            try:
                elf_file = elffile.ELFFile(file)
            except ELFError as err:
                raise errors.DebcraftError(f"cannot load ELF file: {err}")

            elf_data = cls(path=path)
            elf_data.arch = _get_elf_debian_arch(elf_file)

            dynamic_section = None
            for section in elf_file.iter_sections():
                if isinstance(section, dynamic.DynamicSection):
                    dynamic_section = section
                    break

            if not dynamic_section:
                return elf_data

            elf_data.is_dynamic = True
            for tag in dynamic_section.iter_tags():
                if tag.entry.d_tag == "DT_NEEDED":
                    # DynamicTag sets .needed dynamically via setattr in pyelftools.
                    needed: str = cast(Any, tag).needed
                    if ".so." in needed:
                        elf_data.needed.append(ElfLibrary.from_name(needed))
                elif tag.entry.d_tag == "DT_SONAME":
                    # DynamicTag sets .soname dynamically via setattr in pyelftools.
                    soname: str = cast(Any, tag).soname
                    elf_lib = ElfLibrary.from_name(soname)
                    elf_data.libname = elf_lib.libname
                    elf_data.ver = elf_lib.ver

        return elf_data

    def read_symbols(self) -> set[str]:
        """Read undefined symbols from this ELF file.

        :return: A set of undefined symbol names.
        """
        return _read_undefined_symbols(self.path)


_ELF_ARCH_MAP = {
    ("EM_X86_64", "ELFCLASS64", "ELFDATA2LSB"): "amd64",
    ("EM_386", "ELFCLASS32", "ELFDATA2LSB"): "i386",
    ("EM_AARCH64", "ELFCLASS64", "ELFDATA2LSB"): "arm64",
    ("EM_ARM", "ELFCLASS32", "ELFDATA2LSB"): "armhf",
    ("EM_PPC64", "ELFCLASS64", "ELFDATA2LSB"): "ppc64el",
    ("EM_PPC64", "ELFCLASS64", "ELFDATA2MSB"): "ppc64",
    ("EM_MIPS", "ELFCLASS32", "ELFDATA2LSB"): "mipsel",
    ("EM_MIPS", "ELFCLASS32", "ELFDATA2MSB"): "mips",
    ("EM_S390", "ELFCLASS64", "ELFDATA2MSB"): "s390x",
    ("EM_RISCV", "ELFCLASS64", "ELFDATA2LSB"): "riscv64",
}


def _get_elf_debian_arch(elf_file: elffile.ELFFile) -> str:
    machine = elf_file.header["e_machine"]
    ei_class = elf_file.header["e_ident"]["EI_CLASS"]
    ei_data = elf_file.header["e_ident"]["EI_DATA"]

    return _ELF_ARCH_MAP.get((machine, ei_class, ei_data), "unknown")


def _read_undefined_symbols(path: pathlib.Path) -> set[str]:
    symbols = set()

    try:
        res = subprocess.run(
            ["nm", "-uD", path], capture_output=True, text=True, check=True
        )
    except subprocess.CalledProcessError as err:
        raise errors.DebcraftCommandError.from_called_process_error(
            f"error running nm on {path}", err
        ) from err
    except FileNotFoundError as err:
        raise errors.DebcraftError(
            "required tool 'nm' not found on PATH; install the 'binutils' package"
        ) from err

    for line in res.stdout.splitlines():
        parts = line.strip().split()
        if not parts or parts[0] != "U":
            continue
        symbols.add(parts[-1])

    return symbols
