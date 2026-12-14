from django.conf import settings
from django.db import models
from django.db.models import Q


class StockOperation(models.Model):
    class Kind(models.TextChoices):
        RECEIPT = "receipt", "Приёмка"
        SHIPMENT = "shipment", "Отгрузка"
        TRANSFER = "transfer", "Перемещение"
        WRITE_OFF = "write_off", "Списание"
        RETURN = "return", "Возврат от покупателя"
        ADJUSTMENT = "adjustment", "Корректировка"
        REVERSAL = "reversal", "Сторно"

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        POSTED = "posted", "Проведена"
        CANCELLED = "cancelled", "Отменена"
        REVERSED = "reversed", "Сторнирована"

    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    counterparty = models.ForeignKey("supplier.Counterparty", on_delete=models.PROTECT, null=True, blank=True)
    reversal_of = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversal",
    )
    source_warehouse = models.ForeignKey(
        "warehouse.Warehouse", on_delete=models.PROTECT, null=True, blank=True, related_name="outgoing_operations",
    )
    destination_warehouse = models.ForeignKey(
        "warehouse.Warehouse", on_delete=models.PROTECT, null=True, blank=True, related_name="incoming_operations",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    number = models.CharField(max_length=64)
    operation_date = models.DateField()
    comment = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    posted_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="unique_stock_operation_number_per_org"),
            models.CheckConstraint(
                condition=(
                    Q(kind__in=["receipt", "return"], source_warehouse__isnull=True, destination_warehouse__isnull=False)
                    | Q(kind__in=["shipment", "write_off"], source_warehouse__isnull=False, destination_warehouse__isnull=True)
                    | Q(kind="transfer", source_warehouse__isnull=False, destination_warehouse__isnull=False)
                    | (
                        Q(kind="adjustment") & (
                            Q(source_warehouse__isnull=True, destination_warehouse__isnull=False)
                            | Q(source_warehouse__isnull=False, destination_warehouse__isnull=True)
                        )
                    )
                    | (Q(kind="reversal") & (Q(source_warehouse__isnull=False) | Q(destination_warehouse__isnull=False)))
                ),
                name="stock_operation_warehouse_matches_kind",
            ),
            models.CheckConstraint(
                condition=Q(kind="reversal", reversal_of__isnull=False) | (~Q(kind="reversal") & Q(reversal_of__isnull=True)),
                name="stock_operation_reversal_matches_kind",
            ),
        ]

    @property
    def warehouses(self):
        return tuple(warehouse for warehouse in (self.source_warehouse, self.destination_warehouse) if warehouse is not None)


class StockOperationLine(models.Model):
    operation = models.ForeignKey(StockOperation, on_delete=models.PROTECT, related_name="lines")
    variant = models.ForeignKey("product.ProductVariant", on_delete=models.PROTECT)
    location = models.ForeignKey("warehouse.WarehouseLocation", on_delete=models.PROTECT, null=True, blank=True)
    destination_location = models.ForeignKey(
        "warehouse.WarehouseLocation", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    batch = models.ForeignKey("stock.StockBatch", on_delete=models.PROTECT, null=True, blank=True)
    quantity = models.DecimalField(max_digits=16, decimal_places=3)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="stock_operation_line_positive_quantity"),
        ]
