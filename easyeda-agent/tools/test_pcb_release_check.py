import hashlib, json, tempfile, unittest, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pcb_release_check import check_release
from hv_geometry_check import build_high_voltage_audit
from test_hv_geometry_check import make_intent as make_hv_intent, make_geometry as make_hv_geometry

class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name)
        intent={'project':'T','version':'RevA','components':{'U1':{'pins':{'1':'GND','2':'VCC'}}},'manufacturing':{'board_width_mm':30,'board_height_mm':25},'safety':{'high_voltage':{'applicable':False,'reason':'Synthetic low-energy fixture with no hazardous-voltage network'}}}
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        comps={'U1':{'pins':{'1':'GND','2':'VCC'}}}
        audits={
          'schematic':{'project':'T','version':'RevA','components':comps,'erc':{'state':'completed','errors':[],'warnings':[]}},
          'pcb':{'project':'T','version':'RevA','components':comps,'copper_connectivity':{'method':'eda_drc_and_copper_graph','unconnected':0,'shorts':0,'tracks':2},'mechanical':{'width_mm':30,'height_mm':25,'outline_closed':True}},
          'drc':{'project':'T','version':'RevA','state':'completed','totalCount':0,'failedItems':0,'violations':[]}
        }
        (self.base/'verification').mkdir()
        for name,data in audits.items(): (self.base/'verification'/f'{name}.json').write_text(json.dumps(data),encoding='utf-8')
        (self.base/'gerber').mkdir()
        for ext in ('GTL','GBL','GTS','GBS','GTO','GKO','DRL'): (self.base/'gerber'/f'x.{ext}').write_text('dummy manufacturing data\n',encoding='utf-8')
        self.manifest={'project':'T','version':'RevA','design_intent':'design_intent.json','audits':{k:f'verification/{k}.json' for k in audits},'gerber_dir':'gerber'}
        self.write_manifest(self.manifest)
    def tearDown(self): self.tmp.cleanup()
    def write_manifest(self,m): (self.base/'release_manifest.json').write_text(json.dumps(m),encoding='utf-8')
    def audit(self,name,data): (self.base/'verification'/f'{name}.json').write_text(json.dumps(data),encoding='utf-8')
    def add_firmware(self):
        fw_dir=self.base/'firmware'; fw_dir.mkdir()
        (fw_dir/'source.zip').write_bytes(b'firmware source evidence')
        (fw_dir/'firmware.bin').write_bytes(b'firmware binary evidence')
        source_hash=hashlib.sha256((fw_dir/'source.zip').read_bytes()).hexdigest()
        binary_hash=hashlib.sha256((fw_dir/'firmware.bin').read_bytes()).hexdigest()
        intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8'))
        intent['firmware']={'required':True,'source_artifact':'firmware/source.zip','binary_artifact':'firmware/firmware.bin','source_sha256':source_hash,'binary_sha256':binary_hash}
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        audit={'project':'T','version':'RevA','state':'completed','source_sha256':source_hash,'binary_sha256':binary_hash,'build':{'state':'passed','errors':[]},'tests':{'state':'passed','total':3,'failed':0},'checks':{'gpio_netlist':{'state':'passed','differences':[]},'interface_timing':{'state':'passed','violations':[]},'safe_startup':{'state':'passed','violations':[]}}}
        self.audit('firmware',audit)
        self.manifest['audits']['firmware']='verification/firmware.json'; self.write_manifest(self.manifest)
        return audit
    def add_high_voltage(self,clearance=2,creepage=2):
        template=make_hv_intent(clearance,creepage)
        geometry=make_hv_geometry()
        source_rel='verification/final_pcb.epcb2'
        (self.base/source_rel).write_bytes(b'synthetic final PCB source')
        source_hash=hashlib.sha256((self.base/source_rel).read_bytes()).hexdigest()
        geometry['source_path']=source_rel; geometry['source_sha256']=source_hash
        geometry_rel='verification/hv_geometry.json'
        (self.base/geometry_rel).write_text(json.dumps(geometry),encoding='utf-8')
        geometry_hash=hashlib.sha256((self.base/geometry_rel).read_bytes()).hexdigest()
        intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8'))
        intent['components']=template['components']
        spec=template['safety']['high_voltage']
        spec['geometry']={'path':geometry_rel,'sha256':geometry_hash,'source_path':source_rel,'source_sha256':source_hash}
        intent['safety']={'high_voltage':spec}
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        for name in ('schematic','pcb'):
            path=self.base/'verification'/f'{name}.json'
            data=json.loads(path.read_text(encoding='utf-8')); data['components']=template['components']
            path.write_text(json.dumps(data),encoding='utf-8')
        audit=build_high_voltage_audit(intent,geometry,geometry_hash)
        self.audit('high_voltage',audit)
        self.manifest['audits']['high_voltage']='verification/high_voltage.json'; self.write_manifest(self.manifest)
        return audit
    def test_valid_release(self): self.assertTrue(check_release(self.base/'release_manifest.json')['passed'])
    def test_failed_state_cannot_pass(self):
        self.audit('drc',{'version':'RevA','state':'failed','totalCount':0,'failedItems':0,'violations':[]})
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_total_count_cannot_pass(self):
        self.audit('drc',{'version':'RevA','state':'completed','totalCount':90,'failedItems':0,'violations':[]})
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_missing_pcb_pin_cannot_pass(self):
        self.audit('pcb',{'version':'RevA','components':{'U1':{'pins':{'1':'GND'}}},'copper_connectivity':{'method':'eda_copper_graph','unconnected':0,'shorts':0,'tracks':2},'mechanical':{'width_mm':30,'height_mm':25,'outline_closed':True}})
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_pad_labels_without_copper_evidence_cannot_pass(self):
        self.audit('pcb',{'version':'RevA','components':{'U1':{'pins':{'1':'GND','2':'VCC'}}},'copper_connectivity':{'unconnected':0,'shorts':0,'tracks':2},'mechanical':{'width_mm':30,'height_mm':25,'outline_closed':True}})
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_version_mismatch_cannot_pass(self):
        m=dict(self.manifest); m['version']='RevB'; self.write_manifest(m)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_project_mismatch_cannot_pass(self):
        intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8')); intent['project']='OTHER_PROJECT'
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_audit_project_mismatch_cannot_pass(self):
        audit=self.add_high_voltage(); audit['project']='OTHER_PROJECT'; self.audit('high_voltage',audit)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_high_voltage_intent_project_mismatch_cannot_pass(self):
        self.add_high_voltage()
        intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8')); intent['project']='OTHER_PROJECT'
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_valid_firmware_release(self):
        self.add_firmware()
        self.assertTrue(check_release(self.base/'release_manifest.json')['passed'])
    def test_required_firmware_audit_missing_cannot_pass(self):
        self.add_firmware(); del self.manifest['audits']['firmware']; self.write_manifest(self.manifest)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_failed_firmware_test_cannot_pass(self):
        audit=self.add_firmware(); audit['tests']['failed']=1; self.audit('firmware',audit)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_firmware_binary_hash_mismatch_cannot_pass(self):
        self.add_firmware(); (self.base/'firmware'/'firmware.bin').write_bytes(b'changed binary')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_firmware_gpio_difference_cannot_pass(self):
        audit=self.add_firmware(); audit['checks']['gpio_netlist']['differences']=['PA0']; self.audit('firmware',audit)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_malformed_firmware_required_cannot_pass(self):
        for value in ('true', 1, None):
            with self.subTest(value=value):
                intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8')); intent['firmware']={'required':value}
                (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
                self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_firmware_boolean_test_counts_cannot_pass(self):
        audit=self.add_firmware(); audit['tests']['total']=True; audit['tests']['failed']=False; self.audit('firmware',audit)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_non_dict_firmware_spec_cannot_pass(self):
        for value in ('true', [], None):
            with self.subTest(value=value):
                intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8')); intent['firmware']=value
                (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
                self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_valid_high_voltage_release(self):
        audit=self.add_high_voltage(); self.assertEqual('PASS',audit['status'],audit['errors'])
        self.assertTrue(check_release(self.base/'release_manifest.json')['passed'])
    def test_valid_combined_high_voltage_and_firmware_release(self):
        self.add_firmware(); audit=self.add_high_voltage(); self.assertEqual('PASS',audit['status'],audit['errors'])
        self.assertTrue(check_release(self.base/'release_manifest.json')['passed'])
    def test_missing_safety_profile_cannot_pass(self):
        intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8')); del intent['safety']
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_not_applicable_profile_requires_reason(self):
        intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8')); intent['safety']['high_voltage']['reason']=''
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_required_high_voltage_audit_missing_cannot_pass(self):
        self.add_high_voltage(); del self.manifest['audits']['high_voltage']; self.write_manifest(self.manifest)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_high_voltage_failure_blocks_despite_zero_drc(self):
        audit=self.add_high_voltage(clearance=20); self.assertEqual('FAIL',audit['status'])
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_high_voltage_audit_tampering_cannot_pass(self):
        audit=self.add_high_voltage(); audit['results'][0]['clearance']['actual_mm']=999; self.audit('high_voltage',audit)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_high_voltage_geometry_hash_mismatch_cannot_pass(self):
        self.add_high_voltage(); (self.base/'verification'/'hv_geometry.json').write_text('{}',encoding='utf-8')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_high_voltage_rule_change_invalidates_audit(self):
        self.add_high_voltage()
        intent=json.loads((self.base/'design_intent.json').read_text(encoding='utf-8'))
        intent['safety']['high_voltage']['nets']['A']['basis']='changed project fault analysis'
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_high_voltage_bool_int_tampering_cannot_pass(self):
        audit=self.add_high_voltage(); audit['classification']['complete']=1; audit['summary']['clearance_failures']=False; self.audit('high_voltage',audit)
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])
    def test_high_voltage_final_source_hash_mismatch_cannot_pass(self):
        self.add_high_voltage(); (self.base/'verification'/'final_pcb.epcb2').write_bytes(b'changed final PCB')
        self.assertFalse(check_release(self.base/'release_manifest.json')['passed'])

if __name__=='__main__': unittest.main()
