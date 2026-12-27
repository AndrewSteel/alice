class ApiError(Exception):
    """Error answered as {"error": code} with the given status."""

    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code
