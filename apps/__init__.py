"""Apps: game logic on top of a pipeline. Every module here is imported automatically.

``DEFAULT_APP`` is what plain ``python main.py`` starts, on the app's own
``pipeline``. Set it to None to start a pipeline alone.
"""

DEFAULT_APP: str | None = "blob_trail"
