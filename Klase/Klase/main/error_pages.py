"""Friendly error pages: one reusable template, copy kept here, role-aware buttons.

Everything in this module must keep working while the app is broken, so it reads only the
session (no database) and never prints exception details. The page shows a short error ID that
matches a line in the server log.
"""
import datetime
import logging
import secrets

from django.conf import settings
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

logger = logging.getLogger(__name__)

# key -> status, icon, code, title, message. Buttons are added per visitor in render_error().
PAGES = {
    'not_found': dict(status=404, icon='compass', code='404', title="We can't find that page.",
                      message='The link may be old or mistyped. Search for a course, or head back to where you were.'),
    'forbidden': dict(status=403, icon='lock', code='403', title="You don't have access to this page.",
                      message="It belongs to a course or area your account isn't part of. If you think that's a mistake, let us know."),
    'csrf': dict(status=403, icon='timer', code='403', title='This page timed out.',
                 message='For your safety, forms expire after a while. Nothing was saved. Go back, refresh the page and try again.'),
    'bad_request': dict(status=400, icon='help', code='400', title="That request didn't look right.",
                        message="Something in the link or form couldn't be read, so nothing was changed. Please try again."),
    'server_error': dict(status=500, icon='lifebuoy', code='500', title='Something went wrong on our side.',
                         message="It isn't you. We've noted the problem and are looking into it. Try again in a moment."),
    'session_ended': dict(status=401, icon='key', code='401', title='Your session ended.',
                          message='You were logged out so your work stays private. Log in to pick up where you left off.'),
    'maintenance': dict(status=503, icon='settings', code='503', title='Klase is getting a tune-up.',
                        message="We're making things better and will be back soon. Your work is safe."),
}


def new_error_id():
    h = secrets.token_hex(4).upper()
    return f'{h[:4]}-{h[4:]}'


def role_home(request):
    """(label, url) of the right 'home' for whoever is looking, from the session only."""
    s = getattr(request, 'session', {})
    if s.get('student_email'):
        return 'Go to my courses', reverse('myCourses')
    if s.get('instructor_email'):
        return 'Go to my dashboard', reverse('instructorCourses')
    if s.get('_auth_user_id'):
        return 'Go to admin area', reverse('siteadmin_users')
    return 'Log in', reverse('std_login')


def signed_in(request):
    s = getattr(request, 'session', {})
    return bool(s.get('student_email') or s.get('instructor_email'))


def contact(request):
    """(label, url) for getting help, or None when there is nowhere to send the visitor."""
    if signed_in(request):
        return 'Contact support', reverse('ticket_list')
    if getattr(settings, 'SUPPORT_EMAIL', ''):
        return 'Email support', 'mailto:' + settings.SUPPORT_EMAIL
    return None


def parse_until():
    raw = getattr(settings, 'MAINTENANCE_UNTIL', '')
    try:
        dt = datetime.datetime.fromisoformat(raw.replace('Z', '+00:00')) if raw else None
    except ValueError:
        return None
    if dt and dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def render_error(request, key, error_id=None):
    page = dict(PAGES[key])
    status = page.pop('status')
    home_label, home_url = role_home(request)
    same_page = request.get_full_path() if request.method == 'GET' else home_url
    help_link = contact(request)
    secondary = help_link or (('Go to home', '/') if home_label == 'Log in' else None)

    if key == 'csrf':
        ref = request.META.get('HTTP_REFERER', '')
        ok = ref and url_has_allowed_host_and_scheme(ref, {request.get_host()}, require_https=request.is_secure())
        primary, secondary = ('Go back and refresh', ref if ok else home_url), (home_label, home_url)
    elif key == 'server_error':
        primary, secondary = ('Try again', same_page), (home_label, home_url)
    elif key == 'session_ended':
        primary, secondary = ('Log in again', reverse('std_login')), ('Go to home', '/')
    elif key == 'maintenance':
        primary, secondary = ('Try again', same_page), help_link if help_link and help_link[1].startswith('mailto:') else None
    else:
        primary = (home_label, home_url)

    until = parse_until() if key == 'maintenance' else None
    now = datetime.datetime.now(datetime.timezone.utc)
    ctx = dict(page, primary=primary, secondary=secondary,
               show_search=(key == 'not_found' and signed_in(request)),
               error_id=(error_id or getattr(request, 'error_id', None) or new_error_id()) if key == 'server_error' else None,
               until_iso=until.isoformat() if until and until > now else None,
               until_text=until.strftime('%H:%M UTC') if until and until > now else None)
    response = HttpResponse(render_to_string('errors/error_page.html', ctx), status=status)
    response['X-Robots-Tag'] = 'noindex'
    if key in ('server_error', 'maintenance', 'session_ended', 'csrf'):
        response['Cache-Control'] = 'no-store'
    if key == 'maintenance':
        response['Retry-After'] = str(max(60, int((until - now).total_seconds())) if until and until > now else 300)
    return response


def bad_request(request, exception=None):
    return render_error(request, 'bad_request')


def permission_denied(request, exception=None):
    return render_error(request, 'forbidden')


def page_not_found(request, exception=None):
    return render_error(request, 'not_found')


def server_error(request):
    return render_error(request, 'server_error')


def csrf_failure(request, reason=''):
    return render_error(request, 'csrf')


def session_ended(request):
    return render_error(request, 'session_ended')


def preview(request, key):
    """Development-only: /dev/errors/<key>/ shows a page. Only routed when DEBUG is on."""
    if key not in PAGES:
        return page_not_found(request)
    return render_error(request, key, error_id='K7M2-4QX9')


class ErrorIdMiddleware:
    """Gives every unhandled exception a short ID, logged with the traceback and shown on the 500 page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        request.error_id = new_error_id()
        logger.error('Unhandled error [error_id=%s] %s %s', request.error_id, request.method, request.path, exc_info=exception)
        return None


class SecurityHeadersMiddleware:
    """Content-Security-Policy limited to directives that cannot break the pages: no plugins, no <base> tag injection,
    forms may only post to this site (so an injected form cannot send data elsewhere), no framing.
    shortcut: no script-src/style-src yet, because the templates use inline scripts and styles; move them out, then add nonces."""
    CSP = "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault('Content-Security-Policy', self.CSP)
        return response


class MaintenanceMiddleware:
    """MAINTENANCE_MODE=1 answers every page with a 503. Static files and /manage/ stay reachable."""
    EXEMPT = ('/static/', '/media/', '/manage/')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'MAINTENANCE_MODE', False) and not request.path.startswith(self.EXEMPT):
            return render_error(request, 'maintenance')
        return self.get_response(request)
