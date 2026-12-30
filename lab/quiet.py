"""Import first in every script: low priority, few threads, and a hard time limit.
The limit is needed inside the program: `timeout` ends only the small starter of a virtual environment, not the real Python behind it."""
import ctypes, os, sys, threading
N = os.environ.get("LAB_THREADS", "4")
for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS", "ARROW_NUM_THREADS"): os.environ[k] = N
os.environ["NUMBA_CACHE_DIR"] = "C:/opus56-lab/data/.numba"
ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)      # below normal


def limit(seconds):
    def end(): print(f"TIME LIMIT {seconds} s reached, stopped", flush=True); os._exit(3)
    t = threading.Timer(seconds, end); t.daemon = True; t.start()


limit(float(os.environ.get("LAB_LIMIT", "100")))
