from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    BankAccountViewSet, DetailsView, OrganizationInfoView, OrganizationMemberViewSet,
    OrganizationViewSet, PositionViewSet, TaxInfoViewSet,
)

router = SimpleRouter(use_regex_path=False)
router.register("organizations", OrganizationViewSet, basename="organization")
router.register("organizations/<int:organization_id>/tax-info", TaxInfoViewSet, basename="organization-tax-info")
router.register("organizations/<int:organization_id>/bank-accounts", BankAccountViewSet, basename="organization-bank-account")
router.register("organizations/<int:organization_id>/positions", PositionViewSet, basename="organization-position")
router.register("organizations/<int:organization_id>/members", OrganizationMemberViewSet, basename="organization-member")

urlpatterns = [
    path("organizations/<int:organization_id>/info/", OrganizationInfoView.as_view(), name="organization-info"),
    path("organizations/<int:organization_id>/details/", DetailsView.as_view(), name="organization-details"),
    *router.urls,
]
