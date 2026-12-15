#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# Approach:
# - Listen for image load event and check the XMP tag GPano:UsePanoramaViewer
#   https://developers.google.com/streetview/spherical-metadata
#   - GExiv2 (in default Ubuntu install, but may not be robust enough to inconsistent/duplicate XMP tags)
#   - ExifTool (not in default install)
# - If it is a panorama, replace 2D image display by 360° display
#   Create a sphere and project the photo according to XMP GPano tags.
#   - OpenGL:              python-gtklext (not maintained and not in repos), 
#                          python-opengl (too low-level), shortcrust
#   - GTK scene graph kit: not yet completed and included in common distributions
#   - JavaScript/WebGL:    PhotoSphereViewer.js
# - Interactivity (drag to rotate around z-axis and tilt; scroll to zoom)



import gi, json, math, os, urllib.parse
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GObject, Gio, GLib, Eog, GdkPixbuf

# EXIF/XMP metadata
gi.require_version('GExiv2', '0.10')
from gi.repository import GExiv2

# Webview for WebGL panorama viewer
try:
    gi.require_version('WebKit2', '4.1')
except ValueError:
    gi.require_version('WebKit2', '4.0')
from gi.repository import WebKit2

# Encoding image in data uris.
import base64


DIAGNOSTIC_BUILD_ID = 'auto-detect-5pct-2'
UNTAGGED_PANORAMA_RATIO_TOLERANCE = 0.05


def is_untagged_panorama_ratio(width, height):
    """Return whether positive image dimensions are within 5% of a 2:1 ratio."""
    if width <= 0 or height <= 0:
        return False
    return abs(width - 2 * height) / (2 * height) <= UNTAGGED_PANORAMA_RATIO_TOLERANCE


def eog_debug_enabled():
    """Match EOG's environment switches for all and plugin-specific debugging."""
    return 'EOG_DEBUG' in os.environ or 'EOG_DEBUG_PLUGINS' in os.environ


class PanoramaPlugin(GObject.Object, Eog.WindowActivatable):
    # Override EogWindowActivatable's window property
    # This is the EogWindow this plugin instance has been activated for
    window = GObject.property(type=Eog.Window)



    def __init__(self):
        GObject.Object.__init__(self)
        
        self.panorama_viewer_loaded = False
        self.panorama_viewer_ready = False
        self.panorama_viewer_active = False
        self.container = None
        self.image_view = None
        self.panorama_view = None
        self.thumb_view = None
        self.selection_change_handler = None
        self.window_prepared_handler = None
        self.initial_check_id = None
        self.zoom_changed_handler = None
        self.zoom_mode_handler = None
        self.last_eog_zoom = None
        self.panorama_overrides = {}
        self.panorama_action = None
        self.panorama_menu = None
        self.application = None
        self.panorama_accels = None



    # Eye-of-Gnome API methods



    def do_activate(self):
        """The plugin has been activated (on app start or through checkbox in preferences), set it up."""
        self.add_panorama_action()
        # For tracking selected image.
        self.thumb_view = self.window.get_thumb_view()
        self.selection_change_handler = self.thumb_view.connect('selection-changed', self.on_selection_changed)
        self.window_prepared_handler = self.window.connect('prepared', self.on_window_prepared)
        self.initial_check_id = GLib.idle_add(self.on_initial_check)
        # Initialization of panorama viewer:
        #    Since it takes significant amount of memory, we load it only 
        #    once we encounter a panorama image (see on_selection_changed).
        #self.load_panorama_viewer()



    def do_deactivate(self):
        """The plugin has been deactivated, clean everything up."""
        # Remove all modifications and added widgets from the UI scene graph.
        # (In this implementation same as when hiding the panorama.)
        self.hide_panorama()
        # Unregister event handlers.
        self.thumb_view.disconnect(self.selection_change_handler)
        self.selection_change_handler = None
        if self.window_prepared_handler is not None:
            self.window.disconnect(self.window_prepared_handler)
            self.window_prepared_handler = None
        if self.initial_check_id is not None:
            GLib.source_remove(self.initial_check_id)
            self.initial_check_id = None
        if self.zoom_changed_handler is not None:
            self.image_view.disconnect(self.zoom_changed_handler)
            self.zoom_changed_handler = None
        if self.zoom_mode_handler is not None:
            self.image_view.disconnect(self.zoom_mode_handler)
            self.zoom_mode_handler = None
        self.remove_panorama_action()
        self.panorama_overrides.clear()
        # Release resources.
        self.panorama_view = None
        self.panorama_viewer_active = False
        self.panorama_viewer_loaded = False
        self.panorama_viewer_ready = False


    def on_selection_changed(self, thumb_view):
        """An image has been selected."""
        # Use the reference of thumb_view passed as parameter, not self.thumb_view (did cause errors).
        current_image = thumb_view.get_first_selected_image() # may be None
        if not current_image:
            if self.panorama_action is not None:
                self.panorama_action.set_enabled(False)
                self.panorama_action.set_state(GLib.Variant.new_boolean(False))
            self.hide_panorama()
            return

        # Get file path
        uri = current_image.get_uri_for_display()
        if self.panorama_action is not None:
            self.panorama_action.set_enabled(True)
        filepath = Gio.File.new_for_uri(uri).get_path()
        if not filepath:
            if self.panorama_action is not None:
                self.panorama_action.set_state(GLib.Variant.new_boolean(False))
            self.hide_panorama()
            return

        diagnostics = {
            'gpano_metadata_present': None,
            'projection_tag_present': None,
            'projection': None
        }
        dimensions = None
        override = self.panorama_overrides.get(uri)
        decision_logged = False
        try:
            # If it is a panorama, switch to panorama viewer.
            # Read panorama metadata, or use the full image when forced without usable metadata.
            dimensions = self.get_image_dimensions(filepath)
            if override is False:
                metadata = None
                reason = 'disabled by per-image override'
            else:
                metadata = self.get_pano_xmp(filepath, diagnostics)
                if override is True and not metadata:
                    metadata = self.get_full_frame_pano_metadata(filepath, dimensions)
                    reason = (
                        'forced by per-image override'
                        if metadata else 'force-on override, but image dimensions are invalid'
                    )
                elif metadata is None:
                    if dimensions and is_untagged_panorama_ratio(*dimensions):
                        metadata = self.get_full_frame_pano_metadata(filepath, dimensions)
                        reason = (
                            'untagged image is within 5% of 2:1'
                            if metadata else 'image dimensions are invalid'
                        )
                    else:
                        metadata = None
                        reason = (
                            'invalid image dimensions'
                            if not dimensions or min(dimensions) <= 0
                            else 'untagged image is outside the 5% 2:1 tolerance'
                        )
                elif metadata:
                    reason = 'supported GPano projection metadata'
                else:
                    reason = 'GPano metadata is unsupported or disables panorama viewing'

            self.log_detection_decision(
                dimensions, diagnostics, override, bool(metadata), reason
            )
            decision_logged = True

            if self.panorama_action is not None:
                self.panorama_action.set_state(GLib.Variant.new_boolean(bool(metadata)))

            if metadata:
                # Lazy loading: Create panorama_viewer only when a panorama is encountered.
                # TODO: maybe unload it again after a certain amount of non-panorama images.
                if not self.panorama_viewer_loaded:
                    self.load_panorama_viewer(self.on_panorama_viewer_loaded)
                elif self.panorama_viewer_ready:
                    # I tried passing just the image file path, but cross-site-scripting
                    # restrictions do not allow local file:// access.
                    # Solutions: simple server or data uri.
                    image = self.image_to_base64(filepath)
                    # 1. Load the image into the panorama viewer.
                    # 2. When finished, make it visible.
                    self.panorama_view.load_image(image, metadata, self.show_panorama)
            else:
                # It is a normal image.
                self.hide_panorama()
                # Release resources in the panorama viewer by loading an empty/none image
                if self.panorama_viewer_ready:
                    empty_image = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVQI12NgAAIAAAUAAeImBZsAAAAASUVORK5CYII='
                    self.panorama_view.load_image(empty_image, {})
        except Exception as error:
            if not decision_logged:
                self.log_detection_decision(
                    dimensions, diagnostics, override, False,
                    'detection failed: %s' % error
                )
            print(error)
            # Fallback to display as normal image.
            if self.panorama_action is not None:
                self.panorama_action.set_state(GLib.Variant.new_boolean(False))
            self.hide_panorama()


    def on_window_prepared(self, window):
        self.on_selection_changed(self.thumb_view)


    def on_initial_check(self):
        self.initial_check_id = None
        self.on_selection_changed(self.thumb_view)
        return GLib.SOURCE_REMOVE


    def on_panorama_viewer_loaded(self):
        if not self.panorama_viewer_loaded:
            return
        self.panorama_viewer_ready = True
        self.on_selection_changed(self.thumb_view)



    # Helper methods



    def add_panorama_action(self):
        self.panorama_action = Gio.SimpleAction.new_stateful(
            'toggle-panorama',
            None,
            GLib.Variant.new_boolean(False)
        )
        self.panorama_action.connect('activate', self.on_toggle_panorama)
        self.window.add_action(self.panorama_action)

        self.panorama_menu = self.window.get_gear_menu_section('plugins-section')
        if self.panorama_menu is not None:
            self.panorama_menu.append('_Panorama Mode', 'win.toggle-panorama')

        self.application = self.window.get_application()
        if self.application is not None:
            self.panorama_accels = self.application.get_accels_for_action('win.toggle-panorama')
            self.application.set_accels_for_action(
                'win.toggle-panorama',
                ['<Primary><Alt><Shift>p']
            )


    def remove_panorama_action(self):
        if self.panorama_menu is not None:
            action_type = GLib.VariantType.new('s')
            for index in range(self.panorama_menu.get_n_items()):
                action = self.panorama_menu.get_item_attribute_value(
                    index,
                    'action',
                    action_type
                )
                if action is not None and action.get_string() == 'win.toggle-panorama':
                    self.panorama_menu.remove(index)
                    break
            self.panorama_menu = None

        if self.application is not None:
            self.application.set_accels_for_action(
                'win.toggle-panorama',
                self.panorama_accels or []
            )
            self.application = None
            self.panorama_accels = None

        if self.panorama_action is not None:
            self.window.remove_action('toggle-panorama')
            self.panorama_action = None


    def on_toggle_panorama(self, action, parameter):
        current_image = self.thumb_view.get_first_selected_image()
        if not current_image:
            return

        uri = current_image.get_uri_for_display()
        self.panorama_overrides[uri] = not action.get_state().get_boolean()
        self.on_selection_changed(self.thumb_view)

    def get_image_dimensions(self, filepath):
        image_info = GdkPixbuf.Pixbuf.get_file_info(filepath)
        if not image_info:
            return None
        _, width, height = image_info
        return width, height


    def log_detection_decision(self, dimensions, diagnostics, override, detected, reason):
        if not eog_debug_enabled():
            return

        if dimensions:
            width, height = dimensions
            if width > 0 and height > 0:
                ratio = width / height
                deviation = abs(width - 2 * height) / (2 * height)
                aspect_ratio = '%.6f' % ratio
                ratio_check = 'pass' if deviation <= UNTAGGED_PANORAMA_RATIO_TOLERANCE else 'fail'
                deviation_text = '%.3f%%' % (deviation * 100)
            else:
                aspect_ratio = 'invalid'
                ratio_check = 'invalid'
                deviation_text = 'n/a'
            dimensions_text = '%sx%s' % (width, height)
        else:
            dimensions_text = 'unavailable'
            aspect_ratio = 'unavailable'
            ratio_check = 'unavailable'
            deviation_text = 'n/a'

        override_text = {
            None: 'auto',
            True: 'force-on',
            False: 'force-off'
        }[override]
        gpano_present = diagnostics['gpano_metadata_present']
        projection_present = diagnostics['projection_tag_present']
        print(
            '[eog-panorama] diagnostic_build=%s detection dimensions=%s '
            'gpano_metadata=%s projection_tag=%s projection=%s aspect_ratio=%s '
            'untagged_ratio_check=%s deviation=%s tolerance=%.3f%% override=%s '
            'result=%s reason=%s' % (
                DIAGNOSTIC_BUILD_ID,
                dimensions_text,
                'not-checked' if gpano_present is None else str(gpano_present).lower(),
                'not-checked' if projection_present is None else str(projection_present).lower(),
                diagnostics['projection'] or 'none',
                aspect_ratio,
                ratio_check,
                deviation_text,
                UNTAGGED_PANORAMA_RATIO_TOLERANCE * 100,
                override_text,
                'panorama' if detected else 'not-panorama',
                reason
            )
        )


    def get_full_frame_pano_metadata(self, filepath, dimensions=None):
        dimensions = dimensions or self.get_image_dimensions(filepath)
        if not dimensions:
            return None

        width, height = dimensions
        if width <= 0 or height <= 0:
            return None

        return {
            'full_width': width,
            'full_height': height,
            'cropped_width': width,
            'cropped_height': height,
            'cropped_x': 0,
            'cropped_y': 0
        }


    def get_pano_xmp(self, filepath, diagnostics=None):
        """Read XMP panorama metadata of an image file.

        Args:
            filepath: an image file to read
        Returns:
            None if no recognized GPano tags are present, an empty dict if
            the projection is unsupported, otherwise the panorama metadata.
        """
        metadata = GExiv2.Metadata(filepath)
        # For tags see: http://www.exiv2.org/tags.html
        # and http://exiv2.org/tags-xmp-GPano.html
        tags_required = {
            'Xmp.GPano.FullPanoWidthPixels':          'full_width',
            'Xmp.GPano.FullPanoHeightPixels':         'full_height',
            'Xmp.GPano.CroppedAreaImageWidthPixels':  'cropped_width',
            'Xmp.GPano.CroppedAreaImageHeightPixels': 'cropped_height',
            'Xmp.GPano.CroppedAreaLeftPixels':        'cropped_x',
            'Xmp.GPano.CroppedAreaTopPixels':         'cropped_y'
        }
        tags_optional = {
            'Xmp.GPano.PoseHeadingDegrees':           'pose_heading',
            'Xmp.GPano.InitialHorizontalFOVDegrees':  'initial_h_fov',
            'Xmp.GPano.InitialViewHeadingDegrees':    'initial_heading',
            'Xmp.GPano.InitialViewPitchDegrees':      'initial_pitch',
            'Xmp.GPano.InitialViewRollDegrees':       'initial_roll'
        }
        tags_gpano = ('Xmp.GPano.ProjectionType', 'Xmp.GPano.UsePanoramaViewer')
        tags_gpano += tuple(tags_required) + tuple(tags_optional)
        gpano_metadata_present = any(metadata.has_tag(tag) for tag in tags_gpano)
        projection_tag_present = metadata.has_tag('Xmp.GPano.ProjectionType')
        projection = metadata.get_tag_string('Xmp.GPano.ProjectionType') \
            if projection_tag_present else None
        if diagnostics is not None:
            diagnostics.update({
                'gpano_metadata_present': gpano_metadata_present,
                'projection_tag_present': projection_tag_present,
                'projection': projection
            })
        if not gpano_metadata_present:
            return None

        if projection not in ('equirectangular', 'cylindrical') \
                or metadata.get_tag_string('Xmp.GPano.UsePanoramaViewer') == 'False':
            return {}

        result = {'projection': projection}
        for (tag, key) in tags_required.items():
            if metadata.has_tag(tag):
                result[key] = float(metadata.get_tag_string(tag))
            else:
                raise Exception("Required tag %s is missing, cannot use panorama viewer."%tag)
        for (tag, key) in tags_optional.items():
            if metadata.has_tag(tag):
                result[key] = float(metadata.get_tag_string(tag))

        if projection == 'cylindrical':
            dimensions = (
                result['full_width'],
                result['full_height'],
                result['cropped_width'],
                result['cropped_height'],
                result['cropped_x'],
                result['cropped_y']
            )
            invalid_crop = (
                not all(math.isfinite(value) for value in dimensions)
                or result['full_width'] <= 0
                or result['full_height'] <= 0
                or result['cropped_width'] <= 0
                or result['cropped_height'] <= 0
                or result['cropped_x'] < 0
                or result['cropped_y'] < 0
                or result['cropped_x'] + result['cropped_width'] > result['full_width']
                or result['cropped_y'] + result['cropped_height'] > result['full_height']
            )
            if invalid_crop:
                raise ValueError("Invalid cylindrical GPano crop dimensions.")
            if result['cropped_y'] == 0 or \
                    result['cropped_y'] + result['cropped_height'] == result['full_height']:
                raise ValueError("Cylindrical GPano crop reaches a pole.")

        return result



    def load_panorama_viewer(self, on_loaded_cb = None):
        """Initialize the panorama viewer widget.

        Args:
            on_loaded_cb: an optional callback function/lambda that is called 
                          after loading of the panorama widget completes.
        Note:
            Instantiation of the WebView is synchronous, but loading of html is asynchronous.
            For subsequently interacting with the document, pass a callback.
        """
        if not self.panorama_viewer_loaded:
            self.image_view = self.window.get_view()      # EogScrollView
            self.container = self.image_view.get_parent()
            self.last_eog_zoom = self.image_view.get_zoom()
            self.zoom_changed_handler = self.image_view.connect(
                'zoom_changed', self.on_image_view_zoom_changed)
            self.zoom_mode_handler = self.image_view.connect(
                'notify::zoom-mode', self.on_image_view_zoom_mode_changed)

            # Create the panorama widget.
            self.panorama_view = PanoramaViewer(on_loaded_cb)
            self.panorama_view.show()
            
            self.panorama_viewer_loaded = True


    def on_image_view_zoom_changed(self, image_view, zoom):
        previous_zoom = self.last_eog_zoom
        self.last_eog_zoom = zoom
        if self.panorama_viewer_active and previous_zoom and zoom > 0:
            self.panorama_view.zoom_by_factor(zoom / previous_zoom)


    def on_image_view_zoom_mode_changed(self, image_view, pspec):
        if (self.panorama_viewer_active and
                image_view.get_zoom_mode() == Eog.ZoomMode.SHRINK_TO_FIT):
            self.panorama_view.zoom_to_initial()



    def image_to_base64(self, filepath):
        """Read an image file and returm its content as base64 encoded string.

        Args:
            filepath: an image file to read
        Returns:
            a string of the base64 encoded image
        """
        with open(filepath, 'rb') as f:
            return 'data:' + self.get_image_mimetype(filepath) \
            + ';base64,' + base64.b64encode(f.read()).decode('ascii')



    def get_image_mimetype(self, filepath):
        ext = os.path.splitext(filepath)[1].lower()
        eog_mimetypes = {
            '.bmp':  'image/x-bmp',
            '.jpg':  'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.png':  'image/png',
            '.tif':  'image/tiff',
            '.tiff': 'image/tiff'
        }
        return eog_mimetypes[ext] if ext in eog_mimetypes else 'image/'+ext[1:]



    def show_panorama(self):
        """Show the panorama widget and hide the image viewer."""
        self.last_eog_zoom = self.image_view.get_zoom()
        if not self.panorama_viewer_active:
            # I tried adding both widgets to the container and just toggling their 
            # visibility or adding them into a Gtk.Stack, but in both cases the 
            # WebView did not receive mouse events. Replacing the widgets works.
            self.container.remove(self.image_view)
            self.container.add(self.panorama_view)
            self.panorama_viewer_active = True



    def hide_panorama(self):
        """Show the image viewer and hide the panorama widget."""
        if self.panorama_viewer_active:
            self.container.remove(self.panorama_view)
            self.container.add(self.image_view)
            self.panorama_viewer_active = False



class PanoramaViewer(WebKit2.WebView):
    
    
    
    #uri_panorama_viewer = 'file://' + os.path.join(self.plugin_info.get_data_dir(), 'eog_panorama.htm')
    uri_panorama_viewer = 'file://' + os.path.join(os.path.dirname(os.path.realpath(__file__)), 'eog_panorama.htm')
    custom_scheme = 'eogp' # This should not clash with the plugin path, otherwise it confuses WebKit.
    
    
    
    def __init__(self, on_loaded_cb = None):
        """Initialize the panorama viewer widget.

        Args:
            on_loaded_cb: an optional callback function/lambda that is called 
                          after loading of the panorama widget completes.
        """
        super(PanoramaViewer, self).__init__()
        # Callback for when loading of the WebView completed.
        self.on_loaded_cb = on_loaded_cb
        # Callback for when loading of an image completed.
        self.pending_on_completed_cb = None
        
        # Settings
        websettings = WebKit2.Settings()
        websettings.set_property('enable-webgl', True)
        websettings.set_property('enable-plugins', False)
        #websettings.set_property('enable-developer-extras', True) # TODO: Enable this when debugging.
        # Trying to work-around file access problems:
        #websettings.set_property('enable-xss-auditor', False) # Detailed error reporting for external script files is blocked by crossorigin policies, but this property seems not to enable it.
        #websettings.set_property('allow-file-access-from-file-url', True) # Not implemented :(
        self.set_settings(websettings)
        
        # Fill the parent widget.
        self.set_hexpand(True)
        self.set_vexpand(True)
        
        # Load the panorama viewer page.
        self.load_uri(self.uri_panorama_viewer)
        
        # Disable context menu.
        self.connect('context-menu', lambda *args: True)
        
        # Set up communication from webview document to python:
        context = self.get_context()
        context.register_uri_scheme(self.custom_scheme, self._uri_scheme_cb)
        
        # Detect navigation away from uri_panorama_viewer
        self.connect("decide-policy", self._on_decide_policy)
    
    
    
    def load_image(self, img_uri, metadata, on_completed_cb=None):
        """Load an image into the panorama viewer.

        Args:
            img_uri:         a data uri of an image file
            metadata:        a dict containing XMP panorama tags and values.
            on_completed_cb: an optional callback function/lambda that is called 
                             after loading of the image completes.
        """
        self.pending_on_completed_cb = on_completed_cb
        
        pano_data = json.dumps(metadata, allow_nan=False)
        script = "PSV.show_panorama('%s', %s);"%(img_uri, pano_data)
        self.run_javascript(script)


    def zoom_by_factor(self, factor):
        """Apply an EOG zoom change to the panorama viewer."""
        if factor > 0 and factor != 1:
            self.run_javascript("PSV.zoom_by_factor(%r);" % factor)


    def zoom_to_initial(self):
        """Restore the initial panorama zoom level."""
        self.run_javascript("PSV.zoom_to_initial();")
    
    
    
    def _on_decide_policy(self, webview, decision, decision_type):
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            navigation_request = decision.get_navigation_action().get_request()
            uri_string = navigation_request.get_uri()
            uri = urllib.parse.urlparse(uri_string)
            # Allow custom uri scheme.
            if uri.scheme == self.custom_scheme:
                pass # Pass over to uri scheme handler and _uri_scheme_cb
            else:
                # Disallow any other uri except panorama viewer page.
                if uri_string != self.uri_panorama_viewer:
                    decision.ignore()
                    # Redirect file uris to be opened by the application.
                    # Not elegant to execute this in PanoramaViewer class,
                    # better would be to let event bubble up and let eog act on it.
                    if uri.scheme == 'file':
                        app = Eog.Application.get_instance()
                        flags = Eog.StartupFlags.SINGLE_WINDOW # in same eog instance
                        app.open_uri_list([uri_string], 0, flags)
                    return True
        return False
    
    
    
    def _uri_scheme_cb(self, request):
        """Respond to a custom uri scheme request.

        Args:
            request: a WebKit2.URISchemeRequest
        """
        uri = urllib.parse.urlparse(request.get_uri())
        on_loaded_cb = None
        
        if uri.netloc == 'document_ready':
            # Call the callback.
            if self.on_loaded_cb:
                on_loaded_cb = self.on_loaded_cb
                self.on_loaded_cb = None
        
        elif uri.netloc == 'log':
            print('WebView log: '+urllib.parse.unquote(uri.path[1:]))
        
        elif uri.netloc == 'warn':
            print('WebView warn: '+urllib.parse.unquote(uri.path[1:]))
        
        elif uri.netloc == 'error':
            print('WebView error: '+urllib.parse.unquote(uri.path[1:]))
        
        elif uri.netloc == 'show_panorama_completed':
            # Call the callback.
            if self.pending_on_completed_cb:
                self.pending_on_completed_cb()
                self.pending_on_completed_cb = None
        # Finish the request with dummy data (we do not have a new page to load).
        # Otherwise, subsequent requests and also src='data:image...' will cause an error.
        request.finish(Gio.MemoryInputStream.new_from_data([0]), -1, None)
        if on_loaded_cb:
            GLib.idle_add(self._on_document_ready, on_loaded_cb)


    def _on_document_ready(self, on_loaded_cb):
        # Issue: Webkit2.WebView does not return correct JavaScript window.devicePixelRatio on hidpi devices.
        # Set the device pixel ratio from Gtk widget.
        self._set_device_pixel_ratio()
        on_loaded_cb()
        return GLib.SOURCE_REMOVE
    
    
    
    def _set_device_pixel_ratio(self):
        factor = self.get_scale_factor()
        self.run_javascript("window.devicePixelRatio = %s;"%factor)
        self.run_javascript("PhotoSphereViewer.SYSTEM.pixelRatio = %s;"%factor)
