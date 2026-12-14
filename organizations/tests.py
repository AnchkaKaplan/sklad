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


class StaffingAPITests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner")
        self.worker = users.create_user(username="worker")
        self.organization = create_organization(self.owner, name="Склад")
        self.base = f"/api/organizations/{self.organization.pk}/"
        self.positions = self.base + "positions/"
        self.members = self.base + "members/"
        self.position = self.organization.positions.create(name="Кладовщик", code="worker")
        self.position_url = f"{self.positions}{self.position.pk}/"
        self.matrix = self.position_url + "permissions/"
        self.client.force_authenticate(self.owner)

    def test_positions_and_partial_permission_matrix(self):
        response = self.client.post(self.positions, {"name": "Кассир", "code": "cashier"})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post(self.positions, {"name": "Дубликат", "code": "cashier"}).status_code, 400)
        response = self.client.get(self.matrix)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["permissions"]), len(PositionPermission.InfoPart.values))
        self.assertTrue(all(not row["can_view"] for row in response.data["permissions"]))
        entry = {"info_part": "catalog", "can_view": True}
        self.assertEqual(self.client.patch(self.matrix, {"permissions": [entry, entry]}, format="json").status_code, 400)
        self.assertFalse(self.position.permissions.exists())
        response = self.client.patch(self.matrix, {"permissions": [entry]}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.patch(
            self.matrix, {"permissions": [{"info_part": "catalog", "can_create": True}]}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        grant = self.position.permissions.get(info_part="catalog")
        self.assertTrue(grant.can_view)
        self.assertTrue(grant.can_create)
        self.assertEqual(self.client.patch(self.position_url, {"is_active": False}).status_code, 200)

    def test_add_existing_employee_and_deactivate_membership(self):
        foreign = create_organization(self.worker, name="Чужой")
        payload = {"user": self.worker.pk, "position": foreign.positions.get().pk}
        self.assertEqual(self.client.post(self.members, payload).status_code, 400)
        payload["position"] = self.position.pk
        response = self.client.post(self.members, payload)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post(self.members, payload).status_code, 400)
        detail = f"{self.members}{response.data['id']}/"
        replacement = self.organization.positions.create(name="Менеджер", code="manager")
        self.assertEqual(self.client.patch(detail, {"position": replacement.pk}).status_code, 200)
        self.assertEqual(self.client.patch(detail, {"is_active": False}).status_code, 200)
        membership = self.organization.members.get(user=self.worker)
        self.assertFalse(membership.is_active)
        self.assertEqual(membership.position, replacement)
        self.worker.refresh_from_db()
        self.assertTrue(self.worker.is_active)

    def test_owner_is_protected_and_staff_cannot_escalate(self):
        owner_member = self.organization.members.get(user=self.owner)
        owner_position = f"{self.positions}{owner_member.position_id}/"
        owner_detail = f"{self.members}{owner_member.pk}/"
        self.assertEqual(self.client.patch(owner_detail, {"is_active": False}).status_code, 403)
        self.assertEqual(self.client.patch(owner_position, {"is_active": False}).status_code, 403)
        matrix_data = {"permissions": [{"info_part": "permissions", "can_update": True}]}
        self.assertEqual(self.client.patch(owner_position + "permissions/", matrix_data, format="json").status_code, 403)
        self.assertEqual(self.client.post(self.members, {"user": self.worker.pk, "position": owner_member.position_id}).status_code, 400)

        worker_member = self.organization.members.create(user=self.worker, position=self.position)
        for section in ("permissions", "employee_info"):
            self.position.permissions.create(
                info_part=section, can_view=True, can_create=True, can_update=True,
            )
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(self.matrix).status_code, 200)
        self.assertEqual(self.client.get(self.members).status_code, 200)
        self.assertEqual(self.client.patch(self.matrix, matrix_data, format="json").status_code, 403)
        self.assertEqual(self.client.patch(f"{self.members}{worker_member.pk}/", {"position": owner_member.position_id}).status_code, 403)
        worker_member.is_active = False
        worker_member.save()
        self.assertEqual(self.client.get(self.members).status_code, 404)

    def test_cross_organization_resource_ids_are_hidden(self):
        foreign = create_organization(self.worker, name="Чужой")
        foreign_member = foreign.members.get()
        for url in (
            f"/api/organizations/{foreign.pk}/positions/",
            f"{self.positions}{foreign_member.position_id}/permissions/",
            f"{self.members}{foreign_member.pk}/",
        ):
            self.assertEqual(self.client.get(url).status_code, 404, url)
