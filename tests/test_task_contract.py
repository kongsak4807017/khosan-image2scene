"""Task acceptance is evaluator-owned and stricter than just producing a file."""
import copy
import importlib.util
import unittest


def task(kind='new_scene'):
    return {'schema':'khosan.task/1','id':'trial_new','kind':kind,
            'brief':'Build a new static scene using existing documented modules.',
            'input_scene':None,'requirements':{'required_objects':['shelter','bench'],
            'min_parts':8,'min_sweeps':1,'min_profile_slabs':0,'material_change':None},
            'budget':{'max_attempts':3,'max_corrective_help':2,'max_seconds':1200},
            'art_rubric':['Coherent silhouette','Readable foreground, middle and background'],
            'production_approved':False}

class TaskContracts(unittest.TestCase):
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec('khosan.task_contract'))
        from khosan import task_contract
        return task_contract

    def test_malformed_collection_fields_fail_as_validation_errors(self):
        c=self.api()
        for key,value in [('kind',[]),('id',{}),('requirements',[]),('budget',False)]:
            d=task();d[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):c.validate_task(d)
        d=task();d['requirements']['required_objects']=[{}]
        with self.assertRaises(ValueError):c.validate_task(d)

    def test_renaming_objects_cannot_count_as_new_geometry(self):
        c=self.api()
        base={'parts':[{'id':'a.top','owner':'a','origin':[0,0,0],'shape':{'type':'box','size':[1,2,3]}}]}
        renamed=copy.deepcopy(base);renamed['parts'][0]['id']='b.top';renamed['parts'][0]['owner']='b'
        self.assertTrue(callable(getattr(c,'geometry_content_digest',None)))
        self.assertEqual(c.geometry_content_digest(base),c.geometry_content_digest(renamed))
        renamed['parts'][0]['origin']=[0.0,-0.0,0.0]
        renamed['parts'][0]['shape']['size']=[1.0,2.0,3.0]
        self.assertEqual(c.geometry_content_digest(base),c.geometry_content_digest(renamed))
        renamed['parts'][0]['shape']['size']=[1,2,4]
        self.assertNotEqual(c.geometry_content_digest(base),c.geometry_content_digest(renamed))

    def test_valid_new_task_is_not_art_approval(self):
        c=self.api();self.assertEqual(c.validate_task(task())['id'],'trial_new')

    def test_unknown_fields_and_fake_approval_rejected(self):
        c=self.api()
        for key,value in [('unknown',True),('production_approved',True),('kind','execute_shell')]:
            d=task();d[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):c.validate_task(d)

    def test_false_numeric_and_unbounded_limits_rejected(self):
        c=self.api()
        for value in (True,-1,10000,float('nan')):
            d=task();d['requirements']['min_parts']=value
            with self.subTest(value=value),self.assertRaises(ValueError):c.validate_task(d)

    def test_required_scene_objects_must_be_compilable(self):
        c=self.api()
        for kind in ('new_scene','material_only'):
            d=task(kind)
            if kind=='material_only':
                d['input_scene']={'path':'examples/scenes/base.json','sha256':'a'*64}
                d['requirements']['material_change']={'name':'timber','values':{'roughness':0.8}}
            for ids in (['Upper-Case'],['Bench'],['lower-case'],['a'*49],
                        ['sky_49716616'],['object_744','object_3937']):
                d['requirements']['required_objects']=ids
                with self.subTest(kind=kind,ids=ids),self.assertRaises(ValueError):
                    c.validate_task(d)
            d['requirements']['required_objects']=['a'*48,'bench_2']
            self.assertEqual(c.validate_task(d),d)

    def test_reproduction_keeps_original_lodge_object_ids(self):
        d=task('reproduce_existing')
        d['requirements']['required_objects']=['Ground','House','EntryStair']
        self.assertEqual(self.api().validate_task(d),d)
        d['requirements']['required_objects']=['Upper-Case']
        with self.assertRaises(ValueError):self.api().validate_task(d)

    def test_parts_and_disjoint_shape_minima_must_fit_the_scene(self):
        c=self.api()
        for parts,sweeps,slabs in ((513,0,0),(1,513,0),(1,0,513),(512,256,257)):
            d=task()
            d['requirements'].update(min_parts=parts,min_sweeps=sweeps,min_profile_slabs=slabs)
            with self.subTest(parts=parts,sweeps=sweeps,slabs=slabs),self.assertRaises(ValueError):
                c.validate_task(d)
        d=task()
        d['requirements'].update(min_parts=512,min_sweeps=256,min_profile_slabs=256)
        self.assertEqual(c.validate_task(d),d)

    def test_material_task_requires_pinned_input_and_explicit_change(self):
        c=self.api();d=task('material_only')
        with self.assertRaises(ValueError):c.validate_task(d)
        d['input_scene']={'path':'examples/scenes/base.json','sha256':'a'*64}
        d['requirements']['material_change']={'name':'Timber','values':{'roughness':0.8}}
        self.assertEqual(c.validate_task(d)['kind'],'material_only')

    def test_material_only_accepts_exact_change_but_not_camera_or_profile_changes(self):
        c=self.api()
        base={'id':'scene','materials':{'Timber':{'roughness':0.3,'albedo_linear':[0.2,0.1,0.1]}},
              'objects':[{'id':'Bench'}],'cameras':[{'eye_cm':[10,0,4]}],'art_profile':'natural_daylight_v1'}
        change={'name':'Timber','values':{'roughness':0.8}}
        after=copy.deepcopy(base);after['materials']['Timber']['roughness']=0.8
        self.assertTrue(c.material_only_diff(base,after,change)['passed'])
        after['cameras'][0]['eye_cm'][0]=11
        self.assertFalse(c.material_only_diff(base,after,change)['passed'])
        after=copy.deepcopy(base);after['art_profile']='warm_editorial_v1'
        self.assertFalse(c.material_only_diff(base,after,change)['passed'])

    def test_material_edit_cannot_change_protected_numeric_spelling(self):
        c=self.api();base={'materials':{'timber':{'roughness':0.3}},'objects':{'seat':{'position':[25,0,0]}}}
        after=copy.deepcopy(base);after['materials']['timber']['roughness']=0.8;after['objects']['seat']['position'][0]=25.0
        self.assertFalse(c.material_only_diff(base,after,{'name':'timber','values':{'roughness':0.8}})['passed'])
        with self.assertRaises(ValueError):c.validate_material_change({'name':'timber','values':{'roughness':10**400}})

    def test_noop_material_change_fails(self):
        c=self.api();base={'materials':{'Timber':{'roughness':0.8}}}
        self.assertFalse(c.material_only_diff(base,copy.deepcopy(base),{'name':'Timber','values':{'roughness':0.8}})['passed'])

    def test_task_path_injection_rejected(self):
        c=self.api();d=task('material_only');d['requirements']['material_change']={'name':'Wood','values':{'roughness':0.8}}
        for path in ('../secret','C:\\secret','a:stream','/tmp/a'):
            d['input_scene']={'path':path,'sha256':'a'*64}
            with self.subTest(path=path),self.assertRaises(ValueError):c.validate_task(d)

    def test_object_ids_are_unique_and_shape_counts_required(self):
        c=self.api();d=task();d['requirements']['required_objects']=['bench','bench']
        with self.assertRaises(ValueError):c.validate_task(d)
        d=task();compiled={'parts':[{'owner':'shelter','shape':{'type':'box'}}], 'objects':{'shelter':{}}}
        r=c.evaluate_geometry(d,compiled)
        self.assertFalse(r['passed']);self.assertTrue(r['issues'])

if __name__=='__main__':unittest.main()
