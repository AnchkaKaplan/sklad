from django.shortcuts import get_object_or_404
from django.utils.functional import cached_property
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from organizations.models import PositionPermission
from organizations.views import OrganizationResourceMixin

from .models import WarehouseAccess, WarehouseLocation
from .selectors import accessible_warehouses
from .serializers import WarehouseAccessSerializer, WarehouseLocationSerializer, WarehouseSerializer, WarehouseZoneSerializer


class WarehouseResourceViewSet(
    OrganizationResourceMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    permission_section = PositionPermission.InfoPart.WAREHOUSES
    http_method_names = ("get", "post", "patch", "head", "options")
    lookup_value_converter = "int"


class WarehouseViewSet(WarehouseResourceViewSet):
    serializer_class = WarehouseSerializer

    def get_queryset(self):
        return accessible_warehouses(self.request.user, self.organization).order_by("pk")

    def perform_create(self, serializer):
        warehouse = serializer.save(organization=self.organization)
        if self.organization.owner_id != self.request.user.pk:
            member = self.organization.members.get(user=self.request.user, is_active=True)
            WarehouseAccess.objects.create(member=member, warehouse=warehouse)


class NestedWarehouseViewSet(WarehouseResourceViewSet):
    @cached_property
    def warehouse(self):
        queryset = accessible_warehouses(self.request.user, self.organization)
        return get_object_or_404(queryset, pk=self.kwargs["warehouse_id"])

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "warehouse": self.warehouse}


class WarehouseZoneViewSet(NestedWarehouseViewSet):
    serializer_class = WarehouseZoneSerializer

    def get_queryset(self):
        return self.warehouse.zones.filter(organization=self.organization).order_by("pk")

    def perform_create(self, serializer):
        serializer.save(organization=self.organization, warehouse=self.warehouse)


class WarehouseLocationViewSet(NestedWarehouseViewSet):
    serializer_class = WarehouseLocationSerializer

    def get_queryset(self):
        return WarehouseLocation.objects.filter(
            organization=self.organization, zone__organization=self.organization, zone__warehouse=self.warehouse,
        ).order_by("pk")

    def perform_create(self, serializer):
        serializer.save(organization=self.organization)

    @action(detail=False)
    def lookup(self, request, **kwargs):
        query = serializers.Serializer(data=request.query_params)
        query.fields["barcode"] = serializers.CharField(max_length=100)
        query.is_valid(raise_exception=True)
        location = get_object_or_404(
            self.get_queryset(), barcode=query.validated_data["barcode"], is_active=True,
            zone__is_active=True, zone__warehouse__is_active=True,
        )
        return Response(self.get_serializer(location).data)


class WarehouseAccessViewSet(
    OrganizationResourceMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    permission_section = PositionPermission.InfoPart.WAREHOUSES
    owner_only_writes = True
    serializer_class = WarehouseAccessSerializer
    lookup_value_converter = "int"
    http_method_names = ("get", "post", "delete", "head", "options")

    @cached_property
    def warehouse(self):
        if self.organization.owner_id != self.request.user.pk:
            raise PermissionDenied()
        return get_object_or_404(
            accessible_warehouses(self.request.user, self.organization), pk=self.kwargs["warehouse_id"],
        )

    def get_queryset(self):
        return self.warehouse.access_grants.filter(member__organization=self.organization).order_by("pk")

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "warehouse": self.warehouse}

    def perform_create(self, serializer):
        serializer.save(warehouse=self.warehouse, granted_by=self.request.user)
