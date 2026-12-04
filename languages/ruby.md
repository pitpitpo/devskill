# 💎 Ruby Production Standard (`ruby.md`)

> **Capability Focus**: Modern Ruby (frozen string literals, `Data` value objects, pattern matching, lazy enumerators, GVL-aware concurrency, optional typing with RBS or Sorbet, disciplined metaprogramming)  
> **Version Policy**: Evergreen guide — resolve the Ruby version from `.ruby-version` / `Gemfile` / `Gemfile.lock` and gem constraints from the lockfile, or verify the current supported Ruby releases before pinning (`R-281`, `R-282`). Version numbers below are illustrative.  
> **Tooling Stack**: Bundler, RuboCop (or Standard), RBS + Steep or Sorbet + Tapioca, RSpec or Minitest, `bundler-audit`, `stackprof` / `memory_profiler` / `benchmark-ips`  
> **Classification**: Web Backends, Background Workers, CLIs, Automation & Glue Code, Gems  
> **Applicability**: Backend Engineers, Rails Engineers, Gem Authors, Platform Engineers  
> **Governing Rules**: **R-033**, **R-039**, **R-046**, **R-047**, **R-061**, **R-081**, **R-082**, **R-117**, **R-120**  
> **Prerequisites**: Object model basics (classes, modules, method lookup), blocks/procs/lambdas, process vs thread concurrency, a POSIX shell  

---

## 1. Title, Metadata & Scope

Ruby is dynamically typed, fully object-oriented, and optimised for expressiveness. That is its strength and the source of its production failures: the language will let almost anything run, so discipline has to come from conventions, linters, tests and (optionally) a type checker. The recurring failure classes:

1. **`nil` propagating far from its origin**: `NoMethodError: undefined method ... for nil` is raised where the value is used, not where it was produced. Hash lookups with `[]`, `find`, and unchecked `first` are the usual sources.
2. **Dynamic dispatch on untrusted input**: `send`, `constantize`, `eval`, `Marshal.load`, `Kernel#open`, and string-interpolated shell commands turn user input into code execution.
3. **Wrong concurrency mental model**: assuming threads give CPU parallelism on CRuby (they do not, within one Ractor), or assuming the global VM lock makes compound operations atomic (it does not).
4. **Unbounded memory**: loading whole files or tables into arrays, building intermediate arrays in long `map.select.map` chains, and process-level caches with no eviction.
5. **Metaprogramming that defeats tooling**: `method_missing` without `respond_to_missing?`, global monkey patches, and runtime-defined methods nobody can grep for.
6. **Rescuing too broadly**: `rescue Exception` or a bare modifier `rescue nil` hides bugs and can swallow `SignalException` / `SystemExit`.

This standard covers the language and its tooling. Pair with [`../frameworks/backend/rails.md`](../frameworks/backend/rails.md) for Rails application architecture.

---

## 2. Core Philosophy & Golden Rules

> **"Make the dynamic parts small, explicit and tested: immutable values in the core, validated input at the edge, allowlists in front of every dynamic dispatch."**

1. **`# frozen_string_literal: true` on line 1 of every file.** It makes string literals immutable, removes a class of aliasing bugs, and avoids one allocation per literal evaluation. Mutable buffers are created explicitly with `String.new` or `+""`.
2. **Value objects over hashes across boundaries.** Use `Data.define` for immutable values; reserve `Struct` for cases that need mutation or positional array-like behaviour. A hash passed through five methods has no schema anyone can check.
3. **Fail at the boundary with `fetch`, not downstream with `nil`.** `hash.fetch(:key)` raises `KeyError` naming the key; `hash[:key]` returns `nil` that explodes later. Use `[]` only when absence is a legitimate, handled case.
4. **Rescue `StandardError` subclasses, never `Exception`.** Define a per-library/per-domain error hierarchy rooted in one `Error < StandardError` so callers can rescue precisely (R-046, R-047).
5. **No dynamic dispatch from untrusted input without an allowlist.** `public_send` over `send`, and both only after the method name has been checked against a frozen list.
6. **Bound everything**: thread pools, queues, retries, timeouts, batch sizes. Ruby's defaults are frequently "unbounded" or "no timeout".
7. **Metaprogramming is a library-author tool.** In application code prefer plain methods; when you do generate methods, use `define_method` (visible to `respond_to?`, `method`, and stack traces) over `method_missing`.
8. **The lockfile is the source of truth.** Commit `Gemfile.lock` for applications; install frozen in CI and production (R-117).

---

## 3. Architecture & Runtime Model (diagram)

```text
                    CRuby process
┌──────────────────────────────────────────────────────────────┐
│ Ractor (main)                         Ractor (optional, N)   │
│ ┌──────────────────────────────────┐  ┌────────────────────┐ │
│ │ GVL: one thread runs Ruby code   │  │ own GVL, own       │ │
│ │ at a time inside this Ractor     │  │ objects; talks via │ │
│ │                                  │  │ message passing    │ │
│ │ Thread A ── running Ruby         │  └────────────────────┘ │
│ │ Thread B ── blocked on socket    │                         │
│ │             (GVL released)       │  JIT compiler (opt-in   │
│ │ Thread C ── waiting for GVL      │  or default depending   │
│ │   └─ Fibers: cooperative, run    │  on release; verify)    │
│ │      on their thread, yield on   │                         │
│ │      I/O if a scheduler is set   │  GC: generational,      │
│ └──────────────────────────────────┘  incremental, compacting│
└──────────────────────────────────────────────────────────────┘
 CPU parallelism in practice = multiple processes (Puma workers,
 job-runner processes) unless the workload is Ractor-safe.
```

### 3.1 Concurrency primitives — what each one actually gives you

Statements here describe CRuby (MRI). JRuby and TruffleRuby have no global lock and run threads in parallel; code that is "accidentally safe" under the GVL can race there.

| Primitive | Parallel CPU work? | Good for | Sharp edges |
|---|---|---|---|
| **Process** (fork, Puma workers) | Yes | CPU-bound work, isolation, web serving | Memory per process; copy-on-write helps only for memory allocated before fork and not mutated after |
| **Thread** | No for Ruby code within one Ractor; the lock is released during blocking I/O and by C extensions that explicitly release it | Concurrent I/O (HTTP, DB, file) | Shared mutable state still races: `@count += 1` and `@cache ||= compute` are read-modify-write sequences, and a thread switch can occur between the steps |
| **Fiber** (with a fiber scheduler, e.g. the `async` gem) | No | Very high numbers of concurrent I/O waits with low per-task memory | Cooperative: a CPU-bound fiber or a C extension that blocks without yielding stalls every fiber on that thread. Without a scheduler installed, fibers do not make I/O non-blocking |
| **Ractor** | Yes | CPU-bound work on shareable (deeply frozen) data | Objects are isolated: non-shareable objects are copied or moved when sent. Many gems and C extensions are not Ractor-safe. Check whether Ractor is still marked experimental in your Ruby version before depending on it |

**Decision rule**

```text
Is the work CPU-bound (parsing, image ops, crypto in Ruby)?
├─ yes → more processes (job workers / Puma workers). Consider Ractors only for
│        self-contained pure computation and only after testing your dependencies.
└─ no, it waits on I/O
   ├─ tens to a few hundred concurrent waits → a bounded thread pool
   └─ thousands of concurrent waits (fan-out, websockets, streaming)
        → fibers with a scheduler (`async`), accepting that every library in the
          path must be scheduler-friendly
```

### 3.2 Type checking — RBS/Steep vs Sorbet vs none

Ruby has no built-in static checker. Two ecosystems exist; neither is mandatory, and choosing "tests + RuboCop only" is a legitimate decision for small or short-lived code.

| Option | How signatures are written | Strengths | Costs |
|---|---|---|---|
| **RBS + Steep** | Separate `.rbs` files under `sig/` (the signature language ships with Ruby); inline-comment forms exist, verify their maturity | No runtime dependency; standard format that other tools and editors read; structural interface types | Signatures live away from the code and drift unless CI type-checks; checking is slower than Sorbet on large codebases; gem coverage via a community signature collection is uneven |
| **Sorbet + Tapioca** | Inline `sig { ... }` blocks in Ruby, per-file strictness sigils (`# typed: strict`) | Fast checker; gradual per-file adoption; optional runtime checks catch violations at boundaries the static checker cannot see; Tapioca generates signatures for gems and DSLs | Adds a runtime gem (`sorbet-runtime`) and DSL noise in source; nominal typing fits duck-typed code less naturally; generated RBI files need regeneration when gems or DSL usage change |
| **No static types** | YARD comments at most | Zero overhead, idiomatic for scripts and small services | Refactors rely entirely on tests; `nil` errors found at runtime |

Decision rule: introduce a checker when the codebase is large enough that a rename cannot be verified by reading (many contributors, long-lived domain code). Start at the domain core and public service interfaces, not controllers and glue. For a published gem, shipping `.rbs` signatures helps users of either ecosystem without forcing a runtime dependency on them. Whichever you choose, the checker must run in CI or the signatures become misleading documentation (R-033).

---

## 4. Concrete Production Code & Patterns

### 4.1 Project baseline: `Gemfile`, RuboCop, frozen installs

```ruby
# Gemfile
# frozen_string_literal: true

source "https://rubygems.org"

ruby file: ".ruby-version"

gem "zeitwerk", "~> 2.6"

group :development, :test do
  gem "rspec", "~> 3.13"
  gem "rubocop", "~> 1.60", require: false
  gem "rubocop-performance", require: false
  gem "rubocop-rspec", require: false
  gem "bundler-audit", require: false
end
```

The pessimistic operator `~> 2.6` allows `>= 2.6, < 3.0`; `~> 2.6.1` allows `>= 2.6.1, < 2.7`. Constrain direct dependencies loosely in the `Gemfile` and let `Gemfile.lock` pin exact versions.

```yaml
# .rubocop.yml
require:
  - rubocop-performance
  - rubocop-rspec

AllCops:
  NewCops: enable
  SuggestExtensions: false

Style/FrozenStringLiteralComment:
  Enabled: true
  EnforcedStyle: always

Lint/SuppressedException:
  Enabled: true

Metrics/MethodLength:
  Max: 25
```

The `Security/*` cops (`Eval`, `MarshalLoad`, `YAMLLoad`, `Open`) are on by default; never disable them globally. Newer RuboCop releases prefer a `plugins:` key over `require:` for extension gems; use whichever your installed version documents. Do not commit a large `.rubocop_todo.yml` and forget it: regenerate it periodically and ratchet it down.

CI installs with `bundle config set --local frozen true` so a `Gemfile.lock` that is out of sync with the `Gemfile` fails the build instead of being silently re-resolved, then runs `bundle exec rubocop --parallel`, the test suite, and `bundle exec bundle-audit check --update`.

### 4.2 Immutable value objects with `Data` and a domain error hierarchy

```ruby
# frozen_string_literal: true

module Billing
  class Error < StandardError; end

  class CurrencyMismatch < Error
    def initialize(left, right)
      super("currency mismatch: #{left} vs #{right}")
    end
  end

  class InvalidAmount < Error; end

  # Data instances are immutable: no setters are generated, and `with`
  # returns a modified copy. Equality is structural.
  Money = Data.define(:minor_units, :currency) do
    def initialize(minor_units:, currency:)
      raise InvalidAmount, "minor_units must be an Integer" unless minor_units.is_a?(Integer)
      raise InvalidAmount, "minor_units must be >= 0" if minor_units.negative?

      super(minor_units:, currency: String(currency).upcase.freeze)
    end

    def +(other)
      raise CurrencyMismatch.new(currency, other.currency) unless currency == other.currency

      with(minor_units: minor_units + other.minor_units)
    end

    def zero? = minor_units.zero?

    def to_s = format("%<major>d.%<minor>02d %<cur>s", major: minor_units / 100, minor: minor_units % 100, cur: currency)
  end
end

price = Billing::Money.new(minor_units: 1999, currency: "usd")
total = price + Billing::Money.new(minor_units: 501, currency: "USD")
total.to_s # => "25.00 USD"
```

`Data` freezes the instance, not what its members point to: a `Data` holding an `Array` still exposes a mutable array. Freeze or `dup.freeze` collection members in `initialize` when the value must be deeply immutable (and it must be, to be shareable across Ractors). Use integers of minor units or `BigDecimal` for money; `Float` cannot represent most decimal fractions exactly.

**`Data` vs `Struct` vs a class**

| Need | Use |
|---|---|
| Immutable value, structural equality, keyword or positional construction | `Data.define` |
| Mutable record, or needs `to_a` / `each` / index access | `Struct.new(..., keyword_init: true)` |
| Invariants spanning several fields plus behaviour and private state | A plain class with `attr_reader` and an explicit `==` / `hash` if used as a hash key |
| Arbitrary keys from external input | A `Hash`, validated and converted at the boundary; avoid `OpenStruct` (slow, and any key becomes a method) |

### 4.3 Pattern matching for structured input

`case/in` matches on structure and binds variables. It raises `NoMatchingPatternError` when no branch matches, which makes it exhaustive by default; add an `else` only when a fallback is truly intended.

```ruby
# frozen_string_literal: true

require "json"

module Webhooks
  class MalformedEvent < StandardError; end

  Command = Data.define(:action, :invoice_id, :amount_minor)

  module Router
    module_function

    def call(raw_body)
      event = JSON.parse(raw_body, symbolize_names: true)

      case event
      in { type: "invoice.paid", data: { id: String => id, amount_minor: Integer => amount } } if amount.positive?
        Command.new(action: :mark_paid, invoice_id: id, amount_minor: amount)
      in { type: "invoice.voided", data: { id: String => id } }
        Command.new(action: :void, invoice_id: id, amount_minor: nil)
      in { type: String }
        nil # known envelope, event type we do not handle
      end
    rescue JSON::ParserError, NoMatchingPatternError => e
      raise MalformedEvent, "unprocessable webhook payload: #{e.class}"
    end
  end
end
```

Other forms worth knowing: `value => { name: String => name }` (rightward assignment; raises on mismatch, useful as an assertion), `value in { role: "admin" }` (returns a boolean), the pin operator `in { id: ^expected_id }` to match against an existing variable, the find pattern `in [*, { primary: true } => primary, *]`, and alternatives `in Integer | Float`. Hash patterns match subsets: extra keys are ignored unless you add `**nil`. Custom classes participate by defining `deconstruct` (array patterns) and `deconstruct_keys` (hash patterns); `Data` and `Struct` define both.

### 4.4 Error handling: precise rescue, bounded retry, result values

```ruby
# frozen_string_literal: true

require "net/http"
require "openssl"
require "uri"

module Http
  class Error < StandardError; end
  class TransportError < Error; end
  class ServerError < Error; end

  RETRYABLE = [
    Net::OpenTimeout, Net::ReadTimeout, Errno::ECONNRESET, Errno::ECONNREFUSED, SocketError, ServerError
  ].freeze
  MAX_ATTEMPTS = 3
  BASE_DELAY_SECONDS = 0.2

  module_function

  # Idempotent GET with explicit timeouts and bounded, jittered retries.
  def get(url, open_timeout: 2, read_timeout: 5)
    uri = URI.parse(url)
    raise ArgumentError, "only http(s) URLs are allowed" unless uri.is_a?(URI::HTTP)

    attempts = 0
    begin
      attempts += 1
      response = Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == "https",
                                                     open_timeout:, read_timeout:) do |http|
        http.get(uri.request_uri)
      end
      raise ServerError, "upstream returned #{response.code}" if response.code.to_i >= 500

      response
    rescue *RETRYABLE => e
      if attempts < MAX_ATTEMPTS
        sleep((BASE_DELAY_SECONDS * (2**(attempts - 1))) + rand(0.0..0.1))
        retry
      end
      # `raise ... ` inside a rescue sets `cause` automatically, preserving the original backtrace
      raise TransportError, "GET #{uri.host} failed after #{attempts} attempts: #{e.class}"
    rescue OpenSSL::SSL::SSLError => e
      raise TransportError, "TLS failure talking to #{uri.host}: #{e.message}"
    end
  end
end
```

The timeout values are starting points: `open_timeout` covers connection establishment and should be short; `read_timeout` is per read, not a total deadline, so a slow-dripping response can exceed it in aggregate. Rules that keep rescue code honest:

- `rescue => e` rescues `StandardError`. `rescue Exception` also catches `Interrupt`, `SystemExit`, `NoMemoryError` and `SignalException`; it belongs only in a top-level supervisor that logs and re-raises.
- Avoid the modifier form `risky_call rescue nil`: it rescues every `StandardError`, including `NoMethodError` from a typo, and discards it.
- `ensure` runs on every exit path including `return` and `throw`; never `return` from inside `ensure`, because that silently discards an in-flight exception.
- Avoid `Timeout.timeout` around arbitrary code: it raises in the target thread at an arbitrary point and can interrupt `ensure` blocks or leave a connection half-used. Use the library's own timeout options (`Net::HTTP` timeouts, database statement timeouts) instead.
- Raise for unexpected failures; return a result value for expected domain outcomes the caller must branch on.

```ruby
# frozen_string_literal: true

Success = Data.define(:value) do
  def success? = true
end

Failure = Data.define(:code, :message) do
  def success? = false
end

def charge(invoice, gateway:)
  return Failure.new(code: :already_paid, message: "invoice #{invoice.id} is already paid") if invoice.paid?

  Success.new(value: gateway.charge(invoice.total))
end

case charge(invoice, gateway:)
in Success[value:] then record_payment(value)
in Failure[code: :already_paid] then nil
in Failure[code:, message:] then notify_operator(code, message)
end
```

### 4.5 Enumerables, laziness and streaming

```ruby
# frozen_string_literal: true

require "json"

orders = [
  { id: 1, status: "paid", total: 1200, tags: %w[web promo] },
  { id: 2, status: "void", total: 0, tags: [] },
  { id: 3, status: "paid", total: 800, tags: %w[web] }
]

orders.filter_map { |o| o[:id] if o[:status] == "paid" }   # => [1, 3]   (select + map in one pass)
orders.sum { |o| o[:total] }                               # => 2000
orders.flat_map { |o| o[:tags] }.tally                     # => {"web"=>2, "promo"=>1}
orders.group_by { |o| o[:status] }.transform_values(&:size) # => {"paid"=>2, "void"=>1}
orders.partition { |o| o[:total].positive? }               # => [[paid...], [void...]]
orders.to_h { |o| [o[:id], o] }                            # index by id
orders.each_with_object(Hash.new(0)) { |o, acc| acc[o[:status]] += o[:total] }
orders.min_by { |o| o[:total] }

# Streaming: constant memory regardless of file size. File.foreach yields one
# line at a time; `.lazy` stops each stage from materialising an array.
def import_events(path, batch_size: 500)
  File.foreach(path)
      .lazy
      .map(&:strip)
      .reject(&:empty?)
      .map { |line| JSON.parse(line, symbolize_names: true) }
      .select { |event| event[:type] == "order.created" }
      .each_slice(batch_size)
      .each { |batch| yield batch }
end
```

Use `lazy` when the source is large/unbounded or when you stop early (`first(n)`, `take_while`). For small in-memory arrays eager chains are faster, because each lazy stage adds enumerator overhead per element. `each_slice`, `each_cons`, `chunk_while` and `slice_when` replace most manual index arithmetic. `Hash.new(0)` is safe; `Hash.new([])` shares one array across all keys — use the block form `Hash.new { |h, k| h[k] = [] }`.

### 4.6 Bounded thread pool for I/O fan-out

```ruby
# frozen_string_literal: true

# Runs a block over items with at most `concurrency` threads.
# Results keep input order. The first exception is re-raised after all workers stop.
class BoundedPool
  def initialize(concurrency:)
    raise ArgumentError, "concurrency must be positive" unless concurrency.positive?

    @concurrency = concurrency
  end

  def map(items)
    jobs = Thread::Queue.new
    items.each_with_index { |item, index| jobs << [index, item] }
    jobs.close # pop returns nil once the queue is closed and drained

    results = Array.new(items.size)
    lock = Mutex.new
    first_error = nil

    workers = Array.new([@concurrency, items.size].min) do
      Thread.new do
        Thread.current.report_on_exception = false
        while (job = jobs.pop)
          index, item = job
          begin
            value = yield(item)
            lock.synchronize { results[index] = value }
          rescue StandardError => e
            lock.synchronize { first_error ||= e }
            jobs.clear
          end
        end
      end
    end

    workers.each(&:join)
    raise first_error if first_error

    results
  end
end

pool = BoundedPool.new(concurrency: 8)
statuses = pool.map(%w[https://a.internal/health https://b.internal/health]) do |url|
  Http.get(url).code
end
```

Size the pool from the scarcest downstream resource (database pool size, upstream rate limit), not from core count: these threads spend their time waiting. In applications, prefer `concurrent-ruby` (`Concurrent::FixedThreadPool`, `Concurrent::Promises`, `Concurrent::Map`) over hand-rolled pools; the version above shows the mechanism. When a producer can outrun consumers, use `Thread::SizedQueue` so `push` blocks at the limit instead of growing memory.

### 4.7 Metaprogramming discipline

```ruby
# frozen_string_literal: true

# Acceptable: a small, explicit macro that generates real methods.
module StatusPredicates
  def status_predicates(*statuses)
    statuses.each do |status|
      define_method(:"#{status}?") { self.status == status.to_s }
    end
  end
end

class Shipment
  extend StatusPredicates

  STATUSES = %w[pending shipped delivered].freeze
  status_predicates(*STATUSES)

  attr_reader :status

  def initialize(status)
    raise ArgumentError, "unknown status #{status.inspect}" unless STATUSES.include?(status)

    @status = status
  end
end
```

If you must proxy unknown messages with `method_missing`, define `respond_to_missing?` as well and call `super` for names you do not handle; otherwise `respond_to?`, delegation and verifying doubles all give wrong answers. For extending core classes, a refinement (`refine String do ... end`, activated per file with `using`) scopes the change instead of patching globally.

Decision order, cheapest first: plain method → module included explicitly → `define_method` macro → `Module#prepend` to wrap an existing method (prefer over alias chains) → refinement → global reopening of a core class (libraries: never; applications: only in one clearly named file). Every step down this list makes "where is this method defined?" harder to answer; `obj.method(:name).source_location` is the debugging tool when it happens.

### 4.8 Testing: RSpec and Minitest

Both are production-grade. Minitest ships with Ruby, is plain Ruby classes and assertions, and has less to learn. RSpec has a richer matcher/mocking DSL and a large ecosystem, at the cost of more DSL and more ways to over-structure a suite (deep `let` chains, shared examples that hide intent). Follow the convention of the project you are in; do not mix both in one codebase.

```ruby
# frozen_string_literal: true

# spec/billing/money_spec.rb
RSpec.describe Billing::Money do
  describe "#+" do
    it "adds amounts in the same currency" do
      sum = described_class.new(minor_units: 100, currency: "USD") +
            described_class.new(minor_units: 250, currency: "usd")

      expect(sum).to eq(described_class.new(minor_units: 350, currency: "USD"))
    end

    it "rejects mixed currencies" do
      usd = described_class.new(minor_units: 100, currency: "USD")
      eur = described_class.new(minor_units: 100, currency: "EUR")

      expect { usd + eur }.to raise_error(Billing::CurrencyMismatch, /USD vs EUR/)
    end
  end

  it "rejects negative amounts" do
    expect { described_class.new(minor_units: -1, currency: "USD") }
      .to raise_error(Billing::InvalidAmount)
  end
end
```

Test hygiene: use verifying doubles (`instance_double(PaymentGateway, charge: "rcpt_1")`), which fail when the real class lacks the stubbed method or its arity differs, so tests break when a collaborator's interface changes; run in random order (`config.order = :random` / Minitest's default) so inter-test coupling surfaces; block real network access with WebMock and stub at the HTTP boundary rather than mocking your own classes (R-090); control time with a clock argument or a time-travel helper rather than `sleep`; keep `let!` and `before(:all)` rare because shared setup hides what each example depends on.

### 4.9 Packaging a gem

```ruby
# frozen_string_literal: true

# acme_billing.gemspec
require_relative "lib/acme_billing/version"

Gem::Specification.new do |spec|
  spec.name = "acme_billing"
  spec.version = AcmeBilling::VERSION
  spec.summary = "Money and invoice value objects"
  spec.authors = ["Acme Platform Team"]
  spec.license = "MIT"
  spec.required_ruby_version = ">= 3.2"

  spec.files = Dir["lib/**/*.rb", "sig/**/*.rbs", "LICENSE.txt", "README.md"]
  spec.require_paths = ["lib"]

  spec.metadata["rubygems_mfa_required"] = "true"

  spec.add_dependency "zeitwerk", "~> 2.6"
end
```

Gem rules: list files explicitly (never ship `spec/`, credentials or the whole git tree); set `required_ruby_version` to what CI actually tests; require MFA for pushes and prefer CI-based trusted publishing over long-lived API keys; keep runtime dependencies minimal and loosely constrained (`~> 2.6`, not `= 2.6.3`), since your constraints become every consumer's resolution problem; do not commit a lockfile policy that hides breakage — test against the lowest and newest supported dependency versions in CI. Follow file naming that matches constant naming (`lib/acme_billing/money.rb` defines `AcmeBilling::Money`) so Zeitwerk can autoload it.

---

## 5. Security & Performance Considerations

### 5.1 Dangerous sinks and their replacements

| Sink | Why it is dangerous | Replacement |
|---|---|---|
| `eval`, `instance_eval(string)`, `class_eval(string)`, `binding.eval` | Executes arbitrary Ruby | Block forms with no string input; a lookup table of lambdas |
| `obj.send(params[:m])` | Calls any method including private ones (`system`, `exit!`, `instance_variable_set`) | Allowlist then `public_send`: `ALLOWED.include?(name) or raise` |
| `Object.const_get(input)` / `constantize` | Instantiates arbitrary classes | A frozen hash mapping strings to classes |
| `Marshal.load(untrusted)` | Deserialization can instantiate arbitrary objects and reach gadget chains leading to code execution | JSON with explicit construction of value objects (R-081) |
| `YAML.unsafe_load`, or `YAML.load` on old Psych versions where it was unsafe by default | Arbitrary object instantiation | `YAML.safe_load(text, permitted_classes: [Date], aliases: false)`; `YAML.safe_load_file` |
| `` `cmd #{x}` ``, `system("cmd #{x}")`, `%x()`, `exec(string)` | A single string is passed through the shell; metacharacters in `x` run commands | Multi-argument form: `system("convert", input, "-resize", size, output, exception: true)` or `Open3.capture3` with separate args |
| `Kernel#open(name)` / `IO.read(name)` with untrusted name | A leading pipe character makes Ruby spawn a subprocess | `File.open` / `File.read`; for URLs an HTTP client with scheme and host validation |
| `File.join(base, user_path)` | `..` segments escape the base directory | `File.expand_path` then verify the result starts with the base plus separator |
| `/^admin$/` used for validation | `^` and `$` match at line boundaries, so `"x\nadmin"` passes | `\A` and `\z` |
| Backtracking-heavy regex on user input | Catastrophic backtracking stalls the thread | Set `Regexp.timeout` where available; simplify nested quantifiers; cap input length |
| `rand`, `Random.new` for tokens | Predictable PRNG | `SecureRandom.hex(32)` / `SecureRandom.urlsafe_base64` (R-082) |
| `token == expected` for secrets | Early-exit comparison leaks timing | `OpenSSL.secure_compare(a, b)` or `Rack::Utils.secure_compare` |
| `Model.new(params)` style hash-to-object assignment | Mass assignment sets attributes the user was never meant to control (`admin`, `tenant_id`) | Explicit keyword construction from an allowlisted subset; in Rails, strong parameters |

Even with multi-argument `system`, an argument beginning with `-` can be interpreted as an option by the target program; pass `--` before user-supplied positional arguments where the program supports it, and validate formats (for example `size.match?(/\A\d{1,4}x\d{1,4}\z/)`). SQL built by string interpolation is injectable in every Ruby database library; always use bind parameters (R-061).

### 5.2 Supply chain

- Commit `Gemfile.lock` for applications and install with `frozen` (or `deployment`) so CI/production cannot silently resolve different versions (R-117).
- Run `bundle-audit check --update` (or an equivalent scanner) in CI (R-120). Review new transitive gems in lockfile diffs.
- Use a single `source`. With multiple sources, scope gems explicitly with `source "..." do ... end` blocks so a public gem cannot shadow a private name (dependency confusion).
- Gems can run arbitrary code at install time (native extension build scripts) and at `require` time; treat adding a gem as adding code with full process privileges.

### 5.3 Performance and memory

- **Measure first.** `benchmark-ips` for micro-comparisons, `stackprof` or `vernier` for CPU sampling, `memory_profiler` for allocation counts. Allocation volume is the dominant cost in most Ruby hot paths because it drives GC work.
- **JIT.** CRuby includes a JIT compiler (YJIT, with newer JITs appearing in later releases). Whether it is enabled by default, the flag or environment variable that enables it, and its memory ceiling vary by release — verify for your version. It trades extra memory for speed and helps most on long-running, method-call-heavy code such as web applications; short scripts see little benefit. Confirm with your own latency and RSS measurements rather than assuming.
- **Reduce allocations in hot paths**: frozen string literals; `filter_map`/`each_with_object` instead of chained `map.select`; `each` instead of building arrays you immediately discard; symbols or frozen constants for hash keys; `String#<<` into one buffer rather than `+=` in a loop (each `+=` copies the whole string).
- **Stream, do not slurp**: `File.foreach`, `IO.copy_stream`, `CSV.foreach`, database batch iteration. `File.read` / `readlines` of an arbitrary-size file is an out-of-memory incident waiting for a large input.
- **Memory growth in threaded servers on glibc** is frequently allocator fragmentation across per-thread arenas rather than a Ruby leak. Common mitigations are linking jemalloc or limiting arenas (`MALLOC_ARENA_MAX=2`); validate with RSS graphs before and after.
- **Fork-based servers**: load the application before forking so workers share memory pages copy-on-write; mutation after fork (including GC bookkeeping) un-shares pages over time.
- **Caches need bounds.** A `Hash` constant used as a memo grows forever; use an LRU with a max size or an external cache with TTL.
- **Memoization and `nil`/`false`**: `@x ||= compute` recomputes every call when the result is falsy; use `return @x if defined?(@x)`.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `rescue Exception` or bare `rescue` that logs nothing | Swallows signals and exits; hides real bugs | Rescue specific `StandardError` subclasses, log once, re-raise or convert to a domain error |
| `hash[:key]` for required data | `nil` surfaces far from the cause | `hash.fetch(:key)` or pattern match with a required key |
| `obj.send(user_input)` / `constantize(user_input)` | Arbitrary method call or class instantiation | Frozen allowlist + `public_send` / lookup hash |
| `YAML.unsafe_load` / `Marshal.load` on external data | Object injection | `YAML.safe_load` with `permitted_classes`, or JSON |
| Threads for CPU-bound work on CRuby | No speed-up, extra contention | Processes, or Ractors after verifying dependency safety |
| `@count += 1` / `@memo ||= ...` shared across threads without a lock | Lost updates, duplicate initialisation | `Mutex#synchronize`, `Concurrent::AtomicFixnum`, `Concurrent::Map#compute_if_absent` |
| Unbounded `Thread.new` per item | Thread explosion, exhausted DB pool | Bounded pool sized to the downstream limit |
| `Timeout.timeout` around I/O or DB calls | Interrupts at arbitrary points, corrupts connection state | Library-level timeouts |
| `method_missing` without `respond_to_missing?` | `respond_to?` lies; delegation and mocks break | Define both, or generate methods with `define_method` |
| Reopening `String`/`Hash`/`Object` in a library | Collides with other gems and future Ruby methods | Refinements or a namespaced helper module |
| Mutable constants (`DEFAULTS = {}`) | One caller's mutation changes behaviour globally | `.freeze` (deep-freeze nested structures) |
| `Hash.new([])` / mutable default arguments shared by reference | Every key shares one array | `Hash.new { |h, k| h[k] = [] }` |
| `File.read` / `.to_a` on unbounded input | Memory exhaustion | `File.foreach`, `lazy`, batching |
| `and`/`or`/`not` used as `&&`/`||`/`!` | Much lower precedence changes meaning (`x = a or b` assigns `a`) | `&&`, `||`, `!`; reserve `and`/`or` for control flow if at all |
| Class variables (`@@x`) | Shared across the whole inheritance tree | Class-level instance variables with explicit accessors |
| Uncommitted or unfrozen lockfile in an app | CI and production resolve different gems | Commit `Gemfile.lock`; `bundle config set frozen true` |

---

## 7. Verification Checklist

- [ ] Every Ruby file starts with `# frozen_string_literal: true` (enforced by `Style/FrozenStringLiteralComment`).
- [ ] `bundle exec rubocop` passes with security cops (`Security/Eval`, `Security/MarshalLoad`, `Security/YAMLLoad`, `Security/Open`) enabled and no blanket disables.
- [ ] `Gemfile.lock` is committed (applications) and CI installs with `frozen` set; `bundle-audit check --update` reports no unpatched advisories.
- [ ] No `eval` on strings, `Marshal.load`, `YAML.unsafe_load`, single-string `system`/backticks with interpolation, or `send`/`constantize` on external input; each remaining dynamic dispatch has an allowlist.
- [ ] Validation regexes use `\A...\z`; secret comparisons use a constant-time compare; tokens come from `SecureRandom`.
- [ ] No `rescue Exception` and no modifier `rescue nil`; every rescue names specific classes and either handles, converts with context, or re-raises.
- [ ] Every outbound network call sets connect and read timeouts; retries are bounded with backoff and jitter and only wrap idempotent operations.
- [ ] Thread pools and queues are bounded; shared mutable state is guarded by a `Mutex` or a `concurrent-ruby` primitive.
- [ ] Values crossing module boundaries are `Data`/`Struct`/class instances, not ad-hoc hashes; constants are frozen.
- [ ] Unbounded inputs are streamed (`File.foreach`, `lazy`, batches) rather than fully loaded.
- [ ] Any `method_missing` has a matching `respond_to_missing?` and calls `super` for unknown names.
- [ ] If a type checker is adopted, `steep check` or `srb tc` runs in CI; if not, that decision is recorded.
- [ ] The test suite runs in random order with real network access blocked, and uses verifying doubles for collaborators.
- [ ] Gems: `required_ruby_version` set, explicit `files`, `rubygems_mfa_required` metadata, CI matrix covers all supported Ruby versions.

<!-- devskill:eof path=languages/ruby.md read-check=a275d8 -->
