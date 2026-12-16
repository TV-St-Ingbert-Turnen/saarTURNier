#!/usr/bin/env python3
"""Check whether a webspace or server can run saarTURNier.

Run it on the host (for example over SSH) with the Python you would use:

    python3 check_hosting.py [directory]

Without SSH, upload it as a CGI script and open it in the browser; the directory is
then the script's own one, or ?dir=/some/path.

`directory` is where the database would live (default: the current directory); the
script writes a few small test files there and removes them again. It needs only the
standard library and changes nothing else. Some things cannot be checked from a script;
they are listed at the end as questions for the hosting provider.
"""

import os
import platform
import shutil
import socket
import sqlite3
import sys
import tempfile

# What saarTURNier needs (see requirements.txt and docs/spec.md)
MIN_PYTHON = (3, 12)  # Django 6.1
DEV_PYTHON = (3, 13)  # what development and CI use
MIN_SQLITE = (3, 37)  # Django 6.1

results = []


def report(status, topic, detail):
    results.append((status, topic, detail))


def check_python():
    version = sys.version_info[:3]
    text = "Python {}.{}.{} ({})".format(*version, sys.executable)
    if version[:2] < MIN_PYTHON:
        report("FAIL", "Python", text + ": need at least {}.{}".format(*MIN_PYTHON))
    elif version[:2] < DEV_PYTHON:
        report("WARN", "Python", text + ": works, but development uses {}.{}".format(*DEV_PYTHON))
    else:
        report("OK", "Python", text)
    others = []
    for name in ("python3.14", "python3.13", "python3.12", "python3"):
        path = shutil.which(name)
        if path and os.path.realpath(path) != os.path.realpath(sys.executable):
            others.append("{} ({})".format(name, path))
    if others:
        report("INFO", "Other Pythons", ", ".join(others))


def check_venv():
    try:
        import venv  # noqa: F401
        import ensurepip  # noqa: F401
    except ImportError as error:
        report("FAIL", "venv/pip", "cannot create a virtual environment: {}".format(error))
    else:
        report("OK", "venv/pip", "venv and ensurepip are available")


def check_sqlite(directory):
    version = sqlite3.sqlite_version_info
    text = "SQLite library {}".format(sqlite3.sqlite_version)
    if version[:2] < MIN_SQLITE:
        report("FAIL", "SQLite version", text + ": need at least {}.{}".format(*MIN_SQLITE))
    else:
        report("OK", "SQLite version", text)

    path = os.path.join(directory, "saarturnier-hosting-check.sqlite3")
    try:
        first = sqlite3.connect(path, timeout=5, isolation_level=None)
        mode = first.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        if mode.lower() != "wal":
            report("FAIL", "SQLite WAL", "journal mode is {!r} instead of 'wal' in {}".format(mode, directory))
        else:
            report("OK", "SQLite WAL", "WAL mode works in {}".format(directory))
        # Features the app uses: partial unique index on an expression, JSON functions
        first.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, state TEXT, data TEXT)")
        first.execute("CREATE UNIQUE INDEX one_open ON t ((1)) WHERE NOT state = 'ARCHIVED'")
        first.execute("SELECT json_valid('[1]')")
        report("OK", "SQLite features", "partial expression index and JSON functions work")
        # A writer and a reader at the same time, as with many polling visitors
        first.execute("BEGIN IMMEDIATE")
        first.execute("INSERT INTO t (state, data) VALUES ('RUNNING', '[]')")
        second = sqlite3.connect(path, timeout=5, isolation_level=None)
        second.execute("SELECT count(*) FROM t").fetchone()
        first.execute("COMMIT")
        if second.execute("SELECT count(*) FROM t").fetchone()[0] == 1:
            report("OK", "SQLite concurrency", "reading while writing works")
        second.close()
        first.close()
    except sqlite3.Error as error:
        report("FAIL", "SQLite in directory", "{}: {}".format(directory, error))
    finally:
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(path + suffix)
            except OSError:
                pass


def check_filesystem(directory):
    """SQLite's locking is unreliable on network filesystems (NFS, SMB)."""
    try:
        with open("/proc/mounts") as mounts:
            entries = [line.split()[:3] for line in mounts]
    except OSError:
        report("INFO", "Filesystem", "cannot read /proc/mounts; ask the provider whether the disk is local")
        return
    real = os.path.realpath(directory)
    best = max((e for e in entries if real == e[1] or real.startswith(e[1].rstrip("/") + "/")),
               key=lambda e: len(e[1]), default=None)
    if best is None:
        report("INFO", "Filesystem", "mount point of {} not found".format(real))
        return
    fstype = best[2]
    if fstype in ("nfs", "nfs4", "cifs", "smbfs", "fuse.sshfs", "glusterfs", "ceph", "fuse.glusterfs"):
        report("WARN", "Filesystem", "{} is on {} ({}): network filesystem, SQLite may be unreliable".format(real, best[1], fstype))
    else:
        report("OK", "Filesystem", "{} is on {} ({})".format(real, best[1], fstype))


def check_disk(directory):
    usage = shutil.disk_usage(directory)
    free_mb = usage.free // (1024 * 1024)
    status = "OK" if free_mb >= 200 else "WARN"
    report(status, "Disk space", "{} MB free in {} (need about 100 MB incl. venv)".format(free_mb, directory))


def check_resources():
    report("INFO", "System", "{} {} on {}, {} CPU(s)".format(
        platform.system(), platform.release(), platform.machine(), os.cpu_count()))
    try:
        with open("/proc/meminfo") as meminfo:
            for line in meminfo:
                if line.startswith("MemTotal:"):
                    report("INFO", "Memory", line.split(":", 1)[1].strip() + " total (the app needs about 100 MB)")
    except OSError:
        pass
    try:
        import resource
    except ImportError:
        return
    limits = []
    for name, label in (("RLIMIT_CPU", "CPU time (s)"), ("RLIMIT_AS", "address space (bytes)"),
                        ("RLIMIT_NPROC", "processes"), ("RLIMIT_NOFILE", "open files")):
        if hasattr(resource, name):
            soft, _ = resource.getrlimit(getattr(resource, name))
            limits.append("{}: {}".format(label, "unlimited" if soft == resource.RLIM_INFINITY else soft))
    report("INFO", "Process limits", "; ".join(limits))
    soft_cpu = resource.getrlimit(resource.RLIMIT_CPU)[0] if hasattr(resource, "RLIMIT_CPU") else -1
    if soft_cpu != resource.RLIM_INFINITY and soft_cpu > 0:
        report("WARN", "CPU time limit", "processes are killed after {} s of CPU time: a long-running server may be stopped".format(soft_cpu))


def check_network():
    try:
        with socket.create_connection(("pypi.org", 443), timeout=5):
            pass
    except OSError as error:
        report("WARN", "Internet (pip)", "pypi.org not reachable ({}): dependencies must be uploaded".format(error))
    else:
        report("OK", "Internet (pip)", "pypi.org reachable: pip install works")
    try:
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        server.close()
    except OSError as error:
        report("WARN", "Local port", "cannot open a local port ({}): only a provider-managed app server can work".format(error))
    else:
        report("OK", "Local port", "a local port can be opened (tested {})".format(port))


def check_hints():
    hints = []
    if any(key.startswith("PASSENGER") for key in os.environ) or shutil.which("passenger") or shutil.which("passenger-config"):
        hints.append("Phusion Passenger (runs Python web apps)")
    home = os.path.expanduser("~")
    for path, label in ((".cpanel", "cPanel"), ("public_html", "public_html folder"), ("html", "html folder"),
                        ("etc/services.d", "supervisord services (e.g. Uberspace)")):
        if os.path.exists(os.path.join(home, path)):
            hints.append(label)
    for tool in ("crontab", "supervisorctl", "systemctl", "git"):
        if shutil.which(tool):
            hints.append(tool)
    report("INFO", "Found", ", ".join(hints) if hints else "no hints on how apps are run")


def check_passenger():
    """Where Passenger is built in: Apache (.htaccess works) or nginx (needs nginx directives)."""
    import glob
    import subprocess

    tool = shutil.which("passenger-config")
    if tool:
        try:
            version = subprocess.run([tool, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError) as error:
            version = "cannot run it: {}".format(error)
        report("INFO", "Passenger version", "{} ({})".format(version.splitlines()[0] if version else "?", tool))
    apache = glob.glob("/etc/apache2/mods-enabled/*passenger*") + glob.glob("/etc/httpd/conf.modules.d/*passenger*")
    report("INFO", "Passenger in Apache", ", ".join(apache) if apache else "no Apache module found (.htaccess directives will fail)")
    nginx = glob.glob("/etc/nginx/modules-enabled/*passenger*") + glob.glob("/etc/nginx/conf.d/*passenger*")
    for path in glob.glob("/etc/nginx/*.conf") + glob.glob("/etc/nginx/conf.d/*.conf"):
        try:
            with open(path) as config:
                if "passenger" in config.read() and path not in nginx:
                    nginx.append(path)
        except OSError:
            pass
    report("INFO", "Passenger in nginx", ", ".join(nginx) if nginx else "nothing found (or not readable)")
    try:
        with open("/usr/local/psa/version") as plesk:
            report("INFO", "Plesk", plesk.read().strip())
    except OSError:
        pass
    passenger_env = sorted(key for key in os.environ if key.startswith("PASSENGER"))
    if passenger_env:
        report("INFO", "Passenger env", ", ".join(passenger_env))


QUESTIONS = """
Questions for the hosting provider (a script cannot check these):
  1. Can I run a Python web application (WSGI), e.g. via Passenger, a supervised
     long-running process behind the web server, or similar? A PHP-only or CGI-only
     webspace is not enough.
  2. Are long-running processes allowed, and are they restarted after a reboot?
  3. Can a (sub)domain with HTTPS point to the app?
  4. Is the disk local (not NFS)? SQLite needs working file locks.
  5. Roughly 300 visitors refresh every 10 s during a competition (about 40 requests
     per second, mostly small). Is that within the plan's limits?
"""


def cgi_directory():
    from urllib.parse import parse_qs

    query = parse_qs(os.environ.get("QUERY_STRING", ""))
    return query.get("dir", [os.path.dirname(os.path.abspath(__file__))])[0]


def main():
    if os.environ.get("GATEWAY_INTERFACE"):  # run by the web server (CGI)
        print("Content-Type: text/plain; charset=utf-8\n", flush=True)
        sys.stderr = sys.stdout
        report("INFO", "Web server", "{} runs this script as CGI ({})".format(
            os.environ.get("SERVER_SOFTWARE", "unknown"), os.environ.get("GATEWAY_INTERFACE")))
        report("INFO", "User", "the script runs as uid {}".format(os.getuid() if hasattr(os, "getuid") else "?"))
        directory = os.path.abspath(cgi_directory())
    else:
        directory = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
    if not os.path.isdir(directory) or not os.access(directory, os.W_OK):
        print("Directory {} does not exist or is not writable.".format(directory))
        sys.exit(2)
    for check in (check_python, check_venv, check_resources, check_network, check_hints, check_passenger):
        check()
    for check in (check_sqlite, check_filesystem, check_disk):
        check(directory)

    width = max(len(topic) for _, topic, _ in results)
    print("saarTURNier hosting check\n")
    for status, topic, detail in results:
        print("[{:<4}] {:<{}}  {}".format(status, topic, width, detail))
    failed = [topic for status, topic, _ in results if status == "FAIL"]
    warned = [topic for status, topic, _ in results if status == "WARN"]
    print()
    if failed:
        print("Result: NOT suitable as it is ({}).".format(", ".join(failed)))
    elif warned:
        print("Result: probably suitable, check the warnings ({}).".format(", ".join(warned)))
    else:
        print("Result: the technical basics are there.")
    print(QUESTIONS)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # show the error in the browser instead of "500 Internal Server Error"
        import traceback

        traceback.print_exc(file=sys.stdout)
