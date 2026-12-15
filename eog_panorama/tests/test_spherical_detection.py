import ast
from pathlib import Path
import unittest


SOURCE_PATH = Path(__file__).parents[1] / 'eog_panorama.py'
source_tree = ast.parse(SOURCE_PATH.read_text())
classifier_node = next(
    node for node in source_tree.body
    if isinstance(node, ast.FunctionDef)
    and node.name == 'is_probable_spherical_aspect_ratio'
)
namespace = {}
exec(compile(
    ast.Module(body=[classifier_node], type_ignores=[]),
    str(SOURCE_PATH),
    'exec'
), namespace)
is_probable_spherical_aspect_ratio = namespace['is_probable_spherical_aspect_ratio']


class SphericalAspectRatioTests(unittest.TestCase):
    def test_accepts_ratios_within_ten_percent_of_two_to_one(self):
        self.assertTrue(is_probable_spherical_aspect_ratio(1980, 1000))
        self.assertTrue(is_probable_spherical_aspect_ratio(2100, 1000))
        self.assertTrue(is_probable_spherical_aspect_ratio(1800, 1000))
        self.assertTrue(is_probable_spherical_aspect_ratio(2200, 1000))

    def test_rejects_ratios_outside_tolerance(self):
        self.assertFalse(is_probable_spherical_aspect_ratio(1799, 1000))
        self.assertFalse(is_probable_spherical_aspect_ratio(2201, 1000))
        self.assertFalse(is_probable_spherical_aspect_ratio(16, 9))

    def test_rejects_invalid_dimensions(self):
        self.assertFalse(is_probable_spherical_aspect_ratio(2000, 0))
        self.assertFalse(is_probable_spherical_aspect_ratio(0, 1000))
        self.assertFalse(is_probable_spherical_aspect_ratio(-2000, 1000))


if __name__ == '__main__':
    unittest.main()
