import datetime

import django
import pytest
from freezegun import freeze_time
from django.core.exceptions import FieldError
from django.db.models import Q
from django.db.models.functions import Lower, Substr
from django.db.utils import ProgrammingError
from django.utils import timezone

import django_pg_upsert
from .starwars import models
from .starwars.models import Account, Human, Pet, TenantAccount


@pytest.fixture
def pet():
    return models.Pet(age=12, name="dog")


@freeze_time("2020-01-01 12:00:00")
class TestSqlExpression:
    def test_without_pass_params(self, pet):
        sql = django_pg_upsert.Upsert(pet).as_sql()

        assert sql == [
            (
                'INSERT INTO "starwars_pet" ("name", "alias_name", "age", "created_at", "updated_at", "owner_id") VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING',  # noqa
                (
                    "dog",
                    None,
                    12,
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    None,
                ),
            )
        ]

    def test_with_constraint(self, pet):
        sql = django_pg_upsert.Upsert(pet, constraint="starwars_pet_name_key").as_sql()

        assert sql == [
            (
                'INSERT INTO "starwars_pet" ("name", "alias_name", "age", "created_at", "updated_at", "owner_id") VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT ON CONSTRAINT starwars_pet_name_key DO NOTHING',  # noqa
                (
                    "dog",
                    None,
                    12,
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    None,
                ),
            )
        ]

    def test_with_fields(self, pet):
        sql = django_pg_upsert.Upsert(pet, fields=["name"]).as_sql()

        assert sql == [
            (
                'INSERT INTO "starwars_pet" ("name", "alias_name", "age", "created_at", "updated_at", "owner_id") VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT ("name") DO NOTHING',  # noqa
                (
                    "dog",
                    None,
                    12,
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    None,
                ),
            )
        ]

    def test_with_expression_target(self, pet):
        [(sql, _)] = django_pg_upsert.Upsert(pet, fields=[Lower("name")]).as_sql()

        assert sql.endswith('ON CONFLICT ((LOWER("starwars_pet"."name"))) DO NOTHING')

    def test_expression_target_and_predicate_parameter_order(self, pet):
        [(sql, params)] = django_pg_upsert.Upsert(
            pet,
            fields=["age", Substr("name", 1, 3)],
            conflict_where=Q(age__gte=10),
            update=["age"],
            update_where=Q(age__lt=100),
        ).as_sql()

        assert sql.endswith(
            'ON CONFLICT ("age", (SUBSTRING("starwars_pet"."name", %s, %s))) WHERE "starwars_pet"."age" >= %s '
            'DO UPDATE SET "age" = EXCLUDED."age" WHERE "starwars_pet"."age" < %s'
        )
        assert params[6:] == (1, 3, 10, 100)

    def test_expression_target_cannot_join_other_tables(self, pet):
        with pytest.raises(FieldError, match="Joined field references are not permitted"):
            django_pg_upsert.Upsert(pet, fields=[Lower("owner__name")]).as_sql()

    def test_with_update(self, pet):
        sql = django_pg_upsert.Upsert(pet, fields=["name"], update=["age"]).as_sql()
        assert sql == [
            (
                'INSERT INTO "starwars_pet" ("name", "alias_name", "age", "created_at", "updated_at", "owner_id") VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT ("name") DO UPDATE SET "age" = EXCLUDED."age"',  # noqa
                (
                    "dog",
                    None,
                    12,
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    None,
                ),
            )
        ]

    def test_with_update_where_q_object(self, pet):
        sql = django_pg_upsert.Upsert(pet, fields=["name"], update=["age"], update_where=Q(age__lt=100)).as_sql()
        assert sql == [
            (
                'INSERT INTO "starwars_pet" ("name", "alias_name", "age", "created_at", "updated_at", "owner_id") VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT ("name") DO UPDATE SET "age" = EXCLUDED."age" WHERE "starwars_pet"."age" < %s',  # noqa
                (
                    "dog",
                    None,
                    12,
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    None,
                    100,
                ),
            )
        ]

    def test_with_update_where_raw_sql(self, pet):
        sql = django_pg_upsert.Upsert(
            pet,
            fields=["name"],
            update=["age"],
            update_where="EXCLUDED.age > starwars_pet.age",
        ).as_sql()
        assert sql == [
            (
                'INSERT INTO "starwars_pet" ("name", "alias_name", "age", "created_at", "updated_at", "owner_id") VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT ("name") DO UPDATE SET "age" = EXCLUDED."age" WHERE EXCLUDED.age > starwars_pet.age',  # noqa
                (
                    "dog",
                    None,
                    12,
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
                    None,
                ),
            )
        ]

    def test_update_where_without_update(self, pet):
        with pytest.raises(ValueError):
            django_pg_upsert.Upsert(pet, fields=["name"], update_where=Q(age__lt=100)).as_sql()

    def test_conflict_where_and_update_where_parameter_order(self, pet):
        [(sql, params)] = django_pg_upsert.Upsert(
            pet,
            fields=["name"],
            conflict_where=Q(age__gte=10),
            update=["age"],
            update_where=Q(age__lt=100),
        ).as_sql()

        assert sql.endswith(
            'ON CONFLICT ("name") WHERE "starwars_pet"."age" >= %s '
            'DO UPDATE SET "age" = EXCLUDED."age" WHERE "starwars_pet"."age" < %s'
        )
        assert params == (
            "dog",
            None,
            12,
            datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
            datetime.datetime(2020, 1, 1, 12, 0, tzinfo=datetime.timezone.utc),
            None,
            10,
            100,
        )

    @pytest.mark.parametrize("kwargs", [{}, {"fields": []}, {"constraint": "starwars_pet_name_key"}])
    def test_conflict_where_requires_fields(self, pet, kwargs):
        with pytest.raises(ValueError, match="conflict_where"):
            django_pg_upsert.Upsert(pet, conflict_where=Q(alias_name__isnull=True), **kwargs)

    @pytest.mark.parametrize("predicate", ["", " \t\n"])
    def test_conflict_where_rejects_blank_sql(self, pet, predicate):
        with pytest.raises(ValueError, match="conflict_where must not be blank"):
            django_pg_upsert.Upsert(pet, fields=["name"], conflict_where=predicate)


@pytest.mark.django_db
class TestPartialUniqueIndex:
    def test_batch_update_only_active_rows_matching_update_where(self):
        email = "user@example.com"
        active = Account.objects.create(email=email, login_count=1)
        options = {
            "fields": ["email"],
            "conflict_where": Q(deleted_at__isnull=True),
            "update": ["login_count"],
            "update_where": Q(login_count__lt=4),
        }

        Account.objects.insert_conflict(
            data=[
                {"email": email, "login_count": 5},
                {"email": email, "deleted_at": timezone.now(), "login_count": 8},
            ],
            **options,
        )
        Account.objects.insert_conflict(data={"email": email, "login_count": 7}, **options)

        active.refresh_from_db()
        assert active.login_count == 5
        assert Account.objects.get(email=email, deleted_at__isnull=False).login_count == 8

    def test_standalone_do_nothing_with_sql_predicate(self):
        email = "user@example.com"
        Account.objects.create(email=email, login_count=1)
        django_pg_upsert.insert_conflict(
            Account(email=email, login_count=5),
            fields=["email"],
            conflict_where="deleted_at IS NULL",
        )

        assert Account.objects.get(email=email).login_count == 1

    @pytest.mark.skipif(django.VERSION < (4, 0), reason="UniqueConstraint expressions require Django 4.0")
    def test_batch_upsert_with_partial_expression_index(self):
        account = TenantAccount.objects.create(tenant="one", email="user@example.com", login_count=1)
        email = "USER@example.com"
        deleted_at = timezone.now()

        TenantAccount.objects.insert_conflict(
            data=[
                {"tenant": "one", "email": email, "login_count": 5},
                {"tenant": "two", "email": email, "login_count": 8},
                {"tenant": "one", "email": email, "deleted_at": deleted_at, "login_count": 9},
            ],
            fields=["tenant", Lower("email")],
            conflict_where=Q(deleted_at__isnull=True),
            update=["login_count"],
        )

        account.refresh_from_db()
        assert account.login_count == 5
        assert set(TenantAccount.objects.values_list("tenant", "email", "deleted_at", "login_count")) == {
            ("one", "user@example.com", None, 5),
            ("two", email, None, 8),
            ("one", email, deleted_at, 9),
        }


@pytest.mark.django_db
class TestInsertConflict:
    def assert_create_single_record(self):
        records = models.Pet.objects.all()

        assert len(records) == 1
        record = records[0]
        assert record.age == 12
        assert record.name == "dog"

    def test_upsert_without_arguments(self):
        Pet.objects.insert_conflict(data={"name": "dog", "age": 12})
        Pet.objects.insert_conflict(data={"name": "dog", "age": 20})

        self.assert_create_single_record()

    def test_upsert_with_constraint_name(self):
        Pet.objects.insert_conflict(data={"name": "dog", "age": 12}, constraint="starwars_pet_name_key")
        Pet.objects.insert_conflict(data={"name": "dog", "age": 20}, constraint="starwars_pet_name_key")

        self.assert_create_single_record()

        with pytest.raises(ProgrammingError):
            Pet.objects.insert_conflict(data={"name": "dog", "age": 20}, constraint="unknown")

    def test_not_raise_error(self, pet):
        Pet.objects.insert_conflict(data={"name": "yoda", "age": 12}, constraint="starwars_pet_name_key")

        models.Pet(age=12, name="dog").save()

    def test_with_fk_relations(self):
        owner = Human(name="John")
        owner.save()

        owner.pet_set.insert_conflict(data={"name": "dog", "age": 12})
        owner.pet_set.insert_conflict(data={"name": "dog", "age": 12})

        self.assert_create_single_record()

    def test_upsert_with_field_names(self):
        Pet.objects.insert_conflict(data={"name": "dog", "age": 12}, fields=["name"])

        Pet.objects.insert_conflict(data={"name": "dog", "age": 20}, fields=["name"])

        self.assert_create_single_record()

    def test_use_constraint_and_fields_in_same_time(self):
        with pytest.raises(ValueError):
            Pet.objects.insert_conflict(
                data={"name": "dog", "age": 20},
                fields=["name"],
                constraint="starwars_pet_name_key",
            )

    def test_standalone_method(self, pet):
        django_pg_upsert.insert_conflict(pet)
        django_pg_upsert.insert_conflict(pet)

        self.assert_create_single_record()

    def test_standalone_method_with_constraint(self, pet):
        django_pg_upsert.insert_conflict(pet, constraint="starwars_pet_name_key")
        django_pg_upsert.insert_conflict(pet, constraint="starwars_pet_name_key")

        self.assert_create_single_record()

    def test_standalone_method_with_fields(self, pet):
        django_pg_upsert.insert_conflict(pet, fields=["name"])
        self.assert_create_single_record()

    def test_update_on_conflict(self, pet):
        pet.save()
        Pet.objects.insert_conflict(
            data={"name": pet.name, "age": 100, "alias_name": "yoda"},
            constraint="starwars_pet_name_key",
            update=["age", "alias_name"],
        )

        records = models.Pet.objects.all()
        assert len(records) == 1
        pet.refresh_from_db()
        assert pet.age == 100
        assert pet.alias_name == "yoda"
        assert pet.name == "dog"

    def test_update_on_conflict_with_update_where(self, pet):
        pet.save()

        Pet.objects.insert_conflict(
            data={"name": pet.name, "age": 100},
            fields=["name"],
            update=["age"],
            update_where=Q(age__gt=50),
        )

        pet.refresh_from_db()
        assert pet.age == 12

        Pet.objects.insert_conflict(
            data={"name": pet.name, "age": 100},
            fields=["name"],
            update=["age"],
            update_where=Q(age__lt=50),
        )

        pet.refresh_from_db()
        assert pet.age == 100

    def test_update_on_conflict_with_raw_update_where(self, pet):
        pet.save()

        Pet.objects.insert_conflict(
            data={"name": pet.name, "age": 5},
            fields=["name"],
            update=["age"],
            update_where="EXCLUDED.age > starwars_pet.age",
        )

        pet.refresh_from_db()
        assert pet.age == 12

        Pet.objects.insert_conflict(
            data={"name": pet.name, "age": 100},
            fields=["name"],
            update=["age"],
            update_where="EXCLUDED.age > starwars_pet.age",
        )

        pet.refresh_from_db()
        assert pet.age == 100

    def test_standalone_method_update_where(self, pet):
        pet.save()
        pet.age = 100

        django_pg_upsert.insert_conflict(pet, fields=["name"], update=["age"], update_where=Q(age__gt=50))
        pet.refresh_from_db()
        assert pet.age == 12

    def test_standalone_method_update(self, pet):
        pet.save()
        pet.age = 100
        django_pg_upsert.insert_conflict(pet, fields=["name"], update=["age"])
        records = models.Pet.objects.all()
        assert len(records) == 1
        assert len(records) == 1
        pet.refresh_from_db()
        assert pet.age == 100
        assert pet.name == "dog"


@pytest.mark.django_db
class TestBulkUpsert:
    def assert_two_records(self):
        records = models.Pet.objects.order_by("name")
        assert len(records) == 2
        assert records[0].age == 8
        assert records[0].name == "cat"
        assert records[1].age == 12
        assert records[1].name == "dog"

        return records

    def test_bulk_upsert_without_arguments(self):
        Pet.objects.insert_conflict(data={"name": "dog", "age": 12})
        Pet.objects.insert_conflict(data=[{"name": "dog", "age": 20}, {"name": "cat", "age": 8}])

        self.assert_two_records()

    def test_bulk_standalone_method(self):
        cat = models.Pet(age=8, name="cat")
        dog = models.Pet(age=12, name="dog")

        django_pg_upsert.insert_conflict([cat, dog])
        django_pg_upsert.insert_conflict([cat, dog])

        self.assert_two_records()

    def test_bulk_update_on_conflict(self):
        cat = models.Pet(age=3, name="cat")
        dog = models.Pet(age=2, name="dog")

        cat.save()
        dog.save()

        Pet.objects.insert_conflict(
            data=[
                {"name": "dog", "age": 12, "alias_name": "yoda"},
                {"name": "cat", "age": 8, "alias_name": "grogu"},
            ],
            constraint="starwars_pet_name_key",
            update=["age", "alias_name"],
        )

        records = self.assert_two_records()

        assert records[0].alias_name == "grogu"
        assert records[1].alias_name == "yoda"

    def test_bulk_update_on_conflict_with_update_where(self):
        models.Pet(age=3, name="cat").save()
        models.Pet(age=2, name="dog").save()

        Pet.objects.insert_conflict(
            data=[
                {"name": "dog", "age": 12},
                {"name": "cat", "age": 8},
            ],
            fields=["name"],
            update=["age"],
            update_where=Q(age__lt=3),
        )

        records = models.Pet.objects.order_by("name")
        assert records[0].age == 3
        assert records[1].age == 12

    def test_bulk_standalone_method_update(self):
        cat = models.Pet(age=3, name="cat")
        dog = models.Pet(age=2, name="dog")

        cat.save()
        dog.save()

        cat.age = 8
        cat.alias_name = "grogu"

        dog.age = 12
        dog.alias_name = "yoda"

        django_pg_upsert.insert_conflict([cat, dog], fields=["name"], update=["age", "alias_name"])

        records = self.assert_two_records()

        assert records[0].alias_name == "grogu"
        assert records[1].alias_name == "yoda"
