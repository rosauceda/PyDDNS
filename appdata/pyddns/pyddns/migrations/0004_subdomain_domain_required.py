import django.db.models.deletion
import pyddns.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pyddns', '0003_migrate_dns_domain'),
    ]

    operations = [
        migrations.AlterField(
            model_name='subdomain',
            name='domain',
            field=models.ForeignKey(
                default=pyddns.models.default_domain_id,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='subdomains',
                to='pyddns.domain',
            ),
        ),
        migrations.AlterField(
            model_name='subdomain',
            name='name',
            field=models.CharField(max_length=150),
        ),
        migrations.AddConstraint(
            model_name='subdomain',
            constraint=models.UniqueConstraint(fields=('name', 'domain'), name='unique_subdomain_per_domain'),
        ),
    ]
