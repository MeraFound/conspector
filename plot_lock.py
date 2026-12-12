"""A single lock for matplotlib/pyplot (not thread-safe) during concurrent jobs."""
import functools
import threading

PLOT_LOCK = threading.RLock()

def locked_plot(fn):
    @functools.wraps(fn)
    def wrapped(*args,**kwargs):
        with PLOT_LOCK:
            return fn(*args,**kwargs)
    return wrapped
