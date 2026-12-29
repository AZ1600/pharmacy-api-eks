"""Publish a DrugCreated event for each record added to the drugs table."""

import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.types import TypeDeserializer


events = boto3.client("events")
deserializer = TypeDeserializer()


def _plain_number(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Cannot serialise {type(value).__name__}")


def _to_event(record: dict) -> dict:
    drug = {
        name: deserializer.deserialize(value)
        for name, value in record["dynamodb"]["NewImage"].items()
    }
    return {
        "Source": "pharmacy-api",
        "DetailType": "DrugCreated",
        "Detail": json.dumps(drug, default=_plain_number),
        "EventBusName": os.environ["EVENT_BUS_NAME"],
    }


def handler(event, context):
    # The template filters for INSERT and caps batches at 10, which is
    # also the most entries PutEvents accepts in one call.
    records = event["Records"]
    response = events.put_events(Entries=[_to_event(r) for r in records])

    # Results come back in request order. Reporting the failures makes
    # Lambda retry from the first one, so consumers can see an event twice.
    return {
        "batchItemFailures": [
            {"itemIdentifier": record["dynamodb"]["SequenceNumber"]}
            for record, entry in zip(records, response["Entries"])
            if entry.get("ErrorCode")
        ]
    }
