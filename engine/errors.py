"""The one error type every rule engine raises for a move that is not allowed.

The server turns it into a friendly message for the player.
"""


class GameError(Exception):
    pass
