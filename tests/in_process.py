"""
in_process.py — A worker that is not one, for tests that look inside a build.

What a real one does happens in another process, where a test can neither
watch a function nor replace it.
"""


class InProcess:
    """Stands in for ``presence.slides.worker.Worker``."""

    def call(self, func, *args, stall=None, in_all=None, told=None):
        return func(*args)

    def stop(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        pass
