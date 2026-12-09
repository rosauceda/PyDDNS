import re

from django.contrib.auth import get_user_model
from rest_framework import serializers

from common.models import Activity_log
from pyddns.models import Domain, SubDomain, normalize_domain


User = get_user_model()

SUBDOMAIN_RE = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9-]{0,62}$')


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name',
            'is_superuser', 'password',
        ]
        read_only_fields = ['id']

    def create(self, validated_data):
        password = validated_data.pop('password', None)
        user = User(**validated_data)
        if password:
            user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class DomainSerializer(serializers.ModelSerializer):
    class Meta:
        model = Domain
        fields = ['id', 'name', 'active']


class SubDomainSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(read_only=True)
    fqdn = serializers.SerializerMethodField()
    # Domain name (e.g. "ddns.example.com"); defaults to DNS_DOMAIN.
    domain = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = SubDomain
        fields = ['id', 'name', 'domain', 'user', 'fqdn']
        # Uniqueness per domain is checked in validate(), so that "domain"
        # can stay optional (it defaults to DNS_DOMAIN).
        validators = []

    def get_fqdn(self, obj):
        return obj.fqdn

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['domain'] = instance.domain.name
        return data

    def validate_name(self, value):
        if not SUBDOMAIN_RE.match(value):
            raise serializers.ValidationError(
                "must match DNS label pattern: alphanumeric and hyphens, 1-63 chars, no leading hyphen"
            )
        return value.lower()

    def validate_domain(self, value):
        if not value:
            domain = Domain.get_default()
        else:
            domain = Domain.objects.active().filter(name=normalize_domain(value)).first()
        if domain is None:
            raise serializers.ValidationError("unknown or disabled domain")
        return domain

    def validate(self, attrs):
        if self.instance is None and 'domain' not in attrs:
            attrs['domain'] = self.validate_domain('')
        domain = attrs.get('domain', getattr(self.instance, 'domain', None))
        name = attrs.get('name', getattr(self.instance, 'name', None))
        qs = SubDomain.objects.filter(name=name, domain=domain)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({'name': 'already exists in this domain'})
        return attrs


class ActivityLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = Activity_log
        fields = [
            'id_log', 'date', 'action', 'ip', 'xforward',
            'user_affected', 'domain', 'agent', 'code', 'result',
        ]
        read_only_fields = fields


class IPUpdateSerializer(serializers.Serializer):
    ip = serializers.IPAddressField()
