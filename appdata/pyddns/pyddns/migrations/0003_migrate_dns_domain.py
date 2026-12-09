"""Move existing single-domain data onto the new Domain model.

Creates a Domain from the DNS_DOMAIN environment setting and assigns every
existing SubDomain to it. Fresh installs with DNS_DOMAIN set also get that
domain registered so the UI works out of the box.
"""
from django.conf import settings
from django.db import migrations


def forwards(apps, schema_editor):
    Domain = apps.get_model('pyddns', 'Domain')
    SubDomain = apps.get_model('pyddns', 'SubDomain')

    name = (getattr(settings, 'DNS_DOMAIN', '') or '').strip().rstrip('.').lower()
    orphans = SubDomain.objects.filter(domain__isnull=True)

    if not name:
        if orphans.exists():
            raise RuntimeError(
                'DNS_DOMAIN is not set but there are existing subdomains. '
                'Set DNS_DOMAIN (the DOMAIN variable in .env) and run the migration again.'
            )
        return

    domain, _ = Domain.objects.get_or_create(name=name)
    orphans.update(domain=domain)


def backwards(apps, schema_editor):
    SubDomain = apps.get_model('pyddns', 'SubDomain')
    SubDomain.objects.update(domain=None)


class Migration(migrations.Migration):

    dependencies = [
        ('pyddns', '0002_domain'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
