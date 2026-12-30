# 0032 — A handler holds nobody

**Date:** 2026-12-27. **Status:** in force. Shipped in 1.23.

**Context.** A closed window stayed in memory until the app ended, at about
25 MB each, and so did closed dialogs and the rows of deleted slides. A
button's handler held the window, and the window held the button. Python's
collector cannot see GTK's half of that loop. 1.22 cured the talk's windows by
disconnecting every handler on closing, but there are some 150 more, in thirty
modules, and one that is forgotten keeps the whole window.

**Decision.** `handlers.connect()` and `connect_call()` connect a method
without holding its owner. Nothing has to be disconnected.
- `connect()` passes on what the signal says; `connect_call()` calls with its
  own arguments only.
- They take bound methods, not lambdas: a lambda has no owner to let go of.
- A callback a widget keeps, such as a draw function, is wrapped in `Weakly`.
- A part that needs the window or widget it sits in keeps it `loosely()`.

**The weak reference is GObject's own.** Python's follows the wrapper around a
widget, and PyGObject 3.58 may drop that and make another while the widget is
on screen. With Python's, some buttons went dead and every test still passed.

**Tried and dropped:** taking the closed window apart with `run_dispose()`. It
corrupted memory.

**Consequences.**
- Whoever is called has to be held by somebody. A controller nobody keeps is
  gone, and its handlers do nothing. The window keeps its own.
- What outlives the window (the style manager, the list of screens) still has
  its handler taken off, because a dead one would be called for ever.
- Direct `.connect()` is for objects that live as long as the app and for
  questions that are gone once answered. `test_letting_go.py` lists where.
- To see whether something is really gone, ask `weak_ref()` of the object.
- **No handler may hear a signal with arguments while its widget is freed**
  (1.34.1). Python frees a closed window whenever it likes, even while a
  `namedtuple` is being made, and that code has no builtins. PyGObject 3.58
  then cannot import what it needs to pass an object along, does not check,
  and crashes. The editor heard `notify::root` at that moment. It has
  `do_unroot()` instead, which passes nothing. `test_letting_go.py` frees a
  window at that moment, in a process of its own.
