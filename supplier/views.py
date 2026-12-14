from rest_framework import filters, mixins, viewsets

from organizations.models import PositionPermission
from organizations.views import OrganizationResourceMixin

from .models import Counterparty, SupplierProduct
from .serializers import CounterpartyFilters, CounterpartySerializer, SupplierProductFilters, SupplierProductSerializer


class CounterpartyResourceViewSet(
    OrganizationResourceMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    permission_section = PositionPermission.InfoPart.COUNTERPARTIES
    http_method_names = ("get", "post", "patch", "head", "options")
    lookup_value_converter = "int"

    def get_queryset(self):
        return self.model.objects.filter(organization=self.organization).order_by("pk")

    def perform_create(self, serializer):
        serializer.save(organization=self.organization)


class CounterpartyViewSet(CounterpartyResourceViewSet):
    model = Counterparty
    serializer_class = CounterpartySerializer
    filter_backends = (filters.SearchFilter,)
    search_fields = ("name", "legal_name", "tax_id", "email", "phone")

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != "list":
            return queryset
        params = CounterpartyFilters(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        role = params.validated_data.get("role")
        archived = params.validated_data["archived"]
        if role:
            queryset = queryset.filter(**{f"is_{role}": True})
        if archived != "all":
            queryset = queryset.filter(is_archived=archived == "true")
        return queryset


class SupplierProductViewSet(mixins.DestroyModelMixin, CounterpartyResourceViewSet):
    model = SupplierProduct
    serializer_class = SupplierProductSerializer
    http_method_names = (*CounterpartyResourceViewSet.http_method_names, "delete")

    def get_queryset(self):
        queryset = super().get_queryset().filter(
            supplier__organization=self.organization, variant__organization=self.organization,
        )
        if self.action != "list":
            return queryset
        params = SupplierProductFilters(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        return queryset.filter(**params.validated_data)
