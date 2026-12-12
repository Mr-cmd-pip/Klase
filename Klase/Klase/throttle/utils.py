import datetime

from django.conf import settings

from .models import AdminLoginEvent, FailedLogin

LIMIT = 5                                  # failed attempts allowed ...
WINDOW = datetime.timedelta(minutes=15)    # ... within this long, then the account key is locked until the oldest ages out


def key_for(scope, identifier):
    return f'{scope}:{(identifier or "").strip().lower()}'[:255]


def blocked_for(key, limit=LIMIT):
    """Seconds until another attempt is allowed, or 0 if the key is not locked."""
    now = datetime.datetime.now()
    FailedLogin.objects.filter(created__lt=now - WINDOW).delete()  # also keeps the table small
    recent = list(FailedLogin.objects.filter(key=key).order_by('-created').values_list('created', flat=True)[:limit])
    if len(recent) < limit:
        return 0
    return max(1, int((recent[-1] + WINDOW - now).total_seconds()))


def record_failure(key):
    FailedLogin.objects.create(key=key, created=datetime.datetime.now())


def clear(key):
    FailedLogin.objects.filter(key=key).delete()


def message(seconds):
    minutes = max(1, -(-seconds // 60))
    return f'Too many failed attempts. Try again in {minutes} minute{"s" if minutes != 1 else ""}.'


# --- sign-in counters ----------------------------------------------------------------------------------------
# Three counters, so one person cannot lock a real admin out from elsewhere (key 1 is per username AND address),
# and one address cannot spray many usernames (key 2) or one username across many addresses (key 3).
USER_LIMIT = 30  # failures for one username across all addresses
AUDIT_KEEP = datetime.timedelta(days=90)


def client_ip(request):
    """Caller's address. Behind Vercel the first X-Forwarded-For entry is set by the platform, so it is trusted only when DEBUG is off."""
    if settings.TRUST_PROXY_IP:
        first = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
        if first:
            return first[:45]
    return request.META.get('REMOTE_ADDR', '')[:45]


def login_keys(scope, identifier, ip, ip_limit):
    """[(key, limit), ...] - the first one is the only one a successful login clears."""
    return [(key_for(scope, f'{identifier}|{ip}'), LIMIT),
            (key_for(f'{scope}-ip', ip), ip_limit),
            (key_for(f'{scope}-user', identifier), USER_LIMIT)]


def admin_keys(username, ip):
    return login_keys('admin', username, ip, settings.ADMIN_LOGIN_IP_LIMIT)


def user_keys(email, ip):
    """Student and instructor sign-in. Per-address limit is higher than the admin one: a school can share one address."""
    return login_keys('login', email, ip, settings.LOGIN_IP_LIMIT)


def longest_wait(keys):
    return max((blocked_for(k, lim) for k, lim in keys), default=0)


def log_admin_event(request, username, outcome):
    now = datetime.datetime.now()
    ip = client_ip(request)
    username = (username or '')[:150]
    if outcome == AdminLoginEvent.LOCKED and AdminLoginEvent.objects.filter(
            outcome=outcome, ip=ip, username=username, created__gt=now - datetime.timedelta(minutes=1)).exists():
        return  # a blocked client hammering the page should not flood the log
    AdminLoginEvent.objects.create(created=now, username=username, ip=ip, outcome=outcome,
                                   user_agent=request.META.get('HTTP_USER_AGENT', '')[:200])
    if outcome == AdminLoginEvent.SUCCESS:
        AdminLoginEvent.objects.filter(created__lt=now - AUDIT_KEEP).delete()
