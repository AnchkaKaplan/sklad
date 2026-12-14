from rest_framework.routers import SimpleRouter

from .views import CounterpartyViewSet, SupplierProductViewSet

router = SimpleRouter(use_regex_path=False)
router.register("organizations/<int:organization_id>/counterparties", CounterpartyViewSet, basename="counterparty")
router.register("organizations/<int:organization_id>/supplier-products", SupplierProductViewSet, basename="supplier-product")

urlpatterns = router.urls
