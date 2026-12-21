import unittest
from decimal import Decimal

from tools.mcp_server.ci_server import _bounded_json_value


class BoundedMCPJSONResultTests(unittest.TestCase):
    def test_accepts_json_primitives_and_nested_containers(self):
        value = {
            "ok": True,
            "count": 3,
            "ratio": 1.25,
            "optional": None,
            "items": ["one", {"two": False}],
        }
        self.assertEqual(_bounded_json_value(value), value)

    def test_rejects_non_json_python_types(self):
        for value in (b"bytes", Decimal("1.25"), object()):
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(ValueError):
                    _bounded_json_value(value)

    def test_rejects_non_finite_floats(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    _bounded_json_value(value)

    def test_rejects_non_string_object_keys(self):
        with self.assertRaises(ValueError):
            _bounded_json_value({1: "not a JSON object key"})

    def test_rejects_excessive_nesting(self):
        value = {"a": {"b": {"c": "deep"}}}
        with self.assertRaises(ValueError):
            _bounded_json_value(value, max_depth=2)

    def test_rejects_excessive_node_count(self):
        with self.assertRaises(ValueError):
            _bounded_json_value([1, 2, 3], max_nodes=3)

    def test_rejects_oversized_strings_and_keys(self):
        with self.assertRaises(ValueError):
            _bounded_json_value({"value": "12345"}, max_string_chars=4)
        with self.assertRaises(ValueError):
            _bounded_json_value({"long-key": 1}, max_string_chars=4)

    def test_rejects_oversized_serialized_payload(self):
        with self.assertRaises(ValueError):
            _bounded_json_value({"value": "abcdefgh"}, max_serialized_bytes=8)

    def test_returns_detached_normalized_containers(self):
        original = {"nested": [1, {"value": "safe"}]}
        normalized = _bounded_json_value(original)
        self.assertEqual(normalized, original)
        self.assertIsNot(normalized, original)
        self.assertIsNot(normalized["nested"], original["nested"])


if __name__ == "__main__":
    unittest.main()
