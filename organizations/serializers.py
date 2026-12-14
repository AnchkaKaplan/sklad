from copy import copy

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from rest_framework import serializers

from .models import (
    Details, Organization, OrganizationBankAccount, OrganizationInfo, OrganizationMember,
    Position, PositionPermission, TaxInfo,
)
from .services import OWNER_POSITION_CODE, create_organization


def validate_model(instance):
    try:
        instance.clean()
    except ValidationError as exc:
        raise serializers.ValidationError(exc.message_dict) from exc


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = (
            "id", "owner", "name", "type", "opf", "phone", "email", "address",
            "description", "is_active", "created_at", "updated_at",
        )
        read_only_fields = ("owner", "is_active")

    def validate(self, attrs):
        candidate = copy(self.instance) if self.instance else Organization()
        for name, value in attrs.items():
            setattr(candidate, name, value)
        validate_model(candidate)
        if self.instance and candidate.type != self.instance.type:
            details = Details.objects.filter(organization_info__organization=self.instance).first()
            if details is not None:
                details.organization_info.organization = candidate
                try:
                    details.clean()
                except ValidationError as exc:
                    raise serializers.ValidationError({"type": exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        try:
            return create_organization(**validated_data)
        except ValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc


class OrganizationInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationInfo
        fields = ("full_name", "website")


class DetailsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Details
        fields = ("inn", "ogrn", "kpp", "okpo", "okved", "date_of_state_registration", "updated_at")

    def validate(self, attrs):
        candidate = copy(self.instance) if self.instance else Details()
        candidate.organization_info = self.context["organization_info"]
        for name, value in attrs.items():
            setattr(candidate, name, value)
        validate_model(candidate)
        return attrs


class TaxInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxInfo
        fields = ("id", "tax_office_code", "tax_office_name", "registration_date", "series", "number")


class BankAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationBankAccount
        fields = (
            "id", "bank_name", "bik", "checking_account", "correspondent_account", "currency",
            "is_default", "is_active", "created_at", "updated_at",
        )

    def validate_checking_account(self, value):
        accounts = self.context["organization"].bank_accounts.filter(checking_account=value)
        if self.instance:
            accounts = accounts.exclude(pk=self.instance.pk)
        if accounts.exists():
            raise serializers.ValidationError("Такой счёт уже есть в организации.")
        return value


class PositionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Position
        fields = ("id", "name", "code", "description", "is_active", "created_at", "updated_at")

    def validate_code(self, value):
        organization = self.context["organization"]
        if value == OWNER_POSITION_CODE:
            raise serializers.ValidationError("Этот код зарезервирован для должности владельца.")
        positions = organization.positions.filter(code=value)
        if self.instance:
            positions = positions.exclude(pk=self.instance.pk)
        if positions.exists():
            raise serializers.ValidationError("Должность с таким кодом уже существует.")
        return value


class PositionPermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PositionPermission
        fields = ("info_part", "can_view", "can_create", "can_update", "can_delete")


class PermissionMatrixSerializer(serializers.Serializer):
    permissions = PositionPermissionSerializer(many=True, allow_empty=False)

    def validate_permissions(self, entries):
        sections = [entry["info_part"] for entry in entries]
        if len(sections) != len(set(sections)):
            raise serializers.ValidationError("Каждый раздел можно указать только один раз.")
        return entries


class OrganizationMemberSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    user = serializers.PrimaryKeyRelatedField(queryset=get_user_model().objects.filter(is_active=True))
    position = serializers.PrimaryKeyRelatedField(queryset=Position.objects.none())

    class Meta:
        model = OrganizationMember
        fields = ("id", "user", "username", "position", "is_active", "joined_at", "updated_at")

    def get_fields(self):
        fields = super().get_fields()
        organization = self.context.get("organization")
        if organization is not None:
            owner_positions = organization.members.filter(user_id=organization.owner_id).values("position_id")
            fields["position"].queryset = organization.positions.filter(is_active=True).exclude(
                pk__in=owner_positions
            ).exclude(code=OWNER_POSITION_CODE)
        return fields

    def validate(self, attrs):
        organization = self.context["organization"]
        if self.instance:
            if "user" in attrs and attrs["user"].pk != self.instance.user_id:
                raise serializers.ValidationError({"user": "Пользователя сотрудника нельзя заменить."})
        elif organization.members.filter(user=attrs["user"]).exists() or attrs["user"].pk == organization.owner_id:
            raise serializers.ValidationError({"user": "Пользователь уже состоит в организации."})
        return attrs
