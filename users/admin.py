from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import Notification, User, UserSettings


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "is_staff", "is_active")
    list_filter = (*DjangoUserAdmin.list_filter, "is_archived")
    readonly_fields = ("last_login", "date_joined", "date_join", "last_update")
    fieldsets = (
        *DjangoUserAdmin.fieldsets,
        ("Профиль WMS", {"fields": ("patronymic", "phone", "avatar", "is_admin", "is_archived")}),
        ("Даты профиля WMS", {"fields": ("date_join", "last_update")}),
    )


@admin.register(UserSettings)
class UserSettingsAdmin(admin.ModelAdmin):
    list_display = ("user_id", "email_notifications", "dark_theme")
    list_filter = ("email_notifications", "dark_theme")
    autocomplete_fields = ("user_id",)


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user_id", "kind", "created_at")
    list_filter = ("kind", "created_at")
    search_fields = ("title", "user_id__username")
    autocomplete_fields = ("user_id",)
