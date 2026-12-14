from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework import serializers

from product.models import ProductVariant
from stock.models import StockBatch
from supplier.models import Counterparty
from warehouse.models import Warehouse, WarehouseLocation
from warehouse.selectors import accessible_warehouses

from .models import StockOperation, StockOperationLine
from .services import validate_counterparty, validate_locations


class StockOperationLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockOperationLine
        fields = ("id", "variant", "location", "destination_location", "batch", "quantity")

    def get_fields(self):
        fields = super().get_fields()
        organization = self.context.get("organization")
        for field, queryset in (
            ("variant", ProductVariant.objects.filter(product__organization=organization)),
            ("location", WarehouseLocation.objects.all()),
            ("destination_location", WarehouseLocation.objects.all()),
            ("batch", StockBatch.objects.all()),
        ):
            fields[field].queryset = queryset.filter(organization=organization)
        return fields

    def validate(self, attrs):
        if "variant" not in attrs or "quantity" not in attrs:
            raise serializers.ValidationError("Для каждой строки укажи вариант и количество.")
        if attrs["quantity"] <= 0:
            raise serializers.ValidationError({"quantity": "Количество должно быть больше нуля."})
        batch = attrs.get("batch")
        if batch and batch.variant_id != attrs["variant"].pk:
            raise serializers.ValidationError({"batch": "Партия должна принадлежать выбранному варианту."})
        return attrs


class StockOperationSerializer(serializers.ModelSerializer):
    lines = StockOperationLineSerializer(many=True, required=False, max_length=250)
    operation_date = serializers.DateField(default=timezone.localdate)

    class Meta:
        model = StockOperation
        fields = (
            "id", "number", "kind", "status", "operation_date", "counterparty", "source_warehouse",
            "destination_warehouse", "comment", "created_by", "posted_by", "posted_at", "created_at",
            "updated_at", "reversal_of", "lines",
        )
        read_only_fields = ("status", "created_by", "posted_by", "posted_at", "created_at", "updated_at", "reversal_of")

    def get_fields(self):
        fields = super().get_fields()
        organization = self.context.get("organization")
        warehouses = Warehouse.objects.none()
        if organization is not None:
            warehouses = accessible_warehouses(self.context["request"].user, organization).filter(is_active=True)
        fields["source_warehouse"].queryset = warehouses
        fields["destination_warehouse"].queryset = warehouses
        fields["counterparty"].queryset = Counterparty.objects.filter(organization=organization)
        return fields

    def validate(self, attrs):
        organization = self.context["organization"]
        operation = self.instance
        kind = attrs.get("kind", getattr(operation, "kind", None))
        source = attrs.get("source_warehouse", getattr(operation, "source_warehouse", None))
        destination = attrs.get("destination_warehouse", getattr(operation, "destination_warehouse", None))
        expected = {
            StockOperation.Kind.RECEIPT: {(False, True)},
            StockOperation.Kind.RETURN: {(False, True)},
            StockOperation.Kind.SHIPMENT: {(True, False)},
            StockOperation.Kind.WRITE_OFF: {(True, False)},
            StockOperation.Kind.TRANSFER: {(True, True)},
            StockOperation.Kind.ADJUSTMENT: {(False, True), (True, False)},
        }
        if (bool(source), bool(destination)) not in expected.get(kind, set()):
            raise serializers.ValidationError(
                "Укажи склады, соответствующие направлению операции."
            )
        counterparty = attrs.get("counterparty", getattr(operation, "counterparty", None))
        try:
            validate_counterparty(counterparty, organization.pk, kind)
            source_id, destination_id = (source.pk if source else None), (destination.pk if destination else None)
            if "lines" in attrs:
                for line in attrs["lines"]:
                    validate_locations(kind, source_id, destination_id, line.get("location"), line.get("destination_location"))
            elif operation:
                for line in operation.lines.select_related("location__zone", "destination_location__zone"):
                    validate_locations(kind, source_id, destination_id, line.location, line.destination_location)
        except ValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        number = attrs.get("number")
        if number:
            duplicates = StockOperation.objects.filter(organization=organization, number=number)
            if operation:
                duplicates = duplicates.exclude(pk=operation.pk)
            if duplicates.exists():
                raise serializers.ValidationError({"number": "Операция с таким номером уже существует."})
        return attrs

    def create(self, validated_data):
        lines = validated_data.pop("lines", [])
        operation = super().create(validated_data)
        self.create_lines(operation, lines)
        return operation

    def update(self, instance, validated_data):
        lines = validated_data.pop("lines", None)
        operation = super().update(instance, validated_data)
        if lines is not None:
            operation.lines.all().delete()
            self.create_lines(operation, lines)
        return operation

    def create_lines(self, operation, lines):
        StockOperationLine.objects.bulk_create(StockOperationLine(operation=operation, **line) for line in lines)


class ReverseStockOperationSerializer(serializers.Serializer):
    number = serializers.CharField(max_length=64)
