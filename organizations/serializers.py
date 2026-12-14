from copy import copy

from django.core.exceptions import ValidationError
from rest_framework import serializers

from .models import Details, Organization, OrganizationBankAccount, OrganizationInfo, TaxInfo
from .services import create_organization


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
