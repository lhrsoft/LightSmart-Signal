"""仅用模拟事件和本机临时库，验证两台主机、计划、Windows 用户加密和隐私切换。"""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'windows/src'))
import configurator
import device
import ring_client as ring
import ring_desktop as desktop
import task_details as cards


class TaskDetailTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.cfg = ('cn', 'ls_key_'+'a'*43, 'sg-'+'b'*32, 'LS-SG02')
        self.settings = desktop.settings(self.cfg)
        self.lamp = ring.target(self.settings)
        self.t = 1700000000
        self.vault = 456
        self.root = self.home/'ring-data'
        self.db = ring.database(self.root)
        stack.callback(self.db.close)
        ring.configure(self.db,self.lamp)
        self.source = self.db.execute('SELECT source FROM local_ring').fetchone()[0]
        def load(meta=None, **kw):
            if meta is not None:
                meta['vault'] = self.vault
            return self.cfg
        stack.enter_context(patch.dict(os.environ, CODEX_HOME=str(self.home)))
        stack.enter_context(patch.multiple(device, load=load, STATE=self.home, HTTPSConnection=None, adv=None))
        stack.enter_context(patch.multiple(configurator, written=lambda: self.vault, RECEIPT=self.home/'fake'))
        stack.enter_context(patch.multiple(ring, DATA=self.root, HTTPSConnection=None, database=lambda: self.db))
        stack.enter_context(patch.object(cards, '_capability', {}))
        self.event = dict(session_id='a'*32,turn_id='turn',hook_event_name='UserPromptSubmit',prompt='not-for-export')
        self.parts = [dict(start=i,count=12,mode='auto') for i in (1,13)]
        self.plan = dict(ringVersion=1,activeSources=2,maxSources=4,online=True,ranges=self.parts,
                         slots='1'+'0'*11+'2'+'0'*11,taskDetailsVersion=1,taskDetails=[
                         dict(ref='c'*32,slot=1,state='working',source=1,completed=1,total=2,title='Build'),
                         dict(ref='d'*32,slot=13,state='waiting',source=2,question='是否继续？'),
                         dict(ref='e'*32,slot=0,state='working',source=2)])
    def accept(self, **kw):
        return ring.accept(self.db, dict(self.event,**kw), self.t)
    def item(self):
        return ring.tasks_for(self.db, self.lamp, self.source, self.t, cards.revision(self.lamp))[0][0]
    def choice(self):
        return self.accept(hook_event_name='PostToolUse',tool_name='functions.request_user_input_async',
            tool_input={'questions':[{'title':x,'options':['not-for-export']} for x in ('选择部署环境？','确认发布？')]},
            tool_use_id='card',tool_response={'accepted':True})
    def test_title_lookup_dpapi_and_plan(self):
        (self.home/'session_index.jsonl').write_text(json.dumps({'id':'a'*32,'thread_name':'任务标题'})+'\n','utf8')
        self.accept()
        details = dict(title='任务标题',startedAt=self.t,completed=1,total=2,step='运行测试')
        self.assertEqual(self.accept(hook_event_name='PostToolUse',tool_name='update_plan',
            tool_input={'plan':[dict(status='completed',step='done'),dict(status='in_progress',step='运行测试')]}),'plan')
        self.assertEqual(self.item()['detail'],details)
        self.assertNotIn('任务标题'.encode(),(self.root/'tasks.sqlite').read_bytes())
        self.assertNotIn('not-for-export',str(self.item()))
        self.accept(hook_event_name='Stop')
        self.assertEqual(self.item()['state'],'done')
        self.assertNotIn('step',self.item()['detail'])
    def test_only_pending_questions(self):
        self.accept()
        self.choice()
        self.assertIn('选择部署环境？',self.item()['detail']['question'])
        self.assertNotIn('not-for-export',str(self.item()))
        reply=json.dumps([dict(questionItemId=json.dumps([ring.events.ASK,'card',0]),answer='hidden')])
        self.accept(turn_id='reply',prompt='<send_user_message_question_reply>'+reply+'</send_user_message_question_reply>')
        self.assertEqual(self.item()['detail']['question'],'确认发布？')
        self.assertNotIn('确认发布'.encode(),(self.root/'tasks.sqlite').read_bytes())
        self.accept(prompt='取消')
        self.assertEqual(self.item()['state'],'working')
        self.assertNotIn('question',self.item()['detail'])
    def test_generic_removes_and_never_revives_old_text(self):
        self.accept(thread_name='Private')
        self.choice()
        with patch.object(ring,'database',side_effect=lambda: self._reopen()):
            for enabled in (False,True):
                out = dict(previewRevision=str(self.vault))
                values = dict(out,deviceId=self.cfg[2], region='cn',state='question' if enabled else 'generic',shareTasks=enabled)
                configurator.preview_mode(self.cfg,values,out)
                self.assertEqual(out['shareTasks'], enabled)
                self.assertNotIn('detail',self.item())
    def _reopen(self):
        import sqlite3
        return sqlite3.connect(self.root/'tasks.sqlite')
    def test_security(self):
        self.accept(thread_name='password=demo')
        self.assertEqual(self.item()['detail'],{'startedAt':self.t})
        self.vault += 1
        self.assertNotIn('detail',self.item())
        with patch.object(cards,'protect',side_effect=OSError()):
            self.choice()
        self.assertEqual(self.item()['state'],'waiting')
        self.assertNotIn('detail',self.item())
    def test_no_invented_progress_or_child(self):
        tool = dict(hook_event_name='PostToolUse',tool_name='update_plan',
                    tool_input=dict(plan=[dict(step='x',status='completed')]))
        self.assertFalse(self.accept(**tool))
        self.accept()
        self.assertFalse(self.accept(**tool,agent_id='extra'))
        self.assertFalse(self.accept(**tool,tool_response=dict(success=False)))
        self.assertEqual(self.item()['detail'],dict(startedAt=self.t))
    def test_two_hosts_and_mask(self):
        rows = cards.listing(self.plan,True,{'c'*32})
        self.assertEqual([x['local'] for x in rows],[True,False,False])
        self.assertEqual(rows[1]['question'],'是否继续？')
        generic=cards.listing(self.plan,False,set())
        self.assertEqual(len(generic),3)
        self.assertNotIn('question',generic[1])
        self.assertNotIn('title',generic[0])
        with patch.object(device,'question_preview',return_value=False),patch.object(device,'api',return_value=self.plan) as api:
            view,_=desktop.read_plan(self.cfg,revision=self.vault)
            self.assertNotIn('?',api.call_args.args[2])
            self.assertNotIn('taskDetails',view)
        self.plan['taskDetails'][1]['source']=1
        self.assertEqual(cards.listing(self.plan,True,set()),[])
    def test_unsupported_server_and_untrusted_response(self):
        def api(region, key, path, **kw):
            if path=='server':
                self.assertIsNone(key)
                return {}
            self.assertNotIn('?',path)
            return {k:v for k,v in self.plan.items() if not k.startswith('taskDetails')}
        with patch.object(device,'api',api):
            view,_ = desktop.read_plan(self.cfg,revision=self.vault)
            self.assertNotIn('taskDetails',view)
        self.plan['taskDetails'][0].update(total=0,question='stale')
        first=cards.listing(self.plan,True,set())[0]
        self.assertNotIn('completed',first)
        self.assertNotIn('question',first)
    def test_receipt_maps_local_tasks_by_reference(self):
        self.accept(thread_name='Build')
        def send(s,path,body):
            self.assertEqual(body['tasks'][0]['detail']['title'],'Build')
            return dict(self.plan, range=self.parts[0], overflow=0, assigned=[
                dict(id=body['tasks'][0]['id'],ref='c'*32,slot=1)])
        ring.deliver(self.db,self.settings,self.t,send)
        self.assertEqual(desktop.local_refs(self.cfg,self.t),{'c'*32})
        self.assertFalse(desktop.local_refs(self.cfg,self.t+91))
        with patch.object(device,'api',side_effect=[{'signalTaskDetailsVersion':1},self.plan]) as get:
            view,_ = desktop.read_plan(self.cfg,now=self.t,revision=self.vault)
            self.assertTrue(get.call_args.args[2].endswith('?details=1'))
            self.assertEqual(view['taskDetailsVersion'],1)
            self.assertTrue(view['taskDetails'][0]['local'])
            self.assertEqual(view['taskDetails'][1]['question'],'是否继续？')


if __name__=='__main__':
    unittest.main()
