# 🛤️ Ruby on Rails Production Standard (`rails.md`)

> **Capability Focus**: Rails application architecture (thin controllers, service/query/form objects), Active Record performance and safe migrations, strong parameters, authentication and policy-based authorization, Active Job, caching, Hotwire, JSON APIs, deployment  
> **Version Policy**: Evergreen guide — resolve Rails and Ruby versions from `Gemfile.lock` / `.ruby-version` or verify the current supported Rails releases (`R-281`, `R-282`). Where an API is recent (for example `params.expect`, the authentication generator, Solid Queue as default), the older equivalent is named so the guidance applies to the version you actually have.  
> **Tooling Stack**: Bundler, RuboCop (`rubocop-rails`), Brakeman, `bundler-audit`, `strong_migrations`, RSpec or Minitest, FactoryBot or fixtures, Capybara, Puma, Kamal or a container platform  
> **Classification**: Full-Stack Web Applications, SaaS Monoliths, JSON APIs  
> **Applicability**: Rails Engineers, Backend Architects, Platform Engineers  
> **Governing Rules**: **R-041**, **R-060**, **R-061**, **R-063**, **R-072**, **R-103**, **R-104**, **R-108**, **R-109**, **R-110**  
> **Prerequisites**: Ruby ([`../../languages/ruby.md`](../../languages/ruby.md)), relational SQL and indexing, HTTP sessions/cookies, a queue backend (database or Redis)  

---

## 1. Title, Metadata & Scope

Rails optimises for getting a correct CRUD application running quickly through conventions. The conventions do not decide where non-trivial business logic lives, how the schema changes under load, or what happens when a table reaches tens of millions of rows. The recurring production failures:

1. **N+1 queries and unbounded loads**: associations lazily loaded inside views or serializers; `Model.all.each` on large tables.
2. **Logic in the wrong layer**: multi-model workflows in controllers or `after_save` callbacks, making them untestable and causing side effects on every save, including from the console and data migrations.
3. **Migrations that lock production**: adding an index without `CONCURRENTLY`, adding a validated foreign key, or changing a column type takes locks that block writes for the duration.
4. **Validation-only integrity**: `validates :email, uniqueness: true` without a unique index loses races under concurrency.
5. **Jobs enqueued inside a transaction** that run before commit (record not found) or after rollback (acting on data that never existed).
6. **Authorization by obscurity**: `Invoice.find(params[:id])` with no ownership scope (IDOR), or hiding a button instead of checking a policy.

---

## 2. Core Philosophy & Golden Rules

> **"Follow the conventions for structure, add explicit objects for workflows, let the database enforce integrity, and never run slow or irreversible work inside the request or the transaction."**

1. **Controllers translate HTTP; they do not decide.** Parse and allowlist params, authorize, call one model method or service, render. A controller action longer than about ten lines is a signal to extract.
2. **Start with the model; extract on evidence.** Rails works best when simple behaviour stays on the model. Extract a service, query or form object when the criteria in §3.2 apply, not preemptively.
3. **Every invariant gets a database constraint.** Validations give users good error messages; `NOT NULL`, unique indexes, foreign keys and check constraints give correctness under concurrency and for writes that bypass validations (`update_all`, `insert_all`, SQL).
4. **Callbacks only for the record's own data.** Normalising an attribute is fine. Sending email, calling APIs, or writing other aggregates from `after_save`/`after_commit` is hidden coupling; do it in the service that owns the workflow.
5. **No lazy loading in request paths.** Declare what you load (`includes`/`preload`), enforce with `strict_loading`, and paginate every collection (R-104, R-105).
6. **Migrations must be safe on a live database** and deployable separately from the code that depends on them (expand → migrate → contract, R-108/R-109).
7. **Scope every query by the current user or tenant, then authorize the record.** `current_account.invoices.find(id)` plus a policy check; never a bare `Invoice.find(params[:id])` (R-063).
8. **Jobs are idempotent, take IDs not objects' state, and are enqueued after commit.**

---

## 3. Architecture & Request Lifecycle (diagram)

```text
HTTP request
   │
   ▼
Rack middleware (host authorization, SSL redirect, session, CSRF token, rate limiting)
   │
   ▼
Router ──► Controller
              ├─ authenticate (session cookie / bearer token)
              ├─ strong parameters (allowlist)                app/controllers
              ├─ scope + authorize (policy)                   app/policies
              ├─ call ONE of:
              │    ├─ model method (single-record behaviour)  app/models
              │    ├─ service object (multi-step workflow,    app/services
              │    │     transaction, enqueue-after-commit)
              │    ├─ query object (complex read)             app/queries
              │    └─ form object (multi-model / non-table    app/forms
              │          input)
              └─ render: HTML view / Turbo Stream / JSON serializer
                                                              app/views, app/serializers
Active Job ──► queue backend (database or Redis) ──► worker processes   app/jobs
```

Everything under `app/` is autoloaded by Zeitwerk: file path must match constant name (`app/services/invoices/create.rb` defines `Invoices::Create`). Check with `bin/rails zeitwerk:check` in CI.

### 3.1 Where logic lives

| Logic | Put it in | Why |
|---|---|---|
| Persistence rules for one table: associations, validations, scopes, attribute normalisation, state predicates | **Model** | It is the record's own behaviour; Active Record already owns it |
| Behaviour shared by several models and genuinely the same concept (`Archivable`, `Tokenizable`) | **Model concern** | Reuse; do not use concerns merely to split a large file |
| A workflow touching several models, external calls, or jobs (`Invoices::Create`, `Subscriptions::Cancel`) | **Service object** (PORO with one public method) | Explicit transaction boundary, one place for side effects, unit-testable |
| A read with joins, aggregates, filters or reporting SQL reused in more than one place | **Query object** returning an `ActiveRecord::Relation` | Composable, keeps SQL out of controllers; a simple filter stays a model scope |
| Input that does not map 1:1 to a table (signup creating account + user, search filters, wizard step) | **Form object** (`ActiveModel::Model` + `ActiveModel::Attributes`) | Validations and coercion without contorting a model or nested attributes |
| Who may do what | **Policy** | One auditable place per resource |
| Output shape | **View / serializer / presenter** | Models must not know about JSON or HTML |
| Slow, retryable, or third-party work | **Job** calling a service | Jobs are a transport; keep the logic in the service so it is callable synchronously in tests and consoles |

### 3.2 Extraction triggers

Extract from the model/controller when any of these is true: the operation writes more than one aggregate; it needs a transaction plus an after-commit side effect; it is invoked from more than one entry point (controller, job, rake task, console); or the model has accumulated conditional callbacks (`if: -> { ... }`) to distinguish contexts. Do not create a service per CRUD action that only wraps `record.update(params)`.

### 3.3 Rendering strategy: Hotwire vs API-only + SPA

| Situation | Choose | Reasoning |
|---|---|---|
| CRUD-heavy product, forms, dashboards, small team, SEO matters | **Server-rendered HTML + Turbo + Stimulus** | One codebase and one deploy; no API contract or client state to maintain; Turbo Frames/Streams cover partial updates |
| Server-pushed updates (notifications, live lists) | **Turbo Streams over Action Cable** | Reuses server templates; needs a cable backend (database-backed or Redis) and per-stream authorization |
| Highly interactive client state (canvas/editor, complex drag-and-drop, optimistic multi-step UI), offline use | **API + SPA**, or a client-framework island inside a Rails page | Latency of a server round trip per interaction is unacceptable or state is inherently client-side |
| Native mobile apps or third-party consumers need the same data | **JSON API** (optionally alongside HTML; Hotwire Native can wrap HTML screens) | A versioned contract is required regardless |
| Separate frontend team with its own release cadence | **API-only (`rails new --api`) + SPA** | Organisational boundary justifies the API contract cost |

The SPA path adds real costs: token or cross-site cookie auth, CORS, API versioning, duplicated validation, and a second build/deploy pipeline. Choose it for a requirement, not by default. A hybrid is common and legitimate: Hotwire for most screens, one mounted client component where interaction demands it.

---

## 4. Concrete Production Code & Patterns

### 4.1 Model: constraints mirrored by validations, explicit scopes

```ruby
# frozen_string_literal: true

class Invoice < ApplicationRecord
  belongs_to :account
  belongs_to :customer
  has_many :line_items, dependent: :destroy

  enum :status, { draft: "draft", issued: "issued", paid: "paid", void: "void" }, validate: true

  normalizes :currency, with: ->(value) { value.to_s.strip.upcase }

  validates :amount_minor, numericality: { only_integer: true, greater_than: 0 }
  validates :currency, inclusion: { in: %w[USD EUR GBP] }
  validates :idempotency_key, presence: true, uniqueness: { scope: :account_id }

  scope :overdue, ->(now = Time.current) { issued.where(due_at: ...now) }
  scope :recent_first, -> { order(created_at: :desc, id: :desc) }

  def mark_paid!(at: Time.current)
    raise InvalidTransition, "cannot pay a #{status} invoice" unless issued?

    update!(status: :paid, paid_at: at)
  end

  class InvalidTransition < StandardError; end
end
```

Store enums as strings (or a database enum) rather than positional integers: reordering an integer-backed enum array silently changes the meaning of existing rows. `normalizes` exists on current Rails; on older versions use a `before_validation` callback.

**Validation vs constraint — use both, for different jobs**

| Invariant | Validation (UX) | Database constraint (truth) |
|---|---|---|
| Required | `presence: true` | `null: false` |
| Unique | `uniqueness: { scope: ... }` — a SELECT-then-INSERT that two concurrent requests both pass | Unique index; rescue `ActiveRecord::RecordNotUnique` and treat as "already exists" |
| Reference exists | `belongs_to` (required by default) | `add_foreign_key` |
| Range / state | `numericality`, `inclusion` | `add_check_constraint` |

### 4.2 Safe migrations (PostgreSQL semantics)

Install `strong_migrations` (or an equivalent linter) so unsafe operations fail in development with the safe recipe; the rules below are what it checks. MySQL/MariaDB have different online-DDL behaviour — verify per engine.

```ruby
# frozen_string_literal: true

class AddIssuedIndexAndCustomerFkToInvoices < ActiveRecord::Migration[7.1]
  # CREATE INDEX CONCURRENTLY cannot run inside a transaction.
  disable_ddl_transaction!

  def change
    add_index :invoices, %i[account_id status due_at],
              algorithm: :concurrently, if_not_exists: true

    add_index :invoices, %i[account_id idempotency_key],
              unique: true, algorithm: :concurrently, if_not_exists: true

    # NOT VALID: new writes are checked immediately, existing rows are not scanned under a blocking lock.
    add_foreign_key :invoices, :customers, validate: false
    add_check_constraint :invoices, "amount_minor > 0", name: "invoices_amount_positive", validate: false
  end
end
```

```ruby
# frozen_string_literal: true

class ValidateInvoiceConstraints < ActiveRecord::Migration[7.1]
  def change
    # Validation scans the table but takes a lock that does not block normal reads and writes.
    validate_foreign_key :invoices, :customers
    validate_check_constraint :invoices, name: "invoices_amount_positive"
  end
end
```

The class suffix `[7.1]` pins the migration DSL's behaviour to that Rails version; generated migrations use the version current when they were written, and old ones must not be edited to a newer value.

| Operation | Hazard | Safe recipe |
|---|---|---|
| `add_index` | Blocks writes while building | `algorithm: :concurrently` + `disable_ddl_transaction!`; a failed concurrent build leaves an invalid index to drop and retry |
| `add_foreign_key` / `add_check_constraint` | Full scan under a lock that blocks writes | Add with `validate: false`, validate in a later migration |
| `change_column_null false` | Full scan under an exclusive lock | Add a `NOT NULL` check constraint unvalidated → validate → then set `NOT NULL` (recent PostgreSQL uses the validated constraint to skip the scan) → drop the check |
| `add_column` with a default | Constant defaults are metadata-only on modern PostgreSQL; volatile defaults (for example a random UUID function) rewrite the table | Add column without default, set default for new rows, backfill in batches |
| `remove_column` | Running app processes have the column cached and fail on write | Deploy `self.ignored_columns += ["col"]` first, then drop in a later release |
| `rename_column` / `rename_table` | Old code breaks instantly | Add new column, dual-write, backfill, switch reads, drop old |
| `change_column` type | Usually rewrites the table under an exclusive lock | New column + backfill + swap |
| Backfill in the DDL migration | One long transaction, long-held locks, replication lag | Separate migration with `disable_ddl_transaction!`, `in_batches(of: 1_000)` + `update_all`, throttled (R-115) |

Set a `lock_timeout` for migrations (a few seconds is a common starting point) so a migration that cannot acquire its lock fails fast instead of queueing behind a long query and blocking every other statement on the table behind it. Run migrations as a deploy step before new code boots, and keep every migration compatible with both the previous and the next application version.

### 4.3 Controller: strong parameters, scoping, policy

```ruby
# frozen_string_literal: true

class InvoicesController < ApplicationController
  before_action :set_invoice, only: %i[show update]
  after_action :verify_authorized
  after_action :verify_policy_scoped, only: :index

  def index
    @invoices = policy_scope(Invoice)
                .includes(:customer)
                .recent_first
                .limit(50)
    authorize Invoice
  end

  def show
    authorize @invoice
  end

  def create
    authorize Invoice
    result = Invoices::Create.new(account: Current.account, actor: Current.user).call(invoice_params)

    if result.success?
      redirect_to result.invoice, status: :see_other, notice: "Invoice created."
    else
      @invoice = result.invoice
      render :new, status: :unprocessable_entity
    end
  end

  def update
    authorize @invoice
    if @invoice.update(invoice_params.slice(:due_at))
      redirect_to @invoice, status: :see_other
    else
      render :edit, status: :unprocessable_entity
    end
  end

  private

  # Scoped lookup: a foreign ID raises RecordNotFound (404) instead of leaking existence.
  def set_invoice
    @invoice = Current.account.invoices.find(params[:id])
  end

  # Current Rails: params.expect raises (400) when the shape is wrong.
  # Older Rails: params.require(:invoice).permit(:customer_id, :amount_minor, :currency, :due_at, :idempotency_key)
  def invoice_params
    params.expect(invoice: %i[customer_id amount_minor currency due_at idempotency_key])
  end
end
```

Strong-parameter rules: never `permit!`; never permit ownership or privilege attributes (`account_id`, `role`, `admin`) — set them from server-side state; permitted foreign keys (`customer_id` above) still need an ownership check in the service, because permitting a key says nothing about whether the referenced row belongs to the caller. The `:see_other` (303) redirect and `:unprocessable_entity` (422) statuses are what Turbo expects for form submissions.

### 4.4 Policy (Pundit-style)

```ruby
# frozen_string_literal: true

class InvoicePolicy < ApplicationPolicy
  def index? = true
  def show? = same_account?
  def create? = user.billing_manager?
  def update? = same_account? && user.billing_manager? && record.draft?

  class Scope < ApplicationPolicy::Scope
    def resolve = scope.where(account_id: user.account_id)
  end

  private

  def same_account? = record.account_id == user.account_id
end
```

`verify_authorized` makes a forgotten `authorize` call fail loudly in development and tests. Rescue `Pundit::NotAuthorizedError` in `ApplicationController` and return 403 (or 404 where existence itself is sensitive). Policies are plain objects: unit-test each predicate. Pundit, Action Policy and CanCanCan all implement this idea; what matters is that authorization is in one layer and is checked on the server for every action, including Turbo Stream subscriptions and job-triggering endpoints.

### 4.5 Service object: transaction + idempotency + enqueue after commit

```ruby
# frozen_string_literal: true

module Invoices
  class Create
    Result = Data.define(:invoice, :created) do
      def success? = invoice.persisted? && invoice.errors.empty?
    end

    def initialize(account:, actor:)
      @account = account
      @actor = actor
    end

    # attrs: permitted params (customer_id, amount_minor, currency, due_at, idempotency_key)
    def call(attrs)
      existing = @account.invoices.find_by(idempotency_key: attrs[:idempotency_key])
      return Result.new(invoice: existing, created: false) if existing

      # Ownership check on the permitted FK: a foreign customer_id resolves to nil and fails validation.
      customer = @account.customers.find_by(id: attrs[:customer_id])
      invoice = @account.invoices.new(
        attrs.slice(:amount_minor, :currency, :due_at, :idempotency_key).merge(customer:, status: :issued)
      )

      Invoice.transaction do
        invoice.save!
        AuditEvent.create!(account: @account, actor: @actor, action: "invoice.created", subject: invoice)
      end

      # Enqueued only after the transaction above has committed.
      InvoiceReceiptJob.perform_later(invoice.id)
      Result.new(invoice:, created: true)
    rescue ActiveRecord::RecordInvalid
      Result.new(invoice:, created: false)
    rescue ActiveRecord::RecordNotUnique
      # Lost the race on (account_id, idempotency_key): the unique index decided; return the winner (R-110).
      Result.new(invoice: @account.invoices.find_by!(idempotency_key: attrs[:idempotency_key]), created: false)
    end
  end
end
```

Enqueue-after-commit matters because a job enqueued mid-transaction to a different datastore (Redis) can be picked up before the row is visible, or survive a rollback. Options: enqueue after the `transaction` block as above; use `ActiveRecord.after_all_transactions_commit { ... }` where available when the service may itself be called inside an outer transaction; or enable Active Job's `enqueue_after_transaction_commit` setting (its accepted values and default have changed between releases — check your version). A database-backed queue sharing the application's database and connection makes the enqueue part of the transaction; if the queue uses a separate database, the same hazard applies.

### 4.6 Background jobs

```ruby
# frozen_string_literal: true

class InvoiceReceiptJob < ApplicationJob
  queue_as :mailers

  retry_on Net::OpenTimeout, Net::ReadTimeout, wait: :polynomially_longer, attempts: 5
  discard_on ActiveRecord::RecordNotFound # invoice deleted before the job ran; retrying cannot help

  def perform(invoice_id)
    invoice = Invoice.find(invoice_id)
    return if invoice.receipt_sent_at.present? # idempotent exit

    # Claim before sending: only one concurrent execution wins the row.
    claimed = Invoice.where(id: invoice.id, receipt_sent_at: nil).update_all(receipt_sent_at: Time.current)
    return if claimed.zero?

    InvoiceMailer.receipt(invoice).deliver_now
  end
end
```

`:polynomially_longer` is the current name of the built-in growing backoff (older Rails called it `:exponentially_longer`). Claiming before sending gives at-most-once delivery (a crash after the claim loses the email); sending before recording gives at-least-once (a crash causes a duplicate). Pick deliberately per job; for payments use the provider's idempotency key so retries are safe. Pass IDs or GlobalID-serialisable records, never large payloads or secrets (arguments are stored in the queue and often logged).

| Backend | Choose when | Trade-offs |
|---|---|---|
| **Solid Queue** (database-backed; the default in new apps on current Rails) | You want one fewer service to run; job volume is moderate; transactional enqueue with the app database is valuable | Throughput bounded by the database; job tables add write load and need pruning; needs a database supporting `FOR UPDATE SKIP LOCKED` for efficient polling |
| **Sidekiq** (Redis, threaded) | High job throughput, very low enqueue latency, mature ecosystem and UI, existing Redis | Operates Redis as critical infrastructure with persistence configured; no transactional enqueue; some reliability and batching features are in the paid tiers — check the edition you run for its behaviour when a worker is killed mid-job |
| **GoodJob** (PostgreSQL) | PostgreSQL-only shop wanting database-backed jobs with cron and a dashboard | PostgreSQL-specific; same database-load consideration |
| `:async` / `:inline` | Development and tests only | In-process; jobs are lost on restart |

Use Active Job's API in either case so the backend is replaceable; drop to backend-specific APIs only for features Active Job lacks. Set per-queue concurrency so slow queues (exports) cannot starve latency-sensitive ones (mail, webhooks).

### 4.7 Active Record performance

```ruby
# frozen_string_literal: true

# preload: one extra query per association (WHERE id IN (...)). Cannot filter on the association.
Invoice.preload(:customer, :line_items).limit(50)

# eager_load: single LEFT OUTER JOIN. Required when filtering/sorting by the association;
# row multiplication with has_many makes it expensive for large children and breaks naive LIMIT.
Invoice.eager_load(:customer).where(customers: { country: "DE" })

# includes: Rails picks preload, or eager_load if the association table is referenced.
Invoice.includes(:customer).where(customers: { country: "DE" }).references(:customers)

# Fail instead of lazily loading (per relation, per association, or app-wide).
Invoice.strict_loading.includes(:customer).each { |invoice| invoice.customer.name }

# Batches: constant memory, ordered by primary key.
Invoice.overdue.find_each(batch_size: 1_000) { |invoice| OverdueReminderJob.perform_later(invoice.id) }
Invoice.where(status: :draft, created_at: ...90.days.ago).in_batches(of: 5_000) { |batch| batch.delete_all }

# Avoid instantiating models when you need values or existence.
Invoice.paid.where(account_id: account.id).sum(:amount_minor)
Invoice.where(account_id: account.id).pluck(:id, :amount_minor)
Invoice.where(customer_id: customer.id).exists?

# Bulk write: one statement, skips validations and callbacks; rely on DB constraints.
LineItem.insert_all!(rows, returning: %w[id])
```

App-wide enforcement: `config.active_record.strict_loading_by_default = true` in development/test raises `ActiveRecord::StrictLoadingViolationError` on any lazy load; in production set `config.active_record.action_on_strict_loading_violation = :log` to observe without failing requests. Other rules: `size` uses a loaded collection or a counter cache where `count` always queries; `find_each` ignores custom `order` (it orders by primary key); `update_all`/`delete_all`/`insert_all` skip callbacks and validations by design; add a composite index matching each frequent `WHERE ... ORDER BY` (R-107); use keyset pagination (`where("id < ?", cursor)`) rather than deep `OFFSET` for large lists; and always pass user values as bind parameters — `where("email = ?", email)` or hash conditions, never interpolation (R-061). `order(params[:sort])` is injectable in spirit even where Rails rejects raw SQL: map user input through an allowlist hash of sortable columns.

### 4.8 Caching

```ruby
# frozen_string_literal: true

class DashboardStats
  def self.for(account)
    # Key includes a version component so a deploy that changes the shape does not read stale structures.
    Rails.cache.fetch(["dashboard-stats", "v2", account.id], expires_in: 5.minutes, race_condition_ttl: 10.seconds) do
      {
        outstanding_minor: account.invoices.issued.sum(:amount_minor),
        overdue_count: account.invoices.overdue.count
      }
    end
  end
end
```

Layers, cheapest first: HTTP conditional GET (`fresh_when @invoice` / `stale?`) returns 304 without rendering; fragment caching (`cache @invoice do`) keys on `cache_key_with_version`, so updating the record invalidates automatically, and nested fragments require `belongs_to ..., touch: true` on children; low-level `Rails.cache.fetch` for computed values. Rules: every tenant-specific key includes the tenant or user ID (a missing ID is a cross-tenant leak); always set `expires_in` unless the key is versioned by content; `race_condition_ttl` lets one process recompute while others briefly serve the stale value, limiting stampedes; cache IDs or plain data, not Active Record objects whose class shape changes across deploys. Store choice: a database-backed store (Solid Cache) keeps a large cache on disk with no extra service and somewhat slower reads; Redis/Memcached give faster reads at the cost of RAM and another dependency; the in-memory store is per-process and unsuitable for multi-process production.

### 4.9 JSON API serialization

```ruby
# frozen_string_literal: true

class InvoiceSerializer
  def initialize(invoice) = @invoice = invoice

  def as_json(*)
    {
      id: @invoice.id,
      status: @invoice.status,
      amount_minor: @invoice.amount_minor,
      currency: @invoice.currency,
      due_at: @invoice.due_at&.iso8601,
      customer: { id: @invoice.customer.id, name: @invoice.customer.name }
    }
  end
end

module Api
  module V1
    class InvoicesController < Api::BaseController
      def index
        invoices = policy_scope(Invoice).includes(:customer).order(id: :desc)
        invoices = invoices.where(id: ...params[:before].to_i) if params[:before].present?
        page = invoices.limit(50).to_a

        render json: { data: page.map { |invoice| InvoiceSerializer.new(invoice) }, next_before: page.last&.id }
      end
    end
  end
end
```

Never `render json: @invoice` (or `to_json` on a model): it exposes every column, including ones added later. An explicit serializer is the output allowlist; plain objects as above, Jbuilder templates, or a serializer gem (Alba, Blueprinter, jsonapi-serializer) are all acceptable — pick one per application. Preload exactly what the serializer reads; a serializer that touches an unloaded association is the most common API N+1. Version under a path or header from day one, return a consistent error body (problem details, RFC 9457 which obsoletes RFC 7807, is a reasonable default; R-048), and rescue `ActiveRecord::RecordNotFound` → 404, `ActionController::ParameterMissing` → 400, policy errors → 403 in the API base controller.

### 4.10 Tests: request spec, factory, system spec

```ruby
# frozen_string_literal: true

FactoryBot.define do
  factory :invoice do
    account
    customer { association :customer, account: }
    amount_minor { 2_500 }
    currency { "USD" }
    status { "issued" }
    sequence(:idempotency_key) { |n| "idem-#{n}" }
  end
end

RSpec.describe "Invoices", type: :request do
  let(:account) { create(:account) }
  let(:user) { create(:user, account:, role: "billing_manager") }
  let(:customer) { create(:customer, account:) }
  let(:params) do
    { invoice: { customer_id: customer.id, amount_minor: 2_500, currency: "usd", idempotency_key: "idem-req-1" } }
  end

  before { sign_in_as(user) }

  it "creates an invoice once per idempotency key and enqueues one receipt" do
    expect { 2.times { post invoices_path, params: } }
      .to change(Invoice, :count).by(1)
      .and have_enqueued_job(InvoiceReceiptJob).once

    expect(response).to have_http_status(:see_other)
  end

  it "does not expose another account's invoice" do
    foreign = create(:invoice)

    get invoice_path(foreign)

    expect(response).to have_http_status(:not_found)
  end
end

RSpec.describe "Paying an invoice", type: :system do
  it "shows the paid badge after recording a payment" do
    user = create(:user, role: "billing_manager")
    invoice = create(:invoice, account: user.account)
    sign_in_through_ui(user)

    visit invoice_path(invoice)
    click_button "Record payment"

    expect(page).to have_css("[data-status='paid']") # Capybara waits; no sleep
  end
end
```

Request specs are the default integration level: they exercise routing, middleware, params, authorization and rendering together. Reserve system specs (a real browser) for the few critical journeys and JavaScript behaviour; they are slower and flakier. Controller specs and view specs are rarely worth writing. Factories vs fixtures: fixtures (Rails default) load once and are fast but form a shared global dataset; factories keep each test's data local at the cost of speed — use `build`/`build_stubbed` when persistence is not needed and keep factories minimal (only what makes the record valid). `sign_in_as` / `sign_in_through_ui` are application helpers you define around your auth system. Test jobs by asserting enqueueing in request specs and calling `perform_now` in job specs; test migrations' reversibility with `db:migrate:redo` in CI.

---

## 5. Security & Performance Considerations

### 5.1 Authentication choices

| Option | Choose when | Notes |
|---|---|---|
| **Built-in generator** (`bin/rails generate authentication`, on Rails versions that ship it) on top of `has_secure_password` | Email + password sessions are enough and you want code you own and can read | Generates session model, controller concern and password reset; you add registration, confirmation, lockout, MFA and OAuth yourself. On older Rails, hand-roll the same shape with `has_secure_password` and `authenticate_by` |
| **Devise** | You need several of: confirmable, lockable, recoverable, OmniAuth, timeoutable — and accept its conventions | Mature and widely audited; customisation happens through overrides of engine controllers and views, which is harder to follow than owned code |
| **External IdP via OIDC** (OmniAuth, hosted identity) | SSO, enterprise customers, MFA policy managed centrally | Removes password storage; adds a dependency and callback-flow complexity |

Regardless: sessions in a signed, encrypted, `HttpOnly`, `Secure`, `SameSite=Lax` cookie; `reset_session` on login and logout to prevent fixation; rate-limit login, signup and reset endpoints (`rate_limit to: 10, within: 3.minutes, only: :create` on current Rails, or `rack-attack`); identical responses for unknown email vs wrong password; store only digests of reset/API tokens and compare in constant time. See [`../../sections/backend/auth-identity-iam.md`](../../sections/backend/auth-identity-iam.md).

### 5.2 Framework security defaults — keep them on

- **CSRF**: `ActionController::Base` verifies an authenticity token on non-GET requests. Do not `skip_forgery_protection` for cookie-authenticated endpoints. API-only controllers (`ActionController::API`) have no CSRF check and must therefore authenticate with a header token, not ambient cookies (R-072).
- **CSP**: enable `config/initializers/content_security_policy.rb` with per-request nonces for scripts; start in report-only mode, fix violations, then enforce. Avoid `unsafe-inline` for scripts.
- **Output escaping**: ERB escapes by default. `html_safe`, `raw` and `<%==` disable it; never apply them to user-influenced strings. Use `sanitize` with an explicit tag allowlist for rich text.
- **Credentials**: secrets live in encrypted credentials (`bin/rails credentials:edit --environment production`) or the environment; the master key is never committed (R-064). `config.filter_parameters` must cover passwords, tokens and PII so they are masked in logs.
- **Transport and host**: `config.force_ssl = true` (HSTS + secure cookies), `config.hosts` set to real hostnames to block Host-header attacks; `redirect_to` with user-supplied URLs must stay on an allowlisted host.
- **Data at rest**: `encrypts :tax_id` (Active Record Encryption) for sensitive columns; use deterministic mode only where equality lookup is required, since it reveals equal plaintexts.
- **File handling**: validate content type and size for Active Storage uploads; never build `send_file` paths from params.
- **Static analysis**: run Brakeman and `bundler-audit` in CI and treat new warnings as failures.

### 5.3 Observability

Emit one structured (JSON) line per request with `request_id`, user/account ID, controller#action, status, duration and DB time; tag logs with `config.log_tags = [:request_id]` and propagate the ID into jobs. Subscribe to `ActiveSupport::Notifications` events (`process_action.action_controller`, `sql.active_record`, `perform.active_job`) or use OpenTelemetry instrumentation for traces and RED metrics. Report handled errors through `Rails.error.handle` / `Rails.error.report` so one subscriber forwards them to your error tracker. Expose the built-in `/up` liveness endpoint (keep it dependency-free) and a separate readiness check that verifies the database. Watch queue latency (age of the oldest ready job) per queue rather than queue depth alone: it is the measure users feel. Log slow queries at the database and alert on connection-pool wait time.

### 5.4 Deployment and Puma sizing

```ruby
# frozen_string_literal: true

# config/puma.rb
threads_count = Integer(ENV.fetch("RAILS_MAX_THREADS", 3))
threads threads_count, threads_count

workers Integer(ENV.fetch("WEB_CONCURRENCY", 2))
preload_app!

port ENV.fetch("PORT", 3000)
```

Sizing reasoning, to be tuned with measurements: workers (processes) provide CPU parallelism, so start near the number of CPU cores available to the container and check memory (each worker holds a full copy of the app, partly shared copy-on-write thanks to `preload_app!`). Threads help only while requests wait on I/O; because of the GVL, more threads raise throughput for I/O-heavy apps but add latency variance for CPU-heavy rendering — a low single-digit count is the usual starting range. The Active Record pool (`pool` in `database.yml`) must be at least the thread count per process, and `workers × pool` for web plus `processes × concurrency` for job runners must fit under the database's connection limit (use a pooler when it does not).

Container deployment: build with the Dockerfile Rails generates (multi-stage, non-root user, precompiled assets and bootsnap cache), inject `RAILS_MASTER_KEY` and `DATABASE_URL` at runtime, and run `bin/rails db:prepare` as a release step, not in every container's entrypoint when several instances start at once. Kamal deploys such images to plain hosts over SSH with a proxy that health-checks the new container before switching traffic; a managed container platform or Kubernetes achieves the same with rolling updates. Either way: handle `SIGTERM` by letting Puma finish in-flight requests and job workers finish or re-enqueue current jobs within the platform's grace period (R-147), run web and job processes as separate services scaled independently, and keep migrations backward compatible so rollback of the image is safe.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `Invoice.find(params[:id])` | IDOR: any authenticated user reads any record | `Current.account.invoices.find(...)` + `authorize` |
| `params.permit!` or permitting `role` / `account_id` | Mass-assignment privilege escalation | Explicit allowlist; set ownership server-side |
| Lazy association access in views/serializers | N+1 queries growing with page size | `includes`/`preload` + `strict_loading` |
| `Model.all.each` / `.map` on big tables | Memory exhaustion, long transactions | `find_each`, `in_batches`, `pluck` |
| `uniqueness` validation without unique index | Duplicate rows under concurrency | Unique index + rescue `RecordNotUnique` |
| `after_save` / `after_commit` sending mail or calling APIs | Side effects fire from consoles, imports, tests; ordering bugs | Service object owning the workflow |
| `perform_later` inside a transaction (non-transactional queue) | Job runs before commit or after rollback | Enqueue after commit |
| Non-idempotent jobs with retries | Duplicate emails/charges | Claim/guard column or provider idempotency key |
| `add_index` without `algorithm: :concurrently` on a live table | Writes blocked for the build duration | Concurrent index outside a DDL transaction |
| Renaming/removing a column in the same deploy as the code change | Errors during rollout from cached columns | `ignored_columns` → deploy → drop; expand/contract |
| `default_scope` | Invisible filter that leaks into joins, `unscoped` calls remove tenant filters too | Explicit named scopes; tenant scoping through associations or a dedicated tenancy layer |
| `render json: @record` | Leaks all columns, including future ones | Explicit serializer |
| `html_safe` / `raw` on interpolated content | Stored XSS | Default escaping; `sanitize` with allowlist |
| `where("name LIKE '%#{q}%'")` | SQL injection | `where("name LIKE ?", "%#{Model.sanitize_sql_like(q)}%")` |
| Unbounded `Rails.cache` keys without tenant ID or expiry | Cross-tenant leak; stale data forever | Tenant-qualified keys with `expires_in` or versioned keys |

---

## 7. Verification Checklist

- [ ] `bin/rails zeitwerk:check`, `bundle exec rubocop`, `bundle exec brakeman --no-pager` and `bundle exec bundle-audit check --update` pass in CI.
- [ ] Every controller action authenticates, loads records through a user/tenant-scoped relation, and calls a policy; `verify_authorized` (or equivalent) is active.
- [ ] No `permit!`; no ownership/privilege attribute in any permitted list; permitted foreign keys are ownership-checked.
- [ ] Each uniqueness/presence/reference validation has a matching unique index, `NOT NULL`, or foreign key in `db/schema.rb` / `structure.sql`.
- [ ] Strict loading raises in development/test; list endpoints have query-count assertions or were inspected for N+1; every collection is paginated or batched.
- [ ] Migrations pass the `strong_migrations` checks: concurrent indexes, unvalidated-then-validated constraints, no rename/remove without the multi-step process, backfills batched and outside DDL transactions, `lock_timeout` set.
- [ ] Multi-model writes run inside one transaction; jobs and external calls happen after commit.
- [ ] Every job is idempotent, takes IDs, declares `retry_on`/`discard_on`, and has a bounded retry count; queue latency is monitored per queue.
- [ ] CSRF protection, CSP (nonce-based), `force_ssl`, `config.hosts`, and `filter_parameters` are enabled in production; no `html_safe`/`raw` on user-influenced data.
- [ ] No secrets in the repository; production credentials come from encrypted credentials or the environment.
- [ ] API responses go through explicit serializers; no `render json:` of a model or relation.
- [ ] Cache keys include tenant/user scope and have an expiry or content version.
- [ ] Request specs cover the success path, validation failure, unauthorized access and cross-tenant access for each resource; system specs cover the critical journeys only.
- [ ] Puma workers/threads, Active Record pool and total database connections are computed together and documented; web and job processes shut down gracefully on `SIGTERM`.
- [ ] Logs are structured with `request_id`; errors are reported to a tracker; `/up` is wired to the platform health check.

<!-- devskill:eof path=frameworks/backend/rails.md read-check=a89b78 -->
