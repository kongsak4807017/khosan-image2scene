"""KHOSAN R9 machine-readable preproduction release gate.

Evaluates actual source-linked native browser and GPU QA receipts, never
fabricates artist approval, and cannot authorize publishing or Master.
Can run from any AI agent checkout with small JSON receipts only. That is
METADATA inspection, not a fresh native GPU/browser or exact source audit.
"""
from __future__ import annotations
import argparse,hashlib,json,math
from pathlib import Path

SCHEMA="khosan.weave-r9-release-gate/1"
EXPECTED={
 "curve":"khosan.weave-curve-uv-focus-qa/1",
 "fibre":"khosan.weave-r9.fibre-shadow-lod-native/1",
 "hardware":"khosan.weave-r9-fibre-d3d11-1080p/1",
}

def _read(path:Path,kind:str)->dict:
    p=Path(path)
    if not p.is_file():raise FileNotFoundError(f"Missing {kind} QA evidence: {p}")
    data=json.loads(p.read_text(encoding="utf8"))
    if not isinstance(data,dict) or data.get("schema")!=EXPECTED[kind]:
        raise ValueError(f"Unsupported/mismatched {kind} QA schema")
    return data

def evaluate(curve:dict,fibre:dict,hardware:dict)->dict:
    for kind,document in [("curve",curve),("fibre",fibre),("hardware",hardware)]:
        if not isinstance(document,dict) or document.get("schema")!=EXPECTED[kind]:
            raise ValueError("Missing or corrupted R9 QA document: "+kind)
    if (curve.get("curve_bake",{}).get("provenance")!=
        fibre.get("weave_source_sha256")):
        raise ValueError("Curve and fibre Weave source revision disagree")
    if fibre.get("native_html_sha256")!=hardware.get("native_shader_sha256"):
        raise ValueError("Native shadow shader differs from hardware benchmark")
    if fibre.get("root_binary_sha256")!=hardware.get("measurements",{}).get("full",{}).get("status",{}).get("sourceRootSHA"):
        raise ValueError("Fibre root binary differs from benchmark")
    if any(x.get("production_ready") is True for x in [fibre]) or fibre.get("human_art_approval") not in ("NOT_REVIEWED",):
        raise ValueError("Unexpected untrusted owner approval claims in fibre evidence")

    curve_views=curve.get("focused_fascia_views")
    if not isinstance(curve_views,list):
        # The close-up probe can use the original 3 close-focus comparisons.
        curve_views=curve.get("camera_views",[])
    if not curve_views:
        raise ValueError("No actual curved surface focused frames")
    errors=curve.get("script_or_gl_errors",[])
    curve_technical=(not errors and curve.get("gl_error",0)==0 and
       curve.get("curve_bake",{}).get("source_parts",0)>=3 and
       curve.get("curve_bake",{}).get("source_vertices",0)>=100)
    # Pixel difference is an engineering A/B signal, not subjective aesthetics.
    visible_deltas=[x.get("changed_pixels_gt8",x.get("pixel_changed_gt8",0)) for x in curve_views]
    curve_visual=curve_technical and max(visible_deltas)>=150

    fviews=fibre.get("camera_views",[])
    if len(fviews)<2:
        raise ValueError("Multi-camera 3D fibre QA required")
    fibre_technical=(fibre.get("status")=="PASS_SCOPED_SOURCE_LIT_FIBRES_LOD_SHADOW_PASS" and
        not fibre.get("js_errors") and all(
        not item.get("shadow_draw_errors") and not any(item.get("gl_errors",[]))
        and item.get("fibre_vs_none_pixels",0)>1000
        and item.get("wind_0_to60_pixels",0)>1000
        and item.get("loop_0_to120_channel_errors",999)<50
        and item.get("low_visible_roots",999999)<item.get("full_visible_roots",0)
        and item.get("full_caster_roots",0)>0
        for item in fviews))
    shadow_every_view=bool(fibre_technical and all(
        row.get("shadow_enabled_pixel_difference_gt8",0)>=150 for row in fviews
    ))

    hw=hardware.get("measurements",{})
    full,low=hw.get("full"),hw.get("low")
    if not isinstance(full,dict) or not isinstance(low,dict):
        raise ValueError("Both full/low hardware evidence tiers required")
    hardware_valid=(hardware.get("hardware_identified") is True and
         hardware.get("status")=="SCOPED_HARDWARE_TEST_RECORDED" and
         hardware.get("resolution")==[1920,1080] and
         all(q.get("count",0)>=120 and q.get("gl_error") == 0
           and math.isfinite(q.get("p95_ms",float("inf"))) for q in (full,low)) and
         not hardware.get("js_errors"))
    scoped24=hardware_valid and all(q["p95_ms"]<=1000/24 for q in (full,low))
    # Compare actual p95—not instance count—to substantiate an efficiency claim.
    lod_fps_gain=hardware_valid and low["p95_ms"] < full["p95_ms"]*.95
    conditions={
        "source_revision_relationships":"PASS_METADATA_REVISION_BINDING",
        "surface_curve_source_arclength":"PASS_SCOPED_CODE_AND_NATIVE" if curve_technical else "BLOCKED_SOURCE_OR_NATIVE",
        "surface_curve_visible_A_B":"UNPROVEN_NEEDS_OWNER_REVIEW" if not curve_visual else "CHANGED_PIXELS_VISUAL_ART_REVIEW_REQUIRED",
        "fibre_sun_light_and_native_tSh":"PASS_SCOPED_NATIVE" if fibre_technical else "BLOCKED_NATIVE",
        "fibre_shadow_visible_all_tested_views":"PASS_SCOPED_PIXEL_EFFECT" if shadow_every_view else "BLOCKED_VISUAL_SHADOW_ANGLE",
        "performance_actual_D3D11_1080p":"PASS_SCOPED_FORCED_GL_FINISH" if scoped24 else "BLOCKED_GPU_BUDGET",
        "performance_LOD_measured_fps_gain":"MEASURABLE_5PCT_OR_MORE" if lod_fps_gain else "NOT_DEMONSTRATED",
        "production_sustained_frame_pacing":"NOT_VERIFIED",
        "production_rights":"NOT_VERIFIED",
        "production_art_director_7_gates":"NOT_VERIFIED",
        "production_human_approval":"NOT_REVIEWED",
        "production_release":"DENIED"
    }
    inputs={"curve":curve.get("derivative_sha256"),"fibre":fibre["native_html_sha256"],
            "cpp20_roots":fibre["root_binary_sha256"],
            "gpu_renderer":hardware.get("renderer",{}).get("renderer")}
    return {
        "schema":SCHEMA,"status":"REVIEW_REQUIRED_NOT_PRODUCTION",
        "evidence_level":"QA_RECEIPTS_ONLY_NOT_FRESH_RUNTIME",
        "inputs":inputs,"gates":conditions,
        "raw_counts":{
            "curve_focused_views":len(curve_views),
            "max_curve_changed_pixels":max(visible_deltas),
            "fibre_cameras":len(fviews),
            "shadow_changed_pixels_by_view":[x.get("shadow_enabled_pixel_difference_gt8") for x in fviews],
            "full_roots":fviews[0]["full_visible_roots"],"low_roots":fviews[0]["low_visible_roots"],
            "full_p95_ms":full["p95_ms"],"low_p95_ms":low["p95_ms"],
        },
        "production_approved":False,"picture_lock_allowed":False,
        "native_master_export_allowed":False,"auto_publish":False,
        "human_art_review":"NOT_REVIEWED",
        "next_required":["Verify nontrivial curved-wood texture visual continuity with source-part closeups and owner QA",
          "Demonstrate useful fibre shadows across every acceptance camera",
          "Demonstrate GPU LOD FPS gain in matched repeat runs and real playback frame pacing",
          "Complete independent 7-Gate Art Director and owner rights/picture lock"],
    }

def evaluate_files(directory:Path)->dict:
    directory=Path(directory)
    return evaluate(
       _read(directory/"CPP_WEAVE_R9_CURVE_FOCUSED.json","curve"),
       _read(directory/"CPP_WEAVE_R9_FIBRE_NATIVE.json","fibre"),
       _read(directory/"CPP_WEAVE_R9_FIBRE_D3D11_1080P.json","hardware")
    )
def main():
    parser=argparse.ArgumentParser(description="R9 fail-closed source-linked QA from receipts; no release action")
    parser.add_argument("--qa-dir",type=Path,default=Path("qa_runs"))
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    summary=evaluate_files(args.qa_dir)
    if args.out:
        if args.out.exists():raise FileExistsError("Never overwrite prior QA decisions")
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
