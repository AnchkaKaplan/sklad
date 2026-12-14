from rest_framework import serializers

from product.models import ProductVariant

from .models import Counterparty, SupplierProduct


class CounterpartySerializer(serializers.ModelSerializer):
    class Meta:
        model = Counterparty
        fields = (
            "id", "name", "legal_name", "tax_id", "registration_reason_code", "legal_address",
            "actual_address", "email", "phone", "contact_person", "comment", "is_supplier",
            "is_customer", "is_archived", "created_at", "updated_at",
        )

    def validate(self, attrs):
        is_supplier = attrs.get("is_supplier", getattr(self.instance, "is_supplier", False))
        is_customer = attrs.get("is_customer", getattr(self.instance, "is_customer", False))
        if not (is_supplier or is_customer):
            raise serializers.ValidationError("Укажи хотя бы одну роль контрагента.")
        return attrs


class SupplierProductSerializer(serializers.ModelSerializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Counterparty.objects.none())
    variant = serializers.PrimaryKeyRelatedField(queryset=ProductVariant.objects.none())

    class Meta:
        model = SupplierProduct
        fields = (
            "id", "supplier", "variant", "supplier_article", "supplier_name", "purchase_price",
            "currency", "delivery_days", "updated_at",
        )

    def get_fields(self):
        fields = super().get_fields()
        if organization := self.context.get("organization"):
            fields["supplier"].queryset = Counterparty.objects.filter(
                organization=organization, is_supplier=True, is_archived=False,
            )
            fields["variant"].queryset = ProductVariant.objects.filter(
                organization=organization, product__organization=organization,
                is_archived=False, product__is_archived=False,
            )
        return fields

    def validate(self, attrs):
        if self.instance:
            for field in ("supplier", "variant"):
                if field in attrs and attrs[field].pk != getattr(self.instance, f"{field}_id"):
                    raise serializers.ValidationError({field: "Связанную запись нельзя заменить."})
        elif SupplierProduct.objects.filter(supplier=attrs["supplier"], variant=attrs["variant"]).exists():
            raise serializers.ValidationError({"variant": "Этот вариант уже связан с поставщиком."})
        return attrs


class CounterpartyFilters(serializers.Serializer):
    role = serializers.ChoiceField(choices=("supplier", "customer"), required=False)
    archived = serializers.ChoiceField(choices=("true", "false", "all"), default="false")


class SupplierProductFilters(serializers.Serializer):
    supplier = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    variant = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
