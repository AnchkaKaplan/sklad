from rest_framework import serializers

from organizations.models import OrganizationMember

from .models import Warehouse, WarehouseAccess, WarehouseLocation, WarehouseZone


class WarehouseResourceSerializer(serializers.ModelSerializer):
    def check_unique(self, queryset, field, message):
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError({field: message})


class WarehouseSerializer(WarehouseResourceSerializer):
    manager = serializers.PrimaryKeyRelatedField(
        queryset=OrganizationMember.objects.none(), allow_null=True, required=False,
    )
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = Warehouse
        fields = ("id", "manager", "name", "code", "address", "description", "is_active", "created_at", "updated_at")

    def get_fields(self):
        fields = super().get_fields()
        if organization := self.context.get("organization"):
            fields["manager"].queryset = organization.members.filter(
                is_active=True, user__is_active=True, position__is_active=True, position__organization=organization,
            )
        return fields

    def validate(self, attrs):
        if "code" in attrs:
            queryset = Warehouse.objects.filter(organization=self.context["organization"], code=attrs["code"])
            self.check_unique(queryset, "code", "Склад с таким кодом уже существует.")
        return attrs


class WarehouseZoneSerializer(WarehouseResourceSerializer):
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = WarehouseZone
        fields = ("id", "name", "code", "kind", "description", "is_active")

    def validate(self, attrs):
        if "code" in attrs:
            queryset = self.context["warehouse"].zones.filter(code=attrs["code"])
            self.check_unique(queryset, "code", "Зона с таким кодом уже существует на складе.")
        return attrs


class WarehouseLocationSerializer(WarehouseResourceSerializer):
    zone = serializers.PrimaryKeyRelatedField(queryset=WarehouseZone.objects.none())
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = WarehouseLocation
        fields = (
            "id", "zone", "code", "name", "aisle", "rack", "shelf", "cell", "barcode",
            "max_weight", "max_volume", "is_active",
        )

    def get_fields(self):
        fields = super().get_fields()
        if warehouse := self.context.get("warehouse"):
            fields["zone"].queryset = warehouse.zones.filter(organization=warehouse.organization_id)
        return fields

    def validate(self, attrs):
        zone = attrs.get("zone") or self.instance.zone
        code = attrs.get("code") or self.instance.code
        self.check_unique(zone.locations.filter(code=code), "code", "Ячейка с таким кодом уже есть в зоне.")
        barcode = attrs.get("barcode")
        if barcode:
            queryset = WarehouseLocation.objects.filter(organization=self.context["organization"], barcode=barcode)
            self.check_unique(queryset, "barcode", "Этот штрихкод ячейки уже используется.")
        return attrs


class WarehouseAccessSerializer(WarehouseResourceSerializer):
    member = serializers.PrimaryKeyRelatedField(queryset=OrganizationMember.objects.none())

    class Meta:
        model = WarehouseAccess
        fields = ("id", "member", "granted_by", "granted_at")
        read_only_fields = ("granted_by", "granted_at")

    def get_fields(self):
        fields = super().get_fields()
        if organization := self.context.get("organization"):
            fields["member"].queryset = organization.members.filter(
                is_active=True, user__is_active=True, position__is_active=True, position__organization=organization,
            ).exclude(user_id=organization.owner_id)
        return fields

    def validate(self, attrs):
        queryset = self.context["warehouse"].access_grants.filter(member=attrs["member"])
        self.check_unique(queryset, "member", "У сотрудника уже есть доступ к этому складу.")
        return attrs
