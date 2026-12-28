"""Windows 离线选灯回归。独立执行 python -I -B signal/tests/check_windows_selection.py。"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


def main():
    # 使用独立解释器，避免与另一套独立灯环客户端的同名模块混用。
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows" / "src"))
    import device
    import configurator

    class Selection(unittest.TestCase):
        def setUp(self):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            self.root = Path(folder.name)
            self.stamp = 1
            self.target = ("cn", "ls_key_" + "x" * 43, "sg-" + "a" * 32)
            self.opts = dict(region="cn", useSaved=True)
            common = dict(virtual=False, productID="lightsmart.signal.v1", name="灯")
            api = dict(transport="device", online=True, busy=False)
            self.single = dict(common, model="LS-SG01", id=self.target[2],
                               api=dict(api, kinds=["color"], signalEffectVersion=1))
            self.ring = dict(common, model="LS-SG02", id="sg-" + "b" * 28 + "aaaa",
                             api=dict(api, ringVersion=1, taskSlots=24, online=False))
            self.roster = [self.single, self.ring]
            self.calls = []

            def read(meta=None, *, allow_ring=False):
                if meta is not None:
                    meta["vault"] = self.stamp
                return self.target if allow_ring else device.single_config(self.target)

            def discover(region, key, path, body=None, **kwargs):
                self.calls.append((path, body))
                if path != "devices" or body is not None:
                    raise AssertionError("Unexpected write")
                return dict(devices=self.roster)

            patches = [
                patch.multiple(device, STATE=self.root, adv=None, HTTPSConnection=None,
                               api=discover, load=read, save=None),
                patch.multiple(configurator, RECEIPT=self.root / "setup.json", written=lambda: self.stamp)
            ]
            for item in patches:
                item.start()
                self.addCleanup(item.stop)
            self.form = configurator.run("discover", self.opts)
            self.assertEqual(self.form["result"], "ok")

        def tearDown(self):
            self.assertTrue(all(row == ("devices", None) for row in self.calls))

        def remember(self):
            device.remember_choice(self.target, self.form["lights"])

        def check_stopped(self, reason="choose_device"):
            with self.assertRaisesRegex(device.Problem, "^" + reason + "$"):
                device.send(self.target, "working")

        def test_same_name_and_suffix_with_only_one_online(self):
            self.assertTrue(self.form["choose"])
            lights = self.form["lights"]
            self.assertEqual([x["state"] for x in lights], ["ready", "offline"])
            self.assertEqual(len({x["id"] for x in lights}), 2)
            self.check_stopped()

        def test_renamed_during_confirmation(self):
            self.ring["name"] = "新名称"
            opts = dict(self.opts, deviceId=self.target[2], ring=False, selection=self.form["selection"])
            self.assertEqual(configurator.run("save", opts)["result"], "choose_device")
            self.assertFalse((self.root / "choice.json").exists())

        def test_reordered_or_second_lamp_back_online(self):
            self.remember()
            self.roster.reverse()
            self.ring["api"]["online"] = True
            device.authorize(self.target)
            self.single["api"]["online"] = False
            self.check_stopped("offline")

        def select_pair(self):
            import ring_desktop
            self.ring["api"]["online"]=True
            params=dict(self.opts,deviceId=self.ring["id"],singleId=self.single["id"],ring=True,selection=self.form["selection"])
            def write(cfg):
                self.target=cfg
                self.stamp+=1
            with patch.object(device,"save",write), patch.object(configurator,"record_trial"), \
                 patch.object(ring_desktop,"read_plan",return_value=({"canDisplay":True},[])), \
                 patch.object(ring_desktop,"switch") as switch:
                result=configurator.run("save",params)
                self.assertEqual(result["result"],"saved")
                self.assertEqual(result["singleId"],self.single["id"])
                self.assertEqual(result["savedId"],self.ring["id"])
                switch.assert_called_once()
            return device.targets(self.target)

        def test_pair_uses_two_distinct_routes_and_checks_both(self):
            import ring_client
            ring,single=self.select_pair()
            self.assertEqual(device.load(),single)
            self.assertEqual(ring_client.load_settings().device,ring[2])
            self.assertEqual(len(device.targets(single)),1)
            device.authorize(single)
            device.authorize(ring)
            self.ring["api"]["online"]=False
            device.authorize(single)
            with self.assertRaisesRegex(device.Problem,"offline"):device.authorize(ring)
            self.ring["api"]["online"]=True
            self.single["api"]["online"]=False
            device.authorize(ring)
            with self.assertRaisesRegex(device.Problem,"offline"):device.authorize(single)
            self.roster.remove(self.single)
            with self.assertRaisesRegex(device.Problem,"choose_device"):device.authorize(ring)
            with self.assertRaisesRegex(device.Problem,"wrong_device"):device.authorize((*single[:2],ring[2]))

        def test_trial_dispatches_before_01_receipt(self):
            import ring_desktop,threading,time
            ring,single=self.select_pair()
            started=threading.Event()
            def on_single(*args,**kwargs):
                return 'queued' if started.wait(1) else 'timeout'
            def on_ring(*args):
                started.set()
                return dict(slot=3,until=time.monotonic()+6,reported=True)
            with patch.object(device,'send',side_effect=on_single),patch.object(ring_desktop,'trial',side_effect=on_ring):
                result=configurator.run('trial',dict(self.opts,deviceId=ring[2],singleId=single[2],state='waiting'))
            self.assertEqual((result['result'],result['singleResult'],result['trialSlot']),('trial','queued',3))

        def test_pair_trial_independent_no_phone(self):
            import ring_desktop
            ring,single=self.select_pair()
            with patch.object(device,"send",side_effect=device.Problem("offline")) as send, \
                 patch.object(ring_desktop,"trial",return_value=6) as trial:
                result=configurator.run("trial",dict(self.opts,deviceId=ring[2],singleId=single[2],state="waiting"))
                self.assertEqual(result["singleResult"],"offline")
                self.assertEqual(result["trialSlot"],6)
                self.assertEqual(send.call_args.args,(single,"waiting"))
                self.assertNotIn("notify",send.call_args.kwargs)
                trial.assert_called_once_with(self.target,"waiting")
                self.assertEqual(configurator.run("trial",dict(self.opts,deviceId=ring[2],state="waiting"))["result"],"wrong_device")
                self.assertEqual(send.call_count,1)

        def test_hook_routes_once_even_when_ring_queue_fails(self):
            import runpy,ring_desktop,resume
            route=runpy.run_path(str(Path(device.__file__).with_name("__main__.py")))["route_hook"]
            ring,single=self.select_pair()
            from unittest.mock import Mock
            push=Mock()
            with patch.dict(route.__globals__,dispatch=push),patch.object(resume,"ensure"), \
                 patch.object(ring_desktop,"handle") as handle:
                event={"hook_event_name":"UserPromptSubmit"}
                completed=[("done",100.,b"a"*32,b"b"*32,100.)]
                handle.return_value=completed
                route(self.target,event)
                handle.assert_called_once_with(self.target,event)
                push.assert_called_once_with(event,completed=completed)
                handle.side_effect=RuntimeError
                route(self.target,event)
                route(single,event)
                self.assertEqual(push.call_count,3)
                for invocation in push.call_args_list[1:]:
                    self.assertEqual(invocation.args,(event,))
                    self.assertEqual(invocation.kwargs,{"completed":()})
                self.assertEqual(handle.call_count,2)

        def test_reject_duplicate_swapped_and_missing_ids(self):
            self.ring["api"]["online"]=True
            opts=dict(self.opts,selection=self.form["selection"])
            for identifier,secondary,is_ring in [(self.ring["id"],self.ring["id"],True),
                (self.single["id"],self.ring["id"],False),(self.ring["id"],"sg-"+"c"*32,True)]:
                result=configurator.run("save",dict(opts,deviceId=identifier,singleId=secondary,ring=is_ring))
                self.assertEqual(result["result"],"wrong_device")
            self.assertEqual(len(self.target),3)

        def test_vault_replaced(self):
            self.remember()
            self.stamp += 1
            self.check_stopped()

        def test_truncated_choice_record(self):
            self.remember()
            (self.root / "choice.json").write_bytes(b"[")
            self.check_stopped()

        def test_target_disappears_and_only_other_lamp_remains(self):
            self.remember()
            self.roster.remove(self.single)
            self.ring["api"]["online"] = True
            self.check_stopped()

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Selection))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
