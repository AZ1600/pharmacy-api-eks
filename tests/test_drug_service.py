import unittest
from decimal import Decimal
from unittest.mock import patch

from botocore.exceptions import ClientError

from app.models.drug import DrugRequest
from app.services.drug_service import (
    IdempotencyConflictError,
    create_drug_service,
)


class FakeTable:
    """Keeps records in memory and applies the same uniqueness check."""

    def __init__(self):
        self.items = {}

    def put_item(self, Item, ConditionExpression):
        assert ConditionExpression == "attribute_not_exists(id)"

        if Item["id"] in self.items:
            raise ClientError(
                {
                    "Error": {
                        "Code": "ConditionalCheckFailedException",
                        "Message": "",
                    }
                },
                "PutItem",
            )

        # DynamoDB returns numbers as Decimal.
        self.items[Item["id"]] = {
            name: Decimal(value) if isinstance(value, int) else value
            for name, value in Item.items()
        }

    def get_item(self, Key, ConsistentRead):
        assert ConsistentRead
        return {"Item": self.items[Key["id"]]}


def drug(**changes):
    return DrugRequest(
        **{
            "drug_name": "Amoxicillin",
            "batch_number": "AMX-001",
            "quantity": 50,
            "reorder_level": 10,
            "expiry_date": "2027-12-31",
            "supplier": "Demo Supplier",
            **changes,
        }
    )


class TestCreateDrugService(unittest.TestCase):
    def setUp(self):
        self.table = FakeTable()
        patcher = patch(
            "app.services.drug_service.table", self.table
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def create(self, tenant="tenant_001", key=None, **changes):
        return create_drug_service(
            drug(**changes),
            tenant_id=tenant,
            user_id="user_123",
            idempotency_key=key,
        )

    def test_create_drug_adds_identity_and_persists_record(self):
        result = self.create()

        (item,) = self.table.items.values()
        self.assertEqual(item["drug_name"], "Amoxicillin")
        self.assertEqual(item["tenant_id"], "tenant_001")
        self.assertEqual(item["created_by"], "user_123")
        self.assertEqual(result["data"]["id"], item["id"])
        self.assertEqual(
            result["message"], "Drug created successfully"
        )

    def test_retry_with_same_key_does_not_create_a_duplicate(self):
        first = self.create(key="retry-1")
        second = self.create(key="retry-1")

        self.assertEqual(len(self.table.items), 1)
        self.assertEqual(first["data"], second["data"])

    def test_reusing_a_key_for_a_different_drug_is_rejected(self):
        self.create(key="retry-1")

        with self.assertRaises(IdempotencyConflictError):
            self.create(key="retry-1", quantity=999)

        self.assertEqual(len(self.table.items), 1)

    def test_tenants_can_use_the_same_key(self):
        self.create(tenant="tenant_001", key="retry-1")
        self.create(tenant="tenant_002", key="retry-1")

        self.assertEqual(len(self.table.items), 2)

    def test_requests_without_a_key_are_separate(self):
        self.create()
        self.create()

        self.assertEqual(len(self.table.items), 2)

    def test_other_database_errors_are_not_hidden(self):
        error = ClientError(
            {"Error": {"Code": "ThrottlingException", "Message": ""}},
            "PutItem",
        )

        with patch.object(self.table, "put_item", side_effect=error):
            with self.assertRaises(ClientError):
                self.create(key="retry-1")


if __name__ == "__main__":
    unittest.main()
