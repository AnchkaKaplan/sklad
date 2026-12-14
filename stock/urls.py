from rest_framework.routers import SimpleRouter

from .views import StockBalanceViewSet, StockBatchViewSet, StockMinimumViewSet, StockMovementViewSet, StockSerialNumberViewSet

router = SimpleRouter(use_regex_path=False)
router.register("organizations/<int:organization_id>/stock/balances", StockBalanceViewSet, basename="stock-balance")
router.register("organizations/<int:organization_id>/stock/batches", StockBatchViewSet, basename="stock-batch")
router.register("organizations/<int:organization_id>/stock/movements", StockMovementViewSet, basename="stock-movement")
router.register("organizations/<int:organization_id>/stock/serial-numbers", StockSerialNumberViewSet, basename="stock-serial-number")
router.register("organizations/<int:organization_id>/stock/minimums", StockMinimumViewSet, basename="stock-minimum")

urlpatterns = router.urls
