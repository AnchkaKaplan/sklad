from django.db.models import ProtectedError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import filters, mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from organizations.models import PositionPermission
from organizations.views import OrganizationResourceMixin

from .models import (
    PriceType, Product, ProductBarcode, ProductGroup, ProductPackage, ProductPrice, ProductType,
    ProductVariant, UnitOfMeasure,
)
from .serializers import (
    PriceTypeSerializer, ProductBarcodeSerializer, ProductGroupSerializer, ProductPackageSerializer,
    ProductPriceFilters, ProductPriceSerializer, ProductSerializer, ProductTypeSerializer,
    ProductVariantSerializer, UnitOfMeasureSerializer,
)


class CatalogViewSet(
    OrganizationResourceMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    permission_section = PositionPermission.InfoPart.CATALOG
    http_method_names = ("get", "post", "patch", "head", "options")
    lookup_value_converter = "int"

    def get_queryset(self):
        return self.model.objects.filter(organization=self.organization).order_by("pk")

    def perform_create(self, serializer):
        serializer.save(organization=self.organization)


class ProductGroupViewSet(CatalogViewSet):
    model = ProductGroup
    serializer_class = ProductGroupSerializer


class ReferenceInUse(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Запись используется в карточках товаров."
    default_code = "in_use"


class ReferenceViewSet(mixins.DestroyModelMixin, CatalogViewSet):
    http_method_names = (*CatalogViewSet.http_method_names, "delete")

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as exc:
            raise ReferenceInUse() from exc


class ProductTypeViewSet(ReferenceViewSet):
    model = ProductType
    serializer_class = ProductTypeSerializer


class UnitOfMeasureViewSet(ReferenceViewSet):
    model = UnitOfMeasure
    serializer_class = UnitOfMeasureSerializer


class ProductViewSet(CatalogViewSet):
    model = Product
    serializer_class = ProductSerializer
    search_fields = ("short_name", "full_name", "brand")
    filter_backends = (filters.SearchFilter,)

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != "list":
            return queryset
        archived = self.request.query_params.get("archived", "false")
        if archived == "all":
            return queryset
        if archived not in ("true", "false"):
            raise serializers.ValidationError({"archived": "Допустимы значения true, false и all."})
        return queryset.filter(is_archived=archived == "true")

    def perform_create(self, serializer):
        serializer.save(organization=self.organization, created_by=self.request.user)


class ProductVariantViewSet(CatalogViewSet):
    model = ProductVariant
    serializer_class = ProductVariantSerializer
    search_fields = ("article", "name")
    filter_backends = (filters.SearchFilter,)


class ProductPackageViewSet(CatalogViewSet):
    model = ProductPackage
    serializer_class = ProductPackageSerializer


class ProductBarcodeViewSet(ReferenceViewSet):
    model = ProductBarcode
    serializer_class = ProductBarcodeSerializer

    @action(detail=False)
    def lookup(self, request, **kwargs):
        code = serializers.CharField(max_length=100).run_validation(request.query_params.get("code", ""))
        organization = self.organization
        queryset = self.get_queryset().filter(
            variant__organization=organization, variant__is_archived=False,
            variant__product__organization=organization, variant__product__is_archived=False,
        ).filter(
            Q(package__isnull=True) | Q(package__is_active=True, package__organization=organization)
        ).select_related("variant", "package")
        barcode = get_object_or_404(queryset, code=code)
        data = self.get_serializer(barcode).data
        data["product"] = barcode.variant.product_id
        data["units_per_package"] = format(barcode.package.units_per_package, "f") if barcode.package else "1.000"
        return Response(data)


class PriceTypeViewSet(CatalogViewSet):
    model = PriceType
    serializer_class = PriceTypeSerializer
    permission_section = PositionPermission.InfoPart.PRICES


class ProductPriceViewSet(
    OrganizationResourceMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, viewsets.GenericViewSet,
):
    serializer_class = ProductPriceSerializer
    permission_section = PositionPermission.InfoPart.PRICES
    http_method_names = ("get", "post", "head", "options")
    lookup_value_converter = "int"

    def get_queryset(self):
        queryset = ProductPrice.objects.filter(organization=self.organization).order_by("-effective_from", "-pk")
        if self.action != "list":
            return queryset
        serializer = ProductPriceFilters(data=self.request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = dict(serializer.validated_data)
        at = filters.pop("at", None)
        queryset = queryset.filter(**filters)
        if at is not None:
            queryset = queryset.filter(effective_from__lte=at).filter(
                Q(effective_to__isnull=True) | Q(effective_to__gt=at)
            )
        return queryset

    def perform_create(self, serializer):
        serializer.save(organization=self.organization, created_by=self.request.user)
