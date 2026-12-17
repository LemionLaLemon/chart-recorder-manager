# chart-recorder-manager

A native (Qt, no web) desktop chart recorder.
It plots **this machine's** CPU usage, RAM usage and CPU temperature as scrolling traces,
with soft keys, menus, V-window editor and CSV logging. The UI layout
comes from a Figma export of the original panel.

## Features

- Three live traces (CPU / RAM / temp) with arrow markers, time markers every 3 s
- **F1 STOP/RUN**, **F2 RECORD** (writes CSV), **F3 MENU** (SYS → RESET), **F4 VWINDOW**
  (edit XMIN / XMAX / page scale with the keypad), **F5/F6 ZOOM**, left/right **pan**
- Every key beeps (3422 Hz square, like the original)
- Window scales with its aspect ratio kept and is centred when fullscreen (F11)
- Recordings are saved to `~/Documents/recorder-logs/log-<timestamp>.csv`
- Easter egg: an embedded Doom (see below)

## Install (Linux)

Requirements: Python 3.10+, `PySide6`, `psutil`.

```sh
# Arch
sudo pacman -S pyside6 python-psutil
# or: pip install PySide6 psutil

git clone https://github.com/LemionLaLemon/chart-recorder-manager
cd chart-recorder-manager
./install.sh        # app-menu entry + fetches doom/prboom.wad
./run.sh
```

Optional: install the Inter font for a closer match to the original look; otherwise Noto Sans is used.

### Floating / other window managers

The window has a fixed size (set by the V-window "(PAGE) SCALE"), with the aspect ratio preserved.
Fixed-size windows are floated automatically by most tiling WMs (i3, sway, bspwm, awesome, Hyprland);
if yours doesn't, match on the class `dx-recorder`. **F11** lifts the size limit for fullscreen and
centres the UI with black bars. Set `RECORDER_RESIZABLE=1` to make the window freely resizable instead.
Tested only on Hyprland (Wayland); other WMs are untested.

### Hyprland

The window's class is `dx-recorder`. Example rule (Lua config):

```lua
hl.window_rule({
	name = "float-dx-recorder",
	match = { class = "^dx-recorder$" },
	float = true,
	center = true,
})
```

(Classic syntax: `windowrule = float, class:^(dx-recorder)$`.)

## Keys

Click the on-screen keys, or use the keyboard: **F1–F6**, arrow keys, digits, `.`, `-` (±),
**Enter** (Return), **Esc** (Cancel), **Backspace** (Back), **A** (Alter), **F11** fullscreen, **Q** quit.
The scale labels start at 0 / 50 / 100; **SYS → RESET** clears the graph.

## Doom easter egg (bring your own Doom)

Enter **up up down down left right left right F2 F1 Return** and Doom takes over the graph screen.

No game data is included. You need:

1. A libretro PrBoom core: `/usr/lib/libretro/prboom_libretro.so`
   (Arch AUR: `libretro-prboom-git`), or set `RECORDER_DOOM_CORE=/path/to/prboom_libretro.so`
2. `doom/prboom.wad`, the core's resource file (`./install.sh` downloads it)
3. Your own `doom/DOOM1.WAD` (shareware) or other IWAD, or set `RECORDER_DOOM_WAD=/path/to.wad`.
   [Freedoom](https://freedoom.github.io/) works too.

Controls: arrows move, Ctrl fires, Space uses, Shift runs, digits change weapon, Enter/Esc for menus
(Enter at the title screen opens the menu). The on-screen Return, Cancel, Alter, Back, ± and
arrow keys also work. **F1 exits** back to the recorder.

## Project layout

- `app/recorder.py`: the app (state machine, painting, data, CSV)
- `app/doom.py`: tiny ctypes libretro host
- `app/layout.json`: UI geometry generated from the Figma-export HTML/CSS (`tools/extract_layout.py`)

## License

None specified yet. Doom and its data are the property of their owners and are not distributed here.
