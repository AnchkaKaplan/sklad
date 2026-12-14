from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from organizations.services import create_organization

from .models import PriceType, Product, ProductGroup, ProductPrice, ProductVariant


class CatalogAPITests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner")
        self.worker = users.create_user(username="worker")
        self.organization = create_organization(self.owner, name="Склад")
        self.foreign = create_organization(self.worker, name="Другой склад")
        self.base = f"/api/organizations/{self.organization.pk}/"
        self.client.force_authenticate(self.owner)
        self.group = self.organization.organization.create(name="Инструменты")
        self.product_type = self.organization.product_types.create(name="Товар")
        self.unit = self.organization.units_of_measure.create(name="Штука", symbol="шт.")

    def test_create_search_archive_and_protect_references(self):
        products = self.base + "products/"
        data = {
            "short_name": "Молоток", "group": self.group.pk, "type": self.product_type.pk,
            "base_unit": self.unit.pk, "created_by": self.worker.pk,
        }
        response = self.client.post(products, data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        product = Product.objects.get(pk=response.data["id"])
        self.assertEqual(product.created_by, self.owner)
        detail = f"{products}{product.pk}/"
        self.assertEqual(len(self.client.get(products, {"search": "Молот"}).data), 1)
        self.assertEqual(self.client.delete(f"{self.base}units/{self.unit.pk}/").status_code, 409)
        self.assertEqual(self.client.patch(detail, {"is_archived": True}, format="json").status_code, 200)
        self.assertEqual(self.client.get(products).data, [])
        self.assertEqual(len(self.client.get(products, {"archived": "true"}).data), 1)
        self.assertEqual(self.client.get(detail).status_code, 200)

    def test_groups_reject_cycles_and_foreign_parents(self):
        groups = self.base + "product-groups/"
        child = self.client.post(groups, {"name": "Ручной инструмент", "parent": self.group.pk})
        self.assertEqual(child.status_code, 201, child.data)
        self.assertEqual(
            self.client.patch(f"{groups}{self.group.pk}/", {"parent": child.data["id"]}).status_code, 400,
        )
        foreign = ProductGroup.objects.create(organization=self.foreign, name="Чужая")
        self.assertEqual(self.client.post(groups, {"name": "Категория", "parent": foreign.pk}).status_code, 400)
        self.assertEqual(self.client.get(f"{groups}{foreign.pk}/").status_code, 404)

    def test_catalog_permissions_and_foreign_references(self):
        products = self.base + "products/"
        foreign_unit = self.foreign.units_of_measure.create(name="Другой", symbol="шт.")
        data = {
            "short_name": "Молоток", "group": self.group.pk, "type": self.product_type.pk,
            "base_unit": foreign_unit.pk,
        }
        self.assertEqual(self.client.post(products, data, format="json").status_code, 400)
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(products).status_code, 404)
        position = self.organization.positions.create(name="Читатель", code="reader")
        position.permissions.create(info_part="catalog", can_view=True)
        self.organization.members.create(user=self.worker, position=position)
        self.assertEqual(self.client.get(products).status_code, 200)
        data["base_unit"] = self.unit.pk
        self.assertEqual(self.client.post(products, data, format="json").status_code, 403)

    def create_product(self, organization):
        return Product.objects.create(
            organization=organization,
            group=ProductGroup.objects.create(organization=organization, name="Напитки"),
            type=organization.product_types.create(name="Товар"),
            base_unit=organization.units_of_measure.create(name="Штука", symbol="шт."),
            short_name="Вода",
        )

    def test_variant_package_and_barcode_lookup(self):
        product = self.create_product(self.organization)
        variants = self.base + "product-variants/"
        packages = self.base + "product-packages/"
        barcodes = self.base + "product-barcodes/"
        variant_data = {"product": product.pk, "article": "WATER-1", "name": "1 литр", "attributes": {"volume": 1}}
        response = self.client.post(variants, variant_data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        variant = response.data["id"]
        self.assertEqual(self.client.post(variants, variant_data, format="json").status_code, 400)
        package_data = {"variant": variant, "name": "Коробка", "units_per_package": "12.000"}
        self.assertEqual(self.client.post(packages, {**package_data, "units_per_package": "0"}).status_code, 400)
        response = self.client.post(packages, package_data)
        self.assertEqual(response.status_code, 201, response.data)
        package = response.data["id"]
        barcode_data = {"variant": variant, "package": package, "code": "001234", "is_primary": True}
        response = self.client.post(barcodes, barcode_data)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post(barcodes, {**barcode_data, "code": "000002"}).status_code, 400)
        unit = self.client.post(barcodes, {"variant": variant, "code": "000001"})
        self.assertEqual(unit.status_code, 201, unit.data)
        self.assertEqual(self.client.post(barcodes, {"variant": variant, "code": "000001"}).status_code, 400)
        lookup_url = barcodes + "lookup/"
        result = self.client.get(lookup_url, {"code": "001234"})
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual((result.data["product"], result.data["units_per_package"]), (product.pk, "12.000"))
        self.assertEqual(self.client.get(lookup_url, {"code": "000001"}).data["units_per_package"], "1.000")
        self.assertEqual(self.client.get(lookup_url, {"code": "1234"}).status_code, 404)
        self.assertEqual(self.client.patch(f"{packages}{package}/", {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(self.client.get(lookup_url, {"code": "001234"}).status_code, 404)
        self.assertEqual(self.client.patch(f"{variants}{variant}/", {"is_archived": True}, format="json").status_code, 200)
        self.assertEqual(self.client.get(lookup_url, {"code": "000001"}).status_code, 404)

    def test_variant_links_and_codes_are_scoped(self):
        foreign_product = self.create_product(self.foreign)
        foreign_variant = ProductVariant.objects.create(
            organization=self.foreign, product=foreign_product, article="WATER", name="Чужой вариант",
        )
        foreign_variant.barcodes.create(organization=self.foreign, code="001234")
        own_product = self.create_product(self.organization)
        variant = ProductVariant.objects.create(
            organization=self.organization, product=own_product, article="WATER", name="Вариант",
        )
        second = ProductVariant.objects.create(
            organization=self.organization, product=own_product, article="WATER-2", name="Другой вариант",
        )
        package = second.packages.create(organization=self.organization, name="Коробка", units_per_package=6)
        self.assertEqual(self.client.post(
            self.base + "product-variants/", {"product": foreign_product.pk, "article": "FOREIGN", "name": "Вариант"}
        ).status_code, 400)
        barcodes = self.base + "product-barcodes/"
        self.assertEqual(self.client.get(barcodes + "lookup/", {"code": "001234"}).status_code, 404)
        self.assertEqual(self.client.post(
            barcodes, {"variant": foreign_variant.pk, "code": "001234"},
        ).status_code, 400)
        self.assertEqual(self.client.post(
            barcodes, {"variant": variant.pk, "package": package.pk, "code": "001234"},
        ).status_code, 400)
        self.assertEqual(self.client.post(barcodes, {"variant": variant.pk, "code": "001234"}).status_code, 201)

    def test_price_history_closes_previous_interval_and_resolves_at_time(self):
        variant = ProductVariant.objects.create(
            organization=self.organization, product=self.create_product(self.organization),
            article="WATER", name="Вода",
        )
        response = self.client.post(self.base + "price-types/", {"name": "Розничная"})
        self.assertEqual(response.status_code, 201, response.data)
        price_type = response.data["id"]
        url = self.base + "product-prices/"
        data = {"variant": variant.pk, "price_type": price_type, "amount": "10.0000"}
        first = self.client.post(url, {**data, "effective_from": "2026-01-01T00:00:00Z"}, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        second = self.client.post(
            url, {**data, "amount": "12.0000", "effective_from": "2026-02-01T00:00:00Z"}, format="json"
        )
        self.assertEqual(second.status_code, 201, second.data)
        for at, expected in (("2026-01-31T23:59:59Z", first), ("2026-02-01T00:00:00Z", second)):
            result = self.client.get(url, {"variant": variant.pk, "price_type": price_type, "at": at})
            self.assertEqual([row["id"] for row in result.data], [expected.data["id"]])
        detail = f"{url}{first.data['id']}/"
        self.assertEqual(self.client.get(detail).data["effective_to"], second.data["effective_from"])
        self.assertEqual(self.client.patch(detail, {"amount": "1"}).status_code, 405)
        self.assertEqual(
            self.client.post(url, {**data, "effective_from": "2026-01-15T00:00:00Z"}, format="json").status_code, 400,
        )
        self.assertEqual(ProductPrice.objects.filter(variant=variant).count(), 2)

    def test_price_access_and_validation(self):
        variant = ProductVariant.objects.create(
            organization=self.organization, product=self.create_product(self.organization),
            article="WATER", name="Вода",
        )
        price_type = PriceType.objects.create(organization=self.organization, name="Розничная")
        foreign_type = PriceType.objects.create(organization=self.foreign, name="Розничная")
        url = self.base + "product-prices/"
        data = {"variant": variant.pk, "price_type": price_type.pk, "amount": "0.0000"}
        for invalid in ({"price_type": foreign_type.pk}, {"amount": "-1"}, {"currency": "rub"}):
            self.assertEqual(self.client.post(url, {**data, **invalid}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, data, format="json").status_code, 201)
        position = self.organization.positions.create(name="Кладовщик", code="warehouse")
        self.organization.members.create(user=self.worker, position=position)
        position.permissions.create(info_part="catalog", can_view=True)
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(url).status_code, 404)
        position.permissions.create(info_part="prices", can_view=True)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, data, format="json").status_code, 403)
        self.client.force_authenticate(self.owner)
        price_type.is_active = False
        price_type.save(update_fields=["is_active"])
        self.assertEqual(self.client.post(url, data, format="json").status_code, 400)
