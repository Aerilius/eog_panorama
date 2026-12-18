import importlib.util
import sys
import types
import unittest
from pathlib import Path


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
        result = PLUGIN.PanoramaPlugin.get_pano_xmp(object(), 'example1.jpg')

        self.assertEqual(result['projection'], 'cylindrical')
        self.assertEqual(result['full_width'], 12519.0)
        self.assertEqual(result['cropped_height'], 2000.0)

    def test_cylindrical_projection_uses_viewer_when_enabled(self):
        self.assertTrue(PLUGIN.PanoramaPlugin.use_panorama_viewer(object(), 'image.jpg'))

        _FakeMetadata.tags['Xmp.GPano.UsePanoramaViewer'] = 'False'
        self.assertFalse(PLUGIN.PanoramaPlugin.use_panorama_viewer(object(), 'image.jpg'))

    def test_missing_or_unsupported_projection_is_not_reinterpreted(self):
        _FakeMetadata.tags.pop('Xmp.GPano.ProjectionType')
        self.assertEqual(
            PLUGIN.PanoramaPlugin.get_pano_xmp(object(), 'image.jpg'),
            {}
        )

        _FakeMetadata.tags['Xmp.GPano.ProjectionType'] = 'spherical'
        self.assertFalse(PLUGIN.PanoramaPlugin.use_panorama_viewer(object(), 'image.jpg'))

    def test_equirectangular_projection_remains_selected(self):
        _FakeMetadata.tags['Xmp.GPano.ProjectionType'] = 'equirectangular'
        result = PLUGIN.PanoramaPlugin.get_pano_xmp(object(), 'image.jpg')

        self.assertEqual(result['projection'], 'equirectangular')
        self.assertTrue(PLUGIN.PanoramaPlugin.use_panorama_viewer(object(), 'image.jpg'))

    def test_cylindrical_crop_reaching_a_pole_is_rejected(self):
        _FakeMetadata.tags['Xmp.GPano.CroppedAreaTopPixels'] = '0'

        with self.assertRaisesRegex(ValueError, 'reaches a pole'):
            PLUGIN.PanoramaPlugin.get_pano_xmp(object(), 'image.jpg')


if __name__ == '__main__':
    unittest.main()
