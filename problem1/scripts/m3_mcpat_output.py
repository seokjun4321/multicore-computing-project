#!/usr/bin/env python3
"""Read pinned McPAT 1.3 output without summing duplicate hierarchy levels.

This pilot contract uses longer_channel_device=0 and power_gating=0. Values
printed for a component may already contain its children. Only the Processor
totals determine whole-model power; immediate ``Total ...`` groups provide an
independent accounting check. Detailed nodes preserve the printer hierarchy,
including fields which McPAT omits rather than reporting as zero.
"""

from decimal import Decimal, InvalidOperation
import math
import re


FIELDS = {
    "Area": ("area_mm2", "mm^2"),
    "Area Overhead": ("area_overhead_mm2", "mm^2"),
    "Peak Power": ("peak_power_w", "W"),
    "Total Leakage": ("reported_total_leakage_w", "W"),
    "Peak Dynamic": ("peak_dynamic_w", "W"),
    "Subthreshold Leakage": ("subthreshold_leakage_w", "W"),
    "Subthreshold Leakage with power gating": ("power_gated_subthreshold_leakage_w", "W"),
    "Gate Leakage": ("gate_leakage_w", "W"),
    "Runtime Dynamic": ("runtime_dynamic_w", "W"),
}
POWER_FIELDS = ("runtime_dynamic_w", "subthreshold_leakage_w", "gate_leakage_w")
GROUP_FIELDS = ("area_mm2",) + POWER_FIELDS
SUMMARY_GROUPS = {
    "Total Cores", "Total L2s", "Total L3s", "Total First Level Directory",
    "Total Second Level Directory", "Total NoCs (Network/Bus)", "Total MCs",
    "Total Flash/SSD Controllers", "Total NIUs", "Total PCIes",
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _number(token, label, positive=False):
    _require(not isinstance(token, bool), label + " is not a boolean")
    try:
        result = Decimal(str(token))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise ValueError(label + " is not a number") from error
    _require(result.is_finite(), label + " must be finite")
    _require(result > 0 if positive else result >= 0,
             label + (" must be positive" if positive else " must be nonnegative"))
    _require(math.isfinite(float(result)), label + " exceeds output numeric range")
    return result


def _half_print_unit(value):
    """Default cout precision in pinned main.cc is six significant digits.

    Trailing zeros are suppressed: e.g. ``56.98`` is still a six-significant-
    digit result, not an uncertainty of 0.005 W. Scientific notation follows
    the same rule. Zero is printed only for zero in this output contract.
    """
    return Decimal(0) if not value else Decimal("0.5").scaleb(value.adjusted() - 5)


def _accounting(label, expected, terms):
    actual = sum(terms, Decimal(0))
    tolerance = _half_print_unit(expected) + sum(
        (_half_print_unit(value) for value in terms), Decimal(0))
    difference = abs(expected - actual)
    _require(difference <= tolerance,
             "McPAT accounting mismatch for {}: {} vs {} (rounding allowance {})".format(
                 label, expected, actual, tolerance))
    return {"name": label, "status": "PASS", "reported": float(expected),
            "sum": float(actual), "absolute_difference": float(difference),
            "printed_rounding_allowance": float(tolerance)}


def parse_mcpat_output(text, roi_seconds):
    """Return validated model power/energy and the unflattened output tree.

    ``roi_seconds`` is the complete simulated ROI duration, never host elapsed
    time. It may be a decimal string or a finite positive numeric value.
    Incomplete, inconsistent, nonfinite, or policy-incompatible output raises
    ValueError. Timing warnings are returned explicitly and are not hidden by
    successful numeric parsing. The caller must also check process exit/stderr.
    """
    _require(isinstance(text, str) and text.strip(), "McPAT stdout is empty")
    duration = _number(roi_seconds, "ROI seconds", positive=True)
    _require("Using Long Channel Devices When Appropriate" not in text,
             "This pilot parser requires longer_channel_device=0")
    _require("Subthreshold Leakage with power gating" not in text,
             "This pilot parser requires power_gating=0")
    lines = text.expandtabs(8).splitlines()
    source_warnings, unparsed, roots, stack, numbers = [], [], [], [], {}
    started = False

    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"(?i)^warning\s*:", stripped):
            source_warnings.append({"line": lineno, "text": stripped})
            continue
        _require(not re.match(r"(?i)^(?:error|fatal)\s*:", stripped),
                 "McPAT stdout contains an error at line {}: {}".format(lineno, stripped))
        if stripped == "Processor:":
            started = True
        if not started or set(stripped) == {"*"}:
            continue
        indent = len(line) - len(line.lstrip())
        if "=" in stripped:
            label, raw = (part.strip() for part in stripped.split("=", 1))
            if label not in FIELDS:
                unparsed.append({"line": lineno, "text": stripped})
                continue
            _require(bool(stack), "Metric before a component heading")
            node = stack[-1]
            _require(indent > node["indent"], "Metric indentation does not belong to its component")
            parts = raw.split()
            key, unit = FIELDS[label]
            _require(len(parts) == 2 and parts[1] == unit,
                     "Unexpected unit/value for {} at line {}".format(label, lineno))
            value = _number(parts[0], label)
            _require(key not in node["metrics"],
                     "Duplicate {} for component {}".format(label, node["name"]))
            node["metrics"][key] = float(value)
            node["printed_values"][key] = parts[0]
            numbers[id(node)][key] = value
            continue

        # Detailed cache/NoC names such as L2 and BUSES have no trailing colon.
        # Component labels can contain internal colons, e.g. '(Count: 4 )'.
        annotation = None
        if stripped.endswith(":"):
            name = stripped[:-1].strip()
        elif stripped.startswith("Total ") and ":" in stripped:
            name, annotation = (part.strip() for part in stripped.split(":", 1))
        elif indent == 0:
            name = stripped
        else:
            unparsed.append({"line": lineno, "text": stripped})
            continue
        _require(bool(name), "Empty component heading")
        node = {"name": name, "annotation": annotation, "indent": indent,
                "line": lineno, "metrics": {}, "printed_values": {}, "children": []}
        numbers[id(node)] = {}
        while stack and indent <= stack[-1]["indent"]:
            stack.pop()
        (stack[-1]["children"] if stack else roots).append(node)
        stack.append(node)

    processor_nodes = [node for node in roots if node["name"] == "Processor"]
    _require(len(processor_nodes) == 1, "Need exactly one top-level Processor section")
    processor_node = processor_nodes[0]
    processor_values = numbers[id(processor_node)]
    required = GROUP_FIELDS + ("reported_total_leakage_w",)
    _require(all(key in processor_values for key in required),
             "Processor section lacks required area/runtime/leakage fields")
    groups = processor_node["children"]
    _require(bool(groups), "Processor summary groups are missing")
    names = [node["name"] for node in groups]
    _require(len(set(names)) == len(names), "Duplicate Processor summary group")
    _require(all(name in SUMMARY_GROUPS for name in names), "Unknown Processor summary group")
    for group in groups:
        _require(all(key in numbers[id(group)] for key in GROUP_FIELDS),
                 "Summary group lacks required fields: " + group["name"])

    checks = [_accounting("processor_total_leakage", processor_values["reported_total_leakage_w"],
                          [processor_values["subthreshold_leakage_w"], processor_values["gate_leakage_w"]])]
    for key in GROUP_FIELDS:
        checks.append(_accounting("processor_groups_" + key, processor_values[key],
                                  [numbers[id(group)][key] for group in groups]))
    if "peak_dynamic_w" in processor_values and all(
            "peak_dynamic_w" in numbers[id(group)] for group in groups):
        checks.append(_accounting("processor_groups_peak_dynamic_w", processor_values["peak_dynamic_w"],
                                  [numbers[id(group)]["peak_dynamic_w"] for group in groups]))
    if "peak_power_w" in processor_values and "peak_dynamic_w" in processor_values:
        checks.append(_accounting("processor_peak_power", processor_values["peak_power_w"],
                                  [processor_values["peak_dynamic_w"], processor_values["subthreshold_leakage_w"],
                                   processor_values["gate_leakage_w"]]))

    leakage = processor_values["subthreshold_leakage_w"] + processor_values["gate_leakage_w"]
    dynamic = processor_values["runtime_dynamic_w"]
    average = dynamic + leakage
    processor = dict(processor_node["metrics"])
    processor.update({"static_leakage_w": float(leakage), "average_power_w": float(average),
                      "energy_j": float(average * duration), "dynamic_energy_j": float(dynamic * duration),
                      "static_energy_j": float(leakage * duration)})
    _require(all(math.isfinite(value) for value in processor.values()), "Power/energy overflow")
    timing_warnings = [entry for entry in source_warnings if "cannot satisfy" in entry["text"].lower()
                       and any(word in entry["text"].lower() for word in ("throughput", "latency"))]
    return {
        "schema_version": 1, "status": "PASS", "scope": "McPAT printed-output parsing and accounting only",
        "roi_seconds": float(duration), "roi_seconds_decimal": str(duration),
        "processor": processor, "summary_groups": groups, "components": roots,
        "accounting_checks": checks, "source_warnings": source_warnings,
        "timing_constraint_warnings": timing_warnings,
        "timing_warning_free": not timing_warnings,
        "timing_constraints_satisfied": False if timing_warnings else None,
        "unparsed_metadata": unparsed,
        "leakage_policy": {"longer_channel_device": 0, "power_gating": 0,
                           "formula": "Runtime Dynamic + Subthreshold Leakage + Gate Leakage"},
        "coverage_warnings": [
            "These are an abstract McPAT model's estimates, not measurements or calibration to a physical CPU.",
            "Leakage uses the configured fixed evaluation temperature; no HotSpot temperature feedback is included.",
            "Processor totals and Total groups overlap detailed Core/cache/NoC nodes. Do not sum flattened components.",
            "Detailed nodes may represent homogeneous components with mixed per-instance/aggregate reporting; do not infer multiplicities from indentation.",
            "Some nested McPAT nodes omit area or gate leakage; absent fields are unreported, never assumed zero.",
            "Printed values have six significant digits; energy uses the exact supplied simulated ROI duration.",
            "No stdout timing warning is not timing signoff. The caller must retain stderr, return code and input-model provenance.",
        ],
    }
