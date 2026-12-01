import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { ViewportProvider } from "./types.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function resolveDefaultSeedDir(): string {
  const candidates = [
    path.resolve(__dirname, "../../dashboard/master-data/seed"),
    path.resolve(__dirname, "../../../dashboard/master-data/seed"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return candidates[0]!;
}

export interface BffConfig {
  port: number;
  host: string;
  gcpProjectId: string;
  bqLocation: string;
  bqDatasetGa4: string;
  bqDatasetOltp: string;
  bqDatasetMart: string;
  bqReferenceEndDate: string; // "auto" (rolling UTC today) or fixed "YYYY-MM-DD"
  ga4PropertyId: string | null;
  ga4MeasurementId: string | null;
  jwtSecret: string;
  jwtTtlSec: number;
  maxBytesBilledPerQuery: number;
  hardCapBytesPerQuery: number;
  enableDryRunPreflight: boolean;
  dailyBilledByteBudget: number;
  jobTimeoutMs: number;
  cacheTtlTodayMs: number;
  cacheTtlHistoryMs: number;
  profileCacheTtlMs: number;
  rateLimitPerMin: number;
  forceRefreshLimitPerMin: number;
  corsAllowedOrigins: string[];
  seedMasterDataDir: string;
  offlineSeedFallback: boolean;
  viewportProvider: ViewportProvider;
  viewportOverviewEmbedUrl: string | null;
  viewportDeepEmbedUrl: string | null;
  viewportPublicBaseUrl: string | null;
  viewportEmbedTtlSec: number;
  viewportAllowedOrigins: string[];
}

const HARD_CAP_BYTES_PER_QUERY = 100 * 1024 * 1024; // 100 MiB absolute server maximum (~$0.0006/query)
const VALID_BQ_DATASET_RE = /^[A-Za-z_][A-Za-z0-9_]{0,1023}$/;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Lightweight zero-dependency `.env` loader for `dashboard/bigquery-bff/.env`.
 * Never overrides variables already present in `process.env`.
 */
export function parseDotEnvContent(content: string): Record<string, string> {
  const parsed: Record<string, string> = {};
  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    const eqIdx = line.indexOf("=");
    if (eqIdx <= 0) continue;
    const key = line.slice(0, eqIdx).trim();
    if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(key)) continue;
    let value = line.slice(eqIdx + 1).trim();
    if (
      (value.startsWith("'") && value.endsWith("'") && value.length >= 2) ||
      (value.startsWith('"') && value.endsWith('"') && value.length >= 2)
    ) {
      value = value.slice(1, -1);
    }
    parsed[key] = value;
  }
  return parsed;
}

function loadLocalDotEnvIfDefault(env: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
  if (env !== process.env) return env;
  const candidates = [
    path.resolve(__dirname, "../.env"),
    path.resolve(__dirname, "../../.env"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate) && fs.statSync(candidate).isFile()) {
      const fromFile = parseDotEnvContent(fs.readFileSync(candidate, "utf-8"));
      return { ...fromFile, ...env };
    }
  }
  return env;
}

export function validateBigQueryDatasetName(
  raw: string | undefined,
  fallback: string,
  envKey: string,
): string {
  const candidate = raw?.trim() || fallback;
  if (!VALID_BQ_DATASET_RE.test(candidate)) {
    throw new Error(
      `Invalid BigQuery dataset identifier for ${envKey}: '${candidate}'. Must match ${VALID_BQ_DATASET_RE.source}.`,
    );
  }
  return candidate;
}

export function validateReferenceEndDate(raw: string | undefined): string {
  const normalized = raw?.trim().toLowerCase();
  if (!normalized) return "2026-11-06"; // Preserves existing 30-day POC snapshot window when unset
  if (normalized === "auto") return "auto";
  if (ISO_DATE_RE.test(normalized)) return normalized;
  throw new Error(
    `Invalid BQ_REFERENCE_END_DATE '${raw}'. Expected 'auto' or 'YYYY-MM-DD'.`,
  );
}

function parsePositiveInt(raw: string | undefined, fallback: number): number {
  if (!raw) return fallback;
  const parsed = Number.parseInt(raw, 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function parseBool(raw: string | undefined, fallback: boolean): boolean {
  if (raw === undefined) return fallback;
  const normalized = raw.trim().toLowerCase();
  if (normalized === "true" || normalized === "1") return true;
  if (normalized === "false" || normalized === "0") return false;
  return fallback;
}

const VALID_VIEWPORT_PROVIDERS: ReadonlySet<string> = new Set([
  "simulated_bi",
  "superset",
  "metabase",
  "looker",
  "generic_iframe",
]);

function parseViewportProvider(raw: string | undefined): ViewportProvider {
  const normalized = raw?.trim().toLowerCase() ?? "";
  if (VALID_VIEWPORT_PROVIDERS.has(normalized)) {
    return normalized as ViewportProvider;
  }
  return "simulated_bi";
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): BffConfig {
  const effectiveEnv = loadLocalDotEnvIfDefault(env);
  const requestedMaxBytes = parsePositiveInt(
    effectiveEnv.BQ_MAX_BYTES_BILLED,
    25 * 1024 * 1024, // Default 25 MiB per query (~$0.00015 worst-case)
  );
  const clampedMaxBytes = Math.min(requestedMaxBytes, HARD_CAP_BYTES_PER_QUERY);

  const defaultOrigins = [
    "http://localhost:5182",
    "http://127.0.0.1:5182",
    "http://localhost:4182",
    "http://127.0.0.1:4182",
  ];
  const corsAllowedOrigins = effectiveEnv.CORS_ALLOWED_ORIGINS
    ? effectiveEnv.CORS_ALLOWED_ORIGINS.split(",")
        .map((s) => s.trim())
        .filter(Boolean)
    : defaultOrigins;

  const viewportAllowedOrigins = effectiveEnv.VIEWPORT_ALLOWED_ORIGINS
    ? effectiveEnv.VIEWPORT_ALLOWED_ORIGINS.split(",")
        .map((s) => s.trim())
        .filter(Boolean)
    : [];

  const isProd = effectiveEnv.NODE_ENV?.trim().toLowerCase() === "production";
  const rawViewportTtl = parsePositiveInt(effectiveEnv.VIEWPORT_EMBED_TTL_SEC, 900);

  return {
    port: parsePositiveInt(effectiveEnv.PORT, 4000),
    host: effectiveEnv.HOST?.trim() || "127.0.0.1",
    gcpProjectId: effectiveEnv.GCP_PROJECT_ID?.trim() || "aevo-512307",
    bqLocation: effectiveEnv.BQ_LOCATION?.trim() || "US",
    bqDatasetGa4: validateBigQueryDatasetName(
      effectiveEnv.BQ_DATASET_GA4,
      "gns_sim_ga4",
      "BQ_DATASET_GA4",
    ),
    bqDatasetOltp: validateBigQueryDatasetName(
      effectiveEnv.BQ_DATASET_OLTP,
      "gns_sim_oltp",
      "BQ_DATASET_OLTP",
    ),
    bqDatasetMart: validateBigQueryDatasetName(
      effectiveEnv.BQ_DATASET_MART,
      "gns_analytics_mart",
      "BQ_DATASET_MART",
    ),
    bqReferenceEndDate: validateReferenceEndDate(effectiveEnv.BQ_REFERENCE_END_DATE),
    ga4PropertyId: effectiveEnv.GA4_PROPERTY_ID?.trim() || null,
    ga4MeasurementId: effectiveEnv.GA4_MEASUREMENT_ID?.trim() || null,
    jwtSecret: effectiveEnv.BFF_JWT_SECRET?.trim() || crypto.randomBytes(32).toString("hex"),
    jwtTtlSec: parsePositiveInt(effectiveEnv.BFF_JWT_TTL_SEC, 8 * 3600),
    maxBytesBilledPerQuery: clampedMaxBytes,
    hardCapBytesPerQuery: HARD_CAP_BYTES_PER_QUERY,
    enableDryRunPreflight: parseBool(effectiveEnv.BQ_ENABLE_DRY_RUN_PREFLIGHT, true),
    dailyBilledByteBudget: parsePositiveInt(
      effectiveEnv.BQ_DAILY_BYTE_BUDGET,
      500 * 1024 * 1024, // Default 500 MiB/24h (~$0.003/day worst-case)
    ),
    jobTimeoutMs: Math.min(parsePositiveInt(effectiveEnv.BQ_JOB_TIMEOUT_MS, 10_000), 30_000),
    cacheTtlTodayMs: parsePositiveInt(effectiveEnv.BFF_CACHE_TTL_TODAY_MS, 60_000),
    cacheTtlHistoryMs: parsePositiveInt(effectiveEnv.BFF_CACHE_TTL_HISTORY_MS, 15 * 60_000),
    profileCacheTtlMs: parsePositiveInt(effectiveEnv.BFF_PROFILE_CACHE_TTL_MS, 10 * 60_000),
    rateLimitPerMin: parsePositiveInt(effectiveEnv.BFF_RATE_LIMIT_PER_MIN, 60),
    forceRefreshLimitPerMin: parsePositiveInt(effectiveEnv.BFF_FORCE_REFRESH_LIMIT_PER_MIN, 10),
    corsAllowedOrigins,
    seedMasterDataDir:
      effectiveEnv.SEED_MASTER_DATA_DIR?.trim() || resolveDefaultSeedDir(),
    offlineSeedFallback: parseBool(effectiveEnv.BFF_OFFLINE_SEED_FALLBACK, !isProd),
    viewportProvider: parseViewportProvider(effectiveEnv.VIEWPORT_PROVIDER),
    viewportOverviewEmbedUrl: effectiveEnv.VIEWPORT_OVERVIEW_EMBED_URL?.trim() || null,
    viewportDeepEmbedUrl: effectiveEnv.VIEWPORT_DEEP_EMBED_URL?.trim() || null,
    viewportPublicBaseUrl: effectiveEnv.VIEWPORT_PUBLIC_BASE_URL?.trim().replace(/\/+$/, "") || null,
    viewportEmbedTtlSec: Math.max(60, Math.min(rawViewportTtl, 3600)),
    viewportAllowedOrigins,
  };
}
