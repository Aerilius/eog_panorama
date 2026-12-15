import importlib.util
import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


class _FakeMetadata:
    tags = {}

    def __init__(self, _filepath):
        self.values = self.tags

    def has_tag(self, tag):
        return tag in self.values

    def get_tag_string(self, tag):
        return str(self.values[tag]) if tag in self.values else None


def _load_plugin():
    gobject = types.SimpleNamespace(
        Object=type('Object', (), {}),
        property=lambda **_kwargs: property()
    )
    eog = types.SimpleNamespace(
        Window=type('Window', (), {}),
        WindowActivatable=type('WindowActivatable', (), {})
    )
    webkit = types.SimpleNamespace(WebView=type('WebView', (), {}))
    repository = types.ModuleType('gi.repository')
    for name, value in {
        'Gtk': types.SimpleNamespace(),
        'GObject': gobject,
        'Gio': types.SimpleNamespace(),
        'GLib': types.SimpleNamespace(),
        'Eog': eog,
        'GdkPixbuf': types.SimpleNamespace(),
        'GExiv2': types.SimpleNamespace(Metadata=_FakeMetadata),
        'WebKit2': webkit
    }.items():
        setattr(repository, name, value)

    gi = types.ModuleType('gi')
    gi.require_version = lambda *_args: None
    gi.repository = repository
    sys.modules['gi'] = gi
    sys.modules['gi.repository'] = repository

    plugin_path = Path(__file__).parents[1] / 'eog_panorama' / 'eog_panorama.py'
    spec = importlib.util.spec_from_file_location('eog_panorama_test_plugin', plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    return plugin


PLUGIN = _load_plugin()


class ProjectionMetadataTests(unittest.TestCase):
    def setUp(self):
        _FakeMetadata.tags = {
            'Xmp.GPano.ProjectionType': 'cylindrical',
            'Xmp.GPano.UsePanoramaViewer': 'True',
            'Xmp.GPano.FullPanoWidthPixels': '12519',
            'Xmp.GPano.FullPanoHeightPixels': '6990',
            'Xmp.GPano.CroppedAreaImageWidthPixels': '12519',
            'Xmp.GPano.CroppedAreaImageHeightPixels': '2000',
            'Xmp.GPano.CroppedAreaLeftPixels': '0',
            'Xmp.GPano.CroppedAreaTopPixels': '2745'
        }

    def test_cylindrical_projection_is_retained_with_crop_metadata(self):
        diagnostics = {}
        result = PLUGIN.PanoramaPlugin.get_pano_xmp(
            object(), 'example1.jpg', diagnostics
        )

        self.assertEqual(result['projection'], 'cylindrical')
        self.assertEqual(result['full_width'], 12519.0)
        self.assertEqual(result['cropped_height'], 2000.0)
        self.assertTrue(diagnostics['gpano_metadata_present'])
        self.assertTrue(diagnostics['projection_tag_present'])
        self.assertEqual(diagnostics['projection'], 'cylindrical')

    def test_missing_or_unsupported_projection_is_not_reinterpreted(self):
        _FakeMetadata.tags.pop('Xmp.GPano.ProjectionType')
        diagnostics = {}
        self.assertEqual(
            PLUGIN.PanoramaPlugin.get_pano_xmp(
                object(), 'image.jpg', diagnostics
            ),
            {}
        )
        self.assertTrue(diagnostics['gpano_metadata_present'])
        self.assertFalse(diagnostics['projection_tag_present'])

        _FakeMetadata.tags['Xmp.GPano.ProjectionType'] = 'spherical'
        self.assertEqual(
            PLUGIN.PanoramaPlugin.get_pano_xmp(object(), 'image.jpg'),
            {}
        )

    def test_absent_gpano_metadata_is_reported_as_absent(self):
        _FakeMetadata.tags = {}
        diagnostics = {}

        self.assertIsNone(
            PLUGIN.PanoramaPlugin.get_pano_xmp(
                object(), 'image.jpg', diagnostics
            )
        )
        self.assertFalse(diagnostics['gpano_metadata_present'])
        self.assertFalse(diagnostics['projection_tag_present'])

    def test_equirectangular_projection_remains_selected(self):
        _FakeMetadata.tags['Xmp.GPano.ProjectionType'] = 'equirectangular'
        result = PLUGIN.PanoramaPlugin.get_pano_xmp(object(), 'image.jpg')

        self.assertEqual(result['projection'], 'equirectangular')

    def test_cylindrical_crop_reaching_a_pole_is_rejected(self):
        _FakeMetadata.tags['Xmp.GPano.CroppedAreaTopPixels'] = '0'

        with self.assertRaisesRegex(ValueError, 'reaches a pole'):
            PLUGIN.PanoramaPlugin.get_pano_xmp(object(), 'image.jpg')


class UntaggedDetectionTests(unittest.TestCase):
    def test_example2_dimensions_are_within_the_narrow_ratio_tolerance(self):
        self.assertTrue(PLUGIN.is_untagged_panorama_ratio(6288, 3127))

    def test_ratio_tolerance_is_five_percent_on_both_sides(self):
        for dimensions in ((20980, 10000), (21000, 10000), (19020, 10000), (19000, 10000)):
            with self.subTest(dimensions=dimensions):
                self.assertTrue(PLUGIN.is_untagged_panorama_ratio(*dimensions))
        for dimensions in ((21020, 10000), (18980, 10000)):
            with self.subTest(dimensions=dimensions):
                self.assertFalse(PLUGIN.is_untagged_panorama_ratio(*dimensions))

    def test_invalid_dimensions_are_never_auto_detected(self):
        for dimensions in ((0, 1000), (2000, 0), (-1, 1000), (2000, -1)):
            with self.subTest(dimensions=dimensions):
                self.assertFalse(PLUGIN.is_untagged_panorama_ratio(*dimensions))

    def test_example2_diagnostic_reports_the_auto_detection_decision(self):
        output = io.StringIO()
        with patch.dict(PLUGIN.os.environ, {'EOG_DEBUG_PLUGINS': ''}, clear=True):
            with redirect_stdout(output):
                PLUGIN.PanoramaPlugin.log_detection_decision(
                    object(),
                    (6288, 3127),
                    {
                        'gpano_metadata_present': False,
                        'projection_tag_present': False,
                        'projection': None
                    },
                    None,
                    True,
                    'untagged image is within 5% of 2:1'
                )

        log = output.getvalue()
        self.assertIn('diagnostic_build=auto-detect-5pct-2', log)
        self.assertIn('dimensions=6288x3127', log)
        self.assertIn('gpano_metadata=false projection_tag=false', log)
        self.assertIn('aspect_ratio=2.010873', log)
        self.assertIn('untagged_ratio_check=pass deviation=0.544% tolerance=5.000%', log)
        self.assertIn('override=auto result=panorama', log)

    def test_detection_diagnostics_are_quiet_without_eog_debug_enabled(self):
        output = io.StringIO()
        with patch.dict(PLUGIN.os.environ, {}, clear=True):
            with redirect_stdout(output):
                PLUGIN.PanoramaPlugin.log_detection_decision(
                    object(),
                    (6288, 3127),
                    {
                        'gpano_metadata_present': False,
                        'projection_tag_present': False,
                        'projection': None
                    },
                    None,
                    True,
                    'untagged image is within 5% of 2:1'
                )

        self.assertEqual(output.getvalue(), '')

    def test_eog_global_debug_switch_enables_plugin_diagnostics(self):
        with patch.dict(PLUGIN.os.environ, {'EOG_DEBUG': ''}, clear=True):
            self.assertTrue(PLUGIN.eog_debug_enabled())


if __name__ == '__main__':
    unittest.main()
