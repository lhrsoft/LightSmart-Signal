"""Windows 配置器的灯环显示回归，仅用临时数据库和模拟网络。"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


def main():
    # 独立进程运行，避免同名独立版客户端被导入。
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows" / "src"))
    import device
    import configurator
    import ring_client as ring
    import ring_desktop as desktop

    class Display(unittest.TestCase):
        def setUp(self):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            root = Path(tmp.name)
            self.cfg = ("cn", "ls_key_" + "x" * 43, "sg-" + "b" * 32, "LS-SG02")
            self.opts = dict(region="cn", deviceId=self.cfg[2], useSaved=True)
            self.posts = []
            self.part = dict(start=1, count=12, mode="auto")
            self.plan = dict(ringVersion=1, activeSources=2, maxSources=4, online=True,
                             ranges=[self.part, dict(self.part, start=13)], slots="1" + "0" * 23,
                             display=dict(mode="duo", brightness=60, speed=3, rgb=1))
            self.reply = dict(taskDisplay="tasks", trialSlot=0)
            self.db = ring.database(root / "ring-data")
            self.addCleanup(self.db.close)
            self.settings = desktop.settings(self.cfg)

            def get(region, token, path, **kwargs):
                self.assertEqual(path, ring.ROUTE.format(self.cfg[2]))
                return self.plan

            def transport(settings, path, packet):
                self.assertEqual(settings, self.settings)
                self.assertEqual(path, ring.ROUTE.format(self.cfg[2]))
                self.posts.append(packet)
                return dict(self.plan, range=self.part, overflow=0, **self.reply)

            deliver = ring.deliver
            database = ring.database
            for item in (
                patch.multiple(device, STATE=root, HTTPSConnection=None, adv=None, api=get,
                               load=lambda **kw: self.cfg, save=None, authorize=lambda cfg: self.assertEqual(cfg, self.cfg)),
                patch.multiple(configurator, RECEIPT=root / "setup.json", written=lambda: 1),
                patch.multiple(ring, HTTPSConnection=None, ensure_worker=lambda: None,
                               database=lambda: database(root / "ring-data"),
                               deliver=lambda db, s, now, **kw: deliver(db, s, now, transport, **kw)),
            ):
                item.start()
                self.addCleanup(item.stop)

        def join(self):
            self.assertEqual(configurator.run("join", self.opts)["result"], "joining")

        def test_keep_ring_when_checking_01(self):
            self.join()
            before=self.db.execute("SELECT source,seq,ack FROM local_ring").fetchone()
            old=self.cfg
            self.cfg+=("sg-"+"a"*32,)
            desktop.switch(old,self.cfg,dict(mode="tasks",canDisplay=True))
            self.assertEqual(len(self.posts),1)
            self.assertEqual(self.db.execute("SELECT source,seq,ack FROM local_ring").fetchone(),before)

        def test_choice_and_quick_reply_delivered_without_waiting_for_worker(self):
            self.join()
            event=dict(session_id="session",turn_id="turn",hook_event_name="PostToolUse",
                       tool_name="functions.request_user_input_async",tool_use_id="q",
                       tool_response={"accepted":True},tool_input={"questions":[{"options":["yes","no"]}]})
            desktop.handle(self.cfg,event)
            self.assertEqual(self.posts[-1]["tasks"][0]["state"],"waiting")
            desktop.handle(self.cfg,event)
            self.assertEqual(len(self.posts),2)
            import json
            item={"questionItemId":json.dumps([ring.events.ASK,"q",0])}
            reply="<send_user_message_question_reply>"+json.dumps([item])+"</send_user_message_question_reply>"
            desktop.handle(self.cfg,dict(event,hook_event_name="UserPromptSubmit",prompt=reply))
            self.assertEqual(self.posts[-1]["tasks"][0]["state"],"working")
            self.assertEqual(len(self.posts),3)

        def test_read_only_then_connect_then_renew(self):
            self.assertEqual(desktop.read_plan(self.cfg)[0]["mode"], "duo")
            self.assertEqual(self.posts, [])
            desktop.switch(None, self.cfg, desktop.read_plan(self.cfg)[0])
            self.assertEqual(self.posts[-1]["taskDisplay"], "resume")
            self.join()
            self.assertEqual(self.posts[-1]["taskDisplay"], "resume")
            self.assertEqual(configurator.run("resume_tasks", self.opts)["result"], "resumed")
            self.assertTrue(ring.deliver(self.db, self.settings, ring.time.time() + ring.LEASE_REFRESH + 1))
            self.assertEqual(len(self.posts), 4)
            self.assertNotIn("taskDisplay", self.posts[-1])

        def test_trial_never_fakes_or_replaces_a_task(self):
            self.join()
            ring.accept(self.db, dict(hook_event_name="UserPromptSubmit", session_id="one", turn_id="t"),
                        ring.time.time())
            self.reply["trialSlot"] = 2
            for state in ring.STATES:
                result = configurator.run("trial", dict(self.opts, state=state))
                self.assertEqual((result["result"], result["trialSlot"]), ("submitted", 2))
                self.assertEqual(self.posts[-1]["taskDisplay"], state)
                self.assertEqual([x["state"] for x in self.posts[-1]["tasks"]], ["working"])
            self.reply["trialSlot"] = 0
            self.plan["slots"] = "1" * 12 + "0" * 12
            self.assertEqual(configurator.run("trial", dict(self.opts, state="waiting"))["result"], "occupied")

        def test_receipt_requires_same_frame_and_device_poll(self):
            self.join()
            self.reply.update(trialSlot=2,trialFrame=52,seq=52)
            self.plan['display']['mode']='tasks'
            trial=dict(slot=2,frame=52,sent=False,reported=False,remainingMs=7400)
            def read(*args,**kwargs):
                return dict(self.plan,trials=[trial])
            with patch.object(desktop.time,'sleep'),patch.object(device,'api',side_effect=[
                    device.Problem("http_422"),read(),dict(self.plan,trials=[dict(trial,sent=True,reported=True)])]):
                result=configurator.run('trial',dict(self.opts,state='waiting'))
            self.assertEqual((result['result'],result['trialSlot'],result['reported']),('trial',2,True))
            self.assertTrue(0<result['trialMs']<=7400)
            self.assertEqual(len(self.posts),2)
            with patch.object(desktop.time,'sleep'),patch.object(device,'api',side_effect=read):
                result=configurator.run('trial',dict(self.opts,state='waiting'))
                self.assertEqual(result['result'],'not_applied')
                trial.update(frame=53,sent=True,reported=True)
                self.assertEqual(configurator.run('trial',dict(self.opts,state='waiting'))['result'],'trial_ended')
                trial.update(frame=52,slot=1)
                self.assertEqual(configurator.run('trial',dict(self.opts,state='waiting'))['result'],'receipt_error')
                self.assertEqual(len(self.posts),5)

        def test_rejects_slot_in_use_other_host_or_unconfirmed_mode(self):
            self.join()
            for bad in [dict(trialSlot=1), dict(trialSlot=13), dict(trialSlot=True),
                        dict(trialSlot=2, taskDisplay="duo"), dict(trialSlot=2, online=False)]:
                self.reply = dict({"taskDisplay": "tasks"}, **bad)
                self.assertEqual(configurator.run("trial", dict(self.opts, state="done"))["result"], "receipt_error")

        def test_stale_device_and_arbitrary_effect_do_not_send(self):
            self.join()
            changed = dict(self.opts, deviceId="sg-" + "a" * 32, state="working")
            self.assertEqual(configurator.run("trial", changed)["result"], "wrong_device")
            self.assertEqual(configurator.run("trial", dict(self.opts, state="duo"))["result"], "bad_state")
            self.assertEqual(len(self.posts), 1)

        def test_task_only_firmware_joins_without_display_command(self):
            del self.plan["display"]
            self.join()
            self.assertEqual(self.posts, [])

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Display))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
