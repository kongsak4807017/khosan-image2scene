import copy
import unittest
from pipeline import weave_r11_resume as gate

class CloseoutEvidence(unittest.TestCase):
    def evidence(self):
        digest='a'*64
        views=lambda labels:[{'label':x,'technical_pass':True,'repeat_identical':True} for x in labels]
        cages=['Balcony.curved_deck','Roof.back_gable_negative','Roof.back_gable_positive','Roof.front_gable_negative','Roof.front_gable_positive']+[f'SpiralStair.tread_{i:02}' for i in range(1,17)]
        native={'html_sha256':digest,'technical_pass':True,'js_errors':[],'gl_error':0,
                'native_streams_identical':True,'fibre_all_views_pass':True,'cage_all_views_pass':True,'caps_all_views_pass':True,
                'curve_views':[{'part':p,'technical_pass':True,'views':views(['middle','start_cap','end_cap'])} for p in gate.EXPECTED_SWEEPS],
                'cage_views':[{'part':p,'technical_pass':True,'views':views(['front','back','top'])} for p in cages]}
        hardware={'html_sha256':digest,'technical_pass':True,'renderer':'ANGLE Intel Graphics Direct3D11',
                  'timing_model':'requestAnimationFrame','viewport':[1920,1080],'samples_per_run':600,'repeats':3,
                  'runs':[{'repeat':r,'quality':q,'technical_pass':True,'hidden_frames':0,'gl_error':0,
                           'disjoint_events':0,'dropped_queries':0,'unexpected_extra_draws':0,'gpu_timer_available':False,
                           'intervals_raw_ms':[16.7]*600,'cpu_raw_ms':[5.]*600,'gpu_raw_ms':[]}
                          for r in range(3) for q in ['full','low','adaptive']]}
        return {'status':'BUILD_COMPLETED_NATIVE_QA_PENDING'},native,hardware,digest
    def test_complete_technical_evidence_does_not_fabricate_owner_approval(self):
        i,n,h,d=self.evidence();result=gate.closeout_status(i,n,h,candidate_sha=d)
        self.assertEqual(result['engineering_status'],'TECHNICAL_QA_COMPLETE_OWNER_REVIEW_REQUIRED')
        self.assertFalse(result['production_approved']);self.assertFalse(result['auto_publish'])
        self.assertEqual(result['gates']['human_art_approval'],'NOT_REVIEWED')
    def test_missing_one_cage_cannot_close_surface(self):
        i,n,h,d=self.evidence();n['cage_views'].pop()
        result=gate.closeout_status(i,n,h,candidate_sha=d)
        self.assertEqual(result['engineering_status'],'INCOMPLETE')
    def test_hardware_pass_boolean_without_all_runs_is_insufficient(self):
        i,n,h,d=self.evidence();h['runs']=[]
        self.assertEqual(gate.closeout_status(i,n,h,candidate_sha=d)['gates']['hardware_playback'],'BLOCKED')
    def test_slow_raw_samples_cannot_hide_behind_a_pass_flag(self):
        i,n,h,d=self.evidence();h['runs'][0]['intervals_raw_ms']=[80.]*600
        self.assertEqual(gate.closeout_status(i,n,h,candidate_sha=d)['gates']['hardware_playback'],'BLOCKED')

if __name__=='__main__':unittest.main()
