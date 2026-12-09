"""Tests for the dashboard query batching, the SYNC log dedup and the DNS
host cache."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from common.models import Activity_log
from pyddns import views
from pyddns.models import SubDomain
from pyddns.stats import NO_DATA, sync_stats


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _sync(domain, code='good', ip='1.1.1.1', user='bob', hours_ago=0):
    row = Activity_log.objects.create(action='SYNC', code=code, ip=ip, domain=domain, user_affected=user)
    if hours_ago:
        Activity_log.objects.filter(pk=row.pk).update(date=timezone.now() - timedelta(hours=hours_ago))
    return row


@pytest.mark.django_db
class TestSyncStats:
    def test_latest_good_sync_per_domain(self):
        _sync('a.ddns.example.com', ip='1.1.1.1', hours_ago=5)
        _sync('a.ddns.example.com', ip='2.2.2.2', hours_ago=1)
        _sync('a.ddns.example.com', code='nochg', ip='9.9.9.9')
        stats = sync_stats(['a', 'b'])
        assert stats['a']['last_ip'] == '2.2.2.2'
        assert stats['b']['last_ip'] == NO_DATA
        assert stats['b']['last_update'] == NO_DATA

    def test_sparkline_marks_recent_buckets(self):
        _sync('a.ddns.example.com', hours_ago=1)
        _sync('a.ddns.example.com', hours_ago=30)  # outside 24h window
        svg = sync_stats(['a'])['a']['sparkline']
        assert svg.count('fill="currentColor"') == 1
        assert svg.count('<rect') == 24

    def test_two_queries_regardless_of_subdomain_count(self):
        names = ['h%d' % i for i in range(15)]
        for n in names:
            _sync('%s.ddns.example.com' % n, hours_ago=2)
        with CaptureQueriesContext(connection) as ctx:
            sync_stats(names)
        assert len(ctx.captured_queries) == 2


@pytest.mark.django_db
class TestDashboardQueries:
    def _count(self, client, url):
        with CaptureQueriesContext(connection) as ctx:
            response = client.get(url)
        assert response.status_code == 200
        return len(ctx.captured_queries)

    def test_dashboard_query_count_does_not_grow_with_subdomains(self, user_client, regular_user):
        SubDomain.objects.create(name='one', user=regular_user)
        _sync('one.ddns.example.com', hours_ago=1)
        few = self._count(user_client, '/en/main/')
        for i in range(10):
            SubDomain.objects.create(name='more%d' % i, user=regular_user)
            _sync('more%d.ddns.example.com' % i, hours_ago=1)
        many = self._count(user_client, '/en/main/')
        assert many == few

    def test_admin_lists_do_not_grow_with_rows(self, admin_client, regular_user):
        User = get_user_model()
        SubDomain.objects.create(name='one', user=regular_user)
        few_domains = self._count(admin_client, '/en/domains/')
        few_users = self._count(admin_client, '/en/users/')
        for i in range(8):
            u = User.objects.create_user(username='u%d' % i, password='x')
            SubDomain.objects.create(name='d%d' % i, user=u)
        assert self._count(admin_client, '/en/domains/') == few_domains
        assert self._count(admin_client, '/en/users/') == few_users


@pytest.mark.django_db
class TestShouldLogSync:
    def test_good_always_logged(self):
        _sync('a.ddns.example.com', code='good')
        assert views.should_log_sync('bob', 'a.ddns.example.com', 'good')

    def test_repeat_code_compares_against_newest_row(self):
        # Oldest row is nochg, newest is badauth. The old .last() bug compared
        # against the oldest row and would skip logging a second badauth.
        _sync('a.ddns.example.com', code='nochg', hours_ago=3)
        _sync('a.ddns.example.com', code='badauth', hours_ago=1)
        assert views.should_log_sync('bob', 'a.ddns.example.com', 'nochg')
        assert not views.should_log_sync('bob', 'a.ddns.example.com', 'badauth')

    def test_dedup_is_per_hostname(self):
        _sync('a.ddns.example.com', code='nochg')
        assert views.should_log_sync('bob', 'b.ddns.example.com', 'nochg')
        assert not views.should_log_sync('bob', 'a.ddns.example.com', 'nochg')

    def test_first_event_logged(self):
        assert views.should_log_sync('bob', 'a.ddns.example.com', 'nochg')


class TestDnsHostCache:
    @patch('pyddns.views.socket.gethostbyname', return_value='10.0.0.1')
    def test_resolves_once(self, mock_resolve):
        assert views.dns_server_ip() == '10.0.0.1'
        assert views.dns_server_ip() == '10.0.0.1'
        mock_resolve.assert_called_once()


@pytest.mark.django_db
class TestUsersListTwoFactorBadge:
    def test_badge_matches_has_2fa(self, admin_client, regular_user, other_user):
        from django_otp.plugins.otp_totp.models import TOTPDevice
        from common import twofactor
        TOTPDevice.objects.create(user=regular_user, name='default', confirmed=True)
        TOTPDevice.objects.create(user=other_user, name='default', confirmed=False)
        users = {
            u.username: u.has_2fa_flag
            for u in get_user_model().objects.annotate(has_2fa_flag=twofactor.has_2fa_expression())
        }
        assert users['bob'] is True and twofactor.has_2fa(regular_user)
        assert users['alice'] is False and not twofactor.has_2fa(other_user)
