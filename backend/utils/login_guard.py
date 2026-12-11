"""Slow down password guessing: after MAX_FAILURES wrong sign-ins, an address waits WINDOW.

Counted per network address, not per username, so a stranger cannot lock the real admin out.
"""
import ipaddress
from datetime import datetime, timedelta, timezone

MAX_FAILURES = 8
WINDOW = timedelta(minutes=15)


def _stamp(moment):
    return moment.isoformat(timespec="seconds")


def network(address):
    """The address to count. One IPv6 connection owns a whole /64, so count that as one."""
    try:
        ip = ipaddress.ip_address(address or "")
    except ValueError:
        return "unknown"
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)


def is_blocked(conn, address, now=None):
    since = (now or datetime.now(timezone.utc)) - WINDOW
    count = conn.execute("SELECT COUNT(*) FROM login_failures WHERE address = ? AND failed_at > ?",
                         (network(address), _stamp(since))).fetchone()[0]
    return count >= MAX_FAILURES


def record_failure(conn, address, now=None):
    now = now or datetime.now(timezone.utc)
    conn.execute("DELETE FROM login_failures WHERE failed_at <= ?", (_stamp(now - WINDOW),))
    conn.execute("INSERT INTO login_failures (address, failed_at) VALUES (?, ?)", (network(address), _stamp(now)))
    conn.commit()


def clear(conn, address):
    conn.execute("DELETE FROM login_failures WHERE address = ?", (network(address),))
    conn.commit()
