"""Android acceleration for phone 008 synthesis and analysis."""
from array import array
from contextlib import contextmanager
from threading import local
import time

_job = local()


def backend():
    return getattr(_job, 'backend', None)


def packed(values, code='d'):
    if isinstance(values, array) and values.typecode == code:
        return values.tobytes()
    return array(code, values).tobytes()


def android_backend():
    try:
        from java import jclass
        return jclass('com.port80.radioactivity.pocket.AudioMath008')
    except ImportError:
        return None


@contextmanager
def analysis(timings):
    _job.backend = android_backend()
    timings['accelerated'] = backend() is not None
    _job.timings = timings
    try:
        yield
    finally:
        del _job.backend, _job.timings


@contextmanager
def stage(name):
    timings = getattr(_job, 'timings', None)
    if timings is None:
        yield
        return
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[name] = round(1000 * (time.perf_counter() - start))
