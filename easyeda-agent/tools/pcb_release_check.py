#!/usr/bin/env python3
"""Evidence-based PCB prototype release gate.

Consumes normalized EDA audit JSON plus design intent. It deliberately rejects
missing evidence instead of treating absent fields as success.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from typing import Any

OK_STATES = {'completed', 'success', 'passed', 'pass'}
GERBER_EXTENSIONS = ('GTL', 'GBL', 'GTS', 'GBS', 'GTO', 'GKO', 'DRL')

def load_json(path: Path) -> Any:
    with path.open('r', encoding='utf-8') as f:
        return json.load(f)

def nonempty_file(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0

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
