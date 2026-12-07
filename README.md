# Daisies
Daisies is a Python library that provides easy, safe navigation for complex objects.

```python

from daisies import Chain

raw = {
    "never": {
        "gonna": {
            "give": {
                "you": {
                    "up": "never gonna let you down"
                }
            }
        }
    },
    "artists": [
        {
            "name": "Rick Astley",
            "genre": "Pop"
        },
        {
            "name": "Michael Jackson",
            "genre": "Pop"
        }
    ]
}
data = Chain(raw)


# Accessing nested dict keys that may or may not exist
print(data.never.gonna.give.you.up)  # "never gonna let you down"
print(data.let.you.down)  # None

# Navigating through lists
print(data.artists[0].name)  # "Rick Astley"
print(data.artists[1].name)  # "Michael Jackson"
print(data.artists[2].name)  # None
```


## Installation and Support
Daisies is available on PyPI, so you can install it like any other Python package, using the packager of your choice.

```bash
pip install daisies
```

Daisies is [automatically tested with 100% coverage](https://github.com/SerenitySoftware/daisies/blob/master/.github/workflows/verify.yml) on Python 3.10 and above for Ubuntu, macOS, and Windows.


## Why Daisies?

Daisies makes data navigation easy and safe so you don't have to constantly null-check, coalesce, try/except, and if/else.

You want data? Just go get it.

Simply wrap your raw data in a `Chain` object, which allows you to access its attributes using the dot notation.
If a key, attribute, or list index does not exist, the Chain object will return `None` instead of raising an exception.

A dotted builtin method name only works as a method call: `data.name.title()`
still calls the string method, but `data.name.title` reads as missing data,
just like `data.name["title"]`. `.exists()` returns `False`, `.trace()` reports
missing, `.value(default="Untitled")` returns the default, and strict mode
raises on an unwrap without a default. This changes earlier behavior, which
returned the method as a field. Real keys, stored attributes and custom Python
methods still win over builtin methods.

This is particularly useful when dealing with complex data structures, such as JSON responses from APIs, where you can't always guarantee the presence of every key or index.

Reading an object's property or looking up an item with `[...]` also treats
`TypeError`, `ValueError`, `ArithmeticError`, `LookupError`, and `AttributeError`
(including their subclasses) as a missing path. `.trace()` and `on_missing` name
the failed lookup; strict mode raises `MissingPathError` when you unwrap it
without a default. `RuntimeError` and other exceptions still raise, so bugs in
property or lookup code remain visible. Calling a resolved method keeps its
usual exceptions; this rule only covers reading an attribute or item.

## Usage
Daisies aims to be as simple and intuitive as possible, so you can use it without having to write tons of code for null-checking and type validation.

For the most part, you can just use Daisies and pretend that you're working with the raw data directly.
However, there are some important differences to be aware of, especially when working with scalar values, arithmetic operations, and identity comparisons.

### Usage: Formatting values

F-strings and `format()` use the wrapped value's format rules:

```python
data = Chain({"total": 12.345, "name": "Ada", "qty": 12345})
assert f"Total: ${data.total:.2f}" == "Total: $12.35"
assert f"{data.name:>10}" == "       Ada"
assert f"{data.qty:,}" == "12,345"
assert f"{data.absent:.2f}" == ""
```

Missing paths produce an empty string for any format spec in tolerant mode;
strict mode raises `MissingPathError`. Explicit `None` keeps Python's behavior:
an empty spec gives `"None"`, and a nonempty spec raises `TypeError`. Invalid
specs and errors from a resolved value's own formatter also raise as usual.
`str(missing)` and explicit `!s` or `!r` conversions still give `"None"`.

### Usage: Scalar values
Daisies allows you to seamlessly work with scalar values, such as strings, integers, and Booleans.
This allows you to operate on your data naturally.

```python
data = Chain({
    "name": "John Doe",
    "age": 30,
    "is_active": True
})

print(data.name)  # "John Doe"
print(data.age)  # 30
print(data.is_active)  # True
```

You can operate at any point on the Chain object, and it will return the expected result.

```python
data = Chain({
    "name": "John Doe",
    "age": 30,
    "is_active": True
})

print(data.name.upper())  # "JOHN DOE"
print(data.age + 10)  # 40
```


### Usage: Numeric values and arithmetic operations
Daisies allows you to work with numeric values and perform arithmetic operations on them.
Missing and `None` values get special handling, as shown below.

```python
data = Chain({
    "price": 100,
    "quantity": 5
})

print(data.price * data.quantity)  # 500
print(data.missing + 10)  # 10
print(data.price - data.missing)  # 100: a missing field counts as nothing on either side
print(data.quantity ** 3)  # 125

# Chain even allows division by zero, returning 0 instead.
# Not even Stephen Hawking could do that.
print(data.missing / 0)  # 0
```

Unary `-` and `+`, `abs()` and `round()` also return a `Chain` and use zero for
missing or `None` values. They follow the wrapped value's numeric rules, including
rounding precision. Strict mode still raises for a missing field.

```python
data = Chain({"balance": -12, "price": 12.345})
print(-data.balance)  # 12
print(+data.balance)  # -12
print(abs(data.balance))  # 12
print(round(data.price, 2))  # 12.35
print(round(data.missing, 2))  # 0
```

Arithmetic results keep the source chain's strict-mode setting and trace path.
The trace adds the Python operator method, for example
`(data.order.total * 2).trace()` gives `order.total.__mul__(): resolved`.
Reflected operations use names such as `__rmul__`; unary operations and rounding
use `__neg__`, `__pos__`, `__abs__`, and `__round__`.
With two chains, the left chain supplies the path and mode. If either operand
is missing, the result stays missing and its trace names the first missing
operand (left first), while tolerant reads still return the computed default.
For example, `(data.order.missing + 5).value()` returns `5`, but `.exists()`
returns `False` and `.trace()` gives
`order.missing.__add__(): missing at order.missing`.
Further navigation and `on_missing` keep the operation in the path.
Explicit `None` remains resolved.

Arithmetic and ordering operators assume that present values have compatible types.
They do not convert numeric text to numbers: `data.n + 1` and `data.n > 1` raise
`TypeError` when `n` is `"5"`; `data.n + 1` also raises when `n` is `{}`.
A missing `n` instead gives `1` for `data.n + 1` and `False` for `data.n > 1`.

When a field may contain the wrong type, convert it explicitly with
`.value(int, default=0)` before doing arithmetic or comparing it:

```python
data = Chain({"n": "5", "invalid": {}})

print(data.n.value(int, default=0) + 1)  # 6
print(data.n.value(int, default=0) > 1)  # True
print(data.invalid.value(int, default=0) + 1)  # 1: conversion failed, so use 0
print(data.missing.value(int, default=0) > 1)  # False: missing, so use 0
```

### Usage: Lists and other iterables
Daisies allows you to work with lists, sets, and other iterables in a natural way.
You can access items by index and iterate over them. An absent index resolves to `None`.

A missing, null (`None`), or non-iterable scalar node acts like an empty collection: loops run zero times, `len()` returns `0`, and `in` returns `False`. Lists and dicts keep their usual iteration, length, and membership behavior. In strict mode, these three operations on a missing path raise `MissingPathError`; a resolved `None` or non-iterable scalar still acts empty.

Strings also iterate as empty, matching `.list()`: if `{"tags": ["urgent"]}` arrives as `{"tags": "urgent"}`, a loop runs zero times instead of treating each character as a tag. Use `data.tags.value()` to iterate over the string's characters. String length, membership, indexing, and slicing still follow Python's string rules. Bytes keep their usual iteration over integers.

Iterating a `Chain` yields `Chain`-wrapped items, so you can keep navigating each element safely inside the loop — no need to unwrap and re-wrap. Missing fields on an element still resolve to `None` instead of raising.

```python
data = Chain({
    "names": ["Alice", "Bob", "Charlie"],
    "users": [{"name": "Alice"}, {"name": "Bob"}]
})

print(data.names[0])  # "Alice"
print(data.names[50])  # None

# Each item is a Chain, so nested access keeps working through the loop:
for user in data.users:
    print(user.name)  # "Alice", then "Bob"
```

### Working with dicts and nested data
Daisies allows you to work with nested data structures quickly and easily. No more null-checking or catching KeyErrors.

```python
data = Chain({
    "user": {
        "name": "Alice",
        "address": {
            "city": "Wonderland",
            "country": "Fairyland"
        }
    }
})

print(data.user.name)  # "Alice"
print(data.user.address.city)  # "Wonderland"
print(data.user.phone.number)  # None: a missing path is safe, no KeyError
```


A `collections.abc.Mapping` subclass counts as a mapping. Other objects need the full
read protocol: callable `get`, `keys`, `items`, `__getitem__`, and `__len__`
(with the last two defined on the type). An `items()` method alone does not qualify:
its object keeps ordinary attribute navigation, `.dict()` returns `{}`, and `.tree()`
treats a non-iterable object as a leaf. Real fields named `keys`, `values`, or `items`
still win. Detection checks the methods without calling them; their bodies must honor
the mapping protocol. Reading a protocol property runs its getter; if that raises,
the object does not qualify as a duck mapping. Errors from calling the methods still
surface. Complete ducks may omit `values()`; its view then uses `items()`.

### Usage: Typed defaults with `.value()`
For most uses, calling a Chain with `()` is enough to unwrap it. But when you want a fallback for missing data — or you want to coerce the value to a particular type — use `.value()`:

```python
from decimal import Decimal

data = Chain({
    "user": {
        "role": None,
        "age": "30",
    }
})

# Fallback for missing or None values
print(data.user.role.value(default="guest"))  # "guest"
print(data.user.missing.value(default="n/a"))  # "n/a"

# Coerce to a type, with a typed fallback
print(data.user.age.value(int, default=0))  # 30
print(data.user.missing.value(int, default=0))  # 0

# Coercion failures fall back too — never raises
print(data.user.role.value(int, default=-1))  # -1
print(Chain({"amt": "n/a"}).amt.value(Decimal, default=Decimal("0")))  # Decimal('0')
print(Chain({"name": {"first": "Ada"}}).name.value(str, default=""))  # ""
print(Chain({"tags": "urgent"}).tags.value(list, default=[]))  # []
```

"Never raises" here means whatever the sender put in the field: text where you expected a number, a number too big to fit, a dict where you expected a date. You get your default back instead of an exception. The one thing it won't hide is a bug in your own conversion function — if that breaks, you'll hear about it.

Built-in `str`, `list`, `tuple`, `set`, `frozenset`, and `dict` coercions also reject mismatched container kinds instead of silently returning a Python repr, individual characters, or mapping keys: `str` rejects containers and byte sequences (`bytes`, `bytearray`, `memoryview`), sequence/set types require a non-byte list-like iterable, and `dict` requires a mapping. Each falls back to `default` (or raises `CoercionError` in strict mode without a default) and reports to `on_missing` like any other failed coercion.

`.value(bool)` also handles stringly-typed booleans: `"true"`, `"1"`, `"yes"`, and `"on"` coerce to `True`, while `"false"`, `"0"`, `"no"`, `"off"`, and `""` coerce to `False` (case-insensitively, ignoring surrounding whitespace). Any other text counts as a conversion failure and falls back to `default` (or raises `CoercionError` in strict mode without a default). Non-string values keep Python's `bool()` rules.

`.value(Decimal)` converts `float` values via `Decimal(str(value))` so JSON numbers like `19.99` become `Decimal('19.99')` instead of their binary floating-point expansion. `int`, `str`, and `Decimal` inputs keep `Decimal()` verbatim.

`.value(datetime)` and `.value(date)` parse ISO 8601 strings via `datetime.fromisoformat()`, normalizing a trailing `Z`/`z` to `+00:00` (and taking `.date()` for `date`), so timestamps like `"2026-10-15T12:00:00Z"` work across all supported Python versions. Other invalid text or non-string values (such as epoch numbers) fall back to `default`, unless the value already matches the requested type.

`.value(time)` parses ISO 8601 time strings via `time.fromisoformat()`, including
fractions of a second and UTC offsets. A trailing `Z`/`z` means UTC on all supported
Python versions, including Python 3.10. Other accepted formats follow your Python
version's `time.fromisoformat()`. This lets you read back time values from
`.json()`; invalid strings use the usual default and strict-mode rules. Non-string
inputs keep Python's `time()` behavior, and existing time objects pass through.

```python
import json
from datetime import time

encoded = Chain(time(12, 5)).json()  # '"12:05:00"'
assert Chain(json.loads(encoded)).value(time) == time(12, 5)
```

If a class conversion fails and the value already is an instance of that class, `.value(T)` returns the original object. This keeps dates, UUIDs, and dataclass instances from turning into defaults and reports no conversion failure, including in strict mode. Successful conversions still run: `.value(int)` on `True` returns `1`, and `.value(list)` still copies a list.

Note that `default` is keyword-only: `.value(default="guest")` works, but a bare positional `.value("guest")` raises `TypeError`, because that slot is for the conversion function and a value you didn't mean to call is a bug worth hearing about.

A failed conversion also notifies `on_missing` with a separate label such as `user.age (int)`.
Keep the node to inspect that attempt with `.trace()`:

```python
age = Chain({"user": {"age": "old"}}).user.age
print(age.value(int, default=0))  # 0
print(age.trace())  # "user.age: resolved, but int('old') failed"
print(age.exists())  # True: the original value is still present
```

This records the last conversion on that node. A later successful conversion clears the failure;
bare `.value()` and `()` still return the original value. Navigating the path again creates a fresh node.
Each failed attempt reports an event, even with an explicit default; missing and null values skip conversion.
Functions use their name in diagnostics, and callable objects use their class name.

This replaces the common `... or "default"` pattern at the end of a chain. Because the default's type pins the return type, your IDE and type checker can infer it correctly when the chain is annotated.

### Usage: Missing values and `.fallback()`
Use `.exists()` and `.is_missing()` when you need to distinguish a failed lookup from a value that is present but falsy—or explicitly `None`:

```python
data = Chain({
    "user": {"nickname": None},
    "contact": {"email": "ada@example.com"},
})

print(data.user.nickname.exists())  # True: the key is present
print(data.user.email.is_missing())  # True: the key is absent
```

`.fallback()` chooses another `Chain` or a plain value only when navigation is missing, and keeps the result wrapped:

```python
email = data.user.email.fallback(data.contact.email).fallback("noreply@example.com")
print(email)  # "ada@example.com"

# An explicit None is still a resolved value, so it does not fall back.
print(data.user.nickname.fallback("anonymous").value())  # None
```

`.value(default=...)` continues to treat both missing values and explicit `None` as reasons to use its terminal default. Use `.fallback()` when the distinction matters.

Pass `on_none=True` to also replace an explicit `None` and keep navigating. Other values, including `0`, `False`, and empty containers, still win. The default is `on_none=False`, which keeps explicit nulls. Set the option on each fallback that should skip a null source:

```python
data = Chain({"user": {"email": None}, "contact": {"email": "ada@example.com"}})
email = data.user.email.fallback(data.contact.email, on_none=True).fallback("noreply@example.com", on_none=True)
print(email.value())  # "ada@example.com"

order = Chain({"shipping": None, "billing": {"address": {"city": "Austin"}}})
print(order.shipping.fallback(order.billing, on_none=True).address.city.value())  # "Austin"
```

### Usage: Getting data back out with `.json()`, `.dict()`, and `.list()`
Once you've navigated to the part of a payload you care about, you usually want to send it back out — re-serialize it for another API, log it, cache it, or hand it to a template. Daisies gives you three unwrapping methods so you never have to reach for `json.dumps(...)` or the private `._wrapped` attribute.

```python
data = Chain({
    "user": {
        "name": "Alice",
        "roles": ["admin", "editor"],
    }
})

# .json() serializes to a JSON string; kwargs are forwarded to json.dumps
print(data.user.json())  # '{"name": "Alice", "roles": ["admin", "editor"]}'
print(data.user.json(indent=2))  # pretty-printed

# .dict() and .list() return plain, unwrapped containers
print(data.user.dict())  # {"name": "Alice", "roles": ["admin", "editor"]}
print(data.user.roles.list())  # ["admin", "editor"]
```

`.dict()` also reads public data fields from dataclasses, objects with slots,
ordinary instances, and Pydantic v2 models. It returns a shallow copy: nested
objects stay as the same objects that dotted navigation reads. `.pluck()` and
the `keys()` / `values()` / `items()` views use those same fields. An object's
own attributes still win over the view names. Private names, callable values,
and unreadable fields are left out; arbitrary properties and class attributes
are not enumerated. `.json()` keeps its existing string fallback for objects.

True to the rest of the library, these never raise on missing or mismatched data. A missing value serializes to JSON `null`, and `.dict()` / `.list()` return an empty container when the data isn't the shape you asked for:

```python
print(data.missing.json())  # "null"
print(data.missing.dict())  # {}
print(data.user.name.list())  # [] — a string isn't list-like
```

`.json()` converts `date`, `datetime`, and `time` values with `.isoformat()`
(so datetimes use `T` between the date and time), `set` and `frozenset` values
to arrays, and `Enum` members to their `.value`. Set order is unspecified.
Other unsupported values, including `Decimal`, bytes, and arbitrary objects,
keep their string fallback. Pass your own `default=` to override these conversions:

```python
from datetime import date, datetime

print(Chain({"when": date(2026, 7, 9)}).json())  # '{"when": "2026-07-09"}'
print(Chain({"when": datetime(2026, 9, 30, 12, 5)}).json())  # '{"when": "2026-09-30T12:05:00"}'
print(Chain({"tags": {"a"}}).json())  # '{"tags": ["a"]}'
```

Pass `cls=MyEncoder` to use a custom `json.JSONEncoder` subclass. Its `default()` method runs first; a value it refuses with `TypeError` gets the conversions above. An explicit `default=` takes precedence over the encoder's method, just as it does in `json.dumps`.

That holds on either side of the colon. JSON only allows text keys, so a dictionary keyed by dates, `Decimal`s, UUIDs, or tuples — the sort you get from grouping records in Python rather than from parsing JSON — converts unsupported keys with `str()` instead of raising:

```python
print(Chain({date(2026, 7, 9): 12}).json())  # '{"2026-07-09": 12}'
```

Repairing keys uses an iterative walk, so deeply nested data does not consume Python's call stack during repair. The depth limits of `json.dumps` still apply. When `sort_keys=True` meets a dictionary with mixed key types (such as `int`, `str`, `bool`, or `None`), keys are sorted by their JSON-rendered names (`"true"`, `"false"`, `"null"`, `"1"`, …) rather than raising `TypeError`.

Pass `allow_nan=False` when sending JSON to parsers that reject Python's bare `NaN`/`Infinity` tokens. Rather than raising `ValueError`, non-finite floats degrade to `null` as values and to their string form (`"nan"`, `"inf"`, `"-inf"`) as dictionary keys:

```python
print(Chain({"temp": float("nan"), "hi": float("inf")}).json(allow_nan=False))  # '{"temp": null, "hi": null}'
```

### Usage: Trimming a payload with `.pluck()`
Third-party payloads are usually much bigger than the part you're allowed to pass along. `.pluck()` picks out just the keys you name, so you can hand a trimmed, predictable object to the next system instead of forwarding whatever arrived:

```python
customer = Chain({
    "id": 42,
    "email": "ada@example.com",
    "internal_notes": "do not share",
    "card_token": "tok_secret",
})

print(customer.pluck("id", "email").dict())  # {"id": 42, "email": "ada@example.com"}
print(customer.pluck("id", "email").json())  # '{"id": 42, "email": "ada@example.com"}'
```

Keys come back in the order you asked for them, and a key that isn't there is simply left out rather than filled in with `None` — so a field the sender explicitly nulled still shows up, and one that was never sent doesn't. A missing node, or a value without public fields, plucks to an empty dict. A missing source node raises in strict mode.

```python
print(customer.pluck("id", "nickname").dict())  # {"id": 42} — "nickname" wasn't sent
print(Chain({"nickname": None}).pluck("nickname").dict())  # {"nickname": None} — sent as null
print(customer.missing.pluck("id").dict())  # {}
```

Each skipped key notifies `on_missing` using its source bracket path, such as
`customer['nickname']` for a node reached as `data.customer`. The projection
still exists and its `.trace()` says `resolved`. Skipping a requested key counts
as handling its absence, so strict mode allows it; an absent source node still
raises. Present keys, including explicit `None`, do not notify the observer.

The result is still a Chain, so you can keep navigating it or hand it straight to `.dict()` or `.json()`.

### Usage: Dict views with `.keys()`, `.values()`, and `.items()`
Reach a wrapped dict's keys, values, or items as plain lists — null-tolerant, so a missing or non-dict node answers with `[]` instead of raising:

```python
settings = Chain({"user": {"theme": "dark", "lang": "en"}})
print(settings.user.keys())    # ["theme", "lang"]
print(settings.user.values())  # ["dark", "en"]
print(settings.user.items())   # [("theme", "dark"), ("lang", "en")]
print(settings.user.missing.keys())  # [] — never raises
```

The list contains raw keys and `Chain`-wrapped values. Values still compare equal
to their raw data, but use `.value()` when you need a raw value to pass elsewhere.
For a dict keyed by id, both views keep navigation safe inside the loop:

```python
data = Chain({"users": {"u1": {"address": {"city": "Austin"}}, "u2": {}}})
for key, user in data.users.items():
    print(key, user.address.city.value())  # u1 Austin, then u2 None
for user in data.users.values():
    print(user.trace())  # users['u1']: resolved, then users['u2']: resolved
```

Values keep the parent's strict mode and key path. Direct dict iteration still
yields wrapped keys, with key paths such as `users['u1']` rather than `users[0]`.
Views of public object fields also wrap values and keep their attribute paths.

A field literally named `keys`/`values`/`items` still wins on attribute access (`data.items[0]` navigates the field); reach the view via the method call on a dict that doesn't have that key. The same holds for a plain object: an order whose `items` attribute holds its line items navigates to those line items.

Without the call, an absent dict key named `keys`, `values`, or `items` is missing data:

```python
order = daisies.Chain({"id": 1})
print(order.items.exists())       # False
print(order.items.trace())        # items: missing
print(order.items.value())        # None
print(order.items.json())         # null
print(order.items.fallback([]).value())  # []
print(order.items())              # [("id", 1)]
```

Strict mode rejects uses that unwrap this missing data, such as `.value()`, `.json()`,
or iteration. Calling the view still works in strict mode. Calls on a non-dict or
missing parent still return `[]`, including in strict mode.

For these absent dict keys only, `on_missing` waits until the node is used as data.
It fires once per node, on the first `.value()` (including one with a default),
`.json()`, `.dict()`, `.list()`, `.fallback()`, `.pluck()`, `.require()`, `.exists()`,
`.is_missing()`, `.tree()`, further attribute or bracket navigation, iteration,
membership, `len()`, `bool()`, hashing, equality, ordering, arithmetic, numeric
conversion, or formatting. Navigation to the view node, calling it, `repr()`,
`str()`, `.trace()`, and tab completion do not fire it. Calling a node after
using it as data still returns the view. A separate lookup creates a separate
node and can report its own event. All other missing lookups keep their usual
notification at navigation time.

### Usage: Absent vs. falsy with `.exists()` and `.is_missing()`
`if data.count:` can't tell a genuine `0` from a missing key. `.exists()` and `.is_missing()` can — a present-but-falsy value (`0`, `""`, `[]`, `False`) exists; an absent one doesn't:

```python
data = Chain({"count": 0})
print(data.count.exists())      # True — present, even though it's 0
print(data.missing.exists())    # False
print(data.missing.is_missing())  # True
```

(A key the sender set literally to `None` is still a value they sent, so it *exists*; only a key
that never arrived is missing. `.value(default=...)` treats both as reasons to use its default —
reach for `.exists()` or `.fallback()` when you need to tell the two apart.)

### Usage: Requiring one field with `.require()`
Use `.require()` when one field must exist and other fields may be absent:

```python
event = Chain({"type": "checkout.session.completed", "data": {"object": {"id": "cs_test"}}})
event_type = event.type.require().value()  # "checkout.session.completed"
session = event.data.object.require()
session.id.value()                       # "cs_test"
session.customer_details.name.value()    # None: still optional
event.missing.require()                  # raises MissingPathError("missing: missing")
```

It returns the same resolved chain, so you can keep navigating or call
`.pluck(...).json()`. A missing node raises `MissingPathError` with its exact
`.trace()`, including the first failed hop. This checks presence only: explicit
`None`, `False`, `0`, empty strings and empty containers pass. It does not change
strict mode for the payload or later navigation. Use `.value(default=...)` for
expected gaps. If a payload key is named `require`, read it with `["require"]`.

### Usage: Inspecting shape with `.tree()`
When you're handed an unfamiliar payload, print its shape before writing any navigation. `.tree()` shows keys, value types, and list lengths — tuned for exploration rather than dumping every value — and uses the first element as a representative for lists of objects.

```python
data = Chain({
    "user": {"name": "Ada", "age": 36},
    "roles": ["admin", "editor"],
})

print(data.tree())
# dict
# ├─ user: dict
# │  ├─ name: str = 'Ada'
# │  └─ age: int = 36
# └─ roles: list[2] of str (e.g. 'admin')
```

It returns a string — so you can log it or paste it into a bug report — and never raises. For large payloads, cap the output with `max_depth` and `max_items`. There's also a module-level `daisies.tree(data)` shorthand for when you haven't wrapped your data yet.

Objects with public data fields show their type name and field structure,
including nested objects and objects inside lists. Iterable models show their
fields before their iteration shape. The same depth and item limits apply.

Tab completion knows the payload too: in the Python REPL, IPython, or Jupyter, typing `data.user.` and pressing Tab offers the keys of `user` (and an object's attributes) alongside Daisies' own methods. Python keyword keys appear with a trailing underscore, such as `class_`. Other keys you can't write after a dot, like `"jeffrey-epstein"`, are left out — reach those with square brackets.

### Usage: Explaining an empty result with `.trace()`
Safe navigation has one blind spot: when a chain comes back `None`, it won't tell you *why*. Did the field move? Did the vendor stop sending it? Did you just typo a key? `.trace()` answers that in one line you can drop straight into a log.

```python
data = Chain({
    "user": {"name": "Alice"}
})

print(data.user.name.trace())          # "user.name: resolved"
print(data.user.address.trace())       # "user.address: missing"
print(data.user.address.city.trace())  # "user.address.city: missing at user.address"
```

That last line is the useful one. `city` never had a chance — `address` is the hop that wasn't there, and that's the thing to go fix.

A key that's present but set to `None` is a resolved value, not a missing one, and `.trace()` keeps the two apart:

```python
data = Chain({
    "user": {"nickname": None}
})

print(data.user.nickname.trace())  # "user.nickname: resolved (None)"
print(data.user.absent.trace())    # "user.absent: missing"
```

Navigating past an explicit `None` names that parent, while keeping the failed
child hop in the path:

```python
data = Chain({"user": None})
print(data.user.address.trace())       # "user.address: missing (user is None)"
print(data.user.address.city.trace())  # "user.address.city: missing at user.address (user is None)"
```

Indexes and bracket lookups read the way you wrote them, including inside a loop, so a bad row in a batch names itself:

```python
data = Chain({"users": [{"name": "Ada"}, {"name": "Bob"}]})

print(data.users[0].name.trace())  # "users[0].name: resolved"
print(data.users[1].email.trace())  # "users[1].email: missing"
```

Tracing only records where navigation went — it never changes what navigation returns.

### Usage: Watching for fields that disappear with `on_missing()`
Daisies surviving a field the vendor stopped sending is the point — but it also means nobody finds out. `daisies.on_missing()` turns that silent degradation into a signal: register a callback once and every failed hop becomes a countable, loggable event naming the field that went away.

```python
import daisies
from daisies import Chain

daisies.on_missing(lambda path: print(f"missing: {path}"))

data = Chain({"user": {"name": "Ada"}})
data.user.email.value()  # prints "missing: user.email"
```

The path arrives as a string in the same notation `.trace()` uses, so the same absent field always groups under the same key — exactly what you want for a counter:

```python
from collections import Counter

misses = Counter()
daisies.on_missing(lambda path: misses.update([path]))

data = Chain({"users": [{"id": 1}, {"id": 2}]})
for row in data.users:
    row.email.value()

# Indexed rows name themselves, so a bad row in a batch stays attributable:
print(misses)  # Counter({'users[0].email': 1, 'users[1].email': 1})
```

Only the *first* failure in a chain fires. `data.user.address.city` with no `address` reports `user.address` once, not three misses for one absent field — you get the field that actually vanished, not the fallout.

Absent framework probes raise `AttributeError` without recording a missing path:
names starting with `_ipython_` or `_repr_`, plus Django's
`do_not_call_in_templates` and `alters_data`. This keeps notebook display and
template checks out of `on_missing`. Real keys and object attributes with these
names still win. Use brackets, such as `data["alters_data"]`, to read an absent
probe-named key as missing data. Other private names, including `_id`, keep
normal safe navigation.

The observer is a bystander and behaves like one:

- It never changes what navigation returns.
- Anything the callback raises is swallowed rather than surfacing at the call site, so a broken metric can't break a data read.
- A callback that navigates missing data itself won't call itself back.
- Reading an explicit `None` reports nothing. Navigating past it reports the
  failed child hop once (`user.address` above); `.trace()` also names the null parent.
- With no observer registered, a miss checks the current context and process default.

A bare `daisies.on_missing(callback)` sets the process default, so a callback
registered at startup also sees misses in worker threads and existing thread
pools. Pass `None` to unregister the process default. Callbacks can run in
several threads at once; protect any shared state they update.

The `with` form overrides the default only in the current thread or async
context and restores the previous observer on exit. Other threads and sibling
async tasks keep their own observer or the process default. Async child tasks
and `asyncio.to_thread` inherit the creating context, as usual. Use
`with daisies.on_missing(None):` to mute the observer in that context:

```python
seen = []

with daisies.on_missing(seen.append):
    Chain({"user": {}}).user.email.value()

assert seen == ["user.email"]
```

### Usage: Catching your own typos with strict mode
Never raising is the whole point of Daisies — but it means a *typo* looks exactly like a field the vendor didn't send. `data.user.emial` quietly comes back `None`, and nothing tells you until the wrong thing ships.

Strict mode is the opt-in fix: same navigation code, but unwrapping a path that never resolved raises `MissingPathError` instead of handing you a `None`. Turn it on in your tests and leave it off in production — fail fast on your own mistakes, stay null-tolerant about the vendor's.

```python
from daisies import Chain, MissingPathError

data = Chain({"user": {"email": "ada@example.com"}}, strict=True)

print(data.user.email.value())  # "ada@example.com" — resolved, so nothing changes
print(data.user.emial.value())  # MissingPathError: user.emial: missing (did you mean 'email'?)
```

The error starts with the `.trace()` line, naming the hop that failed. A close
string key adds a spelling hint; a parent without mapping keys adds its type.
Hints inspect the parent only when strict mode raises. `.trace()` stays unchanged:

```python
data = Chain({"user": {}}, strict=True)

data.user.address.city.value()  # MissingPathError: user.address.city: missing at user.address

data = Chain({"users": []}, strict=True)
data.users.name.value()  # MissingPathError: users.name: missing (users is a list)
```

Strictness follows the data. Every chain you navigate off a strict one is strict too, all the way down through keys, indexes, loops, and `.pluck()`.

A failed `.value(type_)` conversion without an explicit default raises `CoercionError`
in strict mode. It subclasses `MissingPathError`, so an existing `except MissingPathError`
also catches it; catch `CoercionError` first to handle a changed type separately from an absent field.
Its message matches the node's trace, for example `user.age: resolved, but int('old') failed`.
An explicit default, including `default=None`, still covers the conversion failure.

#### Telling Daisies you meant it
An absence you've explicitly handled isn't a mistake, so strict mode leaves it alone. Naming a default — or a fallback — is how you say the field is allowed to be missing:

```python
data = Chain({"user": {}}, strict=True)

print(data.user.email.value(default="noreply@example.com"))  # "noreply@example.com"
print(data.user.email.fallback("anonymous").value())         # "anonymous"

# Asking whether it's there is never a mistake either:
print(data.user.email.exists())      # False
print(data.user.email.is_missing())  # True
print(data.user.email.trace())       # "user.email: missing"
```

Strict mode checks `.value()` with no default, calling the chain, `.dict()`, `.list()`, `.json()`, `.pluck()`, iteration, `len()`, membership, and implicit uses: f-strings and `format()`, `int()`, `float()`, integer indexes, arithmetic, and ordering (`<`, `<=`, `>`, `>=`). Arithmetic and ordering check both Chain operands, even when a zero or `None` would otherwise return a default.

```python
data = Chain({"user": {}}, strict=True)
f"Age: {data.user.agee}"  # raises MissingPathError: user.agee: missing
int(data.user.agee)       # raises MissingPathError: user.agee: missing
data.user.agee + 5       # raises MissingPathError: user.agee: missing
0 * data.user.agee       # raises MissingPathError: user.agee: missing
data.user.agee > 18      # raises MissingPathError: user.agee: missing
```

Navigating and inspecting a missing node stay silent: `str()`, `repr()`, `bool()`, equality (`==`, `!=`), `.exists()`, `.is_missing()`, and `.trace()` keep their usual behavior. In particular, `str(missing)` still returns `"None"` for logging; a bare f-string checks strict mode through `__format__`. An explicit f-string conversion such as `f"{node!s}"` or `f"{node!r}"` uses the silent conversion first. Format specs on resolved values follow the wrapped value's rules. An explicit `None` is a resolved value, so strict mode still permits its usual defaults.

#### Turning it on for code you didn't wrap
When the `Chain` is built somewhere you don't control — a fixture, a client library, a helper — use the `daisies.strict()` context manager instead of the constructor flag:

```python
import daisies

payload = load_fixture()  # a Chain somebody else made

with daisies.strict():
    payload.user.emial.value()  # raises MissingPathError
```

The region covers the current thread (or async task) and restores whatever was in force when it exits, so a single `with daisies.strict():` in a pytest fixture makes a whole test suite strict. A chain built with an explicit `Chain(raw, strict=False)` opts back out of it.

### Usage: Special values and identity comparisons
When you access items through a `Chain`, it's not directly returning the value, it's returning a `Chain` wrapping the value.
A `Chain` is a very powerful and dynamic object that allows all sorts of operations on it, but it's not the same as the raw value.

This means there are a few special cases to be aware of. Because values are wrapped in a `Chain`, you can't use the identity operator `is` to check if a value is `None`, `True`, or `False` like usual.

But good news! If you want to compare identity, you can call the key like it's a function, and it'll return the raw value.

```python

data = Chain({
    "name": "John Doe",
    "age": 30,
    "is_active": True
})
print(data.is_active is True)  # False :(
print(data.missing.key is None)  # False :(
print(data.is_active() is True)  # True :)
print(data.missing.key() is None)  # True :)
```

#### Method calls end safe navigation
Calling a method on a wrapped value returns its raw result, so safe navigation
stops at the first method call. In tolerant mode, a call on a missing node still
returns `None`; in strict mode, it raises `MissingPathError`.

```python
data = Chain({"user": {"name": " Ada "}})
print(data.user.name.strip())                 # "Ada" (a raw str)
print(data.user.nickname.strip() is None)     # True
# data.user.nickname.strip().lower()          # raises AttributeError on None
# data.user.name.strip().split(" ")[1]        # raises IndexError on the raw list
```

Use one wrapped-value method call at a time, then wrap its result in `Chain`
before more safe navigation. Or unwrap with `.value(default=...)` before using
ordinary Python methods, and handle their results as ordinary Python values:

```python
print(Chain(data.user.nickname.strip()).lower() is None)  # True
print(Chain(data.user.name.strip().split(" "))[1].value())  # None
print(data.user.nickname.value(default="").strip().lower())  # ""
```

Rewrapping starts a new chain with a new trace path; pass `strict=True` if the
new chain should enforce strict mode outside a `daisies.strict()` context.
Chain helpers such as `.fallback()` follow their own documented return rules.

### Usage: Navigating reserved words and invalid keys
For mappings, add a trailing underscore to read a Python keyword key:

```python
data = Chain({"from": {"id": 7}, "if": True, "with": {"node-version": 20}})

print(data.from_.id.value())              # 7
print(data.if_.value())                   # True
print(data.with_["node-version"].value())  # 20
print(data.from_.id.trace())              # "['from'].id: resolved"
```

A literal key such as `"from_"` wins when present, even when its value is `None`.
Only hard Python keywords gain this alias: `id_`, `type_`, and `match_` still
look for those exact keys. Object attributes keep their exact names.
Diagnostics from `.trace()`, strict mode, and `on_missing` use the real keyword
key, such as `['from']`. Square brackets always read the exact key you supply.

Certain names are reserved in Python, so if your data contains keys that are reserved words or against the Python grammar,
you can still access them by using the square bracket notation. In fact, you never have to use the dot notation if you hate it! Either way Daisies will make sure it's safe navigation.

```python
data = Chain({
    "123": "Hello World!",
    "jeffrey-epstein": "Didn't kill himself"
})

print(data.123)  # SyntaxError :(
print(data["123"])  # "Hello World!"

print(data.jeffrey-epstein)  # SyntaxError :(
print(data["jeffrey-epstein"])  # "Didn't kill himself"
```

String keys also read attributes on plain objects, including dataclasses and
SDK response objects, so a field name can come from a variable:

```python
from types import SimpleNamespace

user = Chain(SimpleNamespace(name="Ada", address=SimpleNamespace(city="Austin")))
field = "name"
print(user[field].value())  # Ada
print(user["address"]["city"].value())  # Austin
```

Mappings and sequences keep their item lookup rules; scalars do not fall back
to attributes. Missing object attributes use the same defaults, strict mode,
`.trace()`, and `on_missing` reports as missing keys.

Square brackets are as forgiving as the dots. Asking for a name on something
that turned out to be a list, or a string, or a number — the sort of surprise a
third party springs on you — comes back `None` rather than blowing up, and the
miss is recorded so `.trace()` and `on_missing` can name it:

```python
weather = Chain({"current": {"wind": []}})  # the API usually sends a dict here

print(weather.current["wind"]["speed_mph"])  # None, not TypeError
print(weather.current["wind"]["speed_mph"].trace())
# current['wind']['speed_mph']: missing
```


## Cookbook
For real-world recipes — parsing a Stripe webhook, walking a paginated REST API, hardening against a flaky third-party service, forwarding only the fields you're allowed to share, and exploring an unknown payload with `.tree()` — see the [Cookbook](docs/cookbook.md).

## Contributing
Feel free to report bugs and suggest features through GitHub Issues, or open a PR for improvements.
