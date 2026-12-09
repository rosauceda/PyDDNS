import pytest
from django.urls import reverse

from common.branding import asset_url, ink_for, safe_color


@pytest.mark.django_db
def test_defaults_are_linkmyip(client):
    html = client.get(reverse('common:login')).content.decode()
    assert '<span class="brand-text"><b>link</b>myip</span>' in html
    assert '/static/pyddns/img/logo.svg' in html
    assert '/static/pyddns/img/favicon.svg' in html
    assert 'href="https://linkmyip.com"' in html
    assert 'Based on <a href="https://github.com/olimpo88/PyDDNS"' in html


@pytest.mark.django_db
def test_stock_look_still_available(client, settings):
    settings.BRAND_NAME = 'PyDDNS'
    settings.BRAND_LOGO = ''
    settings.BRAND_ACCENT = '#e8b75a'
    html = client.get(reverse('common:login')).content.decode()
    assert '<b>Py</b>DDNS' in html
    assert 'Based on' not in html
    settings.BRAND_ACCENT = ''
    html = client.get(reverse('common:login')).content.decode()
    assert '--accent:' not in html.split('styles.css')[1]


@pytest.mark.django_db
def test_logo_only(client, settings):
    settings.BRAND_SHOW_NAME = False
    html = client.get(reverse('common:login')).content.decode()
    assert 'alt="linkmyip"' in html
    assert 'class="brand-text"' not in html


@pytest.mark.django_db
def test_custom_brand_on_login(client, settings):
    settings.BRAND_NAME = 'Acme DNS'
    settings.BRAND_LOGO = 'pyddns/brand/logo.svg'
    settings.BRAND_FAVICON = 'https://cdn.example.com/fav.png'
    settings.BRAND_ACCENT = '#1e88e5'
    html = client.get(reverse('common:login')).content.decode()
    assert 'src="/static/pyddns/brand/logo.svg"' in html
    assert '<span class="brand-text">Acme DNS</span>' in html
    assert 'href="https://cdn.example.com/fav.png"' in html
    assert '--accent: #1e88e5;' in html
    assert 'Acme DNS' in html.split('<title>')[1].split('</title>')[0]


@pytest.mark.django_db
def test_custom_name_without_logo_is_text(client, settings):
    settings.BRAND_NAME = 'Acme DNS'
    settings.BRAND_LOGO = ''
    html = client.get(reverse('common:login')).content.decode()
    assert '<span class="brand-text">Acme DNS</span>' in html
    assert 'brand-logo' not in html


def test_unsafe_accent_is_dropped():
    assert safe_color('red;} body{display:none') == ''
    assert safe_color('</style><script>') == ''
    assert safe_color('oklch(0.7 0.15 250)') == 'oklch(0.7 0.15 250)'


def test_ink_contrast():
    assert ink_for('#ffeb3b') == '#15171c'
    assert ink_for('#0d47a1') == '#ffffff'
    assert ink_for('oklch(0.7 0.1 20)') == ''


def test_asset_url():
    assert asset_url('') == ''
    assert asset_url('/media/x.png') == '/media/x.png'
    assert asset_url('pyddns/brand/x.svg') == '/static/pyddns/brand/x.svg'
