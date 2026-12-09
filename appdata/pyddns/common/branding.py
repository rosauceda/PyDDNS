"""Deployment branding (name, logo, favicon, accent colour) from settings.

All values come from environment variables read in settings; see the
"Branding" block in pyddns/settings/base.py.
"""
import re

from django.conf import settings
from django.templatetags.static import static

# Only plain colour syntax goes into the inline <style>: no ; { } < > or quotes.
_SAFE_COLOR = re.compile(r'^[#\w\s(),.%/+-]{1,64}$')
_HEX = re.compile(r'^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$')


def asset_url(value):
    """A static path (pyddns/brand/logo.svg) or an absolute/rooted URL."""
    if not value:
        return ''
    if value.startswith(('http://', 'https://', '/')):
        return value
    return static(value)


def safe_color(value):
    return value if value and _SAFE_COLOR.match(value) else ''


def ink_for(color):
    """Readable text colour on top of ``color`` (dark or light).

    Only hex colours can be judged here; anything else keeps the stylesheet's
    default ink.
    """
    m = _HEX.match(color or '')
    if not m:
        return ''
    h = m.group(1)
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    # Pick whichever of near-black / white gives the higher contrast ratio.
    return '#15171c' if (lum + 0.05) / 0.0545 >= 1.05 / (lum + 0.05) else '#ffffff'


# Names drawn two-tone (first part in the accent colour).
_TWO_TONE = {'PyDDNS': ('Py', 'DDNS'), 'linkmyip': ('link', 'myip')}


def brand_context():
    name = getattr(settings, 'BRAND_NAME', '') or 'PyDDNS'
    accent = safe_color(getattr(settings, 'BRAND_ACCENT', ''))
    return {
        'BRAND_NAME': name,
        'BRAND_IS_DEFAULT': name == 'PyDDNS',
        'BRAND_TWO_TONE': _TWO_TONE.get(name),
        'BRAND_URL': getattr(settings, 'BRAND_URL', ''),
        'BRAND_URL_LABEL': re.sub(r'^https?://', '', getattr(settings, 'BRAND_URL', '')).rstrip('/'),
        'BRAND_SHOW_NAME': getattr(settings, 'BRAND_SHOW_NAME', True),
        'BRAND_LOGO_URL': asset_url(getattr(settings, 'BRAND_LOGO', '')),
        'BRAND_FAVICON_URL': asset_url(getattr(settings, 'BRAND_FAVICON', '') or 'pyddns/img/favicon.svg'),
        'BRAND_ACCENT': accent,
        'BRAND_ACCENT_INK': ink_for(accent),
    }
