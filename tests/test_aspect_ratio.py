import unittest

from eog_panorama.aspect_ratio import is_untagged_panorama_ratio


class UntaggedPanoramaAspectRatioTests(unittest.TestCase):
    def test_example2_dimensions_are_within_tolerance(self):
        self.assertTrue(is_untagged_panorama_ratio(6288, 3127))

    def test_five_percent_boundaries_are_inclusive(self):
        for dimensions in ((2100, 1000), (1900, 1000)):
            with self.subTest(dimensions=dimensions):
                self.assertTrue(is_untagged_panorama_ratio(*dimensions))

    def test_values_beyond_five_percent_are_rejected(self):
        for dimensions in ((2101, 1000), (1899, 1000)):
            with self.subTest(dimensions=dimensions):
                self.assertFalse(is_untagged_panorama_ratio(*dimensions))

    def test_non_positive_dimensions_are_rejected(self):
        for dimensions in ((0, 1000), (2000, 0), (-1, 1000), (2000, -1)):
            with self.subTest(dimensions=dimensions):
                self.assertFalse(is_untagged_panorama_ratio(*dimensions))


if __name__ == '__main__':
    unittest.main()
