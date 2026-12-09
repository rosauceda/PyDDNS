from django import template
from django.contrib.auth.models import User
from common import twofactor
from pyddns.models import SubDomain
from pyddns.stats import sync_stats
from common.models import Activity_log
from django.conf import settings


register = template.Library()


@register.filter(name='count_domain')
def count_domain(user):
    count = SubDomain.objects.filter(user=user).count()
    return count


@register.filter(name='has_2fa')
def has_2fa(user):
    return twofactor.has_2fa(user)


@register.filter(name='last_ip')
def last_ip(subdomain):
    domain = '%s.%s' % (subdomain, settings.DNS_DOMAIN)
    try:
        last_activity = Activity_log.objects.filter(action="SYNC", code="good", domain=domain).latest('date')
        return last_activity.ip
    except Activity_log.DoesNotExist:
        return "---"


@register.filter(name='last_update')
def last_update(subdomain):
    domain = '%s.%s' % (subdomain, settings.DNS_DOMAIN)
    try:
        last_activity = Activity_log.objects.filter(action="SYNC", code="good", domain=domain).latest('date')
        return last_activity.date
    except Activity_log.DoesNotExist:
        return "---"


@register.filter(name='sparkline_24h')
def sparkline_24h(subdomain):
    """Render a 24-bucket SVG sparkline (one column per hour over the last
    24h) for a single subdomain. Views that list many subdomains should use
    pyddns.stats.attach_sync_stats instead, which batches the queries."""
    return sync_stats([subdomain])[subdomain]['sparkline']


@register.filter(name='get_initials')
def get_initials(user):
    """Two-character initials for the avatar."""
    if not user:
        return '?'
    first = (user.first_name or user.username or '?')[:1]
    last = (user.last_name or '')[:1]
    return (first + last).upper() if last else first.upper()


@register.filter(name='last_user_sync')
def last_user_sync(user):
    """Return the datetime of the user's most recent successful SYNC, or None."""
    try:
        return Activity_log.objects.filter(action='SYNC', user_affected=user.username).latest('date').date
    except Activity_log.DoesNotExist:
        return None


@register.simple_tag(takes_context=True)
def path_without_lang(context):
    """Return the request path with any leading language prefix stripped.

    Used by the language picker as the `next` field so Django's set_language
    view redirects to a prefix-less URL; LocaleMiddleware then re-applies the
    just-chosen language. (Django's translate_url cannot rewrite the prefix
    on its own when the source URL's language differs from the active one.)
    """
    from django.utils.translation.trans_real import get_language_from_path
    path = context['request'].path
    lang = get_language_from_path(path)
    if lang:
        return path[len(lang) + 1:] or '/'
    return path


@register.filter(name='code_class')
def code_class(code):
    """Map dyndns2 return codes to a CSS class for the activity log pills."""
    if code == 'good':
        return 'code-good'
    if code == 'nochg':
        return 'code-info'
    if code in ('abuse', 'badagent'):
        return 'code-warn'
    return 'code-bad'
