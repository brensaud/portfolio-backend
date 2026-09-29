"""The shared string-array reader accepts stored arrays, never arbitrary JSON."""

import pytest

from app.models.types import StringArray


@pytest.mark.parametrize(
    "stored,expected",
    [
        (None, []),
        (["Python", "React"], ["Python", "React"]),
        ('["Python"]', ["Python"]),
        ('{"wrong": "shape"}', []),
        ('[1, "Python"]', []),
        ('"not an array"', []),
        ("invalid json", []),
    ],
)
def test_string_array_result_shape(stored, expected):
    assert StringArray().process_result_value(stored, None) == expected
