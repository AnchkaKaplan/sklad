from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.functional import cached_property
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Details, OrganizationInfo, PositionPermission, TaxInfo
from .permissions import OrganizationSectionPermission, WRITE_ACTIONS
from .selectors import accessible_organizations
from .serializers import (
    BankAccountSerializer,
    DetailsSerializer,
    OrganizationInfoSerializer,
    OrganizationMemberSerializer,
    OrganizationSerializer,
    PermissionMatrixSerializer,
    PositionPermissionSerializer,
    PositionSerializer,
    TaxInfoSerializer,
)
from .services import OWNER_POSITION_CODE


def require_action(request, organization, permission):
    if not accessible_organizations(request.user, permission).filter(pk=organization.pk).exists():
        raise PermissionDenied()


class OrganizationViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    serializer_class = OrganizationSerializer
    http_method_names = ("get", "post", "patch", "head", "options")
    lookup_value_converter = "int"

    def get_queryset(self):
        queryset = accessible_organizations(self.request.user).order_by("pk")
        if self.request.method in WRITE_ACTIONS:
            queryset = queryset.select_for_update()
        return queryset

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    def perform_update(self, serializer):
        require_action(self.request, serializer.instance, "update")
        serializer.save()

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def deactivate(self, request, **kwargs):
        organization = self.get_object()
        if organization.owner_id != request.user.pk:
            raise PermissionDenied()
        organization.is_active = False
        organization.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class OrganizationResourceMixin:
    permission_classes = (IsAuthenticated, OrganizationSectionPermission)
    permission_section = PositionPermission.InfoPart.ORGANIZATION_INFO
    owner_only_writes = False

    @transaction.atomic
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    @cached_property
    def organization(self):
        queryset = accessible_organizations(self.request.user, section=self.permission_section)
        if self.request.method in WRITE_ACTIONS:
            queryset = queryset.select_for_update()
        return get_object_or_404(queryset, pk=self.kwargs["organization_id"])

    @cached_property
    def organization_info(self):
        return get_object_or_404(OrganizationInfo, organization=self.organization)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "organization": self.organization}


class SingletonResourceView(
    OrganizationResourceMixin, mixins.CreateModelMixin, generics.RetrieveUpdateAPIView,
):
    http_method_names = ("get", "post", "patch", "head", "options")
    parent_field = "organization"

    def post(self, request, *args, **kwargs):
        if self.get_queryset().exists():
            return Response({"detail": "Запись уже существует."}, status=status.HTTP_409_CONFLICT)
        return self.create(request, *args, **kwargs)

    def get_object(self):
        return get_object_or_404(self.get_queryset())

    def perform_create(self, serializer):
        serializer.save(**{self.parent_field: self.parent})

    def get_queryset(self):
        return self.serializer_class.Meta.model.objects.filter(**{self.parent_field: self.parent})


class OrganizationInfoView(SingletonResourceView):
    serializer_class = OrganizationInfoSerializer

    @property
    def parent(self):
        return self.organization


class DetailsView(SingletonResourceView):
    serializer_class = DetailsSerializer
    parent_field = "organization_info"

    @property
    def parent(self):
        return self.organization_info

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "organization_info": self.organization_info}


class TaxInfoViewSet(OrganizationResourceMixin, viewsets.ModelViewSet):
    serializer_class = TaxInfoSerializer
    http_method_names = ("get", "post", "patch", "delete", "head", "options")
    lookup_value_converter = "int"

    def get_queryset(self):
        return TaxInfo.objects.filter(organization_info=self.organization_info).order_by("pk")

    def perform_create(self, serializer):
        serializer.save(organization_info=self.organization_info)


class BankAccountViewSet(OrganizationResourceMixin, viewsets.ModelViewSet):
    serializer_class = BankAccountSerializer
    http_method_names = ("get", "post", "patch", "delete", "head", "options")
    lookup_value_converter = "int"

    def get_queryset(self):
        return self.organization.bank_accounts.order_by("pk")

    def save_account(self, serializer):
        if serializer.validated_data.get("is_default"):
            accounts = self.get_queryset().filter(is_default=True)
            if serializer.instance:
                accounts = accounts.exclude(pk=serializer.instance.pk)
            accounts.update(is_default=False)
        serializer.save(organization=self.organization)

    perform_create = save_account
    perform_update = save_account


class StaffingViewSet(
    OrganizationResourceMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    http_method_names = ("get", "post", "patch", "head", "options")
    lookup_value_converter = "int"
    owner_only_writes = True

    def perform_create(self, serializer):
        serializer.save(organization=self.organization)


class PositionViewSet(StaffingViewSet):
    serializer_class = PositionSerializer
    permission_section = PositionPermission.InfoPart.PERMISSIONS

    def get_queryset(self):
        return self.organization.positions.order_by("pk")

    def protect_owner_position(self, position):
        if position.code == OWNER_POSITION_CODE or position.members.filter(
            organization=self.organization, user_id=self.organization.owner_id
        ).exists():
            raise PermissionDenied("Должность владельца защищена от изменений.")

    def perform_update(self, serializer):
        self.protect_owner_position(serializer.instance)
        serializer.save()

    @action(detail=True, methods=["get", "patch"], url_path="permissions", serializer_class=PermissionMatrixSerializer)
    def permissions(self, request, **kwargs):
        position = self.get_object()
        if request.method == "PATCH":
            self.protect_owner_position(position)
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            for entry in serializer.validated_data["permissions"]:
                section = entry["info_part"]
                flags = {field: value for field, value in entry.items() if field != "info_part"}
                position.permissions.update_or_create(info_part=section, defaults=flags)

        saved = {entry.info_part: entry for entry in position.permissions.all()}
        matrix = [
            saved.get(section) or PositionPermission(info_part=section)
            for section in PositionPermission.InfoPart.values
        ]
        return Response({"permissions": PositionPermissionSerializer(matrix, many=True).data})


class OrganizationMemberViewSet(StaffingViewSet):
    serializer_class = OrganizationMemberSerializer
    permission_section = PositionPermission.InfoPart.EMPLOYEE_INFO

    def get_queryset(self):
        return self.organization.members.select_related("user").order_by("pk")

    def perform_update(self, serializer):
        if serializer.instance.user_id == self.organization.owner_id:
            raise PermissionDenied("Членство владельца защищено от изменений.")
        serializer.save()
