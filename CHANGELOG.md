# Changelog

## Unreleased — next minor release

- F-strings and `format()` now apply format specs to the wrapped value,
  including numbers, strings and dates. Missing paths produce empty text in
  tolerant mode and still raise in strict mode; explicit `None` keeps Python's
  formatting behavior.

- An uncalled `.keys`, `.values`, or `.items` on a dict without that key now
  reads as missing data. Strict data reads raise, defaults work, and `on_missing`
  reports the first data use once per node. Calling the dict view keeps its
  prior behavior, including in strict mode; real keys and attributes still win.
