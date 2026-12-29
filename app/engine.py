"""The database library. SQLCipher when it is installed, so that one library opens encrypted and plain files alike.

Import sqlite3 from here and never directly: two libraries have two sets of errors, and must not share an open file.
"""
import ctypes
import sys

try:
    from sqlcipher3 import dbapi2 as sqlite3
    ENCRYPTS = True
except ImportError:  # The offline tests run with the standard library only. No private instance can be made then.
    import sqlite3
    ENCRYPTS = False

__all__ = ["ENCRYPTS", "protect_memory", "sqlite3"]


def protect_memory() -> None:
    """The data key and passwords are in memory, so keep this process out of crash dumps where the system allows it."""
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ImportError, OSError, ValueError):
        pass  # Windows has no such limit.
    if sys.platform == "linux":
        try:
            ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)  # PR_SET_DUMPABLE
        except (OSError, AttributeError):
            pass
