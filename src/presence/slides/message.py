"""
message.py — A sentence that remembers what it was made of.

The library writes English, and the command line prints it as it is.  The
window has to be able to say the same thing in the writer's language, and a
finished sentence cannot be looked up: a file's name is already in it.  So a
:class:`Message` is the English sentence, and also keeps the sentence with
its ``{gaps}`` and what went into them.  The window puts one into the writer's
language; nothing here knows how.

A sentence has to be written out in the call, so that it can be found and
translated: ``Message("{name} was not found.", name=name)``, never an
f-string.  Another message may go into a gap.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Self

#: Finds the translation of a sentence, and of one that counts something.
Translate = Callable[[str], str]
TranslateCount = Callable[[str, str, int], str]


class Message(str):
    """One sentence, or a part of one."""

    template: str
    values: dict[str, Any]

    def __new__(cls, template: str, /, **values: object) -> Self:
        message = super().__new__(cls, template.format(**values))
        message.template, message.values = template, values
        return message

    def __getnewargs_ex__(self):        # a worker may send one back
        return (self.template,), self.values

    def put(self, translate: Translate, count: TranslateCount) -> str:
        """The sentence as these two have it."""
        return self._fill(translate(self.template), translate, count)

    def _fill(self, template: str, translate: Translate,
              count: TranslateCount) -> str:
        return template.format(**{
            name: value.put(translate, count)
            if isinstance(value, (Message, Joined)) else value
            for name, value in self.values.items()})


class Counted(Message):
    """A sentence that is another one when it is about more than one thing."""

    many: str
    n: int

    def __new__(cls, one: str, many: str, n: int, /, **values: object) -> Self:
        message = super().__new__(cls, one if n == 1 else many, **values)
        message.template, message.many, message.n = one, many, n
        return message

    def __getnewargs_ex__(self):
        return (self.template, self.many, self.n), self.values

    def put(self, translate: Translate, count: TranslateCount) -> str:
        return self._fill(count(self.template, self.many, self.n),
                          translate, count)


class Joined(str):
    """Several messages or names in a row, with *between* between them."""

    between: str
    parts: tuple[str, ...]

    def __new__(cls, between: str, parts: Iterable[str]) -> Self:
        parts = tuple(parts)
        joined = super().__new__(cls, between.join(parts))
        joined.between, joined.parts = between, parts
        return joined

    def __getnewargs__(self):
        return self.between, self.parts

    def put(self, translate: Translate, count: TranslateCount) -> str:
        return self.between.join(
            part.put(translate, count)
            if isinstance(part, (Message, Joined)) else part
            for part in self.parts)
