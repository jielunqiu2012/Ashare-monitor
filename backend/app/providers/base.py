class ProviderError(Exception):
    def __init__(self, endpoint: str, kind: str, message: str):
        super().__init__(f"[{endpoint}] {kind}: {message}")
        self.endpoint, self.kind, self.message = endpoint, kind, message


class SchemaError(ProviderError):
    def __init__(self, endpoint: str, missing: list[str], got: list[str]):
        super().__init__(endpoint, "schema", f"字段变化，缺少 {missing}；实际字段 {got[:20]}")
        self.missing = missing
