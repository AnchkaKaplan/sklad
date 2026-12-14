from copy import copy

from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework import serializers

from organizations.serializers import validate_model

from .models import (
    PriceType, Product, ProductBarcode, ProductGroup, ProductPackage, ProductPrice, ProductType,
    ProductVariant, UnitOfMeasure,
)
from .services import append_product_price


class CatalogSerializer(serializers.ModelSerializer):
    organization_relations = ()

    def get_fields(self):
        fields = super().get_fields()
        organization = self.context.get("organization")
        for name in self.organization_relations:
            queryset = fields[name].queryset
            fields[name].queryset = queryset.filter(organization=organization) if organization else queryset.none()
        return fields

    def validate(self, attrs):
        candidate = copy(self.instance) if self.instance else self.Meta.model()
        candidate.organization = self.context["organization"]
        for name, value in attrs.items():
            setattr(candidate, name, value)
        validate_model(candidate)
        return attrs


class ProductGroupSerializer(CatalogSerializer):
    organization_relations = ("parent",)

    class Meta:
        model = ProductGroup
        fields = ("id", "parent", "name", "description", "is_active", "created_at", "updated_at")


class ProductTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductType
        fields = ("id", "name", "description")


class UnitOfMeasureSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitOfMeasure
        fields = ("id", "symbol", "name", "code")


class ProductSerializer(CatalogSerializer):
    organization_relations = ("group", "type", "base_unit")

    class Meta:
        model = Product
        fields = (
            "id", "group", "type", "base_unit", "created_by", "short_name", "full_name",
            "brand", "description", "is_archived", "created_at", "updated_at",
        )
        read_only_fields = ("created_by",)
        extra_kwargs = {"base_unit": {"required": True, "allow_null": False}}


class ProductVariantSerializer(CatalogSerializer):
    organization_relations = ("product",)

    class Meta:
        model = ProductVariant
        fields = (
            "id", "product", "article", "name", "attributes", "weight", "length",
            "width", "height", "is_archived", "created_at", "updated_at",
        )

    def validate(self, attrs):
        if self.instance and "product" in attrs and attrs["product"].pk != self.instance.product_id:
            raise serializers.ValidationError({"product": "Товар варианта нельзя заменить."})
        return super().validate(attrs)

    def validate_article(self, value):
        variants = ProductVariant.objects.filter(organization=self.context["organization"], article=value)
        if self.instance:
            variants = variants.exclude(pk=self.instance.pk)
        if variants.exists():
            raise serializers.ValidationError("Вариант с таким артикулом уже существует.")
        return value


class ProductPackageSerializer(CatalogSerializer):
    organization_relations = ("variant",)
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = ProductPackage
        fields = ("id", "variant", "name", "units_per_package", "is_active")

    def validate(self, attrs):
        if self.instance and "variant" in attrs and attrs["variant"].pk != self.instance.variant_id:
            raise serializers.ValidationError({"variant": "Вариант упаковки нельзя заменить."})
        return super().validate(attrs)


class ProductBarcodeSerializer(CatalogSerializer):
    organization_relations = ("variant", "package")

    class Meta:
        model = ProductBarcode
        fields = ("id", "variant", "package", "code", "is_primary")

    def validate(self, attrs):
        if self.instance and "variant" in attrs and attrs["variant"].pk != self.instance.variant_id:
            raise serializers.ValidationError({"variant": "Вариант штрихкода нельзя заменить."})
        super().validate(attrs)
        variant = attrs.get("variant") or self.instance.variant
        code = attrs.get("code") or self.instance.code
        primary = attrs.get("is_primary", self.instance.is_primary if self.instance else False)
        barcodes = ProductBarcode.objects.filter(organization=self.context["organization"])
        if self.instance:
            barcodes = barcodes.exclude(pk=self.instance.pk)
        if barcodes.filter(code=code).exists():
            raise serializers.ValidationError({"code": "Этот штрихкод уже используется."})
        if primary and barcodes.filter(variant=variant, is_primary=True).exists():
            raise serializers.ValidationError({"is_primary": "У варианта уже есть основной штрихкод."})
        return attrs


class PriceTypeSerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = PriceType
        fields = ("id", "name", "is_active")

    def validate_name(self, value):
        types = PriceType.objects.filter(organization=self.context["organization"], name=value)
        if self.instance:
            types = types.exclude(pk=self.instance.pk)
        if types.exists():
            raise serializers.ValidationError("Тип цены с таким названием уже существует.")
        return value


class ProductPriceSerializer(CatalogSerializer):
    organization_relations = ("variant", "price_type")
    currency = serializers.RegexField(r"\A[A-Z]{3}\Z", default="RUB")
    effective_from = serializers.DateTimeField(default=timezone.now)

    class Meta:
        model = ProductPrice
        fields = (
            "id", "variant", "price_type", "amount", "currency", "effective_from",
            "effective_to", "created_by", "created_at",
        )
        read_only_fields = ("effective_to", "created_by", "created_at")

    def create(self, validated_data):
        try:
            return append_product_price(**validated_data)
        except ValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc


class ProductPriceFilters(serializers.Serializer):
    variant = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    price_type = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    at = serializers.DateTimeField(required=False)
