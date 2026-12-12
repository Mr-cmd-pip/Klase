# custom_filters.py
import nh3
from django import template
from django.utils.safestring import mark_safe

register = template.Library()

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
