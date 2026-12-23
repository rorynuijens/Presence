from typing import Any

def __getattr__(name: str) -> Any: ...

# Named, so that a module importing it under "try" can hand it on.
GtkSource: Any
