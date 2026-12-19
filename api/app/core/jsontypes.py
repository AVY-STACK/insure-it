"""JSON value type shared by audit and idempotency, so public signatures never need Any."""

type JsonValue = str | int | float | bool | list[JsonValue] | dict[str, JsonValue] | None
type JsonObject = dict[str, JsonValue]
