"""Every seat, invitation and ledger mutation takes the same parent match lock."""

import json
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .alerts import active, notify
from .models import Command, Due, Match, Meetup, Proof
from .rules import Offer, choose, fits, split

PENDING = ("ACTIVE", "INVITED")
HOST_ACTIONS = {"lock", "cancel", "complete", "receipts", "invites"}
FIELDS = {
    "bookings": {"size", "accepted_cap_paise"},
    "interests": {"size"},
    "withdraw": {"interest_id"},
    "invites": {"interest_ids", "version"},
    "leave": {"booking_id"},
    "lineup": {"booking_id", "women", "men"},
    "lock": set(),
    "cancel": {"reason"},
    "receipts": {"booking_id"},
    "complete": set(),
}


class Problem(Exception):
    def __init__(self, code, message, status=409, **data):
        super().__init__(message)
        self.status = status
        self.body = dict(code=code, message=message, **data)


def require(ok, code, message, status=409, **data):
    if not ok:
        raise Problem(code, message, status, **data)


def canonical(values):
    return {k: str(v) for k, v in values.items() if k != "request_id"}


def counts(data, size, audience):
    women, men = data.get("women", 0), data.get("men", 0)
    require(
        type(women) is int
        and type(men) is int
        and women >= 0
        and men >= 0
        and women + men <= size,
        "BAD_COUNTS",
        "Reported players cannot exceed your group size.",
        422,
    )
    require(
        not (audience == "WOMEN" and men or audience == "MEN" and women),
        "WRONG_GROUP",
        "Check your player counts against the match type.",
        422,
    )
    return {"women": women, "men": men}


def replay_payload(data):
    # Replay checks should not retain a history of a group's withdrawn information.
    result = data.copy()
    if "women" in result or "men" in result:
        group = [result.pop("women", 0), result.pop("men", 0)]
        result["lineup_digest"] = salted_hmac(
            "playmerge.lineup", json.dumps(group), algorithm="sha256"
        ).hexdigest()
    return result


@transaction.atomic
def publish(host, values, meetup=None, proof=None):
    payload = canonical(replay_payload(values))
    if proof:
        payload["proof_digest"] = salted_hmac(
            "playmerge.proof", proof, algorithm="sha256"
        ).hexdigest()
    if meetup:
        # Distinguish changed submissions without copying private fields into the replay log.
        payload["meetup_digest"] = salted_hmac(
            "playmerge.meetup", json.dumps(meetup, sort_keys=True), algorithm="sha256"
        ).hexdigest()
    data = {
        k: v for k, v in values.items() if k not in ("request_id", "total_inr", "women", "men")
    }
    count = values["host_size"]
    group = counts(values, count, values.get("audience", "ALL"))
    match, created = Match.objects.get_or_create(
        host=host,
        request_id=values["request_id"],
        defaults={
            **data,
            "publish_payload": payload,
            "confirmed": count,
            "total_paise": int(values["total_inr"] * 100),
            "cutoff_at": values["starts_at"] - timedelta(hours=1),
        },
    )
    require(
        match.publish_payload == payload,
        "KEY_REUSED",
        "This form was already used. Open a fresh form.",
    )
    if created:
        if proof:
            Proof.objects.create(match=match, jpeg=proof)
        if meetup:
            Meetup.objects.create(match=match, **meetup)
        match.bookings.create(
            leader=host, size=count, is_host=True, accepted_cap_paise=match.cap_paise, **group
        )
        match.events.create(version=1, kind="publish", actor=host, details={"size": count})
    return match


def roster(match):
    return match.bookings.filter(status="CONFIRMED").order_by("-is_host", "id")


def recommendations(match):
    if match.state != "OPEN" or match.hidden or timezone.now() >= match.cutoff_at:
        return []
    options = list(
        match.interests.filter(status="ACTIVE")
        .exclude(leader_id__in=roster(match).values("leader_id"))
        .select_related("leader")
        .order_by("id")
    )
    ids = set(choose(match.vacancies, [Offer(i.pk, i.size) for i in options]))
    return [i for i in options if i.pk in ids]


def record(m, actor, kind, info):
    m.version += 1
    m.save(update_fields=["confirmed", "version", "state", "hidden"])
    m.events.create(version=m.version, kind=kind, actor=actor, details=info)


def lock_roster(m, actor, now):
    if m.state in ("LOCKED", "COMPLETED"):
        return
    require(
        m.state == "OPEN" and now >= m.cutoff_at, "NOT_DUE", "This roster cannot be locked yet."
    )
    rows = list(roster(m))
    require(
        sum(x.size for x in rows) == m.confirmed,
        "COUNT_MISMATCH",
        "Staff must review this roster.",
    )
    amounts = split(m.total_paise, [(x.id, x.size) for x in rows])
    Due.objects.bulk_create(
        [
            Due(
                booking=x,
                amount_paise=amounts[x.id],
                paid=x.is_host,
                paid_at=now if x.is_host else None,
                paid_by_id=m.host_id if x.is_host else None,
            )
            for x in rows
        ]
    )
    m.interests.filter(status__in=PENDING).update(status="EXPIRED")
    m.state = "LOCKED"
    record(m, actor, "lock", {"seats": m.confirmed})
    notify(m, active(m), "Final contributions are ready")


def close_due():
    ids = list(
        Match.objects.filter(state="OPEN", cutoff_at__lte=timezone.now()).values_list(
            "id", flat=True
        )
    )
    closed = 0
    for pk in ids:
        with transaction.atomic():
            m = Match.objects.select_for_update().get(pk=pk)
            if m.state == "OPEN":
                lock_roster(m, None, timezone.now())
                closed += 1
    return closed


def check_payload(action, data):
    optional = {"bookings": {"women", "men", "eligibility"}, "interests": {"eligibility"}}.get(
        action, set()
    )
    require(
        action in FIELDS and set(data) - optional == FIELDS[action],
        "INVALID_FIELDS",
        "Check the submitted fields.",
        422,
    )
    for k, v in data.items():
        if k in ("women", "men"):
            valid = type(v) is int and 0 <= v <= 30
        elif k == "eligibility":
            valid = type(v) is int and v == 1
        elif k == "reason":
            valid = isinstance(v, str) and 0 < len(v.strip()) <= 200
        elif k == "interest_ids":
            valid = (
                isinstance(v, list)
                and 0 < len(v) <= 30
                and all(type(x) is int and 0 < x < 2**63 for x in v)
                and len(set(v)) == len(v)
            )
        else:
            valid = type(v) is int and 0 < v < 2**63 and (k != "size" or v <= 30)
        require(valid, "INVALID_FIELD", "Check " + k.replace("_", " ") + ".", 422)


@transaction.atomic
def execute(actor, pk, action, data, key):
    check_payload(action, data)
    m = Match.objects.select_for_update().get(pk=pk)
    host = actor.pk == m.host_id
    if action in HOST_ACTIONS:
        require(host, "FORBIDDEN", "Only the host can do that.", 403)
    stored = replay_payload(data)
    previous = Command.objects.filter(match=m, actor=actor, request_id=key).first()
    if previous:
        require(
            previous.action == action and previous.payload == stored,
            "KEY_REUSED",
            "That request ID is already in use.",
        )
        return previous.response, previous.http_status
    now = timezone.now()
    result = {}
    status = 200
    if action not in {"lock", "complete", "receipts"}:
        require(
            m.state == "OPEN" and now < m.cutoff_at, "CLOSED", "The booking window has closed."
        )
    if action in {"bookings", "interests", "invites"}:
        require(not m.hidden, "HIDDEN", "This match is unavailable.", 404)
    if action in {"bookings", "interests"}:
        require(
            not host and not roster(m).filter(leader=actor).exists(),
            "ALREADY_JOINED",
            "You have already joined.",
        )
        require(
            m.audience == "ALL" or data.get("eligibility") == 1,
            "CONFIRM_GROUP",
            "Please confirm that everyone in your group meets the match requirement.",
            422,
        )
        size = data["size"]
        pending = m.interests.filter(leader=actor, status__in=PENDING)
        if action == "bookings":
            require(
                data["accepted_cap_paise"] == m.cap_paise,
                "CAP_CHANGED",
                "Review the maximum share again.",
            )
            require(
                fits(m.capacity, m.confirmed, size),
                "GROUP_TOO_LARGE",
                f"Only {m.vacancies} places remain. No seats were booked.",
                vacancies=m.vacancies,
                version=m.version,
            )
            b = m.bookings.create(
                leader=actor,
                size=size,
                accepted_cap_paise=m.cap_paise,
                **counts(data, size, m.audience),
            )
            pending.update(status="FULFILLED")
            m.confirmed += size
            notify(m, [actor.pk], "Booking confirmed")
            notify(m, [m.host_id], "A group joined your game")
            result = {"booking_id": b.pk, "size": size}
        else:
            require(
                size <= m.capacity - m.host_size,
                "INVALID_SIZE",
                "This group could never fit this match.",
                422,
            )
            require(
                not pending.exists(), "ACTIVE_INTEREST", "Withdraw your current request first."
            )
            interest = m.interests.create(leader=actor, size=size)
            result = {"interest_id": interest.pk}
            notify(m, [m.host_id], "New request to play")
        status = 201
    elif action == "invites":
        ids = data["interest_ids"]
        require(
            m.version == data["version"],
            "STALE_LIST",
            "Refresh to review the latest group suggestions.",
        )
        entries = m.interests.filter(id__in=ids, status="ACTIVE")
        sizes = list(entries.values_list("size", flat=True))
        require(
            len(sizes) == len(ids) and sum(sizes) <= m.vacancies,
            "NO_FIT",
            "Groups no longer fit.",
        )
        notify(m, entries.values_list("leader_id", flat=True), "You are invited to play")
        entries.update(status="INVITED", invited_at=now)
        result = {"interest_ids": ids}
    elif action == "withdraw":
        changed = m.interests.filter(
            pk=data["interest_id"], leader=actor, status__in=PENDING
        ).update(status="WITHDRAWN")
        require(changed, "NO_INTEREST", "No matching request.", 404)
    elif action == "lineup":
        b = roster(m).filter(pk=data["booking_id"], leader=actor).first()
        require(b, "NO_BOOKING", "Only the booking leader can edit their own group.", 404)
        roster(m).filter(pk=b.pk).update(**counts(data, b.size, m.audience))
    elif action == "leave":
        b = roster(m).filter(pk=data["booking_id"], leader=actor, is_host=False).first()
        require(b, "NO_BOOKING", "No matching guest booking.", 404)
        b.status = "LEFT"
        b.left_at = now
        b.women = b.men = 0
        b.save(update_fields=["status", "left_at", "women", "men"])
        m.confirmed -= b.size
        b.contact_phone = ""
        b.contact_whatsapp = False
        b.save(update_fields=["contact_phone", "contact_whatsapp"])
        notify(m, [m.host_id], "A group left your game")
    elif action == "cancel":
        notify(
            m,
            set(active(m))
            | set(m.interests.filter(status__in=PENDING).values_list("leader_id", flat=True)),
            "Match cancelled",
        )
        roster(m).update(
            status="CANCELLED",
            left_at=now,
            contact_phone="",
            contact_whatsapp=False,
            women=0,
            men=0,
        )
        m.interests.filter(status__in=PENDING).update(status="EXPIRED")
        m.confirmed = 0
        m.state = "CANCELLED"
    elif action == "lock":
        lock_roster(m, actor, now)
    elif action == "receipts":
        require(m.state in ("LOCKED", "COMPLETED"), "NOT_LOCKED", "Lock the roster first.")
        due = Due.objects.filter(
            booking_id=data["booking_id"], booking__match=m, booking__is_host=False
        ).first()
        require(due, "NO_DUE", "No matching guest contribution.", 404)
        if not due.paid:
            due.paid = True
            due.paid_by = actor
            due.paid_at = now
            due.save(update_fields=["paid", "paid_by", "paid_at"])
            record(m, actor, action, data)
            notify(m, [due.booking.leader_id], "Host confirmed payment")
        result = {"paid": True}
    elif action == "complete":
        require(
            m.state == "LOCKED" and now >= m.ends_at,
            "NOT_FINISHED",
            "Wait until play ends and the roster is locked.",
        )
        m.state = "COMPLETED"
        roster(m).update(contact_phone="", contact_whatsapp=False)
        notify(m, active(m), "Match finished. Rate your teammates")
    if action not in ("lock", "receipts"):
        record(
            m,
            actor,
            action,
            {**{k: v for k, v in data.items() if k not in ("women", "men")}, **result},
        )
    result.update(
        confirmed=m.confirmed, vacancies=m.vacancies, version=m.version, state=m.state
    )
    Command.objects.create(
        match=m,
        actor=actor,
        request_id=key,
        action=action,
        payload=stored,
        response=result,
        http_status=status,
    )
    return result, status
