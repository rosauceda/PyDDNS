"""How PyDDNS pushes IP changes to the DNS server.

Two backends, picked with the DNS_BACKEND setting:

``dockerddns`` (default)
    The REST API of the davd/docker-ddns container. That image serves a
    single zone (its ZONE variable), so only subdomains of that zone can be
    updated; any other domain gets a clear ``dnserr``.

``rfc2136``
    Dynamic DNS updates (RFC 2136) signed with a TSIG key, sent straight to
    BIND (or any server that accepts them). One server can host every zone
    registered in PyDDNS, which is what multi-domain setups need.
"""
import ipaddress
import logging
import socket

import dns.name
import dns.query
import dns.rcode
import dns.resolver
import dns.tsigkeyring
import dns.update
import requests
from django.conf import settings

from pyddns.models import normalize_domain

logger = logging.getLogger('django')

BACKEND_DOCKERDDNS = 'dockerddns'
BACKEND_RFC2136 = 'rfc2136'


def _backend():
    return (getattr(settings, 'DNS_BACKEND', '') or BACKEND_DOCKERDDNS).strip().lower()


def _server_ip():
    return socket.gethostbyname(settings.DNS_HOST)


def record_type(ip):
    return 'AAAA' if ipaddress.ip_address(ip).version == 6 else 'A'


def current_address(fqdn, ip):
    """What the DNS server answers today for ``fqdn`` (same family as ip)."""
    resolver = dns.resolver.Resolver()
    resolver.nameservers = [_server_ip()]
    try:
        return str(resolver.resolve(fqdn, record_type(ip))[0])
    except Exception:
        return None


def push_update(label, zone, ip):
    """Point ``label.zone`` at ``ip``. Returns (ok, message)."""
    backend = _backend()
    if backend == BACKEND_RFC2136:
        return _push_rfc2136(label, zone, ip)
    if backend == BACKEND_DOCKERDDNS:
        return _push_dockerddns(label, zone, ip)
    return False, 'Unknown DNS_BACKEND %r' % backend


def _push_dockerddns(label, zone, ip):
    served = normalize_domain(getattr(settings, 'DNS_DOMAIN', '') or '')
    if served and normalize_domain(zone) != served:
        return False, (
            'The docker-ddns backend only serves %s; use DNS_BACKEND=rfc2136 '
            'to update %s' % (served, zone)
        )
    r = requests.get(
        'http://%s:%s/update' % (settings.DNS_HOST, settings.DNS_API_PORT),
        params={
            'secret': settings.DNS_SHARED_SECRET,
            'domain': label,
            'addr': ip,
        },
        timeout=10,
    )
    if r.json()['Success']:
        return True, 'The update was successful and the hostname is now updated'
    return False, 'The APP not sinc bind'


def _keyring():
    name = getattr(settings, 'DNS_TSIG_KEY_NAME', '') or ''
    secret = getattr(settings, 'DNS_TSIG_SECRET', '') or ''
    if not (name and secret):
        return None, None
    algorithm = dns.name.from_text(getattr(settings, 'DNS_TSIG_ALGORITHM', '') or 'hmac-sha256')
    return dns.tsigkeyring.from_text({name: secret}), algorithm


def _push_rfc2136(label, zone, ip):
    keyring, algorithm = _keyring()
    if keyring is None:
        return False, 'DNS_TSIG_KEY_NAME and DNS_TSIG_SECRET must be set for the rfc2136 backend'

    rdtype = record_type(ip)
    ttl = int(getattr(settings, 'DNS_RECORD_TTL', 60) or 60)
    update = dns.update.Update(normalize_domain(zone) + '.', keyring=keyring, keyalgorithm=algorithm)
    update.replace(label, ttl, rdtype, ip)
    try:
        response = dns.query.tcp(
            update,
            _server_ip(),
            port=int(getattr(settings, 'DNS_UPDATE_PORT', 53) or 53),
            timeout=10,
        )
    except Exception as exc:  # network errors, TSIG verification failures
        logger.warning('RFC 2136 update for %s.%s failed: %s', label, zone, exc)
        return False, 'The DNS server did not accept the update'

    rcode = response.rcode()
    if rcode == dns.rcode.NOERROR:
        return True, 'The update was successful and the hostname is now updated'
    logger.warning('RFC 2136 update for %s.%s refused: %s', label, zone, dns.rcode.to_text(rcode))
    return False, 'The DNS server refused the update (%s)' % dns.rcode.to_text(rcode)
