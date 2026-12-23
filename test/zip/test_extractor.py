"""Test reading KNX projects."""

from pathlib import Path
import struct
import sys
import zipfile

import pytest
from pytest import raises

from xknxproject.exceptions import (
    InvalidPasswordException,
    InvalidProjectArchive,
    ProjectNotFoundException,
)
from xknxproject.zip import extract
from xknxproject.zip.extractor import (
    ArchivePath,
    _find_project,
    _generate_ets6_zip_password,
)

if sys.version_info >= (3, 11):
    from importlib.resources.abc import Traversable
else:
    from importlib.abc import Traversable

from .. import RESOURCES_PATH

xknx_test_project_protected_ets5 = RESOURCES_PATH / "xknx_test_project.knxproj"
xknx_test_project_ets5 = RESOURCES_PATH / "xknx_test_project_no_password.knxproj"
xknx_test_project_protected_ets6 = RESOURCES_PATH / "testprojekt-ets6.knxproj"
module_definition_test_project = RESOURCES_PATH / "module-definition-test.knxproj"
xknx_test_project_ets4 = RESOURCES_PATH / "test_project-ets4-no_password.knxproj"
xknx_test_project_protected_ets4 = RESOURCES_PATH / "test_project-ets4.knxproj"


def test_extract_knx_project_ets5() -> None:
    """Test reading a KNX ETS5 project without an error."""
    with extract(xknx_test_project_ets5) as knx_project_contents:
        assert knx_project_contents.root.read("P-01D2/project.xml")

    with raises(ValueError):
        knx_project_contents.root.read("P-01D2/project.xml")


def test_extract_protected_knx_project_ets5() -> None:
    """Test reading a KNX ETS5 project without an error."""
    with extract(xknx_test_project_protected_ets5, "test") as knx_project_contents:
        assert knx_project_contents.root.read("P-0242.signature")
        with knx_project_contents.open_project_0() as proj_0:
            assert '<?xml version="1.0" encoding="utf-8"?>' in proj_0.readline().decode(
                "utf-8"
            )

    with raises(ValueError):
        knx_project_contents.root.read("P-0242.signature")


def test_ets6_password_generation() -> None:
    """Test generating ZIP password for ETS6 files."""
    assert (
        _generate_ets6_zip_password("a").decode("utf-8")
        == "+FAwP4iI7/Pu4WB3HdIHbbFmteLahPAVkjJShKeozAA="
    )
    assert (
        _generate_ets6_zip_password("test").decode("utf-8")
        == "2+IIP7ErCPPKxFjJXc59GFx2+w/1VTLHjJ2duc04CYQ="
    )
    assert (
        _generate_ets6_zip_password("Penn¥w1se 🤡").decode("utf-8")
        == "ZjlYlh+eTtoHvFadU7+EKvF4jOdEm7WkP49uanOMMk0="
    )


def test_extract_protected_knx_project_ets6() -> None:
    """Test reading a KNX ETS6 project without an error."""
    with extract(xknx_test_project_protected_ets6, "test") as knx_project_contents:
        assert knx_project_contents.root.read("P-04BF.signature")
        with knx_project_contents.open_project_0() as proj_0:
            assert '<?xml version="1.0" encoding="utf-8"?>' in proj_0.readline().decode(
                "utf-8"
            )

    with raises(ValueError):
        knx_project_contents.root.read("P-04BF.signature")


def _remove_entries(source: Path, suffix: str, target: Path) -> Path:
    """Copy a project file without the entries ending with `suffix`."""
    with (
        zipfile.ZipFile(source) as source_zip,
        zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as target_zip,
    ):
        for info in source_zip.infolist():
            if not info.filename.endswith(suffix):
                target_zip.writestr(info, source_zip.read(info))
    return target


@pytest.mark.parametrize(
    ("project_path", "password", "project_id"),
    [
        (xknx_test_project_ets5, None, "P-01D2"),
        (xknx_test_project_ets4, None, "P-0600"),
        (xknx_test_project_protected_ets5, "test", "P-0242"),
        (xknx_test_project_protected_ets6, "test", "P-04BF"),
    ],
)
def test_extract_without_signature(
    tmp_path: Path, project_path: Path, password: str | None, project_id: str
) -> None:
    """Test reading a project that has no signature files - eg. not written by ETS."""
    unsigned = _remove_entries(
        project_path, ".signature", tmp_path / "unsigned.knxproj"
    )
    with zipfile.ZipFile(unsigned) as unsigned_zip:
        assert f"{project_id}.signature" not in unsigned_zip.namelist()

    with (
        extract(project_path, password) as signed_contents,
        extract(unsigned, password) as contents,
    ):
        with (
            signed_contents.open_project_0() as signed_0,
            contents.open_project_0() as proj_0,
        ):
            assert proj_0.read() == signed_0.read()
        with contents.open_project_meta() as project_meta:
            assert project_meta.read()


def test_archive_without_project(tmp_path: Path) -> None:
    """Test an archive that holds no project data - only its signature file."""
    no_project = tmp_path / "no_project.knxproj"
    with (
        zipfile.ZipFile(xknx_test_project_ets5) as source_zip,
        zipfile.ZipFile(no_project, "w", zipfile.ZIP_DEFLATED) as target_zip,
    ):
        for info in source_zip.infolist():
            if not info.filename.startswith("P-01D2/"):
                target_zip.writestr(info, source_zip.read(info))
        assert "P-01D2.signature" in target_zip.namelist()

    with raises(ProjectNotFoundException), extract(no_project):
        pass


@pytest.mark.parametrize(
    ("project_path", "expected"),
    [
        (xknx_test_project_ets5, ("P-01D2", False)),
        (xknx_test_project_ets4, ("P-0600", False)),
        (xknx_test_project_protected_ets4, ("P-0600", True)),
        (xknx_test_project_protected_ets5, ("P-0242", True)),
        (xknx_test_project_protected_ets6, ("P-04BF", True)),
    ],
)
def test_find_project(project_path: Path, expected: tuple[str, bool]) -> None:
    """Test getting the project id and its protection from the archive."""
    with zipfile.ZipFile(project_path) as project_zip:
        assert _find_project(project_zip) == expected


def test_wrong_password_ets5() -> None:
    """Test reading a KNX ETS5 project with wrong password."""
    with raises(InvalidPasswordException):
        with extract(xknx_test_project_protected_ets5, "wrong") as knx_project_contents:
            with knx_project_contents.open_project_0():
                pass


def test_wrong_password_ets6() -> None:
    """Test reading a KNX ETS6 project with wrong password."""
    with raises(InvalidPasswordException):
        with extract(xknx_test_project_protected_ets6, "wrong") as knx_project_contents:
            with knx_project_contents.open_project_0():
                pass


def test_required_password_ets6() -> None:
    """Test reading a KNX ETS6 project with wrong password."""
    with raises(InvalidPasswordException):
        with extract(xknx_test_project_protected_ets6, "") as knx_project_contents:
            with knx_project_contents.open_project_0():
                pass


def _corrupt_entry(source: Path, entry_name: str, target: Path) -> Path:
    """Write a copy of `source` with the compressed data of one entry scrambled."""
    with zipfile.ZipFile(source) as archive:
        info = archive.getinfo(entry_name)
    raw = bytearray(source.read_bytes())
    offset = info.header_offset
    name_len, extra_len = struct.unpack("<HH", raw[offset + 26 : offset + 30])
    data_start = offset + 30 + name_len + extra_len
    # scramble a run inside the deflate stream, past any encryption header
    scramble_at = data_start + 64
    for index in range(scramble_at, scramble_at + 64):
        raw[index] ^= 0xFF
    target.write_bytes(raw)
    return target


def test_damaged_project_file(tmp_path: Path) -> None:
    """Test reading a project whose contents can not be decompressed."""
    damaged = _corrupt_entry(
        xknx_test_project_ets5, "P-01D2/0.xml", tmp_path / "damaged.knxproj"
    )
    with raises(InvalidProjectArchive):
        with extract(damaged) as knx_project_contents:
            with knx_project_contents.open_project_0() as proj_0:
                proj_0.read()


def test_damaged_protected_project_file(tmp_path: Path) -> None:
    """Test reading a protected project whose contents can not be decompressed."""
    damaged = _corrupt_entry(
        xknx_test_project_protected_ets6, "P-04BF.zip", tmp_path / "damaged.knxproj"
    )
    with raises(InvalidProjectArchive):
        with extract(damaged, "test") as knx_project_contents:
            with knx_project_contents.open_project_0() as proj_0:
                proj_0.read()


def _break_crc(source: Path, entry_name: str, target: Path) -> Path:
    """Write a copy of `source` with one entry's stored CRC-32 replaced."""
    raw = bytearray(source.read_bytes())
    name = entry_name.encode()
    position = 0
    while (position := raw.find(b"PK\x01\x02", position)) != -1:
        name_len = struct.unpack("<H", raw[position + 28 : position + 30])[0]
        if raw[position + 46 : position + 46 + name_len] == name:
            raw[position + 16 : position + 20] = b"\x00\x00\x00\x00"
            break
        position += 4
    else:  # pragma: no cover - guards against a silently useless test
        raise AssertionError(f"{entry_name} not found in central directory")
    target.write_bytes(raw)
    return target


def test_no_zip_file(tmp_path: Path) -> None:
    """Test reading a file that is not a ZIP archive."""
    not_a_project = tmp_path / "not_a_project.knxproj"
    not_a_project.write_bytes(b"this is not a KNX project")
    with raises(InvalidProjectArchive):
        with extract(not_a_project):
            pass


def test_project_file_failing_checksum(tmp_path: Path) -> None:
    """Test reading a project whose contents don't match their checksum."""
    damaged = _break_crc(
        xknx_test_project_ets5, "P-01D2/0.xml", tmp_path / "damaged.knxproj"
    )
    with raises(InvalidProjectArchive):
        with extract(damaged) as knx_project_contents:
            with knx_project_contents.open_project_0() as proj_0:
                proj_0.read()


@pytest.mark.parametrize(
    ("project_path", "password", "expected_names"),
    [
        (xknx_test_project_ets5, None, ["0.xml", "project.xml"]),
        (xknx_test_project_protected_ets5, "test", ["0.xml", "project.xml"]),
        (xknx_test_project_protected_ets6, "test", ["0.xml", "project.xml"]),
        (xknx_test_project_ets4, None, ["0.xml", "Project.xml"]),
        (xknx_test_project_protected_ets4, "test", ["0.xml", "Project.xml"]),
        (
            module_definition_test_project,
            None,
            ["0.xml", "UserFiles", "project.xml"],
        ),
    ],
)
def test_project_path_iterdir(
    project_path: Path, password: str | None, expected_names: list[str]
) -> None:
    """Test listing the project folder, for every archive layout."""
    with extract(project_path, password) as knx_project_contents:
        project = knx_project_contents.project_path
        assert project.is_dir()
        # The order is the one of the archive, which is unspecified.
        assert sorted(child.name for child in project.iterdir()) == expected_names
        with knx_project_contents.open_project_0() as proj_0:
            assert (project / "0.xml").read_bytes() == proj_0.read()


@pytest.mark.parametrize(
    ("project_path", "password"),
    [(xknx_test_project_ets4, None), (xknx_test_project_protected_ets4, "test")],
)
def test_project_path_is_case_sensitive(
    project_path: Path, password: str | None
) -> None:
    """Test that projects of schema version 11 and older name it Project.xml."""
    with extract(project_path, password) as knx_project_contents:
        project = knx_project_contents.project_path
        assert (project / "Project.xml").is_file()
        assert not (project / "project.xml").is_file()
        with knx_project_contents.open_project_meta() as meta:
            assert meta.read() == (project / "Project.xml").read_bytes()


def test_project_path_unprotected() -> None:
    """Test that the project folder of an unprotected project is in the root archive."""
    with extract(xknx_test_project_ets5) as knx_project_contents:
        project = knx_project_contents.project_path
        assert (project / "0.xml").read_bytes() == knx_project_contents.root.read(
            "P-01D2/0.xml"
        )


@pytest.mark.parametrize(
    ("project_path", "password"),
    [
        (xknx_test_project_ets5, None),
        (xknx_test_project_protected_ets5, "test"),
        (xknx_test_project_protected_ets6, "test"),
    ],
)
def test_project_path_is_traversable(project_path: Path, password: str | None) -> None:
    """Test that project_path offers the Traversable protocol, as root_path does."""
    with extract(project_path, password) as knx_project_contents:
        for folder in (
            knx_project_contents.root_path,
            knx_project_contents.project_path,
        ):
            assert isinstance(folder, Traversable)
        project = knx_project_contents.project_path
        file = project.joinpath("0.xml")
        assert file.name == "0.xml"
        with file.open("rb") as binary:
            raw = binary.read()
        assert raw == file.read_bytes()
        # text with universal newlines, as zipfile.Path
        text = raw.decode("utf-8-sig").replace("\r\n", "\n")
        with file.open(encoding="utf-8-sig") as text_file:
            assert text_file.read() == text
        assert file.read_text(encoding="utf-8-sig") == text


def test_project_path_subfolder() -> None:
    """Test reading a file from a subfolder of the project folder."""
    with extract(module_definition_test_project) as knx_project_contents:
        user_files = knx_project_contents.project_path / "UserFiles"
        assert user_files.is_dir()
        assert not user_files.is_file()
        (user_file,) = user_files.iterdir()
        assert user_file.name == "M0083-A0096.etsapp"
        assert user_file.is_file()
        assert not user_file.is_dir()
        assert user_file.read_bytes()[:2] == b"PK"


def test_project_path_missing_file() -> None:
    """Test a path to a file or folder that is not in the project folder, as zipfile.Path."""
    with extract(xknx_test_project_ets5) as knx_project_contents:
        project = knx_project_contents.project_path
        missing = project / "BinaryData" / "missing.dat"
        assert not missing.is_file()
        assert not missing.is_dir()
        with raises(FileNotFoundError):
            missing.open("rb")
        with raises(IsADirectoryError):
            project.open("rb")
        with raises(ValueError):
            list((project / "BinaryData").iterdir())
        with raises(ValueError):
            list((project / "0.xml").iterdir())
        # the same as on root_path
        root = knx_project_contents.root_path
        with raises(FileNotFoundError):
            (root / "missing.xml").open("rb")
        with raises(ValueError):
            list((root / "knx_master.xml").iterdir())


def test_archive_path_explicit_folder_entries(tmp_path: Path) -> None:
    """Test an archive with entries of its own for folders, eg. "P-1/BinaryData/"."""
    archive_file = tmp_path / "folders.zip"
    with zipfile.ZipFile(archive_file, "w") as archive:
        archive.writestr("P-1/", b"")
        archive.writestr("P-1/BinaryData/", b"")
        archive.writestr("P-1/BinaryData/a.dat", b"a")
        archive.writestr("P-1/Empty/", b"")
        archive.writestr("P-1/0.xml", b"<x/>")
    with zipfile.ZipFile(archive_file) as archive:
        project = ArchivePath(archive, "P-1/")
        assert project.is_dir()
        assert not project.is_file()
        assert sorted(child.name for child in project.iterdir()) == [
            "0.xml",
            "BinaryData",
            "Empty",
        ]
        binary_data = project.joinpath("BinaryData")
        assert binary_data.is_dir()
        assert not binary_data.is_file()
        assert [child.name for child in binary_data.iterdir()] == ["a.dat"]
        assert (binary_data / "a.dat").read_bytes() == b"a"
        empty = project.joinpath("Empty")
        assert empty.is_dir()
        assert list(empty.iterdir()) == []
        assert repr(empty) == "ArchivePath('P-1/Empty')"
        # exists() is not part of the Traversable protocol, only of ArchivePath
        assert empty.exists()
        assert binary_data.joinpath("a.dat").exists()
        assert not binary_data.joinpath("b.dat").exists()
        # the root of the archive
        assert ArchivePath(archive).is_dir()
        assert not ArchivePath(archive).is_file()
