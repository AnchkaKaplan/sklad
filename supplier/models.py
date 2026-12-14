from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q


class Counterparty(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    name = models.CharField(max_length=150)
    legal_name = models.CharField(max_length=500, blank=True)
    tax_id = models.CharField(max_length=32, blank=True)
    registration_reason_code = models.CharField(max_length=32, blank=True)
    legal_address = models.CharField(max_length=500, blank=True)
    actual_address = models.CharField(max_length=500, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    comment = models.TextField(blank=True)
    is_supplier = models.BooleanField(default=False)
    is_customer = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(is_supplier=True) | Q(is_customer=True),
                name="counterparty_has_role",
            ),
        ]

    def __str__(self):
        return self.name


class SupplierProduct(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    supplier = models.ForeignKey(Counterparty, on_delete=models.PROTECT, related_name="supplied_products")
    variant = models.ForeignKey("product.ProductVariant", on_delete=models.PROTECT, related_name="supplier_products")
    supplier_article = models.CharField(max_length=100, blank=True)
    supplier_name = models.CharField(max_length=150, blank=True)
    purchase_price = models.DecimalField(
        max_digits=16, decimal_places=4, null=True, blank=True, validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="RUB", validators=[RegexValidator(r"\A[A-Z]{3}\Z")])
    delivery_days = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["supplier", "variant"], name="unique_variant_per_supplier"),
            models.CheckConstraint(condition=Q(purchase_price__gte=0), name="supplier_product_price_nonnegative"),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.supplier_id and (
            self.supplier.organization_id != self.organization_id or not self.supplier.is_supplier
        ):
            errors["supplier"] = "Выбери поставщика этой организации."
        if self.variant_id and self.variant.organization_id != self.organization_id:
            errors["variant"] = "Вариант должен принадлежать этой организации."
        if errors:
            raise ValidationError(errors)
