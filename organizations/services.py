from django.db import transaction

from .models import Organization, OrganizationMember, Position, PositionPermission

OWNER_POSITION_CODE = "owner"


@transaction.atomic
def create_organization(owner, **data):
    organization = Organization(owner=owner, **data)
    organization.full_clean()
    organization.save()
    position = Position.objects.create(organization=organization, code=OWNER_POSITION_CODE, name="Владелец")
    PositionPermission.objects.bulk_create(
        PositionPermission(
            position=position, info_part=section,
            can_view=True, can_create=True, can_update=True, can_delete=True,
        )
        for section in PositionPermission.InfoPart.values
    )
    OrganizationMember.objects.create(organization=organization, user=owner, position=position)
    return organization
