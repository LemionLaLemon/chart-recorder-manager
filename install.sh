#!/bin/sh
# Adds an app-menu entry for DX Recorder and fetches prboom.wad (the core's resource file).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/chart-recorder-manager.desktop" <<EOT
[Desktop Entry]
Type=Application
Name=Chart Recorder
Exec=$DIR/run.sh
Terminal=false
Categories=Utility;
StartupWMClass=dx-recorder
EOT
echo "Desktop entry installed."
if [ ! -f "$DIR/doom/prboom.wad" ]; then
  mkdir -p "$DIR/doom"
  curl -fsSL -o "$DIR/doom/prboom.wad" https://github.com/libretro/libretro-prboom/raw/master/prboom.wad
  echo "Fetched doom/prboom.wad"
fi
echo "Put your own DOOM1.WAD (or doom.wad / doom2.wad) in $DIR/doom/ to enable the Doom easter egg."
