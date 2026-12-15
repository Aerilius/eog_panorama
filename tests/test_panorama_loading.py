import sys
import types
import unittest
from unittest.mock import Mock


class FakeWebView:
    def __init__(self):
        self.scripts = []

    def set_settings(self, settings):
        pass

    def set_hexpand(self, value):
        pass

    def set_vexpand(self, value):
        pass

    def load_uri(self, uri):
        pass

    def connect(self, *args):
        pass

    def get_context(self):
        return types.SimpleNamespace(register_uri_scheme=lambda *args: None)

    def run_javascript(self, script):
        self.scripts.append(script)

    def get_scale_factor(self):
        return 1


class FakeRequest:
    def __init__(self, uri):
        self.uri = uri

    def get_uri(self):
        return self.uri

    def finish(self, *args):
        pass


def install_gi_stubs():
    repository = types.ModuleType("gi.repository")
    repository.Gtk = types.SimpleNamespace()
    repository.GObject = types.SimpleNamespace(
        Object=type("Object", (), {"__init__": lambda self: None}),
        property=lambda **kwargs: property(),
    )
    repository.Gio = types.SimpleNamespace(
        MemoryInputStream=types.SimpleNamespace(new_from_data=lambda *args: None)
    )
    repository.GExiv2 = types.SimpleNamespace()
    repository.Eog = types.SimpleNamespace(
        Window=type("Window", (), {}),
        WindowActivatable=type("WindowActivatable", (), {}),
        StartupFlags=types.SimpleNamespace(SINGLE_WINDOW=0),
        Application=types.SimpleNamespace(get_instance=lambda: None),
    )
    repository.WebKit2 = types.SimpleNamespace(
        WebView=FakeWebView,
        Settings=lambda: types.SimpleNamespace(set_property=lambda *args: None),
        PolicyDecisionType=types.SimpleNamespace(NAVIGATION_ACTION=0),
    )
    gi = types.ModuleType("gi")
    gi.require_version = lambda *args: None
    gi.repository = repository
    sys.modules["gi"] = gi
    sys.modules["gi.repository"] = repository


install_gi_stubs()
from eog_panorama.eog_panorama import PanoramaPlugin, PanoramaViewer


class FakeImage:
    def __init__(self, path):
        self.path = path

    def get_uri_for_display(self):
        return "file://" + self.path


class FakeThumbView:
    def __init__(self, image):
        self.image = image

    def get_first_selected_image(self):
        return self.image


class FakePanoramaView:
    def __init__(self):
        self.requests = []

    def load_image(self, image, metadata, callback=None):
        self.requests.append((image, metadata, callback))


def make_plugin():
    plugin = PanoramaPlugin.__new__(PanoramaPlugin)
    plugin.selection_request_id = 0
    plugin.panorama_viewer_loaded = True
    plugin.panorama_viewer_active = False
    plugin.panorama_view = FakePanoramaView()
    plugin.use_panorama_viewer = lambda path: path.endswith(".pano")
    plugin.get_pano_xmp = lambda path: {}
    plugin.image_to_base64 = lambda path: "data:image/jpeg;base64,image"
    plugin.show_panorama = Mock()
    return plugin


class PanoramaLoadingTests(unittest.TestCase):
    def test_stale_panorama_completion_does_not_replace_selected_image(self):
        plugin = make_plugin()
        plugin.on_selection_changed(FakeThumbView(FakeImage("/first.pano")))
        stale_callback = plugin.panorama_view.requests[-1][2]

        plugin.on_selection_changed(FakeThumbView(FakeImage("/next.jpg")))
        stale_callback()

        plugin.show_panorama.assert_not_called()

    def test_only_latest_panorama_completion_shows_viewer(self):
        plugin = make_plugin()
        plugin.on_selection_changed(FakeThumbView(FakeImage("/first.pano")))
        stale_callback = plugin.panorama_view.requests[-1][2]
        plugin.on_selection_changed(FakeThumbView(FakeImage("/second.pano")))
        current_callback = plugin.panorama_view.requests[-1][2]

        stale_callback()
        current_callback()

        plugin.show_panorama.assert_called_once_with()

    def test_webview_runs_only_the_latest_image_queued_before_ready(self):
        viewer = PanoramaViewer()
        first_callback = Mock()
        viewer.load_image("first", {}, first_callback)
        latest_callback = Mock()
        viewer.load_image("second", {}, latest_callback)

        viewer._uri_scheme_cb(FakeRequest("eogp://document_ready"))
        viewer._uri_scheme_cb(FakeRequest("eogp://show_panorama_completed/1"))
        viewer._uri_scheme_cb(FakeRequest("eogp://show_panorama_completed/2"))

        self.assertEqual(len(viewer.scripts), 3)
        self.assertIn("PSV.show_panorama('second', {}, 2);", viewer.scripts[-1])
        self.assertEqual(viewer.pending_on_completed_callbacks, {})
        first_callback.assert_not_called()
        latest_callback.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
