#!/usr/bin/env python3
"""Native (Qt/QPainter) chart recorder UI. No web, no network.

Live CPU / RAM / temperature come from this machine via psutil.
Layout comes from layout.json (generated from the original Figma export).
"""
import json, math, os, struct, sys, tempfile, time, wave
from datetime import datetime
from pathlib import Path

import psutil
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QImage,
                           QPainter, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QWidget

HERE = Path(__file__).resolve().parent
DESIGN_W, DESIGN_H = 1227, 1022
GX, GY, GW, GH = 104, 236, 635, 372            # graph canvas
ARROW_L, ARROW_R = 92, 724                     # arrow travel
LOG_DIR = Path.home() / "Documents" / "recorder-logs"
BEEP_HZ = 3422

MAIN = ["STOP", "RECORD", "MENU", "VWINDOW", "ZOOM+", "ZOOM-"]
MENU = ["BACK", "SYS", "", "", "", "ALRM"]
SYS = ["BACK", "RESET", "", "", "", ""]
FCLS = ["v77_99", "v77_100", "v77_104", "v77_102", "v77_106", "v77_108"]
LINK_TO_FKEY = {"stop": 0, "record": 1, "menu": 2, "vwindow": 3, "zoom-in": 4, "zoom-out": 5}
CPU, RAM, TEMP = "v77_145", "v77_149", "v77_151"
SMIN, SMID, SMAX = "v77_208", "v77_210", "v77_212"
ARROW_CLS = {"v77_217": "apr", "v77_215": "rpv", "v77_214": "prs"}
TRACE = [("prs", "#E69B00", TEMP), ("rpv", "#E7E700", RAM), ("apr", "#01E700", CPU)]
ARROW_VALUE_CLS = {"apr": CPU, "rpv": RAM, "prs": TEMP}
HIDDEN = {"v77_225", "v77_226", "v77_228"}     # marker templates
KONAMI = ["arrow-up", "arrow-up", "arrow-down", "arrow-down", "arrow-left", "arrow-right",
          "arrow-left", "arrow-right", "record", "stop", "return-button"]
RETRO_KEYS = {Qt.Key_Up: 273, Qt.Key_Down: 274, Qt.Key_Right: 275, Qt.Key_Left: 276, Qt.Key_Shift: 304,
              Qt.Key_Control: 306, Qt.Key_Alt: 308, Qt.Key_Return: 13, Qt.Key_Enter: 13, Qt.Key_Escape: 27,
              Qt.Key_Tab: 9, Qt.Key_Backspace: 8, Qt.Key_Space: 32}
KEYPAD = ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "plusorminus"]


def js(n):
    return str(int(n)) if float(n).is_integer() else repr(round(n, 10))


def pf(s):
    """parseFloat"""
    import re
    m = re.match(r"\s*[-+]?(\d+\.?\d*|\.\d+)", s or "")
    return float(m.group()) if m else float("nan")


def qc(c):
    return QColor(c[0], c[1], c[2], int(round(c[3] * 255)))


def read_temp():
    try:
        t = psutil.sensors_temperatures()
    except Exception:
        return 0.0
    for name in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
        for e in t.get(name, []):
            if e.current:
                return float(e.current)
    for v in t.values():
        for e in v:
            if e.current:
                return float(e.current)
    return 0.0


class Beeper:
    def __init__(self):
        self.fx = None
        if os.environ.get("RECORDER_MUTE"):
            return
        try:
            from PySide6.QtMultimedia import QSoundEffect
            path = Path(tempfile.gettempdir()) / "recorder-beep.wav"
            rate, n = 44100, int(44100 * 0.06)
            half = rate / BEEP_HZ / 2
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
                w.writeframes(b"".join(struct.pack("<h", 5000 if int(i / half) % 2 == 0 else -5000)
                                       for i in range(n)))
            self.fx = QSoundEffect()
            self.fx.setSource(QUrl.fromLocalFile(str(path)))
            self.fx.setVolume(0.4)
        except Exception:
            self.fx = None

    def play(self):
        if self.fx:
            self.fx.play()


class Recorder(QWidget):
    def __init__(self):
        super().__init__()
        self.items = json.load(open(HERE / "layout.json"))
        self.imgs = {p.name: QPixmap(str(p)) for p in HERE.glob("*.png")}
        fams = QFontDatabase.families()
        self.family = "Inter" if "Inter" in fams else ("Noto Sans" if "Noto Sans" in fams else "Sans Serif")
        self.beeper = Beeper()

        # --- state -------------------------------------------------------
        self.text = {}                    # cls -> overridden text
        self.bg = {}                      # cls -> overridden bg [r,g,b,a]
        self.paused = False
        self.recording = False
        self.in_vwindow = False
        self.editing = False
        self.vwsel = 2
        self.settings = {"xmin": 0.0, "xmax": 100.0, "scale": 0.5367}
        self.vwt = ["0", "0", "0"]
        self.edit_orig = ""
        self.arrow_left = {"apr": 92.0, "rpv": 92.0, "prs": 92.0}
        self.prev_x = {}
        self.markers = []                 # [y, text]
        self.last_marker = 0.0
        self.last_step = 0.0
        self.doom = None
        self.doom_img = None
        self.pending_release = []
        self.doom_held = None
        self.konami = 0
        self.audio_out = None
        self.graph = QImage(GW, GH, QImage.Format_ARGB32_Premultiplied)
        self.graph.fill(Qt.transparent)
        self.prev_data = self.cur_data = None
        self.last_sample = time.time()
        self.log = []
        self.rec_start = 0.0
        self.blink = False
        self.fkeys(MAIN)
        for c, v in ((CPU, "-Inf%"), (RAM, "-Inf%"), (TEMP, "-Inf"), ("v77_167", "RUN")):
            self.text[c] = v
        self.text[SMIN], self.text[SMID], self.text[SMAX] = "0", "50", "100"
        self.text["v77_161"] = "{d.month}/{d.day}/{d.year}".format(d=datetime.now())
        self.build_hits()
        self.update_vwindow()

        # --- timers ------------------------------------------------------
        psutil.cpu_percent(None)
        for ms, fn in ((16, self.frame), (200, self.sample), (500, self.blink_tick),
                       (500, self.log_tick), (1000, self.clock_tick)):
            t = QTimer(self); t.timeout.connect(fn); t.start(ms)
        self.clock_tick()
        self.setWindowTitle("Recorder")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

    # ------------------------------------------------------------------ layout
    def line_h(self, size):
        return size * 1.21

    def span_rect(self, d):
        return QRectF(d["x"], d["y"], d["w"], self.line_h(d["size"]))

    def build_hits(self):
        bodies = [QRectF(d["x"], d["y"], d["w"], d["h"]) for d in self.items
                  if "text" not in d and "bg" in d and not d["cls"].startswith("v87_")
                  and d["w"] * d["h"] < 30000]
        self.hits = {}
        for d in self.items:
            if not d.get("link") or "text" not in d:
                continue
            r = self.span_rect(d)
            c = r.center()
            cand = [b for b in bodies if b.contains(c)]
            self.hits[d["link"]] = min(cand, key=lambda b: b.width() * b.height()) if cand else r

    # ------------------------------------------------------------------ painting
    def scale(self):
        return self.settings["scale"]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        s, ox, oy = self.view()
        p.translate(ox, oy)
        p.scale(s, s)
        p.fillRect(0, 0, DESIGN_W, DESIGN_H, QColor(129, 129, 130))
        p.setClipRect(0, 0, DESIGN_W, DESIGN_H)
        for d in self.items:
            if d["cls"].startswith("v87_") or d["cls"] in HIDDEN:
                continue
            self.draw_item(p, d)
        # time markers (under the graph canvas)
        for y, label in self.markers:
            self.draw_rect(p, 104, y, 503, 2, None, (1, [131, 131, 131, 1]))
            self.draw_rect(p, 713, y, 26, 2, None, (1, [131, 131, 131, 1]))
            self.draw_text(p, label, 607, y - 7, 106, 15, [255, 255, 255, 1], "center", 0)
        p.drawImage(GX, GY, self.graph)
        if self.doom_img is not None:
            p.drawImage(QRectF(GX, GY, GW, GH), self.doom_img)
        if self.in_vwindow:
            for d in self.items:
                if d["cls"].startswith("v87_"):
                    self.draw_item(p, d)
        if os.environ.get("RECORDER_DEBUG_HITS"):
            p.setPen(QPen(QColor(255, 0, 0), 2))
            for r in self.hits.values():
                p.drawRect(r)

    def draw_rect(self, p, x, y, w, h, bg, border=None, shadow=None):
        if shadow:
            p.fillRect(QRectF(x + shadow[0], y + shadow[1], w, h), qc(shadow[2]))
        r = QRectF(x, y, w, h)
        if border:
            p.fillRect(r, qc(border[1]))
            b = border[0]
            r = r.adjusted(b, b, -b, -b)
        if bg:
            p.fillRect(r, qc(bg))

    def draw_text(self, p, txt, x, y, w, size, color, align, rot):
        f = QFont(self.family); f.setPixelSize(int(size)); p.setFont(f)
        p.setPen(qc(color))
        flag = ({"center": Qt.AlignHCenter, "right": Qt.AlignRight}.get(align, Qt.AlignLeft)
                | Qt.AlignTop | Qt.TextWordWrap)
        from PySide6.QtGui import QFontMetricsF
        fm = QFontMetricsF(f)
        lh = self.line_h(size)
        nlines = max(1, round(fm.boundingRect(QRectF(0, 0, w, 10000), flag, txt).height() / fm.lineSpacing()))
        r = QRectF(0, 0, w, lh * nlines)
        p.save()
        p.translate(x + w / 2, y + r.height() / 2)
        if rot:
            p.rotate(rot)
        p.drawText(r.translated(-w / 2, -r.height() / 2), flag, txt)
        p.restore()

    def draw_item(self, p, d):
        p.setOpacity(d.get("op", 1))
        cls = d["cls"]
        if "img" in d:
            x = self.arrow_left[ARROW_CLS[cls]]
            p.save(); p.setClipRect(QRectF(x, d["y"], d["w"], d["h"]), Qt.IntersectClip)
            p.drawTiledPixmap(QRectF(x, d["y"], d["w"], d["h"]).toRect(), self.imgs[d["img"]])
            p.restore()
        elif "text" in d:
            t = self.text.get(cls, d["text"])
            if d.get("link") in KEYPAD and " " in t:      # "1 A B C" -> "1 A" / "B C", fitted to the key
                w_ = t.replace("\n", " ").split()
                rows = [w_[i:i + 2] for i in range(0, len(w_), 2)]
                body = self.hits[d["link"]]
                f = QFont(self.family); f.setPixelSize(29); p.setFont(f); p.setPen(qc(d["color"]))
                lh = 33
                top = body.center().y() - lh * len(rows) / 2
                for i, row in enumerate(rows):          # two spaced-out columns per line
                    for tok, cx in zip(row, (body.x() + 15, body.x() + body.width() - 15)):
                        p.drawText(QRectF(cx - 18, top + i * lh, 36, lh), Qt.AlignCenter, tok)
                p.setOpacity(1)
                return
            self.draw_text(p, t, d["x"], d["y"], d["w"], d["size"],
                           d["color"], d["align"], d["rot"])
        else:
            bg = self.bg.get(cls, d.get("bg"))
            self.draw_rect(p, d["x"], d["y"], d["w"], d["h"], bg, d.get("border"), d.get("shadow"))
        p.setOpacity(1)

    # ------------------------------------------------------------------ input
    def view(self):
        """scale + offset that fit the design centred, aspect preserved"""
        s = min(self.width() / DESIGN_W, self.height() / DESIGN_H)
        return s, (self.width() - DESIGN_W * s) / 2, (self.height() - DESIGN_H * s) / 2

    def hit_at(self, pos):
        s, ox, oy = self.view()
        pt = (pos - QPointF(ox, oy)) / s
        for link, r in self.hits.items():
            if r.contains(pt):
                return link

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.PointingHandCursor if self.hit_at(e.position()) else Qt.ArrowCursor)

    DOOM_BUTTONS = {"arrow-up": 273, "arrow-down": 274, "arrow-right": 275, "arrow-left": 276,
                    "return-button": 13, "cancel-button": 27, "alter-button": 306, "back-button": 32,
                    "plusorminus": 304}

    def mousePressEvent(self, e):
        link = self.hit_at(e.position())
        if not link:
            return
        if self.doom:
            self.beeper.play()
            if link == "stop":
                self.stop_doom()
                return
            code = self.DOOM_BUTTONS.get(link) or (ord(link) if link.isdigit() else None)
            if code:                                    # held while the mouse button is down
                self.doom.keys.add(code); self.doom_held = code
            return
        self.press(link)

    def mouseReleaseEvent(self, e):
        if self.doom and self.doom_held:
            self.pending_release.append(self.doom_held); self.doom_held = None

    KEYMAP = {Qt.Key_F1: "stop", Qt.Key_F2: "record", Qt.Key_F3: "menu", Qt.Key_F4: "vwindow",
              Qt.Key_F5: "zoom-in", Qt.Key_F6: "zoom-out", Qt.Key_Left: "arrow-left",
              Qt.Key_Right: "arrow-right", Qt.Key_Up: "arrow-up", Qt.Key_Down: "arrow-down",
              Qt.Key_Return: "return-button", Qt.Key_Enter: "return-button",
              Qt.Key_Escape: "cancel-button", Qt.Key_Backspace: "back-button",
              Qt.Key_A: "alter-button", Qt.Key_Minus: "plusorminus", Qt.Key_Period: ".",
              Qt.Key_Q: "__quit"}


    def keyPressEvent(self, e):
        k = e.key()
        if self.doom:
            if k == Qt.Key_F1:
                self.stop_doom()
            elif not e.isAutoRepeat():
                c = self.retro_key(e)
                if c: self.doom.keys.add(c)
            return
        link = self.KEYMAP.get(k)
        if k == Qt.Key_F11:
            self.toggle_fullscreen(); return
        if k == Qt.Key_Q:
            QApplication.quit(); return
        if link is None and Qt.Key_0 <= k <= Qt.Key_9:
            link = chr(k)
        if link:
            self.press(link)

    def beep(self):
        pass                                # beeping is done once per press, in press()

    def start_doom(self):
        try:
            from doom import Doom
            self.doom = Doom()
        except Exception as e:                       # missing core / WAD
            print("doom unavailable:", e, file=sys.stderr); self.doom = None; return
        self.audio_out = None
        if not os.environ.get("RECORDER_MUTE"):
            try:
                from PySide6.QtMultimedia import QAudioFormat, QAudioSink
                fmt = QAudioFormat(); fmt.setSampleRate(self.doom.rate); fmt.setChannelCount(2)
                fmt.setSampleFormat(QAudioFormat.Int16)
                self.sink = QAudioSink(fmt, self); self.sink.setBufferSize(self.doom.rate // 4 * 4)
                self.audio_out = self.sink.start()
            except Exception:
                self.audio_out = None
        self.doom_timer = QTimer(self); self.doom_timer.timeout.connect(self.doom_tick)
        self.doom_timer.start(int(1000 / self.doom.fps))

    def stop_doom(self):
        self.doom_timer.stop()
        if self.audio_out is not None:
            self.sink.stop()
        self.doom.close(); self.doom = None; self.doom_img = None; self.audio_out = None
        self.last_step = 0.0
        self.update()

    def doom_tick(self):
        d = self.doom
        d.run()
        for c in self.pending_release:
            d.keys.discard(c)
        self.pending_release = []
        if d.frame:
            b, w, h, pitch = d.frame
            fmt = QImage.Format_RGB16 if d.fmt == 2 else (QImage.Format_RGB32 if d.fmt == 1 else QImage.Format_RGB555)
            self.doom_img = QImage(b, w, h, pitch, fmt).copy()
        if d.audio:
            if self.audio_out is not None:
                free = self.sink.bytesFree()
                self.audio_out.write(bytes(d.audio[:free]))
            d.audio.clear()
        self.update()

    def retro_key(self, e):
        k = e.key()
        if k in RETRO_KEYS: return RETRO_KEYS[k]
        if Qt.Key_F1 <= k <= Qt.Key_F12: return 282 + k - Qt.Key_F1
        if Qt.Key_A <= k <= Qt.Key_Z: return k + 32
        if 32 <= k < 127: return k
        return None

    def keyReleaseEvent(self, e):
        if self.doom and not e.isAutoRepeat():
            c = self.retro_key(e)
            if c: self.pending_release.append(c)

    def konami_step(self, link):
        """True if the press belongs to the code's tail (F2 F1 Return) and must not act."""
        if link == KONAMI[self.konami]:
            self.konami += 1
            if self.konami == len(KONAMI):
                self.konami = 0
                self.start_doom()
                return True
            return self.konami > 8
        self.konami = 1 if link == KONAMI[0] else 0
        return False

    def press(self, link):
        if self.doom:
            return
        self.beeper.play()
        if self.konami_step(link):
            self.update(); return
        f = self.text_f()
        if link in LINK_TO_FKEY:
            getattr(self, "on_f%d" % (LINK_TO_FKEY[link] + 1))(f)
        elif link in ("arrow-left", "arrow-right"):
            self.on_lr(-1 if link == "arrow-left" else 1, f)
        elif link in ("arrow-up", "arrow-down"):
            self.on_ud(-1 if link == "arrow-up" else 1, f)
        elif link == "alter-button":
            self.on_alter()
        elif link == "return-button":
            self.on_return()
        elif link in ("cancel-button", "back-button"):
            self.on_cancel()
        elif link in KEYPAD:
            self.on_key(link)
        self.update()

    def text_f(self):
        return [self.text.get(c) for c in FCLS]

    def fkeys(self, labels):
        for c, t in zip(FCLS, labels):
            self.text[c] = t

    # --- function keys ----------------------------------------------------
    def on_f1(self, f):                       # STOP / RUN / BACK
        if self.in_vwindow:
            return
        if f[0] == "BACK":
            self.beep(); self.fkeys(MAIN); return
        if f[0] not in ("STOP", "RUN"):
            return
        self.beep()
        self.paused = not self.paused
        self.text["v77_167"] = "STOP" if self.paused else "RUN"
        self.text["v77_99"] = "RUN" if self.paused else "STOP"
        self.bg["v77_125"] = [255, 0, 0, 1] if self.paused else [1, 231, 0, 1]
        if not self.paused:
            self.spawn_marker()

    def on_f2(self, f):                       # RECORD / SYS / RESET
        if f[1] == "RESET":
            self.beep()
            self.graph.fill(Qt.transparent)
            self.markers = []
            self.text[CPU] = self.text[RAM] = "-Inf%"; self.text[TEMP] = "-Inf"
            for k in self.arrow_left:
                self.arrow_left[k] = 92.0
            self.fkeys(MAIN)
            self.text[SMAX], self.text[SMID], self.text[SMIN] = "100", "50", "0"
            return
        if f[1] == "SYS":
            self.beep(); self.fkeys(SYS); return
        if f[1] != "RECORD" or self.in_vwindow:
            return
        self.recording = not self.recording
        self.beep()
        if self.recording:
            self.bg["v77_128"] = [255, 0, 0, 1]
            self.log = []; self.rec_start = time.time()
        else:
            self.bg.pop("v77_128", None)
            self.save_csv()

    def on_f3(self, f):                       # MENU
        if f[2] != "MENU" or self.in_vwindow:
            return
        self.beep(); self.fkeys(MENU)

    def on_f4(self, f):                       # VWINDOW toggle
        if f[3] != "VWINDOW":
            return
        self.in_vwindow = not self.in_vwindow
        self.vwsel = 0
        self.beep()
        if self.editing:
            self.editing = False
        self.settings["xmin"] = pf(self.text[SMIN])
        self.settings["xmax"] = pf(self.text[SMAX])
        self.update_vwindow()

    def on_f5(self, f):
        if f[4] != "ZOOM+" or self.in_vwindow:
            return
        self.beep(); self.zoom(0.1)

    def on_f6(self, f):
        if f[5] != "ZOOM-" or self.in_vwindow:
            return
        self.beep(); self.zoom(-0.1)

    # --- arrows ------------------------------------------------------------
    def on_lr(self, d, f):
        if self.in_vwindow:
            if self.editing or f[3] != "VWINDOW":
                return
            k = ("xmin", "xmax", "scale")[self.vwsel]
            step = 0.01 if k == "scale" else 0.1
            self.settings[k] = round(self.settings[k] + d * step, 2 if k == "scale" else 1)
            self.beep(); self.update_vwindow()
        else:
            if f[5] != "ZOOM-" or f[4] != "ZOOM+":
                return
            self.beep(); self.pan(10 * d)

    def on_ud(self, d, f):
        if not self.in_vwindow or self.editing or f[3] != "VWINDOW":
            return
        n = self.vwsel + d
        if 0 <= n <= 2:
            self.vwsel = n; self.beep(); self.update_vwindow()

    # --- vwindow editing ---------------------------------------------------
    def on_alter(self):
        if not self.in_vwindow or self.editing:
            return
        self.beep()
        self.editing = True
        self.edit_orig = self.vwt[self.vwsel]
        self.vwt[self.vwsel] = ""
        self.sync_vwt()

    def on_cancel(self):
        if not self.editing:
            return
        self.beep()
        self.vwt[self.vwsel] = self.edit_orig
        self.editing = False
        self.update_vwindow()

    def on_return(self):
        if not self.editing:
            return
        self.beep()
        self.editing = False
        v = pf(self.vwt[self.vwsel])
        if not math.isnan(v):
            self.settings[("xmin", "xmax", "scale")[self.vwsel]] = v
        self.update_vwindow()

    def on_key(self, k):
        if not self.editing:
            return
        self.beep()
        t = self.vwt[self.vwsel]
        if k == "plusorminus":
            t = t[1:] if t.startswith("-") else "-" + t
        else:
            t += k
        self.vwt[self.vwsel] = t
        self.sync_vwt()

    def sync_vwt(self):
        for i in range(3):
            self.text["v87_%d" % (26, 28, 30)[i]] = self.vwt[i]

    def update_vwindow(self):
        st = self.settings
        self.vwt = [js(st["xmin"]), js(st["xmax"]), js(st["scale"])]
        self.sync_vwt()
        for i, c in enumerate(("v87_6", "v87_7", "v87_11")):
            self.items_by(c)["border"] = [2, [86, 114, 207, 1] if i == self.vwsel else [28, 28, 28, 1]]
        self.text[SMID] = js((st["xmin"] + st["xmax"]) / 2)
        self.text[SMIN] = js(st["xmin"]); self.text[SMAX] = js(st["xmax"])
        s = max(0.2, min(3.0, st["scale"]))
        w, h = round(DESIGN_W * s), round(DESIGN_H * s)
        if (w, h) != (self.width(), self.height()):
            if self.isFullScreen() or self.isMaximized():
                return                      # keep fullscreen; content stays centred
            self.fit_size(w, h)

    def fit_size(self, w=None, h=None):
        """Fixed size by default: min==max size hints make tiling WMs float the window on their own.
        RECORDER_RESIZABLE=1 keeps it freely resizable instead."""
        s = max(0.2, min(3.0, self.settings["scale"]))
        w, h = w or round(DESIGN_W * s), h or round(DESIGN_H * s)
        if os.environ.get("RECORDER_RESIZABLE"):
            self.setMinimumSize(200, 167); self.resize(w, h)
        else:
            self.setFixedSize(w, h)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal(); self.fit_size()
        else:
            self.setMinimumSize(0, 0); self.setMaximumSize(16777215, 16777215)
            self.showFullScreen()

    def items_by(self, cls):
        if not hasattr(self, "_idx"):
            self._idx = {d["cls"]: d for d in self.items}
        return self._idx[cls]

    # ------------------------------------------------------------------ graph ops
    def scale_labels(self):
        return pf(self.text[SMIN]), pf(self.text[SMAX])

    def pan(self, dx):
        for c in (SMIN, SMID, SMAX):
            self.text[c] = "%.2f" % (pf(self.text[c]) + dx)
        lo, hi = self.scale_labels()
        sfx = GW / (hi - lo) if hi != lo else 0
        old = self.graph.copy()
        self.graph.fill(Qt.transparent)
        q = QPainter(self.graph); q.drawImage(round(-dx * sfx), 0, old); q.end()

    def zoom(self, delta):
        lo, hi = self.scale_labels()
        f = 1 + delta
        new_hi = lo + (hi - lo) / f
        old = self.graph.copy()
        self.graph.fill(Qt.transparent)
        q = QPainter(self.graph); q.scale(f, 1); q.drawImage(0, 0, old); q.end()
        self.text[SMAX] = "%.2f" % new_hi
        self.text[SMID] = "%.2f" % ((lo + new_hi) / 2)
        self.prev_x = {}

    def spawn_marker(self):
        self.markers.append([float(GY), datetime.now().strftime("%H:%M:%S")])

    def frame(self):
        # arrows follow the displayed values
        lo, hi = self.scale_labels()
        for k, c in ARROW_VALUE_CLS.items():
            v = pf(self.text[c])
            if math.isnan(v) or hi == lo:
                continue
            pos = ARROW_L + (v - lo) / (hi - lo) * (ARROW_R - ARROW_L)
            self.arrow_left[k] = float(min(max(pos, ARROW_L), ARROW_R))
        now = time.time()
        if not self.last_step:
            self.last_step = now - 1 / 60
        steps = min(int((now - self.last_step) * 60), 20)
        self.last_step = now if steps >= 20 else self.last_step + steps / 60
        if self.paused or self.doom:
            steps = 0; self.last_step = now
        if steps:
            for _ in range(steps):
                self.scroll_graph()
            for m in self.markers:
                m[0] += steps
            self.markers = [m for m in self.markers if m[0] <= GY + GH - 10]
            now = time.time()
            if now - self.last_marker > 3:
                self.last_marker = now
                self.spawn_marker()
        self.update()

    def scroll_graph(self):
        g = self.graph
        old = g.copy(0, 0, GW, GH - 1)
        g.fill(Qt.transparent)
        q = QPainter(g)
        q.drawImage(0, 1, old)
        for k, color, _ in TRACE:
            x = self.arrow_left[k] + 15 - GX
            px_ = self.prev_x.get(k) or x
            ax = px_ + (1 if x > px_ else -1) if abs(px_ - x) < 1 else x
            # whole-pixel rect: sub-pixel 1px lines can rasterise to nothing and drop rows
            x0, x1 = int(round(px_)), int(round(ax))
            q.fillRect(min(x0, x1), 0, abs(x1 - x0) + 2, 2, QColor(color))
            self.prev_x[k] = x
        q.end()

    # ------------------------------------------------------------------ data
    def sample(self):
        import threading
        if getattr(self, "_sampling", False):
            return
        self._sampling = True
        def work():
            d = {"cpu": psutil.cpu_percent(None), "ram": psutil.virtual_memory().percent, "temp": read_temp()}
            self.prev_data, self.cur_data = self.cur_data, d
            self.last_sample = time.time()
            self._sampling = False
        threading.Thread(target=work, daemon=True).start()
        # interpolate over the sample period
    def interp(self):
        pass

    def blink_tick(self):
        self.blink = not self.blink
        self.bg["v77_126"] = [255, 255, 0, 1] if self.blink else [0, 0, 0, 1]
        self.update()

    def log_tick(self):
        if self.recording:
            self.log.append((round(time.time() - self.rec_start, 1), self.text[CPU], self.text[RAM], self.text[TEMP]))

    def clock_tick(self):
        self.text["v77_160"] = datetime.now().strftime("%H:%M:%S")

    def save_csv(self):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = LOG_DIR / datetime.now().strftime("log-%Y-%m-%d_%H-%M-%S.csv")
        num = lambda s: "" if "Inf" in s else s.rstrip("%°C")
        with open(path, "w") as fh:
            fh.write("Time(s),CPU(%),RAM(%),TEMP(C)\n")
            for t, a, b, c in self.log:
                fh.write(f"{t},{num(a)},{num(b)},{num(c)}\n")
        print("saved", path, file=sys.stderr)


def main():
    app = QApplication(sys.argv)
    QGuiApplication.setDesktopFileName("dx-recorder")
    app.setApplicationName("dx-recorder")
    w = Recorder()
    # display values: interpolate between the last two samples (like the original)
    def tick_display():
        if w.paused or not (w.prev_data and w.cur_data):
            return
        f = min((time.time() - w.last_sample) / 0.2, 1.0)
        i = lambda k: w.prev_data[k] + f * (w.cur_data[k] - w.prev_data[k])
        w.text[CPU] = "%.2f%%" % i("cpu"); w.text[RAM] = "%.2f%%" % i("ram"); w.text[TEMP] = "%.2f°C" % i("temp")
    t = QTimer(); t.timeout.connect(tick_display); t.start(16)
    w._disp = t
    w.show()
    if "--shot" in sys.argv:
        out = sys.argv[sys.argv.index("--shot") + 1]
        QTimer.singleShot(1500, lambda: (w.grab().save(out), app.quit()))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
