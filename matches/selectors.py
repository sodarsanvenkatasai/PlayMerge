from datetime import datetime, time, timedelta

from django.db.models import F, Q, Sum
from django.utils import timezone
from django.utils.text import slugify

from .models import Match
from .rules import split
from .services import PENDING, roster


def visible(user):
    qs = Match.objects.all()
    if not user.is_authenticated:
        return qs.filter(hidden=False)
    return qs.filter(
        Q(hidden=False) | Q(host=user) | Q(bookings__leader=user) | Q(interests__leader=user)
    ).distinct()


def with_lineup(qs):
    live = Q(bookings__status="CONFIRMED")
    return qs.annotate(
        women_total=Sum("bookings__women", filter=live, default=0),
        men_total=Sum("bookings__men", filter=live, default=0),
    ).annotate(unreported=F("confirmed") - F("women_total") - F("men_total"))


def search(f):
    qs = Match.objects.filter(
        state="OPEN",
        hidden=False,
        cutoff_at__gt=timezone.now(),
    )
    needed = F("capacity") - (f.get("seats") or 1)
    if f.get("waitlist"):
        qs = qs.filter(confirmed__gt=needed, host_size__lte=needed)
    else:
        qs = qs.filter(confirmed__lte=needed)
    if f.get("city"):
        qs = qs.filter(city=slugify(f["city"]))
    if f.get("date"):
        start = timezone.make_aware(datetime.combine(f["date"], time.min))
        qs = qs.filter(starts_at__gte=start, starts_at__lt=start + timedelta(days=1))
    qs = with_lineup(qs)
    group = f.get("players")
    if group in Match.Audience.values:
        qs = qs.filter(audience=group)
    if group in ("WITH_WOMEN", "MIXED"):
        qs = qs.filter(women_total__gt=0)
    if group in ("WITH_MEN", "MIXED"):
        qs = qs.filter(men_total__gt=0)
    return qs.order_by("starts_at", "id")


def summary(m, user):
    before = m.state == "OPEN" and timezone.now() < m.cutoff_at
    host = user.pk == m.host_id
    b = roster(m).filter(leader=user).first() if user.is_authenticated else None
    active = (
        m.interests.filter(status__in=PENDING, leader=user).first()
        if user.is_authenticated
        else None
    )
    mine = None
    if b:
        dues = split(m.total_paise, roster(m).values_list("pk", "size"))
        mine = {
            "booking_id": b.id,
            "women": b.women,
            "men": b.men,
            "status": b.status,
            "size": b.size,
            "amount_paise": dues.get(b.id),
        }
    eligible = before and user.is_authenticated and not m.hidden and not host and not b
    return {
        "id": m.id,
        "state": m.state,
        "confirmed": m.confirmed,
        "capacity": m.capacity,
        "vacancies": m.vacancies if before else 0,
        "version": m.version,
        "hidden": m.hidden,
        "total_paise": m.total_paise,
        "cap_paise": m.cap_paise,
        "estimate_paise": m.estimate_paise,
        "full_share_paise": m.full_share_paise,
        "cutoff_at": m.cutoff_at.isoformat(),
        "mine": mine,
        "before": before,
        "can_join": bool(eligible and m.vacancies),
        "eligible": bool(eligible),
        "interest": active.status if active else None,
    }
