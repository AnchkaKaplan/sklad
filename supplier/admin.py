from django.contrib import admin

from .models import Counterparty, SupplierProduct


@admin.register(Counterparty)
class CounterpartyAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "tax_id", "is_supplier", "is_customer", "is_archived")
    list_filter = ("is_supplier", "is_customer", "is_archived")
    search_fields = ("name", "legal_name", "tax_id")
    autocomplete_fields = ("organization",)

    def get_readonly_fields(self, request, obj=None):
        return ("organization",) if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SupplierProduct)
class SupplierProductAdmin(admin.ModelAdmin):
    list_display = ("supplier", "variant", "supplier_article", "purchase_price", "currency", "delivery_days")
    search_fields = ("supplier__name", "variant__article", "supplier_article")
    autocomplete_fields = ("organization", "supplier")
    raw_id_fields = ("variant",)

    def get_readonly_fields(self, request, obj=None):
        return ("organization", "supplier", "variant") if obj else ()
