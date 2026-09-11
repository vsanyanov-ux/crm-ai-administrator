# -*- coding: utf-8 -*-
"""
Unit-тесты для модуля core.tenant (мультитенантность и изоляция данных).
"""

import unittest
from core.tenant import resolve_business_type, resolve_target_store, DEFAULT_TENANT, SUPPORTED_TENANTS


class TestTenantResolution(unittest.TestCase):
    def test_explicit_business_types(self):
        self.assertEqual(resolve_business_type(None, "forma"), "forma")
        self.assertEqual(resolve_business_type(None, "potapova"), "forma")
        self.assertEqual(resolve_business_type(None, "forma_potapova"), "forma")
        self.assertEqual(resolve_business_type(None, "it_school"), "it_school")
        self.assertEqual(resolve_business_type(None, "school"), "it_school")
        self.assertEqual(resolve_business_type(None, "new_generation"), "it_school")
        self.assertEqual(resolve_business_type(None, "cyberschool"), "it_school")
        self.assertEqual(resolve_business_type(None, "gladkaya"), "gladkaya")
        self.assertEqual(resolve_business_type(None, "cosmetology"), "gladkaya")

    def test_default_or_ignored_business_types(self):
        self.assertEqual(resolve_business_type(None, "salon"), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, "default"), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, ""), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, "all"), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, None), DEFAULT_TENANT)

    def test_user_business_type_field(self):
        user_potapova = {"username": "olga_potapova", "user_id": 10, "business_type": "forma"}
        self.assertEqual(resolve_business_type(user_potapova), "forma")
        self.assertEqual(resolve_business_type(user_potapova, "default"), "forma")
        self.assertEqual(resolve_business_type(user_potapova, "all"), "forma")

    def test_user_inferred_from_username_or_id(self):
        self.assertEqual(resolve_business_type({"username": "admin_potapova"}), "forma")
        self.assertEqual(resolve_business_type({"user_id": 3}), "forma")
        self.assertEqual(resolve_business_type({"username": "director_school"}), "it_school")
        self.assertEqual(resolve_business_type({"user_id": 2}), "it_school")
        self.assertEqual(resolve_business_type({"username": "doctor_gladkaya"}), "gladkaya")
        self.assertEqual(resolve_business_type({"user_id": 1}), "gladkaya")

    def test_resolve_target_store(self):
        user_gladkaya = {"username": "admin_tatyana", "user_id": 1}
        user_forma = {"username": "admin_potapova", "user_id": 3}
        user_school = {"username": "admin_school", "user_id": 2}

        store_g = resolve_target_store(user_gladkaya)
        store_f = resolve_target_store(user_forma)
        store_s = resolve_target_store(user_school)

        self.assertIn("gladkaya", store_g.db.db_path)
        self.assertIn("forma", store_f.db.db_path)
        self.assertIn("it_school", store_s.db.db_path)


if __name__ == "__main__":
    unittest.main()
