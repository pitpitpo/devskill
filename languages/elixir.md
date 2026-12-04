# 💧 Elixir Production Standard (`elixir.md`)

> **Capability Focus**: Elixir on the BEAM (isolated processes, pattern matching, immutable data, tagged-tuple error handling with `with`, OTP behaviours and supervision trees, typespecs and the gradual type system, ExUnit)  
> **Version Policy**: Evergreen guide — resolve Elixir and Erlang/OTP versions from `mix.exs`, `.tool-versions` and `mix.lock`, or verify the current supported Elixir/OTP pairing before pinning (`R-281`, `R-282`). Version numbers below are illustrative.  
> **Tooling Stack**: Mix, Hex, `mix format`, Credo, Dialyzer (via `dialyxir`), ExUnit, Mox, StreamData, `mix_audit`, Observer / `:recon`  
> **Classification**: Concurrent Backends, Real-Time Systems, Data Pipelines, Long-Running Stateful Services  
> **Applicability**: Backend Engineers, Phoenix Engineers, Platform Engineers  
> **Governing Rules**: **R-039**, **R-044**, **R-046**, **R-047**, **R-055**, **R-081**, **R-086**, **R-090**  
> **Prerequisites**: Functional programming basics (recursion, higher-order functions), message-passing concurrency, basic Erlang/OTP vocabulary  

---

## 1. Title, Metadata & Scope

Elixir compiles to bytecode for the BEAM, the Erlang virtual machine. Its production value comes from the runtime: cheap isolated processes, preemptive scheduling, and supervision. Its production failures come from misusing that runtime or importing habits from object-oriented languages:

1. **Processes used for code organisation**: wrapping stateless logic in a GenServer creates a single-process bottleneck and a failure point where a module of functions would do.
2. **Unbounded mailboxes**: producers `cast` faster than a process can handle; memory grows until the node is killed.
3. **"Let it crash" misapplied**: crashing on expected input errors, or letting a persistently failing dependency exhaust a supervisor's restart budget and take the application down.
4. **Unsupervised or unlinked work**: bare `spawn` and `Task.start` for work whose failure nobody observes.
5. **Atom table exhaustion and unsafe deserialization**: `String.to_atom/1` or `:erlang.binary_to_term/1` on external input.
6. **Defensive, non-assertive code**: `map[:key]` and catch-all clauses that turn a clear `MatchError` at the fault into a `nil` three calls later.

This standard covers the language and OTP. Pair with [`../frameworks/backend/phoenix.md`](../frameworks/backend/phoenix.md) for Phoenix, Ecto and LiveView.

---

## 2. Core Philosophy & Golden Rules

> **"Model data with immutable structs and pure functions; reach for a process only for state, concurrency or isolation; supervise every process; return tagged tuples for expected failures and crash on the unexpected."**

1. **Functions first, processes second.** A process is a runtime concern (state that outlives a call, concurrency, fault isolation, serialised access to a resource), never a way to group code.
2. **Expected failures are values; unexpected failures are crashes.** Return `{:ok, value}` / `{:error, reason}` for outcomes the caller should handle (validation, not found, upstream 4xx). Do not rescue bugs or broken invariants: let the process die and its supervisor restart it into a known-good state (R-055).
3. **Be assertive.** Match on the shape you require (`%{id: id} = user`, `map.key`, `Map.fetch!/2`). A crash at the point of the wrong assumption is the diagnostic.
4. **Every process has a supervisor and a restart policy chosen on purpose.** No bare `spawn`; tasks start under a `Task.Supervisor`.
5. **Bound everything**: mailboxes (prefer `call` for backpressure), `max_concurrency`, timeouts on every `call`/`await`, ETS table size, restart intensity (R-044).
6. **Never create atoms, code or terms from untrusted input.**
7. **A GenServer's public API is functions on its module.** Callers never send raw messages or call `GenServer.call(SomeName, ...)` from scattered places.
8. **Tests are `async: true` by default**; anything preventing that (global names, shared ETS, application env mutation) is a design smell to isolate.

---

## 3. Architecture & Process Model (diagram)

```text
                          BEAM node (one OS process)
 ┌───────────────────────────────────────────────────────────────────────┐
 │ Schedulers: one per core by default; each runs processes for a budget │
 │ of reductions, then preempts — no process can monopolise a core       │
 │                                                                       │
 │  MyApp.Supervisor (rest_for_one)                                      │
 │   ├─ Registry (MyApp.CartRegistry)                                    │
 │   ├─ DynamicSupervisor (MyApp.CartSupervisor)                         │
 │   │    ├─ Cart.Server "cart-1"   own heap, own mailbox, own GC        │
 │   │    └─ Cart.Server "cart-2"                                        │
 │   ├─ Task.Supervisor (MyApp.TaskSupervisor) ── short-lived tasks      │
 │   └─ RateLimiter (GenServer) ── owns ──► ETS table (shared reads)     │
 │                                                                       │
 │  link: bidirectional, crash propagates (supervision)                  │
 │  monitor: one-way, delivers a :DOWN message (observation)             │
 └───────────────────────────────────────────────────────────────────────┘
```

Mechanisms that drive design decisions:

- **Isolation**: each process has a private heap and is garbage-collected independently, so there are no stop-the-world pauses across the node and a crash cannot corrupt another process's memory.
- **Messages are copied** between heaps. Exception: binaries larger than 64 bytes live in a shared reference-counted area and only a reference is copied. Sending a large map to many processes copies it each time.
- **A process handles one message at a time.** A GenServer is therefore a serialisation point: correct for protecting state, a bottleneck if every request must pass through it.
- **Mailboxes are unbounded.** Nothing stops senders from enqueueing faster than the receiver dequeues.
- **Preemption is by reduction count**, so CPU-bound Elixir code does not starve other processes; long-running NIFs can, unless they run on dirty schedulers.

### 3.1 Which abstraction?

| Need | Use | Not |
|---|---|---|
| Transform data, business rules | Plain module + functions | A GenServer "service" |
| Run one thing concurrently and await it | `Task.async` / `Task.await` (linked to caller) | Bare `spawn` |
| Fan out over a collection with a concurrency cap | `Task.async_stream` / `Task.Supervisor.async_stream_nolink` | `Enum.map(&Task.async/1)` unbounded |
| Fire-and-forget side effect that must not crash the caller | `Task.Supervisor.start_child` | `Task.start` (unsupervised) |
| Work that must survive restarts/deploys or be retried | A persistent job queue (Oban) | Any in-memory task |
| State with rules, timers, or a resource handle | `GenServer` | `Agent` beyond trivial get/update |
| One process per entity, found by key | `DynamicSupervisor` + `Registry` | Dynamic atom names |
| Read-heavy shared data, many readers | ETS (`read_concurrency: true`) | Funnelling reads through one GenServer |
| Rarely-changing global config/lookup | `:persistent_term` (updates are expensive: they trigger a global GC pass) | ETS or a process for hot reads of constants |
| Demand-driven pipelines with backpressure | GenStage / Broadway / Flow | Chains of `cast` between GenServers |
| Explicit state machine with timeouts | `:gen_statem` | A GenServer full of status flags |

### 3.2 Supervision strategy and restart values

| Strategy | Behaviour | Use when |
|---|---|---|
| `:one_for_one` | Only the crashed child restarts | Children are independent |
| `:rest_for_one` | The crashed child and all children started after it restart | Later children depend on earlier ones (a Registry before the processes registered in it) |
| `:one_for_all` | All children restart | Children are mutually dependent and cannot run inconsistently |

`restart: :permanent` (default) always restarts; `:transient` restarts only after abnormal exit (use for processes that legitimately finish); `:temporary` never restarts. A supervisor allows a limited restart intensity (by default 3 restarts within 5 seconds); beyond it the supervisor itself exits and the failure escalates upward — ultimately stopping the application. That is the intended design for bugs, and the reason not to model a flaky external dependency as "crash and restart" (§4.4).

### 3.3 Types: typespecs, Dialyzer and the gradual type system

- **Typespecs** (`@type`, `@spec`, `@callback`) are documentation checked by tools, not by the compiler's code generation. Write them on public functions and behaviours.
- **Dialyzer** analyses BEAM files using success typing: it reports only code it can show will fail or contradicts a spec. Consequences: a clean run is not proof of type safety, messages can be hard to read, and the first run builds a cache (PLT) that should be cached in CI. Worth running on libraries and long-lived services; some teams reasonably skip it on small apps.
- **Gradual set-theoretic types** are being introduced into the Elixir compiler incrementally. Recent compilers already infer types from patterns, guards and function bodies and emit warnings for provable mismatches with no annotations required; type signatures written by developers are a later stage of that roadmap. What the compiler checks therefore depends on your Elixir version — verify the release notes, compile with `--warnings-as-errors`, and keep typespecs until the official guidance replaces them.

---

## 4. Concrete Production Code & Patterns

### 4.1 Project baseline (`mix.exs`)

```elixir
defmodule MyApp.MixProject do
  use Mix.Project

  def project do
    [
      app: :my_app,
      version: "0.1.0",
      elixir: "~> 1.17",
      elixirc_paths: elixirc_paths(Mix.env()),
      start_permanent: Mix.env() == :prod,
      deps: deps(),
      aliases: aliases(),
      dialyzer: [plt_local_path: "priv/plts", flags: [:error_handling, :unmatched_returns]]
    ]
  end

  def application do
    [mod: {MyApp.Application, []}, extra_applications: [:logger]]
  end

  defp elixirc_paths(:test), do: ["lib", "test/support"]
  defp elixirc_paths(_env), do: ["lib"]

  defp deps do
    [
      {:credo, "~> 1.7", only: [:dev, :test], runtime: false},
      {:dialyxir, "~> 1.4", only: [:dev, :test], runtime: false},
      {:mix_audit, "~> 2.1", only: [:dev, :test], runtime: false},
      {:mox, "~> 1.1", only: :test},
      {:stream_data, "~> 1.0", only: [:dev, :test]}
    ]
  end

  defp aliases do
    [
      ci: [
        "format --check-formatted",
        "deps.unlock --check-unused",
        "compile --warnings-as-errors",
        "credo --strict",
        "deps.audit",
        "hex.audit",
        "test --warnings-as-errors"
      ]
    ]
  end
end
```

Commit `mix.lock`. `mix deps.audit` (from `mix_audit`) checks dependencies against security advisories; `mix hex.audit` reports retired packages. Run `mix dialyzer` as a separate cached CI job. Read configuration that varies per environment in `config/runtime.exs`; `Application.compile_env/3` is for values deliberately fixed at compile time (a release validates at boot that such values have not changed since compilation and refuses to start if they have).

### 4.2 Structs, pattern matching, guards and `with`

```elixir
defmodule MyApp.Billing.Money do
  @moduledoc "Immutable money value in integer minor units."

  @enforce_keys [:minor_units, :currency]
  defstruct [:minor_units, :currency]

  @type currency :: :usd | :eur | :gbp
  @type t :: %__MODULE__{minor_units: non_neg_integer(), currency: currency()}

  @currencies %{"USD" => :usd, "EUR" => :eur, "GBP" => :gbp}

  @spec new(integer(), String.t()) :: {:ok, t()} | {:error, :invalid_amount | :unknown_currency}
  def new(minor_units, currency) when is_integer(minor_units) and minor_units >= 0 and is_binary(currency) do
    # Lookup in a compile-time map: external strings never become new atoms.
    case Map.fetch(@currencies, String.upcase(currency)) do
      {:ok, code} -> {:ok, %__MODULE__{minor_units: minor_units, currency: code}}
      :error -> {:error, :unknown_currency}
    end
  end

  def new(_minor_units, _currency), do: {:error, :invalid_amount}

  @spec add(t(), t()) :: {:ok, t()} | {:error, :currency_mismatch}
  def add(%__MODULE__{currency: cur} = a, %__MODULE__{currency: cur} = b) do
    {:ok, %{a | minor_units: a.minor_units + b.minor_units}}
  end

  def add(%__MODULE__{}, %__MODULE__{}), do: {:error, :currency_mismatch}
end

defmodule MyApp.Checkout do
  alias MyApp.Billing.Money

  @type error :: :invalid_amount | :unknown_currency | :cart_not_found | :empty_cart | {:gateway, term()}

  @spec pay(map()) :: {:ok, %{charge_id: String.t(), total: Money.t()}} | {:error, error()}
  def pay(%{"cart_id" => cart_id, "amount_minor" => amount, "currency" => currency, "token" => token}) do
    with {:ok, total} <- Money.new(amount, currency),
         {:ok, cart} <- fetch_cart(cart_id),
         :ok <- ensure_not_empty(cart),
         {:ok, charge_id} <- charge(total, token) do
      {:ok, %{charge_id: charge_id, total: total}}
    end
  end

  def pay(_params), do: {:error, :invalid_amount}

  defp fetch_cart(cart_id) do
    case MyApp.Carts.get(cart_id) do
      nil -> {:error, :cart_not_found}
      cart -> {:ok, cart}
    end
  end

  defp ensure_not_empty(%{items: items}) when map_size(items) > 0, do: :ok
  defp ensure_not_empty(_cart), do: {:error, :empty_cart}

  # Normalise the foreign error shape here so `with` needs no `else` block.
  defp charge(%Money{} = total, token) do
    case gateway().charge(total.minor_units, token) do
      {:ok, charge_id} -> {:ok, charge_id}
      {:error, reason} -> {:error, {:gateway, reason}}
    end
  end

  defp gateway, do: Application.get_env(:my_app, :payment_gateway, MyApp.Payments.HttpGateway)
end
```

Rules shown above:

- **`with` without `else`** passes the first non-matching value through unchanged. Make every step return `{:ok, _}` / `{:error, reason}` with a distinct reason (wrap in a private function) rather than writing an `else` that must guess which step produced which error.
- **The pin and repeated variables**: `add/2` binds `cur` twice in the head, which matches only when both currencies are equal. `^existing` pins a value in a match instead of rebinding.
- **`%{a | key: value}`** updates only existing keys and raises `KeyError` for unknown ones — assertive by design. `Map.put/3` adds keys silently.
- **`@enforce_keys`** makes constructing a struct without required fields a compile-time error.
- **Bang functions** (`Map.fetch!/2`, `File.read!/1`) raise instead of returning tuples; use them when failure means a bug or misconfiguration, not for user input.
- **Exceptions** (`raise`, `defexception`) are for unexpected conditions. `try/rescue` is rarely needed; its legitimate uses are wrapping a third-party library that raises for expected conditions and guaranteeing cleanup with `after`. Never use exceptions for control flow.

### 4.3 Supervision tree

```elixir
defmodule MyApp.Application do
  @moduledoc false
  use Application

  @impl true
  def start(_type, _args) do
    children = [
      {Registry, keys: :unique, name: MyApp.CartRegistry},
      {DynamicSupervisor, name: MyApp.CartSupervisor, strategy: :one_for_one},
      {Task.Supervisor, name: MyApp.TaskSupervisor},
      MyApp.RateLimiter
    ]

    # rest_for_one: if the Registry dies, everything registered in it is restarted too.
    Supervisor.start_link(children, strategy: :rest_for_one, name: MyApp.Supervisor)
  end
end
```

### 4.4 GenServer per entity with Registry, idle shutdown and `handle_continue`

```elixir
defmodule MyApp.Cart.Server do
  @moduledoc "One process per active cart. State is a cache of persisted data, rebuilt on restart."
  use GenServer, restart: :transient

  @idle_timeout :timer.minutes(15)
  @call_timeout 5_000

  # ---- Public API (the only way callers interact with this process) ----

  def start_link(cart_id) when is_binary(cart_id) do
    GenServer.start_link(__MODULE__, cart_id, name: via(cart_id))
  end

  @spec add_item(String.t(), String.t(), pos_integer()) :: {:ok, map()} | {:error, term()}
  def add_item(cart_id, sku, qty) when is_binary(sku) and is_integer(qty) and qty > 0 do
    with {:ok, pid} <- ensure_started(cart_id) do
      GenServer.call(pid, {:add_item, sku, qty}, @call_timeout)
    end
  end

  defp ensure_started(cart_id) do
    case DynamicSupervisor.start_child(MyApp.CartSupervisor, {__MODULE__, cart_id}) do
      {:ok, pid} -> {:ok, pid}
      {:error, {:already_started, pid}} -> {:ok, pid}
      {:error, reason} -> {:error, reason}
    end
  end

  defp via(cart_id), do: {:via, Registry, {MyApp.CartRegistry, cart_id}}

  # ---- Callbacks ----

  @impl true
  def init(cart_id) do
    # Return immediately so the supervisor is not blocked; load state in handle_continue,
    # which is guaranteed to run before any message is processed.
    {:ok, %{id: cart_id, items: %{}}, {:continue, :load}}
  end

  @impl true
  def handle_continue(:load, state) do
    items = MyApp.Carts.load_items(state.id)
    {:noreply, %{state | items: items}, @idle_timeout}
  end

  @impl true
  def handle_call({:add_item, sku, qty}, _from, state) do
    items = Map.update(state.items, sku, qty, &(&1 + qty))
    :ok = MyApp.Carts.persist_items(state.id, items)
    {:reply, {:ok, items}, %{state | items: items}, @idle_timeout}
  end

  @impl true
  def handle_info(:timeout, state) do
    # No message for @idle_timeout: stop normally. :transient means no restart.
    {:stop, :normal, state}
  end

  def handle_info(_unexpected, state), do: {:noreply, state, @idle_timeout}
end
```

Points that are easy to get wrong:

- **`GenServer.call` has a 5-second default timeout.** On timeout the *caller* exits; the server keeps working and may still apply the change. Design calls to be safe to repeat, and keep slow I/O out of `handle_call` when many callers share the process (reply later with `GenServer.reply/2`, or do the work in the caller).
- **`call` gives backpressure, `cast` does not.** A caller waiting for a reply cannot outrun the server. Use `cast` only when losing the message is acceptable and the sender rate is bounded.
- **State must be reconstructible.** After a crash the process restarts with `init/1` state only. Keep authoritative data in the database (or accept the loss explicitly); do not rely on `terminate/2`, which is not invoked on brutal kills or when the node goes down.
- **Idle stop race**: a call can arrive as the process stops and exit with `:noproc`. For user-facing paths either retry once after `ensure_started/1` or accept the rare error.
- **Always include a catch-all `handle_info/2`** in processes that may receive stray messages (monitors, late replies); an unmatched message otherwise crashes the server.

**Let it crash, applied properly**

| Situation | Correct response |
|---|---|
| Invalid user input, record not found, business rule violated | Return `{:error, reason}`; the process stays up |
| Impossible state, failed pattern match on internal data, broken invariant | Crash; supervisor restarts from clean state |
| External dependency down or slow | Do **not** crash-loop: time out, return an error, retry with backoff (`Process.send_after/3`) or open a circuit breaker; a restart cannot fix someone else's outage and will exhaust restart intensity |
| Dependency needed at boot | Start in a degraded state and connect in `handle_continue`/a retry loop instead of failing `init/1`, so one unavailable service does not prevent the node from booting |
| Poison message that crashes the handler every time | Restarting replays nothing by itself, but a durable queue will redeliver: cap attempts and dead-letter |

### 4.5 ETS for shared reads/counters, owned by a GenServer

```elixir
defmodule MyApp.RateLimiter do
  @moduledoc "Fixed-window counter per key. Callers hit ETS directly; the GenServer only owns and sweeps the table."
  use GenServer

  @table __MODULE__
  @sweep_interval :timer.seconds(30)

  def start_link(opts), do: GenServer.start_link(__MODULE__, opts, name: __MODULE__)

  @spec allow?(term(), pos_integer(), pos_integer()) :: boolean()
  def allow?(key, limit, window_ms) when is_integer(limit) and limit > 0 and is_integer(window_ms) and window_ms > 0 do
    now = System.system_time(:millisecond)
    window = div(now, window_ms)
    expires_at = (window + 1) * window_ms
    # Atomic increment; inserts the default row {id, 0, expires_at} first if the key is absent.
    count = :ets.update_counter(@table, {key, window}, {2, 1}, {{key, window}, 0, expires_at})
    count <= limit
  end

  @impl true
  def init(_opts) do
    :ets.new(@table, [:named_table, :public, :set, write_concurrency: true])
    schedule_sweep()
    {:ok, %{}}
  end

  @impl true
  def handle_info(:sweep, state) do
    now = System.system_time(:millisecond)
    # Delete rows whose third element (expires_at) is in the past.
    :ets.select_delete(@table, [{{:_, :_, :"$1"}, [{:<, :"$1", now}], [true]}])
    schedule_sweep()
    {:noreply, state}
  end

  defp schedule_sweep, do: Process.send_after(self(), :sweep, @sweep_interval)
end
```

ETS facts: a table is destroyed when its owner process dies (so the owner should do almost nothing that can crash); reads and writes copy terms between the table and the process heap, so storing very large terms and reading them frequently is expensive; tables are not garbage-collected and grow until you delete rows — every table needs an eviction path like the sweep above; `:public` named tables are node-local, so this limiter counts per node, not cluster-wide.

### 4.6 Bounded concurrent work with supervised tasks

```elixir
defmodule MyApp.HealthProbe do
  require Logger

  @spec check_all([String.t()]) :: %{ok: [String.t()], failed: [String.t()]}
  def check_all(urls) do
    MyApp.TaskSupervisor
    |> Task.Supervisor.async_stream_nolink(urls, &probe/1,
      max_concurrency: 8,
      timeout: 5_000,
      on_timeout: :kill_task,
      zip_input_on_exit: true
    )
    |> Enum.reduce(%{ok: [], failed: []}, fn
      {:ok, {:ok, url}}, acc ->
        %{acc | ok: [url | acc.ok]}

      {:ok, {:error, url}}, acc ->
        %{acc | failed: [url | acc.failed]}

      {:exit, {url, reason}}, acc ->
        Logger.warning("health probe exited", url: url, reason: inspect(reason))
        %{acc | failed: [url | acc.failed]}
    end)
  end

  defp probe(url) do
    case MyApp.HttpClient.get(url, receive_timeout: 3_000) do
      {:ok, %{status: status}} when status in 200..299 -> {:ok, url}
      _other -> {:error, url}
    end
  end
end
```

`max_concurrency` should come from the downstream limit (connection pool size, upstream rate limit); the default is the number of schedulers, which suits CPU work, not I/O. `async_stream_nolink` isolates the caller from task crashes and reports them as `{:exit, reason}`; `zip_input_on_exit: true` (available on recent Elixir) pairs the reason with the input that failed — without it, match `{:exit, reason}`. Plain `Task.async_stream` links tasks to the caller: one crash takes the caller down, which is correct only when partial results are useless. `Task.await/2` also defaults to 5 seconds and exits the caller on timeout.

### 4.7 Testing: ExUnit, `async`, supervised processes and Mox

```elixir
# lib/my_app/payments/gateway.ex — the behaviour is the seam
defmodule MyApp.Payments.Gateway do
  @callback charge(amount_minor :: pos_integer(), token :: String.t()) ::
              {:ok, charge_id :: String.t()} | {:error, term()}
end
```

```elixir
# test/test_helper.exs
Mox.defmock(MyApp.Payments.GatewayMock, for: MyApp.Payments.Gateway)
Application.put_env(:my_app, :payment_gateway, MyApp.Payments.GatewayMock)
ExUnit.start()
```

```elixir
defmodule MyApp.Billing.MoneyTest do
  use ExUnit.Case, async: true
  use ExUnitProperties

  alias MyApp.Billing.Money

  test "rejects unknown currencies without creating atoms" do
    assert {:error, :unknown_currency} = Money.new(100, "ZZZ")
  end

  test "refuses to add different currencies" do
    {:ok, usd} = Money.new(100, "USD")
    {:ok, eur} = Money.new(100, "EUR")

    assert {:error, :currency_mismatch} = Money.add(usd, eur)
  end

  property "addition is commutative within a currency" do
    check all a <- integer(0..1_000_000), b <- integer(0..1_000_000) do
      {:ok, x} = Money.new(a, "USD")
      {:ok, y} = Money.new(b, "USD")

      assert Money.add(x, y) == Money.add(y, x)
    end
  end
end

defmodule MyApp.RateLimiterTest do
  # Not async: the limiter uses a named ETS table shared by the whole node.
  use ExUnit.Case, async: false

  setup do
    # Started under the test supervisor; stopped (and its table deleted) before the next test.
    start_supervised!(MyApp.RateLimiter)
    :ok
  end

  test "allows up to the limit within a window" do
    key = {:login, System.unique_integer()}

    assert Enum.map(1..4, fn _ -> MyApp.RateLimiter.allow?(key, 3, 60_000) end) ==
             [true, true, true, false]
  end
end

defmodule MyApp.GatewayContractTest do
  use ExUnit.Case, async: true

  import Mox

  # Fails the test if an expectation was never called.
  setup :verify_on_exit!

  test "the mock honours the behaviour and is private to this test process" do
    expect(MyApp.Payments.GatewayMock, :charge, fn 2_500, "tok_1" -> {:ok, "ch_1"} end)

    assert {:ok, "ch_1"} = MyApp.Payments.GatewayMock.charge(2_500, "tok_1")
  end
end
```

- **Mox** creates mocks only from behaviours, so a mock cannot drift from the contract, and expectations belong to the test process, which is what makes `async: true` safe. Processes spawned by the test need `Mox.allow/3` (tasks started with `Task` are covered automatically through caller tracking); use `set_mox_global` only with `async: false`. Mock at system boundaries (HTTP, payment, clock), not your own contexts (R-090).
- **`start_supervised!/1`** ties a process's lifetime to the test and guarantees shutdown ordering; never `start_link` in a test and leave cleanup to chance.
- **Assert on messages, not sleeps**: `assert_receive {:done, _}, 500` waits up to the timeout and returns as soon as the message arrives; `Process.sleep/1` in tests is a flake generator. To synchronise with a GenServer, make a `call` (it processes in order) or use `:sys.get_state/1`.
- If the suite starts the application itself in tests, `MyApp.RateLimiter` is already running and `start_supervised!` would fail with `:already_started`; give the process a configurable name/table so tests start private instances — that also restores `async: true`.

---

## 5. Security & Performance Considerations

### 5.1 Security pitfalls

| Sink | Why it is dangerous | Replacement |
|---|---|---|
| `String.to_atom/1`, `List.to_atom/1`, `Module.concat/1`, `Jason.decode(json, keys: :atoms)` on external input | Atoms are never garbage-collected and the table has a fixed limit (about one million by default); filling it crashes the whole node | `String.to_existing_atom/1` (rescue `ArgumentError`), an explicit string→atom map, or keep strings; `keys: :atoms!` only uses existing atoms |
| `:erlang.binary_to_term/1` on untrusted bytes | Can create atoms and decode function terms that execute if later called | `Plug.Crypto.non_executable_binary_to_term(bin, [:safe])`, or a data-only format such as JSON (R-081) |
| `Code.eval_string/3`, `Code.eval_quoted/3`, `EEx.eval_string/3` with user input | Arbitrary code execution | A parser for a restricted expression language; precompiled templates |
| `System.shell/2`, `:os.cmd/1` with interpolated input | Shell injection | `System.cmd("convert", [input, "-resize", size, output])` — arguments are passed without a shell; still validate values that start with `-` |
| `apply(mod, fun, args)` with caller-chosen `mod`/`fun` | Arbitrary function call | Dispatch through an explicit `case` or allowlist map |
| `Path.join(base, user_path)` | `..` escapes the base directory | The `Path.safe_relative` family (name and arity vary by Elixir version), or expand and verify the prefix |
| `==` on secrets/tokens | Timing side channel | `Plug.Crypto.secure_compare/2` |
| `:rand` / `Enum.random/1` for tokens | Not cryptographically secure | `:crypto.strong_rand_bytes/1` |
| Distributed Erlang reachable from untrusted networks | The cookie is a shared secret, not an access-control system: any node that connects can execute arbitrary code on its peers | Private network or firewall for the distribution ports, TLS distribution, long random cookie |
| Logging whole structs/params | Secrets and PII in logs | Log IDs; implement `Inspect` with `@derive {Inspect, except: [...]}` on sensitive structs |

### 5.2 Performance pitfalls

- **Mailbox growth.** Detect with `Process.info(pid, :message_queue_len)` or `:recon.proc_count(:message_queue_len, 10)`. Fixes in order of preference: remove the process from the hot path (ETS for reads, do work in the caller); convert `cast` to `call`; shard with `PartitionSupervisor`; use a demand-driven pipeline; shed load explicitly when the queue exceeds a threshold.
- **Large binary retention.** Pattern-matching a small piece out of a large (over 64 bytes) binary yields a sub-binary that keeps the whole original alive. If you store the piece long-term (state, ETS), copy it with `:binary.copy/1`. Long-lived processes that touch many large binaries but rarely garbage-collect can pin memory; move that work into a short-lived task whose heap is freed on exit, or hibernate idle processes.
- **Single-process bottlenecks.** One GenServer handles one message at a time regardless of core count. If p99 latency tracks a process's queue length, the design — not the hardware — is the limit.
- **Copying on message send and ETS access.** Send IDs or small terms, not large structures, to many processes.
- **List operations.** `length/1`, `list ++ [x]`, `Enum.at/2` and `x in list` are O(n). Prepend and reverse, use maps or `MapSet` for membership, and never append inside a loop.
- **Strings.** Build output as iodata (nested lists of binaries) and hand it to the socket or file rather than concatenating with `<>` in a loop.
- **`Enum` vs `Stream`.** `Enum` is eager and usually faster for in-memory collections; `Stream` avoids intermediate lists for large or unbounded sources (`File.stream!/1`, database cursors) and when stopping early.
- **Observability hooks.** Emit `:telemetry` events at boundaries; in production inspect with Observer or `:recon` rather than adding ad-hoc `IO.inspect`. Avoid `:sys.get_state/1` and tracing on hot processes without rate limits.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| GenServer wrapping stateless functions | Serialised bottleneck, extra failure point | Plain module |
| `GenServer.call(MyServer, {:x, ...})` scattered across the codebase | Message protocol leaks; changes break distant callers | Public API functions on the server module |
| Bare `spawn/1`, `Task.start/1`, `Task.async/1` never awaited | Silent failures, leaked processes | `Task.Supervisor` functions; always await or use `start_child` |
| `cast` for everything | Unbounded mailbox, lost errors | `call` by default; `cast` only when loss is acceptable |
| Blocking I/O in `init/1` | Supervisor (and application boot) blocked; boot failure on outage | `{:continue, ...}` and retry with backoff |
| Crash-looping on an unavailable dependency | Restart intensity exceeded, application stops | Timeouts, backoff, circuit breaker; return `{:error, _}` |
| `try/rescue` around ordinary code "to be safe" | Hides bugs, prevents supervisor recovery | Tagged tuples for expected errors; let the rest crash |
| Rescuing and discarding, or `_ -> :ok` catch-alls | Swallowed failures (R-046) | Match the cases you handle; log or propagate the rest |
| `map[:key]` / `Keyword.get` for required keys | `nil` propagates | `map.key`, `Map.fetch!/2`, pattern match in the head |
| Large `with ... else` translating many error shapes | Cannot tell which step failed | Normalise errors in small private functions |
| `String.to_atom(user_input)` | Atom table exhaustion → node crash | Existing-atom conversion or lookup map |
| Process dictionary / application env as mutable global state | Hidden coupling, async tests collide | Pass state explicitly; config read once at boundaries |
| Libraries reading `Application.get_env` deep inside | Global, untestable configuration | Accept options as arguments from the caller |
| Storing large state in one process and sending it out | Copies on every reply | ETS, or return only the needed slice |
| ETS table without eviction | Unbounded memory | TTL sweep or size cap |
| Boolean/flag soup in state (`%{loading: true, failed: false}`) | Invalid combinations representable | One `status` atom or tagged tuple; `:gen_statem` for real state machines |
| `use SomeModule` where `import`/`alias` suffices | Injects hidden code and dependencies | `import`/`alias`; reserve `use` for behaviours and documented macros |
| Macros for what a function can do | Harder debugging, slower compiles, compile-time coupling | Functions; macros only for DSLs that need compile-time information |
| `Process.sleep` in tests | Flaky, slow | `assert_receive`, synchronous calls, monitors |
| Named singleton processes assumed unique across a cluster | Two nodes each run one; split-brain | Explicit distribution design (single-node ownership, database locks, or a distributed registry with known trade-offs) |

---

## 7. Verification Checklist

- [ ] `mix format --check-formatted`, `mix compile --warnings-as-errors`, `mix credo --strict` and `mix test` pass in CI; `mix.lock` is committed and `mix deps.unlock --check-unused` is clean.
- [ ] `mix deps.audit` and `mix hex.audit` report no unaddressed advisories or retired packages.
- [ ] Dialyzer runs in CI with a cached PLT, or the decision not to run it is recorded; compiler type warnings are treated as errors.
- [ ] Every process is started under a supervisor with a deliberately chosen `restart` value and strategy; no bare `spawn` or unsupervised `Task.start`.
- [ ] No GenServer exists solely to group functions; each one is justified by state, a resource, or serialised access.
- [ ] `init/1` callbacks do not block on external systems; slow setup uses `handle_continue` with retry.
- [ ] Every `GenServer.call`, `Task.await` and `async_stream` has an intentional timeout, and `max_concurrency` is derived from a downstream limit.
- [ ] Message-heavy processes use `call` or demand-driven backpressure; mailbox length is monitored for long-lived processes.
- [ ] Every ETS table has an owner that rarely crashes and an eviction path.
- [ ] No `String.to_atom`, `binary_to_term`, `Code.eval_*`, `System.shell` or dynamic `apply` receives external input; secrets are compared with a constant-time function.
- [ ] Expected failures return tagged tuples with specific reasons; there are no blanket `rescue` clauses or catch-all `_ -> :ok` branches.
- [ ] Public functions and behaviours have `@spec`/`@callback`; structs with required fields use `@enforce_keys`.
- [ ] Tests are `async: true` unless a documented shared resource prevents it; external boundaries are mocked through behaviours with `verify_on_exit!`; no `Process.sleep` in tests.
- [ ] Runtime configuration is read in `config/runtime.exs`; no secrets are compiled into the release.

<!-- devskill:eof path=languages/elixir.md read-check=936f33 -->
