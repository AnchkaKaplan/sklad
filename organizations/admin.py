from django.contrib import admin

from .models import (
    Details,
    Organization,
    OrganizationBankAccount,
    OrganizationInfo,
    OrganizationMember,
    Position,
    PositionPermission,
    TaxInfo,
)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "owner", "is_active")
    list_filter = ("type", "is_active")
    search_fields = ("name", "owner__username")
    autocomplete_fields = ("owner",)


@admin.register(OrganizationInfo)
class OrganizationInfoAdmin(admin.ModelAdmin):
    list_display = ("full_name", "organization", "website")
    search_fields = ("full_name", "organization__name")
    autocomplete_fields = ("organization",)


@admin.register(OrganizationBankAccount)
class OrganizationBankAccountAdmin(admin.ModelAdmin):
    list_display = ("organization", "bank_name", "checking_account", "currency", "is_default", "is_active")
    list_filter = ("currency", "is_default", "is_active")
    search_fields = ("organization__name", "bank_name", "checking_account")
    autocomplete_fields = ("organization",)


@admin.register(TaxInfo)
class TaxInfoAdmin(admin.ModelAdmin):
    list_display = ("organization_info", "tax_office_code", "tax_office_name", "registration_date")
    search_fields = ("organization_info__full_name", "tax_office_code", "tax_office_name")
    autocomplete_fields = ("organization_info",)


@admin.register(Details)
class DetailsAdmin(admin.ModelAdmin):
    list_display = ("organization_info", "inn", "ogrn", "kpp")
    search_fields = ("organization_info__full_name", "inn", "ogrn", "kpp")
    autocomplete_fields = ("organization_info",)


@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "organization", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "code", "organization__name")
    autocomplete_fields = ("organization",)

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return ("organization",)
        return ()


@admin.register(PositionPermission)
class PositionPermissionAdmin(admin.ModelAdmin):
    list_display = ("position", "info_part", "can_view", "can_create", "can_update", "can_delete")
    list_filter = ("info_part",)
    search_fields = ("position__name", "position__organization__name")
    autocomplete_fields = ("position",)


@admin.register(OrganizationMember)
class OrganizationMemberAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "position", "is_active")
    list_filter = ("is_active",)
    search_fields = ("user__username", "organization__name", "position__name")
    autocomplete_fields = ("user", "organization", "position")
