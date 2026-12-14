from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from organizations.models import Organization
from organizations.services import create_organization
from product.models import PriceType, Product, ProductBarcode, ProductGroup, ProductPackage, ProductType, ProductVariant, UnitOfMeasure
from product.services import append_product_price
from stock.models import StockBalance, StockBatch, StockMinimum, StockMovement, StockSerialNumber
from stock.services import post_opening_balance
from supplier.models import Counterparty, SupplierProduct
from warehouse.models import Warehouse, WarehouseLocation, WarehouseZone


DEMO_MARKER = "Демоданные WMS · seed_demo_warehouse"


class Command(BaseCommand):
    help = "Создаёт отдельную демонстрационную организацию с каталогом и начальными остатками."

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True, help="Логин существующего владельца демоорганизации.")
        parser.add_argument("--products", type=int, default=360, help="Количество карточек товаров.")

    @transaction.atomic
    def handle(self, *args, **options):
        product_count = options["products"]
        if product_count < 1:
            raise CommandError("--products должен быть положительным числом.")
        user_model = get_user_model()
        try:
            owner = user_model.objects.select_for_update().get(username=options["owner"], is_active=True)
        except user_model.DoesNotExist as exc:
            raise CommandError("Активный владелец с таким логином не найден.") from exc

        organization = Organization.objects.filter(owner=owner, description=DEMO_MARKER).first()
        if organization is None:
            organization = create_organization(owner, name="Демо WMS", description=DEMO_MARKER)

        locations = self.create_warehouses(organization)
        suppliers = self.create_counterparties(organization)
        groups = [
            ProductGroup.objects.get_or_create(
                organization=organization, name=name,
            )[0]
            for name in ("Напитки", "Бакалея", "Хозтовары", "Расходники", "Инструменты", "Упаковка")
        ]
        product_type, _ = ProductType.objects.get_or_create(organization=organization, name="Товар")
        unit, _ = UnitOfMeasure.objects.get_or_create(organization=organization, symbol="шт.", defaults={"name": "Штука"})
        price_type, _ = PriceType.objects.get_or_create(organization=organization, name="Розничная")
        today = timezone.localdate()
        effective_from = timezone.now()
        for index in range(1, product_count + 1):
            product, _ = Product.objects.get_or_create(
                organization=organization, short_name=f"Демо-товар {index:04d}",
                defaults={
                    "group": groups[(index - 1) % len(groups)], "type": product_type,
                    "base_unit": unit, "created_by": owner,
                },
            )
            for version in (1, 2):
                variant, _ = ProductVariant.objects.get_or_create(
                    organization=organization, article=f"DEMO-{index:04d}-{version}",
                    defaults={"product": product, "name": f"Исполнение {version}", "attributes": {"version": version}},
                )
                self.populate_variant(
                    organization, owner, variant, locations, suppliers[index % len(suppliers)],
                    price_type, today, effective_from, index, version,
                )

        for name, model in (
            ("склады", Warehouse), ("ячейки", WarehouseLocation), ("контрагенты", Counterparty),
            ("товары", Product), ("варианты", ProductVariant), ("упаковки", ProductPackage),
            ("штрихкоды", ProductBarcode), ("партии", StockBatch), ("остатки", StockBalance),
            ("движения", StockMovement), ("серийные номера", StockSerialNumber), ("пороги", StockMinimum),
        ):
            self.stdout.write(f"{name}: {model.objects.filter(organization=organization).count()}")
        self.stdout.write(self.style.SUCCESS(f"Демоорганизация ID {organization.pk}, владелец {owner.username}"))

    def create_warehouses(self, organization):
        locations = []
        for index, name in enumerate(("Центральный", "Северный", "Южный", "Западный", "Восточный", "Резервный"), 1):
            warehouse, _ = Warehouse.objects.get_or_create(
                organization=organization, code=f"demo-{index}", defaults={"name": name},
            )
            for zone_code, zone_name, kind in (
                ("storage", "Хранение", WarehouseZone.Kind.STORAGE),
                ("receiving", "Приёмка", WarehouseZone.Kind.RECEIVING),
            ):
                zone, _ = WarehouseZone.objects.get_or_create(
                    warehouse=warehouse, code=zone_code,
                    defaults={"organization": organization, "name": zone_name, "kind": kind},
                )
                for cell in range(1, 9):
                    location, _ = WarehouseLocation.objects.get_or_create(
                        zone=zone, code=f"a-{cell:02d}", defaults={
                            "organization": organization, "aisle": "A", "rack": "1",
                            "shelf": "1", "cell": str(cell), "barcode": f"LOC-{index}-{zone_code}-{cell:02d}",
                        },
                    )
                    locations.append((warehouse, location))
        return locations

    def create_counterparties(self, organization):
        suppliers = []
        for index in range(1, 49):
            counterparty, _ = Counterparty.objects.get_or_create(
                organization=organization, name=f"Демо-контрагент {index:02d}",
                defaults={
                    "is_supplier": index <= 32, "is_customer": index >= 25,
                    "email": f"demo-{index}@example.com",
                },
            )
            if counterparty.is_supplier:
                suppliers.append(counterparty)
        return suppliers

    def populate_variant(self, organization, owner, variant, locations, supplier, price_type, today, effective_from, index, version):
        package, _ = ProductPackage.objects.get_or_create(
            variant=variant, name="Коробка",
            defaults={"organization": organization, "units_per_package": 12},
        )
        for suffix, barcode_package in (("UNIT", None), ("BOX", package)):
            ProductBarcode.objects.get_or_create(
                organization=organization, code=f"{variant.article}-{suffix}",
                defaults={"variant": variant, "package": barcode_package, "is_primary": barcode_package is None},
            )
        SupplierProduct.objects.get_or_create(
            supplier=supplier, variant=variant,
            defaults={"organization": organization, "supplier_article": variant.article, "purchase_price": 30 + index % 120, "delivery_days": 3},
        )
        if not variant.prices.filter(price_type=price_type).exists():
            append_product_price(
                organization, variant=variant, price_type=price_type, amount=Decimal(50 + index % 160),
                currency="RUB", effective_from=effective_from, created_by=owner,
            )
        batch, _ = StockBatch.objects.get_or_create(
            variant=variant, batch_number=f"B-{variant.article}",
            defaults={
                "organization": organization, "supplier": supplier, "production_date": today - timedelta(days=14),
                "expiration_date": today + timedelta(days=350),
            },
        )
        for slot in (0, 1):
            warehouse, location = locations[(index * 2 + version + 17 * slot) % len(locations)]
            post_opening_balance(
                organization=organization, reference=f"{variant.article}-{slot}", quantity=Decimal(24 + (index + slot) % 120),
                warehouse=warehouse, location=location, variant=variant, batch=batch,
            )
            StockMinimum.objects.get_or_create(
                warehouse=warehouse, variant=variant,
                defaults={"organization": organization, "min_quantity": 10, "max_quantity": 180, "reorder_quantity": 32},
            )
            if index % 12 == 0:
                StockSerialNumber.objects.get_or_create(
                    variant=variant, serial_number=f"SN-{variant.article}-{slot}",
                    defaults={"organization": organization, "batch": batch, "warehouse": warehouse, "location": location},
                )
