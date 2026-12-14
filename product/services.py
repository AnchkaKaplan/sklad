from django.core.exceptions import ValidationError
from django.db import transaction

from organizations.models import Organization

from .models import ProductPrice


@transaction.atomic
def append_product_price(organization, **data):
    # Serialize price changes with catalog writes, including price type deactivation.
    Organization.objects.select_for_update().get(pk=organization.pk)
    price = ProductPrice(organization=organization, **data)
    price.clean()
    if not price.price_type.is_active:
        raise ValidationError({"price_type": "Этот тип цены деактивирован."})
    if price.variant.is_archived or price.variant.product.is_archived:
        raise ValidationError({"variant": "Для архивного товара нельзя добавить цену."})
    latest = ProductPrice.objects.filter(
        organization=organization, variant=price.variant, price_type=price.price_type,
    ).order_by("-effective_from").first()
    if latest:
        if price.effective_from <= latest.effective_from or (
            latest.effective_to and price.effective_from < latest.effective_to
        ):
            raise ValidationError({"effective_from": "Начало действия должно быть позже последней смены цены."})
        if latest.effective_to is None:
            latest.effective_to = price.effective_from
            latest.save(update_fields=["effective_to"])
    price.save()
    return price
