#!/usr/bin/env python3
"""Analyze and compare LLM benchmark CSVs and llama.cpp logs.

Designed for the benchmark outputs produced by ``bench.py`` (Default Jinja vs
Custom Jinja runs), reporting:
1. Speed comparison (TTFT and tokens/sec), both overall and per-model, including
   fair apples-to-apples comparisons on models complete in both runs.
2. Failed and partial models with exact error reasons parsed from CSVs & logs.
3. Warnings, KV-cache anomalies, format compliance issues, and token/timing
   outliers detected in the logs and CSVs.

Uses only the Python standard library so it runs anywhere without extra deps.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_CUSTOM_CSV = "Vulkan_AMD_Radeon_RX_9070_XT.csv"
DEFAULT_CUSTOM_LOG = "Vulkan_AMD_Radeon_RX_9070_XT.log"
DEFAULT_DEFAULT_CSV = "Vulkan_AMD_Radeon_RX_9070_XT_(RADV_GFX1201)_(radv).csv"
DEFAULT_DEFAULT_LOG = "Vulkan_AMD_Radeon_RX_9070_XT_(RADV_GFX1201)_(radv).log"

EXPECTED_QUERIES_PER_MODEL = 32  # 16 short + 16 long in bench.py


@dataclass
class ModelCSVStats:
    model: str
    total_rows: int = 0
    valid_rows: int = 0
    error_rows: int = 0
    error_messages: list[str] = field(default_factory=list)
    ttfts: list[float] = field(default_factory=list)
    tps_list: list[float] = field(default_factory=list)
    total_times: list[float] = field(default_factory=list)
    format_ok_count: int = 0
    single_token_count: int = 0
    zero_tps_count: int = 0
    nonpositive_user_tokens: int = 0
    high_ttft_count: int = 0  # TTFT >= 1.0s

    @property
    def mean_ttft(self) -> float | None:
        return statistics.mean(self.ttfts) if self.ttfts else None

    @property
    def median_ttft(self) -> float | None:
        return statistics.median(self.ttfts) if self.ttfts else None

    @property
    def mean_tps(self) -> float | None:
        return statistics.mean(self.tps_list) if self.tps_list else None

    @property
    def median_tps(self) -> float | None:
        return statistics.median(self.tps_list) if self.tps_list else None

    @property
    def format_ok_rate(self) -> float | None:
        return (self.format_ok_count / self.valid_rows) if self.valid_rows else None


@dataclass
class ModelLogStats:
    model: str
    errors: list[str] = field(default_factory=list)
    partial_kv_removal_count: int = 0
    prefix_match_hit_count: int = 0
    partial_offloads: list[str] = field(default_factory=list)
    graph_reallocs_changed: int = 0
    other_warnings: list[str] = field(default_factory=list)
    last_query: str | None = None
    query_count: int = 0


@dataclass
class RunAnalysis:
    label: str
    csv_path: str
    log_path: str | None
    log_found: bool
    total_rows: int
    total_models: int
    complete_models: int
    partial_models: int
    failed_models: int
    models: dict[str, ModelCSVStats]
    log_models: dict[str, ModelLogStats]
    total_prefix_hits: int
    total_partial_kv_warnings: int


def _safe_float(val: str) -> float | None:
    try:
        v = float(val)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def _safe_int(val: str) -> int | None:
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return s[int(k)]
    return s[f] + (s[c] - s[f]) * (k - f)


def parse_csv(csv_path: Path) -> dict[str, ModelCSVStats]:
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    models: dict[str, ModelCSVStats] = {}
    with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = (row.get("MODEL") or "").strip()
            if not name:
                continue
            st = models.setdefault(name, ModelCSVStats(model=name))
            st.total_rows += 1

            ttft = _safe_float(row.get("TTFT", ""))
            tps = _safe_float(row.get("T/s", ""))
            user_tokens = _safe_int(row.get("USER TOKENS", ""))
            npc_tokens = _safe_int(row.get("NPC TOKENS", ""))
            total_time = _safe_float(row.get("TOTAL TIME", ""))
            format_ok = _safe_int(row.get("FORMAT OK", ""))

            # bench.py writes ERROR_ROW = [-1] * (len(HEADER) - 2) on failure
            if ttft is None or ttft < 0:
                st.error_rows += 1
                resp = (row.get("RESPONSE") or "").strip()
                if resp and resp != "-1" and resp not in st.error_messages:
                    st.error_messages.append(resp)
                continue

            st.valid_rows += 1
            st.ttfts.append(ttft)
            if ttft >= 1.0:
                st.high_ttft_count += 1

            if tps is not None and tps >= 0:
                st.tps_list.append(tps)
                if tps == 0.0:
                    st.zero_tps_count += 1

            if total_time is not None and total_time >= 0:
                st.total_times.append(total_time)

            if format_ok == 1:
                st.format_ok_count += 1

            if npc_tokens is not None and npc_tokens <= 1:
                st.single_token_count += 1

            if user_tokens is not None and user_tokens <= 0:
                st.nonpositive_user_tokens += 1

    return models


def parse_log(log_path: Path | None) -> tuple[bool, dict[str, ModelLogStats]]:
    if log_path is None or not log_path.exists():
        return False, {}

    log_models: dict[str, ModelLogStats] = {}
    cur_model: str | None = None

    section_re = re.compile(r"^---\s+(.*?)\s+---\s*$")
    query_re = re.compile(r"^\[(.*?)\]\s+(\d+\.\s+(?:short|long)\s+query)\s*$")
    offload_re = re.compile(r"offloaded\s+(\d+)/(\d+)\s+layers\s+to\s+GPU")
    realloc_re = re.compile(r"graph reallocs\s*=\s*\d+\s*/\s*(\d+)")

    with log_path.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue

            m_sec = section_re.match(line)
            if m_sec:
                cur_model = m_sec.group(1)
                log_models.setdefault(cur_model, ModelLogStats(model=cur_model))
                continue

            if cur_model is None:
                continue
            st = log_models[cur_model]

            m_q = query_re.match(line)
            if m_q:
                st.last_query = m_q.group(2)
                st.query_count += 1
                continue

            if "prefix-match hit" in line:
                st.prefix_match_hit_count += 1
                continue

            if "partial kv removal not supported" in line:
                st.partial_kv_removal_count += 1
                continue

            m_off = offload_re.search(line)
            if m_off:
                offloaded, total = int(m_off.group(1)), int(m_off.group(2))
                if offloaded < total:
                    msg = f"Partial GPU offload: {offloaded}/{total} layers"
                    if msg not in st.partial_offloads:
                        st.partial_offloads.append(msg)
                continue

            m_realloc = realloc_re.search(line)
            if m_realloc:
                changed = int(m_realloc.group(1))
                if changed > 0:
                    st.graph_reallocs_changed += changed
                continue

            lower = line.lower()
            if (
                "error loading model:" in lower
                or "failed to load model" in lower
                or "unknown model architecture:" in lower
                or "out of memory" in lower
            ):
                if line not in st.errors:
                    st.errors.append(line)
            elif any(k in lower for k in ("warning:", "truncat", "fallback", "oom", "not supported")):
                if line not in st.other_warnings and len(st.other_warnings) < 10:
                    st.other_warnings.append(line)

    return True, log_models


def analyze_run(label: str, csv_path: Path, log_path: Path | None) -> RunAnalysis:
    models = parse_csv(csv_path)
    log_found, log_models = parse_log(log_path)

    total_rows = sum(m.total_rows for m in models.values())
    complete = sum(1 for m in models.values() if m.valid_rows >= EXPECTED_QUERIES_PER_MODEL and m.error_rows == 0)
    failed = sum(1 for m in models.values() if m.valid_rows == 0 and m.error_rows > 0)
    partial = len(models) - complete - failed

    return RunAnalysis(
        label=label,
        csv_path=str(csv_path),
        log_path=str(log_path) if log_path else None,
        log_found=log_found,
        total_rows=total_rows,
        total_models=len(models),
        complete_models=complete,
        partial_models=partial,
        failed_models=failed,
        models=models,
        log_models=log_models,
        total_prefix_hits=sum(m.prefix_match_hit_count for m in log_models.values()),
        total_partial_kv_warnings=sum(m.partial_kv_removal_count for m in log_models.values()),
    )


def _extract_short_error(csv_msgs: list[str], log_errs: list[str]) -> str:
    combined = " | ".join(csv_msgs + log_errs)
    m_arch = re.search(r"unknown model architecture:\s*'([^']+)'", combined)
    if m_arch:
        return f"unknown model architecture: '{m_arch.group(1)}'"
    m_tag = re.search(r"<ERROR:\s*([^>]+)>\s*([^|]+)", combined)
    if m_tag:
        return f"{m_tag.group(1).strip()}: {m_tag.group(2).strip()}"
    if log_errs:
        return log_errs[0]
    if csv_msgs:
        return csv_msgs[0][:160]
    return "Unknown failure"


def _summarize_metrics(models: dict[str, ModelCSVStats], filter_names: set[str] | None = None) -> dict[str, Any]:
    ttfts: list[float] = []
    tps_list: list[float] = []
    format_ok = 0
    valid_queries = 0
    for name, st in models.items():
        if filter_names is not None and name not in filter_names:
            continue
        ttfts.extend(st.ttfts)
        tps_list.extend(st.tps_list)
        format_ok += st.format_ok_count
        valid_queries += st.valid_rows

    return {
        "queries": valid_queries,
        "ttft_mean": statistics.mean(ttfts) if ttfts else None,
        "ttft_median": statistics.median(ttfts) if ttfts else None,
        "ttft_p95": _percentile(ttfts, 0.95),
        "ttft_min": min(ttfts) if ttfts else None,
        "ttft_max": max(ttfts) if ttfts else None,
        "tps_mean": statistics.mean(tps_list) if tps_list else None,
        "tps_median": statistics.median(tps_list) if tps_list else None,
        "tps_p95": _percentile(tps_list, 0.95),
        "tps_min": min(tps_list) if tps_list else None,
        "tps_max": max(tps_list) if tps_list else None,
        "format_ok_rate": (format_ok / valid_queries) if valid_queries else None,
    }


def build_comparison(default_run: RunAnalysis, custom_run: RunAnalysis, sort_by: str) -> dict[str, Any]:
    all_names = list(dict.fromkeys(list(default_run.models.keys()) + list(custom_run.models.keys())))

    def _is_full(st: ModelCSVStats | None) -> bool:
        return st is not None and st.valid_rows >= EXPECTED_QUERIES_PER_MODEL and st.error_rows == 0

    common_full = {
        name for name in all_names
        if _is_full(default_run.models.get(name)) and _is_full(custom_run.models.get(name))
    }

    overall_all = {
        "default": _summarize_metrics(default_run.models),
        "custom": _summarize_metrics(custom_run.models),
    }
    overall_paired = {
        "model_count": len(common_full),
        "default": _summarize_metrics(default_run.models, common_full),
        "custom": _summarize_metrics(custom_run.models, common_full),
    }

    per_model: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []

    for name in all_names:
        d_st = default_run.models.get(name)
        c_st = custom_run.models.get(name)
        d_log = default_run.log_models.get(name)
        c_log = custom_run.log_models.get(name)

        d_ttft = d_st.mean_ttft if d_st else None
        c_ttft = c_st.mean_ttft if c_st else None
        d_tps = d_st.mean_tps if d_st else None
        c_tps = c_st.mean_tps if c_st else None

        ttft_speedup = (d_ttft / c_ttft) if (d_ttft and c_ttft and c_ttft > 0) else None
        tps_ratio = (c_tps / d_tps) if (d_tps and c_tps and d_tps > 0) else None

        if (d_st and d_st.valid_rows > 0) or (c_st and c_st.valid_rows > 0):
            per_model.append({
                "model": name,
                "default_n": d_st.valid_rows if d_st else 0,
                "custom_n": c_st.valid_rows if c_st else 0,
                "default_ttft_mean": d_ttft,
                "custom_ttft_mean": c_ttft,
                "ttft_speedup": ttft_speedup,
                "default_tps_mean": d_tps,
                "custom_tps_mean": c_tps,
                "tps_ratio": tps_ratio,
                "default_format_ok": d_st.format_ok_rate if d_st else None,
                "custom_format_ok": c_st.format_ok_rate if c_st else None,
            })

        # Failures (complete or partial)
        for run_label, st, lg in (
            (default_run.label, d_st, d_log),
            (custom_run.label, c_st, c_log),
        ):
            if st and st.error_rows > 0:
                reason = _extract_short_error(st.error_messages, lg.errors if lg else [])
                failures.append({
                    "model": name,
                    "run": run_label,
                    "status": "FAILED" if st.valid_rows == 0 else f"PARTIAL ({st.valid_rows}/{st.total_rows} ok)",
                    "error_rows": st.error_rows,
                    "last_log_query": lg.last_query if lg else None,
                    "reason": reason,
                })

        # Anomalies per model
        for run_label, st, lg in (
            (default_run.label, d_st, d_log),
            (custom_run.label, c_st, c_log),
        ):
            if not st:
                continue
            notes: list[str] = []
            if st.valid_rows > 0 and st.format_ok_count < st.valid_rows:
                bad = st.valid_rows - st.format_ok_count
                if bad >= 5 or bad == st.valid_rows:
                    notes.append(f"FORMAT OK=0 on {bad}/{st.valid_rows} queries")
            if st.single_token_count > 0:
                notes.append(f"single-token response (NPC TOKENS<=1, T/s=0) on {st.single_token_count} queries")
            if st.nonpositive_user_tokens > 0:
                notes.append(f"USER TOKENS<=0 on {st.nonpositive_user_tokens} queries (KV accounting mismatch)")
            if st.high_ttft_count > 0:
                notes.append(f"TTFT>=1.0s spike on {st.high_ttft_count} queries")
            if lg and lg.partial_kv_removal_count > 0:
                notes.append(f"partial KV removal unsupported ({lg.partial_kv_removal_count}x full prompt re-eval)")
            if lg and lg.partial_offloads:
                notes.extend(lg.partial_offloads)
            if lg and lg.graph_reallocs_changed > 0:
                notes.append(f"graph reallocs (changed size): {lg.graph_reallocs_changed}")
            if notes:
                anomalies.append({"model": name, "run": run_label, "notes": notes})

    def _sort_key(item: dict[str, Any]) -> tuple[int, float]:
        if sort_by == "name":
            return (0, 0.0)
        key_map = {
            "ttft-speedup": "ttft_speedup",
            "tps-ratio": "tps_ratio",
            "ttft-custom": "custom_ttft_mean",
            "tps-custom": "custom_tps_mean",
        }
        val = item.get(key_map[sort_by])
        if val is None:
            return (1, 0.0)
        reverse = sort_by in ("ttft-speedup", "tps-ratio", "tps-custom")
        return (0, -val if reverse else val)

    if sort_by == "name":
        per_model.sort(key=lambda x: x["model"].lower())
    else:
        per_model.sort(key=_sort_key)

    return {
        "runs": {
            "default": {
                "label": default_run.label,
                "csv_path": default_run.csv_path,
                "log_path": default_run.log_path,
                "log_found": default_run.log_found,
                "total_rows": default_run.total_rows,
                "total_models": default_run.total_models,
                "complete_models": default_run.complete_models,
                "partial_models": default_run.partial_models,
                "failed_models": default_run.failed_models,
                "total_prefix_hits": default_run.total_prefix_hits,
                "total_partial_kv_warnings": default_run.total_partial_kv_warnings,
            },
            "custom": {
                "label": custom_run.label,
                "csv_path": custom_run.csv_path,
                "log_path": custom_run.log_path,
                "log_found": custom_run.log_found,
                "total_rows": custom_run.total_rows,
                "total_models": custom_run.total_models,
                "complete_models": custom_run.complete_models,
                "partial_models": custom_run.partial_models,
                "failed_models": custom_run.failed_models,
                "total_prefix_hits": custom_run.total_prefix_hits,
                "total_partial_kv_warnings": custom_run.total_partial_kv_warnings,
            },
        },
        "overall_all": overall_all,
        "overall_paired": overall_paired,
        "per_model": per_model,
        "failures": failures,
        "anomalies": anomalies,
    }


def _fmt_num(val: float | None, fmt: str, suffix: str = "") -> str:
    if val is None:
        return "-"
    return f"{val:{fmt}}{suffix}"


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "-"
    return f"{val * 100:.1f}%"


def render_text(report: dict[str, Any], top: int | None = None, use_color: bool = False) -> str:
    BOLD = "\033[1m" if use_color else ""
    CYAN = "\033[96m" if use_color else ""
    GREEN = "\033[92m" if use_color else ""
    YELLOW = "\033[93m" if use_color else ""
    RED = "\033[91m" if use_color else ""
    RESET = "\033[0m" if use_color else ""

    lines: list[str] = []
    d_meta = report["runs"]["default"]
    c_meta = report["runs"]["custom"]

    lines.append(f"{BOLD}{CYAN}=== LLM Benchmark Log & CSV Analysis ==={RESET}")
    for m in (d_meta, c_meta):
        log_status = f"log: {m['log_path']}" if m["log_found"] else f"log: NOT FOUND ({m['log_path']})"
        lines.append(
            f"  {BOLD}{m['label']}{RESET}: {m['total_models']} models "
            f"({GREEN}{m['complete_models']} complete{RESET}, "
            f"{YELLOW}{m['partial_models']} partial{RESET}, "
            f"{RED}{m['failed_models']} failed{RESET}) | "
            f"{m['total_rows']} CSV rows | {log_status}"
        )

    # Overall summary (paired + all)
    lines.append(f"\n{BOLD}{CYAN}--- Overall Speed Comparison ---{RESET}")
    for title, block in (
        (f"Paired Complete Models (n={report['overall_paired']['model_count']} models)", report["overall_paired"]),
        ("All Valid Queries", report["overall_all"]),
    ):
        d = block["default"]
        c = block["custom"]
        ttft_mean_sp = (d["ttft_mean"] / c["ttft_mean"]) if (d["ttft_mean"] and c["ttft_mean"]) else None
        ttft_med_sp = (d["ttft_median"] / c["ttft_median"]) if (d["ttft_median"] and c["ttft_median"]) else None
        tps_mean_sp = (c["tps_mean"] / d["tps_mean"]) if (d["tps_mean"] and c["tps_mean"]) else None
        tps_med_sp = (c["tps_median"] / d["tps_median"]) if (d["tps_median"] and c["tps_median"]) else None

        lines.append(f"  {BOLD}{title}{RESET} (queries: {d['queries']} vs {c['queries']}):")
        lines.append(
            f"    TTFT mean   : {d_meta['label']}={_fmt_num(d['ttft_mean'], '.4f', 's')} | "
            f"{c_meta['label']}={_fmt_num(c['ttft_mean'], '.4f', 's')} | "
            f"speedup={_fmt_num(ttft_mean_sp, '.2f', 'x')}"
        )
        lines.append(
            f"    TTFT median : {d_meta['label']}={_fmt_num(d['ttft_median'], '.4f', 's')} | "
            f"{c_meta['label']}={_fmt_num(c['ttft_median'], '.4f', 's')} | "
            f"speedup={_fmt_num(ttft_med_sp, '.2f', 'x')}"
        )
        lines.append(
            f"    TTFT p95    : {d_meta['label']}={_fmt_num(d['ttft_p95'], '.4f', 's')} | "
            f"{c_meta['label']}={_fmt_num(c['ttft_p95'], '.4f', 's')}"
        )
        lines.append(
            f"    T/s mean    : {d_meta['label']}={_fmt_num(d['tps_mean'], '.2f')} | "
            f"{c_meta['label']}={_fmt_num(c['tps_mean'], '.2f')} | "
            f"ratio={_fmt_num(tps_mean_sp, '.2f', 'x')}"
        )
        lines.append(
            f"    T/s median  : {d_meta['label']}={_fmt_num(d['tps_median'], '.2f')} | "
            f"{c_meta['label']}={_fmt_num(c['tps_median'], '.2f')} | "
            f"ratio={_fmt_num(tps_med_sp, '.2f', 'x')}"
        )
        lines.append(
            f"    Format OK   : {d_meta['label']}={_fmt_pct(d['format_ok_rate'])} | "
            f"{c_meta['label']}={_fmt_pct(c['format_ok_rate'])}"
        )

    # Failures
    lines.append(f"\n{BOLD}{RED}--- Failed & Partial Models ---{RESET}")
    if not report["failures"]:
        lines.append("  None.")
    else:
        for f_item in report["failures"]:
            q_info = f" (last log query: {f_item['last_log_query']})" if f_item["last_log_query"] else ""
            lines.append(
                f"  - {BOLD}{f_item['model']}{RESET} [{f_item['run']}] {f_item['status']}{q_info}: {f_item['reason']}"
            )

    # Per-model table
    rows = report["per_model"][:top] if top else report["per_model"]
    lines.append(f"\n{BOLD}{CYAN}--- Per-Model Comparison ({len(rows)} of {len(report['per_model'])} models with valid data) ---{RESET}")
    header = (
        f"  {'MODEL':<38} {'N(D/C)':>7} {'TTFT_D':>8} {'TTFT_C':>8} {'TTFT_x':>7} "
        f"{'TPS_D':>8} {'TPS_C':>8} {'TPS_x':>6} {'FMT_D':>7} {'FMT_C':>7}"
    )
    lines.append(header)
    lines.append("  " + "-" * (len(header) - 2))
    for r in rows:
        n_str = f"{r['default_n']}/{r['custom_n']}"
        lines.append(
            f"  {r['model'][:38]:<38} {n_str:>7} "
            f"{_fmt_num(r['default_ttft_mean'], '.3f'):>8} "
            f"{_fmt_num(r['custom_ttft_mean'], '.3f'):>8} "
            f"{_fmt_num(r['ttft_speedup'], '.2f', 'x'):>7} "
            f"{_fmt_num(r['default_tps_mean'], '.1f'):>8} "
            f"{_fmt_num(r['custom_tps_mean'], '.1f'):>8} "
            f"{_fmt_num(r['tps_ratio'], '.2f', 'x'):>6} "
            f"{_fmt_pct(r['default_format_ok']):>7} "
            f"{_fmt_pct(r['custom_format_ok']):>7}"
        )

    # Anomalies & warnings
    lines.append(f"\n{BOLD}{YELLOW}--- Potential Problems, Warnings & Anomalies ---{RESET}")
    lines.append(
        f"  KV-cache partial-removal warnings (full prompt re-eval): "
        f"{d_meta['label']}={d_meta['total_partial_kv_warnings']} vs "
        f"{c_meta['label']}={c_meta['total_partial_kv_warnings']}"
    )
    lines.append(
        f"  Prefix-match cache hits: "
        f"{d_meta['label']}={d_meta['total_prefix_hits']} vs "
        f"{c_meta['label']}={c_meta['total_prefix_hits']}"
    )
    if report["anomalies"]:
        for a in report["anomalies"]:
            lines.append(f"  - {a['model']} [{a['run']}]: {'; '.join(a['notes'])}")
    else:
        lines.append("  No per-model anomalies detected.")

    return "\n".join(lines)


def render_markdown(report: dict[str, Any], top: int | None = None) -> str:
    d_meta = report["runs"]["default"]
    c_meta = report["runs"]["custom"]
    lines: list[str] = ["# LLM Benchmark Log & CSV Analysis", ""]

    lines.append("## Run Summary")
    lines.append(f"- **{d_meta['label']}**: {d_meta['total_models']} models ({d_meta['complete_models']} complete, {d_meta['partial_models']} partial, {d_meta['failed_models']} failed), {d_meta['total_rows']} rows")
    lines.append(f"- **{c_meta['label']}**: {c_meta['total_models']} models ({c_meta['complete_models']} complete, {c_meta['partial_models']} partial, {c_meta['failed_models']} failed), {c_meta['total_rows']} rows")
    lines.append("")

    p = report["overall_paired"]
    d, c = p["default"], p["custom"]
    ttft_sp = (d["ttft_mean"] / c["ttft_mean"]) if (d["ttft_mean"] and c["ttft_mean"]) else None
    tps_sp = (c["tps_mean"] / d["tps_mean"]) if (d["tps_mean"] and c["tps_mean"]) else None

    lines.append(f"## Overall Speed Comparison (Paired Complete Models, n={p['model_count']})")
    lines.append(f"| Metric | {d_meta['label']} | {c_meta['label']} | Speedup / Ratio |")
    lines.append("|---|---:|---:|---:|")
    lines.append(f"| TTFT Mean | {_fmt_num(d['ttft_mean'], '.4f', 's')} | {_fmt_num(c['ttft_mean'], '.4f', 's')} | {_fmt_num(ttft_sp, '.2f', 'x')} |")
    lines.append(f"| TTFT Median | {_fmt_num(d['ttft_median'], '.4f', 's')} | {_fmt_num(c['ttft_median'], '.4f', 's')} | {_fmt_num((d['ttft_median']/c['ttft_median']) if (d['ttft_median'] and c['ttft_median']) else None, '.2f', 'x')} |")
    lines.append(f"| T/s Mean | {_fmt_num(d['tps_mean'], '.2f')} | {_fmt_num(c['tps_mean'], '.2f')} | {_fmt_num(tps_sp, '.2f', 'x')} |")
    lines.append(f"| T/s Median | {_fmt_num(d['tps_median'], '.2f')} | {_fmt_num(c['tps_median'], '.2f')} | {_fmt_num((c['tps_median']/d['tps_median']) if (d['tps_median'] and c['tps_median']) else None, '.2f', 'x')} |")
    lines.append(f"| Format OK | {_fmt_pct(d['format_ok_rate'])} | {_fmt_pct(c['format_ok_rate'])} | - |")
    lines.append("")

    lines.append("## Failed & Partial Models")
    for f_item in report["failures"]:
        lines.append(f"- **{f_item['model']}** ({f_item['run']}, {f_item['status']}): `{f_item['reason']}`")
    lines.append("")

    rows = report["per_model"][:top] if top else report["per_model"]
    lines.append(f"## Per-Model Comparison ({len(rows)} models)")
    lines.append(f"| Model | N (D/C) | TTFT {d_meta['label']} | TTFT {c_meta['label']} | TTFT Speedup | T/s {d_meta['label']} | T/s {c_meta['label']} | T/s Ratio | Format OK (D/C) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        lines.append(
            f"| {r['model']} | {r['default_n']}/{r['custom_n']} | "
            f"{_fmt_num(r['default_ttft_mean'], '.3f', 's')} | {_fmt_num(r['custom_ttft_mean'], '.3f', 's')} | "
            f"{_fmt_num(r['ttft_speedup'], '.2f', 'x')} | {_fmt_num(r['default_tps_mean'], '.1f')} | "
            f"{_fmt_num(r['custom_tps_mean'], '.1f')} | {_fmt_num(r['tps_ratio'], '.2f', 'x')} | "
            f"{_fmt_pct(r['default_format_ok'])} / {_fmt_pct(r['custom_format_ok'])} |"
        )
    lines.append("")

    lines.append("## Warnings & Anomalies")
    lines.append(f"- Partial KV removal warnings: {d_meta['label']}={d_meta['total_partial_kv_warnings']} vs {c_meta['label']}={c_meta['total_partial_kv_warnings']}")
    lines.append(f"- Prefix-match hits: {d_meta['label']}={d_meta['total_prefix_hits']} vs {c_meta['label']}={c_meta['total_prefix_hits']}")
    for a in report["anomalies"]:
        lines.append(f"- **{a['model']}** ({a['run']}): {'; '.join(a['notes'])}")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze and compare Default Jinja vs Custom Jinja benchmark CSVs and logs."
    )
    parser.add_argument("--default-csv", default=DEFAULT_DEFAULT_CSV, help="Path to Default Jinja CSV")
    parser.add_argument("--default-log", default=DEFAULT_DEFAULT_LOG, help="Path to Default Jinja log")
    parser.add_argument("--custom-csv", default=DEFAULT_CUSTOM_CSV, help="Path to Custom Jinja CSV")
    parser.add_argument("--custom-log", default=DEFAULT_CUSTOM_LOG, help="Path to Custom Jinja log")
    parser.add_argument("--default-label", default="Default Jinja", help="Display label for default run")
    parser.add_argument("--custom-label", default="Custom Jinja", help="Display label for custom run")
    parser.add_argument(
        "-f", "--format", choices=("text", "markdown", "json"), default="text",
        help="Output format (default: text)"
    )
    parser.add_argument("-o", "--output", default=None, help="Optional output file path")
    parser.add_argument(
        "--sort",
        choices=("ttft-speedup", "tps-ratio", "ttft-custom", "tps-custom", "name"),
        default="ttft-speedup",
        help="Sort order for per-model table (default: ttft-speedup)",
    )
    parser.add_argument("--top", type=int, default=None, help="Limit per-model table to top N rows")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI color codes in text output")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        default_run = analyze_run(
            args.default_label,
            Path(args.default_csv),
            Path(args.default_log) if args.default_log else None,
        )
        custom_run = analyze_run(
            args.custom_label,
            Path(args.custom_csv),
            Path(args.custom_log) if args.custom_log else None,
        )
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    report = build_comparison(default_run, custom_run, sort_by=args.sort)

    if args.format == "json":
        output_text = json.dumps(report, indent=2)
    elif args.format == "markdown":
        output_text = render_markdown(report, top=args.top)
    else:
        use_color = (not args.no_color) and (args.output is None) and sys.stdout.isatty()
        output_text = render_text(report, top=args.top, use_color=use_color)

    if args.output:
        Path(args.output).write_text(output_text + "\n", encoding="utf-8")
    else:
        print(output_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
