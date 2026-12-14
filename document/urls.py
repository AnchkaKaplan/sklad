from rest_framework.routers import SimpleRouter

from .views import StockOperationViewSet

router = SimpleRouter(use_regex_path=False)
router.register("organizations/<int:organization_id>/stock-operations", StockOperationViewSet, basename="stock-operation")

urlpatterns = router.urls
