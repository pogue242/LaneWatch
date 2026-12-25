"""Keeps LaneWatch small on a computer that is used for other things, too."""
import ctypes, os, sys, threading, time


def trim():
    """Give back memory that this process holds but doesn't use. PyTorch loads over 1 GB at the start and then needs about 150 MB."""
    if sys.platform != "win32": return
    k = ctypes.WinDLL("kernel32"); k.GetCurrentProcess.restype = ctypes.c_void_p; ctypes.WinDLL("psapi").EmptyWorkingSet(ctypes.c_void_p(k.GetCurrentProcess()))


def free():
    """Free memory in MB."""
    if sys.platform != "win32": return 99999
    class S(ctypes.Structure): _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
    s = S(); s.n = ctypes.sizeof(S); ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(s)); return s.v1 // 2**20


def keep(least=1300, every=20):
    """Trim in the background whenever less than `least` MB are free."""
    def go():
        while True:
            time.sleep(every)
            if free() < least: trim()
    threading.Thread(target=go, daemon=True).start()
