from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class Warehouse(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    manager = models.ForeignKey("organizations.OrganizationMember", null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=150)
    code = models.SlugField(max_length=64)
    address = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="unique_warehouse_code_per_org"),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.manager_id and self.manager.organization_id != self.organization_id:
            raise ValidationError({"manager": "Ответственный должен быть сотрудником этой организации."})


class WarehouseZone(models.Model):
    class Kind(models.TextChoices):
        STORAGE = "storage", "Хранение"
        RECEIVING = "receiving", "Приёмка"
        SHIPPING = "shipping", "Отгрузка"
        DEFECTIVE = "defective", "Брак"
        QUARANTINE = "quarantine", "Карантин"

    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="zones")
    name = models.CharField(max_length=150)
    code = models.SlugField(max_length=64)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.STORAGE)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["warehouse", "code"], name="unique_zone_code_per_warehouse"),
        ]

    def __str__(self):
        return f"{self.warehouse} / {self.name}"

    def clean(self):
        super().clean()
        if self.warehouse_id and self.warehouse.organization_id != self.organization_id:
            raise ValidationError({"warehouse": "Склад должен принадлежать этой организации."})


class WarehouseLocation(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    zone = models.ForeignKey(WarehouseZone, on_delete=models.PROTECT, related_name="locations")
    code = models.SlugField(max_length=64)
    name = models.CharField(max_length=150, blank=True)
    aisle = models.CharField(max_length=32, blank=True)
    rack = models.CharField(max_length=32, blank=True)
    shelf = models.CharField(max_length=32, blank=True)
    cell = models.CharField(max_length=32, blank=True)
    barcode = models.CharField(max_length=100, blank=True)
    max_weight = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    max_volume = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["zone", "code"], name="unique_location_code_per_zone"),
            models.UniqueConstraint(
                fields=["organization", "barcode"], condition=~models.Q(barcode=""),
                name="unique_location_barcode_per_org",
            ),
            models.CheckConstraint(
                condition=models.Q(max_weight__gte=0) & models.Q(max_volume__gte=0),
                name="warehouse_location_nonnegative_limits",
            ),
        ]

    def __str__(self):
        return self.code

    def clean(self):
        super().clean()
        if self.zone_id and (
            self.zone.organization_id != self.organization_id or self.zone.warehouse.organization_id != self.organization_id
        ):
            raise ValidationError({"zone": "Зона должна принадлежать этой организации."})


class WarehouseAccess(models.Model):
    member = models.ForeignKey("organizations.OrganizationMember", on_delete=models.CASCADE, related_name="warehouse_access")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name="access_grants")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    granted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["member", "warehouse"], name="unique_warehouse_access_per_member"),
        ]

    def clean(self):
        super().clean()
        if self.member_id and self.warehouse_id and self.member.organization_id != self.warehouse.organization_id:
            raise ValidationError({"member": "Сотрудник и склад должны принадлежать одной организации."})
