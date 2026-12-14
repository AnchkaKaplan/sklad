from django.contrib import admin

from .models import Warehouse, WarehouseAccess, WarehouseLocation, WarehouseZone


class PhysicalResourceAdmin(admin.ModelAdmin):
    fixed_fields = ("organization",)

    def get_readonly_fields(self, request, obj=None):
        return self.fixed_fields if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Warehouse)
class WarehouseAdmin(PhysicalResourceAdmin):
    list_display = ("name", "code", "organization", "manager", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "code", "organization__name")
    autocomplete_fields = ("organization", "manager")


@admin.register(WarehouseZone)
class WarehouseZoneAdmin(PhysicalResourceAdmin):
    fixed_fields = ("organization", "warehouse")
    list_display = ("name", "code", "warehouse", "kind", "is_active")
    list_filter = ("kind", "is_active")
    search_fields = ("name", "code", "warehouse__name")
    autocomplete_fields = ("organization", "warehouse")


@admin.register(WarehouseLocation)
class WarehouseLocationAdmin(PhysicalResourceAdmin):
    fixed_fields = ("organization", "zone")
    list_display = ("code", "zone", "barcode", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "barcode", "zone__name")
    autocomplete_fields = ("organization", "zone")


@admin.register(WarehouseAccess)
class WarehouseAccessAdmin(admin.ModelAdmin):
    list_display = ("warehouse", "member", "granted_by", "granted_at")
    readonly_fields = ("granted_by", "granted_at")
    autocomplete_fields = ("warehouse", "member")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.granted_by = request.user
        super().save_model(request, obj, form, change)
