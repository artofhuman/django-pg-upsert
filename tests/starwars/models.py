import django
from django.db import models
from django.db.models.functions import Lower
from django_pg_upsert import PgUpsertManager


class Human(models.Model):
    name = models.CharField(max_length=100)


class Pet(models.Model):
    name = models.CharField(max_length=30, unique=True)
    alias_name = models.CharField(blank=True, null=True, max_length=30)
    age = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = PgUpsertManager()

    owner = models.ForeignKey(Human, on_delete=models.CASCADE, null=True)


class Account(models.Model):
    email = models.EmailField()
    deleted_at = models.DateTimeField(null=True)
    login_count = models.PositiveIntegerField(default=0)

    objects = PgUpsertManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["email"],
                condition=models.Q(deleted_at__isnull=True),
                name="unique_active_account_email",
            )
        ]


class TenantAccount(models.Model):
    tenant = models.CharField(max_length=30)
    email = models.EmailField()
    deleted_at = models.DateTimeField(null=True)
    login_count = models.PositiveIntegerField(default=0)

    objects = PgUpsertManager()

    class Meta:
        if django.VERSION >= (4, 0):
            constraints = [
                models.UniqueConstraint(
                    "tenant",
                    Lower("email").desc(),
                    condition=models.Q(deleted_at__isnull=True),
                    name="unique_active_tenant_email_ci",
                )
            ]
