# 🎲 Property-Based, Mutation & Fuzz Testing (`property-mutation-fuzz-testing.md`)

> **Capability Focus**: Property design, stateful model testing, shrinking, mutation analysis, coverage-guided fuzzing, differential testing
> **Version Policy**: Evergreen — verify current tool releases and flags (`R-281`, `R-282`)
> **Classification**: Cross-Cutting Verification Engineering
> **Applicability**: Engineers testing parsers, money, concurrency, protocols and security boundaries
> **Governing Rules**: **R-099**, **R-269**, **R-240**, **R-098**
> **Prerequisites**: [`unit-testing-test-design.md`](unit-testing-test-design.md), [`test-pyramid.md`](test-pyramid.md)

---

## 1. Title, Metadata & Scope

Example tests check inputs the author thought of. These techniques attack what the author did not think of:

- **Property-based testing**: generate inputs, assert a law, shrink failures to a minimal case.
- **Mutation testing**: break the code on purpose and see whether the tests notice.
- **Fuzzing**: evolve inputs toward new code paths, looking for crashes, hangs and broken invariants.
- **Differential testing**: compare two implementations on the same input.

They matter more when an agent writes both code and tests, because both can share one wrong assumption.

---

## 2. Core Philosophy & Golden Rules

> **Examples show the code works once. Properties say what "works" means. Mutants show whether the tests would notice.**

1. **State the law before the generator.** If you cannot name a law, write examples.
2. **Never reimplement the code under test as its own oracle.**
3. **Keep every minimal failure as a permanent example test.**
4. **Use mutation results to find missing assertions, not as a score to maximize.**
5. **Fuzz anything that parses untrusted bytes.**
6. **Make failures reproducible**: record the seed or the crashing input.

---

## 3. Architecture & Technique Selection

```text
Parses untrusted input? ──────── yes ─► fuzz (+ round-trip property)
Has a law (inverse, invariant)? ─ yes ─► property-based
Has state and a sequence of calls? yes ─► stateful model test
Rewriting trusted code? ───────── yes ─► differential old vs new
Suite is green but unproven? ──── yes ─► mutation test that module
Otherwise ─────────────────────────────► example tests
```

### 3.1 Finding a property

| Pattern | Law | Example |
|---|---|---|
| Round trip | `decode(encode(x)) == x` | Serializers, encryption |
| Invariant | Something stays true | Ledger sums to zero |
| Idempotence | `f(f(x)) == f(x)` | Normalizers, retries |
| Commutativity | Order is irrelevant | Set merges, CRDTs |
| Metamorphic | Changing input changes output predictably | Adding a filter never adds results |
| Oracle | Equals a slow, obvious version | Optimized search vs linear scan |
| Easy to verify | Output is checkable | Sorted and a permutation |
| Never crashes | Only documented errors | Parsers |

### 3.2 Cost and payoff

| Technique | Run time | Best for | Poor fit |
|---|---|---|---|
| Property | Seconds | Pure logic, codecs, money | UI layout, glue code |
| Stateful | Seconds to minutes | Caches, queues, ledgers | Services with slow external state |
| Mutation | Minutes to hours | Critical modules, changed lines | Whole repository on every PR |
| Fuzz | Minutes in PR, hours nightly | Parsers, native code, deserializers | Business CRUD |

---

## 4. Concrete Production Code & Patterns

### 4.1 Property test in Python (Hypothesis)

```python
from hypothesis import example, given, strategies as st


def split_amount(total_minor: int, parts: int) -> list[int]:
    """Split money without losing a unit: earlier parts receive the remainder."""
    base, remainder = divmod(total_minor, parts)
    return [base + (1 if i < remainder else 0) for i in range(parts)]


@given(total=st.integers(0, 10**12), parts=st.integers(1, 1000))
@example(total=1, parts=3)
@example(total=0, parts=1)
def test_split_conserves_money_and_is_fair(total: int, parts: int) -> None:
    shares = split_amount(total, parts)
    assert sum(shares) == total
    assert len(shares) == parts
    assert max(shares) - min(shares) <= 1
```

Conservation alone is too weak: `[total, 0, 0]` satisfies it. Fairness rules that out. Always ask which wrong implementation would still pass.

### 4.2 Stateful model test

```python
from collections import OrderedDict

from hypothesis import settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule


class LruCache:
    def __init__(self, capacity: int) -> None:
        self._capacity = capacity
        self._data: OrderedDict[str, int] = OrderedDict()

    def put(self, key: str, value: int) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        if len(self._data) > self._capacity:
            self._data.popitem(last=False)

    def get(self, key: str) -> int | None:
        if key not in self._data:
            return None
        self._data.move_to_end(key)
        return self._data[key]

    def __len__(self) -> int:
        return len(self._data)


class LruMachine(RuleBasedStateMachine):
    CAPACITY = 3

    def __init__(self) -> None:
        super().__init__()
        self.cache = LruCache(self.CAPACITY)
        self.model: list[tuple[str, int]] = []  # oldest first; obvious and slow

    @rule(key=st.sampled_from("abcde"), value=st.integers())
    def put(self, key: str, value: int) -> None:
        self.cache.put(key, value)
        self.model = [(k, v) for k, v in self.model if k != key] + [(key, value)]
        self.model = self.model[-self.CAPACITY:]

    @rule(key=st.sampled_from("abcde"))
    def get(self, key: str) -> None:
        expected = dict(self.model).get(key)
        assert self.cache.get(key) == expected
        if expected is not None:
            self.model = [(k, v) for k, v in self.model if k != key] + [(key, expected)]

    @invariant()
    def bounded(self) -> None:
        assert len(self.cache) == len(self.model) <= self.CAPACITY


TestLru = LruMachine.TestCase
TestLru.settings = settings(max_examples=100, stateful_step_count=30)
```

The small key alphabet is deliberate: random keys would almost never collide, so eviction order would go untested.

### 4.3 Property test in TypeScript (fast-check)

```typescript
import fc from 'fast-check';
import { expect, test } from 'vitest';

export function slugify(input: string): string {
  return input
    .normalize('NFKD')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

test('slugify is idempotent and URL-safe', () => {
  fc.assert(
    fc.property(fc.string({ unit: 'grapheme' }), (input) => {
      const slug = slugify(input);
      expect(slug).toMatch(/^(?:[a-z0-9]+(?:-[a-z0-9]+)*)?$/);
      expect(slugify(slug)).toBe(slug);
    }),
  );
});
```

### 4.4 Property test in Rust (proptest)

```rust
use proptest::prelude::*;

pub fn encode(input: &[u8]) -> String {
    input.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn decode(text: &str) -> Option<Vec<u8>> {
    if !text.is_ascii() || text.len() % 2 != 0 {
        return None;
    }
    (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16).ok())
        .collect()
}

proptest! {
    #[test]
    fn round_trips(bytes in prop::collection::vec(any::<u8>(), 0..256)) {
        prop_assert_eq!(decode(&encode(&bytes)), Some(bytes));
    }

    #[test]
    fn decode_never_panics(text in ".*") {
        let _ = decode(&text);
    }
}
```

The second property matters most: without the `is_ascii` guard, slicing inside a multi-byte character panics.

### 4.5 Fuzzing in Go

```go
package config

import (
	"errors"
	"strings"
	"testing"
)

var ErrSyntax = errors.New("invalid config line")

func ParseLine(line string) (key, value string, err error) {
	key, value, found := strings.Cut(line, "=")
	key = strings.TrimSpace(key)
	if !found || key == "" {
		return "", "", ErrSyntax
	}
	return key, strings.TrimSpace(value), nil
}

func FuzzParseLine(f *testing.F) {
	for _, seed := range []string{"a=b", "=", "a==b", " k = v "} {
		f.Add(seed)
	}
	f.Fuzz(func(t *testing.T, line string) {
		key, value, err := ParseLine(line)
		if err != nil {
			if !errors.Is(err, ErrSyntax) {
				t.Fatalf("undocumented error: %v", err)
			}
			return
		}
		k2, v2, err := ParseLine(key + "=" + value)
		if err != nil || k2 != key || v2 != value {
			t.Fatalf("not stable: %q -> (%q,%q) -> (%q,%q,%v)", line, key, value, k2, v2, err)
		}
	})
}
```

```bash
go test ./config -run '^$' -fuzz '^FuzzParseLine$' -fuzztime 60s
```

Crashers are written to `testdata/fuzz/`; commit them and plain `go test` replays them. Use libFuzzer or cargo-fuzz with AddressSanitizer for native code, Atheris for Python, and Jazzer for the JVM.

### 4.6 Differential testing for a rewrite

```python
from hypothesis import given, strategies as st


def legacy_total(lines: list[tuple[int, int]]) -> int:
    total = 0
    for quantity, price in lines:
        total += quantity * price
    return total


def new_total(lines: list[tuple[int, int]]) -> int:
    return sum(quantity * price for quantity, price in lines)


line = st.tuples(st.integers(0, 1000), st.integers(0, 10**6))


@given(st.lists(line, max_size=50))
def test_rewrite_matches_legacy(lines: list[tuple[int, int]]) -> None:
    assert new_total(lines) == legacy_total(lines)
```

Compare error behavior too. If the legacy code has a known bug, encode that difference explicitly instead of excluding the input range.

### 4.7 Mutation testing

| Ecosystem | Tool | Limit to changed code |
|---|---|---|
| JavaScript / TypeScript | StrykerJS | `--mutate` patterns, incremental mode |
| Python | mutmut, cosmic-ray | Configure source paths |
| Rust | cargo-mutants | `--in-diff` |
| JVM | PIT | `targetClasses`, history |
| .NET | Stryker.NET | `--since` |

How to read a survivor:

| Survivor | Meaning | Action |
|---|---|---|
| `>` became `>=` | Boundary untested | Add the boundary example |
| Statement removed | Effect never asserted | Assert the effect, or delete dead code |
| Log text changed | Not behavior | Exclude |
| Equivalent mutant | No observable change | Mark ignored with a reason |
| Timeout | Usually an infinite loop | Counts as detected |

---

## 5. Security & Performance Considerations

- Run fuzzers in a sandbox without network or production credentials, with memory and time limits.
- A crasher may be an exploitable vulnerability. Report it privately before committing the input to a public repository.
- Make pull-request runs deterministic (fixed seed or derandomized profile), and explore with random seeds nightly. A random PR failure unrelated to the change teaches people to rerun.
- Bound input sizes; a quadratic algorithm on a huge generated list looks like a hang.
- Add resource properties for parsers: output no larger than a limit, nesting depth bounded.
- Starting budgets to tune: PR property tests within the unit-test budget, changed-line mutation under ten minutes, nightly fuzzing for as long as runners are free.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Failure | Correct approach |
|---|---|---|
| Expected value computed by the same algorithm | Always passes | Independent oracle or law |
| Heavy filtering with `assume` | Most inputs discarded | Construct valid inputs directly |
| Only small ASCII inputs | Misses Unicode, overflow, empty | Widen generators; pin edge examples |
| Uniform random keys | Collisions never occur | Small alphabets |
| Catching every exception in the property | Crashes hidden | Allow only documented errors |
| Failure fixed without a regression example | Bug can return unseen | Pin the shrunk input |
| Wall-clock or network inside a property | Flaky shrinking | Inject the clock, stub the network |
| Mutation score as a team target | Assertions on trivia | Review survivors in critical modules |

---

## 7. Verification Checklist

- [ ] Each property names its law, and a known wrong implementation was shown to fail it.
- [ ] Parsers of untrusted input have a fuzz target and committed seed corpus.
- [ ] Money, permission and state-machine modules have property or stateful tests.
- [ ] Every discovered failure is pinned as an example.
- [ ] PR runs are deterministic; exploratory runs are scheduled and record seeds.
- [ ] Mutation survivors on changed critical code were reviewed, with reasons for ignores.
- [ ] Fuzz jobs run sandboxed with limits; crashers are triaged as potential vulnerabilities.

<!-- devskill:eof path=sections/testing-qa/property-mutation-fuzz-testing.md read-check=008287 -->
