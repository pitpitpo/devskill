#!/usr/bin/env -S npx tsx
/**
 * dogfood-browser.ts: Multi-viewport live-browser audit harness.
 *
 * Loads each target path of a running application in a real Chromium browser at
 * several viewport sizes and records what a human dogfooder would notice first:
 * uncaught exceptions, console errors, failed or 4xx/5xx requests, a missing
 * <main> landmark, and horizontal overflow. It writes full-page screenshots and
 * a JSON report, and exits non-zero when any finding is recorded.
 *
 * Requirements (in the target project, not bundled here): Node.js, `tsx`, and
 * `@playwright/test` with Chromium installed (`npx playwright install chromium`).
 *
 * Usage:
 *   npx tsx scripts/dogfood-browser.ts --base-url http://localhost:3000 \
 *     --paths /,/login,/settings --out artifacts/dogfood
 *
 * Exit codes: 0 no findings, 1 findings recorded, 2 usage or launch error.
 *
 * Scope: this is a smoke audit. A clean run means none of the checks above
 * fired on the visited pages; it does not establish visual or functional
 * correctness. Review the screenshots, and turn every confirmed defect into a
 * regression spec (see agents/browser-qa-dogfooding.md).
 */
import { chromium, type Browser, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

export interface Viewport {
  readonly name: string;
  readonly width: number;
  readonly height: number;
}

export interface PageAudit {
  readonly path: string;
  readonly viewport: Viewport;
  readonly status: number | null;
  readonly consoleErrors: readonly string[];
  readonly pageErrors: readonly string[];
  readonly failedRequests: readonly string[];
  readonly layoutFindings: readonly string[];
  readonly screenshot: string | null;
  readonly passed: boolean;
}

export interface DogfoodOptions {
  readonly baseUrl: string;
  readonly paths: readonly string[];
  readonly outDir: string;
  readonly viewports: readonly Viewport[];
  readonly timeoutMs: number;
  readonly ignoreRequestPatterns: readonly RegExp[];
}

export interface DogfoodReport {
  readonly baseUrl: string;
  readonly startedAt: string;
  readonly passed: boolean;
  readonly audits: readonly PageAudit[];
}

export const DEFAULT_VIEWPORTS: readonly Viewport[] = [
  { name: 'mobile-small', width: 320, height: 568 },
  { name: 'mobile', width: 390, height: 844 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'desktop', width: 1280, height: 800 },
];

const DEFAULT_IGNORED_REQUESTS: readonly RegExp[] = [/\/favicon\.ico$/];

function fileSafe(value: string): string {
  const cleaned = value.replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return cleaned.length > 0 ? cleaned.slice(0, 80) : 'root';
}

async function auditPage(
  browser: Browser,
  options: DogfoodOptions,
  path: string,
  viewport: Viewport,
): Promise<PageAudit> {
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
  });
  const page: Page = await context.newPage();
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const failedRequests: string[] = [];
  const layoutFindings: string[] = [];
  const ignored = (url: string): boolean =>
    options.ignoreRequestPatterns.some((pattern) => pattern.test(url));

  page.on('console', (message) => {
    if (message.type() === 'error') {
      const { url, lineNumber } = message.location();
      consoleErrors.push(`${message.text()} (${url}:${lineNumber})`);
    }
  });
  page.on('pageerror', (error) => {
    pageErrors.push(error.message);
  });
  page.on('response', (response) => {
    if (response.status() >= 400 && !ignored(response.url())) {
      failedRequests.push(`HTTP ${response.status()} ${response.request().method()} ${response.url()}`);
    }
  });
  page.on('requestfailed', (request) => {
    if (!ignored(request.url())) {
      failedRequests.push(`${request.failure()?.errorText ?? 'request failed'} ${request.method()} ${request.url()}`);
    }
  });

  let status: number | null = null;
  let screenshot: string | null = null;
  try {
    const target = new URL(path, options.baseUrl).toString();
    const response = await page.goto(target, { waitUntil: 'load', timeout: options.timeoutMs });
    status = response?.status() ?? null;
    // Long-polling and streaming pages never reach network idle, so that wait is best-effort.
    await page.waitForLoadState('networkidle', { timeout: options.timeoutMs }).catch(() => undefined);

    if ((await page.locator('main, [role="main"]').count()) === 0) {
      layoutFindings.push('no <main> landmark found');
    }
    const overflowPx = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    if (overflowPx > 1) {
      layoutFindings.push(`horizontal overflow of ${overflowPx}px at ${viewport.width}px width`);
    }

    const screenshotPath = join(options.outDir, `${fileSafe(path)}--${viewport.name}.png`);
    await page.screenshot({ path: screenshotPath, fullPage: true });
    screenshot = screenshotPath;
  } catch (error) {
    pageErrors.push(`navigation failed: ${error instanceof Error ? error.message : String(error)}`);
  } finally {
    await context.close();
  }

  const passed =
    status !== null &&
    status < 400 &&
    consoleErrors.length === 0 &&
    pageErrors.length === 0 &&
    failedRequests.length === 0 &&
    layoutFindings.length === 0;
  return { path, viewport, status, consoleErrors, pageErrors, failedRequests, layoutFindings, screenshot, passed };
}

export async function runBrowserDogfood(options: DogfoodOptions): Promise<DogfoodReport> {
  mkdirSync(options.outDir, { recursive: true });
  const startedAt = new Date().toISOString();
  const browser = await chromium.launch({ headless: true });
  const audits: PageAudit[] = [];
  try {
    for (const path of options.paths) {
      for (const viewport of options.viewports) {
        audits.push(await auditPage(browser, options, path, viewport));
      }
    }
  } finally {
    await browser.close();
  }
  const report: DogfoodReport = {
    baseUrl: options.baseUrl,
    startedAt,
    passed: audits.every((audit) => audit.passed),
    audits,
  };
  writeFileSync(join(options.outDir, 'dogfood-report.json'), `${JSON.stringify(report, null, 2)}\n`, 'utf8');
  return report;
}

export function parseArgs(argv: readonly string[]): DogfoodOptions {
  const values = new Map<string, string>();
  for (let index = 0; index < argv.length; index += 2) {
    const flag = argv[index];
    const value = argv[index + 1];
    if (flag === undefined || !flag.startsWith('--') || value === undefined) {
      throw new Error(`expected "--flag value" pairs, got: ${argv.slice(index).join(' ')}`);
    }
    values.set(flag.slice(2), value);
  }
  const baseUrl = values.get('base-url');
  if (baseUrl === undefined) {
    throw new Error('--base-url is required (for example http://localhost:3000)');
  }
  const protocol = new URL(baseUrl).protocol;
  if (protocol !== 'http:' && protocol !== 'https:') {
    throw new Error(`--base-url must be http or https, got ${protocol}`);
  }
  const timeoutMs = Number(values.get('timeout-ms') ?? '30000');
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new Error('--timeout-ms must be a positive number');
  }
  const paths = (values.get('paths') ?? '/')
    .split(',')
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0);
  return {
    baseUrl,
    paths: paths.length > 0 ? paths : ['/'],
    outDir: values.get('out') ?? 'artifacts/dogfood',
    viewports: DEFAULT_VIEWPORTS,
    timeoutMs,
    ignoreRequestPatterns: DEFAULT_IGNORED_REQUESTS,
  };
}

function summarize(report: DogfoodReport): string {
  const lines: string[] = [];
  for (const audit of report.audits) {
    const findings = [
      ...(audit.status === null || audit.status >= 400 ? [`status ${audit.status ?? 'none'}`] : []),
      ...audit.pageErrors,
      ...audit.consoleErrors,
      ...audit.failedRequests,
      ...audit.layoutFindings,
    ];
    lines.push(`${audit.passed ? 'PASS' : 'FAIL'} ${audit.path} @ ${audit.viewport.name}`);
    for (const finding of findings) {
      lines.push(`     - ${finding}`);
    }
  }
  const failed = report.audits.filter((audit) => !audit.passed).length;
  lines.push(`${report.audits.length} page/viewport audits, ${failed} with findings.`);
  return lines.join('\n');
}

async function main(): Promise<number> {
  let options: DogfoodOptions;
  try {
    options = parseArgs(process.argv.slice(2));
  } catch (error) {
    process.stderr.write(`usage error: ${error instanceof Error ? error.message : String(error)}\n`);
    return 2;
  }
  try {
    const report = await runBrowserDogfood(options);
    process.stdout.write(`${summarize(report)}\n`);
    return report.passed ? 0 : 1;
  } catch (error) {
    process.stderr.write(`launch error: ${error instanceof Error ? error.message : String(error)}\n`);
    return 2;
  }
}

const invokedPath = process.argv[1];
if (invokedPath !== undefined && import.meta.url === pathToFileURL(invokedPath).href) {
  main().then((code) => {
    process.exitCode = code;
  });
}
