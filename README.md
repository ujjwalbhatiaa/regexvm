# regexvm

A regular-expression engine written from scratch in pure Python: lexer and
recursive-descent parser -> AST -> Thompson NFA -> Pike VM with capture slots.
No third-party dependencies, no `re` module anywhere in the engine.

## Why it is interesting

Most "build a regex engine" projects stop at a backtracking matcher. Backtracking
is exponential on patterns like `(a|a)*b`; this engine simulates all NFA threads
at once, so matching is O(len(text) * len(program)) regardless of pattern shape,
while still reporting capture groups in leftmost-first order.

## Pipeline

```
pattern -> Parser -> AST -> Thompson NFA program -> Pike VM -> (start, end, groups)
```

* `Parser`: recursive descent over alternation / concatenation / repetition /
  atoms, with character classes, ranges, negation, escapes and anchors.
* `compile_node`: each AST node emits NFA states (`char`, `any`, `class`,
  `split`, `jump`, `save`, `assert`, `match`) and returns a start index plus a
  dangling stub the caller patches, so concatenation and repetition need no
  special-casing in the VM.
* `Regex.search`: threaded simulation. A thread list is deduplicated per
  instruction, capture slots are copied on `save`, and the first thread to reach
  `match` wins, which yields leftmost-first semantics with captures.

## Supported syntax

| Feature | Example |
| --- | --- |
| literals, escapes | `abc`, `a\.b`, `a\tb` |
| any char | `a.c` |
| classes, ranges, negation | `[a-c]+`, `[^0-9]+` |
| repetition | `a*`, `a+`, `a?` |
| alternation | `cat\|dog` |
| groups and captures | `((a)b)c` |
| anchors | `^abc$` |

## Usage

```python
from regexvm import Regex

Regex("(ab)+c").search("zzababc")     # (2, 7, {1: 'ab'})
Regex("[0-9]+").findall("a1b22c333")  # ['1', '22', '333']
Regex("^abc$").match("abc")           # True
```

## Tests

```
python3 -m unittest test_regexvm -v
```

11 tests covering literals, alternation, all three repetition operators,
classes and negation, dot, anchors, nested capture groups, escapes and
malformed-pattern errors.

## Benchmark

`python3 bench.py` runs four patterns over a 200,000-character haystack and
prints regexvm vs. CPython `re`. Expect the pure-Python engine to be one to two
orders of magnitude slower than the C implementation; the point is the
complexity guarantee, not raw speed. On adversarial patterns such as
`(a|a)*b` over a long run of `a`s, a backtracking matcher blows up while this
one stays linear.

## Layout

```
regexvm.py        engine (parser, compiler, VM)
test_regexvm.py   unittest suite
bench.py          timing harness against re
```
