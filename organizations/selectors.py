from django.db.models import Exists, F, OuterRef, Q

from .models import Organization, OrganizationMember, PositionPermission


def accessible_organizations(user, action="view", section=PositionPermission.InfoPart.ORGANIZATION_INFO):
    if not user.is_authenticated or not user.is_active:
        return Organization.objects.none()
    memberships = OrganizationMember.objects.filter(
        organization_id=OuterRef("pk"),
        user=user,
        is_active=True,
        position__is_active=True,
        position__organization_id=F("organization_id"),
        position__permissions__info_part=section,
        **{f"position__permissions__can_{action}": True},
    )
    return Organization.objects.filter(is_active=True).filter(Q(owner=user) | Q(Exists(memberships)))


def has_organization_permission(user, organization, section, action):
    return accessible_organizations(user, action, section).filter(pk=organization.pk).exists()
