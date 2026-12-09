"""Render the locked Weave cut, synthesize cue-linked sound and verify the decoded master."""

from __future__ import annotations

import json
from math import ceil, isclose
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
import wave

import numpy as np
from scipy.signal import butter, sosfilt

from .context import hash_file, json_bytes
from .qa import browser_page, checked_file, load_build, read_json, runtime_ok, seek, validated_review

SAMPLE_RATE = 48000
FILTER = ("format=gbrp,zscale=primariesin=bt709:transferin=iec61966-2-1:matrixin=gbr:rangein=full:"
          "primaries=bt709:transfer=bt709:matrix=bt709:range=limited,format=yuv420p")


def tool(name):
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(f"{name} must be available on PATH")
    return path


def invoke(args, *, binary=False):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8","replace")[-4000:])
    return p.stdout if binary else p.stdout.decode("utf-8")


def soundtrack(source, timeline, path):
    n = timeline["frame_count"] * SAMPLE_RATE // timeline["fps"]
    rng = np.random.default_rng(source["seed"])
    t = np.arange(n)/SAMPLE_RATE
    mode = source["sound"]["preset"]
    ambience = source["sound"]["ambience_gain"]
    if mode not in {"rain","dawn"} or not 0 <= ambience <= 1:
        raise ValueError("Expected a supported ambience preset and gain")
    ambient_filter = butter(3,[220,7200] if mode=="rain" else [65,1500], btype="bandpass", fs=SAMPLE_RATE, output="sos")
    stereo = sosfilt(ambient_filter,rng.standard_normal((n,2)),axis=0) * (ambience*.13)
    stereo *= (0.81+0.19*np.sin(t*2*np.pi*.53))[:,None]
    if mode=="rain":
        for index in rng.integers(0,max(1,n-2300), 100):
            local = np.arange(min(2300,n-index))/SAMPLE_RATE
            y = (rng.standard_normal(len(local))*.037 + np.sin(6550*local)*.023) * np.exp(-local*196)
            stereo[index:index+len(y)] += y[:,None]*rng.uniform(.42,1.0,size=(1,2))
    cues = []
    for event in timeline["events"]:
        sample = round(event["time_s"]*SAMPLE_RATE)
        if sample>=n:
            continue
        length = 85000 if event["kind"]=="thunder" else 13000
        local = np.arange(min(length,n-sample))/SAMPLE_RATE
        if event["kind"] == "ceramic":
            y = (.32*np.cos(2*np.pi*407*local)*np.exp(-47*local)
                 + .18*np.sin(2*np.pi*1274*local)*np.exp(-22*local)
                 + .055*rng.standard_normal(len(local))*np.exp(-218*local))
            pan = np.array([.86,.67])
        elif event["kind"]=="thunder":
            band = butter(3,[35,640],btype="bandpass",fs=SAMPLE_RATE,output="sos")
            rumble = sosfilt(band,rng.standard_normal(len(local)))
            y = (.29*np.cos(2*np.pi*57*local)*np.exp(-22*local)
                 + .52*rumble*np.exp(-2.5*local))
            y *= 1/(1+event["distance_m"]/4000)
            pan = np.array([.80,.87])
        elif event["kind"]=="drip":
            # Decaying water impulse plus the falling pitch of the splash.
            y = (.46*np.cos(2*np.pi*(936*local-2180*local**2))*np.exp(-63*local)
                 + .085*rng.standard_normal(len(local))*np.exp(-156*local))
            pan = np.array([.70,.93])
        else:
            raise ValueError(f'Unknown sound cue {event["kind"]}')
        stereo[sample:sample+len(y)] += y[:,None]*pan
        cues.append({"event":event["id"],"sample":sample,"time_s":sample/SAMPLE_RATE,
                     "first_visible_frame":ceil(event["time_s"]*timeline["fps"]-1e-8)})
    fade = min(2400,n//3)
    stereo[:fade] *= np.linspace(0,1,fade)[:,None]
    stereo[-fade:] *= np.linspace(1,0,fade)[:,None]
    pcm = np.round(np.clip(stereo,-.98,.98)*32767).astype("<i2")
    with wave.open(str(path),"wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(pcm.tobytes())
    return {"sample_rate":SAMPLE_RATE,"channels":2,"samples":n,"cues":cues}


def probe_master(path, source, timeline, audio):
    profile = source["profile"]
    result = json.loads(invoke([tool("ffprobe"),"-v","error","-count_frames","-show_streams",
                                "-show_format","-of","json",str(path)]))
    streams = result["streams"]
    videos = [s for s in streams if s["codec_type"]=="video"]
    audios = [s for s in streams if s["codec_type"]=="audio"]
    if len(videos)!=1 or len(audios)!=1:
        raise RuntimeError("Master needs one video and one audio stream")
    v, a = videos[0], audios[0]
    duration = timeline["frame_count"]/profile["fps"]
    if ([v["width"],v["height"]] != profile["size"] or Fraction(v["avg_frame_rate"]) != profile["fps"]
        or int(v["nb_read_frames"]) != timeline["frame_count"]
        or any(v.get(k)!="bt709" for k in ("color_space","color_transfer","color_primaries"))
        or not isclose(float(v.get("start_time",0)),0,abs_tol=.001)
        or not isclose(float(v["duration"]),duration,abs_tol=.001)):
        raise RuntimeError("Decoded video does not match the locked delivery profile")
    if (int(a["sample_rate"]) != SAMPLE_RATE or a["channels"] != audio["channels"]
        or not isclose(float(a.get("start_time",0)),0,abs_tol=.001)
        or not isclose(float(a["duration"]),duration,abs_tol=1/profile["fps"])):
        raise RuntimeError("Muxed audio duration or format does not match the locked cut")

    raw = invoke([tool("ffmpeg"),"-v","error","-i",str(path),"-map","0:a:0",
                  "-f","s16le","-acodec","pcm_s16le","-"],binary=True)
    decoded = np.frombuffer(raw,dtype="<i2").reshape(-1,2).astype(np.float64)/32768
    cue_checks = []
    for cue in audio["cues"]:
        s = cue["sample"]
        n = SAMPLE_RATE//150
        left = decoded[max(0,s-3*n):max(1,s-n)]
        onset = decoded[max(0,s-50):s+n]
        peak = float(np.max(np.abs(onset)))
        prior = float(np.sqrt(np.mean(left**2)))
        if peak < max(.10,prior*2):
            raise RuntimeError(f"Decoded audio cue absent at intended time: {cue['event']}")
        cue_checks.append(dict(cue,decoded_peak=peak,pre_cue_rms=prior,
                               frame_to_cue_ms=1000*(cue["first_visible_frame"]/profile["fps"]-cue["time_s"])))
    return {"size":profile["size"],"frames":int(v["nb_read_frames"]),"fps":profile["fps"],"duration_s":duration,
            "video_codec":v["codec_name"],"video_color":"bt709/bt709/bt709","color_range":v.get("color_range"),
            "audio_codec":a["codec_name"],"audio_duration_s":float(a["duration"]),
            "audio_sample_rate":SAMPLE_RATE,"audio_channels":a["channels"],"decoded_frames":len(decoded),
            "audio_cue_checks":cue_checks}


def master_evidence(root, build, source, review_cut):
    review = validated_review(root,build)
    evidence = {"review_sha256":hash_file(root/"qa/review.json")}
    if "reference_lock" in source:
        from .reference_first import validated_look_review

        evidence["look_review_sha256"] = validated_look_review(root,build,source)
    if review_cut:
        return review, review["gates"], evidence

    lock_file = root/"qa/picture_lock.json"
    lock = read_json(lock_file)
    if (lock["build_sha256"] != build["build_sha256"] or lock["review_sha256"] != evidence["review_sha256"]
            or lock["gates"]["Shape"] != "VERIFIED" or lock["gates"]["Surface"] != "VERIFIED"):
        raise ValueError("Current multi-view and cut decisions are required for the master")
    if lock.get("look_review_sha256") != evidence.get("look_review_sha256"):
        raise ValueError("Look review changed after picture lock")
    evidence["picture_lock_sha256"] = hash_file(lock_file)
    return review, lock["gates"], evidence


def render_master(directory, channel, review_cut=False):
    root,build,source,timeline = load_build(directory)
    review,gates,evidence = master_evidence(root,build,source,review_cut)
    destination = root/"review_cut" if review_cut else root
    ffmpeg = tool("ffmpeg")
    tool("ffprobe")
    size = source["profile"]["size"]
    fps = timeline["fps"]
    start = perf_counter()
    print(f'Capturing {timeline["frame_count"]} frames at {size[0]}x{size[1]}',flush=True)
    with TemporaryDirectory(prefix="master_",dir=root) as stage:
        temp = Path(stage)
        records = []
        with browser_page(root,channel,size) as (page,errors,browser):
            for idx in range(timeline["frame_count"]):
                state = seek(page,idx,build,size,errors)
                frame = temp/f"frame_{idx:05}.png"
                page.screenshot(path=str(frame),type="png")
                records.append({"frame":idx,"shot":state["shot"],"time_s":state["time_s"],"sha256":hash_file(frame)})
                if idx%24==0:
                    print(f'Captured frame {idx+1}/{timeline["frame_count"]}',flush=True)
            runtime_ok(errors)
        elapsed = perf_counter()-start
        print("Encoding fixed-rate video and cue-linked stereo audio",flush=True)
        audio = soundtrack(source,timeline,temp/"soundtrack.wav")
        encode_start = perf_counter()
        invoke([ffmpeg,"-hide_banner","-loglevel","error","-framerate",str(fps),"-start_number","0",
                "-i",str(temp/"frame_%05d.png"),"-i",str(temp/"soundtrack.wav"),
                "-map","0:v:0","-map","1:a:0","-vf",FILTER,"-c:v","libx264","-preset","veryfast",
                "-crf","17","-color_primaries","bt709","-color_trc","bt709","-colorspace","bt709",
                "-color_range","tv","-c:a","aac","-b:a","256k","-movflags","+faststart",
                "-metadata",f'title={source["set_id"]}',str(temp/"master.mp4")])
        metadata = probe_master(temp/"master.mp4",source,timeline,audio)
        chosen = next((c["first_visible_frame"]+4 for c in audio["cues"] if c["event"]=="WaterImpact"),
                      timeline["frame_count"]-1)
        hero = min(timeline["frame_count"]-1,chosen)
        shutil.copyfile(temp/"frame_00000.png",temp/"opening_4k.png")
        shutil.copyfile(temp/f"frame_{hero:05}.png",temp/"detail_4k.png")
        (temp/"frames.json").write_bytes(json_bytes({"build_sha256":build["build_sha256"],"frames":records}))
        files = ["master.mp4","soundtrack.wav","opening_4k.png","detail_4k.png","frames.json"]
        release_status = "MASTER_VALIDATED_GATES_OPEN"
        if review_cut:
            release_status = "REVIEW_CUT"
        elif all(s in ("VERIFIED","N/A - Static Scene") for s in gates.values()):
            release_status = "VERIFIED_PILOT_SCOPE"
        result = {"schema":"image2scene.cinematic-master/1","build_sha256":build["build_sha256"],
                  "source_sha256":build["source_sha256"],**evidence,"gates":gates,"release_status":release_status,
                  "scope":"Fixed-time WebGL2 master; authored Weave context; native export is rest pose geometry",
                  "files":{name:hash_file(temp/name) for name in files},"media":metadata,"audio":audio,
                  "preview":review["preview"],"capture":{"browser":browser,"seconds":elapsed,
                    "encoding_seconds":perf_counter()-encode_start,"detail_frame":hero}}
        (temp/"master.json").write_bytes(json_bytes(result))
        destination.mkdir(exist_ok=True)
        for name in [*files,"master.json"]:
            (temp/name).replace(destination/name)
    return result


def verify_master(directory, review_cut=False):
    root,build,source,timeline = load_build(directory)
    _,_,evidence = master_evidence(root,build,source,review_cut)
    destination = root/"review_cut" if review_cut else root
    report = read_json(destination/"master.json")
    if report["build_sha256"] != build["build_sha256"] or (report["release_status"]=="REVIEW_CUT") != review_cut:
        raise ValueError("Master or review cut is stale")
    for key, expected in evidence.items():
        if not review_cut and key=="review_sha256" and "look_review_sha256" not in evidence:
            continue  # Older authored masters cite the review through their picture-lock hash.
        if report.get(key) != expected:
            raise ValueError(f"Master evidence is stale: {key}")
    for name, sha in report["files"].items():
        checked_file(destination,name,sha)
    return probe_master(destination/"master.mp4",source,timeline,report["audio"])
