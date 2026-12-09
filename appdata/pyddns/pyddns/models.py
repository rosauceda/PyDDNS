from django.contrib import admin
from django.contrib.auth.models import User
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    city = models.CharField(max_length=150, blank=True)
    description = models.CharField(max_length=15, blank=True)


class DomainQuerySet(models.QuerySet):
    def active(self):
        return self.filter(active=True)


class Domain(models.Model):
    """A DNS zone served by this PyDDNS instance (e.g. ``ddns.example.com``).

    Subdomains are created inside a domain; the dyndns2 hostname is
    ``<subdomain>.<domain>``. Inactive domains keep their subdomains but
    refuse new subdomains and IP updates.
    """

    name = models.CharField(max_length=253, unique=True)
    active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)

    objects = DomainQuerySet.as_manager()

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.name = normalize_domain(self.name)
        super().save(*args, **kwargs)

    @classmethod
    def get_default(cls):
        """The domain preselected in forms: DNS_DOMAIN if registered and
        active, otherwise the first active domain (or None)."""
        from django.conf import settings

        default_name = normalize_domain(getattr(settings, 'DNS_DOMAIN', '') or '')
        qs = cls.objects.active()
        if default_name:
            match = qs.filter(name=default_name).first()
            if match:
                return match
        return qs.first()


def normalize_domain(name):
    return (name or '').strip().rstrip('.').lower()


def default_domain_id():
    """Default for SubDomain.domain: the DNS_DOMAIN zone (created on demand),
    so code that predates multi-domain support keeps working."""
    from django.conf import settings

    domain = Domain.get_default()
    if domain is None:
        name = normalize_domain(getattr(settings, 'DNS_DOMAIN', '') or '')
        if not name:
            return None
        domain, _ = Domain.objects.get_or_create(name=name)
    return domain.pk


class SubDomain(models.Model):
    name = models.CharField(max_length=150)
    domain = models.ForeignKey(
        Domain, on_delete=models.PROTECT, related_name='subdomains', default=default_domain_id,
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['name', 'domain'], name='unique_subdomain_per_domain'),
        ]

    def __str__(self):
        return self.fqdn

    @property
    def fqdn(self):
        return '%s.%s' % (self.name, self.domain.name)


def find_subdomain(fqdn, **filters):
    """Resolve ``label.zone`` to a SubDomain (or None).

    The first label is the subdomain, the rest is the domain name; this
    matches how subdomains are created (a single DNS label).
    """
    fqdn = normalize_domain(fqdn)
    if '.' not in fqdn:
        return None
    label, zone = fqdn.split('.', 1)
    return (
        SubDomain.objects.select_related('domain', 'user')
        .filter(name__iexact=label, domain__name=zone, **filters)
        .first()
    )


admin.site.register(Domain)
admin.site.register(SubDomain)
