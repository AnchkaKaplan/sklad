from rest_framework.routers import SimpleRouter

from .views import WarehouseAccessViewSet, WarehouseLocationViewSet, WarehouseViewSet, WarehouseZoneViewSet

router = SimpleRouter(use_regex_path=False)
router.register("organizations/<int:organization_id>/warehouses", WarehouseViewSet, basename="warehouse")
router.register("organizations/<int:organization_id>/warehouses/<int:warehouse_id>/zones", WarehouseZoneViewSet, basename="warehouse-zone")
router.register("organizations/<int:organization_id>/warehouses/<int:warehouse_id>/locations", WarehouseLocationViewSet, basename="warehouse-location")
router.register("organizations/<int:organization_id>/warehouses/<int:warehouse_id>/access", WarehouseAccessViewSet, basename="warehouse-access")

urlpatterns = router.urls
