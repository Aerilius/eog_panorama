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
    repository = types.ModuleType('gi.repository')
    for name, value in {
        'Gtk': types.SimpleNamespace(),
        'GObject': gobject,
        'Gio': types.SimpleNamespace(),
        'Eog': eog,
        'GExiv2': types.SimpleNamespace(Metadata=_FakeMetadata),
        'WebKit2': types.SimpleNamespace(WebView=type('WebView', (), {}))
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


class DetectionDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        _FakeMetadata.tags = {}

    def test_diagnostics_are_quiet_without_eog_debug_switch(self):
        output = io.StringIO()
        with patch.dict(PLUGIN.os.environ, {}, clear=True):
            with redirect_stdout(output):
                PLUGIN.PanoramaPlugin.log_detection_decision(
                    object(), False, 'missing GPano projection'
                )

        self.assertEqual(output.getvalue(), '')

    def test_eog_debug_logs_build_id_and_detection_reason(self):
        output = io.StringIO()
        with patch.dict(PLUGIN.os.environ, {'EOG_DEBUG': ''}, clear=True):
            with redirect_stdout(output):
                PLUGIN.PanoramaPlugin.log_detection_decision(
                    object(), True, 'supported equirectangular GPano metadata'
                )

        self.assertEqual(
            output.getvalue().strip(),
            '[eog-panorama] detection_build=detection-diagnostics-1 '
            'result=panorama reason=supported equirectangular GPano metadata'
        )

    def test_plugin_debug_logs_rejection_reason_for_selected_image(self):
        _FakeMetadata.tags = {'Xmp.GPano.UsePanoramaViewer': 'True'}
        plugin = PLUGIN.PanoramaPlugin.__new__(PLUGIN.PanoramaPlugin)
        plugin.hide_panorama = lambda: None
        plugin.panorama_viewer_loaded = False
        image = types.SimpleNamespace(
            get_uri_for_display=lambda: 'file:///tmp/image.jpg'
        )
        thumb_view = types.SimpleNamespace(
            get_first_selected_image=lambda: image
        )
        output = io.StringIO()

        with patch.dict(PLUGIN.os.environ, {'EOG_DEBUG_PLUGINS': ''}, clear=True):
            with redirect_stdout(output):
                plugin.on_selection_changed(thumb_view)

        self.assertIn('detection_build=detection-diagnostics-1', output.getvalue())
        self.assertIn('result=not-panorama reason=missing GPano projection', output.getvalue())


if __name__ == '__main__':
    unittest.main()
