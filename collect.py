#!/usr/bin/env python3
"""Bounded reference collector for diagnostic Durante process-tree records.

Never use these application-address-space counters as a security boundary.
The caller must finish and reap the complete target tree before collecting.
"""
import argparse
import json
import math
import itertools
import os
from pathlib import Path
import re
import stat
import sys

MAX_PROCESSES = 256
MAX_FILE_BYTES = 1 << 20
MAX_TOTAL_BYTES = 16 << 20
MAX_EVENTS = 4096
MAX_LINE_BYTES = 3072
U64_MAX = (1 << 64) - 1
FIELDS = ('instructions', 'rep_bytes', 'rep_entries', 'unsupported_rep_entries', 'signals_observed')
REP_BREAKDOWN_FIELDS = ('movs_bytes', 'stos_bytes', 'movs_entries', 'stos_entries')
REP_BREAKDOWN_RAW_FIELDS = tuple('rep_' + field for field in REP_BREAKDOWN_FIELDS)
LOCALITY_FIELDS = ('serial_pairs', 'serial_far', 'parallel_pairs', 'parallel_far')
ACTIVITY_FIELDS = ('blocks', 'branch_pairs', 'changes', 'divides', 'indirect', 'excess_x4',
                   'addresses', 'regions', 'pressure_x128')
ACTIVITY_V2_FIELDS = (*ACTIVITY_FIELDS, 'periodic_changes', 'write_evictions', 'load_delay_x4',
                      'overlapped_divides', 'bounded_hops')
REP_LOCALITY_FIELDS = ('movs_wide_bytes', 'movs_stream_bytes', 'stos_wide_bytes', 'stos_stream_bytes')
SAMPLES = {'locality': LOCALITY_FIELDS, 'activity': ACTIVITY_V2_FIELDS, 'rep_locality': REP_LOCALITY_FIELDS}
SAMPLE_FIELDS = {group + '_' + field: group for group, keys in SAMPLES.items() for field in keys}


def measurement_contract():
    # Construct these fields locally. Target-supplied claims cannot promote trust.
    return {'version': 1, 'backend': 'dynamorio',
            'counter_integrity': 'application_mutable', 'trusted_verdict_eligible': False,
            'instruction_semantics': 'basic_block_entry',
            'simd_weighting': 'one_per_instruction', 'cpu_time_conversion': None}


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def uint(value, label, maximum=U64_MAX):
    require(type(value) is int and 0 <= value <= maximum, 'invalid ' + label)
    return value


def pid(value):
    return uint(value, 'pid', (1 << 31) - 1) > 0


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate JSON key')
        result[key] = value
    return result


def parse_integer(raw):
    # Match the native decoder's i64/u64 integers and correctly rounded f64
    # fallback (serde_json float_roundtrip). Lexical -0 is a float and must not
    # become an admissible integer protocol field merely through Python int().
    if raw == '-0':
        return -0.0
    value = int(raw)
    if -(1 << 63) <= value <= U64_MAX:
        return value
    value = float(raw)
    require(math.isfinite(value), 'nonfinite JSON')
    return value


UINT_FIELDS = ('schema', 'client_version', 'pid', 'seq', 'parent_pid', 'child_pid',
               'syscall', *FIELDS, 'threads_started', 'threads_finished', 'app_exit_code',
               'rep_breakdown_version', 'cpu_policy_version', 'cpuid_profile_version',
               'latency_bound_version', 'latency_bound_x16', 'memory_operand_bytes_version',
               'memory_operand_bytes', *REP_BREAKDOWN_RAW_FIELDS, 'locality_version',
               'activity_version', 'rep_locality_version', 'meter_protection_version', *SAMPLE_FIELDS)
TEXT_FIELDS = ('authority', 'metric', 'segment', 'event', 'origin', 'parent_segment',
               'sdk_version', 'quality', 'cpu_policy', 'cpuid_profile', 'feature', 'vector')
BOOL_FIELDS = ('rep_bytes_enabled', 'supported', 'valid', 'accounting_error',
               'threads_complete', 'app_exit_seen')


def validate_field_types(record):
    require(type(record) is dict, 'event must be a flat object')
    for key, value in record.items():
        require(type(key) is str, 'invalid JSON key')
        key.encode('utf-8')
        require(value is None or type(value) in (bool, int, float, str), 'nested JSON value')
        if type(value) is str:
            value.encode('utf-8')  # Reject lone surrogates as the Rust decoder does.
        if type(value) is float:
            require(math.isfinite(value), 'nonfinite JSON')
        if key in UINT_FIELDS:
            uint(value, key)
            if key == 'rep_breakdown_version':
                require(value == 1, 'unsupported REP breakdown capability')
            elif key == 'meter_protection_version':
                require(value == 1 and record.get('event') == 'start', 'invalid meter protection capability')
            elif key == 'latency_bound_version':
                require(value == 1, 'unsupported latency bound capability')
            elif key == 'memory_operand_bytes_version':
                require(value == 1, 'unsupported memory operand bytes capability')
            elif key == 'locality_version':
                require(value == 1, 'unsupported locality capability')
                require(record.get('event') == 'start', 'locality capability outside start')
                require('latency_bound_version' not in record and 'meter_protection_version' not in record,
                        'locality requires plain mode')
            elif key == 'activity_version':
                require(value in (1, 2), 'unsupported activity capability')
                require(record.get('event') == 'start', 'activity capability outside start')
                require('locality_version' in record, 'activity requires locality')
            elif key == 'rep_locality_version':
                require(value == 1, 'unsupported REP locality capability')
                require(record.get('event') == 'start', 'REP locality capability outside start')
                require('activity_version' in record and record.get('rep_bytes_enabled') is True
                        and 'rep_breakdown_version' in record, 'REP locality requires activity and REP breakdown')
            elif key in SAMPLE_FIELDS:
                require(record.get('event') in ('end', 'exec_attempt'), SAMPLE_FIELDS[key] + ' outside terminal')
        elif key in TEXT_FIELDS:
            require(type(value) is str, 'invalid string field')
        elif key in BOOL_FIELDS:
            require(type(value) is bool, 'invalid boolean field')
        elif key == 'result':
            require(type(value) is int and -(1 << 63) <= value < (1 << 63),
                    'invalid signed integer field')
    if 'cpu_policy_version' in record or 'cpu_policy' in record:
        require(record.get('event') == 'start', 'CPU policy outside start')
        cpu_policy(record)
    if 'cpuid_profile_version' in record or 'cpuid_profile' in record:
        require(record.get('event') == 'start', 'CPUID profile outside start')
        cpuid_profile(record)
    if 'feature' in record:
        require(record.get('event') == 'cpu_feature_violation', 'CPU feature outside violation')
    if 'vector' in record:
        require(record.get('event') == 'integrity_violation', 'integrity vector outside violation')
    if 'latency_bound_version' in record:
        require(record.get('event') == 'start', 'latency bound capability outside start')
    if 'latency_bound_x16' in record:
        require(record.get('event') in ('end', 'exec_attempt'), 'latency bound outside terminal')
    if 'memory_operand_bytes_version' in record:
        require(record.get('event') == 'start', 'memory operand bytes capability outside start')
        require('latency_bound_version' in record, 'memory operand bytes require latency bound')
    if 'memory_operand_bytes' in record:
        require(record.get('event') in ('end', 'exec_attempt'), 'memory operand bytes outside terminal')


def cpu_policy(record):
    if 'cpu_policy_version' not in record and 'cpu_policy' not in record:
        return ''
    require(uint(record.get('cpu_policy_version'), 'cpu_policy_version') == 1,
            'unsupported CPU policy version')
    policy = record.get('cpu_policy')
    require(type(policy) is str and policy in ('avx', 'simd', 'avx,simd'), 'invalid CPU policy')
    return policy


def cpuid_profile(record):
    # Fixed virtual-CPU identity receipt; absent means host CPUID was visible.
    if 'cpuid_profile_version' not in record and 'cpuid_profile' not in record:
        return ''
    require(uint(record.get('cpuid_profile_version'), 'cpuid_profile_version') == 1,
            'unsupported CPUID profile version')
    profile = record.get('cpuid_profile')
    require(type(profile) is str and profile in ('x86-64-v1', 'x86-64-v2'), 'invalid CPUID profile')
    return profile


def parse_records(process, data):
    require(type(data) is bytes and 0 < len(data) <= MAX_FILE_BYTES, 'report size outside bound')
    require(data.endswith(b'\n'), 'incomplete or growing report')
    lines = data[:-1].split(b'\n')
    require(0 < len(lines) <= MAX_EVENTS, 'event count exceeded')
    records = []
    for line in lines:
        require(0 < len(line) < MAX_LINE_BYTES and b'\r' not in line,
                'event size or line ending outside contract')
        # Reject containers before json.loads can recurse. Structural bytes in
        # JSON strings (including escaped quotes/backslashes) are data only.
        quoted = escaped = False
        objects = 0
        for byte in line:
            if quoted:
                if escaped:
                    escaped = False
                elif byte == 92:
                    escaped = True
                elif byte == 34:
                    quoted = False
            elif byte == 34:
                quoted = True
            elif byte == 91:
                raise Invalid('nested JSON value')
            elif byte == 123:
                objects += 1
                require(objects == 1, 'nested JSON value')
        record = json.loads(line.decode('utf-8'), object_pairs_hook=unique_object,
                            parse_int=parse_integer,
                            parse_constant=lambda _: (_ for _ in ()).throw(Invalid('nonfinite JSON')))
        validate_field_types(record)
        require(record.get('pid') == process, 'record pid mismatch')
        records.append(record)
    return records


def load_records(directory):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    root = os.open(directory, flags)
    try:
        with os.scandir(root) as entries:
            names = sorted(entry.name for entry in itertools.islice(entries, MAX_PROCESSES + 1))
        require(0 < len(names) <= MAX_PROCESSES, 'process file count outside bound')
        streams = {}
        total = 0
        for name in names:
            match = re.fullmatch(r'process-([1-9][0-9]*)\.jsonl', name)
            require(match is not None, 'unexpected report entry')
            process = int(match[1]); require(pid(process), 'invalid filename pid')
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=root)
            try:
                st = os.fstat(fd)
                require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'unsafe report file')
                require(0 < st.st_size <= MAX_FILE_BYTES, 'report size outside bound')
                total += st.st_size; require(total <= MAX_TOTAL_BYTES, 'total report size exceeded')
                data = b''
                while len(data) <= MAX_FILE_BYTES:
                    part = os.read(fd, min(65536, MAX_FILE_BYTES + 1 - len(data)))
                    if not part:
                        break
                    data += part
                require(len(data) == st.st_size and data.endswith(b'\n'), 'incomplete or growing report')
                after = os.fstat(fd)
                require((after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink) ==
                        (st.st_size, st.st_mtime_ns, st.st_ctime_ns, 1), 'report changed during collection')
            finally:
                os.close(fd)
            records = parse_records(process, data)
            streams[process] = records
        return streams
    finally:
        os.close(root)


def validate_rep_locality(summary):
    if 'rep_locality' in summary:
        counts = summary['rep_locality']
        for kind in ('movs', 'stos'):
            require(counts[kind + '_stream_bytes'] <= counts[kind + '_wide_bytes']
                    <= summary['rep_breakdown'][kind + '_bytes'], 'invalid REP locality counts')


def sample_fields(group, version):
    if version is None:
        return ()
    return ACTIVITY_FIELDS if group == 'activity' and version == 1 else SAMPLES[group]


def terminal(record, is_exec, rep_enabled, rep_breakdown_version, latency_bound_version=None,
             operand_bytes_enabled=False, samples=None):
    samples = samples or {}
    values = {key: uint(record.get(key), key) for key in FIELDS}
    require(record.get('valid') is True and record.get('accounting_error') is False,
            'invalid terminal accounting')
    started = uint(record.get('threads_started'), 'threads_started')
    ended = uint(record.get('threads_finished'), 'threads_finished')
    require(started > 0 and started == ended and record.get('threads_complete') is True,
            'incomplete threads')
    require(values['instructions'] > 0, 'zero work')
    require(record.get('quality') == ('signals_observed' if values['signals_observed'] else 'uninterrupted'),
            'signal quality mismatch')
    require(values['rep_bytes'] == 0 or values['rep_entries'] > 0, 'REP bytes without REP entries')
    if not rep_enabled:
        require(values['rep_bytes'] == values['rep_entries'] == values['unsupported_rep_entries'] == 0,
                'REP counters without REP mode')
    code = uint(record.get('app_exit_code'), 'app_exit_code', 255)
    if not is_exec:
        require(record.get('app_exit_seen') is True, 'missing application exit')
    result = {**values, 'threads': started, 'exit_code': None if is_exec else code}
    require(all((field in record) == (rep_breakdown_version is not None)
                for field in REP_BREAKDOWN_RAW_FIELDS),
            'REP breakdown capability mismatch')
    if rep_breakdown_version is not None:
        breakdown = {'version': rep_breakdown_version,
                     **{field: uint(record['rep_' + field], 'rep_' + field)
                        for field in REP_BREAKDOWN_FIELDS}}
        for kind in ('movs', 'stos'):
            require(breakdown[kind + '_bytes'] == 0 or breakdown[kind + '_entries'] > 0,
                    'REP kind bytes without entries')
        for unit in ('bytes', 'entries'):
            movs, stos = breakdown['movs_' + unit], breakdown['stos_' + unit]
            require(movs <= U64_MAX - stos, 'REP breakdown partition overflow')
            require(movs + stos == values['rep_' + unit], 'REP breakdown partition mismatch')
        result['rep_breakdown'] = breakdown
    require(('latency_bound_x16' in record) == (latency_bound_version is not None),
            'latency bound capability mismatch')
    if latency_bound_version is not None:
        bound = uint(record['latency_bound_x16'], 'latency_bound_x16')
        # Every charged block keeps at least its 4-wide issue cost (4/16 cycle
        # per instruction), including after a proportional replay rollback.
        require(values['instructions'] <= U64_MAX // 4 and bound >= 4 * values['instructions'],
                'latency bound below issue cost')
        result['latency_bound'] = {'version': latency_bound_version, 'cycles_x16': bound}
    require(('memory_operand_bytes' in record) == operand_bytes_enabled,
            'memory operand bytes capability mismatch')
    if operand_bytes_enabled:
        require(values['signals_observed'] == 0, 'memory operand bytes interrupted by signal')
        result['memory_operand_bytes'] = {
            'version': 1, 'bytes': uint(record['memory_operand_bytes'], 'memory_operand_bytes')}
    for group, known in SAMPLES.items():
        version = samples.get(group)
        keys = sample_fields(group, version)
        require(all(((group + '_' + field) in record) == (field in keys) for field in known),
                group + ' capability mismatch')
        if keys:
            result[group] = {'version': version,
                             **{k: uint(record[group + '_' + k], group + '_' + k) for k in keys}}
    if 'locality' in samples:
        locality = result['locality']
        for kind in ('serial', 'parallel'):
            require(locality[kind + '_far'] <= locality[kind + '_pairs'], 'locality far exceeds pairs')
    if 'activity' in samples:
        activity = result['activity']
        blocks = activity['blocks']
        require(activity.get('periodic_changes', 0) <= activity['changes'] <= activity['branch_pairs'] <= blocks and
                activity['regions'] <= activity['addresses'] <= blocks and
                activity.get('write_evictions', 0) <= blocks - activity['addresses'] and
                activity.get('overlapped_divides', 0) <= activity['divides'] and
                activity.get('bounded_hops', 0) <= min(blocks, result['locality']['serial_far']) and
                max(activity['divides'], activity['indirect']) <= 3 * blocks and
                activity['excess_x4'] <= 127 * blocks and
                max(activity['pressure_x128'], activity.get('load_delay_x4', 0)) <= 2048 * blocks,
                'invalid activity counts')
    validate_rep_locality(result)
    return result


def empty_samples(groups):
    return {k: {'version': version, **dict.fromkeys(sample_fields(k, version), 0)}
            for k, version in groups.items()}


def add_latency_bound(total, values):
    require(total['cycles_x16'] <= U64_MAX - values['cycles_x16'], 'latency bound aggregate overflow')
    total['cycles_x16'] += values['cycles_x16']


def empty_rep_breakdown():
    return {'version': 1, **{field: 0 for field in REP_BREAKDOWN_FIELDS}}


def add_rep_breakdown(total, values):
    for field in REP_BREAKDOWN_FIELDS:
        require(total[field] <= U64_MAX - values[field], 'REP breakdown aggregate overflow')
        total[field] += values[field]


def aggregate(streams, root_pid):
    require(pid(root_pid) and root_pid in streams, 'root PID absent')
    require(0 < len(streams) <= MAX_PROCESSES, 'process count exceeded')
    # Validate all policy announcements before an early violation returns an
    # unavailable result: a violating stream must not hide mixed policies.
    policy = None
    cpuid = None
    protected = None
    for records in streams.values():
        for record in records:
            validate_field_types(record)
            if record.get('event') == 'start':
                current = 'meter_protection_version' in record
                require(protected is None or protected == current, 'mixed meter protection')
                protected = current
                current = cpu_policy(record)
                require(policy is None or policy == current, 'mixed CPU policies')
                policy = current
                current = cpuid_profile(record)
                require(cpuid is None or cpuid == current, 'mixed CPUID profiles')
                cpuid = current
    policy = policy or ''
    cpuid = cpuid or ''
    segments = set(); processes = {}; spawn_edges = {}; rep_mode = None
    rep_breakdown_version = None; breakdown_mode_set = False
    latency_bound_version = None; latency_mode_set = False
    total_breakdown = empty_rep_breakdown()
    total_latency = {'version': 1, 'cycles_x16': 0}
    operand_bytes_enabled = None
    total_operand_bytes = 0
    samples = None
    sample_totals = {}
    total = {field: 0 for field in FIELDS}; images = 0; all_segments = []
    for process, records in streams.items():
        require(pid(process) and 0 < len(records) <= MAX_EVENTS, 'invalid process stream')
        state = None; pending_exec = None; ended = False; first = None; summaries = []
        sequence = 0
        for record in records:
            validate_field_types(record)
            require(type(record.get('schema')) is int and record['schema'] == 1 and
                    type(record.get('client_version')) is int and record['client_version'] == 1 and
                    record.get('authority') == 'diagnostic_only' and
                    record.get('metric') == 'bb_entry_app_instructions', 'record version/metric mismatch')
            require(type(record.get('pid')) is int and record['pid'] == process, 'PID mismatch')
            event = record.get('event'); segment = record.get('segment')
            require(type(segment) is str and re.fullmatch(str(process) + r'-[0-9]+', segment), 'invalid segment ID')
            if event == 'start':
                require(not ended and segment not in segments, 'duplicate segment or reused PID')
                require(type(record.get('seq')) is int and record['seq'] == 1, 'start sequence must be one')
                mode = record.get('rep_bytes_enabled')
                require(type(mode) is bool and record.get('sdk_version') == '11.3.0', 'start metadata mismatch')
                if rep_mode is None: rep_mode = mode
                require(rep_mode == mode, 'mixed REP modes')
                version = record.get('rep_breakdown_version')
                if not breakdown_mode_set:
                    rep_breakdown_version = version; breakdown_mode_set = True
                require(rep_breakdown_version == version, 'mixed REP breakdown capabilities')
                version = record.get('latency_bound_version')
                if not latency_mode_set:
                    latency_bound_version = version; latency_mode_set = True
                require(latency_bound_version == version, 'mixed latency bound capabilities')
                operand_bytes = 'memory_operand_bytes_version' in record
                require(operand_bytes_enabled is None or operand_bytes_enabled == operand_bytes,
                        'mixed memory operand bytes capabilities')
                operand_bytes_enabled = operand_bytes
                current = {k: record[k + '_version'] for k in SAMPLES if k + '_version' in record}
                if samples is None:
                    samples = current
                    sample_totals = empty_samples(samples)
                for group in SAMPLES:
                    require(current.get(group) == samples.get(group), 'mixed ' + group + ' capabilities')
                origin = record.get('origin'); parent = record.get('parent_pid'); parent_segment = record.get('parent_segment')
                if state is None:
                    first = record
                    if process == root_pid:
                        require(origin == 'initial' and type(parent) is int and parent == 0 and parent_segment == '', 'invalid root origin')
                    else:
                        require(origin == 'fork' and pid(parent) and type(parent_segment) is str, 'unlinked process origin')
                else:
                    require(pending_exec is not None, 'exec image without checkpoint')
                    require(origin == 'initial' and type(parent) is int and parent == 0 and parent_segment == '', 'invalid exec origin')
                    summaries.append((state, terminal(pending_exec, True, rep_mode, rep_breakdown_version,
                                                      latency_bound_version, operand_bytes_enabled,
                                                      samples)))
                state = segment; segments.add(segment); sequence = 1; pending_exec = None
                continue
            require(state is not None and not ended and segment == state, 'event outside live segment')
            sequence += 1
            require(type(record.get('seq')) is int and record['seq'] == sequence, 'event sequence gap or duplicate')
            if event == 'cpu_feature_violation':
                feature = record.get('feature')
                require(feature in ('avx', 'simd') and feature in policy.split(','),
                        'CPU violation outside requested policy')
                raise Invalid('disallowed CPU feature: ' + feature)
            elif event == 'spawn':
                child = record.get('child_pid')
                require(pid(child) and child != process and child not in spawn_edges, 'duplicate/invalid child edge')
                require(record.get('supported') is True, 'unsupported process creation')
                require(type(record.get('syscall')) is int and record['syscall'] in (56, 57, 58, 435), 'invalid spawn syscall')
                spawn_edges[child] = (process, state)
            elif event == 'exec_attempt':
                require(pending_exec is None, 'concurrent or missing exec result')
                pending_exec = record
            elif event == 'exec_failed':
                require(pending_exec is not None and type(record.get('result')) is int and record['result'] < 0,
                        'invalid failed exec')
                require(record.get('syscall') in (59, 322), 'invalid exec syscall')
                pending_exec = None
            elif event == 'end':
                require(pending_exec is None, 'exec outcome missing')
                summaries.append((state, terminal(record, False, rep_mode, rep_breakdown_version,
                                                  latency_bound_version, operand_bytes_enabled,
                                                  samples)))
                ended = True
            else:
                raise Invalid('unsupported or interrupted lifecycle event')
        require(ended and first is not None, 'process has no completed final image')
        process_totals = {field: 0 for field in FIELDS}
        process_breakdown = empty_rep_breakdown()
        process_latency = {'version': 1, 'cycles_x16': 0}
        process_operand_bytes = 0
        process_samples = empty_samples(samples)
        for segment, values in summaries:
            images += 1
            for field in FIELDS:
                require(total[field] <= U64_MAX - values[field], 'tree counter overflow')
                total[field] += values[field]; process_totals[field] += values[field]
            if rep_breakdown_version is not None:
                add_rep_breakdown(total_breakdown, values['rep_breakdown'])
                add_rep_breakdown(process_breakdown, values['rep_breakdown'])
            if latency_bound_version is not None:
                add_latency_bound(total_latency, values['latency_bound'])
                add_latency_bound(process_latency, values['latency_bound'])
            if operand_bytes_enabled:
                count = values['memory_operand_bytes']['bytes']
                require(total_operand_bytes <= U64_MAX - count, 'memory operand bytes aggregate overflow')
                total_operand_bytes += count
                process_operand_bytes += count
            for group, version in samples.items():
                for field in sample_fields(group, version):
                    count = values[group][field]
                    require(sample_totals[group][field] <= U64_MAX - count, 'tree counter overflow')
                    sample_totals[group][field] += count
                    process_samples[group][field] += count
            all_segments.append({'pid': process, 'segment': segment, **values})
        processes[process] = {'pid': process, 'parent_pid': first['parent_pid'],
            'parent_segment': first['parent_segment'], 'images': len(summaries),
            'exit_code': summaries[-1][1]['exit_code'], **process_totals}
        if rep_breakdown_version is not None:
            processes[process]['rep_breakdown'] = process_breakdown
        if latency_bound_version is not None:
            processes[process]['latency_bound'] = process_latency
        if operand_bytes_enabled:
            processes[process]['memory_operand_bytes'] = {'version': 1, 'bytes': process_operand_bytes}
        processes[process].update(process_samples)
        validate_rep_locality(processes[process])
    require(set(spawn_edges) == set(processes) - {root_pid}, 'missing or unannounced child process')
    for child, (parent, parent_segment) in spawn_edges.items():
        require(parent in processes and processes[child]['parent_pid'] == parent and
                processes[child]['parent_segment'] == parent_segment, 'child lineage mismatch')
    # All nodes must be reachable from the root; reject disconnected cycles.
    visited = {root_pid}
    for _ in processes:
        visited |= {child for child, (parent, _) in spawn_edges.items() if parent in visited}
    require(visited == set(processes), 'disconnected process graph')
    result = {'schema': 1, 'authority': 'diagnostic_only', 'metric': 'bb_entry_app_instructions',
            'integrity_verified': False, 'measurement_contract': measurement_contract(),
            'scope': 'process_tree_user_code', 'valid': True, 'complete': True,
            'root_pid': root_pid, 'process_count': len(processes), 'image_count': images,
            'rep_bytes_enabled': rep_mode, 'quality': 'signals_observed' if total['signals_observed'] else 'uninterrupted',
            'rep_telemetry_status': ('disabled' if not rep_mode else
                                     'partial' if total['unsupported_rep_entries'] else 'movs_stos_only'),
            **total, 'processes': [processes[p] for p in sorted(processes)], 'segments': all_segments,
            'limits': {'max_processes': MAX_PROCESSES, 'max_file_bytes': MAX_FILE_BYTES,
                       'max_total_bytes': MAX_TOTAL_BYTES, 'max_events_per_process': MAX_EVENTS}}
    if rep_breakdown_version is not None:
        result['rep_breakdown'] = total_breakdown
    if latency_bound_version is not None:
        result['latency_bound'] = total_latency
    if operand_bytes_enabled:
        result['memory_operand_bytes'] = {'version': 1, 'bytes': total_operand_bytes}
    result.update(sample_totals)
    validate_rep_locality(result)
    if protected:
        result['meter_protection'] = {'version': 1}
    if policy:
        result['disallowed_cpu_features'] = policy.split(',')
    if cpuid:
        result['cpuid_profile'] = cpuid
    return result


def collect(directory, root_pid):
    try:
        return aggregate(load_records(directory), root_pid)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError) as error:
        return {'schema': 1, 'authority': 'diagnostic_only', 'metric': 'bb_entry_app_instructions',
                'integrity_verified': False, 'measurement_contract': measurement_contract(),
                'rep_telemetry_status': 'unavailable',
                'scope': 'process_tree_user_code', 'valid': False, 'complete': False,
                'root_pid': root_pid, 'reason': str(error)[:300]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dir', required=True, type=Path)
    parser.add_argument('--root-pid', required=True, type=int)
    args = parser.parse_args()
    result = collect(args.dir, args.root_pid)
    print(json.dumps(result, allow_nan=False))
    return 0 if result['valid'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
