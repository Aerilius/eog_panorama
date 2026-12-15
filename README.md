# A panorama plugin for displaying 360° photo sphere images in the 'Eye of Gnome' image viewer

<p align="center">
  <img alt="logo" src="https://cdn.rawgit.com/Aerilius/eog_panorama/master/eog_panorama/eog_panorama.svg?raw=true"/>
</p>

Panoramas are more and more popular no matter whether produced with tripod and 
professional cameras or by mobile apps. Describing [XMP-tags](https://www.adobe.com/products/xmp.html) have been 
standardized and web services 
(Google Photos, FB) automatically detect and display panoramas appropriately. 
In Eye of Gnome, a spherical projection would be smarter and more comfortable 
than displaying a panorama photo as a long horizontal strip.

<p align="center">
  <img alt="screenshot" src="https://cdn.rawgit.com/Aerilius/eog_panorama/master/screenshot.png?raw=true"/>
</p>

This is a proof of concept that would not have been possible without the help of the [**Photo Sphere Viewer**](http://photo-sphere-viewer.js.org/) javascript library by Jérémy Heleine and Damien Sorel.
Once GTK scene graph kit is more commonly available and easy to use, a native 
implementation could be realized or even included into Eye of Gnome.

## Requirements

- Eye of GNOME 3+, **Python 3**, GTK+ 3, WebKit2GTK, and GObject introspection bindings.
- Ubuntu 24.04 uses WebKit2GTK 4.1. Older distributions with WebKit2GTK 4.0 are also supported.

- Install the runtime dependencies on Ubuntu 24.04 with:

  ```sh
  sudo apt install eog python3-gi gir1.2-gtk-3.0 gir1.2-gexiv2-0.10 gir1.2-webkit2-4.1
  ```

- On older distributions, install the WebKit2GTK 4.0 introspection package instead of `gir1.2-webkit2-4.1`.

## Installation

1. Run `./install.sh` to copy the plugin into `~/.local/share/eog/plugins/` (or `$XDG_DATA_HOME/eog/plugins/` when `XDG_DATA_HOME` is set).

2. Open Eye of Gnome and activate the plugin in **Edit → Preferences → Plugins**

## Usage

While browsing images, panoramas with Photo Sphere metadata and untagged images within 0.6% of a 2:1 aspect ratio are detected automatically. This narrow tolerance includes `example2.jpg` (about 0.544% from 2:1) without using a broad aspect-ratio heuristic. Use **Panorama Mode** in the application menu or press **Ctrl+Alt+Shift+P** to toggle panorama mode for the selected image. This can disable automatic detection for an image or force panorama mode on for an image without panorama metadata.

Tagged GPano equirectangular and cylindrical projections are supported. Cylindrical images use their declared crop dimensions to map the image and limit vertical viewing; missing or unsupported projection metadata is not treated as cylindrical.

Detection decisions are logged to the console only when EOG debugging is enabled with `EOG_DEBUG` or `EOG_DEBUG_PLUGINS`. The messages include image dimensions, GPano/projection status, the ratio check, override state, and the decision reason. Logs include a diagnostic build ID (`auto-detect-0.6pct-1`); this identifies the diagnostic code and is not a release version.

If a tagged panorama is not displayed as a panorama, ensure that it has the required metadata:

1. Open **Image → Properties → Details**

2. In the "XMP other" section it should have `GPano:UsePanoramaViewer = True` and other GPano metadata.

Usually such metadata is added to photos taken by mobile phones in panorama mode or photos stitched with Hugin.

Note: Due to limitations of using a WebView, large panorama images can cause 
CPU load during loading and take several hundred MB memory.

## License

GPL v3.0

Copyright (C) 2017 - Andreas Eisenbarth
