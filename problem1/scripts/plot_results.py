#!/usr/bin/env python3
"""Render figures from the fully verified Problem 1 matrix."""

import argparse
import hashlib
import json
import math
from pathlib import Path


WORKLOADS = ("blackscholes", "canneal", "freqmine", "streamcluster")
CONFIGURATIONS = ("c1_w4", "c4_w4", "c8_w4", "c4_w2", "c4_w8")
SWEEPS = (
    ("Core-count sweep", "Cores · 4-wide", (1, 4, 8), ("c1_w4", "c4_w4", "c8_w4"), "core_speedup"),
    ("Width sweep", "Fetch / issue / commit width · 4 cores", (2, 4, 8),
     ("c4_w2", "c4_w4", "c4_w8"), "width_speedup"),
)
COLORS = ("#156a65", "#a24b1d", "#3e61a4", "#8a3f7b")
MARKERS = ("o", "s", "^", "D")
COMPONENTS = ("core_logic", "private_l1", "shared_l2", "directory", "noc", "memory_controller")
FIGURES = ("performance-power-temperature", "dynamic-and-leakage-power", "component-power")
FIGURE_MANIFEST = "figures-manifest.json"


def load_verified_rows(summary_path, audit_path):
    raw = summary_path.read_bytes()
    audit_raw = audit_path.read_bytes()
    summary = json.loads(raw)
    audit = json.loads(audit_raw)
    summary_digest = hashlib.sha256(raw).hexdigest()
    if (audit["status"] != "PASS" or audit["verified_cases"] != audit["total_cases"]
            or audit["summary_sha256"] != summary_digest):
        raise ValueError("The exact matrix summary must pass full verification first.")

    rows = {(row["benchmark"], row["id"]): row for row in summary["rows"]}
    expected_keys = {(name, f"{name}_{config}") for name in WORKLOADS for config in CONFIGURATIONS}
    if not (len(rows) == len(summary["rows"]) == audit["total_cases"] == 20
            and rows.keys() == expected_keys and all(row["status"] == "complete" for row in rows.values())):
        raise ValueError("The verified summary does not contain the 20 complete matrix cases.")
    components = {row["id"]: component_breakdown(row, audit["cases"][row["id"]])
                  for row in rows.values()}
    provenance = {"schema_version": 1, "summary_sha256": summary_digest,
                  "audit_sha256": hashlib.sha256(audit_raw).hexdigest()}
    return rows, components, provenance


def metric(row, name):
    value = row[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{row['id']} has no finite {name} value.")
    return value


def component_breakdown(row, case_audit):
    if case_audit["status"] != "PASS":
        raise ValueError(f"{row['id']} has no verified component power.")
    blocks = case_audit["component_power_w"]
    cores = range(row["cores"])
    groups = (
        tuple(f"core{i}_logic" for i in cores),
        tuple(f"core{i}_{cache}" for i in cores for cache in ("l1i", "l1d")),
        ("shared_l2",), ("directory1",), ("noc",), ("memory_controllers",),
    )
    if set(blocks) != {name for group in groups for name in group}:
        raise ValueError(f"{row['id']} has an unexpected HotSpot power block inventory.")
    result = {name: math.fsum(blocks[block] for block in group)
              for name, group in zip(COMPONENTS, groups)}
    if not math.isclose(math.fsum(result.values()), row["average_power_w"], rel_tol=1e-8, abs_tol=1e-8):
        raise ValueError(f"{row['id']} component powers do not sum to whole-chip power.")
    return result


def sweep_figure(plt, rows):
    fig, axes = plt.subplots(2, 3, figsize=(11, 6.25), sharey="col")
    fig.subplots_adjust(left=0.067, right=0.98, top=0.83, bottom=0.125, wspace=0.34, hspace=0.61)
    fig.suptitle("PARSEC simsmall · performance, power and temperature", fontsize=16, y=0.975)
    handles = []
    for sweep_index, (sweep, x_label, x, configs, speedup_key) in enumerate(SWEEPS):
        metrics = ((speedup_key, "Normalized speedup", "Speedup (×)"),
                   ("average_power_w", "Whole-chip power", "Power (W)"),
                   ("steady_state_temperature_c", "Peak steady-state temperature", "Temperature (°C)"))
        for column, (field, title, unit) in enumerate(metrics):
            ax = axes[sweep_index, column]
            for benchmark, color, marker in zip(WORKLOADS, COLORS, MARKERS):
                values = [metric(rows[benchmark, f"{benchmark}_{config}"], field) for config in configs]
                line, = ax.plot(x, values, label=benchmark, color=color, marker=marker,
                                markersize=5, linewidth=1.7)
                if sweep_index == column == 0:
                    handles.append(line)
            if column == 0:
                ax.axhline(1, color="#59616e", linewidth=0.75, linestyle="--", zorder=0)
            if column == 1:
                ax.set_ylim(bottom=0)
            ax.set_title(title, fontsize=10, pad=8)
            ax.set_ylabel(unit)
            ax.set_xlabel(x_label)
            ax.set_xticks(x)
            ax.grid(axis="y", linewidth=0.55, color="#dfe4e9")
            ax.set_axisbelow(True)
        axes[sweep_index, 0].text(0, 1.30, sweep, transform=axes[sweep_index, 0].transAxes,
                                   fontsize=10, weight="bold")
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.94), ncol=4, frameon=False)
    fig.text(0.067, 0.027, "Speedup uses each workload’s smallest configuration within the sweep.",
             fontsize=8, color="#4a5562")
    return fig


def power_figure(plt, rows, categories, labels, colors, title, values):
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.2), sharey=True)
    fig.subplots_adjust(left=0.077, right=0.98, top=0.82, bottom=0.13, wspace=0.22, hspace=0.42)
    fig.suptitle(title, fontsize=16, y=0.975)
    positions = range(len(CONFIGURATIONS))
    ticks = [config.replace("c", "", 1).replace("_w", "c / ") + "w" for config in CONFIGURATIONS]
    handles = []
    for ax, benchmark in zip(axes.flat, WORKLOADS):
        selected = [rows[benchmark, f"{benchmark}_{config}"] for config in CONFIGURATIONS]
        bottom = [0.0] * len(CONFIGURATIONS)
        for field, label, color in zip(categories, labels, colors):
            watts = [values(row, field) for row in selected]
            bars = ax.bar(positions, watts, bottom=bottom, width=0.61, color=color, label=label)
            if benchmark == WORKLOADS[0]:
                handles.append(bars)
            bottom = [base + value for base, value in zip(bottom, watts)]
        ax.set_title(benchmark, fontsize=10, pad=9)
        ax.set_xticks(positions, ticks)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", linewidth=0.6, color="#dfe4e9")
        ax.set_axisbelow(True)
    for ax in axes[:, 0]:
        ax.set_ylabel("Average power (W)")
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.94),
               ncol=len(labels), frameon=False)
    fig.text(0.077, 0.028, "c = cores. w = fetch / issue / commit width.", fontsize=8, color="#4a5562")
    return fig


def render(rows, components, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output.mkdir(parents=True, exist_ok=False)
    style = {"font.family": "DejaVu Sans", "font.size": 9, "text.color": "#152333",
             "axes.labelcolor": "#152333", "axes.spines.top": False, "axes.spines.right": False,
             "axes.edgecolor": "#7a8694", "figure.facecolor": "white"}
    with plt.rc_context(style):
        figures = {
            "performance-power-temperature": sweep_figure(plt, rows),
            "dynamic-and-leakage-power": power_figure(
                plt, rows, ("runtime_dynamic_w", "static_leakage_w"), ("Runtime dynamic", "Static leakage"),
                ("#156a65", "#9eb3bf"), "Whole-chip power · dynamic and leakage", metric),
            "component-power": power_figure(
                plt, rows, COMPONENTS, ("Core logic", "Private L1", "Shared L2", "Directory", "NoC", "Memory ctrl."),
                ("#156a65", "#70a898", "#9eb3bf", "#d1baa0", "#9a531e", "#5a507d"),
                "Whole-chip power · modeled components", lambda row, field: components[row["id"]][field]),
        }
        for name, figure in figures.items():
            figure.savefig(output / f"{name}.pdf")
            figure.savefig(output / f"{name}.png", dpi=240)
            plt.close(figure)


def record_figure_provenance(output, provenance):
    paths = [output / f"{name}.{suffix}" for name in FIGURES for suffix in ("png", "pdf")]
    provenance["sha256"] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    with (output / FIGURE_MANIFEST).open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(provenance, handle, indent=2, sort_keys=True)
        handle.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--audit", required=True, type=Path)
    parser.add_argument("--outdir", required=True, type=Path)
    args = parser.parse_args()
    try:
        rows, components, provenance = load_verified_rows(args.summary, args.audit)
        render(rows, components, args.outdir)
        record_figure_provenance(args.outdir, provenance)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(args.outdir)


if __name__ == "__main__":
    main()
