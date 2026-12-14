from math import degrees

from django.db import models
from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    #id = models.BigIntegerField()
    username = models.CharField(max_length=50, unique=True)
    password = models.CharField(max_length=150) #хэширование - User.objects.create_user(password="")
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    patronymic = models.CharField(max_length=150, null=True)
    phone = models.CharField(max_length=11, null=True)
    email = models.CharField(max_length=100, null=True)
    is_active = models.BooleanField(default=True)
    is_admin = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    date_join = models.DateTimeField(auto_now_add=True)
    last_update = models.DateTimeField(auto_now_add=True)
    last_login = models.DateTimeField(null=True)
    avatar = models.CharField(max_length=255, null=True)

class UserSettings(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE, related_name='settings')
    email_notifications = models.BooleanField(default=False)
    dark_theme = models.BooleanField(default=False)



class Notification(models.Model):
    class NotificationKind(models.TextChoices):
        INFO = "info", "Информация"
        WARNING = "warning", "Предупреждение"
        ERROR = "error", "Ошибка"
        SUCCESS = "success", "Успешно"
        LOW_STOCK = "low_stock", "Низкий остаток"
        STOCK_RECEIPT = "stock_receipt", "Поступление"
        STOCK_SHIPMENT = "stock_shipment", "Отгрузка"
        INVITATION = "invitation", "Приглашение"
        TASK_ASSIGNED = "task_assigned", "Новое задание"
        DOCUMENT_READY = "document_ready", "Документ готов"
        BATCH_EXPIRING = "batch_expiring", "Истекает срок годности"

    user_id = models.ForeignKey(User, related_name='notifications', on_delete=models.CASCADE)
    #organization_id
    title = models.CharField(max_length=255)
    message = models.TextField()
    kind = models.CharField(
        max_length=32,
        choices=NotificationKind.choices,
        default=NotificationKind.INFO,
        verbose_name="Тип уведомления",
    )
    created_at = models.DateTimeField(auto_now_add=True)


