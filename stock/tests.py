from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from rest_framework.test import APITestCase

from organizations.services import create_organization
from product.models import Product, ProductGroup, ProductVariant
from warehouse.models import Warehouse, WarehouseAccess

from .models import StockBalance, StockBatch, StockMovement
from .services import post_opening_balance


class StockAPITests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner")
        self.worker = users.create_user(username="worker")
        self.organization = create_organization(self.owner, name="Склад")
        self.warehouse = Warehouse.objects.create(organization=self.organization, name="Первый", code="first")
        product = Product.objects.create(
            organization=self.organization, short_name="Товар",
            group=ProductGroup.objects.create(organization=self.organization, name="Группа"),
            type=self.organization.product_types.create(name="Товар"),
        )
        self.variant = ProductVariant.objects.create(
            organization=self.organization, product=product, article="ITEM", name="Вариант",
        )
        self.position = {"organization": self.organization, "warehouse": self.warehouse, "variant": self.variant}
        self.base = f"/api/organizations/{self.organization.pk}/stock/"
        self.client.force_authenticate(self.owner)

    def test_opening_balance_is_idempotent_and_preserves_audit(self):
        values = {**self.position, "reference": "OPEN-1", "quantity": Decimal("12.500")}
        first = post_opening_balance(**values)
        self.assertEqual(post_opening_balance(**values).pk, first.pk)
        with self.assertRaises(ValidationError):
            post_opening_balance(**{**values, "quantity": Decimal("20")})
        self.assertEqual(StockBalance.objects.count(), 1)
        self.assertEqual(StockMovement.objects.count(), 1)
        StockBalance.objects.update(reserved_quantity=Decimal("2.500"))
        row = self.client.get(self.base + "balances/").data["results"][0]
        self.assertEqual(row["available_quantity"], "10.000")
        self.assertEqual(self.client.patch(f"{self.base}balances/{row['id']}/", {"quantity": 100}).status_code, 405)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockBalance.objects.create(**self.position, quantity=1)

    def test_stock_access_and_thresholds(self):
        batch = StockBatch.objects.create(
            organization=self.organization, variant=self.variant, batch_number="B-1",
        )
        post_opening_balance(**self.position, reference="OPEN-1", quantity=Decimal("5"), batch=batch)
        position = self.organization.positions.create(name="Кладовщик", code="warehouse")
        member = self.organization.members.create(user=self.worker, position=position)
        position.permissions.create(info_part="stock", can_view=True)
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(self.base + "batches/").data["count"], 0)
        self.assertEqual(self.client.get(self.base + "balances/").data["count"], 0)
        WarehouseAccess.objects.create(member=member, warehouse=self.warehouse)
        self.assertEqual(self.client.get(self.base + "batches/").data["count"], 1)
        self.assertEqual(self.client.get(self.base + "movements/", {"warehouse": self.warehouse.pk}).data["count"], 1)
        data = {"warehouse": self.warehouse.pk, "variant": self.variant.pk, "min_quantity": "10", "reorder_quantity": "20"}
        self.assertEqual(self.client.post(self.base + "minimums/", data).status_code, 403)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(self.base + "minimums/", {**data, "max_quantity": "5"}).status_code, 400)
        self.assertEqual(self.client.post(self.base + "minimums/", data).status_code, 201)

    def test_demo_seed_can_be_rerun(self):
        for _ in range(2):
            call_command("seed_demo_warehouse", owner=self.owner.username, products=2, stdout=StringIO())
        self.assertEqual(StockBalance.objects.count(), 8)
        self.assertEqual(StockMovement.objects.count(), 8)
