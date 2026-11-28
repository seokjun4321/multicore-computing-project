"""Bounded gem5 v24.1 x86 OoO -> native McPAT 1.3 CPU adapter.

This is a declared comparative analytical model, not a physical implementation
of gem5 or the host CPU.  It accepts the audited one-core, issue-width-four
pilot configuration only.  It does not select an ROI, modify gem5, or run McPAT.
The caller must audit the input, supply the common exact-time timebase, and add
the L1I/L1D components produced by the separate memory adapter.

All consumed activity fields are required unless the source pin explicitly
suppresses a zero value in a complete dump. Native array parameters are
comma-separated strings.
All returned objects are JSON serializable.  See default_policy() for physical
assumptions, approximation formulas, coverage exclusions, and pinned sources.
"""

from decimal import Decimal, InvalidOperation


GEM5_PIN = "b9da2bfe1e21f6efa2730edd4e80e58c5d965458"
MCPAT_PIN = "74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c"
CPU_PATH = "board.processor.switch.core"
MCPAT_BASE = "https://github.com/HewlettPackard/mcpat/blob/" + MCPAT_PIN + "/"
GEM5_BASE = "https://github.com/gem5/gem5/blob/" + GEM5_PIN + "/"

_CONSUMED_SELF_PREREQUISITES = {
    "idleCycles": "src/cpu/o3/cpu.cc:355-356; prereq(self)",
    "quiesceCycles": "src/cpu/o3/cpu.cc:358-359; prereq(self)",
    "decode.decodedInsts": "src/cpu/o3/decode.cc:154; prereq(self)",
    "instsIssued": "src/cpu/o3/inst_queue.cc:228-229; prereq(self)",
    "rename.intLookups": "src/cpu/o3/rename.cc:168; prereq(self)",
    "rename.fpLookups": "src/cpu/o3/rename.cc:169; prereq(self)",
    "executeStats0.numCCRegReads": "src/cpu/base.cc:980-982; prereq(self), nozero",
    "executeStats0.numCCRegWrites": "src/cpu/base.cc:983-985; prereq(self), nozero",
    "executeStats0.numFpRegReads": "src/cpu/base.cc:988-989; prereq(self)",
    "executeStats0.numIntRegReads": "src/cpu/base.cc:992-993; prereq(self)",
    "executeStats0.numIntRegWrites": "src/cpu/base.cc:994-995; prereq(self)",
    "executeStats0.numMiscRegReads": "src/cpu/base.cc:996-997; prereq(self)",
    "executeStats0.numMiscRegWrites": "src/cpu/base.cc:998-999; prereq(self)",
    "commitStats0.numInsts": "src/cpu/base.cc:1044-1045; prereq(self)",
}

_SCALAR_FP = (
    "FloatAdd", "FloatCmp", "FloatCvt", "FloatMult", "FloatMultAcc",
    "FloatDiv", "FloatMisc", "FloatSqrt",
)
_SHARED_SIMD = (
    "SimdAdd", "SimdAddAcc", "SimdAlu", "SimdCmp", "SimdCvt", "SimdMisc",
    "SimdMult", "SimdMultAcc", "SimdMatMultAcc", "SimdShift", "SimdShiftAcc",
    "SimdDiv", "SimdSqrt", "SimdFloatAdd", "SimdFloatAlu", "SimdFloatCmp",
    "SimdFloatCvt", "SimdFloatDiv", "SimdFloatMisc", "SimdFloatMult",
    "SimdFloatMultAcc", "SimdFloatMatMultAcc", "SimdFloatSqrt",
    "SimdReduceAdd", "SimdReduceAlu", "SimdReduceCmp", "SimdFloatReduceAdd",
    "SimdFloatReduceCmp", "SimdExt", "SimdFloatExt", "SimdConfig", "SimdAes",
    "SimdAesMix", "SimdSha1Hash", "SimdSha1Hash2", "SimdSha256Hash",
    "SimdSha256Hash2", "SimdShaSigma2", "SimdShaSigma3",
)
_VECTOR_LOAD = (
    "SimdUnitStrideLoad", "SimdUnitStrideMaskLoad", "SimdStridedLoad",
    "SimdIndexedLoad", "SimdUnitStrideFaultOnlyFirstLoad",
    "SimdWholeRegisterLoad",
)
_VECTOR_STORE = (
    "SimdUnitStrideStore", "SimdUnitStrideMaskStore", "SimdStridedStore",
    "SimdIndexedStore", "SimdWholeRegisterStore",
)
_ZERO_ONLY = (
    "SimdPredAlu", "Matrix", "MatrixMov", "MatrixOP", "IprAccess",
    "InstPrefetch", *_VECTOR_LOAD, *_VECTOR_STORE,
    "SimdUnitStrideSegmentedLoad", "SimdUnitStrideSegmentedStore",
)
_DUTIES = (
    "pipeline_duty_cycle", "IFU_duty_cycle", "LSU_duty_cycle",
    "MemManU_I_duty_cycle", "MemManU_D_duty_cycle", "ALU_duty_cycle",
    "MUL_duty_cycle", "FPU_duty_cycle", "ALU_cdb_duty_cycle",
    "MUL_cdb_duty_cycle", "FPU_cdb_duty_cycle", "BR_duty_cycle",
)


def default_policy():
    """Return a fresh, explicit CPU model contract, not an execution result.

    This first adapter intentionally rejects edits to the policy: changing a
    physical representation requires a new, reviewed mapping implementation.
    Global node/device/temperature/wire controls belong to the caller; the
    expected common values are recorded here to prevent conflicting claims.
    """
    return {
        "schema_version": 1,
        "model_id": "mcpat-x86-out-of-order-core-v1",
        "scope": "audited_single_core_x86_c1_w4_pilot_only",
        "model_kind": "declared_comparative_analytical_model",
        "source_pins": {"gem5": GEM5_PIN, "mcpat": MCPAT_PIN},
        "source_references": {
            "xml_parser": MCPAT_BASE + "XML_Parse.cc",
            "native_template": MCPAT_BASE + "ProcessorDescriptionFiles/Xeon.xml",
            "cpu_consumers": MCPAT_BASE + "core.cc",
            "pipeline_and_fu": MCPAT_BASE + "logic.cc",
            "cacti_minimum_array_rows": MCPAT_BASE + "cacti/const.h#L135-L138",
            "cacti_array_row_constraint": MCPAT_BASE + "cacti/parameter.cc#L269-L275",
            "cacti_full_row_output_nspd": MCPAT_BASE + "cacti/Ucache.cc#L811-L818",
            "gem5_iq": GEM5_BASE + "src/cpu/o3/inst_queue.cc",
            "gem5_rename": GEM5_BASE + "src/cpu/o3/rename.cc",
            "gem5_branch": GEM5_BASE + "src/cpu/pred/bpred_unit.cc",
            "gem5_x86_int_regs": GEM5_BASE + "src/arch/x86/regs/int.hh",
            "gem5_x86_float_regs": GEM5_BASE + "src/arch/x86/regs/float.hh",
            "gem5_x86_traits": GEM5_BASE + "src/arch/x86/x86_traits.hh",
            "gem5_x86_cpuid_parameters": GEM5_BASE + "src/arch/x86/X86ISA.py",
            "gem5_zero_suppressed_register_counters": GEM5_BASE + "src/cpu/base.cc#L1000-L1007",
        },
        "expected_global_model": {
            "core_tech_node_nm": 45, "device_type": 0, "vdd_v": 1.0,
            "temperature_k": 350, "interconnect_projection_type": 1,
            "longer_channel_device": 0, "power_gating": 0, "embedded": 0,
            "opt_local": 0, "machine_bits": 64,
            "virtual_address_width": 48, "physical_address_width": 48,
            "virtual_memory_page_size": 4096,
        },
        "native_params": {
            "vdd": 1.0, "power_gating_vcc": -1, "opt_local": 0,
            "instruction_length": 32, "opcode_width": 16, "x86": 1,
            "micro_opcode_width": 8, "machine_type": 0,
            "number_instruction_fetch_ports": 1, "prediction_width": 1,
            "pipelines_per_core": "1,1", "pipeline_depth": "12,12",
            "instruction_window_scheme": 0,
            "instruction_window_size": 32, "fp_instruction_window_size": 32,
            "archi_Regs_IRF_size": 38, "archi_Regs_FRF_size": 48,
            "rename_scheme": 0, "checkpoint_depth": 0,
            "register_windows_size": 0,
        },
        "expected_core_config": {
            "type": "BaseO3CPU", "path": CPU_PATH, "cpu_id": 0,
            "numThreads": 1, "fetchWidth": 4, "decodeWidth": 8,
            "issueWidth": 4, "commitWidth": 4, "dispatchWidth": 8,
            "renameWidth": 8, "wbWidth": 8, "fetchQueueSize": 32,
            "fetchBufferSize": 64, "numIQEntries": 64, "numROBEntries": 192,
            "numPhysIntRegs": 256, "numPhysFloatRegs": 256,
            "numPhysCCRegs": 1280, "numPhysVecRegs": 256,
            "numPhysVecPredRegs": 32, "numPhysMatRegs": 2,
            "LQEntries": 32, "SQEntries": 32, "numRobs": 1,
            "clk_domain": "board.clk_domain", "power_gating_on_idle": False,
        },
        "expected_predictor": {
            "type": "TournamentBP", "numThreads": 1,
            "localHistoryTableSize": 2048, "localPredictorSize": 2048,
            "localCtrBits": 2, "globalPredictorSize": 8192,
            "globalCtrBits": 2, "choicePredictorSize": 8192,
            "choiceCtrBits": 2,
        },
        "expected_btb": {
            "type": "SimpleBTB", "numEntries": 4096,
            "associativity": 1, "tagBits": 16, "instShiftAmt": 2,
        },
        "btb_representation": {
            "target_payload_bytes_per_entry": 8, "banks": 1,
            "throughput_cycles": 1, "latency_cycles": 1,
            "tag_policy": "native_address_geometry_not_gem5_tagBits_16",
        },
        "instruction_buffer_representation": {
            "minimum_physical_bundles": 16,
            "reason": "CACTI requires at least 16 SRAM subarray rows; native IB outputs the entire bundle, making Nspd_min=1. Eight logical packed bundles have no valid organization.",
            "event_count_scaling": "none",
        },
        "fu_geometry": [
            {"count": 6, "ops": ["IntAlu"], "bucket": "ALU"},
            {"count": 2, "ops": ["IntMult", "IntDiv"], "bucket": "MUL"},
            {"count": 4, "ops": list(_SCALAR_FP[:3]), "bucket": "FPU"},
            {"count": 2, "ops": ["FloatMult", "FloatMultAcc", "FloatMisc", "FloatDiv", "FloatSqrt"], "bucket": "FPU"},
            {"count": 0, "ops": ["MemRead", "FloatMemRead", *_VECTOR_LOAD], "bucket": "memory"},
            {"count": 4, "ops": list(_SHARED_SIMD), "bucket": "FPU"},
            {"count": 1, "ops": ["SimdPredAlu"], "bucket": "excluded"},
            {"count": 0, "ops": ["MemWrite", "FloatMemWrite", *_VECTOR_STORE], "bucket": "memory"},
            {"count": 4, "ops": ["MemRead", "MemWrite", "FloatMemRead", "FloatMemWrite", *_VECTOR_LOAD, *_VECTOR_STORE], "bucket": "memory"},
            {"count": 1, "ops": ["IprAccess"], "bucket": "excluded"},
        ],
        "operation_classes": {
            "alu": ["IntAlu"], "mul": ["IntMult", "IntDiv"],
            "fpu": [*_SCALAR_FP, *_SHARED_SIMD],
            "memory_separate_lsq": ["MemRead", "MemWrite", "FloatMemRead", "FloatMemWrite"],
            "no_dedicated_fu": ["No_OpClass"],
            "must_be_observed_zero": list(_ZERO_ONLY),
            "missing_bin_policy": "fail_even_for_expected_zero_bins",
            "unknown_nonzero_policy": "fail",
            "per_operation_equivalent_weight": 1,
        },
        "duty_factors": {key: 1 for key in _DUTIES},
        "source_suppressed_zero_counters": {
            "executeStats0.numVecRegReads": "src/cpu/base.cc:1004-1005; prereq(self)",
            "executeStats0.numVecRegWrites": "src/cpu/base.cc:1006-1007; prereq(self)",
            "executeStats0.numVecPredRegReads": "src/cpu/base.cc:1000-1001; prereq(self)",
            "executeStats0.numVecPredRegWrites": "src/cpu/base.cc:1002-1003; prereq(self)",
        },
        "timebase_policy": "scale_only_cycles_to_integer_mhz_preserving_exact_roi_seconds",
        "proxy_formulas": {
            "total_instructions": "decode.decodedInsts; speculative decoded gem5 uops",
            "rename_writes": "executeStats0.numIntRegWrites",
            "fp_rename_writes": "executeStats0.numFpRegWrites",
            "branch_instructions": "branchPred.condPredicted",
            "branch_mispredictions": "branchPred.corrected_0::DirectCond + corrected_0::IndirectCond",
            "function_calls": "(branchPred.ras.pushes + branchPred.ras.pops) / 2",
            "load_instructions": "executeStats0.numLoadInsts",
            "store_instructions": "executeStats0.numStoreInsts",
            "ialu_accesses": "sum(issued ALU operation classes)",
            "mul_accesses": "sum(issued MUL operation classes)",
            "fpu_accesses": "sum(issued scalar FP and shared SIMD operation classes)",
            "cdb_mul_accesses": "mul_accesses",
            "cdb_alu_accesses": "int_regfile_writes - mul_accesses; require nonnegative",
            "cdb_fpu_accesses": "float_regfile_writes",
            "instruction_buffer_size": "max(ceil(fetchQueueSize / peak_issue_width), minimum_physical_bundles=16)",
            "memory_ports": "count of shared MemRead+MemWrite FU slots; not cache request cap",
        },
        "assumptions": [
            "The global 45 nm HP, 1.0 V, 350 K reference is fixed and analytical; it is not the host CPU or HotSpot ambient. Caller must enforce these global values.",
            "The common 48-bit physical and 48-bit virtual address widths use the guest CPUID LongModeAddressSize EAX=0x3030. This represents advertised guest address widths, not the host or the simulated RAM capacity.",
            "The native 12,12 pipeline represents McPAT's generic OoO pipeline, not a measured or exact gem5 pipeline stage count.",
            "The shared 64-entry gem5 IQ is represented by two native 32-entry class arrays; total entries are conserved but porting and sharing are approximations.",
            "FP issue width equals issueWidth=4; native McPAT also uses it for FP decode ports. FP and integer class ports do not prove independent 4+4 issue capacity.",
            "ALU=6, MUL=2, FPU-equivalent=10: four scalar simple, two scalar complex, and four shared SIMD units. Shared SIMD hardware is assigned exactly once. Physical FU equivalence has high uncertainty.",
            "Each issued operation has equivalent weight 1. Do not multiply operation latency or SIMD lane count; native energy per operation is already a model.",
            "The 32-bit native microinstruction, opcode widths 16/8, one fetch port, and one prediction port are fixed physical-representation assumptions.",
            "CACTI's 16-row SRAM minimum pads the instruction buffer from 8 logical bundles (32 uops, 128 B) to 16 physical bundles (64 slots, 256 B). The simulated fetchQueueSize remains 32, no activity count is scaled, and the extra native storage is an explicit power-model approximation, not a change to gem5 or a calibrated error bound.",
            "RAM renaming with zero checkpoints invokes native RRAT heuristics. One executed RF write is the named proxy for one RAT destination update; speculative cancellation and rollback are not separately measured.",
            "The 38 integer names include 16 architectural GPRs, 16 micro names, and 6 special names. The 48 FP names include 8 MMX/x87 aliases, 32 XMM halves, and 8 micro FP names.",
            "Native RAS uses function_calls for both reads and writes. Their arithmetic mean conserves total push+pop activity, not separate read/write energy.",
            "The CDB proxy subtracts issued MUL/DIV from integer RF writes; remaining integer results include loads. FP CDB uses FP writes. Neither is a measured producer-class broadcast count.",
            "All duty factors are fixed at 1; no guessed utilization discount is applied. Runtime pipeline and FU base-energy modeling therefore remains a documented source of uncertainty.",
            "BTB payload is 8 bytes per target, one bank, one-cycle timing; native inferred tags differ from gem5's tagBits=16. Predictor storage uses native byte granularity.",
            "TLB accesses/misses are rd+wr sums, including the gem5 instruction-fetch classification in wr counters. Base page geometry is 4 KiB; variable page-size circuitry is not represented.",
            "Elapsed native cycles are scaled by the supplied exact timebase; activity event counts are never scaled. The measured gem5 cycle counters are retained in notes.",
        ],
        "coverage_exclusions": [
            "Separate condition-code RF and rename circuitry: configured numPhysCCRegs=1280, nonzero measured CC accesses, no native class component.",
            "Miscellaneous/control register circuitry and accesses are not separately modeled.",
            "Separate SimpleIndirectPredictor storage, history, and nonzero accesses are omitted; tournament/BTB/RAS are modeled.",
            "One configured SimdPredAlu FU and one IprAccess FU are not separate native hardware components. Require their issued activity to be observed zero for this bounded pilot; zero activity does not imply zero area/leakage.",
            "Dedicated vector/predicate/matrix register structures are not instantiated; require their observed access counters (where exported) and vector IQ activity to be zero.",
            "The 64-byte gem5 fetch buffer is not a second separate native structure; native instruction buffer models fetchQueueSize as packed 32-bit uops.",
            "gem5 sharing, bypass routing, register rollback, variable x86 decoding, and precise physical stage timing are not fully represented.",
            "Template-only context_switches, TLB conflicts, decoded_stream_buffer_size, number_of_BPT, number_of_BTB and LSU_order are omitted: no active consumer in the selected native path, no invented measurements.",
        ],
    }


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _decimal(value, name, *, positive=False, integer=False):
    _require(not isinstance(value, bool), "Boolean is not a numeric value: " + name)
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise ValueError("Invalid number: " + name) from error
    _require(result.is_finite() and result >= 0 and (not positive or result > 0), "Invalid nonnegative number: " + name)
    _require(not integer or result == result.to_integral_value(), "Nonintegral count: " + name)
    return result


def _text(value):
    return format(value, "f") if isinstance(value, Decimal) else value


def _match_fields(actual, expected, label):
    _require(isinstance(actual, dict), "Expected configuration object: " + label)
    for key, value in expected.items():
        _require(key in actual and actual[key] == value, "Unsupported " + label + "." + key + ": expected " + repr(value) + ", got " + repr(actual.get(key)))


def _component(name, params=None, stats=None, *, core_index=0):
    return {"id": f"system.core{core_index}." + name, "name": name,
            "params": params or {}, "stats": stats or {}, "children": []}


def build_cpu(config, stats, policy, timebase, *, core_index=0, width=4):
    """Build the bounded CPU component and an auditable mapping/proxy ledger.

    Required counters must be finite nonnegative integers.  All provided policy
    values are checked against this implementation's supported contract.  The
    caller supplies an already audited selected ROI; CPU switch/ROI correctness
    cannot be established by a static config or isolated counter dictionary.
    """
    _require(isinstance(config, dict) and isinstance(stats, dict), "config and stats must be dictionaries")
    _require(policy == default_policy(), "Unsupported CPU policy; a changed model requires a versioned mapping review")
    _require(isinstance(timebase, dict), "timebase must be a dictionary")
    try:
        board = config["board"]
        switched = board["processor"]["switch"]
        _require(isinstance(switched, list) and len(switched) in (1, 4, 8),
                 "Expected 1, 4 or 8 switched OoO cores")
        cpu = switched[core_index]["core"]
        bp = cpu["branchPred"]
        mmu = cpu["mmu"]
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError("Missing switched processor configuration") from error
    cpu_path = CPU_PATH if len(switched) == 1 else f"board.processor.switch{core_index}.core"
    _require(width in (2, 4, 8), "Unsupported fetch/issue/commit width")
    expected = dict(policy["expected_core_config"], path=cpu_path, cpu_id=core_index,
                    fetchWidth=width, issueWidth=width, commitWidth=width)
    _match_fields(cpu, expected, cpu_path)
    _require(isinstance(cpu.get("isa"), list) and len(cpu["isa"]) == 1, "Exactly one ISA is required")
    _match_fields(cpu["isa"][0], {"type": "X86ISA", "LongModeAddressSize": [12336, 0, 0, 0]}, "core.isa")
    _match_fields(bp, policy["expected_predictor"], "core.branchPred")
    _match_fields(bp.get("btb"), policy["expected_btb"], "core.branchPred.btb")
    _match_fields(bp.get("ras"), {"type": "ReturnAddrStack", "numEntries": 16, "numThreads": 1}, "core.branchPred.ras")
    _match_fields(bp.get("indirectBranchPred"), {"type": "SimpleIndirectPredictor", "indirectSets": 256, "indirectWays": 2, "indirectTagSize": 16}, "core.branchPred.indirectBranchPred")
    _match_fields(mmu.get("itb"), {"type": "X86TLB", "size": 64, "next_level": None}, "core.mmu.itb")
    _match_fields(mmu.get("dtb"), {"type": "X86TLB", "size": 64, "next_level": None}, "core.mmu.dtb")
    _match_fields(board.get("clk_domain"), {"type": "SrcClockDomain", "clock": [333]}, "board.clk_domain")

    expected_fu = policy["fu_geometry"]
    try:
        actual_fu = cpu["fuPool"]["FUList"]
        _require(len(actual_fu) == len(expected_fu), "Unsupported FU pool size")
        for index, (actual, expected) in enumerate(zip(actual_fu, expected_fu)):
            _require(actual["count"] == expected["count"] and
                     set(op["opClass"] for op in actual["opList"]) == set(expected["ops"]),
                     "Unsupported FU descriptor " + str(index))
    except (KeyError, TypeError) as error:
        raise ValueError("Incomplete FU pool configuration") from error

    notes = []

    def note(field, value, classification, sources, reason, consumer="core.cc"):
        notes.append({"field": field, "value": _text(value),
                      "classification": classification, "sources": sources,
                      "reason": reason, "native_source": MCPAT_BASE + consumer})

    suppressed_consumed = {}

    def counter(suffix, *, full=False):
        key = suffix if full else cpu_path + "." + suffix
        if not full and key not in stats and suffix in _CONSUMED_SELF_PREREQUISITES:
            suppressed_consumed[key] = _CONSUMED_SELF_PREREQUISITES[suffix]
            return 0
        _require(key in stats, "Missing required CPU statistic: " + key)
        return int(_decimal(stats[key], key, integer=True))

    def mapped_counter(field, suffix, classification="direct_counter", reason="Exported gem5 event count; physical access equivalence remains a model assumption."):
        value = counter(suffix)
        note(field, value, classification, {cpu_path + "." + suffix: value}, reason)
        return value

    params = dict(policy["native_params"])
    for field, value in params.items():
        note(field, value, "declared_representation", {"policy.native_params." + field: value}, "Fixed supported CPU representation; see policy assumptions.")

    direct_params = {
        "number_hardware_threads": "numThreads", "fetch_width": "fetchWidth",
        "decode_width": "decodeWidth", "issue_width": "issueWidth",
        "peak_issue_width": "issueWidth", "commit_width": "commitWidth",
        "ROB_size": "numROBEntries", "phy_Regs_IRF_size": "numPhysIntRegs",
        "phy_Regs_FRF_size": "numPhysFloatRegs", "load_buffer_size": "LQEntries",
        "store_buffer_size": "SQEntries",
    }
    for target, source in direct_params.items():
        params[target] = cpu[source]
        note(target, params[target], "config_mapping", {cpu_path + "." + source: cpu[source]}, "Native structural count/width from generated configuration.")
    params["fp_issue_width"] = cpu["issueWidth"]
    logical_ib_bundles = (cpu["fetchQueueSize"] + cpu["issueWidth"] - 1) // cpu["issueWidth"]
    physical_ib_bundles = max(logical_ib_bundles, policy["instruction_buffer_representation"]["minimum_physical_bundles"])
    params["instruction_buffer_size"] = physical_ib_bundles
    params["RAS_size"] = bp["ras"]["numEntries"]
    params["ALU_per_core"] = sum(f["count"] for f in expected_fu if f["bucket"] == "ALU")
    params["MUL_per_core"] = sum(f["count"] for f in expected_fu if f["bucket"] == "MUL")
    params["FPU_per_core"] = sum(f["count"] for f in expected_fu if f["bucket"] == "FPU")
    params["memory_ports"] = sum(f["count"] for f in expected_fu if f["bucket"] == "memory")
    _require(params["instruction_window_size"] + params["fp_instruction_window_size"] == cpu["numIQEntries"], "IQ entry conservation failed")
    note("fp_issue_width", params["fp_issue_width"], "declared_proxy", {cpu_path + ".issueWidth": cpu["issueWidth"]}, "Native FP class width also sizes FP decode/ports; does not establish independent integer+FP total issue bandwidth.")
    ib_row_bytes = (params["instruction_length"] * params["peak_issue_width"] + 7) // 8
    note("instruction_buffer_size", params["instruction_buffer_size"], "declared_cacti_minimum_array_padding", {cpu_path + ".fetchQueueSize": cpu["fetchQueueSize"], "native_bundle_width": params["peak_issue_width"], "logical_bundles": logical_ib_bundles, "logical_uops": cpu["fetchQueueSize"], "logical_bytes": cpu["fetchQueueSize"] * params["instruction_length"] // 8, "physical_bundles": physical_ib_bundles, "physical_slots": physical_ib_bundles * params["peak_issue_width"], "physical_bytes": physical_ib_bundles * ib_row_bytes, "minimum_physical_bundles": policy["instruction_buffer_representation"]["minimum_physical_bundles"], "event_count_scaling": "none"}, "max(ceil(fetchQueueSize/peak_issue_width),16) bundles. Native full-row output implies Nspd_min=1; CACTI rejects fewer than 16 SRAM rows. Explicit extra modeled storage; actual gem5 queue stays 32 and event counts are unchanged. Not a calibrated or conservative error bound.")
    note("functional_unit_counts", {k: params[k] for k in ("ALU_per_core", "MUL_per_core", "FPU_per_core", "memory_ports")}, "declared_proxy_high_uncertainty", {"configured_fu_pool": expected_fu}, "Shared SIMD assigned once to FPU-equivalent bucket; generic native circuits are not calibrated to gem5 functional units.")

    required_time = ("xml_clock_mhz", "total_cycles", "roi_seconds", "cycle_scale", "actual_elapsed_cycles")
    _require(all(key in timebase for key in required_time), "Incomplete common timebase")
    mhz = _decimal(timebase["xml_clock_mhz"], "xml_clock_mhz", positive=True, integer=True)
    elapsed = _decimal(timebase["actual_elapsed_cycles"], "actual_elapsed_cycles", positive=True,
                       integer=len(switched) == 1)
    native_cycles = _decimal(timebase["total_cycles"], "total_cycles", positive=True)
    roi_seconds = _decimal(timebase["roi_seconds"], "roi_seconds", positive=True)
    scale = _decimal(timebase["cycle_scale"], "cycle_scale", positive=True)
    sim_ticks = counter("simTicks", full=True)
    sim_freq = counter("simFreq", full=True)
    _require(mhz == 3003 and sim_freq > 0, "Unsupported CPU clock or simulation frequency")
    period = board["clk_domain"]["clock"][0]
    num_cycles = counter("numCycles")
    idle = counter("idleCycles")
    quiesce = counter("quiesceCycles")
    _require(idle <= num_cycles, "Idle cycles exceed clocked CPU cycles")
    if len(switched) == 1:
        _require(elapsed == num_cycles + quiesce, "Elapsed cycles must equal numCycles + quiesceCycles")
    _require(elapsed == Decimal(sim_ticks) / period, "ROI ticks do not match elapsed CPU cycles")
    _require(roi_seconds * sim_freq == sim_ticks, "ROI seconds do not match exact simTicks/simFreq")
    _require(scale * sim_freq == mhz * 1000000 * period, "Inconsistent analytical cycle scale")
    _require(native_cycles == roi_seconds * mhz * 1000000, "Native cycles fail exact-time identity")
    if len(switched) == 1:
        _require(native_cycles == elapsed * scale, "Native cycles fail exact single-core identity")
    params["clock_rate"] = int(mhz)
    reported_busy = Decimal(num_cycles - idle)
    _require(reported_busy <= elapsed + 1, "Busy cycles exceed wall-clock ROI cycles")
    native_busy = min(reported_busy * scale, native_cycles)
    native_idle = native_cycles - native_busy
    _require(native_busy + native_idle == native_cycles, "Native busy/idle cycle partition mismatch")
    core_stats = {"total_cycles": _text(native_cycles), "busy_cycles": _text(native_busy), "idle_cycles": _text(native_idle)}
    note("timebase", dict(core_stats, clock_rate=int(mhz), roi_seconds=_text(roi_seconds)), "derived_exact_time", {"simTicks": sim_ticks, "simFreq": sim_freq, "clock_period_ticks": period, "numCycles": num_cycles, "idleCycles": idle, "quiesceCycles": quiesce, "actual_elapsed_cycles": _text(elapsed), "cycle_scale": _text(scale)}, "Common wall-clock time; busy cycles are clocked minus idle, capped at one boundary cycle. Remaining time is modeled idle. Event counts are unchanged.")

    direct_stats = {
        "ROB_reads": "rob.reads", "ROB_writes": "rob.writes",
        "inst_window_reads": "intInstQueueReads",
        "inst_window_writes": "intInstQueueWrites",
        "inst_window_wakeup_accesses": "intInstQueueWakeupAccesses",
        "fp_inst_window_reads": "fpInstQueueReads",
        "fp_inst_window_writes": "fpInstQueueWrites",
        "fp_inst_window_wakeup_accesses": "fpInstQueueWakeupAccesses",
        "rename_reads": "rename.intLookups", "fp_rename_reads": "rename.fpLookups",
        "int_regfile_reads": "executeStats0.numIntRegReads",
        "int_regfile_writes": "executeStats0.numIntRegWrites",
        "float_regfile_reads": "executeStats0.numFpRegReads",
        "float_regfile_writes": "executeStats0.numFpRegWrites",
        "committed_instructions": "commitStats0.numOps",
        "committed_int_instructions": "commitStats0.numIntInsts",
        "committed_fp_instructions": "commitStats0.numFpInsts",
    }
    for target, source in direct_stats.items():
        core_stats[target] = mapped_counter(target, source)
    note("committed_classification", {k: core_stats[k] for k in ("committed_instructions", "committed_int_instructions", "committed_fp_instructions")}, "nonexclusive_diagnostic_counts", {"architectural_committed_instructions": counter("commitStats0.numInsts")}, "gem5 integer/FP flags overlap. Do not sum these into committed uops. These compatibility fields are not active energy inputs in the selected OoO physical-register path.")

    proxies = {
        "total_instructions": ("decode.decodedInsts", "Speculative decoded gem5 uops drive native instruction buffer and all decoder accesses; not proven equivalent to fused x86 uops."),
        "rename_writes": ("executeStats0.numIntRegWrites", "One integer RF write proxies one RAT update; misses rename-only/rollback/boundary differences."),
        "fp_rename_writes": ("executeStats0.numFpRegWrites", "One FP RF write proxies one RAT update; misses rename-only/rollback/boundary differences."),
        "load_instructions": ("executeStats0.numLoadInsts", "Executed speculative load count drives native LSQ heuristic, not cache accesses."),
        "store_instructions": ("executeStats0.numStoreInsts", "Executed speculative store count drives native LSQ heuristic, not cache accesses."),
        "branch_instructions": ("branchPred.condPredicted", "Conditional predictor lookup proxy; native table update heuristic adds 10% of these lookups."),
    }
    for target, (source, reason) in proxies.items():
        core_stats[target] = mapped_counter(target, source, "declared_proxy", reason)
    conditional_corrections = {kind: counter("branchPred.corrected_0::" + kind) for kind in ("DirectCond", "IndirectCond")}
    core_stats["branch_mispredictions"] = sum(conditional_corrections.values())
    note("branch_mispredictions", core_stats["branch_mispredictions"], "declared_proxy", conditional_corrections, "Speculative conditional corrections, not all branch-target misses; conditional table write heuristic input.")
    ras_pushes, ras_pops = counter("branchPred.ras.pushes"), counter("branchPred.ras.pops")
    core_stats["function_calls"] = _text(Decimal(ras_pushes + ras_pops) / 2)
    note("function_calls", core_stats["function_calls"], "declared_proxy", {"branchPred.ras.pushes": ras_pushes, "branchPred.ras.pops": ras_pops}, "Half of total RAS pushes+pops; native uses this for both read and write counts. Symmetric mean does not preserve separate per-access energies.")

    op_prefix = cpu_path + ".statIssuedInstType_0::"
    issued = {key[len(op_prefix):]: counter(key, full=True) for key in stats if key.startswith(op_prefix) and key != op_prefix + "total"}
    groups = policy["operation_classes"]
    class_groups = ("alu", "mul", "fpu", "memory_separate_lsq", "no_dedicated_fu", "must_be_observed_zero")
    expected_classes = {op for group in class_groups for op in groups[group]}
    _require(expected_classes <= set(issued), "Missing issued operation bins: " + ", ".join(sorted(expected_classes - set(issued))))
    unexpected_nonzero = {op: count for op, count in issued.items() if op not in expected_classes and count}
    _require(not unexpected_nonzero, "Unsupported nonzero operation classes: " + repr(unexpected_nonzero))
    forbidden = {op: issued[op] for op in groups["must_be_observed_zero"] if issued[op]}
    _require(not forbidden, "Out-of-scope operation activity: " + repr(forbidden))
    issued_total = counter(op_prefix + "total", full=True)
    _require(sum(issued.values()) == issued_total == counter("instsIssued"), "Issued operation histogram does not conserve total issue count")
    for group, target in (("alu", "ialu_accesses"), ("mul", "mul_accesses"), ("fpu", "fpu_accesses")):
        source_values = {op: issued[op] for op in groups[group]}
        core_stats[target] = sum(source_values.values())
        note(target, core_stats[target], "declared_proxy_high_uncertainty", {"counter_prefix": op_prefix, "operation_counts": source_values}, "One native equivalent access per issued operation. Shared SIMD goes only into FPU bucket; no opLat or lane multiplier.", "logic.cc")
    note("issued_operation_coverage", issued_total, "audited_class_partition", {"must_be_observed_zero": {op: issued[op] for op in groups["must_be_observed_zero"]}, "no_dedicated_fu": {op: issued[op] for op in groups["no_dedicated_fu"]}, "memory_separate_lsq": {op: issued[op] for op in groups["memory_separate_lsq"]}, "unknown_zero_bins": sorted(set(issued) - expected_classes)}, "Histogram sums to instsIssued; memory uses separate LSQ counters. No_OpClass has no dedicated arithmetic FU; decoder/pipeline costs remain.")
    core_stats["cdb_mul_accesses"] = core_stats["mul_accesses"]
    core_stats["cdb_alu_accesses"] = core_stats["int_regfile_writes"] - core_stats["cdb_mul_accesses"]
    _require(core_stats["cdb_alu_accesses"] >= 0, "CDB integer-remainder proxy is negative")
    core_stats["cdb_fpu_accesses"] = core_stats["float_regfile_writes"]
    note("cdb_accesses", {k: core_stats[k] for k in ("cdb_alu_accesses", "cdb_mul_accesses", "cdb_fpu_accesses")}, "declared_proxy", {"integer_rf_writes": core_stats["int_regfile_writes"], "fp_rf_writes": core_stats["float_regfile_writes"], "issued_mul_div": core_stats["mul_accesses"]}, "Integer remainder includes load results; FP includes scalar/SIMD/load results. These are not measured class-specific broadcasts.")
    core_stats.update(policy["duty_factors"])
    note("duty_factors", dict(policy["duty_factors"]), "declared_assumption", {}, "Fixed at 1 across this model. Native pipeline runtime terms also use some of these duties; not measured activity fractions.")

    predictor_params = {
        "local_predictor_size": str(bp["localPredictorSize"].bit_length() - 1) + "," + str(bp["localCtrBits"]),
        "local_predictor_entries": bp["localHistoryTableSize"],
        "global_predictor_entries": bp["globalPredictorSize"],
        "global_predictor_bits": bp["globalCtrBits"],
        "chooser_predictor_entries": bp["choicePredictorSize"],
        "chooser_predictor_bits": bp["choiceCtrBits"],
    }
    predictor = _component("predictor", predictor_params, {"predictor_accesses": core_stats["branch_instructions"]}, core_index=core_index)
    note("predictor", predictor_params, "config_representation", {"localHistoryTableSize": bp["localHistoryTableSize"], "localPredictorSize": bp["localPredictorSize"], "localCtrBits": bp["localCtrBits"], "globalPredictorSize": bp["globalPredictorSize"], "choicePredictorSize": bp["choicePredictorSize"]}, "11-bit history and 2-bit counters; native rounds table entries to bytes. Runtime core branch fields, not predictor_accesses, drive the native predictor.")
    btb_policy = policy["btb_representation"]
    payload = btb_policy["target_payload_bytes_per_entry"]
    btb_config = [bp["btb"]["numEntries"] * payload, payload, bp["btb"]["associativity"], btb_policy["banks"], btb_policy["throughput_cycles"], btb_policy["latency_cycles"]]
    btb = _component("BTB", {"BTB_config": ",".join(str(v) for v in btb_config)}, {
        "read_accesses": mapped_counter("BTB.read_accesses", "branchPred.BTBLookups"),
        "write_accesses": mapped_counter("BTB.write_accesses", "branchPred.BTBUpdates"),
    }, core_index=core_index)
    note("BTB.BTB_config", btb["params"]["BTB_config"], "declared_representation", {"numEntries": bp["btb"]["numEntries"], "gem5_tagBits": bp["btb"]["tagBits"], "payload_bytes": payload}, "Capacity, line bytes, associativity, banks, throughput cycles, latency cycles. Native tags differ from gem5's 16-bit tag assumption.")
    children = [predictor, btb]
    for native_name, gem5_name in (("itlb", "itb"), ("dtlb", "dtb")):
        source = {key: counter("mmu." + gem5_name + "." + key) for key in ("rdAccesses", "wrAccesses", "rdMisses", "wrMisses")}
        accesses = source["rdAccesses"] + source["wrAccesses"]
        misses = source["rdMisses"] + source["wrMisses"]
        _require(source["rdMisses"] <= source["rdAccesses"] and source["wrMisses"] <= source["wrAccesses"], "TLB miss count exceeds accesses: " + gem5_name)
        tlb_stats = {"total_accesses": accesses, "total_misses": misses, "total_hits": accesses - misses}
        children.append(_component(native_name, {"number_entries": mmu[gem5_name]["size"]}, tlb_stats, core_index=core_index))
        note(native_name, tlb_stats, "derived_counters", {cpu_path + ".mmu." + gem5_name + "." + k: v for k, v in source.items()}, "Read+write sums preserve instruction-fetch classifications. Hits derived as accesses-misses; unmeasured unused conflicts omitted.")

    omitted = {key: counter(key) for key in (
        "executeStats0.numCCRegReads", "executeStats0.numCCRegWrites",
        "executeStats0.numMiscRegReads", "executeStats0.numMiscRegWrites",
        "branchPred.indirectLookups", "branchPred.indirectHits",
        "branchPred.indirectMisses",
    )}
    observed_zero = {key: counter(key) for key in (
        "vecInstQueueReads", "vecInstQueueWrites", "vecInstQueueWakeupAccesses",
        "commitStats0.numVecInsts",
    )}
    suppressed = {}
    for suffix, source_proof in policy["source_suppressed_zero_counters"].items():
        if cpu_path + "." + suffix in stats:
            observed_zero[suffix] = counter(suffix)
        else:
            # These vector statistics have source-proven self-prereq
            # suppression.  This exception requires the caller's complete,
            # audited dump and cannot be generalized to a truncated file.
            suppressed[suffix] = {"inferred_value": 0, "source_proof": source_proof}
    # Never substitute zero for other absent register-class counters.  Any
    # additionally exported vector/predicate/matrix access must be zero.
    for key in stats:
        if key.startswith(cpu_path + ".executeStats0.num") and any(name in key for name in ("VecReg", "VecElem", "VecPredReg", "MatReg")):
            observed_zero[key[len(cpu_path) + 1:]] = counter(key, full=True)
    _require(not any(observed_zero.values()), "Unsupported vector/predicate/matrix activity")
    note("coverage_exclusions", list(policy["coverage_exclusions"]), "explicit_omission", {"unmodeled_nonzero_or_zero_event_counts": omitted, "observed_zero_unsupported_class_counts": observed_zero, "source_suppressed_zero_counters": suppressed, "configured_phys_cc_registers": cpu["numPhysCCRegs"]}, "This model does not cover every configured gem5 structure. Preserve these omissions beside any reported core or processor power. The vector counters listed here can be absent at zero in a complete audited dump.")
    if suppressed_consumed:
        note("source_suppressed_zero_counters", 0, "source_proven_zero", suppressed_consumed,
             "The complete audited dump omits these zero-valued scalars registered with self-prerequisites.")
    note("unused_template_fields", ["int_instructions", "fp_instructions", "context_switches", "decoded_stream_buffer_size", "number_of_BPT", "number_of_BTB", "LSU_order", "itlb.conflicts", "dtlb.conflicts"], "unconsumed_fields_omitted", {}, "No active consumer on the chosen OoO physical-register path; absent measurements are not fabricated. Integer/FP committed flag counts are retained separately and are nonexclusive.")
    component = {"id": f"system.core{core_index}", "name": f"core{core_index}", "params": params, "stats": core_stats, "children": children}
    return component, notes
