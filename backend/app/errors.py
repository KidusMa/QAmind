class PermanentError(Exception):
    """A failure that a retry cannot fix. The message is shown to the user."""
