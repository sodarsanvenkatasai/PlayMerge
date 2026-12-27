"""Admission control for one PlayMerge WSGI process, before session and database work."""

import logging
from collections import Counter, OrderedDict
from ipaddress import IPv6Address, ip_address
from threading import Lock
from time import monotonic

from django.http import HttpResponse, JsonResponse

logger = logging.getLogger("django.playmerge.traffic")

MAX_BODY = 11 * 1024 * 1024  # Two 5 MiB images plus multipart overhead
MAX_HEADER = 32 * 1024
MAX_CLIENTS = 4096


def client_key(peer):
    # Only the WSGI server may establish the peer. Never parse proxy headers here.
    try:
        addr = ip_address(peer)
    except ValueError:
        return "unknown"
    if isinstance(addr, IPv6Address):
        return addr.ipv4_mapped or int(addr) >> 64
    return addr


class Budget:
    def __init__(self, burst, rate, now):
        self.capacity = self.left = burst
        self.rate = rate
        self.updated = now

    def available(self, now):
        self.left = min(self.capacity, self.left + (now - self.updated) * self.rate)
        self.updated = now
        return self.left >= 1


class Gate:
    """Only debit admitted requests. Never hold the lock while running a view."""

    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = Lock()
        self.clients = OrderedDict()
        self.total = Budget(60, 25, clock())
        self.active = 0

    def enter(self, key, write):
        with self.lock:
            now = self.clock()
            pair = self.clients.get(key)
            if pair:
                general, writes = pair
                if not general.available(now) or (write and not writes.available(now)):
                    return 429
            if self.active >= 5 or not self.total.available(now):
                return 503
            if not pair:
                if len(self.clients) >= MAX_CLIENTS:
                    self.clients.popitem(last=False)
                general, writes = Budget(36, 4, now), Budget(16, 2, now)
                self.clients[key] = general, writes
            self.clients.move_to_end(key)
            general.left -= 1
            if write:
                writes.left -= 1
            self.total.left -= 1
            self.active += 1
            return 0

    def leave(self):
        with self.lock:
            self.active -= 1


class GuardLogFilter(logging.Filter):
    def filter(self, record):
        # Guard rejections are counted together instead of logged once per request.
        return not getattr(getattr(record, "request", None), "_traffic_denied", False)


class TrafficGuard:
    def __init__(self, get_response):
        self.get_response = get_response
        self.gate = Gate()
        self.counts = Counter()
        self.next_log = 0
        self.log_lock = Lock()

    def deny(self, request, status):
        request._traffic_denied = True
        with self.log_lock:
            self.counts[status] += 1
            now = monotonic()
            if now >= self.next_log:
                logger.warning(
                    "PlayMerge traffic rejections since last report %s", dict(self.counts)
                )
                self.counts.clear()
                self.next_log = now + 30

        code, message, wait = {
            413: ("TOO_LARGE", "Request too large. Reduce the upload size and try again.", 0),
            429: ("SLOW_DOWN", "Too many requests. Wait a second and try again.", 1),
            503: ("BUSY", "PlayMerge is busy. Wait 3 seconds and try again.", 3),
        }[status]
        if request.path_info.startswith("/api/"):
            response = JsonResponse({"code": code, "message": message}, status=status)
        else:
            # No template context, session access, scripts or automatic form resubmission.
            response = HttpResponse(
                '<!doctype html><html lang="en"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>PlayMerge</title><main style="margin:12vh auto;padding:24px;'
                'max-width:30em;font:18px/1.5 system-ui;color:#10204c">'
                '<strong style="color:#2449ed">PlayMerge</strong>'
                f'<h1>{message}</h1><a href="/matches/">Find a game</a></main></html>',
                status=status,
            )
        if wait:
            response["Retry-After"] = str(wait)
        response["Cache-Control"] = "no-store"
        response["X-Frame-Options"] = "DENY"
        return response

    def __call__(self, request):
        try:
            size = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = -1
        # Keep the lower cap on requests that cannot carry the two turf images.
        uploads = request.path_info == "/matches/new/" or (
            request.path_info.startswith("/matches/")
            and request.path_info.endswith("/host/meetup/")
        )
        if not 0 <= size <= (MAX_BODY if uploads else 6 * 1024 * 1024):
            return self.deny(request, 413)

        key = client_key(request.META.get("REMOTE_ADDR", ""))
        status = self.gate.enter(key, request.method not in ("GET", "HEAD", "OPTIONS"))
        if status:
            return self.deny(request, status)
        try:
            response = self.get_response(request)
            if response.status_code == 429:
                response.setdefault("Retry-After", "60")
                response["Cache-Control"] = "no-store"
            return response
        finally:
            self.gate.leave()
