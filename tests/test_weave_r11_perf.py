import importlib
from pathlib import Path
import unittest

class RenderSubmission(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Path('pipeline/weave_perf_r11.py').is_file(), 'R11 bounded draw submission patch is required')
        self.mod=importlib.import_module('pipeline.weave_perf_r11')
    def test_known_draw_polls_are_batch_checked_without_swallowing_errors(self):
        text='function khDrawBoundWeave(){\n'+'\n'.join(old for old,new in self.mod.PATCHES)
        result=self.mod.patch_performance(text)
        self.assertIn('window.__KH_PER_DRAW_GL_DEBUG===true?gl.getError():0',result)
        self.assertIn("part:'FRAME_BATCH'",result)
        self.assertIn('khFrameGLError=gl.getError()',result)
    def test_program_uniform_cache_is_per_program_not_shared_across_shaders(self):
        text='function khDrawBoundWeave(){\n'+'\n'.join(old for old,new in self.mod.PATCHES)+'\nconst a=gl.getUniformLocation(pSolid,name);'
        result=self.mod.patch_performance(text)
        self.assertIn('new WeakMap()',result)
        self.assertIn('.get(program)',result)
        self.assertIn('khUniformLocation(pSolid,name)',result)
    def test_patch_refuses_unknown_draw_anchor(self):
        text='function khDrawBoundWeave(){\n'+'\n'.join(old for old,new in self.mod.PATCHES)
        with self.assertRaises(ValueError):self.mod.patch_performance(text.replace(self.mod.PATCHES[0][0],'missing',1))
        with self.assertRaises(ValueError):self.mod.patch_performance(text.replace('function khDrawBoundWeave(){','missing',1))
    def test_qa_camera_has_interaction_guard_and_extra_draw_detection(self):
        from qa.weave_r11_probe import PROBE_JS
        self.assertIn('const lockedCamera=',PROBE_JS)
        self.assertIn('Object.assign(F,lockedCamera)',PROBE_JS)
        self.assertIn('unexpected_extra_draws',PROBE_JS)

if __name__=='__main__':unittest.main()
