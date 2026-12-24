"""Exercise the installed hooks without network access, OS credentials, or a real board."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from unittest import TestCase, mock

ROOT = Path(__file__).resolve().parents[1]
MARKET = json.loads((ROOT/".agents/plugins/marketplace.json").read_text("utf8"))
PLUGIN = ROOT/MARKET["plugins"][0]["source"]["path"]
MANIFEST = json.loads((PLUGIN/"plugin.json").read_text("utf8"))
HOOKS = json.loads((PLUGIN/MANIFEST["extensions"]["com.openai"]["hooks"]).read_text("utf8"))["hooks"]
sys.path.insert(0,str(PLUGIN))
import client

spec = importlib.util.spec_from_file_location("signal_plugin", PLUGIN/"__main__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class PluginTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.settings = client.Settings("cn", "sg-" + "b"*32, "ls_key_" + "x"*43)

    def event(self, name, turn="private-turn", tool="Bash"):
        return dict(hook_event_name=name, turn_id=turn, tool_name=tool, prompt="private-prompt",
                    cwd="private-directory", tool_input=dict(command="private-command"),
                    last_assistant_message="private-reply", session_id="private-session")

    def test_command_and_manifest(self):
        self.assertEqual(MARKET["plugins"][0]["name"], MANIFEST["name"])
        self.assertEqual(set(HOOKS),set(client.EVENTS)|{"PostToolUse"})
        for event,entries in HOOKS.items():
            hook = entries[0]["hooks"][0]
            self.assertTrue(hook["async"])
            self.assertLessEqual(hook["timeout"], 3 if event == "Interrupt" else 6)
            argv = shlex.split(hook["command"])
            self.assertEqual(argv[0], "python")
            env = dict(os.environ,PLUGIN_ROOT=str(PLUGIN),PLUGIN_DATA=str(self.data),LIGHTSMART_KEY="invalid")
            done = subprocess.run([sys.executable,*argv[1:]], input=json.dumps(self.event(event)),env=env,
                                  cwd=self.data,text=True,capture_output=True,timeout=3)
            self.assertEqual((done.returncode,done.stdout.strip(),done.stderr),(0,"{}",""))

    def test_status_order_and_no_duplicate_alerts(self):
        sink = mock.Mock()
        for name in ["UserPromptSubmit", "UserPromptSubmit", "PostToolUse", "PermissionRequest",
                     "PermissionRequest","PostToolUse","PostToolUse","Stop","UserPromptSubmit","Stop"]:
            plugin.dispatch(self.event(name),self.data,self.settings,sink)
        self.assertEqual([call.args[1] for call in sink.call_args_list],
                         ["298BFF","FF8600","298BFF","00DA58"])
        for item in self.data.iterdir():
            self.assertNotIn(b"private-",item.read_bytes())
            self.assertNotIn(self.settings.key.encode(),item.read_bytes())

    def test_resume_is_scoped_to_waiting_tool_and_turn(self):
        sink = mock.Mock()
        for event in [self.event("PermissionRequest"),self.event("PostToolUse","another-turn"),
                      self.event("PostToolUse",tool="unrelated"),self.event("Interrupt"),self.event("Stop"),
                      self.event("PostToolUse"),self.event("Unknown")]:
            plugin.dispatch(event,self.data,self.settings,sink)
        self.assertEqual([call.args[1] for call in sink.call_args_list],["FF8600","FF2828"])

    def test_transport_privacy_and_regions(self):
        for region,host in client.HOSTS.items():
            target = client.Settings(region,self.settings.device,self.settings.key)
            with mock.patch.object(client,"HTTPSConnection") as connection:
                http = connection.return_value
                reply = http.getresponse.return_value
                reply.status = 202
                reply.read.return_value = json.dumps({"actionID":"0"*32,"status":"queued"}).encode()
                plugin.dispatch(self.event("UserPromptSubmit"),self.data,target)
                self.assertEqual(connection.call_args.args[0],host)
                method,path,body,headers = http.request.call_args.args
                self.assertEqual((method,path),("POST",f"/api/v1/devices/{target.device}/actions"))
                self.assertEqual(headers["Authorization"],"Bearer "+target.key)
                self.assertNotIn(b"private-",body)
                payload = json.loads(body)
                self.assertEqual(set(payload),{"kind","color","brightness","ttlSeconds","requestID"})
                self.assertEqual(payload["kind"],"color")
                self.assertEqual(payload["ttlSeconds"],15)
                self.assertEqual(payload["color"],dict(red=41/255,green=139/255,blue=1.0))
                self.assertRegex(payload["requestID"],r"^[a-f0-9]{32}$")
                http.close.assert_called_once()

    def test_unknown_region_partial_config_and_wrong_target(self):
        for values in [("http://example.org",self.settings.device,self.settings.key),
                       ("cn","curtain",self.settings.key),("cn",self.settings.device,"wrong")]:
            with self.assertRaises(ValueError):
                client.Settings(*values)
        with mock.patch.dict(os.environ,{"LIGHTSMART_DEVICE_ID":self.settings.device},clear=True),mock.patch.object(client,"vault") as vault:
            with self.assertRaises(KeyError):
                client.Settings.load()
            vault.assert_not_called()

    def test_only_native_vault_and_environment_override(self):
        with mock.patch.dict(os.environ,{},clear=True),mock.patch.object(client,"vault") as vault:
            self.settings.save()
            vault.return_value.get_password.return_value=vault.return_value.set_password.call_args.args[-1]
            self.assertEqual(client.Settings.load(),self.settings)
            client.Settings.forget()
            vault.return_value.delete_password.assert_called_once_with(*client.VAULT)
            self.assertNotIn(self.settings.key,repr(self.settings))
            os.environ.update(LIGHTSMART_REGION="us",LIGHTSMART_DEVICE_ID=self.settings.device,LIGHTSMART_KEY=self.settings.key)
            self.assertEqual(client.Settings.load().region,"us")
            self.assertEqual(vault.return_value.get_password.call_count,1)

    def test_read_only_diagnostics(self):
        info = {"id":self.settings.device, "virtual":False,"productID":"lightsmart.signal.v1"}
        for caps,state in [({},"unsupported"),({"kinds":["color"]},"offline"),
                           ({"kinds":["color"],"online":True,"busy":True},"pending"),
                           ({"kinds":["color"],"online":True,"busy":False},"ready")]:
            with mock.patch.object(client,"api",return_value={"devices":[dict(info,api=caps)]}) as get:
                self.assertEqual(client.check(self.settings),state)
                get.assert_called_once_with(self.settings,"devices")

    def test_offline_or_invalid_input_never_blocks_codex(self):
        with mock.patch.dict(os.environ,dict(PLUGIN_DATA=str(self.data))),mock.patch.object(client.Settings,"load",return_value=self.settings):
            for data in [b"not json", b"[" + b"x"*(2*1024*1024),json.dumps(self.event("PermissionRequest")).encode()]:
                with mock.patch.object(client,"api",side_effect=TimeoutError),redirect_stdout(io.StringIO()) as output:
                    plugin.hook(io.BytesIO(data))
                    self.assertEqual(output.getvalue(),"{}\n")
