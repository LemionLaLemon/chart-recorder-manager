#!/bin/sh
# Native Qt recorder. Window class: dx-recorder (floating via hyprland rule).
exec python3 "$(dirname "$(readlink -f "$0")")/app/recorder.py" "$@"
