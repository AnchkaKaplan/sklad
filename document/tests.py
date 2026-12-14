from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from organizations.services import create_organization
from product.models import Product, ProductGroup, ProductVariant
from stock.models import StockBalance, StockMovement
from supplier.models import Counterparty
from warehouse.models import Warehouse, WarehouseAccess, WarehouseLocation, WarehouseZone


class StockOperationAPITests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner")
        self.worker = users.create_user(username="worker")
        self.organization = create_organization(self.owner, name="Склад")
        self.warehouse = Warehouse.objects.create(organization=self.organization, name="Главный", code="main")
        self.variant = self.make_variant(self.organization)
        self.url = f"/api/organizations/{self.organization.pk}/stock-operations/"
        self.client.force_authenticate(self.owner)

    def make_variant(self, organization):
        product = Product.objects.create(
            organization=organization, short_name="Товар",
            group=ProductGroup.objects.create(organization=organization, name="Группа"),
            type=organization.product_types.create(name="Товар"),
        )
        return ProductVariant.objects.create(organization=organization, product=product, article="ITEM", name="Вариант")

    def create_draft(self, number, kind, quantities, *, inbound=False):
        direction = "destination_warehouse" if kind == "receipt" or inbound else "source_warehouse"
        response = self.client.post(self.url, {
            "number": number, "kind": kind, direction: self.warehouse.pk,
            "lines": [{"variant": self.variant.pk, "quantity": quantity} for quantity in quantities],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return f"{self.url}{response.data['id']}/"

    def test_receipt_post_is_idempotent_and_updates_stock_once(self):
        detail = self.create_draft("R-001", "receipt", ["10.500"])
        self.assertFalse(StockBalance.objects.exists())
        for _ in range(2):
            posted = self.client.post(detail + "post/")
            self.assertEqual(posted.status_code, 200, posted.data)
            self.assertEqual(posted.data["status"], "posted")
        self.assertEqual(StockBalance.objects.get().quantity, Decimal("10.500"))
        self.assertEqual(StockMovement.objects.get().operation_line.operation.number, "R-001")
        self.assertEqual(self.client.patch(detail, {"comment": "Изменение"}).status_code, 409)

    def test_shipment_rolls_back_all_lines_if_available_quantity_is_insufficient(self):
        receipt = self.create_draft("R-001", "receipt", ["10"])
        self.assertEqual(self.client.post(receipt + "post/").status_code, 200)
        StockBalance.objects.update(reserved_quantity=Decimal("3"))
        shipment = self.create_draft("S-001", "shipment", ["4", "4"])
        rejected = self.client.post(shipment + "post/")
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertEqual(StockBalance.objects.get().quantity, Decimal("10"))
        self.assertEqual(StockMovement.objects.count(), 1)
        self.assertEqual(self.client.get(shipment).data["status"], "draft")
        patched = self.client.patch(shipment, {"lines": [{"variant": self.variant.pk, "quantity": "7"}]}, format="json")
        self.assertEqual(patched.status_code, 200, patched.data)
        self.assertEqual(len(patched.data["lines"]), 1)
        self.assertEqual(self.client.post(shipment + "post/").status_code, 200)
        self.assertEqual(StockBalance.objects.get().available_quantity, Decimal("0"))
        self.assertEqual(StockMovement.objects.get(kind="shipment").quantity_delta, Decimal("-7"))

    def test_warehouse_access_and_posting_permissions(self):
        detail = self.create_draft("R-001", "receipt", ["1"])
        position = self.organization.positions.create(name="Кладовщик", code="worker")
        member = self.organization.members.create(user=self.worker, position=position)
        permission = position.permissions.create(info_part="operations", can_view=True, can_create=True)
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(detail).status_code, 404)
        WarehouseAccess.objects.create(warehouse=self.warehouse, member=member)
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.client.post(detail + "post/").status_code, 403)
        permission.can_update = True
        permission.save(update_fields=["can_update"])
        self.assertEqual(self.client.post(detail + "post/").status_code, 200)

    def test_foreign_catalog_reference_is_rejected(self):
        foreign = create_organization(self.worker, name="Чужой")
        variant = self.make_variant(foreign)
        response = self.client.post(self.url, {
            "number": "R-001", "kind": "receipt", "destination_warehouse": self.warehouse.pk,
            "lines": [{"variant": variant.pk, "quantity": "1"}],
        }, format="json")
        self.assertEqual(response.status_code, 400, response.data)

    def test_transfer_writes_two_movements_and_reverses_idempotently(self):
        destination = Warehouse.objects.create(organization=self.organization, name="Второй", code="second")
        zone = WarehouseZone.objects.create(organization=self.organization, warehouse=destination, name="Зона", code="storage")
        cell = WarehouseLocation.objects.create(organization=self.organization, zone=zone, code="a-01")
        receipt = self.create_draft("R-001", "receipt", ["10"])
        self.assertEqual(self.client.post(receipt + "post/").status_code, 200)
        result = self.client.post(self.url, {
            "number": "T-001", "kind": "transfer", "source_warehouse": self.warehouse.pk,
            "destination_warehouse": destination.pk,
            "lines": [{"variant": self.variant.pk, "quantity": "4", "destination_location": cell.pk}],
        }, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        detail = f"{self.url}{result.data['id']}/"
        posted = self.client.post(detail + "post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        transfers = StockMovement.objects.filter(kind="transfer")
        self.assertEqual(list(transfers.order_by("quantity_delta").values_list("quantity_delta", flat=True)), [-4, 4])
        self.assertEqual(StockBalance.objects.get(warehouse=destination, location=cell).quantity, 4)
        first = self.client.post(detail + "reverse/", {"number": "REV-001"}, format="json")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data["reversal_of"], result.data["id"])
        duplicate = self.client.post(detail + "reverse/", {"number": "REV-001"}, format="json")
        self.assertEqual(duplicate.data["id"], first.data["id"])
        self.assertEqual(self.client.get(detail).data["status"], "reversed")
        self.assertEqual(self.client.post(detail + "post/").status_code, 400)
        self.assertEqual(StockBalance.objects.get(warehouse=self.warehouse).quantity, 10)
        self.assertEqual(StockBalance.objects.get(warehouse=destination, location=cell).quantity, 0)
        self.assertEqual(StockMovement.objects.filter(kind="reversal").count(), 2)

    def test_cancel_draft_and_reject_reversal_of_consumed_receipt(self):
        draft = self.create_draft("R-CANCEL", "receipt", ["8"])
        self.assertEqual(self.client.post(draft + "cancel/").data["status"], "cancelled")
        self.assertEqual(self.client.post(draft + "post/").status_code, 400)
        self.assertFalse(StockMovement.objects.exists())
        receipt = self.create_draft("R-001", "receipt", ["10"])
        self.assertEqual(self.client.post(receipt + "post/").status_code, 200)
        write_off = self.create_draft("W-001", "write_off", ["4"])
        self.assertEqual(self.client.post(write_off + "post/").status_code, 200)
        failed = self.client.post(receipt + "reverse/", {"number": "REV-001"}, format="json")
        self.assertEqual(failed.status_code, 400, failed.data)
        self.assertEqual(self.client.get(receipt).data["status"], "posted")
        self.assertEqual(StockBalance.objects.get().quantity, 6)
        self.assertFalse(StockMovement.objects.filter(kind="reversal").exists())
        self.assertEqual(self.client.post(write_off + "reverse/", {"number": "REV-001"}).status_code, 200)
        self.assertEqual(StockBalance.objects.get().quantity, 10)

    def test_transfer_requires_access_to_both_warehouses(self):
        destination = Warehouse.objects.create(organization=self.organization, name="Второй", code="second")
        payload = {
            "number": "T-001", "kind": "transfer", "source_warehouse": self.warehouse.pk,
            "destination_warehouse": destination.pk,
            "lines": [{"variant": self.variant.pk, "quantity": "4"}],
        }
        operation = self.client.post(self.url, payload, format="json")
        self.assertEqual(operation.status_code, 201, operation.data)
        position = self.organization.positions.create(name="Кладовщик", code="worker")
        member = self.organization.members.create(user=self.worker, position=position)
        position.permissions.create(info_part="operations", can_view=True, can_create=True, can_update=True)
        WarehouseAccess.objects.create(warehouse=self.warehouse, member=member)
        self.client.force_authenticate(self.worker)
        detail = f"{self.url}{operation.data['id']}/"
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.post(detail + "post/").status_code, 404)
        self.assertEqual(self.client.post(self.url, {**payload, "number": "T-002"}, format="json").status_code, 400)

    def test_return_requires_customer_and_adds_stock(self):
        data = {
            "number": "RETURN-001", "kind": "return", "destination_warehouse": self.warehouse.pk,
            "lines": [{"variant": self.variant.pk, "quantity": "3"}],
        }
        self.assertEqual(self.client.post(self.url, data, format="json").status_code, 400)
        supplier = Counterparty.objects.create(organization=self.organization, name="Поставщик", is_supplier=True)
        self.assertEqual(self.client.post(self.url, {**data, "counterparty": supplier.pk}, format="json").status_code, 400)
        customer = Counterparty.objects.create(organization=self.organization, name="Покупатель", is_customer=True)
        response = self.client.post(self.url, {**data, "counterparty": customer.pk}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post(f"{self.url}{response.data['id']}/post/").status_code, 200)
        self.assertEqual(StockBalance.objects.get().quantity, 3)
        self.assertEqual(StockMovement.objects.get().kind, "return")

    def test_adjustment_requires_reason_and_supports_both_directions(self):
        inbound = self.create_draft("A-001", "adjustment", ["8"], inbound=True)
        self.assertEqual(self.client.post(inbound + "post/").status_code, 400)
        self.assertEqual(self.client.patch(inbound, {"comment": "Обнаружен излишек"}).status_code, 200)
        self.assertEqual(self.client.post(inbound + "post/").status_code, 200)
        outbound = self.create_draft("A-002", "adjustment", ["2"])
        self.assertEqual(self.client.patch(outbound, {"comment": "Недостача"}).status_code, 200)
        self.assertEqual(self.client.post(outbound + "post/").status_code, 200)
        self.assertEqual(StockBalance.objects.get().quantity, 6)

    def test_workspace_is_served_at_root(self):
        response = self.client.get("/")
        self.assertContains(response, "Вход в систему")
        self.assertContains(response, "/static/document/workspace.js")
