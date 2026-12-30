"""What went wrong, said so that a person can do something about it."""


class Problem(Exception):
    """Something to show the user. `code` lets the page react, e.g. by asking for a login."""

    def __init__(self, message, code="problem", status=400):
        super().__init__(message)
        self.code = code
        self.status = status
