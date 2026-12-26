from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.contrib.auth.models import User
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from matches.services import Problem, execute, publish, roster


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row lock tests")
class ParallelBookingTests(TransactionTestCase):
    def setUp(self):
        self.host, self.a, self.b = [
            User.objects.create_user(x) for x in ("host", "left", "right")
        ]
        start = timezone.now() + timedelta(days=1)
        self.match = publish(
            self.host,
            {
                "request_id": uuid4(),
                "city": "hyd",
                "venue": "Field",
                "area": "West",
                "starts_at": start,
                "ends_at": start + timedelta(hours=1),
                "host_size": 6,
                "capacity": 10,
                "total_inr": Decimal(2000),
            },
        )

    def race(self, size, repeat=False):
        gate = Barrier(2)
        m = self.match
        first = uuid4()

        def attempt(pk):
            close_old_connections()
            try:
                actor = User.objects.get(pk=pk)
                gate.wait(timeout=8)
                return execute(
                    actor,
                    m.pk,
                    "bookings",
                    {"size": size, "accepted_cap_paise": m.cap_paise},
                    first if repeat else uuid4(),
                )[1]
            except Problem as e:
                return e.status
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(attempt, [self.a.id, self.a.id if repeat else self.b.id]))
        m.refresh_from_db()
        self.assertEqual(sum(r.size for r in roster(m)), m.confirmed)
        return sorted(result)

    def test_one_of_two_threes(self):
        self.assertEqual(self.race(3), [201, 409])
        self.assertEqual(self.match.confirmed, 9)
        self.assertEqual(roster(self.match).count(), 2)

    def test_two_pairs_fit(self):
        self.assertEqual(self.race(2), [201, 201])
        self.assertEqual(self.match.confirmed, 10)

    def test_concurrent_replay(self):
        self.assertEqual(self.race(2, True), [201, 201])
        self.assertEqual(self.match.confirmed, 8)
