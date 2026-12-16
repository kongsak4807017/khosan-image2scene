"""Acceptance guards independent of live GPU and subjective art review."""
import importlib.util
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from khosan import scene_verify as verify
from khosan.core import digest, write_json

class SceneEvaluationTests(unittest.TestCase):
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec('khosan.scene_verify'))
        from khosan import scene_verify
        return scene_verify

    def test_matching_counts_are_not_enough_when_part_identity_changes(self):
        v=self.api()
        parts=[{'id':'Seat.top','owner':'Seat','object_pick':1,'part_pick':2,'material':'timber','slot':1,'collision':True}]
        runtime={'source_sha256':'a'*64,'parts':[{'id':'Other.top','owner':'Seat','object_pick':1,'part_pick':2,'material':'timber','material_slot':1,'collision':True,'triangles':12}]}
        self.assertTrue(v.identity_issues(parts,runtime,'a'*64))
        runtime['parts'][0]['id']='Seat.top'
        self.assertEqual(v.identity_issues(parts,runtime,'a'*64),[])
        runtime['parts'][0]['collision']=False
        self.assertTrue(v.identity_issues(parts,runtime,'a'*64))

    def test_pixel_control_requires_visible_target_changes(self):
        v=self.api()
        import numpy as np
        a=np.zeros((20,20,3),dtype=np.uint8);b=a.copy()
        mask=np.zeros((20,20,3),dtype=np.uint8);mask[3:10,3:10]=[0,0,2]
        b[15:19,15:19]=255
        r=v.pixel_control(a,b,mask,{2})
        self.assertEqual(r['target_changed_pixels'],0)
        b[5:9,5:9]=255
        self.assertEqual(v.pixel_control(a,b,mask,{2})['target_changed_pixels'],16)

    def test_missing_image_cannot_pass_native_evidence(self):
        v=self.api()
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises((ValueError,FileNotFoundError)):
                v.load_report(Path(d))

    def test_unknown_and_duplicate_runtime_parts_rejected(self):
        v=self.api();p={'id':'Seat.top','owner':'Seat','object_pick':1,'part_pick':2,'material':'timber','slot':1,'collision':True}
        r={**p,'material_slot':1,'triangles':2};r.pop('slot')
        self.assertTrue(v.identity_issues([p],{'source_sha256':'a'*64,'parts':[r,r]},'a'*64))

class NativeReplayTests(unittest.TestCase):
    """Exercise the replay reader with real PNGs, isolating only the HTML build."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name)
        (self.stage/'qa').mkdir()
        proof = {'source_sha256':'a'*64, 'html_sha256':'b'*64}
        bound = patch('khosan.scene_build.verify_inputs', return_value=proof)
        bound.start()
        self.addCleanup(bound.stop)
        write_json(self.stage/'scene_receipt.json', proof)
        objects = {'subject':{'role':'primary','object_pick':1}, 'floor':{'role':'ground','object_pick':2}}
        parts = [dict(id=name+'.box', owner=name, object_pick=i, part_pick=i+2,
                      material='wood', slot=13, collision=True, shape={'type':'box'})
                 for i,name in enumerate(objects,1)]
        cameras = [dict(name='pose_'+str(i), eye_cm=[0,-distance,100],
                        target_cm=[0,0,100], fov_deg=45) for i,distance in enumerate((200,300))]
        write_json(self.stage/'source.json', {'objects':objects,'cameras':cameras})
        write_json(self.stage/'compiled.json', {'parts':parts,'objects':objects,'source_sha256':'a'*64})
        native = [{k:v for k,v in part.items() if k not in ('slot','shape')} for part in parts]
        for row in native:
            row.update(material_slot=13, triangles=36)
        info = dict(facade=dict(parts=native,source_sha256='a'*64),
                    diagnostics=dict(activeRound=8,activePose=1,sceneReady=True,camera=[0,1,2,0,0,45]),
                    vertices=144,indices=216,finite=True,indices_valid=True,gl_error=0,
                    vertex_sha256='c'*64,index_sha256='d'*64,renderer='test-renderer')
        self.report = dict(schema='khosan.scene-native-qa/1', candidate_sha256='b'*64,source_sha256='a'*64,
            receipt_sha256=digest((self.stage/'scene_receipt.json').read_bytes()),
            probe_sha256_lf=digest(Path(verify.__file__).read_bytes().replace(b'\r\n',b'\n')),
            bridge_sha256=digest(verify.BRIDGE.encode()),system='test',python='3.12.0',
            browser_channel='chromium',browser_version='100',renderer='test-renderer',
            render_backend='SWIFTSHADER_SOFTWARE_REQUESTED',views=[],artifacts={},js_errors=[],
            console_errors=[],blocked_requests=[],issues=[],technical_pass=True,runtime=info,
            production_approved=False,human_art_approval='NOT_REVIEWED',hardware_performance_verified=False,
            scope='STATIC_NATIVE_SCENE_ENGINEERING_NOT_SEVEN_GATE_PRODUCTION_APPROVAL',
            gates=dict(Source='VERIFIED_SOURCE_BOUND',Shape='VERIFIED_NATIVE_ID_AND_MULTI_VIEW',
                       Surface='CAPTURED_REQUIRES_ART_REVIEW',Motion='N/A_STATIC',
                       Interaction='N/A_STATIC_NO_INTERACTION',Performance='NOT_BENCHMARKED',
                       Revision='VERIFIED_IMMUTABLE_INPUTS',Art='NOT_REVIEWED'),
            status='TECHNICAL_SCENE_PASS_ART_REVIEW_REQUIRED',repeat_identical=True,
            visible_object_pixels={'subject':480000,'floor':480000})
        beauty=Image.new('RGB',(800,600),'black')
        beauty.paste('white',(0,0,400,600))
        self.capture('repeat_00',beauty)
        for i in range(2):
            self.capture(f'view_{i:02}',beauty)
            for kind,code in [('object',1),('part',3)]:
                mask=Image.new('RGB',(800,600),(0,0,code))
                mask.paste((0,0,code+1),(400,0,800,600))
                self.capture(f'{kind}_{i:02}',mask)
            self.report['views'].append(dict(pose=i,name=cameras[i]['name'],camera=[0,1,2+i,0,0,45],
                beauty=f'qa/view_{i:02}.png',object_mask=f'qa/object_{i:02}.png',part_mask=f'qa/part_{i:02}.png',
                visible_object_pixels={'subject':240000,'floor':240000},foreground_pixels=480000,rgb_std=127.5))

    def capture(self, stem, image):
        name='qa/'+stem+'.png'
        path=self.stage/name
        if isinstance(image,bytes):
            path.write_bytes(image)
        else:
            image.save(path)
        self.report['artifacts'][name]=digest(path.read_bytes())

    def replay(self,report):
        (self.stage/'qa/report.json').write_text(json.dumps(report),encoding='utf8')
        return verify.load_report(self.stage)

    def test_complete_native_replay(self):
        self.assertIs(self.replay(self.report)['technical_pass'],True)

    def test_success_requires_typed_runtime_identity_and_review_limits(self):
        for path,value in [
            (('technical_pass',),'FAIL'),(('technical_pass',),1),(('views',0),None),
            (('runtime',),None),(('runtime','finite'),1),(('runtime','indices_valid'),False),
            (('runtime','vertex_sha256'),'bad'),(('runtime','indices'),3),(('runtime','gl_error'),False),
            (('runtime','facade','parts',0,'collision'),1),(('runtime','facade','parts',0,'triangles'),0),
            (('runtime','facade','source_sha256'),'b'*64),(('runtime','facade','parts'),[]),
            (('source_sha256',),'0'*64),(('runtime','diagnostics','activeRound'),7),
            (('views',1,'pose'),0),(('views',1,'camera',0),1),(('views',1,'camera',3),True),
            (('views',0,'beauty'),'qa/view_01.png'),(('views',1,'foreground_pixels'),1000),
            (('views',0,'visible_object_pixels','floor'),42),(('views',0,'rgb_std'),23),
            (('visible_object_pixels','subject'),20),(('repeat_identical',),1),
            (('human_art_approval',),'APPROVED'),(('gates','Art'),'APPROVED'),
            (('production_approved',),0),(('hardware_performance_verified',),True)]:
            report=copy.deepcopy(self.report)
            node=report
            for key in path[:-1]:
                node=node[key]
            node[path[-1]]=value
            with self.subTest(path=path,value=value),self.assertRaises(ValueError):
                self.replay(report)
        for field in ('runtime','repeat_identical','visible_object_pixels','issues','renderer','views','js_errors'):
            report=copy.deepcopy(self.report)
            del report[field]
            with self.subTest(missing=field),self.assertRaises(ValueError):
                self.replay(report)

    def test_rehashed_empty_wrong_size_and_false_repeat_fail(self):
        for stem,image in [('repeat_00',Image.new('RGB',(800,600),'black')),
                           ('repeat_00',Image.new('RGB',(8,6))),('repeat_00',b'')]:
            self.capture(stem,image)
            with self.subTest(image=image),self.assertRaises(ValueError):
                self.replay(self.report)

    def test_part_mask_must_match_owner_at_each_pixel(self):
        self.capture('part_01',Image.new('RGB',(800,600),(0,0,3)))
        with self.assertRaises(ValueError):
            self.replay(self.report)

    def test_invisible_rgb_values_cannot_supply_native_evidence(self):
        image=Image.new('RGBA',(800,600),(0,0,0,0))
        image.paste((255,255,255,0),(0,0,400,600))
        self.capture('view_01',image)
        with self.assertRaises(ValueError):
            self.replay(self.report)

    def test_synthetic_triangle_counts_cannot_preserve_identity(self):
        parts=self.report['runtime']['facade']['parts']
        parts[0]['triangles']+=1
        parts[1]['triangles']-=1
        with self.assertRaises(ValueError):
            self.replay(self.report)

    def test_ground_only_view_fails_even_with_consistent_counts(self):
        for kind,code in [('object',2),('part',4)]:
            self.capture(kind+'_01',Image.new('RGB',(800,600),(0,0,code)))
        self.report['views'][1]['visible_object_pixels']={'subject':0,'floor':480000}
        self.report['visible_object_pixels']={'subject':240000,'floor':720000}
        with self.assertRaises(ValueError):
            self.replay(self.report)

if __name__=='__main__':unittest.main()
