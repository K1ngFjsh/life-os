"""The database library. SQLCipher when it is installed, so that one library opens encrypted and plain files alike.

Import sqlite3 from here and never directly: two libraries have two sets of errors, and must not share an open file.
"""
try:
    from sqlcipher3 import dbapi2 as sqlite3
    ENCRYPTS = True
except ImportError:  # The offline tests run with the standard library only. No private instance can be made then.
    import sqlite3
    ENCRYPTS = False

__all__ = ["ENCRYPTS", "sqlite3"]
