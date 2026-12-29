import json
from uuid import NAMESPACE_URL, uuid4, uuid5

from botocore.exceptions import ClientError

from app.infra.dynamodb import table


class IdempotencyConflictError(Exception):
    """The key was already used to create a different drug."""


def _drug_id(
    tenant_id: str,
    idempotency_key: str | None,
) -> str:
    """
    The same tenant and key always give the same ID, so a retry
    targets the original record. Without a key, every call is new.
    """

    if idempotency_key is None:
        return str(uuid4())

    return str(
        uuid5(
            NAMESPACE_URL,
            json.dumps([tenant_id, idempotency_key]),
        )
    )


def create_drug_service(
    drug_data,
    tenant_id: str,
    user_id: str,
    idempotency_key: str | None = None,
):
    """
    Create a tenant-scoped drug record in DynamoDB.

    The DrugCreated event is not published here. DynamoDB Streams
    triggers it after the write (see infra/drug-events), so an event
    failure can no longer turn a saved record into an error response.
    """

    payload = (
        drug_data.model_dump()
        if hasattr(drug_data, "model_dump")
        else dict(drug_data)
    )

    item = {
        **payload,
        "id": _drug_id(tenant_id, idempotency_key),
        "tenant_id": tenant_id,
        "created_by": user_id,
    }

    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(id)",
        )
    except ClientError as error:
        if (
            error.response["Error"]["Code"]
            != "ConditionalCheckFailedException"
        ):
            raise

        item = _original_drug(item["id"], payload)

    return {
        "message": "Drug created successfully",
        "data": item,
    }


def _original_drug(
    drug_id: str,
    payload: dict,
) -> dict:
    """Return the record an earlier attempt created with this key."""

    original = table.get_item(
        Key={"id": drug_id},
        ConsistentRead=True,
    ).get("Item")

    if original is None or any(
        original.get(field) != value
        for field, value in payload.items()
    ):
        raise IdempotencyConflictError

    return original


def get_drug_service(
    drug_id: str,
):
    """
    Fetch a drug by ID from DynamoDB.
    """

    response = table.get_item(
        Key={
            "id": drug_id,
        }
    )

    item = response.get(
        "Item"
    )

    if not item:
        return {
            "message": "Drug not found",
            "data": None,
        }

    return {
        "message": (
            "Drug retrieved successfully"
        ),
        "data": item,
    }
