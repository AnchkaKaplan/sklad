from django.db.models import Exists, OuterRef
from rest_framework import mixins, serializers, viewsets
from rest_framework.pagination import PageNumberPagination

from organizations.models import PositionPermission
from organizations.views import OrganizationResourceMixin
from warehouse.selectors import accessible_warehouses

from .models import StockBalance, StockBatch, StockMinimum, StockMovement, StockSerialNumber
from .serializers import (
    StockBalanceSerializer, StockBatchSerializer, StockMinimumSerializer, StockMovementSerializer,
    StockPositionFilters, StockSerialFilters, StockSerialNumberSerializer, WarehouseVariantFilters,
)


class StockPagination(PageNumberPagination):
    page_size = 100
    page_size_query_param = "page_size"
    max_page_size = 250


class StockViewSet(OrganizationResourceMixin, viewsets.ReadOnlyModelViewSet):
    permission_section = PositionPermission.InfoPart.STOCK
    pagination_class = StockPagination
    lookup_value_converter = "int"
    filter_serializer = StockPositionFilters

    def get_queryset(self):
        queryset = self.model.objects.filter(
            organization=self.organization,
            warehouse__in=accessible_warehouses(self.request.user, self.organization),
        ).order_by("pk")
        if self.action == "list":
            params = self.filter_serializer(data=self.request.query_params)
            params.is_valid(raise_exception=True)
            queryset = queryset.filter(**params.validated_data)
        return queryset


class StockBalanceViewSet(StockViewSet):
    model = StockBalance
    serializer_class = StockBalanceSerializer


class StockMovementViewSet(StockViewSet):
    model = StockMovement
    serializer_class = StockMovementSerializer


class StockSerialNumberViewSet(StockViewSet):
    model = StockSerialNumber
    serializer_class = StockSerialNumberSerializer
    filter_serializer = StockSerialFilters


class StockMinimumViewSet(mixins.CreateModelMixin, mixins.UpdateModelMixin, StockViewSet):
    model = StockMinimum
    serializer_class = StockMinimumSerializer
    filter_serializer = WarehouseVariantFilters
    http_method_names = ("get", "post", "patch", "head", "options")

    def perform_create(self, serializer):
        serializer.save(organization=self.organization)


class StockBatchViewSet(StockViewSet):
    serializer_class = StockBatchSerializer

    def get_queryset(self):
        organization = self.organization
        queryset = StockBatch.objects.filter(organization=organization).order_by("pk")
        if organization.owner_id != self.request.user.pk:
            positions = StockBalance.objects.filter(
                organization=organization, batch_id=OuterRef("pk"),
                warehouse__in=accessible_warehouses(self.request.user, organization),
            )
            queryset = queryset.filter(Exists(positions))
        if self.action == "list" and "variant" in self.request.query_params:
            variant = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
                self.request.query_params["variant"]
            )
            queryset = queryset.filter(variant_id=variant)
        return queryset
