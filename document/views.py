from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from organizations.models import PositionPermission
from organizations.views import OrganizationResourceMixin
from warehouse.selectors import accessible_warehouses

from .models import StockOperation
from .serializers import ReverseStockOperationSerializer, StockOperationSerializer
from .services import cancel_stock_draft, post_stock_operation, reverse_stock_operation


class OperationNotEditable(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Редактировать можно только черновик."


class StockOperationViewSet(
    OrganizationResourceMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    serializer_class = StockOperationSerializer
    permission_section = PositionPermission.InfoPart.OPERATIONS
    organization_write_actions = {"post_operation": "update", "cancel": "update", "reverse": "update"}
    lookup_value_converter = "int"
    http_method_names = ("get", "post", "patch", "head", "options")

    def get_queryset(self):
        warehouses = accessible_warehouses(self.request.user, self.organization)
        return StockOperation.objects.filter(organization=self.organization).filter(
            Q(source_warehouse__isnull=True) | Q(source_warehouse__in=warehouses),
            Q(destination_warehouse__isnull=True) | Q(destination_warehouse__in=warehouses),
        ).prefetch_related("lines").order_by("-pk")

    def perform_create(self, serializer):
        serializer.save(organization=self.organization, created_by=self.request.user)

    def get_object(self):
        operation = super().get_object()
        if self.action == "partial_update" and operation.status != StockOperation.Status.DRAFT:
            raise OperationNotEditable()
        return operation

    def change_status(self, service, *args):
        try:
            operation = service(self.get_object(), self.request.user, *args)
        except ValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, "error_dict") else exc.messages) from exc
        return Response(self.get_serializer(operation).data)

    @action(detail=True, methods=["post"], url_path="post")
    def post_operation(self, request, **kwargs):
        return self.change_status(post_stock_operation)

    @action(detail=True, methods=["post"])
    def cancel(self, request, **kwargs):
        return self.change_status(cancel_stock_draft)

    @action(detail=True, methods=["post"])
    def reverse(self, request, **kwargs):
        serializer = ReverseStockOperationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.change_status(reverse_stock_operation, serializer.validated_data["number"])
