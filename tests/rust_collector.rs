use durante::collect::{
    collect, ACTIVITY_COUNT, MAX_EVENTS, MAX_FILE_BYTES, MAX_LINE_BYTES, MAX_PROCESSES,
};
use serde_json::{json, Value};
use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::symlink;
use std::path::Path;

fn event(pid: u32, image: u64, seq: u64, kind: &str) -> Value {
    json!({"schema":1,"client_version":1,"authority":"diagnostic_only",
           "metric":"bb_entry_app_instructions","pid":pid,
           "segment":format!("{pid}-{image}"),"seq":seq,"event":kind})
}
fn start(pid: u32, image: u64) -> Value {
    let mut row = event(pid, image, 1, "start");
    for (key, value) in json!({"origin":"initial","parent_pid":0,"parent_segment":"",
                              "rep_bytes_enabled":false,"sdk_version":"11.3.0"})
    .as_object()
    .unwrap()
    {
        row[key] = value.clone();
    }
    row
}
fn end(pid: u32, image: u64, seq: u64, count: u64) -> Value {
    let mut row = event(pid, image, seq, "end");
    for (key, value) in json!({"instructions":count,"rep_bytes":0,"rep_entries":0,
      "unsupported_rep_entries":0,"signals_observed":0,"threads_started":1,
      "threads_finished":1,"threads_complete":true,"accounting_error":false,
      "app_exit_seen":true,"app_exit_code":0,"valid":true,"quality":"uninterrupted"})
    .as_object()
    .unwrap()
    {
        row[key] = value.clone();
    }
    row
}
fn write_rows(directory: &Path, pid: u32, rows: &[Value]) {
    let mut bytes = Vec::new();
    for row in rows {
        serde_json::to_writer(&mut bytes, row).unwrap();
        bytes.push(b'\n');
    }
    fs::write(directory.join(format!("process-{pid}.jsonl")), bytes).unwrap();
}
fn assert_invalid(result: &Value) {
    assert_eq!(result["valid"], false, "{result}");
    assert_eq!(result["complete"], false, "{result}");
    assert_eq!(result["authority"], "diagnostic_only");
    assert_eq!(result["integrity_verified"], false);
    assert_eq!(
        result["measurement_contract"]["trusted_verdict_eligible"],
        false
    );
    assert_eq!(result["rep_telemetry_status"], "unavailable");
    assert!(result["reason"]
        .as_str()
        .is_some_and(|s| !s.is_empty() && s.len() <= 300));
    for field in [
        "instructions",
        "rep_bytes",
        "rep_entries",
        "unsupported_rep_entries",
        "signals_observed",
        "rep_breakdown",
        "latency_bound",
        "memory_operand_bytes",
        "locality",
        "activity",
        "rep_locality",
        "processes",
        "segments",
    ] {
        assert!(
            result.get(field).is_none(),
            "invalid aggregate exposed partial {field}: {result}"
        );
    }
}

#[test]
fn forged_trust_claims_cannot_promote_diagnostic_counts_or_rep_coverage() {
    let dir = tempfile::tempdir().unwrap();
    for (enabled, unsupported, expected) in [
        (false, 0, "disabled"),
        (true, 0, "movs_stos_only"),
        (true, 3, "partial"),
    ] {
        let mut rows = [start(1, 1), end(1, 1, 2, 100)];
        rows[0]["rep_bytes_enabled"] = json!(enabled);
        rows[1]["unsupported_rep_entries"] = json!(unsupported);
        for row in &mut rows {
            row["integrity_verified"] = json!(true);
            row["trusted_verdict_eligible"] = json!(true);
            row["rep_telemetry_status"] = json!("complete");
        }
        write_rows(dir.path(), 1, &rows);
        let result = collect(dir.path(), 1);
        assert_eq!(result["valid"], true);
        assert_eq!(result["instructions"], 100);
        assert_eq!(result["integrity_verified"], false);
        assert_eq!(result["measurement_contract"]["version"], 1);
        assert_eq!(result["measurement_contract"]["backend"], "dynamorio");
        assert_eq!(
            result["measurement_contract"]["counter_integrity"],
            "application_mutable"
        );
        assert_eq!(
            result["measurement_contract"]["trusted_verdict_eligible"],
            false
        );
        assert_eq!(
            result["measurement_contract"]["instruction_semantics"],
            "basic_block_entry"
        );
        assert_eq!(
            result["measurement_contract"]["simd_weighting"],
            "one_per_instruction"
        );
        assert!(result["measurement_contract"]["cpu_time_conversion"].is_null());
        assert_eq!(result["rep_telemetry_status"], expected);
        fs::write(dir.path().join("process-1.jsonl"), b"{}\n").unwrap();
        assert_invalid(&collect(dir.path(), 1));
    }
}

#[test]
fn shared_protocol_vectors() {
    let vectors: Value = serde_json::from_str(include_str!("protocol_vectors.json")).unwrap();
    for case in vectors["cases"].as_array().unwrap() {
        let directory = tempfile::tempdir().unwrap();
        for (name, rows) in case["files"].as_object().unwrap() {
            let pid = name
                .strip_prefix("process-")
                .unwrap()
                .strip_suffix(".jsonl")
                .unwrap()
                .parse()
                .unwrap();
            write_rows(directory.path(), pid, rows.as_array().unwrap());
        }
        let result = collect(directory.path(), case["root_pid"].as_u64().unwrap() as u32);
        assert_eq!(
            result["valid"], case["valid"],
            "case {}: {result}",
            case["name"]
        );
        if case["valid"] == true {
            for (key, expected) in case["expected"].as_object().unwrap() {
                assert_eq!(&result[key], expected, "case {} field {key}", case["name"]);
            }
        } else {
            assert_invalid(&result);
            if let Some(reason) = case.get("expected_reason") {
                assert_eq!(&result["reason"], reason, "case {}", case["name"]);
            }
        }
    }
}

#[test]
fn locality_rejects_partial_mixed_untyped_or_overflowing_counts() {
    let vectors: Value = serde_json::from_str(include_str!("protocol_vectors.json")).unwrap();
    let files = &vectors["cases"]
        .as_array()
        .unwrap()
        .iter()
        .find(|case| case["name"] == "locality-fork-exec")
        .unwrap()["files"];
    let records = [
        files["process-1.jsonl"].as_array().unwrap(),
        files["process-2.jsonl"].as_array().unwrap(),
    ];
    let dir = tempfile::tempdir().unwrap();
    let reject = |stream: usize, index: usize, key: &str, value: Option<Value>| {
        for (i, rows) in records.into_iter().enumerate() {
            let mut rows = rows.clone();
            if i == stream {
                if let Some(replacement) = &value {
                    rows[index][key] = replacement.clone();
                } else {
                    rows[index].as_object_mut().unwrap().remove(key).unwrap();
                }
            }
            write_rows(dir.path(), i as u32 + 1, &rows);
        }
        assert_invalid(&collect(dir.path(), 1));
    };
    for (stream, index, key, value) in [
        (0, 0, "locality_version", json!(true)),
        (0, 0, "locality_version", json!(2)),
        (0, 0, "locality_serial_pairs", json!(0)),
        (0, 1, "locality_parallel_far", json!(0)),
        (0, 2, "locality_parallel_far", json!(false)), // Discarded checkpoint stays typed.
        (0, 4, "locality_version", json!(1)),
        (0, 4, "locality_serial_pairs", json!(-1)),
        (0, 4, "locality_serial_far", json!(3)),
        (0, 4, "locality_parallel_far", json!(5)),
        (0, 4, "locality_parallel_pairs", json!(1.0)),
        (0, 4, "locality_serial_pairs", json!(u64::MAX)),
        (1, 1, "locality_parallel_pairs", json!(u64::MAX)),
    ] {
        reject(stream, index, key, Some(value));
    }
    for (stream, index) in [(0, 0), (1, 0), (1, 1), (1, 2), (1, 3)] {
        for key in records[stream][index].as_object().unwrap().keys() {
            if key.starts_with("locality_") {
                reject(stream, index, key, None);
            }
        }
    }
}

#[test]
fn locality_requires_advertisement_and_plain_mode() {
    let dir = tempfile::tempdir().unwrap();
    let mut rows = [start(1, 1), end(1, 1, 2, 100)];
    for key in [
        "locality_serial_pairs",
        "locality_serial_far",
        "locality_parallel_pairs",
        "locality_parallel_far",
    ] {
        rows[1][key] = json!(0);
    }
    write_rows(dir.path(), 1, &rows);
    assert_invalid(&collect(dir.path(), 1));
    rows[0]["locality_version"] = json!(1);
    let mut protected = rows.clone();
    protected[0]["meter_protection_version"] = json!(1);
    write_rows(dir.path(), 1, &protected);
    assert_invalid(&collect(dir.path(), 1));
    rows[0]["latency_bound_version"] = json!(1);
    rows[1]["latency_bound_x16"] = json!(400);
    write_rows(dir.path(), 1, &rows);
    assert_invalid(&collect(dir.path(), 1));
}

fn activity_start(pid: u32, image: u64) -> Value {
    let mut row = start(pid, image);
    row["locality_version"] = json!(1);
    row["activity_version"] = json!(1);
    row
}

const ACTIVITY_V2_FIELDS: [&str; 5] = [
    "activity_periodic_changes",
    "activity_write_evictions",
    "activity_load_delay_x4",
    "activity_overlapped_divides",
    "activity_bounded_hops",
];

fn activity(counts: [u64; ACTIVITY_COUNT]) -> Value {
    let [blocks, branch_pairs, changes, divides, indirect, excess_x4, addresses, regions, pressure_x128] =
        counts;
    json!({"version": 1, "blocks": blocks, "branch_pairs": branch_pairs, "changes": changes,
        "divides": divides, "indirect": indirect, "excess_x4": excess_x4,
        "addresses": addresses, "regions": regions, "pressure_x128": pressure_x128})
}

fn activity_end(pid: u32, image: u64, seq: u64, counts: [u64; ACTIVITY_COUNT]) -> Value {
    let mut row = end(pid, image, seq, 100);
    for field in [
        "locality_serial_pairs",
        "locality_serial_far",
        "locality_parallel_pairs",
        "locality_parallel_far",
    ] {
        row[field] = json!(0);
    }
    for (key, count) in activity(counts).as_object().unwrap() {
        if key != "version" {
            row[format!("activity_{key}")] = count.clone();
        }
    }
    row
}

#[test]
fn activity_preserves_legacy_absence_zeroes_and_maximum_unsigned_bounds() {
    let dir = tempfile::tempdir().unwrap();
    let mut legacy = [
        activity_start(1, 1),
        activity_end(1, 1, 2, [0; ACTIVITY_COUNT]),
    ];
    for row in &mut legacy {
        row.as_object_mut()
            .unwrap()
            .retain(|key, _| !key.starts_with("activity_"));
    }
    write_rows(dir.path(), 1, &legacy);
    let result = collect(dir.path(), 1);
    assert_eq!(result["valid"], true);
    for row in [&result, &result["processes"][0], &result["segments"][0]] {
        assert!(row.get("activity").is_none());
        assert_eq!(row["locality"]["version"], 1);
    }
    for key in ACTIVITY_V2_FIELDS {
        let mut extra = legacy.clone();
        extra[1][key] = json!(0);
        write_rows(dir.path(), 1, &extra);
        assert_invalid(&collect(dir.path(), 1));
    }

    let max = u64::MAX;
    for counts in [
        [0; ACTIVITY_COUNT],
        [1, 1, 1, 3, 3, 127, 1, 1, 2048],
        [max; ACTIVITY_COUNT],
        [max / 3 + 1, 0, 0, max, max, max, 0, 0, 0],
        [max / 127 + 1, 0, 0, 0, 0, max, 0, 0, 0],
        [max / 2048 + 1, 0, 0, 0, 0, 0, 0, 0, max],
    ] {
        let mut last = activity_end(1, 1, 2, counts);
        last["signals_observed"] = json!(1);
        last["quality"] = json!("signals_observed");
        write_rows(dir.path(), 1, &[activity_start(1, 1), last]);
        let result = collect(dir.path(), 1);
        assert_eq!(result["valid"], true, "{result}");
        for row in [&result, &result["processes"][0], &result["segments"][0]] {
            assert_eq!(row["activity"], activity(counts));
            assert_eq!(
                durante::collect::activity_from_report(&row["activity"]),
                Some(counts)
            );
        }
    }
}

#[test]
fn activity_v2_requires_all_counters_even_when_zero_and_preserves_rep_locality() {
    let dir = tempfile::tempdir().unwrap();
    let run = |rows: &[Value]| {
        write_rows(dir.path(), 1, rows);
        collect(dir.path(), 1)
    };
    let mut rows = [
        rep_locality_start(1, 1),
        rep_locality_end(1, 1, 2, [7, 1, 5, 4]),
    ];
    rows[0]["activity_version"] = json!(2);
    rows[1]["activity_blocks"] = json!(3);
    rows[1]["activity_branch_pairs"] = json!(2);
    for key in ACTIVITY_V2_FIELDS {
        rows[1][key] = json!(0);
    }
    let result = run(&rows);
    let mut expected = activity([3, 2, 1, 1, 1, 1, 1, 1, 1]);
    expected["version"] = json!(2);
    expected["periodic_changes"] = json!(0);
    expected["write_evictions"] = json!(0);
    expected["load_delay_x4"] = json!(0);
    expected["overlapped_divides"] = json!(0);
    expected["bounded_hops"] = json!(0);
    for row in [&result, &result["processes"][0], &result["segments"][0]] {
        assert_eq!(row["activity"], expected);
        assert!(durante::collect::activity_from_report(&row["activity"]).is_none());
        assert_eq!(row["rep_locality"], rep_locality([7, 1, 5, 4]));
    }
    for key in ACTIVITY_V2_FIELDS
        .into_iter()
        .chain(["activity_pressure_x128"])
    {
        let mut missing = rows.clone();
        missing[1].as_object_mut().unwrap().remove(key);
        assert_invalid(&run(&missing));
    }
    for (index, key, value) in [
        (0, "activity_version", json!(1)),
        (0, "activity_version", json!(3)),
        (1, "activity_periodic_changes", json!(2)),
        (1, "activity_write_evictions", json!(3)),
        (1, "activity_load_delay_x4", json!(6145)),
        (1, "activity_overlapped_divides", json!(2)),
        (1, "activity_bounded_hops", json!(1)),
    ] {
        let mut invalid = rows.clone();
        invalid[index][key] = value;
        assert_invalid(&run(&invalid));
    }
    for key in ACTIVITY_V2_FIELDS {
        let mut misplaced = rows.clone();
        misplaced[0][key] = json!(0);
        assert_invalid(&run(&misplaced));
        for value in [json!(-1), json!(false), json!(0.0), Value::Null] {
            let mut invalid = rows.clone();
            invalid[1][key] = value;
            assert_invalid(&run(&invalid));
        }
    }
    rows[1]["activity_write_evictions"] = json!(2);
    rows[1]["activity_load_delay_x4"] = json!(6144);
    rows[1]["activity_pressure_x128"] = json!(6144);
    let result = run(&rows);
    assert_eq!(result["activity"]["write_evictions"], 2);
    assert_eq!(result["activity"]["load_delay_x4"], 6144);
    for key in [
        "activity_blocks",
        "activity_branch_pairs",
        "activity_changes",
        "activity_periodic_changes",
    ] {
        rows[1][key] = json!(u64::MAX);
    }
    assert_eq!(run(&rows)["activity"]["periodic_changes"], u64::MAX);
    // Even at the maximum block count, one read rules out one eviction.
    rows[1]["activity_write_evictions"] = json!(u64::MAX);
    assert_invalid(&run(&rows));
    rows[1]["activity_addresses"] = json!(0);
    rows[1]["activity_regions"] = json!(0);
    assert_eq!(run(&rows)["activity"]["write_evictions"], u64::MAX);
}

#[test]
fn activity_v2_overlapped_divides_are_a_subset_of_observed_divides() {
    let dir = tempfile::tempdir().unwrap();
    for (blocks, divides) in [(0, 0), (1, 0), (1, 3), (u64::MAX / 3, u64::MAX)] {
        let mut rows = [
            activity_start(1, 1),
            activity_end(1, 1, 2, [blocks, 0, 0, divides, 0, 0, 0, 0, 0]),
        ];
        rows[0]["activity_version"] = json!(2);
        for key in ACTIVITY_V2_FIELDS {
            rows[1][key] = json!(0);
        }
        rows[1]["activity_overlapped_divides"] = json!(divides);
        write_rows(dir.path(), 1, &rows);
        let result = collect(dir.path(), 1);
        for row in [&result, &result["processes"][0], &result["segments"][0]] {
            assert_eq!(row["activity"]["divides"], divides);
            assert_eq!(row["activity"]["overlapped_divides"], divides);
        }
        if let Some(excess) = divides.checked_add(1) {
            rows[1]["activity_overlapped_divides"] = json!(excess);
            write_rows(dir.path(), 1, &rows);
            assert_invalid(&collect(dir.path(), 1));
        }
    }
}

#[test]
fn activity_v2_bounded_hops_cannot_exceed_blocks_or_far_serial_pairs() {
    let dir = tempfile::tempdir().unwrap();
    for (blocks, far) in [(0, 1), (1, 0), (2, 3), (3, 2), (u64::MAX, u64::MAX)] {
        let mut rows = [
            activity_start(1, 1),
            activity_end(1, 1, 2, [blocks, 0, 0, 0, 0, 0, 0, 0, 0]),
        ];
        rows[0]["activity_version"] = json!(2);
        for key in ACTIVITY_V2_FIELDS {
            rows[1][key] = json!(0);
        }
        rows[1]["locality_serial_pairs"] = json!(far.saturating_add(1));
        rows[1]["locality_serial_far"] = json!(far);
        let limit = blocks.min(far);
        rows[1]["activity_bounded_hops"] = json!(limit);
        write_rows(dir.path(), 1, &rows);
        let result = collect(dir.path(), 1);
        for row in [&result, &result["processes"][0], &result["segments"][0]] {
            assert_eq!(row["activity"]["bounded_hops"], limit);
            assert_eq!(row["locality"]["serial_far"], far);
        }
        if let Some(excess) = limit.checked_add(1) {
            rows[1]["activity_bounded_hops"] = json!(excess);
            write_rows(dir.path(), 1, &rows);
            assert_invalid(&collect(dir.path(), 1));
        }
    }
}

#[test]
fn activity_requires_all_typed_fields_locality_and_consistent_counts() {
    let dir = tempfile::tempdir().unwrap();
    let records = [
        activity_start(1, 1),
        activity_end(1, 1, 2, [2, 1, 1, 6, 6, 254, 1, 1, 4096]),
    ];
    let reject = |rows: &[Value]| {
        write_rows(dir.path(), 1, rows);
        assert_invalid(&collect(dir.path(), 1));
    };
    for (index, key, value) in [
        (0, "activity_version", json!(true)),
        (0, "activity_version", json!(2)),
        (0, "activity_blocks", json!(0)),
        (0, "activity_pressure_x128", json!(0)),
        (1, "activity_version", json!(1)),
        (1, "activity_blocks", json!(-1)),
        (1, "activity_branch_pairs", json!(3)),
        (1, "activity_changes", json!(2)),
        (1, "activity_divides", json!(7)),
        (1, "activity_indirect", json!(7)),
        (1, "activity_excess_x4", json!(255)),
        (1, "activity_addresses", json!(3)),
        (1, "activity_regions", json!(2)),
        (1, "activity_pressure_x128", json!(4097)),
        (1, "activity_pressure_x128", json!(false)),
        (1, "activity_periodic_changes", json!(0)),
        (1, "activity_write_evictions", json!(0)),
        (1, "activity_load_delay_x4", json!(0)),
        (1, "activity_overlapped_divides", json!(0)),
        (1, "activity_bounded_hops", json!(0)),
    ] {
        let mut rows = records.clone();
        rows[index][key] = value;
        reject(&rows);
    }
    for (index, record) in records.iter().enumerate() {
        for key in record
            .as_object()
            .unwrap()
            .keys()
            .filter(|key| key.starts_with("activity_"))
        {
            let mut rows = records.clone();
            rows[index].as_object_mut().unwrap().remove(key);
            reject(&rows);
            rows[index][key] = json!(1.0);
            reject(&rows);
        }
    }
    let mut rows = records;
    for row in &mut rows {
        row.as_object_mut()
            .unwrap()
            .retain(|key, _| !key.starts_with("locality_"));
    }
    reject(&rows);
}

#[test]
fn activity_checks_selected_exec_and_fork_totals_without_wrapping() {
    let dir = tempfile::tempdir().unwrap();
    let mut spawn = event(1, 1, 2, "spawn");
    spawn["child_pid"] = json!(2);
    spawn["syscall"] = json!(57);
    spawn["supported"] = json!(true);
    let mut checkpoint = activity_end(1, 1, 3, [2, 1, 1, 3, 4, 5, 2, 1, 4096]);
    checkpoint["event"] = json!("exec_attempt");
    checkpoint["app_exit_seen"] = json!(false);
    let root = [
        activity_start(1, 1),
        spawn,
        checkpoint,
        activity_start(1, 2),
        activity_end(1, 2, 2, [1; ACTIVITY_COUNT]),
    ];
    let mut child = activity_start(2, 1);
    child["origin"] = json!("fork");
    child["parent_pid"] = json!(1);
    child["parent_segment"] = json!("1-1");
    let children = [child, activity_end(2, 1, 2, [3; ACTIVITY_COUNT])];
    let run = |root: &[Value], children: &[Value]| {
        write_rows(dir.path(), 1, root);
        write_rows(dir.path(), 2, children);
        collect(dir.path(), 1)
    };
    let result = run(&root, &children);
    assert_eq!(result["valid"], true, "{result}");
    assert_eq!(
        result["segments"][0]["activity"],
        activity([2, 1, 1, 3, 4, 5, 2, 1, 4096])
    );
    assert_eq!(
        result["processes"][0]["activity"],
        activity([3, 2, 2, 4, 5, 6, 3, 2, 4097])
    );
    assert_eq!(
        result["processes"][1]["activity"],
        activity([3; ACTIVITY_COUNT])
    );
    assert_eq!(result["activity"], activity([6, 5, 5, 7, 8, 9, 6, 5, 4100]));
    let mut v2_root = root.clone();
    v2_root[0]["activity_version"] = json!(2);
    v2_root[2]["activity_blocks"] = json!(4);
    v2_root[2]["activity_periodic_changes"] = json!(1);
    v2_root[2]["activity_write_evictions"] = json!(2);
    v2_root[2]["activity_load_delay_x4"] = json!(11);
    v2_root[2]["activity_overlapped_divides"] = json!(2);
    v2_root[2]["locality_serial_pairs"] = json!(2);
    v2_root[2]["locality_serial_far"] = json!(2);
    v2_root[2]["activity_bounded_hops"] = json!(1);
    v2_root[3]["activity_version"] = json!(2);
    v2_root[4]["activity_periodic_changes"] = json!(0);
    v2_root[4]["activity_write_evictions"] = json!(0);
    v2_root[4]["activity_load_delay_x4"] = json!(5);
    v2_root[4]["activity_overlapped_divides"] = json!(1);
    v2_root[4]["locality_serial_pairs"] = json!(2);
    v2_root[4]["locality_serial_far"] = json!(2);
    v2_root[4]["activity_bounded_hops"] = json!(1);
    let mut v2_children = children.clone();
    v2_children[0]["activity_version"] = json!(2);
    v2_children[1]["activity_blocks"] = json!(4);
    v2_children[1]["activity_periodic_changes"] = json!(2);
    v2_children[1]["activity_write_evictions"] = json!(1);
    v2_children[1]["activity_load_delay_x4"] = json!(7);
    v2_children[1]["activity_overlapped_divides"] = json!(3);
    v2_children[1]["locality_serial_pairs"] = json!(4);
    v2_children[1]["locality_serial_far"] = json!(4);
    v2_children[1]["activity_bounded_hops"] = json!(2);
    let mut expected = result;
    for (level, blocks, periodic, evictions, delay, overlapped, hops) in [
        ("", 9, 3, 3, 23, 6, 4),
        ("/processes/0", 5, 1, 2, 16, 3, 2),
        ("/processes/1", 4, 2, 1, 7, 3, 2),
        ("/segments/0", 4, 1, 2, 11, 2, 1),
        ("/segments/1", 1, 0, 0, 5, 1, 1),
        ("/segments/2", 4, 2, 1, 7, 3, 2),
    ] {
        let row = expected.pointer_mut(level).unwrap();
        row["locality"]["serial_pairs"] = json!(2 * hops);
        row["locality"]["serial_far"] = json!(2 * hops);
        let activity = &mut row["activity"];
        activity["version"] = json!(2);
        activity["blocks"] = json!(blocks);
        activity["periodic_changes"] = json!(periodic);
        activity["write_evictions"] = json!(evictions);
        activity["load_delay_x4"] = json!(delay);
        activity["overlapped_divides"] = json!(overlapped);
        activity["bounded_hops"] = json!(hops);
    }
    assert_eq!(run(&v2_root, &v2_children), expected);
    // A spare divide in the first image cannot cover an excess in the second.
    let mut excess = v2_root.clone();
    excess[4]["activity_overlapped_divides"] = json!(2);
    assert_invalid(&run(&excess, &v2_children));
    // The second image's unused far pair cannot cover the first image.
    let mut excess = v2_root.clone();
    excess[2]["activity_bounded_hops"] = json!(3);
    assert_invalid(&run(&excess, &v2_children));
    assert_invalid(&run(&v2_root, &children));
    let mut mixed = v2_root.clone();
    mixed[3..].clone_from_slice(&root[3..]);
    assert_invalid(&run(&mixed, &v2_children));
    for key in ACTIVITY_V2_FIELDS {
        let mut missing = v2_root.clone();
        missing[2].as_object_mut().unwrap().remove(key);
        assert_invalid(&run(&missing, &v2_children));
    }
    // The mathematical bound exceeds u64 here. The total must remain exact.
    let mut delay = v2_children.clone();
    delay[1]["activity_blocks"] = json!(u64::MAX / 2048 + 1);
    delay[1]["activity_load_delay_x4"] = json!(u64::MAX - 16);
    assert_eq!(run(&v2_root, &delay)["activity"]["load_delay_x4"], u64::MAX);
    delay[1]["activity_load_delay_x4"] = json!(u64::MAX - 15);
    assert_invalid(&run(&v2_root, &delay));
    let mut delay = v2_root.clone();
    delay[2]["activity_blocks"] = json!(u64::MAX / 2048 + 1);
    delay[2]["activity_load_delay_x4"] = json!(u64::MAX);
    assert_invalid(&run(&delay, &v2_children));
    let mut full = v2_children.clone();
    full[1]["activity_blocks"] = json!(u64::MAX - 5);
    full[1]["activity_write_evictions"] = json!(u64::MAX - 8);
    assert_eq!(
        run(&v2_root, &full)["activity"]["write_evictions"],
        u64::MAX - 6
    );
    full[1]["activity_blocks"] = json!(u64::MAX - 4);
    assert_invalid(&run(&v2_root, &full));
    for index in [0, 2, 3, 4] {
        let mut mixed = root.clone();
        mixed[index]
            .as_object_mut()
            .unwrap()
            .retain(|key, _| !key.starts_with("activity_"));
        assert_invalid(&run(&mixed, &children));
    }
    let mut mixed = children.clone();
    for row in &mut mixed {
        row.as_object_mut()
            .unwrap()
            .retain(|key, _| !key.starts_with("activity_"));
    }
    assert_invalid(&run(&root, &mixed));
    for key in [
        "activity_blocks",
        "activity_divides",
        "activity_indirect",
        "activity_excess_x4",
        "activity_pressure_x128",
    ] {
        let mut overflow = root.clone();
        overflow[2]["activity_blocks"] = json!(u64::MAX / 3 + 1);
        overflow[2][key] = json!(u64::MAX);
        assert_invalid(&run(&overflow, &children));
        let mut overflow = children.clone();
        overflow[1]["activity_blocks"] = json!(u64::MAX / 3 + 1);
        overflow[1][key] = json!(u64::MAX);
        assert_invalid(&run(&root, &overflow));
    }
}

#[test]
fn activity_discards_failed_exec_semantics_but_still_checks_types_and_placement() {
    let dir = tempfile::tempdir().unwrap();
    let mut attempt = event(1, 1, 2, "exec_attempt");
    attempt["activity_changes"] = json!(u64::MAX);
    attempt["activity_pressure_x128"] = json!(u64::MAX);
    let mut failed = event(1, 1, 3, "exec_failed");
    failed["syscall"] = json!(59);
    failed["result"] = json!(-2);
    let mut rows = [
        activity_start(1, 1),
        attempt,
        failed,
        activity_end(1, 1, 4, [1; ACTIVITY_COUNT]),
    ];
    write_rows(dir.path(), 1, &rows);
    assert_eq!(
        collect(dir.path(), 1)["activity"],
        activity([1; ACTIVITY_COUNT])
    );
    let mut v2 = rows.clone();
    v2[0]["activity_version"] = json!(2);
    for key in ACTIVITY_V2_FIELDS {
        v2[3][key] = json!(0);
    }
    v2[1]["activity_changes"] = json!(0);
    write_rows(dir.path(), 1, &v2);
    assert_eq!(collect(dir.path(), 1)["activity"]["periodic_changes"], 0);
    for key in ACTIVITY_V2_FIELDS {
        let mut discarded = v2.clone();
        discarded[1][key] = json!(u64::MAX);
        write_rows(dir.path(), 1, &discarded);
        let result = collect(dir.path(), 1);
        assert_eq!(result["activity"]["periodic_changes"], 0);
        assert_eq!(result["activity"]["write_evictions"], 0);
        assert_eq!(result["activity"]["load_delay_x4"], 0);
        assert_eq!(result["activity"]["overlapped_divides"], 0);
        assert_eq!(result["activity"]["bounded_hops"], 0);
        discarded[1][key] = json!(true);
        write_rows(dir.path(), 1, &discarded);
        assert_invalid(&collect(dir.path(), 1));
        discarded[1][key] = json!(0);
        discarded[2][key] = json!(0);
        write_rows(dir.path(), 1, &discarded);
        assert_invalid(&collect(dir.path(), 1));
    }
    rows[1]["activity_pressure_x128"] = json!(-1);
    write_rows(dir.path(), 1, &rows);
    assert_invalid(&collect(dir.path(), 1));
    rows[1]["activity_pressure_x128"] = json!(0);
    rows[1]["activity_changes"] = json!(false);
    write_rows(dir.path(), 1, &rows);
    assert_invalid(&collect(dir.path(), 1));
    rows[1]["activity_changes"] = json!(0);
    rows[2]["activity_changes"] = json!(0);
    write_rows(dir.path(), 1, &rows);
    assert_invalid(&collect(dir.path(), 1));
}

#[test]
fn one_process_matches_reference_shape() {
    let dir = tempfile::tempdir().unwrap();
    write_rows(dir.path(), 1, &[start(1, 1), end(1, 1, 2, 100)]);
    let result = collect(dir.path(), 1);
    let counters = json!({"instructions":100,"rep_bytes":0,"rep_entries":0,"unsupported_rep_entries":0,"signals_observed":0});
    let mut process = json!({"pid":1,"parent_pid":0,"parent_segment":"","images":1,"exit_code":0});
    let mut segment = json!({"pid":1,"segment":"1-1","threads":1,"exit_code":0});
    for (key, value) in counters.as_object().unwrap() {
        process[key] = value.clone();
        segment[key] = value.clone();
    }
    let mut expected = json!({"schema":1,"authority":"diagnostic_only","metric":"bb_entry_app_instructions",
     "integrity_verified":false,"measurement_contract":durante::report::measurement_contract(),
     "rep_telemetry_status":"disabled",
     "scope":"process_tree_user_code","valid":true,"complete":true,"root_pid":1,
     "process_count":1,"image_count":1,"rep_bytes_enabled":false,"quality":"uninterrupted",
     "processes":[process],"segments":[segment],
     "limits":{"max_processes":256,"max_file_bytes":1048576,"max_total_bytes":16777216,"max_events_per_process":4096}});
    for (key, value) in counters.as_object().unwrap() {
        expected[key] = value.clone();
    }
    assert_eq!(result, expected);
}

#[test]
fn lexical_file_order_is_distinct_from_numeric_process_order() {
    let dir = tempfile::tempdir().unwrap();
    let mut spawn = event(9, 1, 2, "spawn");
    spawn["child_pid"] = json!(10);
    spawn["syscall"] = json!(57);
    spawn["supported"] = json!(true);
    let mut child = start(10, 1);
    child["origin"] = json!("fork");
    child["parent_pid"] = json!(9);
    child["parent_segment"] = json!("9-1");
    write_rows(dir.path(), 9, &[start(9, 1), spawn, end(9, 1, 3, 100)]);
    write_rows(dir.path(), 10, &[child, end(10, 1, 2, 30)]);
    let result = collect(dir.path(), 9);
    assert_eq!(result["instructions"], 130);
    assert_eq!(result["processes"][0]["pid"], 9);
    assert_eq!(result["segments"][0]["pid"], 10);
}

#[test]
fn exec_checkpoint_and_failed_attempt_are_not_double_counted() {
    let dir = tempfile::tempdir().unwrap();
    let mut checkpoint = end(1, 1, 2, 100);
    checkpoint["event"] = json!("exec_attempt");
    checkpoint["app_exit_seen"] = json!(false);
    write_rows(
        dir.path(),
        1,
        &[
            start(1, 1),
            checkpoint.clone(),
            start(1, 2),
            end(1, 2, 2, 25),
        ],
    );
    let result = collect(dir.path(), 1);
    assert_eq!(result["instructions"], 125);
    assert!(result["segments"][0]["exit_code"].is_null());
    let mut failed = event(1, 1, 3, "exec_failed");
    failed["syscall"] = json!(59);
    failed["result"] = json!(-2);
    write_rows(
        dir.path(),
        1,
        &[start(1, 1), checkpoint, failed, end(1, 1, 4, 125)],
    );
    let result = collect(dir.path(), 1);
    assert_eq!(result["instructions"], 125);
    assert_eq!(result["image_count"], 1);
}

#[test]
fn normal_nonzero_exit_and_signal_quality_remain_auditable() {
    let dir = tempfile::tempdir().unwrap();
    let mut final_row = end(1, 1, 2, 100);
    final_row["app_exit_code"] = json!(7);
    final_row["signals_observed"] = json!(1);
    final_row["quality"] = json!("signals_observed");
    write_rows(dir.path(), 1, &[start(1, 1), final_row]);
    let result = collect(dir.path(), 1);
    assert_eq!(result["valid"], true);
    assert_eq!(result["quality"], "signals_observed");
    assert_eq!(result["processes"][0]["exit_code"], 7);
}

#[test]
fn rejects_lossy_integer_types_and_out_of_range_values() {
    let dir = tempfile::tempdir().unwrap();
    for field in ["schema", "client_version", "pid", "seq", "parent_pid"] {
        for value in [json!(true), json!(1.0), Value::Null, json!("1")] {
            let mut row = start(1, 1);
            row[field] = value;
            write_rows(dir.path(), 1, &[row, end(1, 1, 2, 100)]);
            assert_invalid(&collect(dir.path(), 1));
        }
    }
    for field in [
        "instructions",
        "rep_bytes",
        "rep_entries",
        "unsupported_rep_entries",
        "signals_observed",
        "threads_started",
        "threads_finished",
        "app_exit_code",
    ] {
        for value in [json!(true), json!(1.0), json!(-1), Value::Null] {
            let mut row = end(1, 1, 2, 100);
            row[field] = value;
            write_rows(dir.path(), 1, &[start(1, 1), row]);
            assert_invalid(&collect(dir.path(), 1));
        }
    }
    let mut row = end(1, 1, 2, 100);
    row["app_exit_code"] = json!(256);
    write_rows(dir.path(), 1, &[start(1, 1), row]);
    assert_invalid(&collect(dir.path(), 1));
    let raw = format!("{}\n{}\n", start(1, 1), end(1, 1, 2, 100)).replace(
        "\"instructions\":100",
        "\"instructions\":18446744073709551616",
    );
    fs::write(dir.path().join("process-1.jsonl"), raw).unwrap();
    assert_invalid(&collect(dir.path(), 1));
}

#[test]
fn duplicate_nested_nonfinite_and_non_utf8_records_are_rejected_without_echo() {
    let dir = tempfile::tempdir().unwrap();
    for data in [
        b"{\"pid\":1,\"pid\":1}\n".as_slice(),
        b"{\"untrusted marker\":1,\"untrusted marker\":2}\n",
        b"{\"pid\":1,\"unknown\":{\"nested\":1}}\n",
        b"{\"pid\":1,\"unknown\":[1]}\n",
        b"{\"pid\":1,\"unknown\":NaN}\n",
        b"{\"pid\":1,\"unknown\":Infinity}\n",
        b"{\"pid\":1,\"unknown\":\"\xff\"}\n",
        b"{\"pid\":1}\n{} {}\n",
    ] {
        fs::write(dir.path().join("process-1.jsonl"), data).unwrap();
        let result = collect(dir.path(), 1);
        assert_invalid(&result);
        assert!(!result["reason"]
            .as_str()
            .unwrap()
            .contains("untrusted marker"));
    }
}

#[test]
fn file_and_directory_symlinks_hardlinks_fifos_and_directories_fail_closed() {
    let outside = tempfile::tempdir().unwrap();
    let dir = tempfile::tempdir().unwrap();
    write_rows(outside.path(), 1, &[start(1, 1), end(1, 1, 2, 100)]);
    let record = dir.path().join("process-1.jsonl");
    symlink(outside.path().join("process-1.jsonl"), &record).unwrap();
    assert_invalid(&collect(dir.path(), 1));
    fs::remove_file(&record).unwrap();
    fs::hard_link(outside.path().join("process-1.jsonl"), &record).unwrap();
    assert_invalid(&collect(dir.path(), 1));
    fs::remove_file(&record).unwrap();
    fs::create_dir(&record).unwrap();
    assert_invalid(&collect(dir.path(), 1));
    fs::remove_dir(&record).unwrap();
    let c_path = std::ffi::CString::new(record.as_os_str().as_bytes()).unwrap();
    // SAFETY: mkfifo receives a valid NUL-terminated owned fixture path.
    assert_eq!(unsafe { libc::mkfifo(c_path.as_ptr(), 0o600) }, 0);
    let before = std::time::Instant::now();
    assert_invalid(&collect(dir.path(), 1));
    assert!(before.elapsed() < std::time::Duration::from_secs(2));
    fs::remove_file(&record).unwrap();
    let link = dir.path().join("alias");
    symlink(outside.path(), &link).unwrap();
    assert_invalid(&collect(&link, 1));
}

#[test]
fn truncated_empty_crlf_and_oversize_records_are_rejected() {
    let dir = tempfile::tempdir().unwrap();
    let record = dir.path().join("process-1.jsonl");
    let valid = format!("{}\n{}\n", start(1, 1), end(1, 1, 2, 100));
    for text in [
        valid.trim_end_matches('\n').to_owned(),
        valid.replace('\n', "\r\n"),
        format!("\n{valid}"),
        String::new(),
    ] {
        fs::write(&record, text).unwrap();
        assert_invalid(&collect(dir.path(), 1));
    }
    let mut line = start(1, 1).to_string();
    line.extend(std::iter::repeat_n(' ', MAX_LINE_BYTES - line.len()));
    line.push('\n');
    fs::write(&record, line).unwrap();
    assert_invalid(&collect(dir.path(), 1));
    fs::write(&record, vec![b' '; MAX_FILE_BYTES + 1]).unwrap();
    assert_invalid(&collect(dir.path(), 1));
}

#[test]
fn entry_and_event_enumeration_have_fixed_bounds() {
    let dir = tempfile::tempdir().unwrap();
    for pid in 1..=MAX_PROCESSES + 1 {
        fs::write(dir.path().join(format!("process-{pid}.jsonl")), b"x\n").unwrap();
    }
    assert_invalid(&collect(dir.path(), 1));
    let dir = tempfile::tempdir().unwrap();
    write_rows(dir.path(), 1, &vec![start(1, 1); MAX_EVENTS + 1]);
    assert_invalid(&collect(dir.path(), 1));
}

#[test]
fn total_file_budget_is_enforced_before_aggregation() {
    let dir = tempfile::tempdir().unwrap();
    for pid in 1..=17 {
        let mut row = start(pid, 1);
        row["padding"] = json!("x".repeat(2400));
        let line = format!("{row}\n");
        assert!(line.len() < MAX_LINE_BYTES);
        fs::write(
            dir.path().join(format!("process-{pid}.jsonl")),
            line.repeat(MAX_FILE_BYTES / line.len()),
        )
        .unwrap();
    }
    let result = collect(dir.path(), 1);
    assert_invalid(&result);
    assert_eq!(result["reason"], "total report size exceeded");
}

#[test]
fn malformed_names_root_ids_and_missing_root_are_rejected() {
    assert_invalid(&collect(
        Path::new("/does-not-exist/durante-collector-fixture"),
        1,
    ));
    for name in [
        "process-0.jsonl",
        "process-01.jsonl",
        "process-2147483648.jsonl",
        "process-1.jsonl.extra",
        "anything",
    ] {
        let dir = tempfile::tempdir().unwrap();
        fs::write(dir.path().join(name), b"{}\n").unwrap();
        assert_invalid(&collect(dir.path(), 1));
    }
    let dir = tempfile::tempdir().unwrap();
    write_rows(dir.path(), 1, &[start(1, 1), end(1, 1, 2, 100)]);
    for root in [0, 2, u32::MAX] {
        assert_invalid(&collect(dir.path(), root));
    }
}

#[test]
fn byte_collection_matches_files_and_rejects_duplicate_streams_and_impossible_rep() {
    use durante::collect::collect_bytes;
    let dir = tempfile::tempdir().unwrap();
    let rows = [start(1, 1), end(1, 1, 2, 100)];
    write_rows(dir.path(), 1, &rows);
    let bytes = fs::read(dir.path().join("process-1.jsonl")).unwrap();
    assert_eq!(collect_bytes(&[(1, &bytes)], 1), collect(dir.path(), 1));
    assert_invalid(&collect_bytes(&[(1, &bytes), (1, &bytes)], 1));
    assert_invalid(&collect_bytes(&[], 1));
    assert_invalid(&collect_bytes(&[(0, &bytes)], 0));
    let mut rows = rows;
    rows[0]["rep_bytes_enabled"] = json!(true);
    rows[1]["rep_bytes"] = json!(1);
    write_rows(dir.path(), 1, &rows);
    assert_invalid(&collect(dir.path(), 1));
}

#[test]
fn deeply_nested_unknown_fields_never_recurse_or_expose_totals() {
    use durante::collect::collect_bytes;
    for token in ["[", "{"] {
        let close = if token == "[" { "]" } else { "}" };
        let nested = if token == "[" {
            format!("{}0{}", token.repeat(1100), close.repeat(1100))
        } else {
            format!("{}0{}", "{\"a\":".repeat(400), close.repeat(400))
        };
        let bytes = format!("{{\"pid\":1,\"extra\":{nested}}}\n");
        assert_invalid(&collect_bytes(&[(1, bytes.as_bytes())], 1));
    }
}

fn breakdown(parts: [u64; 4]) -> Value {
    json!({"version":1,"movs_bytes":parts[0],"stos_bytes":parts[1],
        "movs_entries":parts[2],"stos_entries":parts[3]})
}

const RAW_REP_FIELDS: [&str; 4] = [
    "rep_movs_bytes",
    "rep_stos_bytes",
    "rep_movs_entries",
    "rep_stos_entries",
];

fn insert_raw_breakdown(row: &mut Value, parts: [u64; 4]) {
    for (field, value) in RAW_REP_FIELDS.iter().zip(parts) {
        row[*field] = json!(value);
    }
}

fn detailed_start(pid: u32, image: u64, enabled: bool) -> Value {
    let mut row = start(pid, image);
    row["rep_bytes_enabled"] = json!(enabled);
    row["rep_breakdown_version"] = json!(1);
    row
}

fn detailed_end(pid: u32, image: u64, seq: u64, count: u64, parts: [u64; 4]) -> Value {
    let mut row = end(pid, image, seq, count);
    row["rep_bytes"] = json!(parts[0].checked_add(parts[1]).unwrap());
    row["rep_entries"] = json!(parts[2].checked_add(parts[3]).unwrap());
    insert_raw_breakdown(&mut row, parts);
    row
}

fn rep_locality_start(pid: u32, image: u64) -> Value {
    let mut row = activity_start(pid, image);
    row["rep_bytes_enabled"] = json!(true);
    row["rep_breakdown_version"] = json!(1);
    row["rep_locality_version"] = json!(1);
    row
}

fn rep_locality([mw, ms, sw, ss]: [u64; 4]) -> Value {
    json!({"version":1, "movs_wide_bytes":mw, "movs_stream_bytes":ms,
        "stos_wide_bytes":sw, "stos_stream_bytes":ss})
}

fn rep_locality_end(pid: u32, image: u64, seq: u64, counts: [u64; 4]) -> Value {
    let mut row = activity_end(pid, image, seq, [1; ACTIVITY_COUNT]);
    let [movs, _, stos, _] = counts;
    let m = u64::from(movs != 0);
    let s = u64::from(stos != 0);
    row["rep_bytes"] = json!(movs + stos);
    row["rep_entries"] = json!(m + s);
    insert_raw_breakdown(&mut row, [movs, stos, m, s]);
    for (key, value) in rep_locality(counts).as_object().unwrap() {
        if key != "version" {
            row[format!("rep_locality_{key}")] = value.clone();
        }
    }
    row
}

#[test]
fn rep_locality_requires_an_explicit_complete_capability() {
    let dir = tempfile::tempdir().unwrap();
    let run = |rows: &[Value]| {
        write_rows(dir.path(), 1, rows);
        collect(dir.path(), 1)
    };
    let mut rows = [rep_locality_start(1, 1), rep_locality_end(1, 1, 2, [0; 4])];
    let result = run(&rows);
    for row in [&result, &result["processes"][0], &result["segments"][0]] {
        assert_eq!(row["rep_locality"], rep_locality([0; 4]));
    }
    for key in [
        "rep_locality_version",
        "locality_version",
        "activity_version",
        "rep_breakdown_version",
    ] {
        let mut wrong = rows.clone();
        wrong[0].as_object_mut().unwrap().remove(key);
        if key == "rep_breakdown_version" {
            for field in RAW_REP_FIELDS {
                wrong[1].as_object_mut().unwrap().remove(field);
            }
        } else if key == "activity_version" {
            wrong[1]
                .as_object_mut()
                .unwrap()
                .retain(|k, _| !k.starts_with("activity_"));
        }
        assert_invalid(&run(&wrong));
    }
    for key in rows[1]
        .as_object()
        .unwrap()
        .keys()
        .filter(|key| key.starts_with("rep_locality_"))
    {
        let mut missing = rows.clone();
        missing[1].as_object_mut().unwrap().remove(key);
        assert_invalid(&run(&missing));
    }
    for (i, field, value) in [
        (0, "rep_bytes_enabled", json!(false)),
        (0, "rep_locality_version", json!(2)),
        (0, "rep_locality_version", json!(true)),
        (0, "rep_locality_movs_wide_bytes", json!(0)),
        (1, "rep_locality_version", json!(1)),
        (1, "rep_locality_movs_wide_bytes", json!(-1)),
        (1, "rep_locality_movs_stream_bytes", json!(false)),
        (1, "rep_locality_stos_wide_bytes", json!(1.0)),
        (1, "rep_locality_stos_stream_bytes", Value::Null),
    ] {
        let mut wrong = rows.clone();
        wrong[i][field] = value;
        assert_invalid(&run(&wrong));
    }
    for row in &mut rows {
        row.as_object_mut()
            .unwrap()
            .retain(|key, _| !key.starts_with("rep_locality_"));
    }
    let legacy = run(&rows);
    assert_eq!(legacy["valid"], true);
    for row in [&legacy, &legacy["processes"][0], &legacy["segments"][0]] {
        assert!(row.get("rep_locality").is_none());
        assert_eq!(row["activity"], activity([1; ACTIVITY_COUNT]));
    }
}

#[test]
fn rep_locality_checks_each_operation_and_discards_failed_exec_counts() {
    let dir = tempfile::tempdir().unwrap();
    let mut attempt = event(1, 1, 2, "exec_attempt");
    attempt["rep_locality_movs_stream_bytes"] = json!(u64::MAX);
    let mut failed = event(1, 1, 3, "exec_failed");
    failed["syscall"] = json!(59);
    failed["result"] = json!(-2);
    let mut rows = [
        rep_locality_start(1, 1),
        attempt,
        failed,
        rep_locality_end(1, 1, 4, [7, 1, 5, 4]),
    ];
    // Unknown scalar fields retain the same forward compatibility as activity.
    rows[3]["rep_locality_future"] = json!(42);
    write_rows(dir.path(), 1, &rows);
    assert_eq!(
        collect(dir.path(), 1)["rep_locality"],
        rep_locality([7, 1, 5, 4])
    );
    for (i, field, value) in [
        (1, "rep_locality_movs_stream_bytes", json!(false)),
        (2, "rep_locality_stos_wide_bytes", json!(0)),
        (3, "rep_locality_movs_wide_bytes", json!(8)),
        (3, "rep_locality_stos_wide_bytes", json!(6)),
        (3, "rep_locality_movs_stream_bytes", json!(8)),
        (3, "rep_locality_stos_stream_bytes", json!(6)),
    ] {
        let mut wrong = rows.clone();
        wrong[i][field] = value;
        write_rows(dir.path(), 1, &wrong);
        assert_invalid(&collect(dir.path(), 1));
    }
}

#[test]
fn rep_locality_sums_selected_exec_and_fork_images_with_checked_bounds() {
    let dir = tempfile::tempdir().unwrap();
    let mut spawn = event(1, 1, 2, "spawn");
    spawn["child_pid"] = json!(2);
    spawn["syscall"] = json!(57);
    spawn["supported"] = json!(true);
    let mut checkpoint = rep_locality_end(1, 1, 3, [7, 2, 5, 1]);
    checkpoint["event"] = json!("exec_attempt");
    checkpoint["app_exit_seen"] = json!(false);
    let root = [
        rep_locality_start(1, 1),
        spawn,
        checkpoint,
        rep_locality_start(1, 2),
        rep_locality_end(1, 2, 2, [4, 3, 2, 2]),
    ];
    let mut child = rep_locality_start(2, 1);
    child["origin"] = json!("fork");
    child["parent_pid"] = json!(1);
    child["parent_segment"] = json!("1-1");
    let children = [child, rep_locality_end(2, 1, 2, [1, 0, 8, 7])];
    let run = |a: &[Value], b: &[Value]| {
        write_rows(dir.path(), 1, a);
        write_rows(dir.path(), 2, b);
        collect(dir.path(), 1)
    };
    let result = run(&root, &children);
    assert_eq!(
        result["segments"][0]["rep_locality"],
        rep_locality([7, 2, 5, 1])
    );
    assert_eq!(
        result["processes"][0]["rep_locality"],
        rep_locality([11, 5, 7, 3])
    );
    assert_eq!(
        result["processes"][1]["rep_locality"],
        rep_locality([1, 0, 8, 7])
    );
    assert_eq!(result["rep_locality"], rep_locality([12, 5, 15, 10]));
    for is_child in [true, false] {
        let mut a = root.clone();
        let mut b = children.clone();
        let rows = if is_child { &mut b[..] } else { &mut a[3..] };
        for row in rows {
            row.as_object_mut()
                .unwrap()
                .retain(|k, _| !k.starts_with("rep_locality_"));
        }
        assert_invalid(&run(&a, &b));
    }
    let mut invalid = root.clone();
    invalid[2]["rep_locality_movs_stream_bytes"] = json!(8);
    assert_invalid(&run(&invalid, &children));
    let mut large = root;
    large[4] = rep_locality_end(1, 2, 2, [u64::MAX, u64::MAX, 0, 0]);
    assert_invalid(&run(&large, &children));
    let max = u64::MAX - 21;
    large[4] = rep_locality_end(1, 2, 2, [max, max, 0, 0]);
    let result = run(&large, &children);
    assert_eq!(result["rep_bytes"], u64::MAX);
    assert_eq!(
        result["rep_locality"],
        rep_locality([max + 8, max + 2, 13, 8])
    );
}

#[test]
fn rep_breakdown_preserves_legacy_absence_and_new_zero_or_positive_observations() {
    let dir = tempfile::tempdir().unwrap();
    let mut legacy_start = start(1, 1);
    legacy_start["rep_bytes_enabled"] = json!(true);
    let mut legacy_end = end(1, 1, 2, 100);
    legacy_end["rep_bytes"] = json!(22);
    legacy_end["rep_entries"] = json!(5);
    write_rows(dir.path(), 1, &[legacy_start, legacy_end]);
    let legacy = collect(dir.path(), 1);
    assert_eq!(legacy["valid"], true);
    for row in [&legacy, &legacy["processes"][0], &legacy["segments"][0]] {
        assert!(row.get("rep_breakdown").is_none());
    }
    for (enabled, parts) in [
        (false, [0, 0, 0, 0]),
        (true, [0, 0, 2, 3]), // Zero RCX still enters the REP instruction.
        (true, [17, 5, 2, 3]),
    ] {
        let mut terminal = detailed_end(1, 1, 2, 100, parts);
        if enabled {
            // Unsupported REP entries stay outside the supported partition.
            terminal["unsupported_rep_entries"] = json!(7);
        }
        write_rows(dir.path(), 1, &[detailed_start(1, 1, enabled), terminal]);
        let result = collect(dir.path(), 1);
        assert_eq!(result["valid"], true, "{result}");
        assert_eq!(result["instructions"], 100);
        assert_eq!(result["rep_entries"], parts[2] + parts[3]);
        for row in [&result, &result["processes"][0], &result["segments"][0]] {
            assert_eq!(row["rep_breakdown"], breakdown(parts));
        }
        assert_eq!(
            result["rep_telemetry_status"],
            if enabled { "partial" } else { "disabled" }
        );
    }
}

#[test]
fn rep_breakdown_rejects_invalid_capability_and_raw_counter_types() {
    let dir = tempfile::tempdir().unwrap();
    for value in [
        json!(0),
        json!(2),
        json!(true),
        json!(1.0),
        json!(-1),
        Value::Null,
        json!("1"),
    ] {
        let mut first = detailed_start(1, 1, true);
        first["rep_breakdown_version"] = value;
        write_rows(
            dir.path(),
            1,
            &[first, detailed_end(1, 1, 2, 100, [17, 5, 2, 3])],
        );
        assert_invalid(&collect(dir.path(), 1));
    }
    for field in RAW_REP_FIELDS {
        for value in [
            json!(true),
            json!(1.0),
            json!(-1),
            Value::Null,
            json!("1"),
            json!({"nested":1}),
        ] {
            let mut terminal = detailed_end(1, 1, 2, 100, [17, 5, 2, 3]);
            terminal[field] = value;
            write_rows(dir.path(), 1, &[detailed_start(1, 1, true), terminal]);
            assert_invalid(&collect(dir.path(), 1));
        }
        let mut terminal = detailed_end(1, 1, 2, 100, [17, 5, 2, 3]);
        terminal.as_object_mut().unwrap().remove(field);
        write_rows(dir.path(), 1, &[detailed_start(1, 1, true), terminal]);
        assert_invalid(&collect(dir.path(), 1));
    }
    // RAW JSON remains scalar-only for compatibility with the earlier parser.
    let mut nested = detailed_end(1, 1, 2, 100, [17, 5, 2, 3]);
    nested["rep_breakdown"] = breakdown([17, 5, 2, 3]);
    write_rows(dir.path(), 1, &[detailed_start(1, 1, true), nested]);
    assert_invalid(&collect(dir.path(), 1));
    let first = detailed_start(1, 1, true);
    let terminal = detailed_end(1, 1, 2, 100, [17, 5, 2, 3]);
    for raw in [
        format!("{first}\n{terminal}\n").replace(
            "\"rep_movs_bytes\":17",
            "\"rep_movs_bytes\":17,\"rep_movs_bytes\":17",
        ),
        format!("{first}\n{terminal}\n").replace(
            "\"rep_movs_bytes\":17",
            "\"rep_movs_bytes\":18446744073709551616",
        ),
    ] {
        fs::write(dir.path().join("process-1.jsonl"), raw).unwrap();
        assert_invalid(&collect(dir.path(), 1));
    }
}

#[test]
fn rep_breakdown_requires_capability_and_checked_terminal_partitions() {
    let dir = tempfile::tempdir().unwrap();
    for (enabled, bytes, entries, parts) in [
        (true, 22, 5, [18, 5, 2, 3]),
        (true, 22, 5, [17, 5, 2, 4]),
        (true, 22, 5, [17, 5, 0, 5]),
        (true, 22, 5, [17, 5, 5, 0]),
        (false, 0, 0, [0, 0, 1, 0]),
        (true, u64::MAX, 2, [u64::MAX, 1, 1, 1]),
        (true, 0, u64::MAX, [0, 0, u64::MAX, 1]),
    ] {
        let mut terminal = end(1, 1, 2, 100);
        terminal["rep_bytes"] = json!(bytes);
        terminal["rep_entries"] = json!(entries);
        insert_raw_breakdown(&mut terminal, parts);
        write_rows(dir.path(), 1, &[detailed_start(1, 1, enabled), terminal]);
        assert_invalid(&collect(dir.path(), 1));
    }
    write_rows(
        dir.path(),
        1,
        &[detailed_start(1, 1, false), end(1, 1, 2, 100)],
    );
    assert_invalid(&collect(dir.path(), 1));
    write_rows(
        dir.path(),
        1,
        &[start(1, 1), detailed_end(1, 1, 2, 100, [0; 4])],
    );
    assert_invalid(&collect(dir.path(), 1));
    for field in RAW_REP_FIELDS {
        let mut terminal = end(1, 1, 2, 100);
        terminal[field] = json!(0);
        write_rows(dir.path(), 1, &[start(1, 1), terminal]);
        assert_invalid(&collect(dir.path(), 1));
    }
    for index in 0..4 {
        let mut maximum = [0; 4];
        maximum[index] = u64::MAX;
        let mut one = [0; 4];
        one[index] = 1;
        let first = durante::report::RepBreakdown::from_value(&breakdown(maximum)).unwrap();
        let second = durante::report::RepBreakdown::from_value(&breakdown(one)).unwrap();
        assert!(first.checked_add(second).is_none());
    }
}

#[test]
fn rep_breakdown_sums_fork_and_exec_images_and_rejects_mixed_starts() {
    let dir = tempfile::tempdir().unwrap();
    let mut spawn = event(1, 1, 2, "spawn");
    spawn["child_pid"] = json!(2);
    spawn["syscall"] = json!(57);
    spawn["supported"] = json!(true);
    let mut checkpoint = detailed_end(1, 1, 3, 100, [10, 20, 1, 2]);
    checkpoint["event"] = json!("exec_attempt");
    checkpoint["app_exit_seen"] = json!(false);
    let root = vec![
        detailed_start(1, 1, true),
        spawn,
        checkpoint,
        detailed_start(1, 2, true),
        detailed_end(1, 2, 2, 25, [2, 4, 1, 1]),
    ];
    let mut child = detailed_start(2, 1, true);
    child["origin"] = json!("fork");
    child["parent_pid"] = json!(1);
    child["parent_segment"] = json!("1-1");
    let children = vec![child, detailed_end(2, 1, 2, 30, [3, 5, 1, 1])];
    write_rows(dir.path(), 1, &root);
    write_rows(dir.path(), 2, &children);
    let result = collect(dir.path(), 1);
    assert_eq!(result["valid"], true, "{result}");
    assert_eq!(result["instructions"], 155);
    assert_eq!(result["rep_breakdown"], breakdown([15, 29, 3, 4]));
    assert_eq!(
        result["processes"][0]["rep_breakdown"],
        breakdown([12, 24, 2, 3])
    );
    assert_eq!(
        result["processes"][1]["rep_breakdown"],
        breakdown([3, 5, 1, 1])
    );
    assert_eq!(
        result["segments"][0]["rep_breakdown"],
        breakdown([10, 20, 1, 2])
    );
    assert!(result["segments"][0]["exit_code"].is_null());
    for image in 0..2 {
        let mut mixed = root.clone();
        mixed[if image == 0 { 0 } else { 3 }]
            .as_object_mut()
            .unwrap()
            .remove("rep_breakdown_version");
        write_rows(dir.path(), 1, &mixed);
        assert_invalid(&collect(dir.path(), 1));
    }
    write_rows(dir.path(), 1, &root);
    let mut mixed = children;
    mixed[0]
        .as_object_mut()
        .unwrap()
        .remove("rep_breakdown_version");
    write_rows(dir.path(), 2, &mixed);
    assert_invalid(&collect(dir.path(), 1));
}

#[test]
fn rep_breakdown_failed_exec_is_not_required_or_counted_but_remains_typed() {
    let dir = tempfile::tempdir().unwrap();
    let mut checkpoint = detailed_end(1, 1, 2, 100, [10, 20, 1, 2]);
    checkpoint["event"] = json!("exec_attempt");
    checkpoint["app_exit_seen"] = json!(false);
    checkpoint["rep_movs_bytes"] = json!(999); // Ignored checkpoint partition.
    let mut failed = event(1, 1, 3, "exec_failed");
    failed["syscall"] = json!(59);
    failed["result"] = json!(-2);
    let final_row = detailed_end(1, 1, 4, 125, [15, 25, 2, 3]);
    for missing in [0, 1, 4] {
        let mut attempt = checkpoint.clone();
        for field in RAW_REP_FIELDS.iter().take(missing) {
            attempt.as_object_mut().unwrap().remove(*field);
        }
        write_rows(
            dir.path(),
            1,
            &[
                detailed_start(1, 1, true),
                attempt.clone(),
                failed.clone(),
                final_row.clone(),
            ],
        );
        let result = collect(dir.path(), 1);
        assert_eq!(result["valid"], true, "{result}");
        assert_eq!(result["instructions"], 125);
        assert_eq!(result["image_count"], 1);
        assert_eq!(result["rep_breakdown"], breakdown([15, 25, 2, 3]));
        // Once exec succeeds, that same checkpoint becomes selected and must
        // supply the advertised, arithmetically consistent partition.
        write_rows(
            dir.path(),
            1,
            &[
                detailed_start(1, 1, true),
                attempt,
                detailed_start(1, 2, true),
                detailed_end(1, 2, 2, 25, [1, 2, 1, 1]),
            ],
        );
        assert_invalid(&collect(dir.path(), 1));
    }
    checkpoint["rep_movs_bytes"] = json!(true);
    write_rows(
        dir.path(),
        1,
        &[detailed_start(1, 1, true), checkpoint, failed, final_row],
    );
    assert_invalid(&collect(dir.path(), 1));
}
