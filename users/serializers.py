from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils.crypto import constant_time_compare
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.utils import get_md5_hash_password

from .models import UserSettings

User = get_user_model()


def validate_new_password(value, user, field):
    try:
        validate_password(value, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: exc.messages}) from exc


class RegisterSerializer(serializers.ModelSerializer):
    username = serializers.CharField(max_length=50, validators=[UnicodeUsernameValidator()])
    email = serializers.EmailField(max_length=100)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    class Meta:
        model = User
        fields = ("id", "username", "email", "password")

    def validate(self, attrs):
        attrs["username"] = User.normalize_username(attrs["username"])
        if len(attrs["username"]) > 50:
            raise serializers.ValidationError({"username": "Допустимо не более 50 символов."})
        if User.objects.filter(username=attrs["username"]).exists():
            raise serializers.ValidationError({"username": "Это имя пользователя уже занято."})
        validate_new_password(attrs["password"], User(**attrs), "password")
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                return User.objects.create_user(**validated_data)
        except IntegrityError:
            if User.objects.filter(username=validated_data["username"]).exists():
                raise serializers.ValidationError({"username": "Это имя пользователя уже занято."})
            raise


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "email", "first_name", "last_name", "patronymic", "phone", "avatar")
        read_only_fields = ("id", "username", "email")
        extra_kwargs = {"first_name": {"allow_blank": True}, "last_name": {"allow_blank": True}}

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if validated_data:
            instance.save(update_fields=[*validated_data, "last_update"])
        return instance


class UserSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSettings
        fields = ("email_notifications", "dark_theme")


class RefreshSerializer(TokenRefreshSerializer):
    @transaction.atomic
    def validate(self, attrs):
        refresh = self.token_class(attrs["refresh"])
        user = User.objects.select_for_update().filter(
            **{api_settings.USER_ID_FIELD: refresh.get(api_settings.USER_ID_CLAIM)}
        ).first()
        if user is None or not user.is_active or not constant_time_compare(
            refresh.get(api_settings.REVOKE_TOKEN_CLAIM, ""), get_md5_hash_password(user.password)
        ):
            raise AuthenticationFailed("Сеанс недействителен.")
        return super().validate(attrs)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    def update(self, instance, validated_data):
        if not instance.check_password(validated_data["current_password"]):
            raise serializers.ValidationError({"current_password": "Неверный текущий пароль."})
        password = validated_data["new_password"]
        if instance.check_password(password):
            raise serializers.ValidationError({"new_password": "Укажите новый пароль."})
        validate_new_password(password, instance, "new_password")
        instance.set_password(password)
        instance.save(update_fields=["password"])
        return instance


class PasswordResetRequestSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=50)
    email = serializers.EmailField(max_length=100)


class PasswordResetConfirmSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1)
    token = serializers.CharField(write_only=True, max_length=128)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    @transaction.atomic
    def create(self, validated_data):
        user = User.objects.select_for_update().filter(pk=validated_data["user_id"], is_active=True).first()
        if user is None or not user.has_usable_password() or not default_token_generator.check_token(
            user, validated_data["token"]
        ):
            raise serializers.ValidationError({"token": "Код восстановления недействителен или просрочен."})
        password = validated_data["new_password"]
        validate_new_password(password, user, "new_password")
        user.set_password(password)
        user.save(update_fields=["password"])
        return user
