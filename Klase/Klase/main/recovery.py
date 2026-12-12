import hashlib

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from throttle import utils as throttle

from .models import Instructor, Student

SALT = 'klase-password-reset'
MODELS = {'student': Student, 'instructor': Instructor}


def _fingerprint(user):
    # tied to the current password hash, so a link stops working as soon as the password changes (single use)
    return hashlib.sha256(user.password.encode()).hexdigest()[:16]


def make_token(role, user):
    pk = user.pk
    return signing.dumps({'r': role, 'i': str(pk), 'f': _fingerprint(user)}, salt=SALT)


def read_token(token):
    """Return (role, user) for a valid, unexpired, unused link; otherwise (None, None)."""
    try:
        data = signing.loads(token, salt=SALT, max_age=settings.RESET_LINK_MAX_AGE)
        model = MODELS[data['r']]
        user = model.objects.filter(pk=data['i']).first()
    except (signing.BadSignature, KeyError, ValueError, ValidationError):
        return None, None
    if user is None or data.get('f') != _fingerprint(user):
        return None, None
    return data['r'], user


def _send(role, user):
    if not (settings.SITE_URL or settings.DEBUG):
        return  # no trusted base URL: send nothing rather than build a link from the Host header
    base = settings.SITE_URL or 'http://localhost:8000'
    link = base + reverse('password_reset', args=[make_token(role, user)])
    minutes = settings.RESET_LINK_MAX_AGE // 60
    send_mail('Reset your Klase password',
              f'Hi {user.name},\n\nUse this link to choose a new password. It works once and expires in {minutes} minutes:\n\n{link}\n\n'
              'If you did not ask for this, you can ignore this email; your password has not changed.\n\nKlase',
              None, [user.email], fail_silently=True)


@require_http_methods(['GET', 'POST'])
def forgot(request):
    error = ''
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()[:100]
        # every request counts, whether or not the account exists, so the limit leaks nothing
        keys = [(throttle.key_for('forgot', email), 3), (throttle.key_for('forgot-ip', throttle.client_ip(request)), 20)]
        wait = throttle.longest_wait(keys)
        if wait:
            error = throttle.message(wait)
        else:
            for key, _ in keys:
                throttle.record_failure(key)
            if email:
                for role, model in MODELS.items():
                    for user in model.objects.filter(email__iexact=email):
                        _send(role, user)
                return redirect('password_forgot_sent')
            error = 'Enter your email address.'
    return render(request, 'recovery/forgot.html', {'error': error})


def forgot_sent(request):
    return render(request, 'recovery/sent.html')


@require_http_methods(['GET', 'POST'])
def reset(request, token):
    role, user = read_token(token)
    if not user:
        return render(request, 'recovery/invalid.html', status=400)
    errors = []
    if request.method == 'POST':
        new, again = request.POST.get('password', ''), request.POST.get('confirm_password', '')
        if new != again:
            errors.append('The two passwords do not match.')
        else:
            try:
                validate_password(new, user=user)
            except ValidationError as e:
                errors.extend(e.messages)
        if not errors:
            user.password = make_password(new)
            user.save(update_fields=['password'])
            return redirect('password_reset_done')
    return render(request, 'recovery/reset.html', {'errors': errors})


def reset_done(request):
    return render(request, 'recovery/done.html')
