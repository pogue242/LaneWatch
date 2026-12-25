"""Run a long job again when it crashes, as long as it gets further. For a computer where other programs sometimes take all the memory.
  python tools/keep_trying.py LOG "FILES THAT SHOW PROGRESS" -- command ...
The files are a pattern such as data/views/*/*_street.npz. More of them, or a newer one, counts as progress. Five crashes in a row without progress: it gives up."""
import glob, os, subprocess, sys, time
i = sys.argv.index("--"); log, pat, cmd = sys.argv[1], sys.argv[2], sys.argv[i + 1:]; cmd[0] = os.path.abspath(cmd[0]) if os.path.exists(cmd[0]) else cmd[0]
def far(): F = glob.glob(pat); return len(F), max((os.path.getmtime(f) for f in F), default=0)
same = 0; n = 0
while same < 5:
    a = far(); n += 1
    with open(log, "a", encoding="utf8") as f: r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
    b = far(); print(time.strftime("%H:%M"), f"try {n}: exit {r}, {b[0]} files", flush=True)
    if r == 0: sys.exit(0)
    same = same + 1 if a == b else 0; time.sleep(15 if a != b else 60)
sys.exit(1)
