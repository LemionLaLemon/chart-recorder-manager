"""Minimal libretro host (ctypes): runs a Doom core and hands frames/audio to Qt."""
import ctypes as C
import os
from pathlib import Path

CORE = os.environ.get("RECORDER_DOOM_CORE", "/usr/lib/libretro/prboom_libretro.so")
WAD = Path(os.environ.get("RECORDER_DOOM_WAD", Path(__file__).resolve().parent.parent / "doom" / "DOOM1.WAD"))
SYSDIR = WAD.parent

ENV = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VIDEO = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
ASAMPLE = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
ABATCH = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
POLL = C.CFUNCTYPE(None)
INPUT = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)


class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


class AV(C.Structure):
    _fields_ = [("bw", C.c_uint), ("bh", C.c_uint), ("mw", C.c_uint), ("mh", C.c_uint), ("aspect", C.c_float),
                ("fps", C.c_double), ("rate", C.c_double)]


# libretro joypad ids
J = {"B": 0, "Y": 1, "SELECT": 2, "START": 3, "UP": 4, "DOWN": 5, "LEFT": 6, "RIGHT": 7,
     "A": 8, "X": 9, "L": 10, "R": 11, "L2": 12, "R2": 13}


class Doom:
    def __init__(self):
        self.lib = C.CDLL(CORE)
        self.fmt = 2            # RGB565 until told otherwise
        self.frame = None       # (bytes, w, h, pitch)
        self.audio = bytearray()
        self.vars = {}
        self._log = C.CFUNCTYPE(None, C.c_int, C.c_char_p)(
            lambda lvl, fmt: print("[core]", fmt.decode(errors="replace").rstrip()) if os.environ.get("DOOM_TRACE") else None)
        self.keys = set()       # retro key codes currently held
        self.pad = set()        # joypad ids held
        self._sys = C.c_char_p(str(SYSDIR).encode())
        self._cbs = (ENV(self._env), VIDEO(self._video), ASAMPLE(lambda l, r: None),
                     ABATCH(self._audio), POLL(lambda: None), INPUT(self._input))
        L = self.lib
        L.retro_set_environment(self._cbs[0]); L.retro_set_video_refresh(self._cbs[1])
        L.retro_set_audio_sample(self._cbs[2]); L.retro_set_audio_sample_batch(self._cbs[3])
        L.retro_set_input_poll(self._cbs[4]); L.retro_set_input_state(self._cbs[5])
        L.retro_init()
        self._path = str(WAD).encode()
        info = GameInfo(self._path, None, 0, None)
        if not L.retro_load_game(C.byref(info)):
            raise RuntimeError("core refused " + str(WAD))
        L.retro_set_controller_port_device(0, 3)      # RetroKeyboard/Mouse
        av = AV(); L.retro_get_system_av_info(C.byref(av))
        self.rate, self.fps = int(av.rate) or 44100, av.fps or 35

    def _env(self, cmd, data):
        cmd &= 0xFFFF
        if os.environ.get("DOOM_TRACE"): print("env", cmd, flush=True)
        if cmd == 10:                    # SET_PIXEL_FORMAT
            self.fmt = C.cast(data, C.POINTER(C.c_int))[0]; return True
        if cmd in (9, 31, 30):           # system / save / content dir
            C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(self._sys, C.c_void_p).value; return True
        if cmd == 3:                     # GET_CAN_DUPE
            C.cast(data, C.POINTER(C.c_bool))[0] = True; return True
        if cmd == 16:                    # SET_VARIABLES: remember each option's default (first value)
            arr = C.cast(data, C.POINTER(C.c_char_p * 2))
            i = 0
            while arr[i][0]:
                key, desc = arr[i][0].decode(), arr[i][1].decode()
                self.vars[key] = C.create_string_buffer(desc.split(";", 1)[1].strip().split("|")[0].encode())
                i += 1
            return True
        if cmd == 15:                    # GET_VARIABLE
            ptr = C.cast(data, C.POINTER(C.c_char_p * 2))[0]
            buf = self.vars.get(ptr[0].decode())
            if buf is None:
                return False
            C.cast(data, C.POINTER(C.c_void_p * 2))[0][1] = C.addressof(buf)
            return True
        if cmd == 27:                    # GET_LOG_INTERFACE (core calls it unconditionally)
            C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(self._log, C.c_void_p).value
            return True
        if cmd == 17:                    # GET_VARIABLE_UPDATE
            C.cast(data, C.POINTER(C.c_bool))[0] = False; return True
        return False

    def _video(self, data, w, h, pitch):
        if data:
            self.frame = (C.string_at(data, pitch * h), w, h, pitch)

    def _audio(self, data, frames):
        if len(self.audio) < 1 << 20:
            self.audio += C.string_at(data, frames * 4)
        return frames

    def _input(self, port, dev, idx, id_):
        if port: return 0
        if dev == 3: return 1 if id_ in self.keys else 0
        if dev == 1: return 1 if id_ in self.pad else 0
        return 0

    def run(self):
        self.lib.retro_run()

    def close(self):
        try:
            self.lib.retro_unload_game(); self.lib.retro_deinit()
        except Exception:
            pass
