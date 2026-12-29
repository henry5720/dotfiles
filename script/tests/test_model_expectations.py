"""expected-model helper 的合法鏈頭與明確錯誤,不依賴目前模型清單。"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_expectations import model_head


class ModelHeadTest(unittest.TestCase):
    def test_supported_shapes_return_first_id_without_changing_input(self):
        cases = ["fixture/main", ["fixture/main", "fixture/fallback"],
                 {"id": "fixture/main"}, {"id": "fixture/main", "variant": "high"},
                 [{"id": "fixture/main", "variant": "high"}, "fixture/fallback"],
                 [[[{"id": "fixture/main", "variant": "high"}], "fixture/other"]]]
        for model in cases:
            with self.subTest(model=model):
                before = copy.deepcopy(model)
                self.assertEqual(model_head(model), "fixture/main")
                self.assertEqual(model, before)

    def test_invalid_shapes_raise_value_error_with_model_path(self):
        cases = [None, 1, True, (), "", "  ", [], [[]], {}, {"variant": "high"},
                 {"id": None}, {"id": 1}, {"id": []}, {"id": {}}, {"id": ""},
                 {"id": "fixture/main", "variant": 1}]
        for model in cases:
            with self.subTest(model=model):
                with self.assertRaisesRegex(ValueError, "model"):
                    model_head(model)

    def test_error_identifies_invalid_path(self):
        cases = [([[{"id": False}]], r"model\[0\]\[0\]\.id"),
                 ({"variant": "high"}, r"model:.*id"),
                 ({"id": "fixture/main", "variant": 1}, r"model\.variant")]
        for model, message in cases:
            with self.subTest(model=model):
                with self.assertRaisesRegex(ValueError, message):
                    model_head(model)

    def test_cyclic_non_json_list_is_rejected_instead_of_looping(self):
        model = []
        model.append(model)
        with self.assertRaisesRegex(ValueError, "循環"):
            model_head(model)
