"""Redaction and intervention regression cases; synthetic public protocol only."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from khosan import fresh_trial as host


def stream():
    return [
        {'type':'thread.started','thread_id':'synthetic-fresh'},
        {'type':'turn.started'},
        {'type':'item.completed','item':{'type':'agent_message','id':'msg','text':'Public final'}},
        {'type':'turn.completed','usage':{'input_tokens':1,'output_tokens':1}}]


class TranscriptPrivacyTests(unittest.TestCase):
    def test_explicit_nonpublic_metadata_never_persists(self):
        for metadata in ({'channel':'private'},{'visibility':'internal'},{'private':True},
                         {'public':False},{'channel':'unknown-channel'},{'internal':True}):
            for location in ('item','event'):
                item={'type':'agent_message','id':'x','text':'NONPUBLIC_TEST_MARKER'}
                event={'type':'item.completed','item':item}
                (item if location=='item' else event).update(metadata)
                result=host.public_event(json.dumps(event).encode())
                with self.subTest(metadata=metadata,location=location):
                    self.assertNotIn('NONPUBLIC_TEST_MARKER',json.dumps(result))
                    self.assertNotEqual(result.get('item',{}).get('type'),'agent_message')

    def test_unknown_fields_are_not_saved_even_when_not_secret_named(self):
        item={'type':'agent_message','id':'msg','text':'Public final',
              'debug_blob':'NONPUBLIC_TEST_MARKER','opaque_payload':{'unclassified':'NONPUBLIC_TEST_MARKER'}}
        r=host.public_event(json.dumps({'type':'item.completed','item':item,'opaque_metadata':'NONPUBLIC_TEST_MARKER'}).encode())
        self.assertNotIn('NONPUBLIC_TEST_MARKER',json.dumps(r))
        self.assertEqual(r['item']['text'],'Public final')

    def test_unknown_item_types_are_gap_markers_without_payload(self):
        r=host.public_event(b'{"type":"item.completed","item":{"type":"custom_private_output","text":"NONPUBLIC_TEST_MARKER"}}')
        self.assertNotIn('NONPUBLIC_TEST_MARKER',json.dumps(r))
        e=stream();e.insert(2,r)
        self.assertTrue(host.telemetry(e)['issues'])

    def test_json_formatted_nonpublic_payload_redacted(self):
        for text in ('{"visibility":"internal","text":"NONPUBLIC_TEST_MARKER"}',
                     '{"private":true,"text":"NONPUBLIC_TEST_MARKER"}'):
            r=host.public_event(json.dumps({'type':'item.completed','item':{'type':'command_execution','aggregated_output':text}}).encode())
            self.assertNotIn('NONPUBLIC_TEST_MARKER',json.dumps(r))

    def test_interactive_tool_cannot_prove_zero_external_help(self):
        for tool in ('request_user_input','ask_user','unclassified_mcp'):
            item={'id':'tool1','type':'dynamic_tool_call','tool':tool}
            e=stream();e[2:2]=[{'type':'item.started','item':item},{'type':'item.completed','item':item}]
            r=host.telemetry(e)
            with self.subTest(tool=tool):
                self.assertTrue(r['issues'])
                self.assertTrue(r.get('external_interaction_unobserved'))

    def test_nested_agent_commands_invalidate_single_participant(self):
        for cmd in ('devspace agents run codex x','devspace agents continue agt_x x','claude -p hello','opencode run hello'):
            item={'id':'cmd','type':'command_execution','command':cmd}
            e=stream();e[2:2]=[{'type':'item.started','item':item},
                              {'type':'item.completed','item':dict(item,exit_code=0,status='completed')}]
            self.assertTrue(host.telemetry(e)['issues'],cmd)

    def test_current_cli_public_usage_counters_are_allowed(self):
        event={'type':'turn.completed','usage':{'input_tokens':17,'cached_input_tokens':3,
               'cache_write_input_tokens':0,'output_tokens':8,'reasoning_output_tokens':2}}
        result=host.public_event(json.dumps(event).encode())
        self.assertEqual(result,event)
        invalid={'type':'turn.completed','usage':{'reasoning_output_tokens':'NONPUBLIC_TEST_MARKER'}}
        self.assertNotIn('NONPUBLIC_TEST_MARKER',json.dumps(host.public_event(json.dumps(invalid).encode())))

    def test_new_scene_requires_verified_post_freeze_release(self):
        data={'id':'novel_trial','kind':'new_scene','budget':{'max_seconds':1200}}
        raw=b'{"fixture":"synthetic"}'
        with patch.object(host,'codex_argv',return_value=['node','entry']), \
             patch.object(host,'_inputs',return_value=(raw,b'public prompt',data)), \
             patch.object(host,'_runtime',return_value={}), \
             patch.object(host,'_git',return_value=('a'*40+'\n').encode()):
            with self.assertRaisesRegex(ValueError,'release'):
                host._recipe(Path.cwd(),'workspace/runs/obs','a'*40,'gpt-6.3-astra',
                             'workspace/trial/new.json','workspace/trial/prompt.txt',1200)

    def test_allowed_public_stream_stays_usable(self):
        e=[host.public_event(json.dumps(row).encode()) for row in stream()]
        self.assertFalse(host.telemetry(e)['issues'])

if __name__=='__main__':unittest.main()
