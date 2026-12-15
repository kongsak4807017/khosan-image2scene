"""Regression: the tested topology mapper must be wired into native render output."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from pipeline.weave_curve_uv_r9 import build_patch
from pipeline.weave_native_material_derivative import FRAGMENT_EXTRA, PBR_OVERRIDE, RUNTIME_JS
ROOT=Path(__file__).resolve().parents[1]

class NativeCurveIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.ctx={"target":"WEAVE_CONTEXT_ONLY","pure_3d_zero_photo_plane":True,
          "context_sha256":"test-context","source_weave_sha256":"test-source",
          "texture_bindings":{"curve":{"texture":{"material_kind":"wood"}}}}
        self.context=self.root/'context.json'
        self.context.write_text(json.dumps(self.ctx),encoding='utf8')
        # Actual shader declarations, native geometry upload and material draw loop.
        html=(ROOT/'pipeline/_map_scene_webgl2_template.html').read_text(encoding='utf8')
        html+='\n'+(ROOT/'movie2scene/_weave_facade_renderer.js').read_text(encoding='utf8')
        html+='\n'+FRAGMENT_EXTRA+PBR_OVERRIDE+RUNTIME_JS.replace('__KH_CONTEXT__',json.dumps(self.ctx))
        self.source=self.root/'source.html'
        self.source.write_text(html,encoding='utf8')
        self.out=self.root/'derived.html';self.receipt=self.root/'receipt.json'
    def build(self):
        return build_patch(self.source,self.context,self.out,receipt_file=self.receipt)
    def test_native_output_executes_the_same_topology_module_as_node_tests(self):
        r=self.build();html=self.out.read_text(encoding='utf8')
        self.assertTrue('KHOSANWeaveCurveUV.build(' in html,'Native output must invoke the tested runtime mapper')
        self.assertTrue('khUploadCurveUV(weaveVertices,weaveIndices,weaveDraws)' in html,'Native upload must bind UV stream')
        self.assertNotIn('solid.v[ptr+7]=along',html)
        kernel=(ROOT/'runtime/weave/curved_uv_r9.js').read_bytes()
        self.assertEqual(r['uv_runtime_sha256'],hashlib.sha256(kernel).hexdigest())
    def test_uvs_use_separate_gpu_attribute_and_actual_surface_tangent(self):
        self.build();html=self.out.read_text(encoding='utf8')
        self.assertTrue('layout(location=7) in vec2 aKhCurveUV;' in html,'Native vertex shader must use separate UV attribute')
        self.assertTrue('gl.vertexAttribPointer(7,2,gl.FLOAT,false,8,0)' in html,'UV VAO attribute must be enabled')
        self.assertTrue('dFdx(v_wp)' in html,'Normal mapping must follow actual surface tangent')
        self.assertTrue('vKhCurveUV = vec2(0.0);' in html,'Shared-fragment shader interface must link') # Other shared-fragment shader links.
    def test_native_timber_macro_grain_also_follows_bound_sweep(self):
        r=self.build();html=self.out.read_text(encoding='utf8')
        self.assertTrue('vec2 khTimberUV=vKhCurveUV+' in html,
                        'Macro timber grain must not remain world-projected behind PBR override')
        self.assertTrue('uKhMapActive==1 && uKhProjection==1 && uKhKind==1' in html,
                        'Non-sweep and unbound native wood must remain untouched')
        self.assertEqual(r['native_timber_macro_mapping'],'SOURCE_SWEEP_UV_NO_FAKE_PLANK_SEAMS')
    def test_real_facade_timber_slot_not_template_comment_drives_patch(self):
        self.build();html=self.out.read_text(encoding='utf8')
        # Actual Joni Balcony.fascia_curve has Timber slot 1, NOT template slot 5.
        timber=html.split('} else if (v_mat == 1) {',1)[1].split('} else if (v_mat == 2) {',1)[0]
        self.assertTrue('vec2 khTimberUV=vKhCurveUV+' in timber,
                        'Apply mapping to the actual Timber slot, not a misleading template comment')
    def test_native_shader_anchor_drift_fails_before_output(self):
        txt=self.source.read_text(encoding='utf8').replace('layout(location=3) in vec3 a_op;','layout(location=3) in vec3 changed;')
        self.source.write_text(txt,encoding='utf8')
        with self.assertRaisesRegex(ValueError,'anchor drift'):
            self.build()
        self.assertFalse(self.out.exists())
    def test_context_mismatch_fails_before_output(self):
        self.ctx['source_weave_sha256']='different-source'
        self.context.write_text(json.dumps(self.ctx),encoding='utf8')
        with self.assertRaisesRegex(ValueError,'context|source|Context'):
            self.build()
        self.assertFalse(self.out.exists())
    def test_prior_evidence_cannot_be_overwritten(self):
        self.build();before=self.out.read_bytes()
        with self.assertRaises(FileExistsError):self.build()
        self.assertEqual(before,self.out.read_bytes())

if __name__=='__main__':unittest.main()
