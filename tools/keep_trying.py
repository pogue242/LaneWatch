"""Run a long job again when it crashes, as long as it gets further. For a computer where other programs sometimes take all the memory.
  python tools/keep_trying.py LOG "FILES THAT SHOW PROGRESS" -- command ...
The files are a pattern such as data/views/*/*_street.npz. More of them, or a newer one, counts as progress. Five crashes in a row without progress: it gives up."""
import ctypes, glob, os, subprocess, sys, time
i = sys.argv.index("--"); log, pat, cmd = sys.argv[1], sys.argv[2], sys.argv[i + 1:]; cmd[0] = os.path.abspath(cmd[0]) if os.path.exists(cmd[0]) else cmd[0]
def far(): F = glob.glob(pat); return len(F), max((os.path.getmtime(f) for f in F), default=0)
def room():
    """Gigabytes that programs can still ask for (Windows). Elsewhere: plenty."""
    if os.name != "nt": return 99
    class M(ctypes.Structure): _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in "abcdefg"]
    m = M(); m.n = ctypes.sizeof(m); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); return m.d / 1e9          # d: what is left of memory and page file together
def wait(need=6, most=1800):
    """Another program has the memory: wait for it, at most half an hour, instead of crashing again."""
    t = time.time()
    if room() < need: print(time.strftime("%H:%M"), f"only {room():.1f} GB of memory left, waiting", flush=True)
    while room() < need and time.time() - t < most: time.sleep(20)
same = 0; n = 0
while same < 5:
    wait(); a = far(); n += 1
    with open(log, "a", encoding="utf8") as f: r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
    b = far(); print(time.strftime("%H:%M"), f"try {n}: exit {r}, {b[0]} files", flush=True)
    if r == 0: sys.exit(0)
    same = same + 1 if a == b else 0; time.sleep(15 if a != b else 60)
sys.exit(1)
