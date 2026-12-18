"""JSON value type shared by audit and idempotency, so public signatures never need Any."""

type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]
