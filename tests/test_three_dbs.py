"""
Test suite to verify complete isolation across the 3 independent databases:
1. gladkaya.db
2. forma.db
3. it_school.db
"""

import os
import sys
import io


if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_store, gladkaya_store, forma_store, it_school_store


def test_databases_exist_and_populated():
    assert os.path.exists("gladkaya.db"), "gladkaya.db must exist"
    assert os.path.exists("forma.db"), "forma.db must exist"
    assert os.path.exists("it_school.db"), "it_school.db must exist"

    g_clients = gladkaya_store.get_all_clients()
    f_clients = forma_store.get_all_clients()
    it_clients = it_school_store.get_all_clients()

    print(f"Gladkaya clients count: {len(g_clients)}")
    print(f"Forma clients count: {len(f_clients)}")
    print(f"IT-School clients count: {len(it_clients)}")

    assert len(g_clients) > 0, "Gladkaya must have clients"
    assert len(f_clients) > 0, "Forma must have clients"
    assert len(it_clients) > 0, "IT School must have clients"


def test_cross_tenant_isolation():
    test_phone = "79998887700"
    
    # 1. Ensure phone does not exist anywhere initially
    for s in (gladkaya_store, forma_store, it_school_store):
        c = s.get_client_by_phone(test_phone)
        if c:
            s.delete_client(c["id"])

    # 2. Add client ONLY to Forma
    forma_client_id = forma_store.add_client(
        name="Изолированный Клиент Формы",
        phone=test_phone,
        source="unit_test_forma"
    )
    assert forma_client_id is not None

    # 3. Verify it is ONLY found in forma.db
    assert forma_store.get_client_by_phone(test_phone) is not None, "Must be in Forma"
    assert gladkaya_store.get_client_by_phone(test_phone) is None, "Must NOT be in Gladkaya"
    assert it_school_store.get_client_by_phone(test_phone) is None, "Must NOT be in IT-School"

    # 4. Add same phone to IT-School with different name
    it_client_id = it_school_store.add_client(
        name="Родитель Ученика IT",
        phone=test_phone,
        source="unit_test_it"
    )
    assert it_client_id is not None

    # 5. Check both coexist without overwriting each other
    f_record = forma_store.get_client_by_phone(test_phone)
    it_record = it_school_store.get_client_by_phone(test_phone)
    g_record = gladkaya_store.get_client_by_phone(test_phone)

    assert f_record["name"] == "Изолированный Клиент Формы", "Forma client name must be preserved"
    assert it_record["name"] == "Родитель Ученика IT", "IT School client name must be preserved"
    assert g_record is None, "Gladkaya must remain clean"

    # Cleanup
    forma_store.delete_client(forma_client_id)
    it_school_store.delete_client(it_client_id)
    print("Isolation test passed with flying colors!")


if __name__ == "__main__":
    test_databases_exist_and_populated()
    test_cross_tenant_isolation()
