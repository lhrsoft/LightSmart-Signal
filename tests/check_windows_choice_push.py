"""在隔离临时目录验证真实选择事件的端到端分流，不连服务器或读取本机凭据。"""
import json
from contextlib import closing
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


SRC = Path(__file__).resolve().parents[1] / 'windows' / 'src'
sys.path.insert(0, str(SRC))
import configurator
import device
import resume
import ring_client as ring
import ring_desktop


class ChoiceNotificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.single = ('cn', 'ls_key_' + 'x'*43, 'sg-'+'1'*32)
        self.ring = (*self.single[:2], 'sg-'+'2'*32, 'LS-SG02')
        self.pair = (*self.ring, self.single[2])
        self.cfg = self.pair
        self.vault = 12
        self.requests = []
        self.answer = 'accepted'
        self.server_reads = []
        self.capabilities = dict(phonePush=True, signalChoiceVersion=1, signalChoiceQuestionMaxLength=240)

        def read(meta=None, *, allow_ring=False):
            if meta is not None:
                meta['vault'] = self.vault
            return self.cfg if allow_ring else device.single_config(self.cfg)

        def api(region, key, path, body=None, **kwargs):
            if path == 'server':
                self.server_reads.append((region, key, body))
                return self.capabilities.copy()
            self.requests.append((path, body))
            return {'channels': {'phonePush': self.answer}}

        self.child = self.mock(subprocess, 'Popen')
        self.mock(device, 'STATE', self.base)
        self.mock(configurator, 'RECEIPT', self.base / 'setup.json')
        self.mock(configurator, 'written', lambda: self.vault)
        self.mock(device, 'load', read)
        self.mock(device, 'api', api)
        self.mock(device, 'HTTPSConnection', None)
        self.mock(device, 'adv', None)
        self.single_send = self.mock(device, 'send', return_value='queued')
        self.mock(resume, 'ensure')
        self.mock(ring, 'DATA', self.base / 'ring-data')
        self.mock(ring, 'ensure_worker')
        self.ring_send = self.mock(ring, 'deliver')
        database = ring.database
        self.mock(ring, 'database', lambda: database(ring.DATA))
        with closing(ring.database()) as db:
            ring.configure(db, ring.target(ring_desktop.settings(self.cfg)))
            db.execute('UPDATE local_ring SET enabled=1')
            db.commit()
        self.roster = [dict(id=c[2], ring=len(c)==4, state='ready', name='Lamp')
                       for c in device.targets(self.cfg)]
        self.mock(device, 'discover', return_value=self.roster)
        device.remember_choice(self.cfg, self.roster)
        hooks = runpy.run_path(str(SRC / '__main__.py'))
        self.route = hooks['route_hook']
        self.deliver = hooks['deliver_choice']

    def mock(self, target, name, *args, **kwargs):
        p = patch.object(target, name, *args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def ask(self, call='first', **changes):
        event = dict(hook_event_name='PostToolUse', session_id='session', turn_id='turn',
                     tool_name='functions.request_user_input_async', tool_use_id=call,
                     tool_response={'output': '{"accepted":true}'},
                     tool_input={'questions': [{'title':'private-question','options':['private-option']}] * 2})
        self.route(self.cfg, dict(event, **changes))

    def preview(self, state='question'):
        cfg = self.cfg
        values = dict(region=cfg[0], deviceId=cfg[2], singleId=cfg[4] if len(cfg)==5 else '',
                      state=state, previewRevision=str(self.vault))
        result = configurator.run('preview_mode', values)
        self.assertEqual(result['result'], 'ok')
        self.assertIs(result['questionPreview'], state=='question')
        self.assertIs(configurator.run('status', {})['questionPreview'], state=='question')

    def choices(self, *titles, call='first'):
        self.ask(call, tool_input={'questions':[{'title':t, 'options':['private-option']} for t in titles]})

    @staticmethod
    def block(call='first', positions=(0, 1)):
        items = [{'questionItemId':json.dumps(['request_user_input_async',call,i])} for i in positions]
        return '<send_user_message_question_reply>'+json.dumps(items)+'</send_user_message_question_reply>'

    def submit(self, prompt, session='session', turn='turn'):
        self.route(self.cfg, dict(hook_event_name='UserPromptSubmit',session_id=session,turn_id=turn,
                                  prompt=prompt))

    def reply(self):
        self.submit(self.block(), turn='other')

    def assert_lights(self, pending, *states):
        # 通知会核对两路。任一库遗漏回复，都可能让已撤销的提醒再次发出。
        with closing(ring.database()) as db:
            lamp, source = db.execute('SELECT lamp,source FROM local_ring WHERE enabled=1').fetchone()
            tasks, excess = ring.tasks_for(db, lamp, source, time.time())
            self.assertEqual(excess, 0)
            self.assertCountEqual([task['state'] for task in tasks], states)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM questions WHERE answered=0').fetchone()[0], pending)
        with closing(sqlite3.connect(self.base/'activity.sqlite')) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM questions WHERE answered=0').fetchone()[0], pending)
            expected = 'waiting' if 'waiting' in states else 'working'
            self.assertEqual(db.execute('SELECT phase FROM desired WHERE id=1').fetchone(), (expected,))
            self.assertEqual(self.single_send.call_args.args[1], expected)

    def run_worker(self, i=-1):
        spawn = self.child.call_args_list[i]
        command = spawn.args[0]
        self.assertEqual(command[-2], '--choice')
        self.assertRegex(command[-1], '^[0-9a-f]{64}$')
        self.assertNotIn(self.single[1], str(command))
        self.assertNotIn('private-', str(spawn))
        pipe = self.child.return_value.stdin
        payload = b''
        if spawn.kwargs.get('stdin') == subprocess.PIPE and pipe.write.called:
            payload = pipe.write.call_args.args[0]
            self.assertIsInstance(payload, bytes)
            self.assertNotIn(b'private-option', payload)
            self.assertNotIn(self.single[1].encode(), payload)
        self.deliver(command[-1], payload)
        with closing(sqlite3.connect(self.base/'notices.sqlite')) as db:
            return db.execute('SELECT result FROM notices WHERE card=?', (command[-1],)).fetchone()[0]

    def test_explicit_generic_two_lights_two_questions_one_notice(self):
        self.preview('generic')
        self.assertIs(configurator.run('status', {})['questionPreview'], False)
        self.ask()
        self.ask()
        self.assertEqual(self.child.call_count, 1)
        self.assertEqual(self.run_worker(), 'accepted')
        self.run_worker()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0][0], 'devices/'+self.ring[2]+'/signal-choice')
        self.assertEqual(list(self.requests[0][1]), ['eventID'])
        self.assertFalse(self.server_reads)
        self.assertNotIn('private-', str(self.child.return_value.stdin.write.call_args))
        self.assertTrue(self.single_send.called and self.ring_send.called)
        self.assertNotIn('private-', str(self.requests))
        self.assertNotIn(b'private-', (self.base/'notices.sqlite').read_bytes())

    def test_questions_share_one_notice_without_argv_options_or_storage(self):
        self.assertIs(configurator.run('status', {})['questionPreview'], True)
        self.assertFalse((self.base/'choice-preview.json').exists())
        titles = ['private-first 要继续吗？', 'private-second 选择哪个颜色？']
        self.choices(*titles)
        self.choices(*titles)
        self.child.assert_called_once()
        self.assertEqual(self.child.call_args.kwargs['stdin'], subprocess.PIPE)
        self.child.return_value.stdin.write.assert_called_once()
        self.child.return_value.stdin.close.assert_called_once()
        self.assertEqual(self.run_worker(), 'accepted')
        self.run_worker()
        self.assertEqual(self.server_reads, [('cn', None, None)])
        self.assertEqual(len(self.requests), 1)
        path, body = self.requests[0]
        self.assertEqual(path, 'devices/'+self.ring[2]+'/signal-choice')
        self.assertEqual(set(body), {'eventID','question'})
        self.assertEqual(body['eventID'], self.child.call_args.args[0][-1])
        for title in titles:
            self.assertEqual(body['question'].count(title), 1)
        self.assertNotIn('private-option', body['question'])
        self.assertEqual(len(body['question'].splitlines()), 1)
        for file in self.base.rglob('*'):
            if file.is_file():
                data = file.read_bytes()
                self.assertNotIn(b'private-', data, file.name)
                self.assertNotIn(self.single[1].encode(), data, file.name)

    def test_partial_answer_skips_original_index_and_free_text(self):
        self.preview()
        self.ask(tool_input=json.dumps({'questions':[
            {'title':'private-free'},
            {'title':'private-first', 'options':['private-option']},
            {'title':'private-second 选哪款？', 'options':['private-option']},
        ]}))
        self.submit(self.block(positions=(1,)))
        self.assertEqual(self.run_worker(), 'accepted')
        self.assertEqual(self.requests[0][1]['question'], 'private-second 选哪款？')
        self.assertNotIn(b'private-free', self.child.return_value.stdin.write.call_args.args[0])
        self.assert_lights(1, 'waiting')

    def test_old_service_gets_only_an_event_id(self):
        self.preview()
        del self.capabilities['signalChoiceQuestionMaxLength']
        self.choices('private-title')
        self.assertEqual(self.run_worker(), 'accepted')
        self.assertEqual(self.server_reads, [('cn', None, None)])
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0][1], {'eventID':self.child.call_args.args[0][-1]})

    def test_stale_window_and_invalid_setting_cannot_enable_preview(self):
        self.preview('generic')
        values = dict(region=self.cfg[0], deviceId=self.cfg[2], singleId=self.cfg[4],
                      state='question', previewRevision=str(self.vault))
        for altered in (dict(region='us'), dict(singleId=''), dict(deviceId=self.cfg[4]),
                        dict(state='yes'), dict(previewRevision=str(self.vault-1))):
            result = configurator.run('preview_mode', dict(values, **altered))
            self.assertNotEqual(result['result'], 'ok')
            self.assertIs(configurator.run('status', {})['questionPreview'], False)
        self.preview()
        (self.base/'choice-preview.json').write_bytes(b'{"mode":"question",')
        self.assertIs(configurator.run('status', {})['questionPreview'], False)
        self.assertFalse(self.server_reads or self.requests)
        self.single_send.assert_not_called()
        self.ring_send.assert_not_called()
        self.choices('private-choice')
        self.assertEqual(self.run_worker(), 'accepted')
        self.assertEqual(list(self.requests[0][1]), ['eventID'])
        self.assertFalse(self.server_reads)

    def test_answer_while_reading_server_capabilities_cancels_notification(self):
        self.preview()
        self.choices('private-choice')
        def read(*args, **kwargs):
            self.reply()
            return self.capabilities.copy()
        with patch.object(device, 'api', side_effect=read) as service:
            self.assertEqual(self.run_worker(), 'cancelled')
            service.assert_called_once()
            self.assertEqual(service.call_args.args, ('cn', None, 'server'))
        self.assert_lights(0, 'working')

    def test_revoke_preview_while_notification_is_queued(self):
        self.preview()
        self.choices('private-queued')
        self.preview('generic')
        self.run_worker()
        for _, body in self.requests:
            self.assertEqual(set(body), {'eventID'})
        self.assertNotIn('private-queued', str(self.requests))

    def test_preview_bound_to_saved_credentials(self):
        self.preview()
        self.choices('private-vault')
        self.vault += 1
        self.assertIs(configurator.run('status', {})['questionPreview'], True)
        self.assertEqual(self.run_worker(), 'cancelled')
        self.assertFalse(self.requests)
        self.assertFalse(self.server_reads)

    def test_default_for_new_connection_and_generic_for_saved_connection(self):
        self.preview('generic')
        self.assertFalse(device.question_preview(self.vault))
        self.vault += 1
        self.assertTrue(configurator.run('status', {})['questionPreview'])
        device.remember_choice(self.cfg, self.roster)
        self.choices('是否继续？')
        self.assertEqual(self.run_worker(), 'accepted')
        self.assertEqual(self.requests[0][1]['question'], '是否继续？')

    def test_invalid_preference_never_defaults_to_text(self):
        path = self.base/'choice-preview.json'
        for value in (None, {}, {'revision':'invalid','mode':'question'},
                      {'revision':'12','mode':'other'}, {'revision':'0','mode':'question'}):
            path.write_text(json.dumps(value), encoding='ascii')
            self.assertFalse(device.question_preview(self.vault))
        path.unlink()
        self.assertTrue(device.question_preview(self.vault))
        for revision in (0, -1, None, True, '12'):
            self.assertFalse(device.question_preview(revision))

    def test_default_missing_title_uses_generic(self):
        self.ask(tool_input={'questions':[{'options':['private-option']}]})
        self.assertEqual(self.run_worker(), 'accepted')
        self.assertEqual(list(self.requests[0][1]), ['eventID'])
        self.assertFalse(self.server_reads)

    def test_preview_on_single_light_is_single_line_and_limited_by_code_points(self):
        self.cfg = self.single
        device.remember_choice(self.cfg, self.roster)
        self.choices('private-start\r\n'+'灯💡'*160+'private-end')
        self.assertEqual(self.run_worker(), 'accepted')
        self.assertEqual(self.requests[0][0], 'devices/'+self.single[2]+'/signal-choice')
        text = self.requests[0][1]['question']
        self.assertIn('private-start', text)
        self.assertIn('灯💡', text)
        self.assertNotIn('private-end', text)
        self.assertLessEqual(len(text), 240)
        self.assertEqual(len(text.splitlines()), 1)

    def test_preview_does_not_expose_key_in_question(self):
        self.preview()
        self.choices('可以使用 '+self.single[1]+' 吗？')
        self.run_worker()
        self.assertNotIn(self.single[1], str(self.requests))
        self.assertNotIn(self.single[1].encode(), (self.base/'notices.sqlite').read_bytes())

    def test_private_values_never_enter_pipe(self):
        self.preview()
        for n, text in enumerate(('请确认验证码 123456 是否正确？', '请使用Bearer example 继续吗？',
                                  '临时密码 abc123 可以用吗？', '验证码１２３４是什么？', '密钥：fake-key')):
            self.choices(text, call='private'+str(n))
            self.assertEqual(self.run_worker(), 'accepted')
            self.assertEqual(list(self.requests[-1][1]), ['eventID'])
        self.child.return_value.stdin.write.assert_not_called()
        self.assertFalse(self.server_reads)

    def test_notification_queued_before_light_network_io(self):
        sent = []
        def observe(*args, **kwargs):
            sent.append(self.child.call_count)
            return 'queued'
        self.single_send.side_effect = self.ring_send.side_effect = observe
        self.preview()
        self.ask(tool_input={'questions':[{'question':'是否更新？','options':['private-option']}]})
        self.assertEqual(sent, [1, 1])
        self.assertEqual(self.run_worker(), 'accepted')
        self.assertEqual(self.requests[0][1]['question'], '是否更新？')
        self.reply()
        self.cfg = self.single
        device.remember_choice(self.cfg, self.roster)
        self.ask('single', session_id='another', turn_id='single')
        self.assertEqual(self.child.call_count, 2)
        self.assertEqual(sent[-1], 2)

    def test_unrelated_or_unaccepted(self):
        self.ask(tool_name='other')
        self.ask(tool_response={'accepted':False})
        self.ask(tool_input={'questions':[{'title':'text only'}]})
        self.child.assert_not_called()

    def test_early_answer_and_replay(self):
        self.reply()
        self.ask()
        self.ask()
        self.child.assert_not_called()

    def test_answer_before_delivery(self):
        self.ask()
        self.reply()
        self.assertEqual(self.run_worker(), 'cancelled')
        self.assertFalse(self.requests)

    def test_adjacent_reply_blocks_and_followup_resume_both_active_tasks(self):
        self.route(self.cfg, dict(hook_event_name='Stop', session_id='finished', turn_id='past'))
        self.submit('开始任务', session='parallel')
        self.ask()
        self.ask('second')
        self.assert_lights(4, 'working', 'waiting', 'done')
        self.submit(self.block()+'\n'+self.block('second')+'\n请接着处理余下步骤')
        self.assert_lights(0, 'working', 'working', 'done')
        self.assertEqual(self.child.call_count, 2)
        self.assertEqual([self.run_worker(i) for i in (0, 1)], ['cancelled', 'cancelled'])
        self.assertFalse(self.requests)

    def test_explicit_choice_dismisses_only_the_unique_card_in_this_turn(self):
        for i, text in enumerate(('继续', '取消', '跳过')):
            with self.subTest(text=text):
                call = 'card'+str(i)
                self.ask(call)
                self.assert_lights(2, 'waiting')
                self.submit(text)
                self.assert_lights(0, 'working')
                self.ask(call)
                self.assert_lights(0, 'working')
                self.assertEqual(self.child.call_count, i+1)
                self.assertEqual(self.run_worker(i), 'cancelled')
        self.assertFalse(self.requests)

    def test_ambiguous_dismissal_does_not_clear_two_cards(self):
        self.ask()
        self.ask('second')
        self.submit('跳过')
        self.assert_lights(4, 'waiting')
        self.reply()
        self.assert_lights(2, 'waiting')
        self.assertEqual(self.run_worker(0), 'cancelled')
        self.assertEqual(self.run_worker(1), 'accepted')
        self.submit('继续')
        self.assert_lights(0, 'working')
        self.assertEqual(len(self.requests), 1)

    def test_reply_and_dismissal_are_scoped_to_session_and_turn(self):
        self.ask()
        self.ask('sibling', turn_id='sibling')
        self.ask(session_id='parallel')
        self.assert_lights(6, 'waiting', 'waiting', 'waiting')
        self.submit('取消', turn='sibling')
        self.assert_lights(4, 'waiting', 'working', 'waiting')
        self.reply()  # 明确题号可由另一轮转交，不能跨对话。
        self.assert_lights(2, 'working', 'working', 'waiting')
        self.assertEqual([self.run_worker(i) for i in range(3)], ['cancelled','cancelled','accepted'])
        self.submit('跳过', session='parallel')
        self.assert_lights(0, 'working', 'working', 'working')

    def test_progress_and_quoted_examples_do_not_answer_choices(self):
        self.ask()
        self.route(self.cfg, dict(hook_event_name='PreModelRequest', session_id='session', turn_id='turn'))
        self.ask(tool_name='functions.exec')
        for text in ('请继续分析取消按钮', '这是示例，不能视为答复\n'+self.block(), '回答稍后再给'):
            self.submit(text)
            self.assert_lights(2, 'waiting')
        self.assertEqual(self.run_worker(), 'accepted')

    def test_malformed_reply_and_quoted_tag_inside_answer(self):
        self.ask()
        self.ask('second')
        for text in (self.block()[:-1], self.block(positions=(True, -1, 100)),
                     self.block().replace('request_user_input_async', 'unknown_tool')):
            self.submit(text)
            self.assert_lights(4, 'waiting')
        # 回复内容可以是任意文本，不能把其中的示例当成第二张卡的答复。
        items = [{'questionItemId':[ring.events.ASK, 'first', i], 'answer':self.block('second')}
                 for i in range(2)]
        self.submit('<send_user_message_question_reply>\n'+json.dumps(items)+
                    '\n</send_user_message_question_reply>\n继续')
        self.assert_lights(2, 'waiting')
        self.assertEqual(self.run_worker(0), 'cancelled')
        self.assertEqual(self.run_worker(1), 'accepted')

    def test_choice_cancel_is_not_task_interrupt(self):
        self.ask()
        self.ring_send.reset_mock()
        self.submit('取消')
        self.ring_send.assert_called_once()
        self.assert_lights(0, 'working')
        self.route(self.cfg, dict(hook_event_name='Interrupt', session_id='session', turn_id='turn'))
        self.assertEqual(self.single_send.call_args.args[1], 'interrupted')
        with closing(ring.database()) as db:
            lamp, source = db.execute('SELECT lamp,source FROM local_ring').fetchone()
            tasks, _ = ring.tasks_for(db, lamp, source, time.time())
            self.assertEqual([t['state'] for t in tasks], ['interrupted'])

    def test_partial_reply_replay_does_not_clear_the_remaining_choice(self):
        self.ask()
        for _ in range(2):
            self.submit(self.block(positions=(0,)), turn='other')
            self.ask()
            self.assert_lights(1, 'waiting')
        self.submit(self.block(positions=(1,)), turn='other')
        self.reply()
        self.assert_lights(0, 'working')
        self.assertEqual(self.child.call_count, 1)
        self.assertEqual(self.run_worker(), 'cancelled')
        self.assertFalse(self.requests)

    def test_changed_vault(self):
        self.ask()
        self.vault += 1
        self.assertEqual(self.run_worker(), 'cancelled')
        self.assertFalse(self.requests)

    def test_changed_roster(self):
        self.ask()
        self.roster[0]['name'] = 'Changed'
        self.assertEqual(self.run_worker(), 'choose_device')
        self.assertFalse(self.requests)

    def test_single_already_orange_new_card(self):
        self.cfg = self.single
        device.remember_choice(self.cfg, self.roster)
        self.ask()
        self.run_worker()
        self.ask('second', turn_id='another')
        self.run_worker()
        self.assertEqual(len(self.requests), 2)
        self.assertNotEqual(self.requests[0][1], self.requests[1][1])
        self.assertEqual(self.single_send.call_count, 1)
        self.ring_send.assert_not_called()

    def test_ring_only_and_no_subscription(self):
        self.cfg = self.ring
        device.remember_choice(self.cfg, self.roster)
        self.answer = 'not_enabled'
        self.ask()
        self.assertEqual(self.run_worker(), 'not_enabled')
        self.assertIn('question', self.requests[0][1])
        self.single_send.assert_not_called()
        self.ring_send.assert_called_once()
        self.assertEqual(len(self.requests), 1)

    def test_phone_failure_does_not_repeat_lights(self):
        self.ask()
        with patch.object(device, 'api', side_effect=TimeoutError):
            self.assertEqual(self.run_worker(), 'unknown')
        self.assertEqual(self.run_worker(), 'unknown')
        self.assertFalse(self.requests)
        self.ring_send.assert_called_once()
        self.single_send.assert_called_once()


if __name__ == '__main__':
    unittest.main()
