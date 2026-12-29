import importlib.util
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch


SOURCE = (
    Path(__file__).parents[1]
    / "infra/drug-events/src/publisher.py"
)


def load_publisher():
    spec = importlib.util.spec_from_file_location("publisher", SOURCE)
    module = importlib.util.module_from_spec(spec)
    with patch("boto3.client"):
        spec.loader.exec_module(module)
    return module


def record(number):
    return {
        "eventName": "INSERT",
        "dynamodb": {
            "SequenceNumber": str(number),
            "NewImage": {
                "id": {"S": f"drug-{number}"},
                "drug_name": {"S": "Amoxicillin"},
                "quantity": {"N": "50"},
                "supplier": {"NULL": True},
                "tenant_id": {"S": "tenant_001"},
            },
        },
    }


class TestEventPublisher(unittest.TestCase):
    def setUp(self):
        self.publisher = load_publisher()
        environment = patch.dict(
            os.environ, {"EVENT_BUS_NAME": "pharmacy"}
        )
        environment.start()
        self.addCleanup(environment.stop)

    def publish(self, records, results):
        self.publisher.events.put_events.return_value = {
            "Entries": results
        }
        return self.publisher.handler({"Records": records}, None)

    def test_publishes_drug_created_event(self):
        result = self.publish([record(1)], [{"EventId": "e1"}])

        (entry,) = self.publisher.events.put_events.call_args.kwargs[
            "Entries"
        ]
        self.assertEqual(entry["Source"], "pharmacy-api")
        self.assertEqual(entry["DetailType"], "DrugCreated")
        self.assertEqual(entry["EventBusName"], "pharmacy")
        self.assertEqual(
            json.loads(entry["Detail"]),
            {
                "id": "drug-1",
                "drug_name": "Amoxicillin",
                "quantity": 50,
                "supplier": None,
                "tenant_id": "tenant_001",
            },
        )
        self.assertEqual(result, {"batchItemFailures": []})

    def test_reports_only_failed_events_for_retry(self):
        result = self.publish(
            [record(1), record(2), record(3)],
            [
                {"EventId": "e1"},
                {"ErrorCode": "ThrottlingException"},
                {"EventId": "e3"},
            ],
        )

        self.assertEqual(
            result, {"batchItemFailures": [{"itemIdentifier": "2"}]}
        )


if __name__ == "__main__":
    unittest.main()
