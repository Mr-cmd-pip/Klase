# custom_filters.py
import nh3
from django import template
from django.utils.safestring import mark_safe

register = template.Library()

@register.filter
def ago(when):
    """Short relative time as in the Figma frames: '10 min ago', '2h ago', 'Yesterday', '3 days ago'."""
    from django.utils import timezone
    secs = max(0, int((timezone.now() - when).total_seconds()))
    if secs < 60:
        return 'Just now'
    if secs < 3600:
        return f'{secs // 60} min ago'
    if secs < 86400:
        return f'{secs // 3600}h ago'
    if secs < 172800:
        return 'Yesterday'
    return f'{secs // 86400} days ago'


@register.filter
def get_item(dictionary, key):
    return dictionary.get(key)

@register.filter
def is_sent_by_user(discussion, user):
    return discussion.sent_by == user


@register.filter
def clean_html(value):
    # Rich text from the editor is shown as HTML; strip scripts, event handlers and javascript: links first.
    return mark_safe(nh3.clean(value or ''))
