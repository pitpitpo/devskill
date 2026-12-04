# 🔥 Phoenix Production Standard (`phoenix.md`)

> **Capability Focus**: Contexts, Ecto schemas/changesets/transactions, safe migrations, LiveView, PubSub and Presence, authentication scopes, Oban jobs, telemetry, clustering, releases, testing
> **Version Policy**: Evergreen — resolve Phoenix, LiveView and Ecto versions from `mix.lock`; generators change between releases (`R-281`, `R-282`)
> **Tooling Stack**: Mix, Ecto, LiveView, Oban, Credo, Sobelow, Dialyzer, ExUnit
> **Classification**: Real-time web applications, JSON APIs, modular monoliths
> **Applicability**: Phoenix and Elixir engineers
> **Governing Rules**: **R-041**, **R-061**, **R-063**, **R-075**, **R-108**, **R-109**, **R-110**, **R-241**
> **Prerequisites**: [`../../languages/elixir.md`](../../languages/elixir.md), [`../../sections/database/postgresql-mastery.md`](../../sections/database/postgresql-mastery.md)

---

## 1. Title, Metadata & Scope

Phoenix gives each connection its own process, which makes real-time features cheap and makes per-process memory and reconnection behavior your concern. Frequent production failures:

1. Business logic in LiveViews and controllers, bypassing contexts.
2. Authorization in `mount` only, while `handle_event` trusts client-supplied IDs.
3. Large lists held in assigns for every connected user.
4. Lazy `Repo` calls in loops, and preloads forgotten.
5. Side effects inside a transaction that later rolls back.
6. Runtime configuration compiled into the release.

---

## 2. Core Philosophy & Golden Rules

> **Contexts own data and rules. The web layer translates. Every event is untrusted input.**

1. **The web layer calls contexts, never `Repo`.**
2. **Every context function that reads tenant or user data takes a scope first.**
3. **Reauthorize in every `handle_event`.**
4. **Database constraints enforce invariants; changesets translate them to messages.**
5. **Enqueue jobs in the same transaction as the data** (`R-241`).
6. **Stream long collections; keep assigns small.**
7. **Read environment variables in `config/runtime.exs`.**

---

## 3. Architecture & Decision Tables

```text
Endpoint ─► Router ─► plugs (session, CSRF, scope)
              ├─► Controller ─┐
              └─► LiveView ───┴─► Context (scope, params) ─► Ecto ─► Postgres
                                     └─ after commit ─► PubSub ─► LiveViews
```

### 3.1 LiveView, API or both

| Option | Choose when | Avoid when |
|---|---|---|
| LiveView | Forms, dashboards, internal tools, live data | Offline use, high-latency users with rapid interaction |
| LiveView + JS hooks | One rich widget (editor, map) in a server-driven app | Most of the page is that widget |
| JSON API + SPA or mobile | Native clients, offline, public API | A small team with only web users |
| Controllers + HEEx | Content pages, SEO, no interaction | Live updates |

### 3.2 Where state lives

| State | Place |
|---|---|
| Durable data | Postgres |
| Shareable UI state (filters, page) | URL via `handle_params` |
| Ephemeral UI | Assigns or client JS |
| Shared short-lived, per node | ETS or GenServer |
| Who is online | Presence |
| Work that must survive restarts | Oban |

---

## 4. Concrete Production Code & Patterns

### 4.1 Schema and changeset

```elixir
defmodule Shop.Orders.Order do
  use Ecto.Schema
  import Ecto.Changeset

  schema "orders" do
    field :number, :string
    field :status, Ecto.Enum, values: [:draft, :placed, :cancelled], default: :draft
    field :total_minor, :integer
    field :currency, :string
    field :tenant_id, :id
    field :lock_version, :integer, default: 1
    timestamps(type: :utc_datetime_usec)
  end

  # tenant_id and status are set by the context, never cast from params.
  def create_changeset(order, attrs) do
    order
    |> cast(attrs, [:number, :total_minor, :currency])
    |> validate_required([:number, :total_minor, :currency])
    |> validate_number(:total_minor, greater_than_or_equal_to: 0)
    |> validate_format(:currency, ~r/\A[A-Z]{3}\z/)
    |> unique_constraint(:number, name: :orders_tenant_id_number_index)
    |> check_constraint(:total_minor, name: :total_not_negative)
  end

  def place_changeset(order) do
    order |> change(status: :placed) |> optimistic_lock(:lock_version)
  end
end
```

Use `\A` and `\z`: `^` and `$` match line boundaries, so a newline-separated payload can pass.

### 4.2 Context with scope and transactional job

```elixir
defmodule Shop.Orders do
  import Ecto.Query
  alias Ecto.Multi
  alias Shop.Accounts.Scope
  alias Shop.Orders.Order
  alias Shop.Repo
  alias Shop.Workers.SendReceipt

  def list_orders(%Scope{} = scope, limit \\ 50) do
    scope |> base_query() |> order_by(desc: :id) |> limit(^min(limit, 200)) |> Repo.all()
  end

  def get_order(%Scope{} = scope, id) do
    case scope |> base_query() |> Repo.get(id) do
      nil -> {:error, :not_found}
      order -> {:ok, order}
    end
  end

  def place_order(%Scope{} = scope, id) do
    with {:ok, %Order{status: :draft} = order} <- get_order(scope, id),
         {:ok, %{order: placed}} <- place_multi(order) do
      Phoenix.PubSub.broadcast(Shop.PubSub, topic(scope), {:order_placed, placed.id})
      {:ok, placed}
    else
      {:ok, %Order{}} -> {:error, :invalid_state}
      {:error, :not_found} -> {:error, :not_found}
      {:error, _step, reason, _changes} -> {:error, reason}
    end
  end

  def subscribe(%Scope{} = scope), do: Phoenix.PubSub.subscribe(Shop.PubSub, topic(scope))

  defp place_multi(order) do
    Multi.new()
    |> Multi.update(:order, Order.place_changeset(order), stale_error_field: :lock_version)
    |> Oban.insert(:receipt, SendReceipt.new(%{order_id: order.id, tenant_id: order.tenant_id}))
    |> Repo.transaction()
  end

  defp base_query(%Scope{tenant_id: tenant_id}) when is_integer(tenant_id) do
    from o in Order, where: o.tenant_id == ^tenant_id
  end

  defp topic(%Scope{tenant_id: tenant_id}), do: "orders:#{tenant_id}"
end
```

- The broadcast happens after commit, so subscribers never read uncommitted rows.
- `optimistic_lock` raises on a stale row unless `stale_error_field` is set; here a lost race becomes a changeset error.
- Adjust `Scope` to the struct your auth generator or application defines.
- IDs from the client can be non-numeric; `Repo.get` raises a cast error, which Phoenix renders as 400. Keep that or validate first.

### 4.3 Idempotent Oban worker

```elixir
defmodule Shop.Workers.SendReceipt do
  use Oban.Worker,
    queue: :mailers,
    max_attempts: 8,
    unique: [period: 86_400, keys: [:order_id]]

  @impl Oban.Worker
  def timeout(_job), do: :timer.seconds(30)

  @impl Oban.Worker
  def perform(%Oban.Job{args: %{"order_id" => order_id, "tenant_id" => tenant_id}}) do
    case Shop.Receipts.deliver_once(tenant_id, order_id) do
      :ok -> :ok
      {:error, :order_cancelled} -> {:cancel, :order_cancelled}
      {:error, reason} -> {:error, reason}
    end
  end
end
```

`unique` prevents duplicate inserts, not duplicate execution: a node can die after sending and before acknowledging. `deliver_once` must record delivery or pass an idempotency key to the provider. Args are stored as JSON, so keys arrive as strings; pass IDs, not structs or secrets.

### 4.4 LiveView

```elixir
defmodule ShopWeb.OrderLive.Index do
  use ShopWeb, :live_view
  alias Shop.Orders

  @impl true
  def mount(_params, _session, socket) do
    scope = socket.assigns.current_scope
    if connected?(socket), do: Orders.subscribe(scope)
    {:ok, stream(socket, :orders, Orders.list_orders(scope))}
  end

  @impl true
  def handle_event("place", %{"id" => id}, socket) do
    case Orders.place_order(socket.assigns.current_scope, id) do
      {:ok, order} -> {:noreply, stream_insert(socket, :orders, order)}
      {:error, :not_found} -> {:noreply, put_flash(socket, :error, "Order not found")}
      {:error, _reason} -> {:noreply, put_flash(socket, :error, "Order could not be placed")}
    end
  end

  @impl true
  def handle_info({:order_placed, id}, socket) do
    case Orders.get_order(socket.assigns.current_scope, id) do
      {:ok, order} -> {:noreply, stream_insert(socket, :orders, order)}
      {:error, :not_found} -> {:noreply, socket}
    end
  end

  @impl true
  def render(assigns) do
    ~H"""
    <ul id="orders" phx-update="stream">
      <li :for={{dom_id, order} <- @streams.orders} id={dom_id}>
        {order.number}
        <button phx-click="place" phx-value-id={order.id} phx-disable-with="Placing...">Place</button>
      </li>
    </ul>
    """
  end
end
```

`mount` runs twice: once for the static render, once when the socket connects. Subscribe only when connected, and load expensive data with `assign_async`. The scope comes from an `on_mount` hook in an authenticated `live_session`. Navigation within one `live_session` does not rerun router plugs, so use separate sessions for separate permission levels.

Revoking access must end live connections: broadcast `"disconnect"` to the user's `live_socket_id` on logout, password change or role change.

### 4.5 Safe migration

```elixir
defmodule Shop.Repo.Migrations.IndexOrdersStatus do
  use Ecto.Migration
  @disable_ddl_transaction true
  @disable_migration_lock true

  def change do
    create index(:orders, [:tenant_id, :status], concurrently: true)
  end
end
```

A failed concurrent build leaves an invalid index; drop it before retrying. Add foreign keys with `validate: false` and validate in a later migration. Backfill in batches outside schema migrations: [schema migrations](../../sections/database/schema-migrations.md).

### 4.6 Runtime configuration

```elixir
import Config

if config_env() == :prod do
  config :shop, Shop.Repo,
    url: System.fetch_env!("DATABASE_URL"),
    pool_size: String.to_integer(System.get_env("POOL_SIZE", "10"))

  config :shop, ShopWeb.Endpoint,
    url: [host: System.fetch_env!("PHX_HOST"), port: 443, scheme: "https"],
    secret_key_base: System.fetch_env!("SECRET_KEY_BASE"),
    check_origin: ["https://" <> System.fetch_env!("PHX_HOST")]
end
```

Total database connections are `pool_size × nodes` plus Oban and migrations. With a transaction-mode pooler, disable named prepared statements, and give Oban a notifier that does not need `LISTEN/NOTIFY` through that pooler.

Run migrations as a release command, before the new version takes traffic, using expand/contract so old and new nodes coexist.

### 4.7 Tests

```elixir
defmodule Shop.OrdersTest do
  use Shop.DataCase, async: true
  use Oban.Testing, repo: Shop.Repo
  import Shop.OrdersFixtures
  alias Shop.Orders

  test "another tenant cannot place the order" do
    order = order_fixture(scope_fixture())
    assert {:error, :not_found} = Orders.place_order(scope_fixture(), order.id)
  end

  test "placing enqueues exactly one receipt and cannot repeat" do
    scope = scope_fixture()
    order = order_fixture(scope)
    assert {:ok, %{status: :placed}} = Orders.place_order(scope, order.id)
    assert {:error, :invalid_state} = Orders.place_order(scope, order.id)
    assert [_one] = all_enqueued(worker: Shop.Workers.SendReceipt)
  end
end
```

In LiveView tests, call `render_click` with another tenant's ID as well as using the rendered button: an attacker sends events directly. SQL sandbox access must be allowed for spawned processes; otherwise use shared mode without `async`.

---

## 5. Security & Performance Considerations

- `raw/1` disables escaping; pass only sanitized HTML. Keep the generated CSRF and secure-header plugs and set a CSP.
- Interpolate with `^` in Ecto queries. In `fragment`, use `?` placeholders. `String.to_existing_atom/1` against an allowlist for sort fields.
- Keep `check_origin` strict; disabling it permits cross-site WebSocket hijacking.
- Rate limit login and expensive events. A LiveView event has no HTTP middleware in front of it.
- Connect nodes over a private network. Anyone with the Erlang cookie and network access can execute code on the cluster.
- LiveView memory is per connection: use streams and `temporary_assigns`, and measure heap size at target concurrency.
- Deployment disconnects sockets. LiveView recovers forms that have an ID and `phx-change`; drain gradually to avoid a reconnect storm.
- Attach to telemetry events for endpoint, repo and Oban; alert on repo `queue_time`, the earliest sign of pool exhaustion.
- Per-node caches and rate limiters diverge across a cluster; use a shared store when the limit must be global.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Failure | Correct approach |
|---|---|---|
| `Repo` in LiveView | Rules duplicated, unscoped reads | Context function with scope |
| Authorization only in `mount` | Forged events succeed | Check in each event |
| Broadcast inside the transaction | Subscribers read stale data | Broadcast after commit |
| HTTP call inside `Repo.transaction` | Holds a connection | Job or call outside |
| Full struct in PubSub payload | Copied per subscriber, leaks fields | Send the ID |
| `Enum.map` with `Repo.get` | N+1 | `preload` or one query |
| `System.get_env` in compile-time config | Build-time value ships | `runtime.exs` |
| GenServer for a cache read path | Single-process bottleneck | ETS with read concurrency |
| `Task.async` from LiveView for durable work | Lost on disconnect | Oban |

---

## 7. Verification Checklist

- [ ] `mix format --check-formatted`, `mix compile --warnings-as-errors`, Credo, Sobelow and dependency audit pass.
- [ ] Every tenant-owned query goes through a scope; cross-tenant tests exist for reads and events.
- [ ] Unique, foreign-key and check constraints back each changeset rule.
- [ ] Jobs are idempotent and enqueued transactionally.
- [ ] Migrations are lock-safe and compatible with the previous release.
- [ ] Logout and role changes disconnect live sockets.
- [ ] `check_origin`, CSRF and CSP are enabled.
- [ ] Memory per LiveView and repo queue time were measured under load.
- [ ] The release boots with only runtime configuration and shuts down by draining.

<!-- devskill:eof path=frameworks/backend/phoenix.md read-check=e3de07 -->
