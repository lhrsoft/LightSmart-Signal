"""双灯任务完成、按灭后唤醒和旧版升级。只读写临时库，无硬件、网络或后台进程。"""
from contextlib import closing
from pathlib import Path
import runpy
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / 'windows' / 'src'
sys.path.insert(0, str(SRC))
import device
import resume
import ring_client as ring
import ring_desktop


class Completion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.data = root / 'ring-data'
        self.clock = 1800000000.
        self.cfg = ('cn', 'ls_key_' + 'x'*43, 'sg-'+'2'*32, 'LS-SG02', 'sg-'+'1'*32)
        self.settings = ring_desktop.settings(self.cfg)
        self.lamp = ring.target(self.settings)
        self.sent = []
        self.packets = []
        self.suppress = set()
        self.mock(ring.time, 'time', lambda: self.clock)
        self.mock(device, 'STATE', root)
        self.mock(device, 'load', lambda *_args, **_kwargs: device.single_config(self.cfg))
        self.mock(device, 'send', self.send)
        self.mock(device, 'HTTPSConnection', None)
        self.mock(resume, 'ensure')
        self.mock(ring, 'HTTPSConnection', None)
        self.mock(ring, 'ensure_worker')
        self.mock(ring, 'DATA', self.data)
        database = ring.database
        self.mock(ring, 'database', lambda: database(self.data))
        self.db = ring.database()
        self.addCleanup(self.db.close)
        ring.configure(self.db, self.lamp)
        self.hooks = runpy.run_path(str(SRC / '__main__.py'))
        self.route = self.hooks['route_lights']

    def mock(self, target, name, *args):
        hook = patch.object(target, name, *args)
        self.addCleanup(hook.stop)
        return hook.start()

    def send(self, cfg, state, receipt):
        self.assertEqual(cfg[2], self.cfg[4])
        self.sent.append(state)
        return 'queued'

    def transport(self, settings, path, packet):
        self.packets.append(packet)
        tasks = [t for t in packet['tasks'] if t['id'] not in self.suppress]
        slots = ''.join(ring.STATES[t['state']] for t in tasks).ljust(24, '0')
        return dict(slots=slots, ringVersion=1, online=True, maxSources=4, overflow=0,
                    activeSources=1, range=dict(start=1, count=24, mode='auto'),
                    assigned=[dict(id=t['id'], slot=i+1) for i,t in enumerate(tasks)])

    def snapshot(self, advance=0):
        self.clock += advance
        self.assertTrue(ring.deliver(self.db, self.settings, self.clock, self.transport))
        return self.packets[-1]['tasks']

    def event(self, name, session='a', turn='1', **kwargs):
        self.clock += 1
        data = dict(session_id=session, turn_id=turn, hook_event_name=name, **kwargs)
        self.route(self.cfg, data)
        return data

    def test_two_tasks_and_identical_renewals(self):
        self.event('UserPromptSubmit')
        self.event('UserPromptSubmit','b')
        ids = {t['id'] for t in self.snapshot()}
        self.event('Stop')
        self.assertEqual(self.sent[-1], 'working')
        self.assertCountEqual([t['state'] for t in self.snapshot(31)], ['working','done'])
        self.event('Stop','b')
        self.assertEqual(self.sent[-1], 'done')
        count = len(self.sent)
        expected = self.snapshot()
        self.assertTrue(self.packets[-1]['retainDone'])
        self.assertEqual({t['id'] for t in expected}, ids)
        self.assertEqual([t['state'] for t in expected], ['done','done'])
        self.event('Stop','b')
        self.event('PreModelRequest')
        for step in (16,31,31,31,31):
            self.assertEqual(self.snapshot(step), expected)
            self.assertNotIn('taskDisplay', self.packets[-1])
        self.assertEqual(len(self.sent), count)
        self.assertEqual(self.hooks['status']()['active'], 0)

    def test_reuse_conversation_and_wake_after_local_button(self):
        self.event('UserPromptSubmit')
        self.event('Stop')
        self.event('UserPromptSubmit','b')
        self.event('Stop','b')
        both = {t['id'] for t in self.snapshot()}
        self.event('UserPromptSubmit',turn='2')
        after = self.snapshot()
        self.assertEqual(len(both & {t['id'] for t in after}), 1)
        self.assertCountEqual([t['state'] for t in after], ['working','done'])
        self.assertEqual(self.sent[-1], 'working')
        # 模拟已按灭的旧灯位在收到新任务后从服务器分配结果中退出。
        self.suppress = both
        self.event('UserPromptSubmit','c')
        self.snapshot()
        self.assertEqual([t['state'] for t in self.snapshot(31)], ['working','working'])
        self.assertNotIn('retainDone',self.packets[-1])
        self.assertEqual(self.sent[-2:], ['working','working'])
        n = len(self.sent)
        self.event('PreModelRequest','c')
        self.event('UserPromptSubmit','c')
        self.assertEqual(len(self.sent), n)

    def test_missed_stop_matches_exact_turn_only(self):
        self.event('UserPromptSubmit')
        self.event('UserPromptSubmit','b')
        self.clock += 5
        ring.accept(self.db, dict(session_id='a',turn_id='1',hook_event_name='Stop'), self.clock)
        self.event('PreModelRequest','b')
        self.assertEqual(self.hooks['status']()['active'], 1)
        self.assertEqual(self.sent[-1],'working')
        self.event('Stop','b')
        self.assertEqual(self.sent[-1],'done')
        self.assertEqual(self.hooks['status']()['active'], 0)

    def test_idle_worker_does_not_mask_done_or_cancel_pending_choice(self):
        single = self.hooks['dispatch']
        single(dict(session_id='lost',turn_id='1',hook_event_name='UserPromptSubmit'))
        self.clock += 1801
        self.assertEqual(self.hooks['status']()['active'],0)
        self.event('UserPromptSubmit')
        self.event('Stop')
        self.assertEqual(self.sent[-1],'done')
        single(dict(session_id='q',turn_id='2',hook_event_name='PostToolUse',
                    tool_name='request_user_input_async',tool_use_id='call',
                    tool_response={'accepted':True}, tool_input={'questions':[{'options':['yes']}]}))
        self.clock += 1900
        self.event('UserPromptSubmit','b')
        self.event('Stop','b')
        self.assertEqual(self.sent[-1],'waiting')
        self.assertEqual(self.hooks['status']()['waiting'],1)

    def test_stop_of_helper_and_interruption(self):
        self.event('UserPromptSubmit')
        self.event('Stop',agent_id='helper')
        self.assertEqual(self.snapshot()[0]['state'],'working')
        self.event('Interrupt')
        self.assertEqual(self.sent[-1],'interrupted')
        self.assertEqual(self.snapshot()[0]['state'],'interrupted')
        self.assertEqual(self.snapshot(16),[])

    def test_upgrade_does_not_replay_history_or_cross_lamps(self):
        self.event('Stop','old')
        self.clock += ring.IDLE+1
        self.event('Stop')
        self.event('Stop',turn='2')
        self.event('Stop','b')
        self.event('UserPromptSubmit','b',turn='2')
        self.snapshot()
        with self.db:
            self.db.execute('DROP TABLE retained')
        with closing(ring.database()) as upgraded:
            rows = upgraded.execute('SELECT session,turn FROM retained').fetchall()
            self.assertEqual(rows,[(ring.events.fingerprint('a'),ring.events.fingerprint('2'))])
            ring.configure(upgraded,'new-light')
            self.assertEqual(upgraded.execute('SELECT count(*) FROM retained').fetchone()[0],0)

    def test_retention_is_bounded_and_released_on_disconnect(self):
        for i in range(26):
            self.event('Stop',str(i))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM retained').fetchone()[0], 24)
        self.event('UserPromptSubmit','running')
        self.assertEqual(self.snapshot()[0]['state'], 'working')
        self.assertEqual(len(self.packets[-1]['tasks']),24)
        def leave(settings,path,packet):
            self.assertFalse(packet['online'])
            self.assertEqual(packet['tasks'],[])
            return dict(slots='0'*24,ringVersion=1,maxSources=4,activeSources=0,range=None)
        self.assertTrue(ring.disconnect(self.db,self.settings,self.clock,leave))
        self.assertEqual(self.db.execute('SELECT count(*) FROM retained').fetchone()[0],0)


if __name__ == '__main__':
    unittest.main()
