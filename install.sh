#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
data_home=${XDG_DATA_HOME:-"$HOME/.local/share"}
plugin_dir=$data_home/eog/plugins

if [ ! -d "$script_dir/eog_panorama" ]; then
    printf 'Cannot find the eog_panorama plugin directory beside this script.\n' >&2
    exit 1
fi

mkdir -p "$plugin_dir"
cp -R "$script_dir/eog_panorama" "$plugin_dir/"
printf 'Installed EOG Panorama Viewer to %s/eog_panorama\n' "$plugin_dir"
