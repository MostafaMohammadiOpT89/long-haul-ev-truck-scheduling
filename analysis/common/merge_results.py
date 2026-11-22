"""Validate and consolidate a supplemental export without counting reruns twice.

Run: python -m analysis.common.merge_results --apply
Without --apply, write and validate a proposed merge under .tmp only.
"""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile, ZIP_DEFLATED

import pandas as pd

from analysis.common.paper_results import (
    ROOT, SOURCE, JSON_SOURCE, CONFIGURATION_KEY, load_summary, normalize_summary, require, sha,
)
from analysis.common.schedules import DETAILS, validate_details

# Only provenance, runtime measurements and the redundant requested horizon may
# differ for a rerun. The actual horizon, all scientific outcomes and schedules
# must agree. In particular, no solver parameter is silently ignored.
RERUN_METADATA = {
    'paper_cohort', 'source_run', 'source_file', 'policy_label', 'job_job_id', 'job_t_sync_hours',
    'computation_time_seconds', 'computation_time', 'job_wall_seconds', 'solver_wall_seconds',
    '_cluster_host', '_cluster_job_file', '_cluster_job_id', '_cluster_runid', '_run_id',
}


def read_records(path):
    return {r['summary_row_index']: r for r in map(json.loads, path.open(encoding='utf-8-sig'))}


def configuration_key(row):
    return tuple(None if pd.isna(row[key]) else row[key] for key in CONFIGURATION_KEY)


def source_key(row):
    return (row['source_run'], int(row['job_job_id']))


def assert_same_rerun(first, second, first_detail, second_detail):
    columns = [key for key in first.index if key not in RERUN_METADATA]
    pd.testing.assert_series_equal(first[columns], second[columns], check_names=False,
                                   check_dtype=False, check_exact=False, atol=1e-9, rtol=1e-12)
    for key in ['activity_timeline', 'decision_log']:
        require(first_detail.get(key) == second_detail.get(key), f'Rerun has a different {key}')
    results = [{k: v for k, v in r['result'].items() if k not in RERUN_METADATA}
               for r in [first_detail, second_detail]]
    require(set(results[0]) == set(results[1]), 'Rerun raw-result fields differ')
    for key, value in results[0].items():
        other = results[1][key]
        # JSON/CSV exports can differ in the last floating-point digit when
        # aggregating identical events. Never round timelines or decisions.
        equal = (math.isclose(value, other, abs_tol=1e-9, rel_tol=1e-12)
                 if isinstance(value, (int, float)) and isinstance(other, (int, float))
                 else json.dumps(value, sort_keys=True) == json.dumps(other, sort_keys=True))
        require(equal, f'Rerun raw result differs: {key}')


def merge(summary_extra, details_extra, apply=False):
    original = pd.read_csv(SOURCE)
    incoming = pd.read_csv(summary_extra)
    require(set(original.columns) == set(incoming.columns), 'Export columns differ; review schema before merging')
    normalized = [load_summary(), normalize_summary(incoming, allow_duplicate_configurations=True)]
    # This validates the original and every incoming observation, including ones
    # that will be deduplicated, before modifying authoritative files.
    validate_details(normalized[0], DETAILS)
    validate_details(normalized[1], details_extra)
    raw_details = [read_records(DETAILS), read_records(details_extra)]
    rows, records, seen_jobs, seen_configs = [], [], {}, {}
    duplicate_jobs, duplicate_configurations = 0, []
    for dataset, frame in enumerate([original, incoming]):
        for index, row in frame.iterrows():
            detail = raw_details[dataset][index]
            job = source_key(row)
            config = configuration_key(normalized[dataset].loc[index])
            if job in seen_jobs:
                prior = seen_jobs[job]
                pd.testing.assert_series_equal(rows[prior], row, check_names=False, check_dtype=False,
                                               check_exact=False, atol=1e-9, rtol=1e-12)
                clean = lambda record: {k: v for k, v in record.items() if k != 'summary_row_index'}
                require(json.dumps(clean(records[prior]), sort_keys=True) == json.dumps(clean(detail), sort_keys=True),
                        f'Repeated job has different details: {job}')
                duplicate_jobs += 1
                continue
            if config in seen_configs:
                prior = seen_configs[config]
                assert_same_rerun(rows[prior], row, records[prior], detail)
                duplicate_configurations.append(dict(retained_job=source_key(rows[prior]),
                    duplicate_job=job, instance_id=row.instance_id,
                    reason='Identical scientific results, timeline and decisions; runtime/provenance differ.'))
                continue
            record = deepcopy(detail)
            record['summary_row_index'] = len(rows)
            seen_jobs[job] = seen_configs[config] = len(rows)
            rows.append(row)
            records.append(record)

    staged = ROOT / '.tmp/merged-paper-inputs'
    staged.mkdir(parents=True, exist_ok=True)
    merged = pd.DataFrame(rows, columns=original.columns).reset_index(drop=True)
    merged.to_csv(staged / 'results.csv', index=False)
    now = datetime.now(timezone.utc).isoformat()
    payload = dict(created_at=now, description='Canonical paper results, including compatible supplemental runs; one observation per configuration.',
                   n_rows=len(merged), merge_provenance='merge_provenance.json',
                   rows=merged.astype(object).where(pd.notna(merged), None).to_dict('records'))
    (staged / 'results.json').write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    with (staged / 'details.jsonl').open('w', encoding='utf-8') as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
    checked = load_summary(staged / 'results.csv', staged / 'results.json')
    validate_details(checked, staged / 'details.jsonl')

    sources = {'original/results.csv': SOURCE, 'original/results.json': JSON_SOURCE,
               'original/details.jsonl': DETAILS, 'supplement/results_extra.csv': summary_extra,
               'supplement/details_extra.jsonl': details_extra}
    manifest = dict(merged_at=now, original_records=len(original), incoming_records=len(incoming),
                    repeated_source_jobs=duplicate_jobs, equivalent_reruns=len(duplicate_configurations),
                    added_configurations=len(merged)-len(original), merged_records=len(merged),
                    inputs={name: dict(path=str(path.relative_to(ROOT)), sha256=sha(path)) for name,path in sources.items()},
                    equivalent_rerun_provenance=duplicate_configurations,
                    outputs={name: sha(staged / name) for name in ['results.csv','results.json','details.jsonl']})
    if apply:
        archive_dir = SOURCE.parent / 'source_exports'
        archive_dir.mkdir(exist_ok=True)
        archive = archive_dir / ('before_merge_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.zip')
        require(not archive.exists(), 'An import archive with this timestamp already exists')
        with ZipFile(archive, 'x', ZIP_DEFLATED) as bundle:
            for name,path in sources.items():
                bundle.write(path, name)
        with ZipFile(archive) as bundle:
            require(bundle.testzip() is None, 'Source archive failed its integrity check')
            for name,path in sources.items():
                require(bundle.read(name) == path.read_bytes(), f'Archive did not preserve {name}')
        manifest['source_archive'] = str(archive.relative_to(ROOT))
        for name in ['results.csv','results.json','details.jsonl']:
            copyfile(staged / name, SOURCE.parent / name)
            require(sha(SOURCE.parent / name) == manifest['outputs'][name], f'Installation failed for {name}')
        (SOURCE.parent / 'merge_provenance.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        # Exact import bytes are safely archived; leave only the canonical export
        # at the active input paths. These are explicit files, not recursive deletes.
        for path in [summary_extra, details_extra]:
            require(path.resolve().parent == SOURCE.parent.resolve(), 'Supplement outside the input folder')
            path.unlink()
    (staged / 'merge_provenance.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: manifest[k] for k in ['original_records','incoming_records','repeated_source_jobs',
                     'equivalent_reruns','added_configurations','merged_records']}, indent=2))
    print('Installed canonical export.' if apply else f'Validated proposed export: {staged}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    merge(SOURCE.parent / 'results_extra.csv', SOURCE.parent / 'details_extra.jsonl', apply=args.apply)
