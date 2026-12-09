"""Multi-domain support: Domain model, per-domain subdomains, DNS backends."""
import base64
import json
from unittest.mock import MagicMock, patch

import dns.rcode
import pytest
from django.db import IntegrityError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from rest_framework.test import APIClient

from pyddns import dns_backend
from pyddns.models import Domain, SubDomain, find_subdomain


pytestmark = pytest.mark.django_db


def _resolver(returned_ip):
    fake = MagicMock()
    fake.return_value.resolve.return_value = [returned_ip]
    return fake


def _basic(user, pwd):
    return 'Basic ' + base64.b64encode(f'{user}:{pwd}'.encode()).decode()


@pytest.fixture
def default_zone():
    return Domain.objects.get_or_create(name='ddns.example.com')[0]


@pytest.fixture
def other_zone():
    return Domain.objects.create(name='Other.Example.NET.')


# ── Model ─────────────────────────────────────────────────────────────────

class TestDomainModel:
    def test_name_is_normalized(self, other_zone):
        assert other_zone.name == 'other.example.net'

    def test_default_is_dns_domain(self, default_zone, other_zone):
        assert Domain.get_default() == default_zone

    def test_default_falls_back_to_first_active(self, settings, other_zone):
        Domain.objects.filter(name='ddns.example.com').delete()
        settings.DNS_DOMAIN = 'missing.example.com'
        assert Domain.get_default() == other_zone

    def test_subdomain_defaults_to_dns_domain(self, regular_user, default_zone):
        sd = SubDomain.objects.create(name='casa', user=regular_user)
        assert sd.domain == default_zone
        assert sd.fqdn == 'casa.ddns.example.com'

    def test_same_label_in_two_domains(self, regular_user, default_zone, other_zone):
        SubDomain.objects.create(name='casa', user=regular_user, domain=default_zone)
        SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)
        assert SubDomain.objects.filter(name='casa').count() == 2

    def test_label_unique_inside_a_domain(self, regular_user, other_zone):
        SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)
        with pytest.raises(IntegrityError):
            SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)

    def test_find_subdomain_by_fqdn(self, regular_user, default_zone, other_zone):
        SubDomain.objects.create(name='casa', user=regular_user, domain=default_zone)
        b = SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)
        assert find_subdomain('CASA.other.example.net.') == b
        assert find_subdomain('casa.nope.example.net') is None
        assert find_subdomain('casa') is None


@pytest.mark.django_db(transaction=True)
class TestDataMigration:
    def test_existing_subdomains_move_to_dns_domain(self, settings, regular_user):
        settings.DNS_DOMAIN = 'legacy.example.org'
        executor = MigrationExecutor(connection)
        executor.migrate([('pyddns', '0001_initial')])
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO pyddns_subdomain (name, user_id) VALUES ('old1', %s), ('old2', %s)",
                [regular_user.id, regular_user.id],
            )
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

        zone = Domain.objects.get(name='legacy.example.org')
        assert sorted(zone.subdomains.values_list('name', flat=True)) == ['old1', 'old2']


# ── Dashboard ─────────────────────────────────────────────────────────────

class TestAddSubdomainWithDomain:
    def test_add_in_chosen_domain(self, user_client, regular_user, other_zone):
        r = user_client.post(reverse('add_subdomain'),
                             {'subdomain': 'casa', 'id_user': regular_user.id, 'domain': 'other.example.net'})
        assert json.loads(r.content)['success'] is True
        assert SubDomain.objects.get(name='casa').domain == other_zone

    def test_add_without_domain_uses_default(self, user_client, regular_user, default_zone):
        user_client.post(reverse('add_subdomain'), {'subdomain': 'casa', 'id_user': regular_user.id})
        assert SubDomain.objects.get(name='casa').domain == default_zone

    def test_disabled_domain_is_refused(self, user_client, regular_user, other_zone):
        other_zone.active = False
        other_zone.save()
        r = user_client.post(reverse('add_subdomain'),
                             {'subdomain': 'casa', 'id_user': regular_user.id, 'domain': 'other.example.net'})
        assert json.loads(r.content)['error'] == 'invalid domain'

    def test_dashboard_lists_fqdns(self, user_client, regular_user, default_zone, other_zone):
        SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)
        r = user_client.get('/en/main/')
        assert b'casa.other.example.net' in r.content
        assert b'<option value="other.example.net">' in r.content


# ── /nic/update ───────────────────────────────────────────────────────────

class TestNicUpdateMultiDomain:
    @patch('pyddns.dns_backend.dns.query.tcp')
    @patch('pyddns.dns_backend.socket.gethostbyname', return_value='10.0.0.1')
    @patch('pyddns.dns_backend.dns.resolver.Resolver', new_callable=lambda: _resolver('1.1.1.1'))
    def test_updates_host_in_second_domain(self, _res, _sock, mock_tcp, settings, client,
                                           regular_user, default_zone, other_zone):
        settings.DNS_BACKEND = 'rfc2136'
        settings.DNS_TSIG_KEY_NAME = 'pyddns-key'
        settings.DNS_TSIG_SECRET = base64.b64encode(b'0' * 32).decode()
        mock_tcp.return_value.rcode.return_value = dns.rcode.NOERROR
        SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)

        r = client.get('/nic/update', {'hostname': 'casa.other.example.net', 'myip': '2.2.2.2'},
                       HTTP_AUTHORIZATION=_basic('bob', 'bob-pass'), HTTP_USER_AGENT='ddclient')
        assert r.content == b'good'
        update = mock_tcp.call_args[0][0]
        assert str(update.zone[0].name) == 'other.example.net.'
        assert 'casa 60 IN A 2.2.2.2' in update.to_text()

    def test_hostname_of_other_domain_is_nohost(self, client, regular_user, default_zone, other_zone):
        SubDomain.objects.create(name='casa', user=regular_user, domain=default_zone)
        r = client.get('/nic/update', {'hostname': 'casa.other.example.net', 'myip': '2.2.2.2'},
                       HTTP_AUTHORIZATION=_basic('bob', 'bob-pass'), HTTP_USER_AGENT='ddclient')
        assert r.content == b'nohost'

    @patch('pyddns.dns_backend.socket.gethostbyname', return_value='10.0.0.1')
    @patch('pyddns.dns_backend.dns.resolver.Resolver', new_callable=lambda: _resolver('1.1.1.1'))
    def test_disabled_domain_is_nohost(self, _res, _sock, client, regular_user, other_zone):
        other_zone.active = False
        other_zone.save()
        SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)
        r = client.get('/nic/update', {'hostname': 'casa.other.example.net', 'myip': '2.2.2.2'},
                       HTTP_AUTHORIZATION=_basic('bob', 'bob-pass'), HTTP_USER_AGENT='ddclient')
        assert r.content == b'nohost'


# ── Backends ──────────────────────────────────────────────────────────────

class TestBackends:
    def test_dockerddns_refuses_other_zone(self, settings):
        settings.DNS_BACKEND = 'dockerddns'
        with patch('pyddns.dns_backend.requests.get') as mock_get:
            ok, msg = dns_backend.push_update('casa', 'other.example.net', '1.2.3.4')
        assert ok is False
        assert 'rfc2136' in msg
        mock_get.assert_not_called()

    def test_rfc2136_requires_key(self, settings):
        settings.DNS_BACKEND = 'rfc2136'
        settings.DNS_TSIG_KEY_NAME = ''
        ok, msg = dns_backend.push_update('casa', 'other.example.net', '1.2.3.4')
        assert ok is False and 'TSIG' in msg

    @patch('pyddns.dns_backend.socket.gethostbyname', return_value='10.0.0.1')
    @patch('pyddns.dns_backend.dns.query.tcp')
    def test_rfc2136_ipv6_and_refused(self, mock_tcp, _sock, settings):
        settings.DNS_BACKEND = 'rfc2136'
        settings.DNS_TSIG_KEY_NAME = 'pyddns-key'
        settings.DNS_TSIG_SECRET = base64.b64encode(b'0' * 32).decode()
        mock_tcp.return_value.rcode.return_value = dns.rcode.REFUSED
        ok, msg = dns_backend.push_update('casa', 'other.example.net', '2001:db8::1')
        assert ok is False and 'REFUSED' in msg
        assert 'AAAA 2001:db8::1' in mock_tcp.call_args[0][0].to_text()


# ── Zones admin page ──────────────────────────────────────────────────────

class TestZonesAdmin:
    def test_regular_user_cannot_open(self, user_client):
        r = user_client.get(reverse('zones'))
        assert r.status_code == 302

    def test_add_toggle_delete(self, admin_client):
        r = admin_client.post(reverse('add_zone'), {'name': 'New.Example.com'})
        assert json.loads(r.content)['success'] is True
        zone = Domain.objects.get(name='new.example.com')

        admin_client.post(reverse('toggle_zone'), {'id_zone': zone.id})
        zone.refresh_from_db()
        assert zone.active is False

        admin_client.post(reverse('delete_zone'), {'id_zone': zone.id})
        assert not Domain.objects.filter(name='new.example.com').exists()

    def test_invalid_and_duplicate(self, admin_client, other_zone):
        assert json.loads(admin_client.post(reverse('add_zone'), {'name': 'no spaces'}).content)['error'] == 'invalid domain'
        assert json.loads(admin_client.post(reverse('add_zone'), {'name': 'other.example.net'}).content)['error'] == 'exist'

    def test_cannot_delete_zone_with_subdomains(self, admin_client, regular_user, other_zone):
        SubDomain.objects.create(name='casa', user=regular_user, domain=other_zone)
        r = admin_client.post(reverse('delete_zone'), {'id_zone': other_zone.id})
        assert r.status_code == 409
        assert Domain.objects.filter(pk=other_zone.pk).exists()

    def test_page_lists_zones(self, admin_client, other_zone):
        r = admin_client.get('/en/zones/')
        assert r.status_code == 200
        assert b'other.example.net' in r.content


# ── REST API ──────────────────────────────────────────────────────────────

class TestApiDomains:
    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def test_create_in_domain_and_fqdn(self, regular_user, other_zone):
        r = self._client(regular_user).post('/api/subdomains/', {'name': 'casa', 'domain': 'other.example.net'})
        assert r.status_code == 201
        assert r.data['fqdn'] == 'casa.other.example.net'
        assert r.data['domain'] == 'other.example.net'

    def test_unknown_domain_rejected(self, regular_user):
        r = self._client(regular_user).post('/api/subdomains/', {'name': 'casa', 'domain': 'nope.example'})
        assert r.status_code == 400

    def test_duplicate_in_same_domain_rejected(self, regular_user, other_zone):
        c = self._client(regular_user)
        c.post('/api/subdomains/', {'name': 'casa', 'domain': 'other.example.net'})
        r = c.post('/api/subdomains/', {'name': 'casa', 'domain': 'other.example.net'})
        assert r.status_code == 400

    def test_domains_endpoint_hides_disabled_for_users(self, regular_user, admin_user, default_zone, other_zone):
        other_zone.active = False
        other_zone.save()
        names = [d['name'] for d in self._client(regular_user).get('/api/domains/').data['results']]
        assert names == ['ddns.example.com']
        assert self._client(admin_user).get('/api/domains/').data['count'] == 2
