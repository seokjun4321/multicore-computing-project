"""McPAT cache and uncore mapping from audited MESI_Two_Level ROI evidence.

Demand transitions and memory requests drive a circuit surrogate. The caller
must confirm the ROI audit and pass the exact selected statistics text.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re


RUBY = "board.cache_hierarchy.ruby_system."
GEM5_SOURCE = "https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/"
MCPAT_SOURCE = "https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/"

# Pinned protocol schema, not a permissive missing-stat default. Positive rows
# used by this particular corrected pilot are additionally required below.
L2_STATES = set("NP SS M MT M_I MT_I MCT_I I_I S_I ISS IS IM SS_MB MT_MB MT_IIB MT_IB MT_SB".split())
L2_EVENTS = set(("L1_GET_INSTR L1_GETS L1_GETX L1_UPGRADE L1_PUTX L1_PUTX_old "
                 "L2_Replacement L2_Replacement_clean Mem_Data Mem_Ack WB_Data WB_Data_clean "
                 "Ack Ack_all Unblock Exclusive_Unblock MEM_Inv").split())
DIR_STATES = set("I ID ID_W M IM MI M_DRD M_DRDI M_DWR M_DWRI".split())
DIR_EVENTS = set("Fetch Data Memory_Data Memory_Ack DMA_READ DMA_WRITE CleanReplacement".split())

L1_DEMAND_ROWS = (
    "NP.Load", "E.Load", "M.Load", "NP.Store", "E.Store", "M.Store",
    "NP.Ifetch", "S.Ifetch", "M_I.Load",
)
L2_PILOT_ROWS = (
    "NP.L1_GET_INSTR", "NP.L1_GETS", "NP.L1_GETX", "SS.L1_GET_INSTR",
    "SS.L2_Replacement_clean", "M.L1_GET_INSTR", "M.L1_GETS", "M.L1_GETX",
    "M.L2_Replacement", "M.L2_Replacement_clean", "M.MEM_Inv", "MT.L1_PUTX",
    "MT.MEM_Inv", "M_I.Mem_Ack", "M_I.MEM_Inv", "MT_I.WB_Data", "MT_I.MEM_Inv",
    "I_I.Ack_all", "ISS.Mem_Data", "IS.Mem_Data", "IM.Mem_Data", "MT_MB.Exclusive_Unblock",
)
DIR_PILOT_ROWS = (
    "I.Fetch", "I.DMA_READ", "I.DMA_WRITE", "ID.Memory_Data", "ID_W.Memory_Ack",
    "M.Data", "M.DMA_READ", "M.DMA_WRITE", "M.CleanReplacement", "IM.Memory_Data",
    "MI.Memory_Ack", "M_DRD.Data", "M_DRDI.Memory_Ack", "M_DWR.Data", "M_DWRI.Memory_Ack",
)
L1_READ_MISSES = ("NP.Load", "I.Load", "NP.Load_Linked", "I.Load_Linked", "S.Load_Linked")
L1_READ_HITS = ("S.Load", "E.Load", "M.Load", "LLSC_E.Load", "LLSC_M.Load",
                "E.Load_Linked", "M.Load_Linked", "LLSC_E.Load_Linked", "LLSC_M.Load_Linked")
L1_WRITE_MISSES = ("NP.Store", "I.Store", "S.Store")
L1_WRITE_HITS = ("E.Store", "M.Store", "LLSC_E.Store", "LLSC_M.Store")
L1_INST_MISSES = ("NP.Ifetch", "I.Ifetch")
L1_INST_HITS = ("S.Ifetch", "E.Ifetch", "M.Ifetch", "LLSC_E.Ifetch", "LLSC_M.Ifetch")
L2_READ_MISSES = ("NP.L1_GETS", "NP.L1_GET_INSTR", "IS.L1_GETS", "IS.L1_GET_INSTR",
                  "ISS.L1_GETS", "ISS.L1_GET_INSTR", "MT.L1_GETS", "MT.L1_GET_INSTR")
L2_READ_HITS = ("SS.L1_GETS", "SS.L1_GET_INSTR", "M.L1_GETS", "M.L1_GET_INSTR")
L2_WRITE_MISSES = ("NP.L1_GETX", "MT.L1_GETX")
L2_WRITE_HITS = ("SS.L1_GETX", "SS.L1_UPGRADE", "M.L1_GETX")
MESSAGE_BYTES = {
    "Control": 8, "Request_Control": 8, "Response_Data": 72,
    "Response_Control": 8, "Writeback_Data": 72, "Writeback_Control": 8,
}


def default_policy(l2_pipeline=False) -> dict:
    """Return all physical choices needed by this limited uncore model."""
    return {
        "version": 1,
        "scope": "pipelined_l2_simsmall" if l2_pipeline else "corrected_m2_blackscholes_simsmall_c1w4_only",
        "on_chip_voltage_v": 1.0,
        "device_type": 0,
        "cache_activity": "checked_architectural_demand_request_surrogate",
        "cache_throughput_cycles": 1,
        "l1_latency_cycles": 1,
        "l2_latency_cycles": 10 if l2_pipeline else 1,
        "cache_timing_policy": "abstract_targets_preserve_CACTI_timing_warnings",
        "aux_buffer_entries": 16,
        "aux_buffer_policy": "generic_miss_fill_prefetch_writeback_overhead_not_measured_prefetching",
        "peak_reference_duty_cycle": 1.0,
        "excluded_peripheral_circuits": ["network_interface_unit", "PCIe_controller", "flash_controller"],
        "directory": {
            "type": 1,
            "entries": 32768,
            "entry_bytes": 8,
            "associativity": 16,
            "banks": 1,
            "throughput_cycles": 1,
            "latency_cycles": 6,
            "activity": "one_read_and_rewrite_per_L2_and_directory_state_event",
            "miss_policy": "declared_ideal_all_hit",
            "scope": "combined_L2_sharer_owner_state_and_memory_directory_surrogate",
        },
        "noc": {
            "type": 1,
            "flit_bits": 128,
            "virtual_channels_per_port": 3,
            "buffer_entries_per_vc": 8,
            "horizontal_nodes": 5,
            "vertical_nodes": 1,
            "has_global_link": 1,
            "link_throughput_cycles": 1,
            "link_latency_cycles": 1,
            "chip_coverage": 1.0,
            "link_routing_over_percentage": 0.5,
            "activity": "sum_forwarded_messages_times_per_message_ceiling_flits",
            "layout": "McPAT_5_by_1_wire_length_proxy_for_full_connected_network",
        },
        "mc": {
            "type": 0,
            "clock_mhz": 800,
            "peak_transfer_rate_mb_per_s": 12800,
            "with_phy": 1,
            "lvds": 0,
            "request_window_entries": 96,
            "io_buffer_entries": 64,
            "addressbus_width_bits": 48,
            "ecc_policy": "retain_McPAT_native_one_eighth_overhead",
            "activity": "accepted_64_byte_MemCtrl_requests_including_DMA",
            "external_dram_power_included": False,
        },
    }


def _require(condition, message):
    if not condition:
        raise ValueError("McPAT uncore: " + message)


def _count(stats, name):
    _require(name in stats, "required measured counter missing: " + name)
    try:
        value = Decimal(str(stats[name]))
    except (InvalidOperation, ValueError):
        raise ValueError("McPAT uncore: invalid measured counter: " + name) from None
    _require(value.is_finite() and value >= 0 and value == value.to_integral_value(),
             "counter must be a finite nonnegative integer: " + name)
    return int(value)


def _one(value, description):
    _require(isinstance(value, list) and len(value) == 1,
             description + " must contain exactly one object in this pilot")
    _require(isinstance(value[0], dict), description + " has an invalid object")
    return value[0]


def _component(identifier, name, params, stats):
    return {"id": identifier, "name": name, "params": params, "stats": stats, "children": []}


def _vector(*values):
    return ",".join(str(v) for v in values)


def _cache_totals(stats, path):
    result = {kind: _count(stats, path + ".m_demand_" + kind)
              for kind in ("accesses", "hits", "misses")}
    _require(result["accesses"] == result["hits"] + result["misses"],
             path + " demand hits/misses do not sum to accesses")
    return result


def _events(stats, controller, states, events, required_rows, sparse=False):
    prefix = RUBY + controller + "."
    result = {}
    pattern = re.compile(r"([A-Z0-9_]+)\.([A-Za-z0-9_]+)")
    for name in stats:
        if not name.startswith(prefix):
            continue
        match = pattern.fullmatch(name[len(prefix):])
        if match:
            state, event = match.groups()
            _require(state in states and event in events,
                     "unreviewed protocol state/event counter: " + name)
            result[state + "." + event] = _count(stats, name)
    for row in required_rows:
        # Pinned SLICC state/event summaries are flagged nozero. Only use
        # this interpretation on the audited pipelined-L2 ROI.
        if sparse and row not in result:
            result[row] = 0
        else:
            _count(stats, prefix + row)
    return result


def _geometry(config, policy):
    board = config["board"]
    cores = len(board["processor"]["switch"])
    ruby = board["cache_hierarchy"]["ruby_system"]
    l1 = sorted(ruby["l1_controllers"], key=lambda controller: controller["version"])
    _require([controller["version"] for controller in l1] == list(range(cores)),
             "Missing or duplicate private L1 controller")
    l2 = _one(ruby["l2_controllers"], "L2 controller configuration")
    _one(ruby["directory_controllers"], "directory controller configuration")
    _require(board["cache_line_size"] == 64, "only 64-byte cache lines are reviewed")
    _require(board["clk_domain"]["clock"] == [333], "expected audited 333-ps board clock")
    _require(all(ctrl["enable_prefetch"] is False for ctrl in l1), "prefetching must remain disabled")
    _require(all(ctrl["clk_domain"] == "board.clk_domain" for ctrl in l1 + [l2]),
             "cache clock mismatch")
    caches = [(controller[cache], 32768, 8) for controller in l1 for cache in ("L1Icache", "L1Dcache")]
    for cache, capacity, assoc in caches + [(l2["L2cache"], 2097152, 16)]:
        expected = {"type": "RubyCache", "size": capacity, "assoc": assoc,
                    "dataArrayBanks": 1, "tagArrayBanks": 1,
                    "dataAccessLatency": 1, "tagAccessLatency": 1,
                    "resourceStalls": cache is l2["L2cache"] and policy["l2_latency_cycles"] == 10,
                    "block_size": 0}
        _require(all(cache[k] == v for k, v in expected.items()),
                 "cache geometry differs from reviewed pilot: " + cache["path"])
    if policy["l2_latency_cycles"] == 10:
        _require(l2["l2_hit_data_latency"] == policy["l2_latency_cycles"] and
                 l2["L2cache"]["dataAccessLatency"] == policy["cache_throughput_cycles"],
                 "L2 direct-hit latency and initiation interval differ from McPAT targets")

    network = ruby["network"]
    _require(network["type"] == "SimpleNetwork" and network["clk_domain"] == "board.clk_domain",
             "expected board-clock SimpleNetwork")
    _require((network["control_msg_size"], network["data_msg_size"],
              network["number_of_virtual_networks"], network["buffer_size"],
              network["endpoint_bandwidth"]) == (8, 64, 3, 0, 1000),
             "unreviewed SimpleNetwork sizing or bandwidth")
    routers = network["routers"]
    router_count = cores + 4
    _require(len(routers) == router_count and {r["router_id"] for r in routers} == set(range(router_count)),
             "Expected one router per CPU, L2, directory and two DMA endpoints")
    paths = {r["path"] for r in routers}
    _require(all(r["type"] == "Switch" and r["latency"] == 1 and
                 r["virt_nets"] == 3 and r["clk_domain"] == "board.clk_domain" for r in routers),
             "router configuration differs from reviewed pilot")
    internal, external = network["int_links"], network["ext_links"]
    _require(len(internal) == router_count * (router_count - 1) and
             {(link["src_node"], link["dst_node"]) for link in internal} ==
             {(a, b) for a in paths for b in paths if a != b},
             "internal topology must be a directed full connection")
    _require(len(external) == router_count and {link["int_node"] for link in external} == paths and
             len({link["ext_node"] for link in external}) == router_count,
             "one external endpoint per router is required")
    _require(all(link["bandwidth_factor"] == 16 and link["latency"] == 1
                 for link in internal + external), "link width or latency differs from reviewed pilot")

    mc = _one(board["memory"]["mem_ctrl"], "memory controller configuration")
    dram = mc["dram"]
    _require(mc["type"] == "MemCtrl" and dram["type"] == "DRAMInterface", "unreviewed memory interface")
    _require(all(dram[k] == v for k, v in {
        "tCK": 1250, "beats_per_clock": 2, "device_bus_width": 8,
        "devices_per_rank": 8, "ranks_per_channel": 2,
        "read_buffer_size": 32, "write_buffer_size": 64,
    }.items()), "memory channel differs from reviewed DDR3-1600 pilot")
    _require(policy["directory"]["entries"] == l2["L2cache"]["size"] // board["cache_line_size"],
             "directory surrogate entry count must match L2 line count")
    return l1, l2, network, mc


def _cache_activity(stats, l1, l2, sparse=False):
    itotal = _cache_totals(stats, l1["L1Icache"]["path"])
    dtotal = _cache_totals(stats, l1["L1Dcache"]["path"])
    l2total = _cache_totals(stats, l2["L2cache"]["path"])
    prefix = RUBY + "L1Cache_Controller."
    l1events = {row: _count(stats, prefix + row) for row in L1_DEMAND_ROWS}
    for name in stats:
        if name.startswith(prefix) and re.fullmatch(r"[A-Z0-9_]+\.(Load|Store|Ifetch)", name[len(prefix):]):
            _require(name[len(prefix):] in L1_DEMAND_ROWS or _count(stats, name) == 0,
                     "unreviewed L1 demand state/event: " + name)
    dreads = sum(l1events[s + ".Load"] for s in ("NP", "E", "M"))
    dwrites = sum(l1events[s + ".Store"] for s in ("NP", "E", "M"))
    drmiss, dwmiss = l1events["NP.Load"], l1events["NP.Store"]
    _require(dreads + dwrites == dtotal["accesses"] and drmiss + dwmiss == dtotal["misses"],
             "L1D classified demand requests disagree with Ruby demand totals")
    _require(l1events["NP.Ifetch"] == itotal["misses"] and
             l1events["S.Ifetch"] == itotal["hits"], "L1I state events disagree with Ruby demand totals")

    l2events = _events(stats, "L2Cache_Controller", L2_STATES, L2_EVENTS, L2_PILOT_ROWS, sparse)
    allowed_demands = {row for row in L2_PILOT_ROWS if row.split(".")[1] in
                       {"L1_GETS", "L1_GETX", "L1_GET_INSTR", "L1_UPGRADE"}}
    for row, value in l2events.items():
        if row.split(".")[1] in {"L1_GETS", "L1_GETX", "L1_GET_INSTR", "L1_UPGRADE"}:
            _require(row in allowed_demands or value == 0, "unreviewed L2 demand state/event: " + row)
    l2reads = sum(l2events[row] for row in ("NP.L1_GETS", "M.L1_GETS", "NP.L1_GET_INSTR",
                                           "SS.L1_GET_INSTR", "M.L1_GET_INSTR"))
    l2writes = l2events["NP.L1_GETX"] + l2events["M.L1_GETX"]
    l2rmiss = l2events["NP.L1_GETS"] + l2events["NP.L1_GET_INSTR"]
    l2wmiss = l2events["NP.L1_GETX"]
    _require(l2reads + l2writes == l2total["accesses"] and l2rmiss + l2wmiss == l2total["misses"],
             "L2 classified demand requests disagree with Ruby demand totals")

    def accesses(reads, writes, read_misses, write_misses):
        return {"read_accesses": reads, "write_accesses": writes,
                "read_misses": read_misses, "write_misses": write_misses}

    return ({"read_accesses": itotal["accesses"], "read_misses": itotal["misses"]},
            accesses(dreads, dwrites, drmiss, dwmiss),
            accesses(l2reads, l2writes, l2rmiss, l2wmiss), l1events, l2events)


def _profiled_cache_activity(stats, l1, l2, raw_roi):
    """Decode SLICC's per-controller vectors, and reconcile to cache scalars."""
    prefix = RUBY + "L1Cache_Controller."
    transitions = [{} for _ in l1]
    for line in raw_roi.splitlines():
        columns = line.split("#", 1)[0].split("|")
        fields = columns[0].split()
        if not fields or not fields[0].startswith(prefix):
            continue
        row = fields[0][len(prefix):]
        if not re.fullmatch(r"[A-Z0-9_]+\.(Load|Store|Ifetch|Load_Linked)", row):
            continue
        if len(l1) == 1:
            transitions[0][row] = _count(stats, fields[0])
        else:
            _require(len(columns) == len(l1) + 1, "Invalid L1 controller vector: " + row)
            values = [_count({"value": column.split()[0]}, "value") for column in columns[1:]]
            _require(sum(values) == _count(stats, fields[0] + "::total"),
                     "L1 controller vector sum differs from the reported total: " + row)
            for events, value in zip(transitions, values):
                events[row] = value

    def classify(events, reads, read_misses, writes, write_misses, config):
        result = {"read_accesses": reads + read_misses, "write_accesses": writes + write_misses,
                  "read_misses": read_misses, "write_misses": write_misses}
        totals = _cache_totals(stats, config["path"])
        _require(result["read_accesses"] + result["write_accesses"] == totals["accesses"] and
                 read_misses + write_misses == totals["misses"],
                 "Profiled demand traffic does not reconcile: " + config["path"] + " " +
                 str(result) + " vs " + str(totals) + " transitions=" + str(events))
        return result

    def summed(events, rows):
        return sum(events.get(row, 0) for row in rows)

    private = []
    for controller, events in zip(l1, transitions):
        instruction = classify(events, summed(events, L1_INST_HITS), summed(events, L1_INST_MISSES),
                               0, 0, controller["L1Icache"])
        data = classify(events, summed(events, L1_READ_HITS), summed(events, L1_READ_MISSES),
                        summed(events, L1_WRITE_HITS), summed(events, L1_WRITE_MISSES),
                        controller["L1Dcache"])
        private.append(({"read_accesses": instruction["read_accesses"],
                         "read_misses": instruction["read_misses"]}, data))
    l2events = _events(stats, "L2Cache_Controller", L2_STATES, L2_EVENTS, L2_PILOT_ROWS, sparse=True)
    shared = classify(l2events, summed(l2events, L2_READ_HITS), summed(l2events, L2_READ_MISSES),
                      summed(l2events, L2_WRITE_HITS), summed(l2events, L2_WRITE_MISSES), l2["L2cache"])
    return private, shared, transitions, l2events


def _network_activity(stats, network, flit_bits, sparse=False):
    prefix = network["path"] + "."
    flit_bytes = flit_bits // 8
    counts, bytes_by_type, flits_by_type = {}, {}, {}
    for kind, size in MESSAGE_BYTES.items():
        count_key, byte_key = prefix + "msg_count." + kind, prefix + "msg_byte." + kind
        if sparse and count_key not in stats and byte_key not in stats:
            counts[kind], bytes_by_type[kind] = 0, 0
        else:
            counts[kind] = _count(stats, count_key)
            bytes_by_type[kind] = _count(stats, byte_key)
        _require(counts[kind] * size == bytes_by_type[kind],
                 "network message count/byte identity failed: " + kind)
        flits_by_type[kind] = counts[kind] * ((size + flit_bytes - 1) // flit_bytes)
    for name in stats:
        for family in ("msg_count.", "msg_byte."):
            if name.startswith(prefix + family):
                _require(name[len(prefix + family):] in MESSAGE_BYTES or _count(stats, name) == 0,
                         "unreviewed network message type: " + name)
    msg_total, byte_total = sum(counts.values()), sum(bytes_by_type.values())
    data_total = sum(counts[k] * network["data_msg_size"] for k in counts if k.endswith("_Data"))
    # These corrected throttle scalars are unconditional, including zero ports.
    throttle_sums = {key: 0 for key in ("total_msg_count", "total_msg_bytes", "total_data_msg_bytes")}
    # The pinned m5.stats._bindStatHierarchy uses unpadded vector indices.
    # SimObject paths in config.json are padded for vectors with more than ten entries.
    router_count = len(network["routers"])
    for index in range(router_count):
        stats_path = f"{prefix}routers{index}"
        paths = sorted(name.removesuffix("total_msg_count") for name in stats
                       if re.fullmatch(re.escape(stats_path) + r"\.throttle\d+\.total_msg_count", name))
        _require(len(paths) == router_count,
                 "required measured counter missing or duplicated: router throttle count")
        for path in paths:
            for key in throttle_sums:
                throttle_sums[key] += _count(stats, path + key)
    _require((msg_total, byte_total, data_total) == tuple(throttle_sums.values()),
             "whole-network totals disagree with corrected per-throttle ROI counters")
    return {"message_counts": counts, "message_bytes": bytes_by_type,
            "forwarding_flit_equivalents_by_type": flits_by_type,
            "forwarding_flit_equivalents": sum(flits_by_type.values()),
            "messages": msg_total, "bytes": byte_total, "data_payload_bytes": data_total}


def build_uncore(config, stats, policy, timebase, *, raw_roi=None) -> dict:
    """Construct L1 children and ordered directory/L2/NoC/MC XML components."""
    _require(policy in (default_policy(), default_policy(l2_pipeline=True)),
             "policy differs from the reviewed uncore contract")
    clock = timebase["xml_clock_mhz"]
    _require(clock == 3003 and Decimal(timebase["roi_seconds"]) > 0 and
             Decimal(timebase["total_cycles"]) == Decimal(timebase["roi_seconds"]) * Decimal(clock) * 1000000,
             "invalid shared McPAT execution-time normalization")
    l1, l2, network, mc = _geometry(config, policy)
    sparse = policy["l2_latency_cycles"] == 10
    if sparse and raw_roi is not None:
        private, l2act, l1events, l2events = _profiled_cache_activity(stats, l1, l2, raw_roi)
    else:
        iact, dact, l2act, events, l2events = _cache_activity(stats, _one(l1, "L1 controller"), l2, sparse)
        private, l1events = [(iact, dact)], [events]
    devents = _events(stats, "Directory_Controller", DIR_STATES, DIR_EVENTS, DIR_PILOT_ROWS, sparse)
    dir_accesses = sum(l2events.values()) + sum(devents.values())
    net_activity = _network_activity(stats, network, policy["noc"]["flit_bits"], sparse)
    mcpath = mc["path"] + "."
    reads, writes = _count(stats, mcpath + "readReqs"), _count(stats, mcpath + "writeReqs")
    _require(_count(stats, mcpath + "bytesReadSys") == reads * 64 and
             _count(stats, mcpath + "bytesWrittenSys") == writes * 64,
             "accepted memory-controller requests must each transfer 64 bytes")
    directory_reads = devents["I.Fetch"] + devents["I.DMA_READ"]
    directory_writes = sum(devents[row] for row in ("M.Data", "M_DRD.Data", "M_DWR.Data", "I.DMA_WRITE"))
    if len(l1) == 1:
        _require((reads, writes) == (directory_reads, directory_writes),
                 "directory dispatches do not reconcile with accepted memory requests")

    buffers = _vector(*([policy["aux_buffer_entries"]] * 4))
    common = {"clockrate": clock, "vdd": policy["on_chip_voltage_v"],
              "power_gating_vcc": -1, "device_type": policy["device_type"]}

    def cache_config(cache, latency, writeback):
        # Entry [6] is a compatibility placeholder: pinned McPAT overrides it.
        return _vector(cache["size"], 64, cache["assoc"], cache["dataArrayBanks"],
                       policy["cache_throughput_cycles"], latency, 512, writeback)

    caches = []
    for index, (controller, (iact, dact)) in enumerate(zip(l1, private)):
        icache = _component(f"system.core{index}.icache", "icache", {
            "icache_config": cache_config(controller["L1Icache"], policy["l1_latency_cycles"], 0),
            "buffer_sizes": buffers}, iact)
        dcache = _component(f"system.core{index}.dcache", "dcache", {
            "dcache_config": cache_config(controller["L1Dcache"], policy["l1_latency_cycles"], 1),
            "buffer_sizes": buffers}, dact)
        caches.append([icache, dcache])

    dp = policy["directory"]
    directory = _component("system.L1Directory0", "L1Directory0", {
        **common, "Directory_type": dp["type"],
        "Dir_config": _vector(dp["entries"] * dp["entry_bytes"], dp["entry_bytes"],
                              dp["associativity"], dp["banks"], dp["throughput_cycles"], dp["latency_cycles"]),
        "buffer_sizes": buffers}, {
            "read_accesses": dir_accesses, "write_accesses": dir_accesses,
            "read_misses": 0, "write_misses": 0, "duty_cycle": policy["peak_reference_duty_cycle"]})
    l2cache = _component("system.L20", "L20", {
        **common, "L2_config": cache_config(l2["L2cache"], policy["l2_latency_cycles"], 1),
        "buffer_sizes": buffers, "merged_dir": 0},
        {**l2act, "duty_cycle": policy["peak_reference_duty_cycle"]})
    router_count = len(network["routers"])
    np = dict(policy["noc"], horizontal_nodes=router_count,
              layout=f"McPAT_{router_count}_by_1_wire_length_proxy_for_full_connected_network")
    noc = _component("system.NoC0", "noc0", {
        "clockrate": clock, "vdd": policy["on_chip_voltage_v"], "power_gating_vcc": -1,
        "type": np["type"], "horizontal_nodes": np["horizontal_nodes"], "vertical_nodes": np["vertical_nodes"],
        "has_global_link": np["has_global_link"], "link_throughput": np["link_throughput_cycles"],
        "link_latency": np["link_latency_cycles"], "input_ports": router_count, "output_ports": router_count,
        "virtual_channel_per_port": np["virtual_channels_per_port"],
        "input_buffer_entries_per_vc": np["buffer_entries_per_vc"], "flit_bits": np["flit_bits"],
        "chip_coverage": np["chip_coverage"], "link_routing_over_percentage": np["link_routing_over_percentage"]},
        {"total_accesses": net_activity["forwarding_flit_equivalents"],
         "duty_cycle": policy["peak_reference_duty_cycle"]})
    mp = policy["mc"]
    memctrl = _component("system.mc", "mc", {
        "type": mp["type"], "mc_clock": mp["clock_mhz"], "vdd": policy["on_chip_voltage_v"],
        "power_gating_vcc": -1, "peak_transfer_rate": mp["peak_transfer_rate_mb_per_s"],
        "block_size": 64, "number_mcs": 1, "memory_channels_per_mc": 1,
        "number_ranks": mc["dram"]["ranks_per_channel"], "withPHY": mp["with_phy"],
        "req_window_size_per_channel": mp["request_window_entries"],
        "IO_buffer_size_per_channel": mp["io_buffer_entries"],
        "databus_width": mc["dram"]["device_bus_width"] * mc["dram"]["devices_per_rank"],
        "addressbus_width": mp["addressbus_width_bits"], "LVDS": mp["lvds"]},
        {"memory_accesses": reads + writes, "memory_reads": reads, "memory_writes": writes})
    # These are scope exclusions, not measured zero traffic. Processor::Processor
    # instantiates each only when its unit count is positive. XML_Parse still
    # requires their positional nodes. Do not fabricate activity for excluded IP.
    peripherals = [
        _component("system.niu", "niu", {"number_units": 0}, {}),
        _component("system.pcie", "pcie", {"number_units": 0, "num_channels": 0}, {}),
        _component("system.flashc", "flashc", {"number_flashcs": 0}, {}),
    ]

    notes = [
        {"component": "cache", "classification": "direct_geometry_derived_demand_activity_with_declared_physical_proxy",
         "activity": {"private": [{"L1I": i, "L1D": d} for i, d in private], "L2": l2act},
         "required_inputs": "Pinned SLICC nozero rows may be omitted; cache demand totals must reconcile.",
         "L1_demand_transition_rows_by_controller": l1events,
         "limitations": [
             "Demand classes are not measured tag/data-array activations; L2 GETX is modeled as a write-class request.",
             "L2 PUTX is not added as a data write: returned clean messages do not always write a data array.",
             "ROI-boundary in-flight traffic means L1 instruction misses need not equal L2 instruction requests.",
             "McPAT native cache miss/fill/writeback activity proxies are retained; no extra duplicate fill count is appended.",
             "L1 and L2 timing entries are analytical CACTI goals. Report the latency and initiation interval separately.",
             "Sixteen-entry auxiliary buffers are generic controller overhead. The modeled prefetch-named buffer is not measured gem5 prefetching.",
             "Cache config output-width slot is ignored by this McPAT: L1 uses line_bits, shared L2/directory use line_bits/2.",
             "Shared caches use one native RW port; L1 ports are inherited from the separately declared CPU contract.",
             "Demand classes count the transitions with MESI demand profiling and exclude protocol retries.",
         ],
         "sources": [GEM5_SOURCE + "src/mem/ruby/protocol/MESI_Two_Level-L1cache.sm",
                     GEM5_SOURCE + "src/mem/ruby/protocol/MESI_Two_Level-L2cache.sm",
                     MCPAT_SOURCE + "core.cc", MCPAT_SOURCE + "sharedcache.cc", MCPAT_SOURCE + "array.cc"]},
        {"component": "directory", "classification": "declared_combined_metadata_surrogate",
         "geometry": dp, "L2_state_event_dispatches": sum(l2events.values()),
         "memory_directory_state_event_dispatches": sum(devents.values()),
         "reads": dir_accesses, "rewrites": dir_accesses,
         "L2_state_events": l2events, "memory_directory_state_events": devents,
         "state_event_presence_policy": "Pinned nozero state/event schema. Absent bins are zero in the audited pipelined L2 input.",
         "limitations": [
             "One read/rewrite per dispatch includes retries and unchanged values; this is not exact SRAM activity or a proven energy upper bound.",
             "All-hit directory misses=0 is a selected ideal-directory assumption, not an absent measurement filled with zero.",
             "32768 aligned 8-byte entries cover a chosen combined metadata budget; Ruby host pointers/objects do not define hardware SRAM geometry.",
             "McPAT adds tags according to its cache-style address interpretation; this does not implement an exact MESI directory structure.",
             "Separate Directory_type=1 (DC) with L2 merged_dir=0 avoids the pinned merged-directory runtime path.",
         ],
         "sources": [GEM5_SOURCE + "src/mem/ruby/protocol/MESI_Two_Level-dir.sm",
                     GEM5_SOURCE + "src/mem/ruby/structures/DirectoryMemory.cc",
                     MCPAT_SOURCE + "basic_components.h", MCPAT_SOURCE + "sharedcache.cc",
                     MCPAT_SOURCE + "XML_Parse.cc"]},
        {"component": "NoC", "classification": "topology_derived_geometry_declared_flit_and_wire_proxy",
         "activity": net_activity, "policy": np, "routers": router_count,
         "input_ports": router_count, "output_ports": router_count,
         "limitations": [
             "128-bit forwarding-flit equivalents use a separate ceiling for each message; gem5 SimpleNetwork did not simulate these physical flits.",
             "Counts already cover forwarding visits across the whole network; never multiply by router count or another hop factor.",
             "Three protocol virtual networks are mapped to three hardware VCs as a surrogate; eight-flit buffers are chosen despite unbounded simulated queues.",
             "McPAT uses an N-by-1 average wire geometry approximation for the fully connected graph.",
             "Duty cycle=1 is a peak reference; runtime uses total_accesses and the shared ROI seconds.",
         ],
         "sources": [GEM5_SOURCE + "src/mem/ruby/network/simple/Throttle.cc",
                     MCPAT_SOURCE + "noc.cc", MCPAT_SOURCE + "processor.cc"]},
        {"component": "mc", "classification": "measured_accepted_requests_declared_integrated_controller_and_PHY",
         "reads": reads, "writes": writes, "policy": mp,
         "directory_enqueued_requests": {"read": directory_reads, "write": directory_writes},
         "derived_native_ECC_line_bytes": 72, "derived_native_ECC_bus_bits": 72,
         "limitations": [
             "Includes accepted DMA traffic; counts are not DRAM-issued bursts or L2 misses.",
             "A directory request can be enqueued and accepted on opposite sides of a multicore ROI boundary.",
             "800 MHz is the DDR clock from tCK=1250 ps; McPAT doubles it internally. 12800 MB/s uses decimal units.",
             "A combined 96-entry request window and equal 64-entry IO buffers are chosen proxies for 32 read/64 write queues.",
             "48 address bits follows the configured guest CPUID LongModeAddressSize=0x3030 physical-address width; its use for McPAT MC geometry remains a proxy, not the multiplexed external DRAM pin count.",
             "LVDS=0 explicitly selects McPAT's generic non-LVDS PHY coefficient; it is not a calibrated DDR3 PHY.",
             "McPAT's automatic one-eighth ECC expansion and fixed background dynamic assumptions are retained; gem5 timing remains unchanged.",
             "External DRAM-chip, peripheral-controller, host-PC and board power are excluded, while their modeled on-chip traffic is retained.",
         ],
         "sources": [MCPAT_SOURCE + "memoryctrl.cc", MCPAT_SOURCE + "XML_Parse.cc"]},
        {"component": "XML", "classification": "pinned_native_consumer_contract",
         "limitations": [
             "Only fields consumed by the pinned energy paths are represented; ignored replacement/conflict/buffer statistics are not invented.",
             "No absent measured counter is replaced by zero. Zero misses appear only in the expressly selected ideal-directory model.",
             "Zero-count L2-directory/L3 homogeneity flags must be 0 because this parser otherwise advances past a nonexistent component.",
             "Zero-unit niu, pcie and flashc placeholders after mc satisfy the positional parser and expressly exclude these peripheral circuits, not their observed on-chip DMA traffic.",
         ], "sources": [MCPAT_SOURCE + "XML_Parse.cc", MCPAT_SOURCE + "processor.cc"]},
    ]
    return {
        "core_children": caches[0] if len(caches) == 1 else None,
        "private_cache_children": caches,
        # XML_Parse.cc consumes system children in this order, not by arbitrary id lookup.
        "system_children": [directory, l2cache, noc, memctrl] + peripherals,
        "system_params": {"number_of_L1Directories": 1, "number_of_L2Directories": 0,
                          "number_of_L2s": 1, "Private_L2": 0, "number_of_L3s": 0,
                          "number_of_NoCs": 1, "number_cache_levels": 2,
                          "homogeneous_L1Directories": 1, "homogeneous_L2Directories": 0,
                          "homogeneous_L2s": 1, "homogeneous_L3s": 0, "homogeneous_NoCs": 1},
        "mapping_notes": notes,
    }
