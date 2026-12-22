"""Test parsing ETS projects."""

from __future__ import annotations

from collections.abc import Iterator
import json
import logging
from pathlib import Path
import re
import types
from typing import get_args, get_type_hints
import zipfile

import pytest

from xknxproject import XKNXProj
from xknxproject.models import KNXProject
from xknxproject.models.knxproject import (
    Channel,
    CommunicationObject,
    Device,
    DeviceCertificate,
    DeviceSecurity,
    Function,
    GroupAddress,
    GroupObjectTreeNode,
    GroupRange,
    ProjectInfo,
    Space,
    TextParameter,
    Trade,
)
from xknxproject.xml import XMLParser
from xknxproject.zip import extract

from . import RESOURCES_PATH, STUBS_PATH
from .conftest import assert_stub, copy_project_with_member

# imported by the refresh_stubs helper script - therefore a constant
PROJECT_FIXTURES = [
    ("xknx_test_project", "test", None),
    ("test_project-ets4", "test", "de-DE"),
    (
        "module-definition-test",
        None,
        "De",
    ),  # resolves to "de-DE" in parser for knx_master.xml
    (
        "testprojekt-ets6-functions",
        None,
        "De",
    ),  # resolves to "de-DE" in parser for knx_master.xml
    ("ets6_two_level", None, "de-DE"),
    ("ets6_free", None, "de-DE"),
    ("smart_linking", "test", "de-DE"),
]


@pytest.mark.parametrize(("file_stem", "password", "language"), PROJECT_FIXTURES)
def test_parse_project(file_stem: str, password: str, language: str) -> None:
    """Test parsing of various ETS projects (see pytest parameters)."""
    knxproj = XKNXProj(
        RESOURCES_PATH / f"{file_stem}.knxproj", password, language=language
    )
    project = knxproj.parse()
    assert_stub(project, f"{file_stem}.json")


@pytest.mark.parametrize("file_stem", [fixture[0] for fixture in PROJECT_FIXTURES])
def test_stub_keys_match_typed_dicts(file_stem: str) -> None:
    """
    Test the parsed structures carry exactly the keys their types declare.

    Comparing a parse against a stub cannot catch a key written under a name
    the type doesn't declare - both sides come from the parser. Type checking
    doesn't catch it either: a `# type: ignore` on any argument of a multi-line
    TypedDict call suppresses the extra-key error of the whole call. Readers of
    the declared name then silently get nothing.
    """
    with (STUBS_PATH / f"{file_stem}.json").open(encoding="utf-8") as stub_file:
        stub = json.load(stub_file)

    assert set(stub) == set(KNXProject.__annotations__)
    assert set(stub["info"]) == set(ProjectInfo.__annotations__)
    for section, model, nested_key in (
        ("communication_objects", CommunicationObject, None),
        ("devices", Device, None),
        ("group_addresses", GroupAddress, None),
        ("group_ranges", GroupRange, "group_ranges"),
        ("locations", Space, "spaces"),
        ("functions", Function, None),
    ):
        for item in _iter_items(stub[section], nested_key):
            assert set(item) == set(model.__annotations__), (
                f"`{section}` item does not match `{model.__name__}`"
            )
    for com_object in stub["communication_objects"].values():
        if (text_parameter := com_object["text_parameter"]) is not None:
            assert set(text_parameter) == set(TextParameter.__annotations__)
    for device in stub["devices"].values():
        if (security := device["security"]) is not None:
            assert set(security) == set(DeviceSecurity.__annotations__)
    for certificate in stub["device_certificates"].values():
        assert set(certificate) == set(DeviceCertificate.__annotations__)

    assert isinstance(stub["trades"], list)
    assert all(set(trade) == set(Trade.__annotations__) for trade in stub["trades"])
    for device in stub["devices"].values():
        for channel in device["channels"].values():
            assert set(channel) == set(Channel.__annotations__)
        for node in _iter_tree_nodes(device["group_object_tree"]):
            assert set(node) == set(GroupObjectTreeNode.__annotations__)


@pytest.mark.parametrize("file_stem", [fixture[0] for fixture in PROJECT_FIXTURES])
def test_stub_info_matches_its_types(file_stem: str) -> None:
    """
    Test the project info of a parse has the value types `ProjectInfo` declares.

    Consumers validate project data against these types. A project of schema
    version 11, for example, has no `Guid`.
    """
    with (STUBS_PATH / f"{file_stem}.json").open(encoding="utf-8") as stub_file:
        info = json.load(stub_file)["info"]

    for key, hint in get_type_hints(ProjectInfo).items():
        assert isinstance(info[key], _value_types(hint)), key


def _value_types(hint: type | types.UnionType) -> tuple[type, ...]:
    """Return the types a value of a simple type hint (eg. `str | None`) can have."""
    if isinstance(hint, types.UnionType):
        return get_args(hint)
    return (hint,)


def _iter_tree_nodes(nodes: list[dict]) -> Iterator[dict]:
    """Yield the nodes of a group object tree, descending into nested ones."""
    for node in nodes:
        yield node
        yield from _iter_tree_nodes(node["nodes"])


def test_device_security() -> None:
    """Test the KNX Secure data of devices and the device certificates are exported."""
    project = XKNXProj(RESOURCES_PATH / "xknx_test_project.knxproj", "test").parse()

    ip_secure_device = project["devices"]["1.1.0"]
    assert ip_secure_device["application"] == "M-0083_A-0139-22-F35B-O0072"
    assert ip_secure_device["security"] == DeviceSecurity(
        tool_key="1qyNXOniHEoF1EaeGm9O1Q==",
        loaded_tool_key=None,
        sequence_number=None,
        sequence_number_timestamp=None,
        device_authentication_code="authcode",
        device_management_password="test1234",
        bus_interface_passwords={
            "BI-0": " z(Y>_=0",
            "BI-1": "s86;7DI9",
            "BI-2": "%x8>_y_V",
            "BI-3": "B_FCoE<p",
            "BI-4": ':OvY_54"',
        },
    )
    assert [
        address
        for address, device in project["devices"].items()
        if device["security"] is not None
    ] == ["1.1.0", "1.1.7"]
    # certificates are keyed by serial number, like `Device.serial_number`
    assert ip_secure_device["serial_number"] == "AIN6QBMW"
    assert project["device_certificates"] == {
        "AIN6QBMW": DeviceCertificate(
            serial_number="AIN6QBMW", fdsk="1ybOU2AaRw1PlQXdrBc1AA=="
        )
    }


@pytest.mark.parametrize(
    ("file_stem", "password"),
    [("testprojekt-ets6", "test"), ("xknx_test_project_no_password", None)],
)
def test_device_security_of_protected_projects_only(
    file_stem: str, password: str | None
) -> None:
    """Test projects exported without a password hold no KNX Secure data."""
    project = XKNXProj(RESOURCES_PATH / f"{file_stem}.knxproj", password).parse()

    secure_devices = {
        address: device["security"]
        for address, device in project["devices"].items()
        if device["security"] is not None
    }
    if password is None:
        assert not secure_devices
    else:  # an ETS 6 project with AES encrypted project data
        assert secure_devices["1.1.0"]["device_management_password"] == (
            "inbetriebnahme"
        )
        assert secure_devices["1.1.0"]["bus_interface_passwords"]["BI-1"] == "tunnel1"
    assert project["device_certificates"] == {}


def _iter_items(section: dict, nested_key: str | None) -> Iterator[dict]:
    """Yield the items of a section, descending into nested ones."""
    for item in section.values():
        yield item
        if nested_key is not None:
            yield from _iter_items(item[nested_key], nested_key)


def _replace_once(content: bytes, pattern: bytes, replacement: bytes) -> bytes:
    """Replace a pattern that occurs exactly once."""
    changed, count = re.subn(pattern, replacement, content)
    assert count == 1, pattern
    return changed


def _with_text(
    application: bytes,
    element: str,
    identifier: str,
    text: str,
    german: str | None,
    attribute: str = "Text",
) -> bytes:
    """Set an attribute of a program element and, if given, of its German translation."""
    application = _replace_once(
        application,
        f'(<{element} Id="{identifier}" [^>]*?){attribute}="[^"]*"'.encode(),
        rf'\1{attribute}="{text}"'.encode(),
    )
    if german is None:
        return application
    return _replace_once(
        application,
        f'(<TranslationElement RefId="{identifier}">\\s*'
        f'<Translation AttributeName="{attribute}" )Text="[^"]*"'.encode(),
        rf'\1Text="{german}"'.encode(),
    )


def test_module_arguments_in_texts(tmp_path: Path) -> None:
    """Module arguments are replaced in a text template before its text parameter."""
    source = RESOURCES_PATH / "module-definition-test.knxproj"
    program = "M-0083/M-0083_A-013A-32-DCC1.xml"
    project_member = "P-0810/0.xml"
    with zipfile.ZipFile(source) as archive:
        application = archive.read(program)
        instances = archive.read(project_member)
    # an argument outside and one nested in the default of the text parameter
    application = _with_text(
        application,
        "ComObjectRef",
        "M-0083_A-013A-32-DCC1_MD-2_O-2-1_R-1",
        "Button {{ChNo}}: {{0:Button {{ChNo}}}}",
        "Taster {{ChNo}}: {{0:Taste {{ChNo}}}}",
    )
    application = _with_text(
        application,
        "Channel",
        "M-0083_A-013A-32-DCC1_MD-2_CH-1",
        "Channel {{ChNo}}: {{0:Channel {{ChNo}}}}",
        "Kanal {{ChNo}}: {{0:Kanal {{ChNo}}}}",
    )
    # name and function text of the object, from the program object and its reference
    application = _with_text(
        application,
        "ComObject",
        "M-0083_A-013A-32-DCC1_MD-2_O-2-1",
        "Value {{ChNo}}",
        None,
        attribute="Name",
    )
    application = _replace_once(
        application,
        rb'(<ComObjectRef Id="M-0083_A-013A-32-DCC1_MD-2_O-2-1_R-1" [^>]*?)( TextParameterRefId=)',
        rb'\1 FunctionText="Input {{ChNo}}"\2',
    )
    # device 1.1.1 takes the texts from the program; channel B keeps the default
    for removed in (
        '<ComObjectInstanceRef RefId="MD-2_M-1_MI-1_O-2-1_R-1" Text="Kanal A: Wohnzimmer"',
        '<ComObjectInstanceRef RefId="MD-2_M-2_MI-1_O-2-1_R-1" Text="Kanal B: Küche"',
        '<Node Type="Channel" RefId="MD-2_M-1_MI-1_CH-1" Text="Kanal {{ChNo}}: Wohnzimmer"',
        '<Node Type="Channel" RefId="MD-2_M-2_MI-1_CH-1" Text="Kanal {{ChNo}}: Küche"',
    ):
        instances = _replace_once(
            instances,
            re.escape(removed.encode()),
            removed.rsplit(" Text=", maxsplit=1)[0].encode(),
        )
    instances = _replace_once(
        instances,
        rb'\s*<ParameterInstanceRef RefId="M-0083_A-013A-32-DCC1_MD-2_M-2_MI-1_P-1_R-1"'
        rb' Value="[^"]*" />',
        b"",
    )
    modified = copy_project_with_member(
        source, tmp_path / "program.knxproj", program, application
    )
    modified = copy_project_with_member(
        modified, tmp_path / "texts.knxproj", project_member, instances
    )
    project = XKNXProj(modified, language="De").parse()

    objects = project["communication_objects"]
    assert objects["1.1.1/MD-2_M-1_MI-1_O-2-1_R-1"]["text"] == "Taster A: Wohnzimmer"
    assert objects["1.1.1/MD-2_M-2_MI-1_O-2-1_R-1"]["text"] == "Taster B: Taste B"
    for module, channel in (("M-1", "A"), ("M-2", "B")):
        communication_object = objects[f"1.1.1/MD-2_{module}_MI-1_O-2-1_R-1"]
        assert communication_object["name"] == f"Value {channel}"
        assert communication_object["function_text"] == f"Input {channel}"
    # an instance text of the project stays
    assert objects["1.1.1/MD-2_M-1_MI-1_O-2-2_R-3"]["text"] == "Kanal A: Wohnzimmer"
    channels = project["devices"]["1.1.1"]["channels"]
    assert channels["MD-2_M-1_MI-1_CH-1"]["name"] == "Kanal A: Wohnzimmer"
    assert channels["MD-2_M-2_MI-1_CH-1"]["name"] == "Kanal B: Kanal B"
    assert objects["1.1.1/MD-2_M-1_MI-1_O-2-1_R-1"]["text_parameter"] == {
        "identifier": "MD-2_M-1_MI-1_P-1_R-1",
        "value": "Wohnzimmer",
    }
    assert objects["1.1.1/MD-2_M-2_MI-1_O-2-1_R-1"]["text_parameter"] == {
        "identifier": "MD-2_M-2_MI-1_P-1_R-1",
        "value": None,
    }
    # named for an instance text of the project as well
    assert objects["1.1.1/MD-2_M-1_MI-1_O-2-2_R-3"]["text_parameter"] == {
        "identifier": "MD-2_M-1_MI-1_P-1_R-1",
        "value": "Wohnzimmer",
    }
    assert objects["1.1.1/O-334_R-21"]["text_parameter"] is None


@pytest.mark.parametrize(
    ("attributes", "log_level"),
    [
        # changed flags of the object are kept - without links
        (b'TransmitFlag="Enabled" ReadOnInitFlag="Enabled"', logging.DEBUG),
        # links of the object are kept
        (b'Text="Kanal C: Bad" Links="GA-1"', logging.WARNING),
    ],
)
def test_object_of_a_removed_module_instance(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    attributes: bytes,
    log_level: int,
) -> None:
    """A leftover object of a module instance the device no longer has is skipped."""
    source = RESOURCES_PATH / "module-definition-test.knxproj"
    project_member = "P-0810/0.xml"
    with zipfile.ZipFile(source) as archive:
        instances = archive.read(project_member)
    # device 1.1.1 has no module instance "MD-2_M-3_MI-1": ETS removed it, but
    # kept one of its objects
    instances = _replace_once(
        instances,
        rb'(<ComObjectInstanceRef RefId="O-334_R-21" Links="GA-3" />)',
        rb'\1<ComObjectInstanceRef RefId="MD-2_M-3_MI-1_O-2-2_R-3" '
        + attributes
        + b" />",
    )
    modified = copy_project_with_member(
        source, tmp_path / "leftover.knxproj", project_member, instances
    )
    with (
        caplog.at_level(logging.DEBUG, logger="xknxproject.log"),
        extract(modified) as contents,
    ):
        parser = XMLParser(contents)
        parser.parse("De")
    assert [
        record.levelno
        for record in caplog.records
        if "MD-2_M-3_MI-1_O-2-2_R-3" in record.getMessage()
    ] == [log_level]
    device = next(
        device for device in parser.devices if device.individual_address == "1.1.1"
    )
    instance_ref_ids = {instance.ref_id for instance in device.com_object_instance_refs}
    assert "MD-2_M-3_MI-1_O-2-2_R-3" not in instance_ref_ids
    # a link-less object of a module instance the device has is kept
    assert "MD-2_M-1_MI-1_O-2-9_R-4" in instance_ref_ids
    # the project parses as if the leftover was not there
    assert_stub(
        XKNXProj(modified, language="De").parse(), "module-definition-test.json"
    )


def test_text_parameters_of_a_program_without_channels(tmp_path: Path) -> None:
    """Objects sharing a text parameter carry the same parameter id."""
    source = RESOURCES_PATH / "xknx_test_project.knxproj"
    application_id = "M-0002_A-A066-14-550B"
    program = f"M-0002/{application_id}.xml"
    with zipfile.ZipFile(source) as archive:
        application = archive.read(program)
    for ref, parameter in (
        ("O-40_R-1433", "P-901_R-901"),
        ("O-41_R-1434", "P-901_R-901"),
        ("O-70_R-1505", "P-902_R-902"),
        ("O-71_R-1506", "P-902_R-902"),
    ):
        application = _replace_once(
            application,
            f'<ComObjectRef Id="{application_id}_{ref}"'.encode(),
            f'<ComObjectRef Id="{application_id}_{ref}" '
            f'TextParameterRefId="{application_id}_{parameter}"'.encode(),
        )
    modified = copy_project_with_member(
        source, tmp_path / "channel_less.knxproj", program, application
    )
    project = XKNXProj(modified, "test").parse()
    assert project["devices"]["1.1.5"]["channels"] == {}
    parameters = {
        object_id: com_object["text_parameter"]
        for object_id, com_object in project["communication_objects"].items()
        if com_object["device_address"] == "1.1.5"
    }
    assert parameters == {
        "1.1.5/O-40_R-1433": {"identifier": "P-901_R-901", "value": None},
        "1.1.5/O-41_R-1434": {"identifier": "P-901_R-901", "value": None},
        "1.1.5/O-70_R-1505": {"identifier": "P-902_R-902", "value": None},
        "1.1.5/O-71_R-1506": {"identifier": "P-902_R-902", "value": None},
        "1.1.5/O-100_R-1577": None,
        "1.1.5/O-101_R-1578": None,
        "1.1.5/O-4_R-1417": None,
    }
