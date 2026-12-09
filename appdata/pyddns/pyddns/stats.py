"""Batched dashboard stats for subdomains.

The dashboard and the admin domain list used to call one template filter per
row for the last IP, the last update and the 24h sparkline: three queries per
subdomain. The helpers here fetch the same data for a whole list of
subdomains in two queries and attach it to each object, so the templates can
read plain attributes.
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.safestring import mark_safe

from common.models import Activity_log

NO_DATA = "---"


def fqdn(name):
    return '%s.%s' % (name, settings.DNS_DOMAIN)


def render_sparkline(buckets):
    """SVG with one column per bucket: filled when a good SYNC happened."""
    width, height, gap = 90, 26, 1.6
    n = len(buckets)
    bw = (width - gap * (n - 1)) / n
    parts = [f'<svg class="spark" viewBox="0 0 {width} {height}" preserveAspectRatio="none" aria-hidden="true">']
    for i, ok in enumerate(buckets):
        x = i * (bw + gap)
        if ok:
            parts.append(
                f'<rect x="{x:.2f}" y="4" width="{bw:.2f}" height="{height - 8}" rx="1.2" '
                f'fill="currentColor" style="opacity:0.85"/>'
            )
        else:
            parts.append(
                f'<rect x="{x:.2f}" y="10" width="{bw:.2f}" height="{height - 18}" rx="1.2" '
                f'fill="var(--line)"/>'
            )
    parts.append('</svg>')
    return mark_safe(''.join(parts))


def _buckets(dates, start):
    buckets = [False] * 24
    for d in dates:
        idx = int((d - start).total_seconds() // 3600)
        if 0 <= idx < 24:
            buckets[idx] = True
    return buckets


def sync_stats(names, with_sparkline=True):
    """Return {name: {'last_ip', 'last_update', 'sparkline'}} for subdomain names.

    Query 1 gets the latest successful SYNC per domain with DISTINCT ON
    (Postgres only, which is the only backend PyDDNS supports). Query 2 gets
    every successful SYNC of the last 24h for all domains at once.
    """
    names = list(names)
    stats = {n: {'last_ip': NO_DATA, 'last_update': NO_DATA, 'sparkline': ''} for n in names}
    if not names:
        return stats
    by_fqdn = {fqdn(n): n for n in names}
    good = Activity_log.objects.filter(action='SYNC', code='good', domain__in=list(by_fqdn))

    latest = (
        good.order_by('domain', '-date')
        .distinct('domain')
        .values_list('domain', 'ip', 'date')
    )
    for domain, ip, date in latest:
        s = stats[by_fqdn[domain]]
        s['last_ip'] = ip
        s['last_update'] = date

    if with_sparkline:
        now = timezone.now()
        start = now - timedelta(hours=24)
        per_domain = {d: [] for d in by_fqdn}
        for domain, date in good.filter(date__gte=start).values_list('domain', 'date'):
            per_domain[domain].append(date)
        for domain, dates in per_domain.items():
            stats[by_fqdn[domain]]['sparkline'] = render_sparkline(_buckets(dates, start))
    return stats


def attach_sync_stats(subdomains, with_sparkline=True):
    """Set last_ip, last_update and sparkline on each SubDomain in the list."""
    subdomains = list(subdomains)
    stats = sync_stats([s.name for s in subdomains], with_sparkline=with_sparkline)
    for s in subdomains:
        st = stats[s.name]
        s.last_ip = st['last_ip']
        s.last_update = st['last_update']
        s.sparkline = st['sparkline']
    return subdomains
