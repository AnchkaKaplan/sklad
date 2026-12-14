from django.db import models

from organizations.models import Organization


class ProductGroup(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="organization")
    parent = models.ForeignKey("self", null=True, related_name="parent_group", on_delete=models.PROTECT)
    name = models.CharField(max_length=150)
    description = models.TextField(null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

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
    group = models.ForeignKey(ProductGroup, on_delete=models.CASCADE)
    type= models.ForeignKey(ProductType, on_delete=models.CASCADE)

