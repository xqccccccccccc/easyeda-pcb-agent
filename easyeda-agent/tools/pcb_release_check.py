#!/usr/bin/env python3
"""Evidence-based PCB prototype release gate.

Consumes normalized EDA audit JSON plus design intent. It deliberately rejects
missing evidence instead of treating absent fields as success.
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
from typing import Any

OK_STATES = {'completed', 'success', 'passed', 'pass'}
GERBER_EXTENSIONS = ('GTL', 'GBL', 'GTS', 'GBS', 'GTO', 'GKO', 'DRL')

def load_json(path: Path) -> Any:
    with path.open('r', encoding='utf-8') as f:
        return json.load(f)

def nonempty_file(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0

def canonical_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)

def check_artifact_hash(base: Path, rel: Any, expected: Any, label: str, errors: list[str]) -> str | None:
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute() or '..' in Path(rel).parts:
        errors.append(f'{label}: invalid relative artifact path')
        return None
    path = (base / rel).resolve()
    try:
        path.relative_to(base)
    except ValueError:
        errors.append(f'{label}: artifact escapes delivery directory')
        return None
    if not nonempty_file(path):
        errors.append(f'{label}: missing or empty artifact {rel}')
        return None
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if not isinstance(expected, str) or expected.lower() != actual:
        errors.append(f'{label}: SHA256 mismatch')
    return actual

def check_firmware(base: Path, intent: dict, audits: dict, errors: list[str], metrics: dict) -> None:
    spec = intent.get('firmware')
    fw = audits.get('firmware')
    if not isinstance(spec, dict):
        if 'firmware' in intent:
            errors.append('firmware specification must be an object')
        if fw is not None:
            errors.append('firmware audit requires design_intent.firmware')
        return
    required = spec.get('required')
    if not isinstance(required, bool):
        errors.append('firmware.required must be true or false')
        return
    if required and fw is None:
        errors.append('firmware audit is required')
        return
    if fw is None:
        return
    if not required:
        errors.append('firmware audit is unexpected when firmware is not required')
        return
    if str(fw.get('state', '')).lower() not in OK_STATES:
        errors.append('firmware audit not complete: '+str(fw.get('state')))
    build = fw.get('build', {})
    if str(build.get('state', '')).lower() not in OK_STATES or build.get('errors') != []:
        errors.append('firmware build did not pass cleanly')
    tests = fw.get('tests', {})
    if str(tests.get('state', '')).lower() not in OK_STATES:
        errors.append('firmware tests did not pass')
    if type(tests.get('failed')) is not int or type(tests.get('total')) is not int or tests['failed'] != 0 or tests['total'] <= 0:
        errors.append('firmware tests require total>0 and failed=0')
    for name, field in (('gpio_netlist', 'differences'), ('interface_timing', 'violations'), ('safe_startup', 'violations')):
        check = fw.get('checks', {}).get(name, {})
        if str(check.get('state', '')).lower() not in OK_STATES or check.get(field) != []:
            errors.append(f'firmware check failed or missing: {name}')
    artifact_metrics = {}
    for kind, path_key, hash_key in (
        ('source', 'source_artifact', 'source_sha256'),
        ('binary', 'binary_artifact', 'binary_sha256'),
    ):
        expected = spec.get(hash_key)
        actual = check_artifact_hash(base, spec.get(path_key), expected, f'firmware {kind}', errors)
        if fw.get(hash_key) != expected:
            errors.append(f'firmware audit {hash_key} does not match design intent')
        artifact_metrics[kind] = {'path': spec.get(path_key), 'sha256': actual}
    metrics['firmware'] = {'tests': tests, 'artifacts': artifact_metrics}

def check_high_voltage(base: Path, intent: dict, audits: dict, errors: list[str], metrics: dict) -> None:
    safety = intent.get('safety', {})
    spec = safety.get('high_voltage') if isinstance(safety, dict) else None
    audit = audits.get('high_voltage')
    if not isinstance(spec, dict):
        errors.append('safety.high_voltage applicability and project basis are required')
        if audit is not None:
            errors.append('high-voltage audit requires safety.high_voltage')
        return
    applicable = spec.get('applicable')
    if not isinstance(applicable, bool):
        errors.append('safety.high_voltage.applicable must be true or false')
        return
    if not isinstance(spec.get('reason'), str) or not spec['reason'].strip():
        errors.append('safety.high_voltage.reason must explain the project-specific applicability')
    if not applicable:
        if audit is not None:
            errors.append('high-voltage audit is unexpected when the profile is not applicable')
        metrics['high_voltage'] = {'applicable': False, 'status': 'NOT_APPLICABLE'}
        return
    if audit is None:
        errors.append('high-voltage audit is required')
    geometry_spec = spec.get('geometry', {})
    if not isinstance(geometry_spec, dict):
        errors.append('safety.high_voltage.geometry must contain path and SHA256')
        return
    geometry_hash = check_artifact_hash(base, geometry_spec.get('path'), geometry_spec.get('sha256'), 'high-voltage geometry', errors)
    if geometry_hash is None:
        return
    source_hash = check_artifact_hash(base, geometry_spec.get('source_path'), geometry_spec.get('source_sha256'), 'high-voltage final PCB source', errors)
    if source_hash is None:
        return
    try:
        geometry = load_json(base / geometry_spec['path'])
        from hv_geometry_check import build_high_voltage_audit
        expected = build_high_voltage_audit(intent, geometry, geometry_hash)
    except Exception as exc:
        errors.append(f'high-voltage independent recomputation failed: {exc}')
        return
    if audit is not None:
        try:
            identical = canonical_json(audit) == canonical_json(expected)
        except (TypeError, ValueError):
            identical = False
        if not identical:
            errors.append('high-voltage audit does not match independent recomputation')
    if expected.get('status') != 'PASS':
        errors.append(f"high-voltage verification status={expected.get('status')} violations={len(expected.get('violations', []))} errors={len(expected.get('errors', []))}")
    metrics['high_voltage'] = {
        'applicable': True,
        'status': expected.get('status'),
        'summary': expected.get('summary', {}),
        'ruleset': expected.get('ruleset', {}),
        'rules_sha256': expected.get('rules_sha256'),
        'geometry_sha256': geometry_hash,
        'source_pcb_sha256': source_hash,
    }

def compare_pinmaps(expected: dict, actual: dict, label: str, errors: list[str]) -> dict:
    stats = {'expected_components': len(expected), 'actual_components': len(actual), 'expected_pins': 0, 'actual_pins': 0}
    for des, comp in expected.items():
        exp_pins = comp.get('pins', {})
        stats['expected_pins'] += len(exp_pins)
        if des not in actual:
            errors.append(f'{label}: missing component {des}')
            continue
        act_pins = actual[des].get('pins', {})
        stats['actual_pins'] += len(act_pins)
        for pin, net in exp_pins.items():
            if pin not in act_pins:
                errors.append(f'{label}: missing pin {des}.{pin}')
            elif act_pins[pin] != net:
                errors.append(f'{label}: {des}.{pin} expected {net}, got {act_pins[pin]}')
        for pin in sorted(set(act_pins) - set(exp_pins)):
            errors.append(f'{label}: unexpected pin {des}.{pin}={act_pins[pin]}')
    for des in sorted(set(actual) - set(expected)):
        stats['actual_pins'] += len(actual[des].get('pins', {}))
        errors.append(f'{label}: unexpected component {des}')
    return stats

def check_release(manifest_path: Path) -> dict:
    manifest_path = manifest_path.resolve()
    base = manifest_path.parent
    m = load_json(manifest_path)
    errors: list[str] = []
    warnings: list[str] = []
    metrics: dict[str, Any] = {}
    version = m.get('version')
    if not m.get('project') or not version:
        errors.append('manifest: project and version are required')

    required_docs = m.get('required_docs', [])
    for rel in required_docs:
        if not nonempty_file(base / rel):
            errors.append(f'missing or empty required document: {rel}')
    intent_path = base / m.get('design_intent', 'design_intent.json')
    if not nonempty_file(intent_path):
        errors.append('missing design intent')
        return finish(m, errors, warnings, metrics)
    intent = load_json(intent_path)
    if not intent.get('project') or intent.get('project') != m.get('project'):
        errors.append(f"project mismatch: design_intent={intent.get('project')} manifest={m.get('project')}")
    if intent.get('version') != version:
        errors.append(f'version mismatch: design_intent={intent.get("version")} manifest={version}')
    expected = intent.get('components', {})
    if not expected:
        errors.append('design intent has no components')

    audits = {}
    for name, rel in m.get('audits', {}).items():
        p = base / rel
        if not nonempty_file(p):
            errors.append(f'missing or empty audit {name}: {rel}')
            continue
        try:
            audits[name] = load_json(p)
        except Exception as exc:
            errors.append(f'invalid audit {name}: {exc}')
    for name, data in audits.items():
        if data.get('project') != m.get('project'):
            errors.append(f"project mismatch: {name}={data.get('project')} manifest={m.get('project')}")
        if data.get('version') != version:
            errors.append(f'version mismatch: {name}={data.get("version")} manifest={version}')

    sch = audits.get('schematic')
    if sch:
        metrics['schematic'] = compare_pinmaps(expected, sch.get('components', {}), 'schematic', errors)
        erc = sch.get('erc', {})
        if str(erc.get('state', '')).lower() not in OK_STATES:
            errors.append(f'ERC not complete: {erc.get("state")}')
        if erc.get('errors'):
            errors.append(f'ERC errors: {len(erc["errors"])}')
        if erc.get('warnings'):
            warnings.append(f'ERC warnings require documented review: {len(erc["warnings"])}')
    else:
        errors.append('schematic audit is required')

    pcb = audits.get('pcb')
    if pcb:
        metrics['pcb'] = compare_pinmaps(expected, pcb.get('components', {}), 'pcb pads', errors)
        conn = pcb.get('copper_connectivity', {})
        if conn.get('method') not in ('eda_copper_graph', 'eda_drc_and_copper_graph'):
            errors.append('copper connectivity method is missing or not independent of PAD_NET labels')
        for field in ('unconnected', 'shorts'):
            if conn.get(field) != 0:
                errors.append(f'copper connectivity {field}={conn.get(field)} (required 0)')
        if not isinstance(conn.get('tracks'), int) or conn.get('tracks', 0) <= 0:
            errors.append(f'copper track count invalid: {conn.get("tracks")}')
        metrics['copper'] = conn
        mech = pcb.get('mechanical', {})
        target = intent.get('manufacturing', {})
        for key, target_key in (('width_mm','board_width_mm'),('height_mm','board_height_mm')):
            if key not in mech:
                errors.append(f'mechanical {key} missing')
            elif target_key in target and abs(float(mech[key]) - float(target[target_key])) > 0.15:
                errors.append(f'board {key}={mech[key]} target={target[target_key]}')
        if mech.get('outline_closed') is not True:
            errors.append('board outline is not proven closed')
    else:
        errors.append('pcb audit is required')

    drc = audits.get('drc')
    if drc:
        if str(drc.get('state', '')).lower() not in OK_STATES:
            errors.append(f'DRC not complete: {drc.get("state")}')
        if drc.get('totalCount') != 0:
            errors.append(f'DRC totalCount={drc.get("totalCount")} (required 0)')
        if drc.get('failedItems') != 0:
            errors.append(f'DRC failedItems={drc.get("failedItems")} (required 0)')
        if drc.get('violations') != []:
            errors.append(f'DRC violations={len(drc.get("violations", []))}')
    else:
        errors.append('DRC audit is required')

    check_high_voltage(base, intent, audits, errors, metrics)
    check_firmware(base, intent, audits, errors, metrics)

    gerber_dir = base / m.get('gerber_dir', 'gerber')
    found = set()
    if gerber_dir.is_dir():
        for p in gerber_dir.iterdir():
            if p.is_file() and p.stat().st_size > 16:
                found.add(p.suffix.upper().lstrip('.'))
    for ext in GERBER_EXTENSIONS:
        if ext not in found:
            errors.append(f'missing or empty Gerber/drill layer: {ext}')
    metrics['gerber_extensions'] = sorted(found)
    for rel in m.get('required_artifacts', []):
        if not nonempty_file(base / rel):
            errors.append(f'missing or empty required artifact: {rel}')
    return finish(m, errors, warnings, metrics)

def finish(m: dict, errors: list[str], warnings: list[str], metrics: dict) -> dict:
    return {
        'project': m.get('project'), 'version': m.get('version'),
        'status': 'READY_FOR_PROTOTYPE' if not errors else 'UNVERIFIED_DRAFT',
        'passed': not errors, 'errors': errors, 'warnings': warnings, 'metrics': metrics,
        'physical_test': 'NOT_EXECUTED'
    }

def write_reports(report: dict, out_base: Path) -> None:
    out_base.mkdir(parents=True, exist_ok=True)
    (out_base / 'release_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    lines = [f'# PCB 放行检查：{report["project"]} {report["version"]}', '', f'状态：**{report["status"]}**', '', f'实物测试：{report["physical_test"]}', '', '## 阻塞项', '']
    lines += [f'- {x}' for x in report['errors']] or ['- 无']
    lines += ['', '## 警告', ''] + ([f'- {x}' for x in report['warnings']] or ['- 无'])
    (out_base / 'release_report.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('manifest', type=Path)
    ap.add_argument('--output', type=Path)
    args = ap.parse_args()
    try:
        report = check_release(args.manifest)
    except Exception as exc:
        print(f'CHECKER ERROR: {exc}', file=sys.stderr)
        return 2
    out = args.output or args.manifest.resolve().parent / 'verification'
    write_reports(report, out)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['passed'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
