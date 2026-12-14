from django.core.exceptions import ValidationError
from django.db import transaction

from organizations.models import Organization

from .models import StockBalance, StockMovement


@transaction.atomic
def post_opening_balance(*, organization, reference, quantity, warehouse, variant, location=None, batch=None):
    """Record an opening movement and its balance in one transaction."""
    Organization.objects.select_for_update().get(pk=organization.pk)
    position = {
        "organization": organization, "warehouse": warehouse, "variant": variant,
        "location": location, "batch": batch,
    }
    movement = StockMovement(
        **position, kind=StockMovement.Kind.OPENING, reference=reference, quantity_delta=quantity,
    )
    movement.full_clean(validate_unique=False, validate_constraints=False)
    if movement.quantity_delta <= 0:
        raise ValidationError({"quantity": "Начальное количество должно быть положительным."})
    existing = StockMovement.objects.filter(
        organization=organization, kind=movement.kind, reference=reference,
    ).first()
    if existing is not None:
        if existing.quantity_delta != movement.quantity_delta or any(
            getattr(existing, f"{field}_id") != getattr(movement, f"{field}_id") for field in position
        ):
            raise ValidationError({"reference": "Этот номер уже использован для другого начального остатка."})
        return existing
    balance, created = StockBalance.objects.select_for_update().get_or_create(**position)
    if not created and (balance.quantity or balance.reserved_quantity):
        raise ValidationError({"quantity": "По этой позиции уже есть остаток."})
    balance.quantity = movement.quantity_delta
    balance.full_clean(validate_unique=False, validate_constraints=False)
    balance.save(update_fields=["quantity", "updated_at"])
    movement.save()
    return movement


def apply_operation_movement(movement):
    """Apply a movement inside the transaction that posts its document."""
    movement.full_clean(validate_unique=False, validate_constraints=False)
    position = {
        f"{field}_id": getattr(movement, f"{field}_id")
        for field in ("organization", "warehouse", "location", "variant", "batch")
    }
    balances = StockBalance.objects.select_for_update()
    if movement.quantity_delta > 0:
        balance, _ = balances.get_or_create(**position)
    else:
        balance = balances.filter(**position).first()
        if balance is None or balance.available_quantity < -movement.quantity_delta:
            raise ValidationError({"quantity": "Недостаточно доступного остатка для проведения операции."})
    balance.quantity += movement.quantity_delta
    balance.full_clean(validate_unique=False, validate_constraints=False)
    balance.save(update_fields=["quantity", "updated_at"])
    movement.save()
