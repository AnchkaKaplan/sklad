from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError


class Organization(models.Model):
    class OrganizationType(models.TextChoices):
        LEGAL_PERSON = "legal_person", "Юридическое лицо"
        NATURAL_PERSON = "natural_person", "Физическое лицо"
        INDIVIDUAL_ENTREPRENEUR = "individual_entrepreneur", "ИП"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_organizations",
    )

    name = models.CharField(max_length=500)

    type = models.CharField(
        max_length=32,
        choices=OrganizationType.choices,
        default=OrganizationType.LEGAL_PERSON,
        verbose_name="Тип лица",
    )

    opf = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self): #валидация
        super().clean()

        if self.type in (
            self.OrganizationType.NATURAL_PERSON,
            self.OrganizationType.INDIVIDUAL_ENTREPRENEUR,
        ):
            if self.opf:
                raise ValidationError({
                    "opf": "Для физических лиц и ИП ОПФ должна быть пустой."
                })

    def __str__(self):
        return self.name


class Position(models.Model):
    organization = models.ForeignKey(
        Organization,
        related_name="positions",
        on_delete=models.CASCADE,
    )

    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=64)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"],
                name="unique_position_code_per_org",
            )
        ]

    def __str__(self):
        return self.name


class PositionPermission(models.Model):

    class InfoPart(models.TextChoices):
        CATALOG = "catalog", "Каталог"
        DOCUMENTS = "documents", "Документы"
        ORGANIZATION_INFO = "organization_info", "Организация"
        EMPLOYEE_INFO = "employee_info", "Сотрудники"
        WAREHOUSES = "warehouses", "Склады"
        STOCK = "stock", "Остатки"
        OPERATIONS = "operations", "Складские операции"
        COUNTERPARTIES = "counterparties", "Контрагенты"
        PRICES = "prices", "Цены"
        REPORTS = "reports", "Отчёты"
        INVENTORY = "inventory", "Инвентаризация"
        PERMISSIONS = "permissions", "Права доступа"

    position = models.ForeignKey(
        Position,
        related_name="permissions",
        on_delete=models.CASCADE,
    )

    info_part = models.CharField(
        max_length=32,
        choices=InfoPart.choices,
        verbose_name="Раздел приложения",
    )

    can_view = models.BooleanField(default=False)
    can_create = models.BooleanField(default=False)
    can_update = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)

    class Meta:
        db_table = "position_permission"

        constraints = [
            models.UniqueConstraint(
                fields=["position", "info_part"],
                name="unique_position_permission",
            ),
        ]


class OrganizationInfo(models.Model):

    organization = models.OneToOneField(
        Organization,
        related_name="info",
        on_delete=models.CASCADE,
    )

    full_name = models.CharField(max_length=500)
    website = models.URLField(blank=True)


class OrganizationBankAccount(models.Model):

    organization = models.ForeignKey(
        Organization,
        related_name="bank_accounts",
        on_delete=models.CASCADE,
    )

    bank_name = models.CharField(max_length=255)
    bik = models.CharField(max_length=9)
    checking_account = models.CharField(max_length=20)

    correspondent_account = models.CharField(
        max_length=20,
        blank=True,
    )

    currency = models.CharField(
        max_length=3,
        default="RUB",
    )

    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "checking_account"],
                name="unique_organization_bank_account",
            ),
            models.UniqueConstraint(
                fields=["organization"],
                condition=models.Q(is_default=True),
                name="unique_default_bank_account_per_org",
            ),
        ]


class TaxInfo(models.Model):

    organization_info = models.ForeignKey(
        OrganizationInfo,
        related_name="tax_records",
        on_delete=models.CASCADE,
    )

    tax_office_code = models.CharField(max_length=15)
    tax_office_name = models.CharField(max_length=255)
    registration_date = models.DateField(null=True, blank=True)
    series = models.CharField(max_length=15, blank=True)
    number = models.CharField(max_length=15, blank=True)


class Details(models.Model):

    organization_info = models.OneToOneField(
        OrganizationInfo,
        related_name="details",
        on_delete=models.CASCADE,
    )

    inn = models.CharField(max_length=12, blank=True)
    ogrn = models.CharField(max_length=15, blank=True)
    kpp = models.CharField(max_length=9, blank=True)
    okpo = models.CharField(max_length=10, blank=True)
    okved = models.CharField(max_length=16, blank=True)

    date_of_state_registration = models.DateField(
        null=True,
        blank=True,
    )

    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()

        if not self.organization_info_id:
            return

        organization_type = self.organization_info.organization.type
        types = Organization.OrganizationType
        errors = {}

        # Проверка ИНН
        if self.inn:
            expected_length = (
                10 if organization_type == types.LEGAL_PERSON else 12
            )

            if (
                not self.inn.isascii()
                or not self.inn.isdigit()
                or len(self.inn) != expected_length
            ):
                errors["inn"] = (
                    f"ИНН должен содержать {expected_length} цифр."
                )

        # Проверка ОГРН и ОГРНИП
        if self.ogrn:
            if organization_type == types.NATURAL_PERSON:
                errors["ogrn"] = (
                    "У физического лица без статуса ИП нет ОГРН."
                )
            else:
                expected_length = (
                    13 if organization_type == types.LEGAL_PERSON else 15
                )

                if (
                    not self.ogrn.isascii()
                    or not self.ogrn.isdigit()
                    or len(self.ogrn) != expected_length
                ):
                    errors["ogrn"] = (
                        f"ОГРН должен содержать {expected_length} цифр."
                    )

        # Проверка КПП
        if self.kpp:
            if organization_type != types.LEGAL_PERSON:
                errors["kpp"] = (
                    "КПП указывается только для юридических лиц."
                )
            elif (
                not self.kpp.isascii()
                or not self.kpp.isdigit()
                or len(self.kpp) != 9
            ):
                errors["kpp"] = "КПП должен содержать 9 цифр."

        if errors:
            raise ValidationError(errors)


class OrganizationMember(models.Model):
    organization = models.ForeignKey(
        Organization,
        related_name="members",
        on_delete=models.CASCADE,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="memberships",
        on_delete=models.PROTECT,
    )

    position = models.ForeignKey(
        Position,
        related_name="members",
        on_delete=models.PROTECT,
    )

    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"],
                name="unique_organization_member",
            ),
        ]

    def clean(self):
        super().clean()
        if self.position_id and self.organization_id:
            if self.position.organization_id != self.organization_id:
                raise ValidationError({
                    "position": (
                        "Должность должна принадлежать этой же организации."
                    )
                })

    def __str__(self):
        return f"{self.user} - {self.organization}"