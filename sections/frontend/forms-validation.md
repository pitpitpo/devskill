# 📝 Forms, Validation & Submission Architecture (`forms-validation.md`)

> **Capability Focus**: Shared client/server schema validation (Zod / Valibot style), progressive enhancement and server actions, validation timing, accessible error presentation, multi-step flows, pending and optimistic UI, file inputs, autosave and draft recovery, double-submit protection, localized errors  
> **Version Policy**: Evergreen standard — schema-library, form-library and framework action APIs change between majors; verify current stable releases and their migration notes before copying signatures (`R-281`, `R-282`).  
> **Classification**: Frontend Engineering — Data Entry & Mutation Boundary  
> **Applicability**: Frontend and Full-Stack Engineers, Design-System Teams  
> **Governing Rules**: **R-053**, **R-060**, **R-072**, **R-074**, **R-110**, **R-112**, **R-129**, **R-137**, **R-139**  
> **Prerequisites**: HTML forms and the Constraint Validation API, HTTP semantics (`../backend/api-design.md`), accessibility fundamentals (`accessibility.md`), state taxonomy (`state-management.md`)  

---

## 1. Title, Metadata & Scope

A form is the point where untrusted human input becomes a state-changing request. It is simultaneously a UX surface, an accessibility surface, and a security boundary, and most form defects come from treating it as only one of those:

1. **Client-only validation**: rules exist in the browser and the server trusts the payload. Anyone can post directly to the endpoint.
2. **Duplicated rules that drift**: the client says a name may be 50 characters, the server says 40; users see a generic failure after passing every visible check.
3. **Inaccessible errors**: red borders with no text, messages not associated with their field, no announcement, focus left on the submit button.
4. **JavaScript-dependent submission**: a `<div onClick>` "form" that does nothing until hydration completes, or ever on a failed script load.
5. **Lost work**: a session timeout, accidental navigation, or validation round trip that clears what the user typed.
6. **Duplicate mutations**: a double click or a retry on a slow network creates two orders.

**In scope**: validation architecture, submission lifecycle, error presentation, wizard state, uploads from the form's perspective, draft persistence. **Out of scope**: authentication flows themselves (`../backend/auth-identity-iam.md`), server-side upload scanning and storage design, and visual design of inputs (`design-systems-ui-craft.md`).

---

## 2. Core Philosophy & Golden Rules

> **Golden Rule**: *The server is the only validator that counts; the client validator exists to save the user a round trip. Write the rules once, run them in both places, and make the form work before any JavaScript arrives.*

1. **One schema, two executions.** Define field rules in a single schema module imported by both the client form and the server handler (`R-032`, `R-060`). The server always re-validates; client success proves nothing.
2. **Some rules are server-only by nature.** Uniqueness, authorization, stock, rate limits, and anything depending on data the client does not have. The architecture must carry server errors back to specific fields, not just a banner.
3. **Start from a real `<form>`.** Native forms give Enter-to-submit, autofill, password managers, mobile keyboard types, and submission without scripts. Enhance; do not replace.
4. **Validate late, re-validate early.** Do not show an error for a field the user has not finished. After an error is shown, clear it as soon as the input becomes valid ("reward early, punish late").
5. **Errors are content.** Each error is text, adjacent to and programmatically associated with its field, says what is wrong and how to fix it, and is announced to assistive technology (`R-129`, `R-137`).
6. **Never destroy input.** A failed submission returns the user's values. Long forms persist drafts. Destructive resets need confirmation.
7. **A submission is an intent with an identity.** Generate an idempotency key per intent so that retries, double clicks, and replays collapse into one effect (`R-110`).
8. **Parse, don't just check.** Validation output is a typed, normalised value (trimmed strings, numbers, dates). Downstream code consumes the parsed output, never the raw input.

---

## 3. Architecture & Validation Layers (diagram)

```text
 Browser                                                    Server
┌──────────────────────────────────────────────┐   ┌──────────────────────────────────────────┐
│ L0  HTML semantics: type, required, pattern, │   │ L3  Schema parse (same module as client) │
│     autocomplete, inputmode  (no JS needed)  │   │     -> 422 + field errors on failure     │
│ L1  Shared schema (sync): shape, format,     │   │ L4  Business rules: uniqueness, authz,   │
│     cross-field rules                        │   │     stock, limits (needs DB / context)   │
│ L2  Async checks (debounced, abortable):     │   │ L5  Persistence constraints: UNIQUE,     │
│     availability hints — advisory only       │   │     CHECK, FK — the last line of defence │
└───────────────────────┬──────────────────────┘   └───────────────────┬──────────────────────┘
                        │  FormData / JSON + Idempotency-Key + CSRF    │
                        └──────────────────────────────────────────────►
                        ◄── { ok, fieldErrors{path:[code]}, formErrors[code], values } ─┘
```

L2 results are advisory: a username reported "available" can be taken before submit, so L4/L5 must still enforce it and the form must render that late failure on the field.

### 3.1 Error Contract

One response shape for every form endpoint keeps client code generic. Error values are **stable codes**, not sentences, so they can be localized and tested (§4.10).

```typescript
// shared/forms/result.ts
export type FieldErrors = Record<string, string[]>; // key is a dot path: "email", "items.2.quantity"

export type FormResult<T> =
  | { ok: true; data: T }
  | { ok: false; fieldErrors: FieldErrors; formErrors: string[]; values?: Record<string, string> };

export const EMPTY_RESULT: FormResult<never> = { ok: false, fieldErrors: {}, formErrors: [] };
```

HTTP mapping for JSON endpoints: `422` (or `400`) with this body for validation failures, `409` for conflicts such as a stale version, `401`/`403` for authentication and authorization, `429` for rate limits. Do not return `200` with an error body; caches, retries, and monitoring all key off the status.

### 3.2 Decision Tables

**How much form machinery?**

| Situation | Choose | Why |
| :--- | :--- | :--- |
| A few fields, server-rendered app, must work without JS | Native `<form>` + server action / route handler + shared schema | Least code, most resilient; the server response drives errors |
| Many fields, client-side dynamic behaviour (field arrays, conditional sections, per-keystroke feedback) | A form library with uncontrolled inputs (React Hook Form style) + schema resolver | Subscriptions per field avoid re-rendering the whole form on each keystroke |
| Complex multi-step flow with branching and guards | Form library per step + a state machine for the flow | Flow state and field state are different concerns |
| Highly custom inputs in a design system | Headless form state + your components; expose `name`, `value`, `onChange`, `onBlur`, `ref` | Keeps components usable both with and without the library |
| Non-React stacks | The framework's own form actions (SvelteKit, Remix-style, Nuxt, Angular reactive forms) + shared schema | Same principles; use the idiomatic primitive |

**Schema library** — choose on constraints, not fashion:

| Constraint | Leaning |
| :--- | :--- |
| Largest ecosystem of resolvers and integrations, ergonomic chaining API | Zod-style |
| Client bundle size is a hard constraint (modular, tree-shakeable functions) | Valibot-style |
| Need to stay library-agnostic in shared tooling | Code against the Standard Schema interface where your form library supports it |
| Validation rules come from the backend at runtime | JSON Schema with a validator such as Ajv; generate types from the schema |

**Validation timing**

| Trigger | Use for | Avoid for |
| :--- | :--- | :--- |
| `submit` | Everything, always (the authoritative client pass) | — |
| `blur` (first validation of a field) | Format and required checks | Fields the user merely tabbed through on the way elsewhere, if avoidable |
| `change`/`input` *after* the field has shown an error | Clearing the error as soon as it is fixed | First-time validation — it shouts at users mid-typing |
| `input`, live | Positive guidance: password strength, character counters, formatted previews | Error states |
| Debounced async | Availability hints (username, coupon) | Anything authoritative; anything that leaks whether an account exists |

**Controlled vs uncontrolled inputs**: prefer uncontrolled (the DOM holds the value; read it on events or submit). Use controlled inputs only when the value must be transformed on every keystroke or drives other UI immediately. Controlled inputs in a large form re-render on every key press unless isolated.

---

## 4. Concrete Production Code & Patterns

### 4.1 Shared Schema (single source of truth)

```typescript
// shared/schemas/signup.ts — imported by both client and server; no server-only imports allowed here
import { z } from "zod";

export const NAME_MAX = 80;
export const PASSWORD_MIN = 12; // length-based policy; composition rules are counterproductive
export const PASSWORD_MAX = 128; // upper bound prevents hashing-cost abuse

export const signupSchema = z
  .object({
    name: z.string().trim().min(1, "required").max(NAME_MAX, "too_long"),
    email: z.string().trim().toLowerCase().min(1, "required").email("invalid_email"),
    password: z.string().min(PASSWORD_MIN, "password_too_short").max(PASSWORD_MAX, "too_long"),
    confirmPassword: z.string().min(1, "required"),
    acceptTerms: z.literal("on", { message: "must_accept" }), // checkbox value in FormData
  })
  .refine((v) => v.password === v.confirmPassword, {
    path: ["confirmPassword"], // attach the cross-field error to a specific field
    message: "passwords_differ",
  });

export type SignupInput = z.input<typeof signupSchema>;
export type Signup = z.output<typeof signupSchema>;
```

```typescript
// shared/forms/parse.ts
import type { z } from "zod";
import type { FieldErrors, FormResult } from "./result";

/** FormData -> plain object. Repeated keys become arrays; File entries are kept as-is. */
export function formDataToObject(formData: FormData): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const key of new Set(formData.keys())) {
    const all = formData.getAll(key);
    out[key] = all.length > 1 ? all : all[0];
  }
  return out;
}

export function parseWith<S extends z.ZodTypeAny>(schema: S, raw: unknown): FormResult<z.output<S>> {
  const parsed = schema.safeParse(raw);
  if (parsed.success) return { ok: true, data: parsed.data };

  const fieldErrors: FieldErrors = {};
  const formErrors: string[] = [];
  for (const issue of parsed.error.issues) {
    if (issue.path.length === 0) {
      formErrors.push(issue.message);
    } else {
      (fieldErrors[issue.path.join(".")] ??= []).push(issue.message);
    }
  }
  return { ok: false, fieldErrors, formErrors };
}
```

Schema-module hygiene: it must be importable in the browser, so no database clients, secrets, or Node-only modules. Server-only rules (uniqueness, permissions) live in the handler, after the schema parse. Because the client bundles the schema, keep heavyweight dependencies out of it.

### 4.2 Progressive Enhancement with a Server Action

The form below submits as a normal POST before hydration and upgrades to an in-place submission with pending state afterwards. The same server function serves both.

```typescript
// app/signup/actions.ts
"use server";
import { redirect } from "next/navigation";
import { signupSchema } from "@/shared/schemas/signup";
import { formDataToObject, parseWith } from "@/shared/forms/parse";
import type { FormResult } from "@/shared/forms/result";
import { createAccount, EmailTakenError } from "@/server/accounts";
import { claimIdempotencyKey } from "@/server/idempotency";

const SENSITIVE_FIELDS = new Set(["password", "confirmPassword"]);

function echoValues(formData: FormData): Record<string, string> {
  const values: Record<string, string> = {};
  for (const [key, value] of formData.entries()) {
    if (typeof value === "string" && !SENSITIVE_FIELDS.has(key)) values[key] = value;
  }
  return values;
}

export async function signupAction(
  _prev: FormResult<{ userId: string }>,
  formData: FormData
): Promise<FormResult<{ userId: string }>> {
  const values = echoValues(formData); // returned so a no-JS round trip does not clear the form

  const parsed = parseWith(signupSchema, formDataToObject(formData));
  if (!parsed.ok) return { ...parsed, values };

  const key = String(formData.get("idempotencyKey") ?? "");
  const claim = await claimIdempotencyKey("signup", key);
  if (claim.status === "in_progress") {
    return { ok: false, fieldErrors: {}, formErrors: ["submission_in_progress"], values };
  }
  if (claim.status === "completed") redirect("/welcome"); // a replay of an already-successful submit

  try {
    await createAccount(parsed.data);
    await claim.complete();
  } catch (error) {
    await claim.release();
    if (error instanceof EmailTakenError) {
      // Server-only rule mapped back onto the field it concerns.
      return { ok: false, fieldErrors: { email: ["email_unavailable"] }, formErrors: [], values };
    }
    throw error; // unexpected: let the error boundary and server logging handle it
  }
  redirect("/welcome"); // Post/Redirect/Get: a reload cannot resubmit
}
```

```tsx
// app/signup/signup-form.tsx
"use client";
import { useActionState, useEffect, useId, useRef, useState } from "react";
import { signupAction } from "./actions";
import { EMPTY_RESULT, type FormResult } from "@/shared/forms/result";
import { useErrorMessage } from "@/shared/forms/messages";

export function SignupForm() {
  const [result, formAction, isPending] = useActionState<FormResult<{ userId: string }>, FormData>(
    signupAction,
    EMPTY_RESULT
  );
  const [idempotencyKey] = useState(() => crypto.randomUUID()); // one key per form instance / intent
  const summaryRef = useRef<HTMLDivElement>(null);
  const t = useErrorMessage();
  const id = useId();

  const errors = result.ok ? {} : result.fieldErrors;
  const values = result.ok ? {} : (result.values ?? {});
  const errorEntries = Object.entries(errors);

  // After a failed submit, move focus to the summary so keyboard and screen-reader users land on it.
  useEffect(() => {
    if (errorEntries.length > 0) summaryRef.current?.focus();
  }, [result]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <form action={formAction} noValidate aria-busy={isPending}>
      <input type="hidden" name="idempotencyKey" value={idempotencyKey} />

      {errorEntries.length > 0 && (
        <div ref={summaryRef} tabIndex={-1} role="alert" aria-labelledby={`${id}-summary`}>
          <h2 id={`${id}-summary`}>{t("summary_title", { count: errorEntries.length })}</h2>
          <ul>
            {errorEntries.map(([field, codes]) => (
              <li key={field}>
                <a href={`#${id}-${field}`}>{t(codes[0], { field })}</a>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <label htmlFor={`${id}-email`}>Email</label>
        <input
          id={`${id}-email`}
          name="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          required
          defaultValue={values.email ?? ""}
          aria-invalid={errors.email ? true : undefined}
          aria-describedby={errors.email ? `${id}-email-error` : undefined}
        />
        {errors.email && (
          <p id={`${id}-email-error`} className="field-error">
            {t(errors.email[0], { field: "email" })}
          </p>
        )}
      </div>

      {/* name, password, confirmPassword and acceptTerms follow the same pattern */}

      <button type="submit" aria-disabled={isPending}>
        {isPending ? "Creating account…" : "Create account"}
      </button>
    </form>
  );
}
```

Design decisions visible above:

- `noValidate` turns off native validation bubbles once JS runs so the app's own messages are used consistently; `required`, `type`, and `autoComplete` stay for semantics, keyboards, and autofill. If you need native validation in the no-JS path, set the `novalidate` attribute from JS after hydration instead.
- The submit button is not `disabled` while pending: a disabled button drops out of the focus order and stops announcing. `aria-disabled` plus the server-side idempotency key gives protection without that cost. If you do disable, restore focus afterwards.
- Passwords are never echoed back in `values`.
- The error summary links to fields and takes focus; inline messages are tied with `aria-describedby`.

### 4.3 Client-Enhanced Form with a Form Library (React Hook Form style)

Use when the form needs field-level feedback before submission. The resolver runs the *same* schema; server errors are merged into the same error state.

```tsx
"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { profileSchema, type ProfileInput } from "@/shared/schemas/profile";
import type { FormResult } from "@/shared/forms/result";
import { useErrorMessage } from "@/shared/forms/messages";

async function saveProfile(values: ProfileInput, idempotencyKey: string): Promise<FormResult<{ version: number }>> {
  const res = await fetch("/api/profile", {
    method: "PUT",
    headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(values),
    credentials: "same-origin",
  });
  if (res.ok || res.status === 422 || res.status === 409) return (await res.json()) as FormResult<{ version: number }>;
  throw new Error(`Unexpected status ${res.status}`);
}

export function ProfileForm({ initial }: { initial: ProfileInput }) {
  const t = useErrorMessage();
  const {
    register,
    handleSubmit,
    setError,
    setFocus,
    reset,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<ProfileInput>({
    resolver: zodResolver(profileSchema),
    defaultValues: initial,
    mode: "onBlur", // first validation when the user leaves a field
    reValidateMode: "onChange", // once invalid, clear the error as soon as it is fixed
  });

  const onSubmit = handleSubmit(async (values) => {
    const idempotencyKey = crypto.randomUUID();
    try {
      const result = await saveProfile(values, idempotencyKey);
      if (result.ok) {
        reset(values); // new baseline: isDirty becomes false
        return;
      }
      const entries = Object.entries(result.fieldErrors);
      for (const [path, codes] of entries) {
        setError(path as keyof ProfileInput, { type: "server", message: codes[0] });
      }
      if (result.formErrors.length > 0) setError("root.server", { type: "server", message: result.formErrors[0] });
      if (entries.length > 0) setFocus(entries[0][0] as keyof ProfileInput);
    } catch (error) {
      setError("root.server", { type: "network", message: "network_error" });
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate>
      {errors.root?.server && <p role="alert">{t(errors.root.server.message ?? "unknown")}</p>}

      <label htmlFor="displayName">Display name</label>
      <input
        id="displayName"
        autoComplete="nickname"
        aria-invalid={errors.displayName ? true : undefined}
        aria-describedby={errors.displayName ? "displayName-error" : undefined}
        {...register("displayName")}
      />
      {errors.displayName && (
        <p id="displayName-error" className="field-error">
          {t(errors.displayName.message ?? "invalid", { field: "displayName" })}
        </p>
      )}

      <button type="submit" aria-disabled={isSubmitting || !isDirty}>
        {isSubmitting ? "Saving…" : "Save"}
      </button>
    </form>
  );
}
```

`handleSubmit` focuses the first invalid field on a client-side failure by default; the explicit `setFocus` does the same for server-side failures. `isSubmitting` stays true until the async handler settles, which blocks re-entry from Enter-key repeats.

### 4.4 Framework-Agnostic Enhancement (plain DOM)

The same contract without any framework: a real form that posts normally, upgraded with `fetch` when scripts run.

```html
<form id="contact" action="/contact" method="post">
  <input type="hidden" name="idempotencyKey" />
  <div class="field">
    <label for="contact-email">Email</label>
    <input id="contact-email" name="email" type="email" autocomplete="email" required />
    <p id="contact-email-error" class="field-error" hidden></p>
  </div>
  <div class="field">
    <label for="contact-message">Message</label>
    <textarea id="contact-message" name="message" required maxlength="2000" aria-describedby="contact-message-hint"></textarea>
    <p id="contact-message-hint">Up to 2000 characters.</p>
    <p id="contact-message-error" class="field-error" hidden></p>
  </div>
  <p id="contact-status" role="status"></p>
  <button type="submit">Send</button>
</form>
```

```typescript
// enhance-form.ts
import type { FormResult } from "./shared/forms/result";

type Translate = (code: string) => string;

function showFieldError(form: HTMLFormElement, name: string, message: string | null): void {
  const input = form.elements.namedItem(name);
  if (!(input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement || input instanceof HTMLSelectElement)) return;
  const errorEl = form.querySelector<HTMLElement>(`#${CSS.escape(input.id)}-error`);
  if (!errorEl) return;

  const describedBy = new Set((input.getAttribute("aria-describedby") ?? "").split(" ").filter(Boolean));
  if (message) {
    errorEl.textContent = message; // textContent, never innerHTML: messages may contain user input
    errorEl.hidden = false;
    input.setAttribute("aria-invalid", "true");
    describedBy.add(errorEl.id);
  } else {
    errorEl.hidden = true;
    input.removeAttribute("aria-invalid");
    describedBy.delete(errorEl.id);
  }
  if (describedBy.size > 0) input.setAttribute("aria-describedby", [...describedBy].join(" "));
  else input.removeAttribute("aria-describedby");
}

export function enhanceForm(form: HTMLFormElement, t: Translate): void {
  const status = form.querySelector<HTMLElement>("[role=status]");
  const keyInput = form.elements.namedItem("idempotencyKey");
  let inFlight: AbortController | null = null;

  const newKey = () => {
    if (keyInput instanceof HTMLInputElement) keyInput.value = crypto.randomUUID();
  };
  newKey();
  form.noValidate = true; // our messages replace native bubbles only once JS is running

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (inFlight) return; // double-submit guard; the server key is the real protection

    inFlight = new AbortController();
    form.setAttribute("aria-busy", "true");
    if (status) status.textContent = t("sending");

    try {
      const res = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        headers: { Accept: "application/json" },
        credentials: "same-origin",
        signal: inFlight.signal,
      });
      const result = (await res.json()) as FormResult<unknown>;

      for (const el of Array.from(form.elements)) {
        if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) showFieldError(form, el.name, null);
      }
      if (result.ok) {
        form.reset();
        newKey(); // a new intent gets a new key
        if (status) status.textContent = t("sent");
        return;
      }
      const entries = Object.entries(result.fieldErrors);
      for (const [name, codes] of entries) showFieldError(form, name, t(codes[0]));
      if (status) status.textContent = t(result.formErrors[0] ?? "fix_errors");
      const first = entries.length > 0 ? form.elements.namedItem(entries[0][0]) : null;
      if (first instanceof HTMLElement) first.focus();
    } catch (error) {
      if (status) status.textContent = t("network_error"); // key is kept, so a retry is deduplicated
    } finally {
      inFlight = null;
      form.removeAttribute("aria-busy");
    }
  });
}
```

### 4.5 Async Field Validation (debounced, abortable, advisory)

```typescript
const AVAILABILITY_DEBOUNCE_MS = 400; // starting point: long enough to skip most intermediate keystrokes

export function createAvailabilityChecker(endpoint: string) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let controller: AbortController | undefined;

  return function check(value: string, onResult: (state: "checking" | "available" | "taken" | "unknown") => void): void {
    clearTimeout(timer);
    controller?.abort(); // an older response must never overwrite a newer one
    if (value.length < 3) return;

    timer = setTimeout(async () => {
      controller = new AbortController();
      onResult("checking");
      try {
        const res = await fetch(`${endpoint}?value=${encodeURIComponent(value)}`, { signal: controller.signal });
        if (!res.ok) return onResult("unknown"); // rate-limited or failing: do not block the user
        const body = (await res.json()) as { available: boolean };
        onResult(body.available ? "available" : "taken");
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) onResult("unknown");
      }
    }, AVAILABILITY_DEBOUNCE_MS);
  };
}
```

Rules: an "unknown" result never blocks submission; the server repeats the check transactionally at submit. Rate-limit the endpoint. Do not offer a live existence check for email addresses on sign-up or password reset — it is an account-enumeration oracle; respond identically whether or not the address exists.

### 4.6 Accessible Error Presentation

| Requirement | Implementation | Relevant WCAG success criterion |
| :--- | :--- | :--- |
| Every control has a visible, associated label | `<label for>`; placeholders are not labels | 3.3.2 Labels or Instructions |
| Errors identified in text | Message element next to the field; never colour or icon alone | 3.3.1 Error Identification |
| Error is tied to its field | `aria-describedby` → error id; `aria-invalid="true"` | 3.3.1 |
| The fix is suggested | "Enter a date after 1 March", not "Invalid" | 3.3.3 Error Suggestion |
| Errors are announced | On submit: focus the summary or the first invalid field. Inline on blur: the description is read when the field is next focused; use a polite live region sparingly | 4.1.3 Status Messages |
| Consequential submissions are reversible or confirmed | Review step, confirmation, or undo for legal/financial/data-deleting actions | 3.3.4 Error Prevention |
| Do not make users re-enter known information | Carry values across steps; offer "same as shipping" | 3.3.7 Redundant Entry |
| Group related controls | `<fieldset>` + `<legend>` for radio and checkbox groups; the group error is referenced from the fieldset | 1.3.1 Info and Relationships |
| Required state is exposed | `required` attribute (or `aria-required`), plus a visible indicator explained in text | 3.3.2 |

Further rules: do not set `aria-invalid` before the user has had a chance to fill the field; do not clear a field because it was invalid; keep hints (`aria-describedby` hint text) present before the error occurs so format requirements are known up front; use correct `autocomplete` tokens so browsers and password managers can fill; and never block paste into password or one-time-code fields.

### 4.7 Multi-Step / Wizard State

Structure: one schema per step, a merged schema for the final submit, and flow state separate from field state.

```typescript
// shared/schemas/checkout.ts
import { z } from "zod";

export const shippingStep = z.object({
  fullName: z.string().trim().min(1, "required"),
  addressLine1: z.string().trim().min(1, "required"),
  postalCode: z.string().trim().min(1, "required"),
  country: z.string().length(2, "invalid_country"),
});

export const deliveryStep = z.object({
  method: z.enum(["standard", "express"], { message: "required" }),
});

export const checkoutSteps = [
  { id: "shipping", schema: shippingStep },
  { id: "delivery", schema: deliveryStep },
] as const;

/** The server validates the whole payload again; step-by-step client success is not trusted. */
export const checkoutSchema = shippingStep.merge(deliveryStep);
export type CheckoutDraft = Partial<z.input<typeof checkoutSchema>>;
```

```typescript
// features/checkout/wizard.ts — pure flow logic, unit-testable without a UI
import { checkoutSteps, type CheckoutDraft } from "@/shared/schemas/checkout";
import { parseWith } from "@/shared/forms/parse";
import type { FieldErrors } from "@/shared/forms/result";

export interface WizardState {
  stepIndex: number;
  draft: CheckoutDraft;
  errors: FieldErrors;
}

export type WizardEvent =
  | { type: "NEXT"; values: Record<string, unknown> }
  | { type: "BACK"; values: Record<string, unknown> }
  | { type: "GOTO"; stepIndex: number };

/** Highest step the user may open: the first step whose data does not validate. */
export function furthestReachableStep(draft: CheckoutDraft): number {
  const firstInvalid = checkoutSteps.findIndex((step) => !step.schema.safeParse(draft).success);
  return firstInvalid === -1 ? checkoutSteps.length - 1 : firstInvalid;
}

export function wizardReducer(state: WizardState, event: WizardEvent): WizardState {
  switch (event.type) {
    case "NEXT": {
      const draft = { ...state.draft, ...event.values };
      const result = parseWith(checkoutSteps[state.stepIndex].schema, draft);
      if (!result.ok) return { ...state, draft, errors: result.fieldErrors };
      return { stepIndex: Math.min(state.stepIndex + 1, checkoutSteps.length - 1), draft, errors: {} };
    }
    case "BACK":
      // Going back never validates and never discards what was typed.
      return { stepIndex: Math.max(state.stepIndex - 1, 0), draft: { ...state.draft, ...event.values }, errors: {} };
    case "GOTO":
      return event.stepIndex <= furthestReachableStep(state.draft)
        ? { ...state, stepIndex: event.stepIndex, errors: {} }
        : state;
  }
}
```

Wizard rules:

- **Put the step in the URL** (`/checkout/delivery` or `?step=delivery`) so Back/Forward and reload behave; guard deep links with `furthestReachableStep` and redirect to the first incomplete step.
- **Persist the draft** (§4.9) so a reload does not restart the flow. Never persist payment card data or passwords.
- **Move focus to the new step's heading** on step change and announce progress ("Step 2 of 3: Delivery"); otherwise screen-reader users do not know the content changed.
- **Where to keep the draft**: client-only for short anonymous flows; server-side (a draft resource, saved per step) when the flow is long, resumable across devices, or each step has server-side validation such as address verification.
- **Final submit sends everything** and the server validates the full schema; step-level validation exists for UX.

### 4.8 Pending and Optimistic UI

| Situation | Pattern |
| :--- | :--- |
| Any submission | Immediate pending indication on the trigger (text change plus `aria-busy`), within one frame of the click |
| Navigation after submit | Keep the form visible and pending until the redirect; do not flash an empty state |
| Low-risk, almost-always-succeeding action (add comment, toggle, rename) | Optimistic: show the result at once, reconcile or roll back on response |
| High-stakes or often-failing action (payment, booking, permission change) | Not optimistic: explicit pending, then confirmed result |
| Slow submission | After a few seconds, add a message that work continues; offer cancel only if the server can honour it |

```tsx
"use client";
import { useOptimistic, useRef } from "react";
import { addCommentAction } from "./actions";

interface Comment {
  id: string;
  body: string;
  pending?: boolean;
}

export function CommentThread({ comments }: { comments: Comment[] }) {
  const formRef = useRef<HTMLFormElement>(null);
  const [optimisticComments, addOptimistic] = useOptimistic(
    comments,
    (current: Comment[], body: string): Comment[] => [...current, { id: `pending-${current.length}`, body, pending: true }]
  );

  async function submit(formData: FormData) {
    const body = String(formData.get("body") ?? "").trim();
    if (!body) return;
    addOptimistic(body); // shown immediately; discarded automatically when the action settles
    formRef.current?.reset();
    await addCommentAction(formData); // revalidates `comments`; on failure the optimistic row disappears
  }

  return (
    <>
      <ul>
        {optimisticComments.map((c) => (
          <li key={c.id} aria-busy={c.pending ? true : undefined}>
            {c.body}
          </li>
        ))}
      </ul>
      <form ref={formRef} action={submit}>
        <label htmlFor="comment-body">Add a comment</label>
        <textarea id="comment-body" name="body" required maxLength={2000} />
        <button type="submit">Post</button>
      </form>
    </>
  );
}
```

On optimistic failure, the user's text has already been cleared from the input. Restore it (or keep a failed row with a retry control) and announce the failure; silently dropping the row loses their work.

### 4.9 File Inputs

```typescript
// features/upload/validate-file.ts — UX pre-checks only; the server re-validates everything
const MAX_FILE_BYTES = 10 * 1024 * 1024; // must match the server and proxy limits, or users hit an opaque 413
const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp", "application/pdf"] as const;

export function precheckFile(file: File): string | null {
  if (file.size === 0) return "file_empty";
  if (file.size > MAX_FILE_BYTES) return "file_too_large";
  if (!ACCEPTED_TYPES.includes(file.type as (typeof ACCEPTED_TYPES)[number])) return "file_type_not_allowed";
  return null;
}

/** fetch() does not report upload progress in all browsers; XMLHttpRequest does. */
export function uploadWithProgress(
  url: string,
  file: File,
  onProgress: (fraction: number) => void,
  signal: AbortSignal
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    xhr.setRequestHeader("Content-Type", file.type);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error(`Upload failed: ${xhr.status}`)));
    xhr.onerror = () => reject(new Error("Upload network error"));
    xhr.onabort = () => reject(new DOMException("Upload aborted", "AbortError"));
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(file);
  });
}
```

| Decision | Guidance |
| :--- | :--- |
| Through your server vs direct to object storage | Small files: multipart to your endpoint is simplest. Large files or high volume: request a short-lived presigned upload URL, upload directly, then submit the resulting object key with the form |
| When to upload | On selection (so submit is fast and errors appear early) for large files; with the form for small ones. Uploads on selection need orphan cleanup for abandoned forms |
| `accept` attribute | A picker hint only. `file.type` is derived from the extension and is equally untrustworthy. The server checks magic bytes, size, and (for images) re-encodes (`R-074`) |
| Previews | `URL.createObjectURL(file)`; revoke the URL when the preview is removed |
| No-JS path | `<form enctype="multipart/form-data">` must still work |
| After a failed validation round trip | Browsers do not allow repopulating a file input. Upload first and carry the object key, or tell the user to reselect |
| Accessibility | Keep a real `<input type="file">` (visually styled, not `display: none`), labelled; announce selection, progress, and errors via a status region; drag-and-drop is an addition, not the only path |

### 4.10 Autosave, Draft Recovery and Unsaved-Changes Protection

```typescript
// shared/forms/draft.ts
const DRAFT_VERSION = 1; // bump when field names or shapes change; old drafts are then discarded
const DRAFT_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000; // starting point: long enough to resume, short enough to limit exposure
const AUTOSAVE_DEBOUNCE_MS = 800;

interface StoredDraft {
  v: number;
  savedAt: number;
  values: Record<string, string>;
}

const NEVER_PERSIST = /pass|card|cvc|cvv|ssn|secret|token|otp/i;

export function saveDraft(key: string, form: HTMLFormElement): void {
  const values: Record<string, string> = {};
  for (const [name, value] of new FormData(form).entries()) {
    if (typeof value === "string" && !NEVER_PERSIST.test(name)) values[name] = value;
  }
  try {
    const draft: StoredDraft = { v: DRAFT_VERSION, savedAt: Date.now(), values };
    localStorage.setItem(key, JSON.stringify(draft));
  } catch (error) {
    // Storage unavailable or full: autosave is best-effort and must never break typing.
    reportNonFatal("draft_save_failed", error);
  }
}

export function loadDraft(key: string): StoredDraft | null {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const draft = JSON.parse(raw) as StoredDraft;
    const expired = Date.now() - draft.savedAt > DRAFT_MAX_AGE_MS;
    if (draft.v !== DRAFT_VERSION || expired) {
      localStorage.removeItem(key);
      return null;
    }
    return draft;
  } catch (error) {
    reportNonFatal("draft_load_failed", error);
    return null;
  }
}

export function clearDraft(key: string): void {
  try {
    localStorage.removeItem(key);
  } catch (error) {
    reportNonFatal("draft_clear_failed", error);
  }
}

export function attachAutosave(key: string, form: HTMLFormElement): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const schedule = () => {
    clearTimeout(timer);
    timer = setTimeout(() => saveDraft(key, form), AUTOSAVE_DEBOUNCE_MS);
  };
  const flush = () => {
    if (document.visibilityState === "hidden") saveDraft(key, form); // last reliable moment before the tab may be discarded
  };
  form.addEventListener("input", schedule);
  document.addEventListener("visibilitychange", flush);
  return () => {
    clearTimeout(timer);
    form.removeEventListener("input", schedule);
    document.removeEventListener("visibilitychange", flush);
  };
}
```

Draft rules:

- **Scope the key** to user, form, and record (`draft:USER_ID:invoice:INVOICE_ID`) so drafts never cross accounts on a shared device; clear all drafts on sign-out.
- **Offer, do not impose.** On load, if a draft exists and differs from the server values, show "Restore unsaved changes from 14:02?" with restore and discard. Silent restoration over newer server data causes overwrites.
- **Clear on successful submit**, after the server confirms.
- **Server-side autosave** (documents, long applications) needs concurrency control: send the record `version` (or `If-Match` with an ETag) and handle `409` by showing the conflict rather than overwriting (`R-112`). Surface a visible save state: "Saving…", "Saved", "Offline — changes kept on this device".
- **Unsaved-changes prompt**: register `beforeunload` only while the form is dirty and remove it once clean (a permanent handler degrades navigation and back/forward-cache eligibility). Intercept in-app route changes through the router's blocking API. The browser controls the prompt text.

### 4.11 Double-Submit Protection

Client guards reduce duplicates; only the server can prevent them.

| Layer | Mechanism | Stops |
| :--- | :--- | :--- |
| Client | Pending state on the trigger; ignore re-entry while in flight | Double clicks, Enter-key repeat |
| Client | Idempotency key generated once per intent, reused on retry, rotated after success | Lets the server recognise retries |
| Server | Atomic claim of the key (unique constraint or `SET NX` with expiry); replay returns the stored outcome | Network retries, replays, two tabs |
| Server | Post/Redirect/Get after success | Reload and Back resubmission |
| Database | Natural unique constraints (one active subscription per account, unique order reference) | Everything the layers above missed |

Generate the key when the form is rendered or when the user starts the intent — not inside the submit handler on each attempt, or every retry gets a fresh key and deduplication never triggers. The key's server-side retention window should exceed your longest realistic client retry horizon; see `../backend/api-design.md` for the server side of idempotency.

### 4.12 Localized Error Messages

Schemas emit codes; the UI layer turns codes into sentences in the active locale (`R-139`). This keeps the shared schema free of UI strings and lets server errors use the same catalogue.

```typescript
// shared/forms/messages.ts
type Params = Record<string, string | number>;
type Catalog = Record<string, string>;

const catalogs: Record<string, Catalog> = {
  en: {
    required: "Enter {label}.",
    invalid_email: "Enter an email address in the format name@domain.com.",
    password_too_short: "Use at least {min} characters.",
    passwords_differ: "The passwords do not match.",
    email_unavailable: "This email cannot be used. Sign in or use another address.",
    network_error: "We could not reach the server. Check your connection and try again.",
    unknown: "Something went wrong. Try again.",
  },
  de: {
    required: "{label} eingeben.",
    invalid_email: "E-Mail-Adresse im Format name@domain.com eingeben.",
    password_too_short: "Mindestens {min} Zeichen verwenden.",
    passwords_differ: "Die Passwörter stimmen nicht überein.",
    email_unavailable: "Diese E-Mail-Adresse kann nicht verwendet werden.",
    network_error: "Der Server ist nicht erreichbar. Verbindung prüfen und erneut versuchen.",
    unknown: "Etwas ist schiefgelaufen. Bitte erneut versuchen.",
  },
};

export function createTranslator(locale: string, labels: Record<string, string>) {
  const catalog = catalogs[locale] ?? catalogs.en;
  return (code: string, params: Params & { field?: string } = {}): string => {
    const template = catalog[code] ?? catalogs.en[code] ?? catalog.unknown;
    const withLabel: Params = { ...params, label: params.field ? (labels[params.field] ?? params.field) : "" };
    return template.replace(/\{(\w+)\}/g, (_match, name: string) => String(withLabel[name] ?? ""));
  };
}
```

Rules: an unknown code falls back to a generic message and is logged — it never renders the raw code or a server stack trace to the user. Messages with counts need real plural handling (ICU MessageFormat; see `internationalization-localization.md`), not string concatenation. Validate locale-sensitive input with locale-aware parsing: decimal separators, date order, postal-code and phone formats differ by region, and names do not follow a universal pattern — avoid restrictive regexes on human names and addresses. Field labels inserted into messages must themselves be translated and may need grammatical variants in some languages; where that matters, write a dedicated message per field instead of interpolating a label.

---

## 5. Security & Performance Considerations

### 5.1 Security

| Concern | Guidance |
| :--- | :--- |
| **Trust boundary** | Every rule that matters runs on the server. Hidden inputs, disabled fields, `maxlength`, and select options are all user-editable (`R-053`, `R-060`) |
| **Mass assignment** | Parse into an explicit schema and persist only parsed keys. Use strict object schemas (reject or strip unknown keys) so a posted `role=admin` goes nowhere |
| **CSRF** | Cookie-authenticated mutations need `SameSite` cookies plus a CSRF token or origin check (`R-072`). Framework server actions typically include an origin check; verify what yours does rather than assuming. See `frontend-security.md` |
| **XSS via echoed values and messages** | Render returned values and messages as text. Never interpolate user input into HTML strings or `innerHTML` |
| **Account enumeration** | Sign-up, sign-in, and reset forms must not reveal whether an identifier exists, in message text, status code, or response time |
| **Sensitive fields** | Never echo passwords back, never persist them in drafts, never log form bodies wholesale. Use `autocomplete="new-password"` / `current-password` / `one-time-code` correctly; do not disable password managers |
| **File uploads** | Client checks are cosmetic. Server validates content, size, and count; stores outside the web root or in object storage; serves with a safe `Content-Type` and `Content-Disposition` (`R-074`) |
| **Abuse** | Rate-limit submission and async-validation endpoints. Prefer invisible signals (honeypot field, timing, rate limits) before challenges; any challenge must have an accessible alternative |
| **Schema denial-of-service** | Bound string lengths, array sizes, and nesting in the schema; avoid catastrophic-backtracking regexes on user input; enforce a request body size limit before parsing |
| **Error detail** | Field errors describe the input, not the system. No SQL errors, stack traces, or internal identifiers in responses |

### 5.2 Performance

- **Re-render scope.** A controlled form with state at the root re-renders every field per keystroke. Prefer uncontrolled inputs or per-field subscriptions; subscribe to form state (dirty, errors) only in the components that display it.
- **Validation cost.** Running a full schema on every keystroke of a large form is measurable on slow devices. Validate the changed field on blur/change, and the full schema on submit.
- **Bundle cost.** Schema library, resolver, and form library ship to the client. Keep server-only refinements (anything importing heavy dependencies) out of the shared module, and lazy-load rarely used forms and steps.
- **Async validation.** Debounce, abort superseded requests, and cache recent answers briefly; without this, a typed username issues a request per character.
- **Interaction latency.** Submit handlers should paint the pending state before doing synchronous work (serialization, large client validation) so the click is acknowledged within a frame; see `web-performance.md`.
- **Layout stability.** Reserve space for inline errors or let them push content only below the field, so appearing messages do not shift what the user is about to click.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Client-only validation** | "The form already checks it" | Direct API calls bypass every rule | Server re-parses with the shared schema; database constraints backstop |
| **Two rule sets** | Hand-written client checks plus separate server checks | Rules drift; users pass the form and fail the API | One schema module imported by both |
| **Validating on every keystroke from the start** | `mode: "onChange"` everywhere | Errors shown while the user is still typing | First validation on blur or submit; re-validate on change afterwards |
| **Placeholder as label** | Visual minimalism | Label vanishes on input; low contrast; not reliably announced | Visible `<label>`; placeholder only for an example |
| **Errors by colour only** | Red border, no text | Invisible to colour-blind and screen-reader users | Text message + `aria-invalid` + `aria-describedby` |
| **Disabled submit until valid** | Attempt to prevent errors | Users cannot discover what is wrong; disabled buttons are skipped by keyboard focus | Keep submit enabled; validate on submit and explain |
| **`<div onClick>` instead of `<form>`** | Treating forms as click handlers | No Enter-to-submit, no autofill, nothing before hydration | Real `<form>` with `action`; enhance on top |
| **Generic server error banner** | No path-keyed error contract | User must guess which field failed | `fieldErrors` keyed by path, mapped onto fields |
| **Clearing the form on failure** | Full reload without echoing values, or `reset()` in the wrong branch | User retypes everything | Echo values (except secrets); reset only on success |
| **New idempotency key per attempt** | Key generated inside the submit handler | Retries are treated as new requests; duplicates created | Key per intent, reused until success |
| **Trusting `file.type` / `accept`** | Assuming the browser validated the file | Malicious or wrong-type uploads accepted | Server-side content inspection |
| **Draft restored silently over newer data** | Autosave without versioning | Older local values overwrite server changes | Offer restore; version check on save |
| **Persisting secrets in drafts** | Serialising the whole form | Passwords or card data in web storage | Deny-list sensitive fields; never persist them |
| **Async check treated as authoritative** | "Username available" tick trusted at submit | Race: taken between check and submit, raw unique-constraint error | Server re-check; map the conflict to the field |
| **Unbounded `beforeunload`** | Handler registered permanently | Prompts on clean forms; back/forward cache disabled | Register only while dirty |
| **Step validation only on the client** | Wizard trusts earlier steps | Crafted final request skips step rules | Server validates the full merged schema |
| **Strict regex on names, phones, addresses** | Assumed local formats | Real users rejected | Minimal constraints; locale-aware libraries where needed |
| **Raw codes or English strings from the server shown to users** | No message catalogue | Untranslated or cryptic errors | Codes mapped through the locale catalogue with a safe fallback |

---

## 7. Verification Checklist

- [ ] Each form's rules live in one schema module imported by both client and server; the server parses every submission with it.
- [ ] Server-only rules (uniqueness, authorization, limits) return path-keyed field errors that the UI renders on the specific field.
- [ ] The form is a real `<form>` and completes its primary task with JavaScript disabled or failed (where the product requires it), with values echoed back on error.
- [ ] First validation of a field happens on blur or submit; errors clear on change once fixed.
- [ ] Every control has a visible associated label; errors are text, linked with `aria-describedby`, flagged with `aria-invalid`, and announced; focus moves to the summary or first invalid field after a failed submit.
- [ ] Keyboard-only and screen-reader passes completed for the happy path and at least one error path.
- [ ] `autocomplete`, `inputmode`, and `type` are set correctly; paste is not blocked.
- [ ] Submissions show a pending state within a frame; optimistic updates are limited to low-risk actions and restore user input on failure.
- [ ] Each intent carries an idempotency key reused across retries; the server deduplicates; success ends in a redirect.
- [ ] Multi-step flows keep the step in the URL, guard deep links, preserve data on Back, manage focus on step change, and validate the full payload server-side.
- [ ] File inputs pre-check size and type for UX, show progress, work via plain multipart, and are re-validated by content on the server.
- [ ] Drafts are scoped per user and record, versioned, expiring, exclude sensitive fields, are offered (not forced) on return, and are cleared on success and sign-out.
- [ ] Server autosave uses optimistic concurrency and surfaces conflicts.
- [ ] Error messages come from a locale catalogue keyed by stable codes, with plural-safe formatting and a generic fallback.
- [ ] Schemas bound string lengths and collection sizes; unknown keys are stripped or rejected; cookie-authenticated mutations have CSRF protection.
- [ ] Tests cover: schema unit tests (valid, invalid, boundary), server handler rejecting a payload that bypasses the client, duplicate submission producing one effect, and an end-to-end error-path run.

<!-- devskill:eof path=sections/frontend/forms-validation.md read-check=aa9f7d -->
