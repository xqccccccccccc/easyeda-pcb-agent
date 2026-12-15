import json, tempfile, unittest, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pcb_release_check import check_release

class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name)
        intent={'project':'T','version':'RevA','components':{'U1':{'pins':{'1':'GND','2':'VCC'}}},'manufacturing':{'board_width_mm':30,'board_height_mm':25}}
        (self.base/'design_intent.json').write_text(json.dumps(intent),encoding='utf-8')
        comps={'U1':{'pins':{'1':'GND','2':'VCC'}}}
        audits={
          'schematic':{'version':'RevA','components':comps,'erc':{'state':'completed','errors':[],'warnings':[]}},
          'pcb':{'version':'RevA','components':comps,'copper_connectivity':{'method':'eda_drc_and_copper_graph','unconnected':0,'shorts':0,'tracks':2},'mechanical':{'width_mm':30,'height_mm':25,'outline_closed':True}},
          'drc':{'version':'RevA','state':'completed','totalCount':0,'failedItems':0,'violations':[]}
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

if __name__=='__main__': unittest.main()
