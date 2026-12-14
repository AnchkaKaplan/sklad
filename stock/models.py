from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


class StockBatch(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    variant = models.ForeignKey("product.ProductVariant", on_delete=models.PROTECT)
    supplier = models.ForeignKey("supplier.Counterparty", on_delete=models.PROTECT, null=True, blank=True)
    batch_number = models.CharField(max_length=100)
    production_date = models.DateField(null=True, blank=True)
    expiration_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["variant", "batch_number"], name="unique_stock_batch_per_variant"),
            models.CheckConstraint(
                condition=Q(expiration_date__gte=F("production_date")), name="stock_batch_dates_in_order",
            ),
        ]


class StockPosition(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    warehouse = models.ForeignKey("warehouse.Warehouse", on_delete=models.PROTECT)
    location = models.ForeignKey("warehouse.WarehouseLocation", on_delete=models.PROTECT, null=True, blank=True)
    variant = models.ForeignKey("product.ProductVariant", on_delete=models.PROTECT)
    batch = models.ForeignKey(StockBatch, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        errors = {}
        for field in ("warehouse", "location", "variant", "batch"):
            if getattr(self, f"{field}_id") and getattr(self, field).organization_id != self.organization_id:
                errors[field] = "Запись должна принадлежать этой организации."
        if self.location_id and self.location.zone.warehouse_id != self.warehouse_id:
            errors["location"] = "Ячейка должна принадлежать выбранному складу."
        if self.batch_id and self.batch.variant_id != self.variant_id:
            errors["batch"] = "Партия должна принадлежать выбранному варианту."
        if errors:
            raise ValidationError(errors)


class StockBalance(StockPosition):
    quantity = models.DecimalField(max_digits=16, decimal_places=3, default=0)
    reserved_quantity = models.DecimalField(max_digits=16, decimal_places=3, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def available_quantity(self):
        return self.quantity - self.reserved_quantity

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "location", "variant", "batch"], nulls_distinct=False,
                name="unique_stock_balance_position",
            ),
            models.CheckConstraint(
                condition=Q(reserved_quantity__gte=0, quantity__gte=F("reserved_quantity")),
                name="stock_balance_valid_quantities",
            ),
        ]


class StockMovement(StockPosition):
    class Kind(models.TextChoices):
        OPENING = "opening", "Начальный остаток"
        RECEIPT = "receipt", "Приёмка"
        SHIPMENT = "shipment", "Отгрузка"
        TRANSFER = "transfer", "Перемещение"
        WRITE_OFF = "write_off", "Списание"
        RETURN = "return", "Возврат от покупателя"
        ADJUSTMENT = "adjustment", "Корректировка"
        REVERSAL = "reversal", "Сторно"

    kind = models.CharField(max_length=32, choices=Kind.choices)
    operation_line = models.ForeignKey(
        "document.StockOperationLine", null=True, blank=True, on_delete=models.PROTECT, related_name="movements",
    )
    reference = models.CharField(max_length=100)
    quantity_delta = models.DecimalField(max_digits=16, decimal_places=3)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "kind", "reference"], name="unique_stock_movement_reference"),
            models.CheckConstraint(condition=~Q(quantity_delta=0), name="stock_movement_nonzero_delta"),
        ]


class StockSerialNumber(StockPosition):
    class Status(models.TextChoices):
        AVAILABLE = "available", "В наличии"
        RESERVED = "reserved", "Зарезервирован"
        SHIPPED = "shipped", "Отгружен"
        WRITTEN_OFF = "written_off", "Списан"

    serial_number = models.CharField(max_length=100)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["variant", "serial_number"], name="unique_serial_number_per_variant"),
        ]


class StockMinimum(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    warehouse = models.ForeignKey("warehouse.Warehouse", on_delete=models.PROTECT)
    variant = models.ForeignKey("product.ProductVariant", on_delete=models.PROTECT)
    min_quantity = models.DecimalField(max_digits=16, decimal_places=3, validators=[MinValueValidator(0)])
    max_quantity = models.DecimalField(
        max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)],
    )
    reorder_quantity = models.DecimalField(max_digits=16, decimal_places=3, validators=[MinValueValidator(0)])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["warehouse", "variant"], name="unique_stock_minimum_per_warehouse"),
            models.CheckConstraint(
                condition=Q(min_quantity__gte=0, reorder_quantity__gte=0, max_quantity__gte=F("min_quantity")),
                name="stock_minimum_valid_thresholds",
            ),
        ]
