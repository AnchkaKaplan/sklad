from rest_framework import serializers

from product.models import ProductVariant
from warehouse.models import Warehouse
from warehouse.selectors import accessible_warehouses

from .models import StockBalance, StockBatch, StockMinimum, StockMovement, StockSerialNumber


class StockBalanceSerializer(serializers.ModelSerializer):
    available_quantity = serializers.DecimalField(max_digits=16, decimal_places=3, read_only=True)

    class Meta:
        model = StockBalance
        fields = (
            "id", "warehouse", "location", "variant", "batch", "quantity",
            "reserved_quantity", "available_quantity", "updated_at",
        )


class StockMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockMovement
        fields = (
            "id", "warehouse", "location", "variant", "batch", "kind", "reference",
            "quantity_delta", "operation_line", "created_at",
        )


class StockBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockBatch
        fields = ("id", "variant", "supplier", "batch_number", "production_date", "expiration_date", "created_at")


class StockSerialNumberSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockSerialNumber
        fields = ("id", "warehouse", "location", "variant", "batch", "serial_number", "status", "created_at", "updated_at")


class StockMinimumSerializer(serializers.ModelSerializer):
    warehouse = serializers.PrimaryKeyRelatedField(queryset=Warehouse.objects.none())
    variant = serializers.PrimaryKeyRelatedField(queryset=ProductVariant.objects.none())

    class Meta:
        model = StockMinimum
        fields = ("id", "warehouse", "variant", "min_quantity", "max_quantity", "reorder_quantity", "updated_at")

    def get_fields(self):
        fields = super().get_fields()
        if organization := self.context.get("organization"):
            fields["warehouse"].queryset = accessible_warehouses(self.context["request"].user, organization)
            fields["variant"].queryset = ProductVariant.objects.filter(organization=organization)
        return fields

    def validate(self, attrs):
        current = self.instance
        warehouse = attrs.get("warehouse") or current.warehouse
        variant = attrs.get("variant") or current.variant
        minimum = attrs.get("min_quantity", getattr(current, "min_quantity", None))
        maximum = attrs.get("max_quantity", getattr(current, "max_quantity", None))
        if maximum is not None and maximum < minimum:
            raise serializers.ValidationError({"max_quantity": "Максимум должен быть не меньше минимума."})
        thresholds = StockMinimum.objects.filter(warehouse=warehouse, variant=variant)
        if current:
            thresholds = thresholds.exclude(pk=current.pk)
        if thresholds.exists():
            raise serializers.ValidationError({"variant": "Для варианта на этом складе пороги уже заданы."})
        return attrs


class WarehouseVariantFilters(serializers.Serializer):
    warehouse = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    variant = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


class StockPositionFilters(WarehouseVariantFilters):
    location = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    batch = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


class StockSerialFilters(StockPositionFilters):
    serial_number = serializers.CharField(max_length=100, required=False)
