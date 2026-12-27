from django import template

register = template.Library()


@register.filter
def rupees(value):
    paise = int(value or 0)
    whole, decimal = divmod(paise, 100)
    return f"₹{whole:,}" + (f".{decimal:02d}" if decimal else "")


@register.filter
def cityname(value):
    return value.replace("-", " ").title()


@register.filter
def seat_range(m):
    return range(1, m.capacity + 1)


@register.simple_tag
def live_endpoint(match, booking=None, payment_only=False):
    from matches.live import endpoint

    if not match:
        return ""
    return endpoint(
        f"chat-{booking.pk}-{int(bool(payment_only))}" if booking else f"match-{match.pk}"
    )
