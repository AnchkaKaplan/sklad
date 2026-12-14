from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from .models import Organization, OrganizationMember, Position, PositionPermission
from .services import create_organization


class OrganizationAPITests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner")
        self.other = users.create_user(username="other", is_staff=True, is_superuser=True)
        self.organization = create_organization(self.owner, name="Склад")
        self.url = f"/api/organizations/{self.organization.pk}/"
        self.client.force_authenticate(self.owner)

    def test_create_provisions_owner_and_permissions(self):
        response = self.client.post("/api/organizations/", {"name": "Новая", "owner": self.other.pk})
        self.assertEqual(response.status_code, 201, response.data)
        organization = Organization.objects.get(pk=response.data["id"])
        self.assertEqual(organization.owner, self.owner)
        member = organization.members.get(user=self.owner)
        self.assertEqual(member.position.code, "owner")
        self.assertEqual(member.position.permissions.count(), len(PositionPermission.InfoPart.values))

    def test_isolation_and_inactive_organization(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/organizations/").status_code, 401)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get("/api/organizations/").data, [])
        for suffix in ("", "info/", "details/", "tax-info/", "bank-accounts/"):
            self.assertEqual(self.client.get(self.url + suffix).status_code, 404, suffix)
        self.assertEqual(self.client.patch(self.url, {"name": "Чужая"}).status_code, 404)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(self.url + "deactivate/").status_code, 204)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertTrue(Organization.objects.filter(pk=self.organization.pk, is_active=False).exists())

    def test_member_requires_active_same_org_position_and_permissions(self):
        foreign = create_organization(self.other, name="Чужой")
        position = foreign.positions.get(code="owner")
        member = OrganizationMember.objects.create(organization=self.organization, user=self.other, position=position)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        member.position = Position.objects.create(organization=self.organization, name="Кладовщик", code="worker")
        member.save()
        grant = member.position.permissions.create(info_part="organization_info", can_view=True)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.patch(self.url, {"name": "Новое"}).status_code, 403)
        grant.can_update = True
        grant.save()
        self.assertEqual(self.client.patch(self.url, {"name": "Новое"}).status_code, 200)
        self.assertEqual(self.client.post(self.url + "deactivate/").status_code, 403)
        member.position.is_active = False
        member.position.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_info_registration_details_and_tax_crud(self):
        info_url = self.url + "info/"
        details_url = self.url + "details/"
        tax_url = self.url + "tax-info/"
        self.assertEqual(self.client.get(info_url).status_code, 404)
        self.assertEqual(self.client.post(info_url, {"full_name": "ООО Склад"}).status_code, 201)
        self.assertEqual(self.client.post(info_url, {"full_name": "Дубликат"}).status_code, 409)
        self.assertEqual(self.client.patch(info_url, {"website": "https://example.com"}).status_code, 200)
        self.assertEqual(self.client.post(details_url, {"inn": "123"}).status_code, 400)
        self.assertEqual(self.client.post(details_url, {"inn": "1234567890"}).status_code, 201)
        self.assertEqual(self.client.patch(self.url, {"type": "natural_person"}).status_code, 400)
        response = self.client.post(tax_url, {"tax_office_code": "01", "tax_office_name": "Инспекция"})
        self.assertEqual(response.status_code, 201, response.data)
        record_url = f"{tax_url}{response.data['id']}/"
        self.assertEqual(self.client.get(record_url).status_code, 200)
        self.assertEqual(self.client.patch(record_url, {"number": "10"}).status_code, 200)
        self.assertEqual(self.client.delete(record_url).status_code, 204)

    def test_bank_account_switch_is_scoped_to_organization(self):
        url = self.url + "bank-accounts/"
        data = {"bank_name": "Банк", "bik": "123456789", "checking_account": "100", "is_default": True}
        first = self.client.post(url, data)
        self.assertEqual(first.status_code, 201, first.data)
        duplicate = self.client.post(url, data)
        self.assertEqual(duplicate.status_code, 400)
        second = self.client.post(url, {**data, "checking_account": "200"})
        self.assertEqual(second.status_code, 201, second.data)
        self.assertFalse(self.organization.bank_accounts.get(pk=first.data["id"]).is_default)
        first_url = f"{url}{first.data['id']}/"
        self.assertEqual(self.client.patch(first_url, {"is_default": True}).status_code, 200)
        self.assertFalse(self.organization.bank_accounts.get(pk=second.data["id"]).is_default)
        foreign = create_organization(self.owner, name="Другой склад")
        foreign_url = f"/api/organizations/{foreign.pk}/bank-accounts/{first.data['id']}/"
        self.assertEqual(self.client.get(foreign_url).status_code, 404)
        self.assertEqual(self.client.delete(first_url).status_code, 204)
