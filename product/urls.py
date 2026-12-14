from rest_framework.routers import SimpleRouter

from .views import (
    PriceTypeViewSet, ProductBarcodeViewSet, ProductGroupViewSet, ProductPackageViewSet,
    ProductPriceViewSet, ProductTypeViewSet, ProductVariantViewSet, ProductViewSet, UnitOfMeasureViewSet,
)

router = SimpleRouter(use_regex_path=False)
router.register("organizations/<int:organization_id>/product-groups", ProductGroupViewSet, basename="product-group")
router.register("organizations/<int:organization_id>/product-types", ProductTypeViewSet, basename="product-type")
router.register("organizations/<int:organization_id>/units", UnitOfMeasureViewSet, basename="product-unit")
router.register("organizations/<int:organization_id>/products", ProductViewSet, basename="product")
router.register("organizations/<int:organization_id>/product-variants", ProductVariantViewSet, basename="product-variant")
router.register("organizations/<int:organization_id>/product-packages", ProductPackageViewSet, basename="product-package")
router.register("organizations/<int:organization_id>/product-barcodes", ProductBarcodeViewSet, basename="product-barcode")
router.register("organizations/<int:organization_id>/price-types", PriceTypeViewSet, basename="price-type")
router.register("organizations/<int:organization_id>/product-prices", ProductPriceViewSet, basename="product-price")

urlpatterns = router.urls
