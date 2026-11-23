# -*- coding: utf-8 -*-
"""
Unit-тесты для модуля core.tenant (мультитенантность и изоляция данных).
"""

import unittest
from core.tenant import resolve_business_type, resolve_target_store, DEFAULT_TENANT, SUPPORTED_TENANTS


class TestTenantResolution(unittest.TestCase):
    def test_explicit_business_types(self):
        self.assertEqual(resolve_business_type(None, "test"), "test")
        self.assertEqual(resolve_business_type(None, "test_max"), "test")
        self.assertEqual(resolve_business_type(None, "alexandra_rehearsal"), "test")
        self.assertEqual(resolve_business_type(None, "gladkaya"), "gladkaya")
        self.assertEqual(resolve_business_type(None, "cosmetology"), "gladkaya")

    def test_default_or_ignored_business_types(self):
        self.assertEqual(resolve_business_type(None, "salon"), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, "default"), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, ""), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, "all"), DEFAULT_TENANT)
        self.assertEqual(resolve_business_type(None, None), DEFAULT_TENANT)

    def test_user_business_type_field(self):
        user_test = {"username": "test", "user_id": 10, "business_type": "test"}
        self.assertEqual(resolve_business_type(user_test), "test")
        self.assertEqual(resolve_business_type(user_test, "default"), "test")
        self.assertEqual(resolve_business_type(user_test, "all"), "test")

    def test_user_inferred_from_username_or_id(self):
        self.assertEqual(resolve_business_type({"username": "alexandra_test"}), "test")
        self.assertEqual(resolve_business_type({"username": "doctor_gladkaya"}), "gladkaya")
        self.assertEqual(resolve_business_type({"user_id": 1}), "gladkaya")

    def test_resolve_target_store(self):
        user_gladkaya = {"username": "admin_tatyana", "user_id": 1}
        user_test = {"username": "alexandra_test", "user_id": 2}

        store_g = resolve_target_store(user_gladkaya)
        store_t = resolve_target_store(user_test)

        self.assertIn("gladkaya", store_g.db.db_path)
        self.assertIn("test", store_t.db.db_path)


if __name__ == "__main__":
    unittest.main()
