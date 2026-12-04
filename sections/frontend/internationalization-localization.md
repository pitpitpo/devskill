# 🌍 Internationalization & Localization Engineering (`internationalization-localization.md`)

> **Capability Focus**: ICU MessageFormat (plurals, select, ordinals), locale negotiation and routing, `Intl` formatting APIs, RTL and logical CSS, text expansion, translation workflow and key hygiene, lazy-loaded catalogs, time zones, pseudo-localization, multilingual SEO (`hreflang`)  
> **Version Policy**: Evergreen standard — CLDR data, `Intl` API coverage, and i18n library APIs evolve; verify current runtime support and library releases before relying on a specific feature (`R-281`, `R-282`).  
> **Classification**: Frontend Engineering — Cross-Cutting Product Globalization  
> **Applicability**: Frontend and Full-Stack Engineers, Design-System Teams, Localization Managers  
> **Governing Rules**: **R-038**, **R-129**, **R-136**, **R-139**, **R-141**, **R-220**  
> **Prerequisites**: Unicode and BCP 47 language tags, CSS layout, HTTP content negotiation, accessibility fundamentals (`accessibility.md`)  

---

## 1. Title, Metadata & Scope

**Internationalization (i18n)** is the engineering that makes a product adaptable: externalized strings, locale-aware formatting, direction-agnostic layout. **Localization (l10n)** is the adaptation itself: translations, formats, imagery, legal text for a specific market. i18n is done once in code; l10n is done per locale, continuously, mostly by people who are not engineers.

Retrofitting i18n is expensive because the defects are structural, not cosmetic:

1. **Concatenated sentences** (`"You have " + n + " items"`) cannot be translated: word order, plural forms, and agreement differ per language.
2. **Hand-rolled formatting** (`toFixed(2)`, `MM/DD/YYYY`, `"$" + amount`) is wrong for most of the world.
3. **Physical CSS** (`margin-left`, `text-align: left`) breaks in right-to-left scripts.
4. **Fixed-width UI** truncates or overflows when text grows in translation.
5. **Locale conflated with language, region, currency, or time zone**: a French speaker in Canada paying in CAD while travelling in Tokyo has four independent settings.
6. **One URL for all languages**: not shareable, not cacheable, not indexable.

**In scope**: message formatting, locale selection, formatting APIs, bidirectional layout, the translation pipeline, catalog delivery, time zones, testing, SEO. **Out of scope**: machine-translation vendor selection, legal and tax localization, and currency *conversion* (a pricing concern; this document only covers *display*).

---

## 2. Core Philosophy & Golden Rules

> **Golden Rule**: *Never build a sentence in code. A message is a complete, translatable unit with named placeholders; grammar belongs to translators and formatting belongs to the platform's locale data.*

1. **Every user-visible string comes from a catalog** (`R-139`) — including `alt` text, `aria-label`, `title`, placeholders, validation errors, emails, and push notifications.
2. **One message, one complete thought.** No splitting a sentence across keys, no reusing a word ("Open") in two contexts; the same English word translates differently as verb and adjective.
3. **Let the message format handle grammar.** Plurals, ordinals, and gender go through ICU MessageFormat, with the full sentence inside each branch.
4. **Format with `Intl`, never by hand.** Dates, numbers, currencies, lists, relative times, and sorting come from locale data, which already encodes the rules for hundreds of locales.
5. **Locale, region, currency, and time zone are separate inputs.** Do not derive one from another except as an initial guess the user can override.
6. **Layout is direction-agnostic.** Use logical properties (`inline-start`, `block-end`) so one stylesheet serves LTR and RTL.
7. **Design for growth.** Containers flex with content; nothing depends on English string length.
8. **Locale is explicit and URL-addressable.** Detection suggests; the URL (or a stored preference) decides; the user can always change it.
9. **The source language is just another locale.** Developers ship source-language strings in the same catalog format, so there is no privileged code path.
10. **Missing translations degrade, never crash.** Fall back through the locale chain to the source language and record the gap.

---

## 3. Architecture & Locale Resolution Flow (diagram)

```text
 Request ─► ┌─────────────────────── LOCALE RESOLUTION (server / edge) ───────────────────────┐
            │ 1. URL: /de/... path prefix, subdomain, or ccTLD      (explicit — always wins)   │
            │ 2. Stored preference: account setting, then cookie    (explicit, remembered)     │
            │ 3. Accept-Language header, matched to supported set   (a hint — first visit)     │
            │ 4. Default locale                                                                │
            └──────────────────────────────────────┬────────────────────────────────────────────┘
                                                   ▼
            ┌───────────────── per-request i18n context (never a module global) ───────────────┐
            │ locale: "de-AT"   direction: ltr   timeZone: "Europe/Vienna"   currency: "EUR"   │
            │ messages: de-AT ─► de ─► en (fallback chain), only the namespaces this route uses │
            └───────────────┬────────────────────────────────────────────┬─────────────────────┘
                            ▼                                            ▼
        Server render: <html lang dir>, formatted text,     Client: same locale + timeZone + messages
        hreflang alternates, Content-Language                (serialized) ─► identical hydration output
                            │                                            │
                            └────── further namespaces lazy-loaded on navigation ──────┘

 Translation pipeline (build time):
 source code ─► extract ─► source catalog ─► TMS / translators ─► locale catalogs ─► CI lint ─► compile ─► per-locale chunks
```

### 3.1 Decision Tables

**URL strategy for locales**

| Strategy | Example | Advantages | Costs | Choose when |
| :--- | :--- | :--- | :--- | :--- |
| Path prefix | `site.example/de/preise` | One domain and deployment; simple; shareable; cache-friendly | Locale prefix on every route | Default choice for most products |
| Subdomain | `de.site.example` | Can route to regional infrastructure | DNS/TLS per locale; cookies and auth need care across subdomains | Regional hosting or separate teams per market |
| Country-code domain | `site.de` | Strongest geographic signal; local trust | Separate domains to buy, secure, and build authority for; cross-domain sessions | Distinct per-country businesses |
| Cookie/header only, same URL | `site.example/pricing` | No URL changes | Not shareable or indexable per language; caches need `Vary`; crawlers see one language | Authenticated apps with no SEO need |
| Query parameter | `?lang=de` | Trivial | Easily dropped; weak for SEO and caching | Avoid for public pages |

Decide whether the default locale is prefixed (`/en/…`) or bare (`/…`). Prefixing everything is more uniform; a bare default keeps existing URLs stable. Either way, pick one and redirect the other to it so there is a single canonical URL per page per locale.

**Message format and library**

| Need | Choose |
| :--- | :--- |
| Plurals, gender, ordinals with full translator control; interoperability with translation tools | ICU MessageFormat via a library that implements it (FormatJS / `react-intl`, `next-intl`, `messageformat`, Lingui, and i18next with its ICU plugin) |
| Smallest runtime; messages compiled to functions at build time | A compiling approach (Lingui, Paraglide-style, or precompiled FormatJS ASTs) |
| Type-safe keys and parameters | A library or generator that derives types from the source catalog |
| Server components / SSR without shipping all messages to the client | A library with first-class server rendering that passes only needed namespaces to client components |

A successor syntax, MessageFormat 2, has been developed under Unicode; treat it as something to track and verify tool support before adopting.

**Where to format**

| Value | Format on | Reason |
| :--- | :--- | :--- |
| Static text, numbers, currency | Server (and identically on the client when hydrating) | Locale is known from the request |
| Absolute dates and times | Server *only if* the user's time zone is known (account setting or cookie); otherwise client after mount | The server's zone is not the user's zone |
| Relative times ("3 minutes ago") | Client, or server with a "now" value serialized to the client | Output depends on the current instant; the server's and client's "now" differ |
| User-generated content | Not translated; mark its language with `lang` when known | Screen readers and fonts need the right language |

---

## 4. Concrete Production Code & Patterns

### 4.1 ICU MessageFormat: Plurals, Select, Ordinals

```json
{
  "cart.items": "{count, plural, =0 {Your cart is empty} one {# item in your cart} other {# items in your cart}}",
  "inbox.summary": "{unread, plural, one {You have # unread message} other {You have # unread messages}} in {folder}.",
  "invite.sent": "{gender, select, female {She invited you to her team} male {He invited you to his team} other {They invited you to their team}}",
  "race.place": "You finished {place, selectordinal, one {#st} two {#nd} few {#rd} other {#th}}.",
  "share.summary": "{host} shared {photoCount, plural, one {# photo} other {# photos}} with {guestCount, plural, =0 {nobody} =1 {{guest}} one {{guest} and # other} other {{guest} and # others}}.",
  "order.total": "Total: {amount, number, ::currency/EUR}",
  "terms.agree": "By continuing you agree to our <link>terms of service</link>."
}
```

Rules that keep messages translatable:

- **Whole sentences inside each branch.** `{count, plural, one {# item} other {# items}} in your cart` forces every language to put the count phrase first. Put the entire sentence in each branch.
- **`other` is mandatory**; it is the fallback category in every language.
- **Plural categories are per language**, drawn from `zero`, `one`, `two`, `few`, `many`, `other`. English uses two (`one`, `other`); Russian and Polish use `one`, `few`, `many`, `other`; Arabic uses all six; Japanese and Chinese use only `other`. Translators add the branches their language needs — the source message does not have to list them.
- **`one` does not mean "exactly 1"** in every language (in some it covers 21, 31, …; in French it covers 0 and 1). Use `=0` / `=1` for exact-number special cases such as "empty".
- **`#`** renders the number formatted for the locale; do not interpolate the raw number separately.
- **Gender via `select`** needs an `other` branch and a data source for the value; do not guess gender from names.
- **Rich text** uses tags inside the message (`<link>…</link>`) that the library maps to components, so translators can move the linked words. Never split the sentence into "before link", "link", "after link" keys.
- **Literal braces and apostrophes** have escaping rules in ICU syntax; rely on the library's linter rather than memory.

Usage (FormatJS-style API; other ICU libraries are equivalent):

```tsx
import { FormattedMessage, useIntl } from "react-intl";

export function CartBadge({ count }: { count: number }) {
  const intl = useIntl();
  return (
    <a href="/cart" aria-label={intl.formatMessage({ id: "cart.items" }, { count })}>
      <FormattedMessage id="cart.items" values={{ count }} />
    </a>
  );
}

export function TermsNotice() {
  return (
    <FormattedMessage
      id="terms.agree"
      values={{ link: (chunks) => <a href="/terms">{chunks}</a> }}
    />
  );
}
```

### 4.2 Locale Negotiation

```typescript
// i18n/negotiate.ts — framework-agnostic, runs on server or edge
export const SUPPORTED_LOCALES = ["en", "de", "de-AT", "fr", "pt-BR", "ar", "zh-Hans", "zh-Hant"] as const;
export type Locale = (typeof SUPPORTED_LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "en";
export const LOCALE_COOKIE = "locale";

const RTL_LANGUAGES = new Set(["ar", "he", "fa", "ur"]);
const MAX_ACCEPT_LANGUAGE_LENGTH = 1024; // header is attacker-controlled; bound the work

export function isSupported(tag: string): tag is Locale {
  return (SUPPORTED_LOCALES as readonly string[]).includes(tag);
}

export function directionOf(locale: string): "ltr" | "rtl" {
  return RTL_LANGUAGES.has(new Intl.Locale(locale).language) ? "rtl" : "ltr";
}

/** Parse `Accept-Language: de-AT,de;q=0.9,en;q=0.8` into tags ordered by preference. */
export function parseAcceptLanguage(header: string | null): string[] {
  if (!header) return [];
  return header
    .slice(0, MAX_ACCEPT_LANGUAGE_LENGTH)
    .split(",")
    .map((part) => {
      const [tag, ...params] = part.trim().split(";");
      const q = params.map((p) => p.trim()).find((p) => p.startsWith("q="));
      const weight = q ? Number.parseFloat(q.slice(2)) : 1;
      return { tag: tag.trim(), weight: Number.isFinite(weight) ? weight : 0 };
    })
    .filter((entry) => entry.tag !== "" && entry.tag !== "*" && entry.weight > 0)
    .sort((a, b) => b.weight - a.weight)
    .map((entry) => entry.tag);
}

/** Match one requested tag: exact, then language+script (zh-TW -> zh-Hant), then bare language. */
export function matchLocale(requested: string): Locale | null {
  let locale: Intl.Locale;
  try {
    locale = new Intl.Locale(requested);
  } catch (error) {
    return null; // malformed tag from a header or cookie: treat as "no preference"
  }
  const maximized = locale.maximize(); // fills in likely script and region from CLDR data
  const candidates = [
    locale.baseName,
    `${locale.language}-${maximized.script ?? ""}`,
    `${locale.language}-${maximized.region ?? ""}`,
    locale.language,
  ];
  for (const candidate of candidates) {
    const hit = SUPPORTED_LOCALES.find((s) => s.toLowerCase() === candidate.toLowerCase());
    if (hit) return hit;
  }
  return null;
}

export interface LocaleSources {
  pathLocale: string | null; // first path segment, if it is a locale
  accountLocale: string | null; // signed-in user's saved preference
  cookieLocale: string | null;
  acceptLanguage: string | null;
}

export function resolveLocale(src: LocaleSources): Locale {
  if (src.pathLocale && isSupported(src.pathLocale)) return src.pathLocale;
  for (const explicit of [src.accountLocale, src.cookieLocale]) {
    const hit = explicit ? matchLocale(explicit) : null;
    if (hit) return hit;
  }
  for (const tag of parseAcceptLanguage(src.acceptLanguage)) {
    const hit = matchLocale(tag);
    if (hit) return hit;
  }
  return DEFAULT_LOCALE;
}
```

Routing behaviour built on this:

- **Unprefixed URL** (`/pricing`): resolve, then redirect to `/de/pricing` with a temporary redirect (`302`/`307`), because the target depends on the visitor. Send `Vary: Accept-Language, Cookie` on that redirect so shared caches do not serve one visitor's language to everyone.
- **Prefixed URL** (`/de/pricing`): render it. Never redirect an explicit locale URL away based on headers or IP geolocation — the user or a search crawler asked for that page. If the detected preference differs, show a dismissible suggestion banner instead.
- **Language switcher**: a link to the same page under the other locale that also sets the preference cookie. List each language in its own name ("Deutsch", "日本語"), not flags — flags represent countries, not languages.
- **Document attributes**: `<html lang="de-AT" dir="ltr">` on every response; `lang` on any inline passage in another language.

### 4.3 `Intl` Formatting APIs

`Intl` formatter construction is comparatively expensive; cache instances per `(locale, options)` rather than constructing inside render loops.

```typescript
// i18n/format.ts
const cache = new Map<string, object>();

function memo<T extends object>(key: string, create: () => T): T {
  let hit = cache.get(key) as T | undefined;
  if (!hit) {
    hit = create();
    cache.set(key, hit);
  }
  return hit;
}

export function formatDateTime(instant: Date, locale: string, timeZone: string): string {
  return memo(`dt|${locale}|${timeZone}`, () =>
    new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone })
  ).format(instant);
}

/** Money: amount in minor units (cents) plus an ISO 4217 code. The currency is data, never derived from locale. */
export function formatMoney(minorUnits: bigint | number, currency: string, locale: string): string {
  const fmt = memo(`cur|${locale}|${currency}`, () => new Intl.NumberFormat(locale, { style: "currency", currency }));
  const digits = fmt.resolvedOptions().maximumFractionDigits ?? 2; // 2 for EUR, 0 for JPY, 3 for KWD
  const major = Number(minorUnits) / 10 ** digits; // display only; arithmetic stays in integers or decimals
  return fmt.format(major);
}

export function formatCompact(value: number, locale: string): string {
  return memo(`cmp|${locale}`, () => new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 })).format(value);
}

export function formatPercent(ratio: number, locale: string): string {
  return memo(`pct|${locale}`, () => new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 })).format(ratio);
}

export function formatUnit(value: number, unit: "kilometer" | "kilogram" | "megabyte", locale: string): string {
  return memo(`unit|${locale}|${unit}`, () => new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "short" })).format(value);
}

const RELATIVE_STEPS: ReadonlyArray<[Intl.RelativeTimeFormatUnit, number]> = [
  ["year", 365 * 24 * 60 * 60],
  ["month", 30 * 24 * 60 * 60],
  ["week", 7 * 24 * 60 * 60],
  ["day", 24 * 60 * 60],
  ["hour", 60 * 60],
  ["minute", 60],
  ["second", 1],
];

/** `now` is a parameter so server and client can render the same output. */
export function formatRelative(target: Date, now: Date, locale: string): string {
  const rtf = memo(`rel|${locale}`, () => new Intl.RelativeTimeFormat(locale, { numeric: "auto" }));
  const diffSeconds = Math.round((target.getTime() - now.getTime()) / 1000);
  for (const [unit, seconds] of RELATIVE_STEPS) {
    if (Math.abs(diffSeconds) >= seconds || unit === "second") {
      return rtf.format(Math.round(diffSeconds / seconds), unit);
    }
  }
  return rtf.format(0, "second");
}

export function formatList(items: string[], locale: string, type: "conjunction" | "disjunction" = "conjunction"): string {
  return memo(`list|${locale}|${type}`, () => new Intl.ListFormat(locale, { style: "long", type })).format(items);
}

/** Locale-aware sort: accents, case, and embedded numbers ordered as a native reader expects. */
export function sortByName<T>(rows: readonly T[], getName: (row: T) => string, locale: string): T[] {
  const collator = memo(`col|${locale}`, () => new Intl.Collator(locale, { sensitivity: "base", numeric: true }));
  return [...rows].sort((a, b) => collator.compare(getName(a), getName(b)));
}

/** Truncate by user-perceived characters so emoji and combining sequences are never cut in half. */
export function truncateGraphemes(text: string, max: number, locale: string): string {
  const segmenter = memo(`seg|${locale}`, () => new Intl.Segmenter(locale, { granularity: "grapheme" }));
  const graphemes = Array.from(segmenter.segment(text), (s) => s.segment);
  return graphemes.length <= max ? text : `${graphemes.slice(0, max).join("")}…`;
}

export function languageName(tag: string, displayLocale: string): string {
  const names = memo(`dn|${displayLocale}`, () => new Intl.DisplayNames([displayLocale], { type: "language" }));
  return names.of(tag) ?? tag;
}
```

| Task | API | Common mistake it replaces |
| :--- | :--- | :--- |
| Dates and times | `Intl.DateTimeFormat` (`dateStyle`/`timeStyle` or explicit fields) | Hard-coded patterns such as `DD/MM/YYYY`; day/month order and 12/24-hour clocks vary |
| Numbers | `Intl.NumberFormat` | `toFixed` and regex thousands separators; `1,234.5` vs `1.234,5` vs `1 234,5` |
| Currency | `Intl.NumberFormat` with `style: "currency"` | Prefixing a symbol; position, spacing, and decimals vary per locale and currency |
| Relative time | `Intl.RelativeTimeFormat` | Concatenating "ago" |
| Lists | `Intl.ListFormat` | `join(", ")` plus a hard-coded "and" |
| Plural category | `Intl.PluralRules` (or ICU plural) | `count === 1 ? … : …` |
| Sorting and search comparison | `Intl.Collator` | `Array.prototype.sort()` default (code-unit order: "Z" before "a", "é" after "z") |
| Characters / words | `Intl.Segmenter` | `string.length` and `split(" ")`; some scripts do not use spaces |
| Names of languages, regions, currencies | `Intl.DisplayNames` | Maintaining your own translated country list |
| Case conversion | `toLocaleUpperCase(locale)` | `toUpperCase()`; Turkish dotted/dotless i differ |

Formatting output may contain non-breaking and narrow no-break spaces and locale-specific digits. Never parse a formatted string back into a number, and never compare formatted output byte-for-byte in tests across runtime versions — assert on `formatToParts` or use a pinned runtime.

### 4.4 RTL and Logical CSS

Set direction once on the root from the locale (`<html dir="rtl">`); every layout rule then uses flow-relative properties so no RTL-specific overrides are needed.

```css
/* Physical (breaks in RTL)            ->  Logical (works in both) */
.card {
  margin-inline-start: 1rem;         /* was margin-left */
  padding-inline: 1rem 1.5rem;       /* was padding-left / padding-right */
  padding-block: 0.75rem;            /* was padding-top / padding-bottom */
  border-inline-start: 4px solid var(--accent);  /* was border-left */
  border-start-start-radius: 8px;    /* was border-top-left-radius */
  text-align: start;                 /* was text-align: left */
  inline-size: min(100%, 40rem);     /* was width */
}

.toast {
  position: fixed;
  inset-block-end: 1rem;             /* was bottom */
  inset-inline-end: 1rem;            /* was right */
}

/* Directional icons (back arrow, chevron, progress) mirror; non-directional ones (search, clock, logos) do not. */
[dir="rtl"] .icon-directional {
  transform: scaleX(-1);
}

/* Values that are always LTR even inside RTL text. */
.ltr-value {
  direction: ltr;
  unicode-bidi: isolate;
}
```

```html
<!-- User-generated text of unknown direction: let the browser detect it and isolate it from surroundings -->
<p>Latest comment by <bdi>مريم</bdi>: <span dir="auto">Great work on the release!</span></p>

<!-- Inputs: direction follows what the user types -->
<input type="text" name="title" dir="auto" />

<!-- Phone numbers, code, and URLs stay left-to-right in an RTL page -->
<span class="ltr-value">+44 20 7946 0000</span>
```

RTL rules of thumb:

- Flexbox and grid already follow `dir`; `row` runs right-to-left automatically. Problems come from physical properties, absolute positioning with `left`/`right`, `translateX` animations, and hard-coded gradients or shadows.
- Lint against physical properties in new code (stylelint has logical-property plugins) so regressions are caught in review, not in market.
- Mirror: navigation order, back/forward icons, progress direction, sliders. Do not mirror: media playback controls, clocks, charts' numeric axes unless designed for it, brand logos, digits.
- Mixed-direction strings (an English product name in an Arabic sentence) need isolation (`<bdi>`, `dir="auto"`, or Unicode isolate characters inserted by the formatting library) or punctuation lands in the wrong place.
- Typography: do not letter-space Arabic (it breaks joining); italic and uppercase transforms are meaningless or harmful in many scripts; line height often needs to be larger for scripts with tall glyphs or stacked diacritics; font stacks need a per-script fallback.

### 4.5 Text Expansion and Resilient Layout

Translated text is usually longer than English, and the shorter the string, the larger the relative growth — a one-word button label can more than double, while paragraphs commonly grow by something like a third. These are planning heuristics, not measurements; pseudo-localization (§4.9) is how you test the layout.

| Risk | Resilient pattern |
| :--- | :--- |
| Fixed-width buttons and tabs | Size to content with padding; `min-inline-size` rather than `width`; allow wrapping or an overflow menu |
| Truncation with ellipsis | Avoid for primary labels; if unavoidable, expose the full text (`title` is not enough for keyboard/touch — use a tooltip or expandable pattern) |
| Text in images | Do not embed text in raster images; use live text over the image or per-locale assets |
| Long unbroken words (German compounds) | `overflow-wrap: anywhere` and `hyphens: auto` with a correct `lang` attribute |
| Languages without spaces (Chinese, Japanese, Thai) | Rely on the browser's line breaking with correct `lang`; never split on spaces |
| Fixed heights | Use `min-block-size`; let rows grow |
| Tables with many columns | Allow header wrapping; responsive stacking on small screens (`R-136`) |
| Character limits | Set per locale with the translator, not from English length; count graphemes, not UTF-16 units |

### 4.6 Translation Workflow and Key Hygiene

```text
1. Author     Developer adds a message with a key, a source string, and a description for translators.
2. Extract    A build step collects messages into the source catalog; unused keys are reported.
3. Sync       The source catalog is pushed to the translation management system (TMS) on merge to the main branch.
4. Translate  Translators work with context (description, screenshot, character limit) and translation memory.
5. Pull       Translated catalogs return as commits or pull requests — never edited by hand in parallel.
6. Lint       CI checks syntax, placeholder parity, missing and orphaned keys (script below).
7. Compile    Catalogs are compiled or split per locale and namespace for delivery.
8. Release    Missing translations fall back to the source language; coverage per locale is tracked.
```

Key and message hygiene:

| Rule | Reasoning |
| :--- | :--- |
| Keys are semantic and namespaced: `checkout.payment.submit` | Tells translators where the string appears; allows per-route splitting |
| Never use the English text as the key if the text can change | Editing copy would orphan every translation |
| One key per usage context | "Open" (verb, button) and "Open" (adjective, status) differ in most languages |
| Every message has a translator description | "Button that submits the payment form; max ~20 characters" prevents wrong-sense translations |
| No dynamic key construction (`t("status." + code)`) without an explicit enumerated map | Extraction tools cannot see dynamic keys; they get deleted as unused |
| No string concatenation or sentence fragments | Word order is not portable |
| Placeholders are named, not positional | `{userName}` is self-explanatory and reorderable |
| Changing the meaning of a source string means a new key | Otherwise stale translations stay marked complete |
| Do not translate in code review; do not hand-edit translated files | The TMS is the source of truth for non-source locales |

CI lint for catalogs (flat JSON, one file per locale):

```python
#!/usr/bin/env python3
"""Fail the build when locale catalogs drift from the source catalog."""
import json
import re
import sys
from pathlib import Path

SOURCE_LOCALE = "en"
ICU_KEYWORDS = {"plural", "select", "selectordinal", "number", "date", "time"}
ARGUMENT_RE = re.compile(r"\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]")
TAG_RE = re.compile(r"</?([A-Za-z][A-Za-z0-9]*)>")


def placeholders(message: str) -> set[str]:
    """Argument names and rich-text tag names used by a message."""
    names = {name for name in ARGUMENT_RE.findall(message) if name not in ICU_KEYWORDS}
    return names | {f"<{tag}>" for tag in TAG_RE.findall(message)}


def balanced(message: str) -> bool:
    depth = 0
    for char in message:
        depth += char == "{"
        depth -= char == "}"
        if depth < 0:
            return False
    return depth == 0


def load(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def main(catalog_dir: str) -> int:
    root = Path(catalog_dir)
    source = load(root / f"{SOURCE_LOCALE}.json")
    problems: list[str] = []

    for path in sorted(root.glob("*.json")):
        locale = path.stem
        catalog = load(path)
        for key, message in catalog.items():
            if not balanced(message):
                problems.append(f"{locale}: {key}: unbalanced braces")
        if locale == SOURCE_LOCALE:
            continue
        for key in sorted(catalog.keys() - source.keys()):
            problems.append(f"{locale}: {key}: orphaned (not in source catalog)")
        for key, source_message in source.items():
            translated = catalog.get(key)
            if translated is None:
                continue  # missing keys fall back at runtime; coverage is reported separately
            missing = placeholders(source_message) - placeholders(translated)
            extra = placeholders(translated) - placeholders(source_message)
            if missing or extra:
                problems.append(
                    f"{locale}: {key}: placeholder mismatch (missing={sorted(missing)}, extra={sorted(extra)})"
                )
        covered = sum(1 for key in source if key in catalog)
        print(f"{locale}: {covered}/{len(source)} keys translated")

    for problem in problems:
        print(f"ERROR {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "locales"))
```

The regular expressions above are a pragmatic check, not an ICU parser (they do not understand quoted literals); where your library ships a message linter or compiler, run that as the syntax gate and keep this script for cross-locale parity.

### 4.7 Lazy-Loading Catalogs

Ship one locale, and only the namespaces the current route needs. All locales in one bundle multiplies payload by the number of languages for no user benefit.

```typescript
// i18n/load-messages.ts
import type { Locale } from "./negotiate";
import { DEFAULT_LOCALE } from "./negotiate";

export type Namespace = "common" | "checkout" | "account" | "admin";
type Messages = Record<string, string>;

/** de-AT -> ["de-AT", "de", "en"]: later entries fill gaps left by earlier ones. */
export function fallbackChain(locale: Locale): string[] {
  const language = new Intl.Locale(locale).language;
  return [...new Set([locale, language, DEFAULT_LOCALE])];
}

const loaded = new Map<string, Promise<Messages>>();

function loadOne(locale: string, namespace: Namespace): Promise<Messages> {
  const cacheKey = `${locale}/${namespace}`;
  let pending = loaded.get(cacheKey);
  if (!pending) {
    // The template literal lets the bundler emit one chunk per locale/namespace file.
    pending = import(`../locales/${locale}/${namespace}.json`)
      .then((module: { default: Messages }) => module.default)
      .catch(() => ({})); // a regional override file may legitimately not exist
    loaded.set(cacheKey, pending);
  }
  return pending;
}

export async function loadMessages(locale: Locale, namespaces: readonly Namespace[]): Promise<Messages> {
  const chain = fallbackChain(locale).reverse(); // least specific first, so specific locales overwrite
  const layers = await Promise.all(chain.flatMap((l) => namespaces.map((ns) => loadOne(l, ns))));
  return Object.assign({}, ...layers) as Messages;
}
```

Delivery rules:

- **Server rendering**: load messages on the server, render with them, and serialize only the namespaces that client components on this page use. Server-only components need no client-side messages at all.
- **Client navigation**: load the next route's namespace in parallel with its code chunk, and prefetch both on link hover or viewport entry, so text never appears after the layout.
- **Caching**: catalog chunks are content-hashed and immutable like any other asset; a translation fix is a new hash.
- **Runtime-fetched catalogs** (from a TMS CDN, for over-the-air copy fixes) need a pinned version per release, a bundled fallback, and integrity control — an unpinned remote catalog is remotely editable UI text.
- **`Intl` data**: modern runtimes ship locale data, but coverage differs between browsers and server runtimes; if you polyfill, load polyfill data per locale, on demand.
- **Module-level singletons** for "current locale" are a cross-request leak on the server (`R-141`); keep the i18n context per request.

### 4.8 Time Zones

| Kind of value | Store as | Display in | Example |
| :--- | :--- | :--- | :--- |
| An instant that already happened | UTC timestamp | Viewer's time zone | "Order placed", log entries, message sent |
| A future event at a place | Local wall-clock time + IANA zone ID (derive UTC at read time) | Event's zone, optionally the viewer's too | A meeting at 09:00 `Europe/Berlin` next March |
| A calendar date with no time | Date-only value (`YYYY-MM-DD`), no zone | As written | Birthday, invoice date, public holiday |
| A recurring local time | Local time + zone + recurrence rule | Viewer's or event's zone | "Every weekday 08:30 New York time" |
| A duration | Number + unit | Formatted duration | "45 minutes" |

Rules:

- **Use IANA zone IDs** (`America/Sao_Paulo`), never fixed offsets or abbreviations. An offset does not encode daylight-saving transitions, and abbreviations are ambiguous.
- **Future local events are not safely stored as UTC only**: governments change zone rules, and a pre-computed UTC instant then points at the wrong wall-clock time.
- **Date-only values must not pass through a timestamp.** Parsing `2025-03-10` as a UTC instant and displaying it in a zone west of UTC shows the previous day. Keep them as strings or a plain-date type end to end.
- **The user's zone is a setting**: default from `Intl.DateTimeFormat().resolvedOptions().timeZone` in the browser, persist to the account or a cookie so the server can render correctly, and let the user override it.
- **Calendar arithmetic is not millisecond arithmetic.** "Tomorrow at the same time" is not "+24 hours" across a daylight-saving change; a local day can be 23 or 25 hours; some local times do not exist and some occur twice. Use a calendar-aware API — the `Temporal` API where your runtimes support it (verify, or polyfill), otherwise a maintained date library with time-zone support.
- **Show the zone when it is ambiguous**: for anything scheduled across zones, render the zone name (`timeZoneName: "short"`) or both local times.
- **Week start, weekend days, and calendars vary** by locale; `Intl.Locale` exposes week information in runtimes that support it, and `Intl.DateTimeFormat` supports non-Gregorian calendars via the locale's `-u-ca-` extension.

```typescript
/** Explicit zone on both server and client: identical output, no hydration mismatch. */
export function formatEventTime(instant: Date, locale: string, eventZone: string): string {
  return new Intl.DateTimeFormat(locale, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: eventZone,
    timeZoneName: "short",
  }).format(instant);
}

/** A date-only value rendered without ever converting it to a local instant. */
export function formatPlainDate(isoDate: string, locale: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  const utcNoon = new Date(Date.UTC(year, month - 1, day, 12)); // noon UTC, formatted in UTC: the day cannot shift
  return new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: "UTC" }).format(utcNoon);
}
```

### 4.9 Pseudo-Localization Testing

Pseudo-localization transforms source strings into a fake locale that is still readable by developers but exposes i18n defects immediately, before any translator is involved:

| Transformation | Defect it exposes |
| :--- | :--- |
| Accented look-alike characters (`Account` → `Åççôûñţ`) | Hard-coded strings stay in plain ASCII and stand out; font and encoding gaps appear |
| Padding to lengthen text | Truncation, overflow, fixed widths |
| Start and end markers (`⟦ … ⟧`) | Concatenated fragments show several marker pairs in one sentence; clipped strings lose the end marker |
| A mirrored variant served with `dir="rtl"` | Physical CSS and unmirrored icons |

```typescript
// scripts/pseudo-localize.ts
const ACCENTS: Record<string, string> = {
  a: "å", b: "ƀ", c: "ç", d: "đ", e: "é", g: "ĝ", h: "ĥ", i: "î", k: "ķ", l: "ļ", n: "ñ", o: "ô",
  r: "ŕ", s: "š", t: "ţ", u: "û", w: "ŵ", y: "ý", z: "ž",
  A: "Å", B: "Ɓ", C: "Ç", D: "Đ", E: "É", G: "Ĝ", H: "Ĥ", I: "Î", K: "Ķ", L: "Ļ", N: "Ñ", O: "Ô",
  R: "Ŕ", S: "Š", T: "Ţ", U: "Û", W: "Ŵ", Y: "Ý", Z: "Ž",
};
const EXPANSION_RATIO = 0.4; // planning heuristic for average growth; raise it to stress short labels
const PAD_CHAR = "~";

/**
 * ICU-aware by brace parity: text at even brace depth is literal and gets transformed;
 * odd depth is argument syntax (`{count, plural, one `) and is left untouched, as are
 * rich-text tags and the `#` number token. Quoted ICU literals are not handled.
 */
export function pseudoLocalize(message: string): string {
  let out = "";
  let depth = 0;
  let inTag = false;
  let literalCount = 0;

  for (const char of message) {
    if (char === "{") depth += 1;
    else if (char === "}") depth -= 1;
    else if (char === "<" && depth % 2 === 0) inTag = true;

    const isLiteral = depth % 2 === 0 && !inTag && char !== "}" && char !== "#";
    out += isLiteral ? (ACCENTS[char] ?? char) : char;
    if (isLiteral && /\p{L}/u.test(char)) literalCount += 1;

    if (char === ">" && inTag) inTag = false;
  }

  const padding = PAD_CHAR.repeat(Math.ceil(literalCount * EXPANSION_RATIO));
  return `⟦${out}${padding}⟧`;
}

export function pseudoLocalizeCatalog(source: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(source).map(([key, message]) => [key, pseudoLocalize(message)]));
}
```

How to use it: generate the pseudo catalog in CI under a private-use locale tag (for example `en-XA`, a common convention), expose it in development and preview builds only, run the end-to-end suite and visual-regression snapshots against it, and add a second pass with `dir="rtl"`. Any string on screen without markers is hard-coded; any string with a missing end marker is clipped.

Other tests worth automating: plural branches rendered for 0, 1, 2, 5, 21, and 100 in at least one language with rich plural rules; formatting snapshot tests on a pinned runtime; an accessibility pass in an RTL locale (focus order should follow the mirrored visual order).

### 4.10 Multilingual SEO: `hreflang`

```html
<!-- On https://site.example/de/preise — every locale version carries the same full set, including itself -->
<link rel="canonical" href="https://site.example/de/preise" />
<link rel="alternate" hreflang="en" href="https://site.example/en/pricing" />
<link rel="alternate" hreflang="de" href="https://site.example/de/preise" />
<link rel="alternate" hreflang="de-AT" href="https://site.example/de-at/preise" />
<link rel="alternate" hreflang="pt-BR" href="https://site.example/pt-br/precos" />
<link rel="alternate" hreflang="x-default" href="https://site.example/pricing" />
```

```typescript
// i18n/alternates.ts
import { SUPPORTED_LOCALES, type Locale } from "./negotiate";

const ORIGIN = "https://site.example";

export interface Alternate {
  hreflang: string;
  href: string;
}

/** `pathFor` returns the localized path for a page in a locale, or null if that page is not translated. */
export function buildAlternates(pathFor: (locale: Locale) => string | null, defaultPath: string): Alternate[] {
  const alternates: Alternate[] = [];
  for (const locale of SUPPORTED_LOCALES) {
    const path = pathFor(locale);
    if (path) alternates.push({ hreflang: locale, href: new URL(path, ORIGIN).toString() });
  }
  alternates.push({ hreflang: "x-default", href: new URL(defaultPath, ORIGIN).toString() });
  return alternates;
}
```

Rules:

- **Reciprocal and self-referencing**: if page A lists B, B must list A, and each lists itself. One-directional annotations are ignored.
- **Absolute URLs**, one per language/region; values are a language code optionally followed by a script or region (`pt-BR`, `zh-Hant`). A region alone is not valid.
- **`x-default`** points to the language selector or the fallback page for unmatched users.
- **Canonical points to the same-language page**, never across languages; a cross-language canonical tells search engines to drop the translation.
- **Only list pages that exist and are actually translated.** Do not annotate untranslated pages that render the fallback language under a locale URL — either exclude them or mark them `noindex`.
- **Placement**: `<head>` links, the `Link` HTTP header (for non-HTML such as PDFs), or the XML sitemap. Choose one mechanism and generate it from the route table; hand-maintained sets drift.
- **Localize the whole document**: `<title>`, meta description, Open Graph tags, structured data, and ideally URL slugs.
- **Crawlers generally do not send cookies or a useful `Accept-Language`**, so content must be reachable by URL alone, and automatic redirects must never trap a crawler in one language.

---

## 5. Security & Performance Considerations

### 5.1 Security

| Concern | Guidance |
| :--- | :--- |
| **Translations are untrusted input** | Catalogs are written by third parties and often editable in a vendor tool. Render messages as text; never pass a translated string to `innerHTML` or a raw-HTML escape hatch. Use the library's tag-to-component mapping for rich text |
| **Interpolated values** | Values inserted into messages are escaped by the framework when rendered as text nodes; they are not when the whole message is injected as HTML. Sanitize if raw HTML is truly unavoidable (see `frontend-security.md`) |
| **Locale parameter validation** | The locale from path, cookie, or header selects files and appears in markup. Validate against the supported allow-list before using it in an import path, a redirect target, or an attribute — otherwise it becomes path traversal, open redirect, or injection |
| **Header parsing** | `Accept-Language` is attacker-controlled; bound its length and never reflect it unescaped |
| **Cache poisoning** | Responses that vary by negotiated language on the same URL need `Vary`; better, give each locale its own URL so the cache key is explicit |
| **Bidirectional and homoglyph spoofing** | User-supplied text can contain direction-override characters that visually reorder content (file names, display names, URLs). Isolate user content with `<bdi>`/`dir="auto"` and strip or reject bidi control characters where identity matters |
| **Unicode normalization** | Compare and deduplicate identifiers (usernames, tags) after normalization (NFC or NFKC with case folding), or visually identical strings will be distinct accounts |
| **Over-the-air translation updates** | Pin versions, verify integrity, and review changes: remote catalogs can alter legal text, prices in copy, or link targets without a deploy |
| **Legal and consent text** | Must be reviewed per locale; a fallback to another language may not be legally sufficient — track coverage for these keys specifically |

### 5.2 Performance

- **One locale per bundle**, split by route namespace; measure catalog bytes per route like any other asset (see `web-performance.md`).
- **Precompile messages** where the library allows it, so the ICU parser is not shipped or run in the browser.
- **Cache `Intl` formatters**; constructing them per render in long lists is a measurable cost.
- **Fonts dominate for some scripts.** CJK fonts are megabytes; use `unicode-range` subsetting, system font fallbacks, or per-script font loading, and preload only the font for the active locale.
- **Avoid hydration mismatches**: the server and the client must use the same locale, time zone, and "now". A mismatch forces the client to re-render the subtree and can flash the wrong date.
- **CDN caching**: locale-in-URL lets HTML be cached per locale without `Vary` fragmentation.
- **Do not load all `Intl` polyfill locale data**; load per locale on demand, and only where the runtime lacks it.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **String concatenation** | `t("hello") + ", " + name` | Untranslatable word order; broken grammar | One message with named placeholders |
| **`count === 1` plural logic** | English assumption | Wrong forms in most languages | ICU `plural` / `Intl.PluralRules` |
| **Sentence fragments around a link** | Three keys: before, link, after | Translator cannot reorder; nonsense output | Rich-text tags inside one message |
| **Reusing a key across contexts** | DRY applied to words | Correct in English, wrong elsewhere | One key per context, with description |
| **Locale derived from IP** | "They are in Switzerland, so German" | Wrong language for travellers, expatriates, multilingual countries | `Accept-Language` as a hint; explicit user choice wins |
| **Flags as language icons** | Country conflated with language | Excludes and offends; ambiguous (Spanish, Portuguese, English, Arabic) | Language names in their own language |
| **Currency inferred from locale** | `style: "currency"` with a guessed code | Displays the wrong currency for the price | Currency is part of the price data |
| **Float money formatted by hand** | `"$" + (cents / 100).toFixed(2)` | Wrong symbol placement, separators, and decimals; rounding errors | Integer minor units or decimals for arithmetic (`R-220`); `Intl.NumberFormat` for display |
| **Hard-coded date patterns** | `MM/DD/YYYY` | Ambiguous or wrong for most users | `dateStyle` / `timeStyle` |
| **Server-zone rendering** | Formatting dates without `timeZone` on the server | Times shown in the data centre's zone; hydration mismatch | Explicit user zone, or format on the client |
| **Date-only values as timestamps** | `new Date("2025-03-10")` displayed locally | Off-by-one-day for users west of UTC | Plain-date handling end to end |
| **Fixed offsets stored instead of zone IDs** | Saving `+02:00` | Wrong after daylight-saving changes | IANA zone ID |
| **Physical CSS** | `margin-left`, `float: right`, `left: 0` | Broken RTL layout | Logical properties; lint rule |
| **Mirroring everything in RTL** | Blanket `scaleX(-1)` | Flipped logos, clocks, media controls | Mirror only directional icons |
| **Fixed-width UI sized to English** | Pixel-perfect English mock-ups | Truncation and overflow in other languages | Content-sized components; pseudo-localization tests |
| **Default `sort()` on names** | Code-unit ordering | Accented and non-Latin names in the wrong order | `Intl.Collator` |
| **`toUpperCase()` / `length` / `split(" ")` on user text** | ASCII assumptions | Turkish i bugs, split emoji, broken CJK | Locale-aware case; `Intl.Segmenter` |
| **All locales in one bundle** | Static import of every catalog | Payload grows with every language | Per-locale, per-namespace lazy loading |
| **Dynamic keys** | `t(prefix + value)` | Extraction misses them; keys deleted as unused | Explicit map of enumerated keys |
| **Auto-redirecting explicit locale URLs** | Geo/header redirect on every request | Users cannot reach the language they chose; crawlers index one language | Redirect only unprefixed URLs; suggest, do not force |
| **Missing or one-way `hreflang`** | Hand-maintained tags | Wrong-language pages in search results; duplicate-content dilution | Generated, reciprocal, self-referencing set with `x-default` |
| **Raw key shown on missing translation** | No fallback chain | `checkout.payment.submit` in the UI | Fallback to parent locale, then source; log the gap |
| **Translating by reading only the string** | No context for translators | Wrong sense, wrong length | Descriptions, screenshots, limits in the TMS |
| **Text embedded in images** | Design convenience | Untranslatable, inaccessible | Live text or localized assets |

---

## 7. Verification Checklist

- [ ] No user-visible string is hard-coded: UI text, `aria-label`, `alt`, `title`, placeholders, validation errors, emails, and notifications all come from catalogs.
- [ ] No message is assembled by concatenation; plurals, ordinals, and gendered text use ICU branches containing whole sentences with an `other` case.
- [ ] Every key is semantic, context-specific, and has a translator description; there are no dynamically constructed keys outside an enumerated map.
- [ ] Locale resolution order is URL → saved preference → `Accept-Language` → default; values are validated against the supported list; explicit locale URLs are never auto-redirected.
- [ ] `<html lang>` and `dir` are correct on every response; inline foreign-language passages carry `lang`.
- [ ] Dates, numbers, currency, lists, relative times, and sorting go through `Intl` (or a library built on it); currency codes and time zones come from data, not from the locale.
- [ ] Instants are stored in UTC; future local events store wall time plus IANA zone; date-only values never become timestamps; the user's zone is an overridable setting.
- [ ] Server and client render with the same locale, time zone, and reference "now" (no hydration mismatches on formatted values).
- [ ] Stylesheets use logical properties; a lint rule blocks new physical properties; directional icons mirror in RTL and non-directional ones do not.
- [ ] User-generated text is direction-isolated (`<bdi>` / `dir="auto"`); values such as phone numbers and code stay LTR.
- [ ] The pseudo-locale build shows no unmarked (hard-coded) strings, no clipped end markers, and no overflow on key screens; an RTL pass has been done.
- [ ] Plural rendering is tested for 0, 1, 2, 5, 21, and 100 in at least one language with more than two plural categories.
- [ ] Catalog CI checks pass: valid syntax, placeholder parity with the source, no orphaned keys; per-locale coverage is reported and legal/consent keys are complete.
- [ ] Only the active locale's catalogs for the current route are shipped; catalog chunks are hashed and immutable; fonts are loaded per script.
- [ ] Missing translations fall back through the locale chain to the source language and are logged, never rendered as raw keys.
- [ ] Each localized page emits a generated, reciprocal, self-referencing `hreflang` set with `x-default`, absolute URLs, and a same-language canonical; untranslated pages are excluded.
- [ ] Translated strings are rendered as text (never as raw HTML); bidi control characters are handled for identity-bearing fields.

<!-- devskill:eof path=sections/frontend/internationalization-localization.md read-check=100378 -->
