class ServiceError(Exception):
    """業務ルール違反。API レイヤーで {detail, code} の JSON に変換する。"""

    def __init__(self, message: str, status_code: int = 422, code: str = "invalid") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def not_found(label: str = "対象") -> ServiceError:
    return ServiceError(f"{label}が見つかりません", status_code=404, code="not_found")
