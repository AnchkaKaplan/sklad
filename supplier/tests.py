from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from organizations.services import create_organization
from product.models import Product, ProductGroup, ProductVariant

from .models import Counterparty


class CounterpartyAPITests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner")
        self.worker = users.create_user(username="worker")
        self.organization = create_organization(self.owner, name="Склад")
        self.foreign = create_organization(self.worker, name="Другой склад")
        self.base = f"/api/organizations/{self.organization.pk}/"
        self.counterparties = self.base + "counterparties/"
        self.links = self.base + "supplier-products/"
        self.client.force_authenticate(self.owner)

    def make_variant(self, organization):
        product = Product.objects.create(
            organization=organization, short_name="Товар",
            group=ProductGroup.objects.create(organization=organization, name="Группа"),
            type=organization.product_types.create(name="Товар"),
        )
        return ProductVariant.objects.create(organization=organization, product=product, article="ITEM", name="Вариант")

    def test_create_dual_role_filter_search_and_archive(self):
        data = {"name": "Партнёр", "is_supplier": True, "is_customer": True, "tax_id": "001234"}
        self.assertEqual(self.client.post(self.counterparties, {"name": "Без роли"}, format="json").status_code, 400)
        response = self.client.post(self.counterparties, data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        pk = response.data["id"]
        for role in ("supplier", "customer"):
            result = self.client.get(self.counterparties, {"role": role, "search": "001234"})
            self.assertEqual([row["id"] for row in result.data], [pk])
        detail = f"{self.counterparties}{pk}/"
        self.assertEqual(
            self.client.patch(detail, {"is_supplier": False, "is_customer": False}, format="json").status_code, 400,
        )
        self.assertEqual(self.client.patch(detail, {"is_archived": True}, format="json").status_code, 200)
        self.assertEqual(self.client.get(self.counterparties).data, [])
        self.assertEqual(self.client.get(self.counterparties, {"archived": "true"}).data[0]["id"], pk)

    def test_supplier_product_links_are_scoped_and_unique(self):
        supplier = Counterparty.objects.create(organization=self.organization, name="Поставщик", is_supplier=True)
        buyer = Counterparty.objects.create(organization=self.organization, name="Покупатель", is_customer=True)
        foreign = Counterparty.objects.create(organization=self.foreign, name="Чужой поставщик", is_supplier=True)
        own_variant = self.make_variant(self.organization)
        foreign_variant = self.make_variant(self.foreign)
        data = {"supplier": supplier.pk, "variant": own_variant.pk, "purchase_price": "10.0000"}
        for invalid in (
            {"supplier": buyer.pk}, {"supplier": foreign.pk}, {"variant": foreign_variant.pk}, {"purchase_price": "-1"},
        ):
            self.assertEqual(self.client.post(self.links, {**data, **invalid}, format="json").status_code, 400)
        result = self.client.post(self.links, data, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.client.post(self.links, data, format="json").status_code, 400)
        detail = f"{self.links}{result.data['id']}/"
        self.assertEqual(self.client.patch(detail, {"delivery_days": 3}, format="json").status_code, 200)
        self.assertEqual(self.client.get(self.links, {"variant": own_variant.pk}).data[0]["delivery_days"], 3)
        self.assertEqual(self.client.delete(detail).status_code, 204)

    def test_counterparty_access_requires_section_permissions(self):
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(self.counterparties).status_code, 404)
        position = self.organization.positions.create(name="Читатель", code="reader")
        self.organization.members.create(user=self.worker, position=position)
        position.permissions.create(info_part="counterparties", can_view=True)
        foreign = Counterparty.objects.create(organization=self.foreign, name="Чужой", is_customer=True)
        self.assertEqual(self.client.get(self.counterparties).status_code, 200)
        self.assertEqual(self.client.get(f"{self.counterparties}{foreign.pk}/").status_code, 404)
        self.assertEqual(
            self.client.post(self.counterparties, {"name": "Новая", "is_customer": True}).status_code, 403,
        )
