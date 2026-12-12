import datetime

from .models import FailedLogin

LIMIT = 5                                  # failed attempts allowed ...
WINDOW = datetime.timedelta(minutes=15)    # ... within this long, then the account key is locked until the oldest ages out


def key_for(scope, identifier):
    return f'{scope}:{(identifier or "").strip().lower()}'[:255]


def blocked_for(key):
    """Seconds until another attempt is allowed, or 0 if the key is not locked."""
    now = datetime.datetime.now()
    FailedLogin.objects.filter(created__lt=now - WINDOW).delete()  # also keeps the table small
    recent = list(FailedLogin.objects.filter(key=key).order_by('-created').values_list('created', flat=True)[:LIMIT])
    if len(recent) < LIMIT:
        return 0
    return max(1, int((recent[-1] + WINDOW - now).total_seconds()))


def record_failure(key):
    FailedLogin.objects.create(key=key, created=datetime.datetime.now())


def clear(key):
    FailedLogin.objects.filter(key=key).delete()


def message(seconds):
    minutes = max(1, -(-seconds // 60))
    return f'Too many failed attempts. Try again in {minutes} minute{"s" if minutes != 1 else ""}.'
