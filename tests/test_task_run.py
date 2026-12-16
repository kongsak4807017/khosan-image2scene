"""Stable task CLI hooks and fail-closed result/patch helpers."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from khosan import evidence, scene_build, starter, task_run, verify
from khosan.core import ROOT, digest, read_json
from khosan.task_contract import load_task
from movie2scene.weave_facade import load_object_plan
from movie2scene.weave_context_v2 import digest as context_digest

TASK = 'benchmarks/tasks/reproduce_existing.json'

class TaskRunTests(unittest.TestCase):
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec('khosan.task_run'))
        from khosan import task_run
        return task_run

    def test_missing_result_is_not_success(self):
        t=self.api()
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises((ValueError,FileNotFoundError)):
                t.verify_result(Path(d))

    def test_patch_is_copy_only_and_no_extra_scope(self):
        t=self.api()
        from khosan.task_contract import material_only_diff
        source={'materials':{'timber':{'albedo_linear':[.2,.1,.1],'roughness':.5,'metallic':0}},'cameras':[1],'objects':{'Seat':{}}}
        before=copy.deepcopy(source)
        change={'name':'timber','values':{'albedo_linear':[.1,.2,.3]}}
        result=t.patch_data(source,change)
        self.assertEqual(source,before)
        self.assertTrue(material_only_diff(source,result,change)['passed'])
        with self.assertRaises(ValueError):t.patch_data(source,{'name':'bad','values':{'roughness':.5}})

    def test_noop_patch_rejected(self):
        t=self.api()
        with self.assertRaises(ValueError):
            t.patch_data({'materials':{'timber':{'roughness':.5}}},{'name':'timber','values':{'roughness':.5}})

    def test_reproduction_enforces_the_compiled_training_plan(self):
        task = load_task(Path(TASK))
        with patch.object(task_run,'_starter_report',return_value={'technical_pass':True}):
            self.assertIs(task_run.evaluate(task,ROOT)['passed'],True)
            for key,value in [('required_objects',['Absent']),('min_parts',200),
                              ('min_sweeps',11),('min_profile_slabs',22)]:
                candidate=copy.deepcopy(task)
                candidate['requirements'][key]=value
                with self.subTest(key=key):
                    self.assertIs(task_run.evaluate(candidate,ROOT)['passed'],False)


class AttemptReplayTests(unittest.TestCase):
    """Real runner, commands, event chain, compiled task and ZIP. No live GPU required."""
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.stage=self.root/'workspace/runs/trial'
        for name in (*task_run.EVALUATOR_FILES, starter.PLAN, TASK):
            path=self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes((ROOT/name).read_bytes())
        self.task_sha=digest((self.root/TASK).read_bytes().replace(b'\r\n',b'\n'))
        for mock in (patch.object(task_run,'git_revision',return_value={'commit':'d'*40,'branch':'test','dirty':False}),
                     patch('khosan.starter.build',return_value={}),
                     patch('khosan.verify.verify',return_value={'technical_pass':True}),
                     patch.object(task_run,'_starter_report',return_value={'technical_pass':True})):
            mock.start()
            self.addCleanup(mock.stop)
        result=task_run.run_task(TASK,'workspace/runs/trial',root=self.root)
        self.assertIs(result['technical_pass'],True,result)
        self.result=read_json(self.stage/'task_result.json')

    def check(self):
        return task_run.verify_result(self.stage,self.root,expected_task_sha=self.task_sha)

    def repack(self):
        # A consistent fresh ZIP must not excuse incoherent records.
        archive=self.stage/'evidence.zip'
        archive.unlink()
        names=[p.relative_to(self.stage).as_posix() for p in self.stage.rglob('*') if p.is_file()]
        evidence.pack(self.stage,names,archive,kind='engineering-task-attempt')

    def test_complete_attempt_and_trusted_task_binding(self):
        self.assertIs(self.check()['technical_pass'],True)
        with self.assertRaises(ValueError):
            task_run.verify_result(self.stage,self.root,expected_task_sha='0'*64)

    def test_incomplete_or_contradictory_results_fail_even_when_repacked(self):
        for field,value in [('technical_pass','False'),('within_time_budget',1),('within_time_budget',False),
                            ('status','FAILED_ATTEMPT_PRESERVED'),('art_review','APPROVED'),
                            ('elapsed_seconds',True),('elapsed_seconds',-1),('elapsed_seconds',1200.1),
                            ('task_id','other'),('kind','material_only'),('revision',{}),
                            ('candidate_manifest','unexpected.json'),('commands',[]),('evaluator_sources_lf',{})]:
            result=dict(self.result,**{field:value})
            (self.stage/'task_result.json').write_text(json.dumps(result),encoding='utf8')
            self.repack()
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                self.check()

    def test_operation_order_exit_codes_and_timing_are_checked(self):
        for key,value in [('exit_code',False),('exit_code',2),('elapsed_seconds',-1),
                          ('elapsed_seconds',500),('stdout',None),('operation','candidate-build')]:
            result=copy.deepcopy(self.result)
            result['commands'][0][key]=value
            (self.stage/'task_result.json').write_text(json.dumps(result),encoding='utf8')
            self.repack()
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                self.check()
        for commands in (self.result['commands'][::-1],self.result['commands'][:-1]):
            (self.stage/'task_result.json').write_text(json.dumps(dict(self.result,commands=commands)),encoding='utf8')
            self.repack()
            with self.assertRaises(ValueError):
                self.check()

    def test_nonfinite_overflow_and_false_boolean_acceptance_are_rejected(self):
        for token in ('1e400','0'):
            result=copy.deepcopy(self.result)
            result['elapsed_seconds']='REPLACE'
            (self.stage/'task_result.json').write_text(json.dumps(result).replace('"REPLACE"',token),encoding='utf8')
            self.repack()
            with self.subTest(token=token),self.assertRaises(ValueError):
                self.check()
        self.result['acceptance']['passed']=1
        (self.stage/'task_result.json').write_text(json.dumps(self.result),encoding='utf8')
        self.repack()
        with self.assertRaises(ValueError):
            self.check()

    def test_runner_events_must_be_complete_and_match_result(self):
        folder=self.stage/'events'
        last=folder/'000002.json'
        last.unlink()
        self.repack()
        with self.assertRaises(ValueError):
            self.check()
        for kind,actor,success in [('finish','agent',1),('finish','observer',True),('note','agent',True)]:
            evidence.append_event(folder,kind,actor,{'success':success})
            self.repack()
            with self.subTest(kind=kind,actor=actor),self.assertRaises(ValueError):
                self.check()
            last.unlink()

    def test_missing_corrupt_and_unrelated_archives_do_not_verify(self):
        archive=self.stage/'evidence.zip'
        archive.unlink()
        with self.assertRaises((ValueError,FileNotFoundError)):
            self.check()
        archive.write_bytes(b'not a zip')
        with self.assertRaises(ValueError):
            self.check()
        archive.unlink()
        evidence.pack(self.stage,['task.json'],archive,kind='engineering-task-attempt')
        with self.assertRaises(ValueError):
            self.check()

    def test_disk_and_archive_must_match_byte_for_byte(self):
        path=self.stage/'task_result.json'
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(ValueError):
            self.check()

    def test_original_task_and_live_evaluator_are_required(self):
        for name in (TASK,'khosan/scene_verify.py'):
            path=self.root/name
            original=path.read_bytes()
            path.write_bytes(original+b' ')
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.check()
            path.write_bytes(original)

    def test_incomplete_ab_source_dependencies_cannot_pass(self):
        for name in ('pipeline/weave_cpp_fibre_baker.py','pipeline/weave_cpp_backend.py'):
            path=self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes((ROOT/name).read_bytes()+b' ')
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.check()
            path.write_bytes((ROOT/name).read_bytes())


class StarterReportTests(unittest.TestCase):
    """Real starter build with synthetic QA states and PNGs. No browser rendering."""
    run_path='workspace/runs/test reproduction/candidate'

    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.checkout=Path(tmp.name).resolve()
        for name in set(starter.SOURCE_FILES).union(scene_build.SOURCE_FILES,task_run.EVALUATOR_FILES):
            dest=cls.checkout/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/name,dest)
        subprocess.run([sys.executable,'-B','-m','khosan','demo','--run',cls.run_path],
                       cwd=cls.checkout,check=True,stdout=subprocess.DEVNULL,timeout=120)

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        shutil.copytree(self.checkout,self.root,dirs_exist_ok=True)
        self.stage=self.root/self.run_path
        (self.stage/'qa').mkdir()
        self.proof=read_json(self.stage/'starter_receipt.json')
        source=load_object_plan(self.root/starter.PLAN)
        src=(self.stage/'base/facade.weave.json').read_bytes()
        roots=(self.stage/'roots.bin').read_bytes()
        material=dict(ready=True,errors=[],draw_gl_errors=[],initial_renderer_gl_errors=[],
                      native_master_export=False,source_weave_hash=context_digest(source),
                      runtime_weave_hash=digest(src),human_approval='NOT_REVIEWED',hardware_gpu_verified=False)
        baseline=dict(vertices=200,indices=300,vertex_sha256='a'*64,index_sha256='b'*64,
                      ownership_sha256='c'*64,renderer='test',gl_error=0,materials=material)
        final=dict(baseline,curves=dict(source_parts=10,cage_rims=1,triplanar_cages=1,
                                        provenance=context_digest(source),human_art_review='NOT_REVIEWED',
                                        camera_projected_photo_plane=False,packed_native_stream_modified=False),
                   fibres=dict(visibleRoots=1,shadowErrors=[],shadowCasting=True,sourceRootSHA=digest(roots),
                               sourceGeometryModified=False,sourceCollidersModified=False,productionApproved=False))
        deltas=dict(motion=1,loop=0,no_cast=1,no_receive=1,no_pbr=1,no_fibres=1)
        self.report=dict(schema='khosan.starter-native-qa/1',technical_pass=True,
            probe_sha256=digest((ROOT/'khosan/verify.py').read_bytes()),bridge_sha256=digest(verify.BRIDGE.encode()),
            candidate_sha256=self.proof['html_sha256'],browser_channel='chromium',browser_version='100',python='3.12',system='test',
            js_errors=[],console_errors=[],blocked_network=[],artifacts={},production_approved=False,owner_scene=False,
            hardware_performance_verified=False,human_art_approval='NOT_REVIEWED',
            scope='TRAINING_STARTER_SMOKE_NOT_SEVEN_GATE_ART_ACCEPTANCE',renderer='test',
            render_backend='SOFTWARE_SWIFTSHADER_REQUESTED',native_streams_identical=True,loop_identical=True,
            changed_pixels_gt8=deltas,baseline=baseline,candidate=final,status='PASS_PORTABLE_NATIVE_SMOKE_NOT_ART_APPROVAL',
            views=[dict(pose=i,rgb_std=127.5,nonblank=True) for i in range(6)])
        self.image=Image.new('RGB',(800,600),'black')
        self.image.paste('white',(0,0,400,600))
        for name in ('baseline_0','full',*deltas,*(f'view_{i}' for i in range(6))):
            img=self.image.copy()
            if deltas.get(name):
                img.putpixel((0,0),(0,0,0))
            self.capture(name,img)

    def capture(self,name,image):
        path=self.stage/'qa'/(name+'.png')
        image.save(path)
        self.report['artifacts']['qa/'+name+'.png']=digest(path.read_bytes())

    def replay(self,report):
        (self.stage/'starter_receipt.json').write_text(json.dumps(self.proof),encoding='utf8')
        (self.stage/'qa/report.json').write_text(json.dumps(report),encoding='utf8')
        return task_run._starter_report(self.stage,self.root)

    def substitute(self,name,raw):
        (self.stage/name).write_bytes(raw)
        self.proof['artifacts'][name]=digest(raw)
        if name=='facade.html':
            self.proof['html_sha256']=self.report['candidate_sha256']=digest(raw)

    def test_rejects_rehashed_config_only_pages_with_matching_synthetic_qa(self):
        for name in ('facade.html','base/facade_local_pbr.html'):
            with (self.stage/name).open(encoding='utf8') as page:
                config=next(line for line in page if line.startswith('const SCENE_CFG = '))
            self.substitute(name,config.encode())
        with self.assertRaises(ValueError):
            self.replay(self.report)

    def test_rejects_rehashed_build_substitutions_independently(self):
        for name in ('facade.html','base/facade_local_pbr.html','curve.html','context.json','wood/base_color.png'):
            original=(self.stage/name).read_bytes()
            replacement=(self.stage/'wet/base_color.png').read_bytes() if name.endswith('.png') else original+b' '
            self.substitute(name,replacement)
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.replay(self.report)
            self.substitute(name,original)

    def test_rehashed_alternate_checkout_cannot_supply_the_trusted_renderer(self):
        name='movie2scene/_weave_facade_renderer.js'
        path=self.root/name
        path.write_bytes(path.read_bytes()+b'\n// drift\n')
        self.proof['source_hashes_lf'][name]=digest(path.read_bytes().replace(b'\r\n',b'\n'))
        with self.assertRaises(ValueError):
            self.replay(self.report)

    def test_replay_leaves_input_and_checkout_unchanged(self):
        def snapshot():
            return {p.relative_to(self.root):digest(p.read_bytes()) if p.is_file() else None
                    for p in self.root.rglob('*')}
        (self.stage/'qa/report.json').write_text(json.dumps(self.report),encoding='utf8')
        before=snapshot()
        task_run._starter_report(self.stage,self.root)
        self.assertEqual(snapshot(),before)

    def test_ab_accepted_only_with_matching_state_and_metrics(self):
        self.assertIs(self.replay(self.report)['technical_pass'],True)
        for path,value in [(('technical_pass',),1),(('loop_identical',),False),(('native_streams_identical',),'yes'),
                           (('human_art_approval',),'APPROVED'),(('candidate','ownership_sha256'),'0'*64),
                           (('candidate','materials','errors'),['failed']),(('candidate','fibres','visibleRoots'),0),
                           (('candidate','materials','native_master_export'),True),
                           (('candidate','fibres','shadowCasting'),False),
                           (('candidate','curves','cage_rims'),0),(('changed_pixels_gt8','no_cast'),99),
                           (('views',0),None),(('views',0,'nonblank'),1),(('views',5,'pose'),0)]:
            report=copy.deepcopy(self.report)
            node=report
            for key in path[:-1]:
                node=node[key]
            node[path[-1]]=value
            with self.subTest(path=path),self.assertRaises(ValueError):
                self.replay(report)

    def test_ab_recomputes_controls_and_rejects_rehashed_wrong_dimensions(self):
        self.capture('no_cast',self.image)
        with self.assertRaises(ValueError):
            self.replay(self.report)
        self.capture('no_cast',self.image.resize((10,10)))
        with self.assertRaises(ValueError):
            self.replay(self.report)

    def test_baseline_cannot_be_an_empty_frame(self):
        self.capture('baseline_0',Image.new('RGB',(800,600)))
        with self.assertRaises(ValueError):
            self.replay(self.report)

    def test_ab_receipt_cannot_discard_a_required_build_artifact(self):
        del self.proof['artifacts']['context.json']
        with self.assertRaises(ValueError):
            self.replay(self.report)


class MaterialMaskTests(unittest.TestCase):
    """Synthetic pairs isolate pixel attribution from scene and browser validation."""
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)/'baseline'
        self.candidate=Path(tmp.name)/'candidate'
        for stage,color in ((self.base,'black'),(self.candidate,'white')):
            (stage/'qa').mkdir(parents=True)
            for i in range(2):
                for kind,rgb in (('view',color),('object',(1,2,3)),('part',(4,5,6))):
                    Image.new('RGB',(5,4),rgb).save(stage/f'qa/{kind}_{i:02}.png')

    def pixels(self):
        compiled={'parts':[{'part_pick':0x040506,'material':'timber'}]}
        return task_run._material_pixels(self.base,self.candidate,compiled,'timber',2)

    def test_identical_decoded_masks_allow_target_changes(self):
        for kind in ('object','part'):
            path=self.candidate/f'qa/{kind}_01.png'
            with Image.open(path) as image:
                copy=image.copy()
            copy.save(path,compress_level=0)
        result=self.pixels()
        self.assertTrue(result['passed'])
        self.assertEqual(result['target_changed_pixels'],40)

    def test_one_changed_id_in_later_view_invalidates_attribution(self):
        for kind in ('object','part'):
            path=self.base/f'qa/{kind}_01.png'
            original=path.read_bytes()
            with Image.open(path) as image:
                changed=image.copy()
            changed.putpixel((4,3),(0,0,0))
            changed.save(path)
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                self.pixels()
            path.write_bytes(original)

if __name__=='__main__':unittest.main()
