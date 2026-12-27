from urllib.parse import urlencode
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Max, Q
from django.forms.models import model_to_dict
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .alerts import active as active_groups
from .alerts import notify
from .extras import payment
from .forms import ChatForm, Filters, MeetupForm, ProofForm, ScheduleForm
from .models import (
    Booking,
    ChatMessage,
    Due,
    Interest,
    Match,
    Meetup,
    Preferences,
    Proof,
    Review,
)
from .recovery import KEY as EMAIL_CHALLENGE_KEY
from .recovery import SignupForm
from .selectors import search, summary, visible, with_lineup
from .services import PENDING, Problem, publish, recommendations, record, roster


def csrf_failed(request, reason=""):
    if request.path.startswith("/api/"):
        return JsonResponse(
            {"code": "CSRF", "message": "Refresh this page before trying again."}, status=403
        )
    return render(request, "403.html", status=403)


def limited(request, label, limit):
    key = f"pm:{label}:{request.user.pk or request.META.get('REMOTE_ADDR', 'local')}"
    if cache.add(key, 1, 60):
        return False
    try:
        return cache.incr(key) > limit
    except ValueError:
        return False


class Login(LoginView):
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        if limited(request, "login", 25):
            return HttpResponse("Too many attempts. Try again in a minute.", status=429)
        return super().post(request, *args, **kwargs)


class PlayerLogin(Login):
    def get_success_url(self):
        # Player sign-ins always land on the dashboard, including links with ?next=.
        return reverse("mine")


@never_cache
@require_http_methods(["GET", "POST"])
def signup(request):
    if request.user.is_authenticated:
        return redirect("mine")
    form = SignupForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and limited(request, "signup", 8):
        form.add_error(None, "Wait a minute before registering again.")
    elif request.method == "POST" and form.is_valid():
        with transaction.atomic():
            player = form.save()
            Preferences.objects.update_or_create(
                user=player, defaults={"pending_email": form.cleaned_data["recovery_email"]}
            )
        request.session.pop(EMAIL_CHALLENGE_KEY, None)
        request.session.cycle_key()
        messages.success(request, "Account created. Sign in with your username and password.")
        return redirect("login")
    return render(request, "registration/signup.html", {"form": form})


@require_GET
def list_view(request):
    form = Filters(request.GET)
    games = search(form.cleaned_data) if form.is_valid() else Match.objects.none()
    if request.user.is_authenticated:
        games = games.exclude(host=request.user)
    sizes = [6, 12, 24]
    per_page = (
        int(request.GET["limit"]) if request.GET.get("limit") in ("6", "12", "24") else 12
    )
    page = Paginator(games, per_page).get_page(request.GET.get("page"))
    args = request.GET.copy()
    args.pop("page", None)
    toggle = args.copy()
    if "waitlist" in toggle:
        toggle.pop("waitlist")
    else:
        toggle["waitlist"] = "1"
    return render(
        request,
        "matches/list.html",
        {
            "matches": page.object_list,
            "search_size": form.cleaned_data.get("seats", 1),
            "page_obj": page,
            "filters": form,
            "query": args.urlencode(),
            "toggle": toggle.urlencode(),
            "waiting": form.cleaned_data.get("waitlist"),
            "filtered": any(args.get(k) for k in ("city", "date", "players"))
            or args.get("seats", "1") != "1",
            "per_page": per_page,
            "limits": sizes,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def create(request):
    meeting_form = MeetupForm(request.POST if request.method == "POST" else None)
    proof_form = ProofForm(request.POST or None, request.FILES or None)
    form = ScheduleForm(
        request.POST if request.method == "POST" else None, initial={"request_id": uuid4()}
    )
    if request.method == "POST" and limited(request, "publish", 15):
        form.add_error(None, "Wait a minute before publishing another match.")
    elif request.method == "POST" and all(
        [form.is_valid(), meeting_form.is_valid(), proof_form.is_valid()]
    ):
        try:
            m = publish(
                request.user,
                form.cleaned_data,
                meeting_form.cleaned_data,
                proof_form.cleaned_data["proof"],
                payment_picture=proof_form.cleaned_data["payment_picture"],
                share_payment=proof_form.cleaned_data["share_payment"],
            )
        except Problem as e:
            form.add_error(None, str(e))
        else:
            return HttpResponse(
                status=303, headers={"Location": reverse("detail", args=[m.pk])}
            )
    return render(
        request,
        "matches/new.html",
        {"form": form, "meeting_form": meeting_form, "proof_form": proof_form},
    )


@never_cache
@require_GET
def detail(request, pk):
    m = get_object_or_404(
        with_lineup(Match.objects.filter(pk__in=visible(request.user).values("pk"))), pk=pk
    )
    s = summary(m, request.user)
    active = m.interests.filter(leader_id=request.user.pk, status__in=PENDING).first()
    raw = request.GET.get("seats", "")
    selected = (
        int(raw)
        if raw.isascii()
        and raw.isdigit()
        and 0 < len(raw) <= 2
        and 1 <= int(raw) <= m.capacity - m.host_size
        else active.size
        if active
        else 1
    )
    reason = (
        m.events.filter(kind__in=["cancel", "emergency"]).first()
        if s["state"] == "CANCELLED"
        else None
    )
    return render(
        request,
        "matches/detail.html",
        {
            "match": m,
            "summary": s,
            "selected": selected,
            "has_settlement": Due.objects.filter(
                booking__match=m, booking__leader_id=request.user.pk
            ).exists(),
            "host_score": Review.objects.filter(player_id=m.host_id).aggregate(
                average=Avg("score"), total=Count("pk")
            ),
            "contact_shared": bool(
                s["mine"]
                and m.bookings.filter(pk=s["mine"]["booking_id"])
                .exclude(contact_phone="")
                .exists()
            ),
            "mine": s["mine"],
            "meeting": meeting_details(m, m.host_id == request.user.pk)
            if s["mine"] and m.state in ("OPEN", "LOCKED") and m.ends_at > timezone.now()
            else None,
            "can_join": s["can_join"],
            "sizes": range(1, s["vacancies"] + 1),
            "cap_inr": f"{m.cap_paise / 100:.2f}",
            "interest": active,
            "host": m.host_id == request.user.pk,
            "all_sizes": range(1, m.capacity - m.host_size + 1),
            "reason": reason.details.get("reason")
            if reason and m.bookings.filter(leader_id=request.user.pk).exists()
            else None,
        },
    )


@login_required
@never_cache
@require_GET
def mine(request):
    user = request.user
    current = ["OPEN", "LOCKED"]
    now = timezone.now()
    bookings = Booking.objects.filter(leader=user, is_host=False).select_related("match")
    hosted = (
        Match.objects.filter(host=user, state__in=current, ends_at__gt=now)
        .annotate(chat_count=Count("bookings__chat", filter=Q(bookings__status="CONFIRMED")))
        .order_by("starts_at")
    )
    joined = (
        bookings.filter(status="CONFIRMED", match__state__in=current, match__ends_at__gt=now)
        .annotate(chat_count=Count("chat"))
        .order_by("match__starts_at")
    )
    invitations = (
        Interest.objects.filter(
            leader=user,
            status__in=PENDING,
            match__state="OPEN",
            match__cutoff_at__gt=timezone.now(),
        )
        .select_related("match")
        .order_by("match__starts_at")
    )
    latest = (
        Booking.objects.filter(leader=user)
        .values("match_id")
        .annotate(last=Max("pk"))
        .values("last")
    )
    history = Booking.objects.filter(pk__in=latest).exclude(
        status="CONFIRMED", match__state__in=current, match__ends_at__gt=now
    )
    return render(
        request,
        "matches/mine.html",
        {
            "hosted": hosted,
            "joined": joined,
            "invitations": invitations,
            "history": history.select_related("match").order_by("-joined_at"),
        },
    )


@login_required
@never_cache
@require_GET
def host(request, pk):
    m = get_object_or_404(with_lineup(Match.objects.all()), pk=pk)
    if m.host_id != request.user.pk:
        raise PermissionDenied
    return render(
        request,
        "matches/host.html",
        {
            "match": m,
            "bookings": roster(m).select_related("leader").annotate(chat_count=Count("chat")),
            "meeting": meeting_details(m, True)
            if m.state in ("OPEN", "LOCKED") and m.ends_at > timezone.now()
            else None,
            "has_settlement": Due.objects.filter(booking__match=m).exists(),
            "interests": m.interests.filter(status__in=PENDING).select_related("leader"),
            "suggestions": recommendations(m),
            "now": timezone.now(),
        },
    )


@login_required
@never_cache
@require_GET
def settlement(request, pk):
    m = get_object_or_404(visible(request.user), pk=pk)
    is_host = m.host_id == request.user.pk
    if (
        not m.bookings.filter(leader=request.user)
        .filter(Q(status="CONFIRMED") | Q(due__isnull=False))
        .exists()
    ):
        raise PermissionDenied
    if m.state not in ("LOCKED", "COMPLETED", "CANCELLED"):
        return redirect("detail", pk=pk)
    dues = (
        Due.objects.filter(booking__match=m)
        .select_related("booking__leader", "booking__match")
        .defer("evidence")
        .annotate(has_evidence=Q(evidence__isnull=False))
        .order_by("booking_id")
    )
    if not is_host:
        dues = dues.filter(booking__leader=request.user)
    from .gateway import enabled

    online = enabled(m)
    return render(
        request,
        "matches/settlement.html",
        {
            "match": m,
            "dues": dues,
            "is_host": is_host,
            "gateway": online,
            "payment": None if is_host or online else payment(m, dues),
            "upi_id": getattr(getattr(m, "meetup", None), "upi_id", "") if is_host else "",
            "outstanding": sum(row.amount_paise for row in dues if row.collectible),
            "now": timezone.now(),
        },
    )


def proof_status(match):
    # Avoid loading either image just to show its link.
    return (
        Proof.objects.filter(match=match)
        .annotate(has_payment=Q(payment_jpeg__isnull=False))
        .values("has_payment", "share_payment", "uploaded_at")
        .first()
    )


def meeting_details(match, is_host):
    saved = proof_status(match)
    # Called only after checking active booking or ownership. Never add to public summaries.
    info = Meetup.objects.filter(match=match).first()
    pin = info.map_pin if info else ""
    address = info.address if info else ""
    area = match.area + ", " + match.city.replace("-", " ").title()
    if pin.startswith("https://"):
        maps = pin
    else:
        query = pin or (address + ", " + area if address else area)
        maps = "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": query})
    return {
        "address": address,
        "proof": bool(saved),
        "payment_picture": bool(
            saved and saved["has_payment"] and (is_host or saved["share_payment"])
        ),
        "shared_picture": bool(saved and saved["share_payment"]),
        "authority_name": info.authority_name if info else "",
        "authority_phone": info.authority_phone if info else "",
        "directions": "https://www.google.com/maps/dir/?"
        + urlencode(
            {
                "api": 1,
                "destination": pin
                if pin and not pin.startswith("https://")
                else address + ", " + area,
            }
        )
        if address
        else "",
        "maps": maps,
        "pin": bool(pin),
        "phone": info.phone if info else "",
        "whatsapp": "https://wa.me/" + info.phone[1:]
        if info and info.whatsapp and info.phone
        else "",
        "host": match.host.username,
    }


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def meetup_edit(request, pk):
    match = get_object_or_404(Match, pk=pk, host=request.user, state__in=("OPEN", "LOCKED"))
    info = Meetup.objects.filter(match=match).first()
    form = MeetupForm(
        request.POST if request.method == "POST" else None,
        initial=model_to_dict(info) if info else None,
    )
    saved = proof_status(match)
    proof_form = ProofForm(
        request.POST if request.method == "POST" else None,
        request.FILES or None,
        existing=saved,
    )
    if request.method == "POST" and all([form.is_valid(), proof_form.is_valid()]):
        with transaction.atomic():
            match = get_object_or_404(
                Match.objects.select_for_update(),
                pk=pk,
                host=request.user,
                state__in=("OPEN", "LOCKED"),
            )
            current = Meetup.objects.filter(match=match).first()
            if (
                match.state == "LOCKED"
                and current
                and current.upi_id
                and current.upi_id != form.cleaned_data["upi_id"]
            ):
                messages.error(request, "A saved UPI ID cannot change once the roster locks.")
                return redirect("meetup_edit", pk=pk)
            latest = proof_status(match)
            if (
                latest
                and (latest["has_payment"] or proof_form.has_payment)
                and (request.POST.get("proof_version") != latest["uploaded_at"].isoformat())
            ):
                messages.error(
                    request,
                    "The saved images changed. Check the latest pictures and try again.",
                )
                return redirect("meetup_edit", pk=pk)
            if latest:
                saved_images = Proof.objects.get(match=match)
                left = proof_form.cleaned_data["proof"] or bytes(saved_images.jpeg)
                right = proof_form.cleaned_data["payment_picture"] or bytes(
                    saved_images.payment_jpeg or b""
                )
                if left == right:
                    messages.error(
                        request, "Choose two different images for the receipt and payment."
                    )
                    return redirect("meetup_edit", pk=pk)
            Meetup.objects.update_or_create(match=match, defaults=form.cleaned_data)
            uploads = proof_form.cleaned_data
            changes = {}
            if uploads["proof"]:
                changes["jpeg"] = uploads["proof"]
            if uploads["payment_picture"]:
                changes.update(
                    payment_jpeg=uploads["payment_picture"],
                    share_payment=uploads["share_payment"],
                )
            elif proof_form.has_payment:
                changes["share_payment"] = uploads["share_payment"]
            if changes:
                Proof.objects.update_or_create(match=match, defaults=changes)
            notify(
                match,
                set(active_groups(match)) - {match.host_id},
                "The host updated match details",
            )
            record(match, request.user, "meetup", {})
        messages.success(request, "Contact and directions updated for confirmed groups.")
        return redirect("host", pk=pk)
    return render(
        request,
        "matches/meetup.html",
        {
            "match": match,
            "meeting_form": form,
            "proof_form": proof_form,
            "has_proof": bool(saved),
            "proof_version": saved["uploaded_at"].isoformat() if saved else "",
        },
    )


def conversation(match, user, booking_id, payment_only):
    if payment_only:
        dues = (
            Due.objects.filter(booking__match=match, booking__is_host=False)
            .select_related("booking__match", "booking__leader")
            .defer("evidence")
        )
        if match.host_id != user.pk:
            dues = dues.filter(booking__leader=user)
        due = get_object_or_404(dues, booking_id=booking_id)
        if not due.needs_chat:
            from django.http import Http404

            raise Http404
        return due.booking
    groups = roster(match).filter(is_host=False).select_related("leader")
    if match.host_id != user.pk:
        groups = groups.filter(leader=user)
    return get_object_or_404(groups, pk=booking_id)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def chat(request, pk, booking_id, payment_only=False):
    active = {"pk": pk}
    if not payment_only:
        active.update(state__in=("OPEN", "LOCKED"), ends_at__gt=timezone.now())
    match = get_object_or_404(Match, **active)
    booking = conversation(match, request.user, booking_id, payment_only)
    form = ChatForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        if limited(request, "chat", 30):
            form.add_error(None, "Wait a minute before sending more messages.")
        else:
            with transaction.atomic():
                match = get_object_or_404(Match.objects.select_for_update(), **active)
                booking = conversation(match, request.user, booking_id, payment_only)
                ChatMessage.objects.create(
                    booking=booking,
                    payment_only=payment_only,
                    sender=request.user,
                    text=form.cleaned_data["text"],
                )
                from .live import signal

                signal(f"chat-{booking.pk}-{int(payment_only)}")
                notify(
                    match,
                    [booking.leader_id if match.host_id == request.user.pk else match.host_id],
                    "New private message",
                )
        return redirect("chat", pk=pk, booking_id=booking_id)
    host = match.host_id == request.user.pk
    rows = (
        booking.chat.filter(payment_only=payment_only)
        .select_related("sender")
        .order_by("-id")[:100]
    )
    return render(
        request,
        "matches/chat.html",
        {
            "match": match,
            "booking": booking,
            "payment_only": payment_only,
            "host": host,
            "other": booking.leader if host else match.host,
            "lines": list(reversed(rows)),
            "form": form,
        },
    )
