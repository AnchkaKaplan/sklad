from django.db.models import Exists, OuterRef

from .models import Warehouse, WarehouseAccess


def accessible_warehouses(user, organization):
    warehouses = Warehouse.objects.filter(organization=organization)
    if not user.is_authenticated or not user.is_active or not organization.is_active:
        return warehouses.none()
    if organization.owner_id == user.pk:
        return warehouses
    grants = WarehouseAccess.objects.filter(
        warehouse_id=OuterRef("pk"), member__user=user, member__organization=organization,
        member__is_active=True, member__position__is_active=True,
        member__position__organization=organization,
    )
    return warehouses.filter(is_active=True).filter(Exists(grants))
