"""Minimal WSGI app: does Phusion Passenger run Python apps on this host?

Upload this folder as the app root of a test (sub)domain, together with the .htaccess file
(see deploy/passenger_test/README.md). Reload the page a few times: if the process id stays
the same and the request counter goes up, the process keeps running between requests,
which is what saarTURNier needs. Standard library only; works with Python 3.6+.
"""

import os
import sys
import time

STARTED = time.time()
REQUESTS = 0

# Leave a note next to this file, so that one can see by FTP whether Python loaded it at all.
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "passenger_loaded.txt"), "a") as note:
        note.write("{} loaded by Python {} as uid {} (pid {})\n".format(
            time.strftime("%Y-%m-%d %H:%M:%S"), sys.version.split()[0],
            os.getuid() if hasattr(os, "getuid") else "?", os.getpid()))
except OSError:
    pass


def application(environ, start_response):
    global REQUESTS
    REQUESTS += 1
    try:
        import sqlite3

        sqlite = sqlite3.sqlite_version
    except ImportError:
        sqlite = "missing"
    lines = [
        "Passenger runs Python.",
        "",
        "Python:        {} ({})".format(sys.version.split()[0], sys.executable),
        "SQLite:        {}".format(sqlite),
        "Process id:    {}".format(os.getpid()),
        "Running for:   {:.0f} s".format(time.time() - STARTED),
        "Requests:      {} (in this process)".format(REQUESTS),
        "App folder:    {}".format(os.path.dirname(os.path.abspath(__file__))),
        "Server:        {}".format(environ.get("SERVER_SOFTWARE", "?")),
        "Passenger:     {}".format(environ.get("PASSENGER_VERSION", os.environ.get("PASSENGER_VERSION", "?"))),
        "",
        "Reload a few times: the process id should stay the same and the requests go up.",
    ]
    body = "\n".join(lines).encode("utf-8")
    start_response("200 OK", [("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(body)))])
    return [body]
