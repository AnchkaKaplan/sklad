from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from organizations.models import Organization


class ProductGroup(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="organization")
    parent = models.ForeignKey("self", null=True, blank=True, related_name="parent_group", on_delete=models.PROTECT)
    name = models.CharField(max_length=150)
    description = models.TextField(null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        visited = {self.pk}
        ancestor = self.parent if self.parent_id else None
        while ancestor:
            if ancestor.organization_id != self.organization_id:
                raise ValidationError({"parent": "Родительская категория должна быть из этой организации."})
            if ancestor.pk in visited:
                raise ValidationError({"parent": "Категории не могут образовывать цикл."})
            visited.add(ancestor.pk)
            ancestor = ancestor.parent


class ProductType(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="product_types")
    name = models.CharField(max_length=150)
    description = models.TextField(null=True)


class UnitOfMeasure(models.Model):
    organization = models.ForeignKey(Organization, related_name="units_of_measure", on_delete=models.CASCADE)
    symbol = models.CharField(max_length=16)
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=16, null=True)


class Product(models.Model):
    organization = models.ForeignKey(Organization, related_name="products", on_delete=models.CASCADE)
    group = models.ForeignKey(ProductGroup, on_delete=models.PROTECT)
    type = models.ForeignKey(ProductType, on_delete=models.PROTECT)
    base_unit = models.ForeignKey(UnitOfMeasure, null=True, on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    short_name = models.CharField(max_length=150)
    full_name = models.CharField(max_length=500, blank=True)
    brand = models.CharField(max_length=150, blank=True)
    description = models.TextField(blank=True)
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        errors = {}
        for field in ("group", "type", "base_unit"):
            if getattr(self, f"{field}_id") and getattr(self, field).organization_id != self.organization_id:
                errors[field] = "Связанная запись должна быть из этой организации."
        if errors:
            raise ValidationError(errors)


class ProductVariant(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="variants")
    article = models.CharField(max_length=100)
    name = models.CharField(max_length=150)
    attributes = models.JSONField(default=dict, blank=True)
    weight = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    length = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    width = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    height = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "article"], name="unique_variant_article_per_org"),
        ]

    def clean(self):
        super().clean()
        if self.product_id and self.product.organization_id != self.organization_id:
            raise ValidationError({"product": "Товар должен быть из этой организации."})
        if not isinstance(self.attributes, dict):
            raise ValidationError({"attributes": "Характеристики должны быть JSON-объектом."})


class ProductPackage(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="packages")
    name = models.CharField(max_length=150)
    units_per_package = models.DecimalField(max_digits=16, decimal_places=3)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(units_per_package__gt=0), name="product_package_positive_units"),
        ]

    def clean(self):
        super().clean()
        if self.variant_id and self.variant.organization_id != self.organization_id:
            raise ValidationError({"variant": "Вариант должен быть из этой организации."})
        if self.units_per_package is not None and self.units_per_package <= 0:
            raise ValidationError({"units_per_package": "Количество в упаковке должно быть больше нуля."})


class ProductBarcode(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="barcodes")
    package = models.ForeignKey(ProductPackage, null=True, blank=True, on_delete=models.PROTECT, related_name="barcodes")
    code = models.CharField(max_length=100)
    is_primary = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="unique_barcode_per_org"),
            models.UniqueConstraint(fields=["variant"], condition=Q(is_primary=True), name="unique_primary_barcode_per_variant"),
        ]

    def clean(self):
        super().clean()
        if self.variant_id and self.variant.organization_id != self.organization_id:
            raise ValidationError({"variant": "Вариант должен быть из этой организации."})
        if self.package_id and (
            self.package.organization_id != self.organization_id or self.package.variant_id != self.variant_id
        ):
            raise ValidationError({"package": "Упаковка должна принадлежать выбранному варианту."})


class PriceType(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="unique_price_type_name_per_org"),
        ]


class ProductPrice(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="prices")
    price_type = models.ForeignKey(PriceType, on_delete=models.PROTECT, related_name="prices")
    amount = models.DecimalField(max_digits=16, decimal_places=4, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, default="RUB")
    effective_from = models.DateTimeField()
    effective_to = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gte=0), name="product_price_nonnegative"),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gt=F("effective_from")),
                name="product_price_valid_period",
            ),
            models.UniqueConstraint(
                fields=["variant", "price_type", "effective_from"], name="unique_product_price_start",
            ),
            models.UniqueConstraint(
                fields=["variant", "price_type"], condition=Q(effective_to__isnull=True),
                name="unique_open_product_price",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        for field in ("variant", "price_type"):
            if getattr(self, f"{field}_id") and getattr(self, field).organization_id != self.organization_id:
                errors[field] = "Связанная запись должна быть из этой организации."
        if errors:
            raise ValidationError(errors)

