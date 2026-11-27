"""Offline tests; synthetic media is explicitly not the YouTube reference."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('probe', HERE / 'probe.py')
try:
    probe = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(probe)
except FileNotFoundError:
    probe = None

class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(probe, 'probe.py has not been implemented')

    def test_exact_short_link(self):
        self.assertEqual(probe.canonical_url('https://youtu.be/o6wtDPVkKqI?si=48pCGoaxYb152khZ'), probe.URL)

    def test_exact_watch_link(self):
        self.assertEqual(probe.canonical_url(probe.URL), probe.URL)

    def test_reject_other_hosts_or_video(self):
        for url in ['http://youtu.be/o6wtDPVkKqI', 'https://youtube.com.evil.test/watch?v=o6wtDPVkKqI', 'https://youtu.be/other', 'https://user@youtu.be/o6wtDPVkKqI', 'https://youtu.be:8443/o6wtDPVkKqI', 'https://www.youtube.com/watch?v=o6wtDPVkKqI&v=other']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                probe.canonical_url(url)

    def test_download_is_video_only_bounded_and_unauthenticated(self):
        cmd = probe.download_command('yt-dlp', Path('/tmp/source'))
        self.assertIn('--no-playlist',cmd)
        self.assertIn('--ignore-config',cmd)
        self.assertIn('--max-filesize',cmd)
        self.assertIn('bestvideo[height<=480][ext=mp4]/bestvideo[height<=480]',cmd)
        self.assertFalse(any(x in cmd for x in ['--cookies','--proxy','--username','--password']))
        self.assertEqual(cmd[-1],probe.URL)

    def test_error_classification(self):
        cases = {'Sign in to confirm you are not a bot':'SOURCE_ACCESS_BLOCKED', 'HTTP Error 429':'SOURCE_RATE_LIMITED', 'Video unavailable':'SOURCE_UNAVAILABLE', 'timed out':'SOURCE_TIMEOUT', 'some unexpected error':'SOURCE_PROBE_FAILED'}
        for message,status in cases.items():
            self.assertEqual(probe.classify_error(message),status)

    def test_no_unseen_approval(self):
        report = probe.initial_report()
        self.assertFalse(report['visual_reviewed'])
        self.assertFalse(report['source_frames_available'])
        self.assertFalse(report['anime_rendered'])
        self.assertFalse(report['production_ready'])
        self.assertIsNone(report['selected_source_range_s'])

    def test_sanitize_remote_urls_and_truncate(self):
        result = probe.safe_error('ERROR https://cdn.example/a?token=secret ' + 'x'*5000)
        self.assertNotIn('secret',result)
        self.assertLessEqual(len(result),1400)

    def test_probe_rejects_wrong_identity_and_short_source(self):
        for raw in [{'id':'other','duration':244}, {'id':probe.VIDEO_ID,'duration':3}, {'id':probe.VIDEO_ID,'duration':float('nan')}, {'id':probe.VIDEO_ID,'duration':1000}]:
            with self.assertRaises(ValueError):
                probe.validate_metadata(raw)

    def test_whitelist_metadata_not_signed_urls(self):
        result=probe.validate_metadata({'id':probe.VIDEO_ID,'duration':244,'title':'title','url':'https://secret.example/','formats':[{'url':'secret'}]})
        self.assertNotIn('url',result)
        self.assertNotIn('formats',result)
        self.assertEqual(result['id'],probe.VIDEO_ID)

    def test_source_frames_extracted_from_synthetic_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/'synthetic.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','10','-c:v','libx264','-pix_fmt','yuv420p',str(source)],check=True)
            frames=probe.extract_frames(source,root/'frames')
            self.assertEqual(len(frames),20)
            self.assertTrue(all(len(x['sha256'])==64 for x in frames))
            self.assertEqual(frames[-1]['nominal_source_time_s'],9.5)
            self.assertTrue((root/'frames/frame_001.jpg').exists())

if __name__=='__main__':
    unittest.main()
