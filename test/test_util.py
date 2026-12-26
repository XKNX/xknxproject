"""Test utilities."""

from __future__ import annotations

from typing import Any

import pytest

from xknxproject import util
from xknxproject.models import DPTType, ParameterInstanceRef


@pytest.mark.parametrize(
    ("dpt_string", "expected"),
    [
        ("DPT-1", {"main": 1, "sub": None}),
        ("DPT-1 DPST-1-1", {"main": 1, "sub": None}),
        ("DPT-7 DPST-7-1", {"main": 7, "sub": None}),
        ("DPST-5-1", {"main": 5, "sub": 1}),
        ("DPT-1 DPT-5", {"main": 1, "sub": None}),
        ("DPT-14 DPST-14-1", {"main": 14, "sub": None}),
        ("DPST-6-10", {"main": 6, "sub": 10}),
        ("Wrong", None),
        ("DPT-Wrong", None),
        ("DPST-1-Wrong", None),
        ("DPST-5", None),
        ([], None),
        (None, None),
    ],
)
def test_get_dpt_type(
    dpt_string: str | list[Any] | None, expected: dict[str, int | None] | None
) -> None:
    """Test parsing single DPT from ETS project."""
    assert util.get_dpt_type(dpt_string) == expected


@pytest.mark.parametrize(
    ("dpt_string", "expected"),
    [
        ("DPT-1", [{"main": 1, "sub": None}]),
        ("DPT-1 DPST-1-1", [{"main": 1, "sub": None}, {"main": 1, "sub": 1}]),
        ("DPT-7 DPST-7-1", [{"main": 7, "sub": None}, {"main": 7, "sub": 1}]),
        ("DPST-5-1", [{"main": 5, "sub": 1}]),
        ("DPT-1 DPT-5", [{"main": 1, "sub": None}, {"main": 5, "sub": None}]),
        ("DPT-14 DPST-14-1", [{"main": 14, "sub": None}, {"main": 14, "sub": 1}]),
        ("DPST-6-10", [{"main": 6, "sub": 10}]),
        ("Wrong", []),
        ("DPT-Wrong", []),
        ("DPST-1-Wrong", []),
        ("DPST-5", []),
        ([], []),
        (None, []),
    ],
)
def test_parse_dpt_types(
    dpt_string: str | list[Any] | None, expected: list[DPTType]
) -> None:
    """Test parsing list of DPT from ETS project."""
    assert util.parse_dpt_types(dpt_string) == expected


@pytest.mark.parametrize(
    ("text", "parameter", "expected"),
    [
        ("{{0}}", ParameterInstanceRef("id", "test"), "test"),
        ("{{0:default}}", ParameterInstanceRef("id", None), "default"),
        ("{{0:default}}", ParameterInstanceRef("id", "test"), "test"),
        ("{{0}}", None, ""),
        ("{{0:default}}", None, "default"),
        ("Hello {{0}}", ParameterInstanceRef("id", "test"), "Hello test"),
        ("Hi {{0:def}} again", ParameterInstanceRef("id", None), "Hi def again"),
        ("Hi{{0:default}}again", ParameterInstanceRef("id", "test"), "Hitestagain"),
        ("{{1}}", ParameterInstanceRef("id", "test"), "{{1}}"),
        ("{{XY}}:{{0}}{{ZZ}}", ParameterInstanceRef("id", "test"), "{{XY}}:test{{ZZ}}"),
        # a default holding a module argument without a literal value
        ("Hi {{0:ECG {{ECG_NO}}}}", None, "Hi ECG {{ECG_NO}}"),
        (
            "PB{{ChNoGr}}: {{0:Buttons {{ChNoGr}}}}",
            ParameterInstanceRef("id", "Heizung"),
            "PB{{ChNoGr}}: Heizung",
        ),
    ],
)
def test_text_parameter_template_replace(
    text: str, parameter: ParameterInstanceRef | None, expected: str
) -> None:
    """Test strip_module_instance."""
    assert util.text_parameter_template_replace(text, parameter) == expected


@pytest.mark.parametrize(
    ("text", "arguments", "expected"),
    [
        ("Channel {{ChNo}}", {"ChNo": "A"}, "Channel A"),
        # an argument nested in the default of the text parameter
        (
            "PB{{ChNoGr}}: {{0:Buttons {{ChNoGr}}}}",
            {"ChNoGr": "1"},
            "PB1: {{0:Buttons 1}}",
        ),
        ("{{0}} {{0:default}}", {"ChNo": "A"}, "{{0}} {{0:default}}"),
        # an argument without a literal value stays
        ("ECG {{ECG_NO}}", {"ChNo": "A"}, "ECG {{ECG_NO}}"),
        ("Channel A", {"ChNo": "B"}, "Channel A"),
    ],
)
def test_module_argument_replace(
    text: str, arguments: dict[str, str], expected: str
) -> None:
    """Test module_argument_replace."""
    assert util.module_argument_replace(text, arguments) == expected


@pytest.mark.parametrize(
    ("text", "instance_ref", "expected"),
    [
        ("Valve 1 ({{131:Name}}) - Input", "O-21_R-23", "Valve 1 (Bath) - Input"),
        ("Valve 1 ({{131}}) - Input", "O-21_R-23", "Valve 1 (Bath) - Input"),
        # an empty value and a parameter the project does not list show the default
        ("Valve 2 ({{139:Name}})", "O-21_R-23", "Valve 2 (Name)"),
        ("Valve 3 ({{140:Name}})", "O-21_R-23", "Valve 3 (Name)"),
        ("Channel A: {{140}}", "O-21_R-23", "Channel A: "),
        # the whole number has to match
        ("{{31:Name}}", "O-21_R-23", "Name"),
        # the parameter of the module instance goes before that of the application
        ("{{7:Name}}", "O-21_R-23", "Application"),
        ("{{7:Name}}", "MD-1_M-1_MI-1_O-2-0_R-1", "Module 1"),
        ("{{7:Name}}", "MD-1_M-2_MI-1_O-2-0_R-1", "Application"),
        ("{{131:Name}}", "MD-1_M-1_MI-1_O-2-0_R-1", "Bath"),
        # other placeholders stay
        ("{{0:default}} {{0}} {{ChNo}}", "O-21_R-23", "{{0:default}} {{0}} {{ChNo}}"),
    ],
)
def test_numbered_parameter_replace(
    text: str, instance_ref: str, expected: str
) -> None:
    """Test numbered_parameter_replace."""
    parameters = {
        ref_id: ParameterInstanceRef(ref_id, value)
        for ref_id, value in (
            ("M-0004_A-20D3-11-C67C_P-467_R-131", "Bath"),
            ("M-0004_A-20D3-11-C67C_P-468_R-139", ""),
            ("M-0004_A-20D3-11-C67C_MD-1_M-1_MI-1_P-1_R-7", "Module 1"),
            ("M-0004_A-20D3-11-C67C_UP-9_R-7", "Application"),
        )
    }
    assert (
        util.numbered_parameter_replace(text, instance_ref, "O", parameters) == expected
    )


@pytest.mark.parametrize(
    ("text", "search_id", "expected"),
    [
        ("CH-4", "CH", "CH-4"),
        ("MD-1_M-1_MI-1_CH-4", "CH", "MD-1_CH-4"),
        ("MD-4_M-15_MI-1_SM-1_M-1_MI-1-1-2_SM-1_O-3-1_R-2", "O", "MD-4_SM-1_O-3-1_R-2"),
    ],
)
def test_strip_module_instance(text: str, search_id: str, expected: str) -> None:
    """Test strip_module_instance."""
    assert util.strip_module_instance(text, search_id) == expected


@pytest.mark.parametrize(
    ("ref", "next_id", "expected"),
    [
        ("M-0083_A-0098-12-489B_MD-1_M-1_MI-1_P-43_R-87", "P", "MD-1_M-1_MI-1"),
        ("MD-1_M-1_MI-1_CH-4", "CH", "MD-1_M-1_MI-1"),
        (
            "MD-4_M-15_MI-1_SM-1_M-1_MI-1-1-2_SM-1_O-3-1_R-2",
            "O",
            "MD-4_M-15_MI-1_SM-1_M-1_MI-1-1-2_SM-1",
        ),
        ("M-00FA_A-A228-0A-A6C3_O-2002002_R-200200202", "O", ""),
        ("MD-1_M-1_MI-1_CH-4", "CH", "MD-1_M-1_MI-1"),
        ("CH-SOM03", "CH", ""),
    ],
)
def test_get_module_instance_part(ref: str, next_id: str, expected: str) -> None:
    """Test strip_module_instance."""
    assert util.get_module_instance_part(ref, next_id) == expected


@pytest.mark.parametrize(
    ("instance_ref", "instance_next_id", "text_parameter_ref_id", "expected"),
    [
        (
            "MD-2_M-17_MI-1_O-3-0_R-159",
            "O",
            "M-0083_A-00B0-32-0DFC_MD-2_P-23_R-1",
            "M-0083_A-00B0-32-0DFC_MD-2_M-17_MI-1_P-23_R-1",
        ),
        (
            "MD-2_M-6_MI-1_CH-1",
            "CH",
            "M-0083_A-013A-32-DCC1_MD-2_P-1_R-1",
            "M-0083_A-013A-32-DCC1_MD-2_M-6_MI-1_P-1_R-1",
        ),
        (
            "O-595_R-688",
            "O",
            "M-0004_A-20D3-11-EC49-O000A_P-875_R-2697",  # no module - return same string,
            "M-0004_A-20D3-11-EC49-O000A_P-875_R-2697",
        ),
        (
            "MD-5_M-2_MI-1_O-3-0_R-1",
            "O",
            "M-007C_A-0004-72-F374_MD-5_UP-3_R-3",  # UnionParameter
            "M-007C_A-0004-72-F374_MD-5_M-2_MI-1_UP-3_R-3",
        ),
    ],
)
def test_text_parameter_insert_module_instance(
    instance_ref: str, instance_next_id: str, text_parameter_ref_id: str, expected: str
) -> None:
    """Test strip_module_instance."""
    assert (
        util.text_parameter_insert_module_instance(
            instance_ref, instance_next_id, text_parameter_ref_id
        )
        == expected
    )


@pytest.mark.parametrize(
    ("semantics", "expected"),
    [
        ("knx:fb.417", ["417"]),
        (None, None),
        ("Wrong", None),
    ],
)
def test_semantics_functional_blocks(
    semantics: str | None, expected: list[str] | None
) -> None:
    """Test semantics functional blocks."""
    assert util.parse_semantics_functional_blocks(semantics) == expected


@pytest.mark.parametrize(
    ("semantics", "expected"),
    [
        ("knx:dpa.417.73", ["417.73"]),
        ("knx:dpa.800.51 knx:dpa.800.81", ["800.51", "800.81"]),
        (None, None),
        ("Wrong", None),
    ],
)
def test_semantics_dpas(semantics: str | None, expected: list[str] | None) -> None:
    """Test semantics dpas."""
    assert util.parse_semantics_dpas(semantics) == expected
