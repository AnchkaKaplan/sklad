from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from organizations.models import Organization, PositionPermission
from organizations.selectors import has_organization_permission
from stock.models import StockMovement
from stock.services import apply_operation_movement
from warehouse.selectors import accessible_warehouses

from .models import StockOperation, StockOperationLine


def validate_counterparty(counterparty, organization_id, kind):
    if kind == StockOperation.Kind.RETURN and counterparty is None:
        raise ValidationError({"counterparty": "Для возврата укажи покупателя."})
    if counterparty is not None and (
        counterparty.organization_id != organization_id
        or counterparty.is_archived
        or (kind == StockOperation.Kind.RECEIPT and not counterparty.is_supplier)
        or (kind in (StockOperation.Kind.SHIPMENT, StockOperation.Kind.RETURN) and not counterparty.is_customer)
    ):
        raise ValidationError({"counterparty": "Выбери активного поставщика или покупателя для этого вида операции."})


def validate_locations(kind, source_id, destination_id, location, destination_location):
    if location and location.zone.warehouse_id != (source_id or destination_id):
        raise ValidationError({"lines": "Ячейка должна принадлежать складу операции или складу отправления."})
    if kind == StockOperation.Kind.TRANSFER:
        if destination_location and destination_location.zone.warehouse_id != destination_id:
            raise ValidationError({"lines": "Ячейка назначения должна принадлежать складу назначения."})
        if source_id == destination_id and location == destination_location:
            raise ValidationError({"lines": "При перемещении внутри склада ячейки должны различаться."})
    elif destination_location:
        raise ValidationError({"lines": "Отдельная ячейка назначения используется только в перемещении."})


def lock_operation(operation, user):
    organization = Organization.objects.select_for_update().get(pk=operation.organization_id)
    operation = StockOperation.objects.select_for_update().get(pk=operation.pk)
    warehouse_ids = {warehouse.pk for warehouse in operation.warehouses}
    if not has_organization_permission(user, organization, PositionPermission.InfoPart.OPERATIONS, "update") or not (
        accessible_warehouses(user, organization).filter(pk__in=warehouse_ids).count() == len(warehouse_ids)
    ):
        raise PermissionDenied()
    return operation


def apply_movements(movements):
    # Check every withdrawal against stock that existed before this operation.
    for movement in sorted(movements, key=lambda movement: movement.quantity_delta > 0):
        apply_operation_movement(movement)


def build_movement(line, warehouse_id, location, delta, direction):
    operation = line.operation
    return StockMovement(
        organization_id=operation.organization_id, warehouse_id=warehouse_id,
        operation_line=line, variant=line.variant, location=location, batch=line.batch,
        kind=operation.kind, reference=f"operation-line-{line.pk}-{direction}", quantity_delta=delta,
    )


@transaction.atomic
def post_stock_operation(operation, user):
    operation = lock_operation(operation, user)
    if operation.status == StockOperation.Status.POSTED:
        return operation
    if operation.status != StockOperation.Status.DRAFT:
        raise ValidationError({"status": "Провести можно только черновик."})
    if any(not warehouse.is_active for warehouse in operation.warehouses):
        raise ValidationError({"warehouse": "Для проведения нужны активные склады."})
    validate_counterparty(operation.counterparty, operation.organization_id, operation.kind)
    lines = operation.lines.select_related("variant__product", "location__zone", "destination_location__zone", "batch").order_by("pk")
    if not lines:
        raise ValidationError({"lines": "Добавь хотя бы одну строку перед проведением."})
    if operation.kind == StockOperation.Kind.ADJUSTMENT and not operation.comment.strip():
        raise ValidationError({"comment": "Укажи причину корректировки."})
    movements = []
    for line in lines:
        validate_locations(
            operation.kind, operation.source_warehouse_id, operation.destination_warehouse_id,
            line.location, line.destination_location,
        )
        if any(location and (not location.is_active or not location.zone.is_active) for location in (
            line.location, line.destination_location,
        )):
            raise ValidationError({"lines": f"Ячейка в строке {line.pk} недоступна."})
        if operation.kind == StockOperation.Kind.RECEIPT and (line.variant.is_archived or line.variant.product.is_archived):
            raise ValidationError({"lines": f"В строке {line.pk} указан архивный товар."})
        if operation.source_warehouse_id:
            movements.append(build_movement(line, operation.source_warehouse_id, line.location, -line.quantity, "out"))
        if operation.destination_warehouse_id:
            location = line.destination_location if operation.kind == StockOperation.Kind.TRANSFER else line.location
            movements.append(build_movement(line, operation.destination_warehouse_id, location, line.quantity, "in"))
    apply_movements(movements)
    operation.status = StockOperation.Status.POSTED
    operation.posted_at = timezone.now()
    operation.posted_by = user
    operation.save(update_fields=["status", "posted_at", "posted_by", "updated_at"])
    return operation


@transaction.atomic
def cancel_stock_draft(operation, user):
    operation = lock_operation(operation, user)
    if operation.status == StockOperation.Status.CANCELLED:
        return operation
    if operation.status != StockOperation.Status.DRAFT:
        raise ValidationError({"status": "Отменить без движений можно только черновик."})
    operation.status = StockOperation.Status.CANCELLED
    operation.save(update_fields=["status", "updated_at"])
    return operation


@transaction.atomic
def reverse_stock_operation(operation, user, number):
    operation = lock_operation(operation, user)
    if operation.status == StockOperation.Status.REVERSED:
        reversal = operation.reversal
        if reversal.number != number:
            raise ValidationError({"number": "Для этой операции уже есть сторно с другим номером."})
        return reversal
    if operation.status != StockOperation.Status.POSTED or operation.reversal_of_id:
        raise ValidationError({"status": "Сторнировать можно проведённую исходную операцию."})
    if StockOperation.objects.filter(organization_id=operation.organization_id, number=number).exists():
        raise ValidationError({"number": "Операция с таким номером уже существует."})
    reversal = StockOperation.objects.create(
        organization_id=operation.organization_id, reversal_of=operation,
        kind=StockOperation.Kind.REVERSAL, status=StockOperation.Status.POSTED, number=number,
        source_warehouse_id=operation.destination_warehouse_id, destination_warehouse_id=operation.source_warehouse_id,
        counterparty_id=operation.counterparty_id, operation_date=timezone.localdate(),
        created_by=user, posted_by=user, posted_at=timezone.now(),
    )
    movements = []
    for line in operation.lines.prefetch_related("movements"):
        transfer = operation.kind == StockOperation.Kind.TRANSFER
        reverse_line = StockOperationLine.objects.create(
            operation=reversal, variant_id=line.variant_id, batch_id=line.batch_id, quantity=line.quantity,
            location_id=line.destination_location_id if transfer else line.location_id,
            destination_location_id=line.location_id if transfer else None,
        )
        for original in line.movements.all():
            movements.append(StockMovement(
                organization_id=original.organization_id, warehouse_id=original.warehouse_id,
                variant_id=original.variant_id, location_id=original.location_id,
                batch_id=original.batch_id, operation_line=reverse_line, kind=StockMovement.Kind.REVERSAL,
                reference=f"reversal-of-movement-{original.pk}", quantity_delta=-original.quantity_delta,
            ))
    if not movements:
        raise ValidationError({"status": "У исходной операции нет движений для сторнирования."})
    apply_movements(movements)
    operation.status = StockOperation.Status.REVERSED
    operation.save(update_fields=["status", "updated_at"])
    return reversal
