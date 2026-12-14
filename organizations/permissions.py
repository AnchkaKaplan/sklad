from rest_framework.permissions import BasePermission, SAFE_METHODS

from .selectors import has_organization_permission


WRITE_ACTIONS = {"POST": "create", "PATCH": "update", "DELETE": "delete"}


class OrganizationSectionPermission(BasePermission):
    def has_permission(self, request, view):
        organization = view.organization
        if request.method in SAFE_METHODS:
            return True
        if view.owner_only_writes:
            return organization.owner_id == request.user.pk
        action = getattr(view, "organization_write_actions", {}).get(getattr(view, "action", None))
        action = action or WRITE_ACTIONS.get(request.method)
        return action is None or has_organization_permission(
            request.user, organization, view.permission_section, action
        )
