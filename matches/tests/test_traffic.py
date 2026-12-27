"""Deterministic admission tests. No HTTP load is sent to any site."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from config.traffic import MAX_BODY, MAX_CLIENTS, Gate, TrafficGuard, client_key


class TrafficTests(SimpleTestCase):
    def setUp(self):
        self.now = 0
        self.gate = Gate(clock=lambda: self.now)
        self.factory = RequestFactory()

    def attempt(self, key, write=False):
        status = self.gate.enter(key, write)
        if not status:
            self.gate.leave()
        return status

    def test_one_lakh_instant_reads(self):
        counts = Counter(self.attempt("one") for _ in range(100_000))
        self.assertEqual(counts, {0: 36, 429: 99_964})
        self.assertEqual(self.attempt("other"), 0)
        self.now += 0.25
        self.assertEqual(self.attempt("one"), 0)
        self.assertEqual(self.attempt("one"), 429)

    def test_one_lakh_distinct_peers(self):
        counts = Counter(self.attempt(i) for i in range(100_000))
        self.assertEqual(counts, {0: 60, 503: 99_940})
        self.assertEqual(len(self.gate.clients), 60)
        self.now += 1
        self.assertEqual(sum(self.attempt(i) == 0 for i in range(100)), 25)

    def test_bounded_memory(self):
        for key in range(MAX_CLIENTS + 10):
            self.now += 1
            self.assertEqual(self.attempt(key), 0)
        self.assertEqual(len(self.gate.clients), MAX_CLIENTS)

    def test_write_budget_preserves_reads(self):
        self.assertEqual([self.attempt("one", True) for _ in range(16)], [0] * 16)
        self.assertEqual(self.attempt("one", True), 429)
        self.assertEqual(self.attempt("one"), 0)
        self.now += 0.5
        self.assertEqual(self.attempt("one", True), 0)

    def test_atomic_concurrent_admission(self):
        start = Barrier(12)
        admitted = Barrier(12)

        def attempt(key):
            start.wait(timeout=10)
            status = self.gate.enter(key, True)
            admitted.wait(timeout=10)
            if not status:
                self.gate.leave()
            return status

        with ThreadPoolExecutor(max_workers=12) as pool:
            self.assertEqual(Counter(pool.map(attempt, range(12))), {0: 5, 503: 7})
        self.assertEqual(self.gate.active, 0)

    def test_exception_releases_slot(self):
        def broken(request):
            raise RuntimeError("view error")

        guard = TrafficGuard(broken)
        with self.assertRaises(RuntimeError):
            guard(self.factory.get("/matches/"))
        self.assertEqual(guard.gate.active, 0)

    def test_same_peer_and_forged_headers(self):
        self.assertEqual(client_key("::ffff:192.0.2.1"), client_key("192.0.2.1"))
        self.assertEqual(client_key("2001:db8::1"), client_key("2001:db8::2"))
        guard = TrafficGuard(lambda request: HttpResponse())
        guard.gate = self.gate
        for n in range(37):
            response = guard(self.factory.get("/matches/", HTTP_X_FORWARDED_FOR=f"192.0.2.{n}"))
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "1")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_rejected_writes_never_reach_session_or_database(self):
        # SimpleTestCase forbids all database access, even a session lookup.
        self.client.cookies["sessionid"] = "a" * 32
        for action in ("bookings", "receipts"):
            for status, delay in ((429, "1"), (503, "3")):
                with patch.object(Gate, "enter", return_value=status):
                    response = self.client.post(
                        f"/api/matches/1/{action}/", {}, content_type="application/json"
                    )
                self.assertEqual(response.status_code, status)
                self.assertEqual(response["Retry-After"], delay)
                self.assertIn("message", response.json())
                self.assertFalse(response.cookies)

    def test_large_request_rejected_before_body_handling(self):
        request = self.factory.post("/matches/new/")
        request.META["CONTENT_LENGTH"] = str(MAX_BODY + 1)
        guard = TrafficGuard(lambda request: self.fail("Reached view"))
        self.assertEqual(guard(request).status_code, 413)
        self.assertEqual(len(guard.gate.clients), 0)
