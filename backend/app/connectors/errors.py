class ConnectorError(RuntimeError):
    """Base for problems with another system. The message is safe to show to people."""


class NotConnected(ConnectorError):
    """Nobody has signed in to the system, or its access was withdrawn."""


class Unavailable(ConnectorError):
    """The system is down, slow or refusing traffic. Trying later may work."""


class Refused(ConnectorError):
    """The system understood the request and said no. Repeating it will not help."""
