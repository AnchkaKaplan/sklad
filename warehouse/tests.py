from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from organizations.services import create_organization

from .models import Warehouse, WarehouseZone


class WarehouseAPITests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner")
        self.worker = users.create_user(username="worker")
        self.organization = create_organization(self.owner, name="Организация")
        self.foreign = create_organization(self.worker, name="Другая организация")
        self.base = f"/api/organizations/{self.organization.pk}/warehouses/"
        self.warehouse = Warehouse.objects.create(organization=self.organization, name="Первый", code="first")
        self.detail = f"{self.base}{self.warehouse.pk}/"
        self.client.force_authenticate(self.owner)

    def test_create_addresses_and_find_active_location(self):
        warehouse = self.client.post(self.base, {"name": "Второй", "code": "second"})
        self.assertEqual(warehouse.status_code, 201, warehouse.data)
        self.assertEqual(self.client.post(self.base, {"name": "Дубликат", "code": "second"}).status_code, 400)
        zones = self.detail + "zones/"
        zone = self.client.post(zones, {"name": "Приёмка", "code": "receiving", "kind": "receiving"})
        self.assertEqual(zone.status_code, 201, zone.data)
        self.assertEqual(self.client.post(zones, {"name": "Дубликат", "code": "receiving"}).status_code, 400)
        locations = self.detail + "locations/"
        data = {"zone": zone.data["id"], "code": "a-01", "barcode": "00001"}
        location = self.client.post(locations, data)
        self.assertEqual(location.status_code, 201, location.data)
        self.assertEqual(self.client.post(locations, {**data, "code": "a-02"}).status_code, 400)
        self.assertEqual(
            self.client.post(locations, {**data, "code": "a-02", "barcode": "", "max_weight": "-1"}).status_code, 400,
        )
        lookup = locations + "lookup/"
        self.assertEqual(self.client.get(lookup, {"barcode": "00001"}).data["id"], location.data["id"])
        self.assertEqual(self.client.get(lookup, {"barcode": "1"}).status_code, 404)
        self.assertEqual(
            self.client.patch(f"{zones}{zone.data['id']}/", {"is_active": False}, format="json").status_code, 200,
        )
        self.assertEqual(self.client.get(lookup, {"barcode": "00001"}).status_code, 404)

    def test_foreign_resources_cannot_be_linked(self):
        foreign_member = self.foreign.members.get(user=self.worker)
        other = Warehouse.objects.create(organization=self.organization, name="Второй", code="second")
        other_zone = WarehouseZone.objects.create(organization=self.organization, warehouse=other, name="Зона", code="zone")
        self.assertEqual(self.client.patch(self.detail, {"manager": foreign_member.pk}).status_code, 400)
        self.assertEqual(self.client.post(self.detail + "access/", {"member": foreign_member.pk}).status_code, 400)
        self.assertEqual(
            self.client.post(self.detail + "locations/", {"zone": other_zone.pk, "code": "a-01"}).status_code, 400,
        )
        self.assertEqual(self.client.get(f"{self.detail}zones/{other_zone.pk}/").status_code, 404)

    def test_permissions_are_required_in_addition_to_a_warehouse_grant(self):
        position = self.organization.positions.create(name="Кладовщик", code="worker")
        member = self.organization.members.create(user=self.worker, position=position)
        permission = position.permissions.create(info_part="warehouses", can_view=True)
        grants = self.detail + "access/"
        payload = {"member": member.pk}
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(self.base).data, [])
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.client.force_authenticate(self.owner)
        grant = self.client.post(grants, payload)
        self.assertEqual(grant.status_code, 201, grant.data)
        self.assertEqual(grant.data["granted_by"], self.owner.pk)
        self.assertEqual(self.client.post(grants, payload).status_code, 400)
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(self.detail).status_code, 200)
        self.assertEqual(self.client.get(self.detail + "zones/").status_code, 200)
        self.assertEqual(self.client.get(grants).status_code, 403)
        self.assertEqual(self.client.post(grants, payload).status_code, 403)
        self.assertEqual(self.client.patch(self.detail, {"name": "Новая"}).status_code, 403)
        permission.can_update = True
        permission.save(update_fields=["can_update"])
        self.assertEqual(self.client.patch(self.detail, {"name": "Новая"}).status_code, 200)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.delete(f"{grants}{grant.data['id']}/").status_code, 204)
        self.client.force_authenticate(self.worker)
        self.assertEqual(self.client.get(self.detail + "zones/").status_code, 404)

    def test_employee_with_create_permission_gets_access_to_created_warehouse(self):
        position = self.organization.positions.create(name="Менеджер", code="manager")
        self.organization.members.create(user=self.worker, position=position)
        position.permissions.create(info_part="warehouses", can_view=True, can_create=True)
        self.client.force_authenticate(self.worker)
        response = self.client.post(self.base, {"name": "Новый", "code": "new"})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual([row["id"] for row in self.client.get(self.base).data], [response.data["id"]])
