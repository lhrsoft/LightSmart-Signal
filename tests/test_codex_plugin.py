"""Exercise the installed hooks without network access, OS credentials, or a real board."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event
import time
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
        self.colors = []

    def event(self, name, turn="private-turn", tool="Bash", session="private-session"):
        return dict(hook_event_name=name, turn_id=turn, tool_name=tool, prompt="private-prompt",
                    cwd="private-directory", tool_input=dict(command="private-command"),
                    last_assistant_message="private-reply", session_id=session)

    def ask(self, call="private-call", *, accepted=True, questions=None, **scope):
        if questions is None:
            questions = [dict(title="private-question", options=["private-answer", "another"])]
        return dict(self.event("PostToolUse", tool="request_user_input_async", **scope),
                    tool_use_id=call, tool_input={"questions": questions}, tool_response={"accepted": accepted})

    def answer(self, call="private-call", position=0, **scope):
        rows = [dict(questionItemId=json.dumps(["request_user_input_async", call, position]),
                     answer="private-answer")]
        return dict(self.event("UserPromptSubmit", **scope),
                    prompt="<send_user_message_question_reply>" + json.dumps(rows) +
                           "</send_user_message_question_reply>")

    def emit(self, *events):
        for event in events:
            plugin.dispatch(event, self.data, self.settings, lambda _, color: self.colors.append(color))

    def test_command_and_manifest(self):
        self.assertEqual(MARKET["plugins"][0]["name"], MANIFEST["name"])
        self.assertEqual(MANIFEST["version"], "0.1.1")
        self.assertEqual(set(HOOKS), {"UserPromptSubmit", "PreModelRequest", "PostToolUse",
                                      "Stop", "Interrupt", "SessionEnd"})
        self.assertEqual(set(HOOKS), plugin.HOOKS)
        self.assertNotIn("PermissionRequest", client.EVENTS)
        for event,entries in HOOKS.items():
            hook = entries[0]["hooks"][0]
            self.assertTrue(hook["async"])
            self.assertLessEqual(hook["timeout"], 3 if event == "Interrupt" else 6)
            argv = shlex.split(hook["command"])
            self.assertEqual(argv[0], "python")
            env = dict(os.environ,PLUGIN_ROOT=str(PLUGIN),PLUGIN_DATA=str(self.data),
                       LIGHTSMART_REGION="invalid",LIGHTSMART_DEVICE_ID="invalid",LIGHTSMART_KEY="invalid")
            done = subprocess.run([sys.executable,*argv[1:]], input=json.dumps(self.event(event)),env=env,
                                  cwd=self.data,text=True,capture_output=True,timeout=3)
            self.assertEqual((done.returncode,done.stdout.strip(),done.stderr),(0,"{}",""))

    def test_status_order_and_no_duplicate_alerts(self):
        self.emit(self.event("UserPromptSubmit"), self.event("UserPromptSubmit"), self.event("PreModelRequest"),
                  self.ask(), self.ask(), self.event("PostToolUse"), self.event("PermissionRequest"),
                  self.answer(turn="private-reply"), self.answer(), self.ask(), self.event("Stop"),
                  self.event("UserPromptSubmit"), self.ask(), self.event("Stop"))
        self.assertEqual(self.colors, ["298BFF","FF8600","298BFF","00DA58"])
        for item in self.data.iterdir():
            self.assertNotIn(b"private-",item.read_bytes())
            self.assertNotIn(self.settings.key.encode(),item.read_bytes())
            self.assertNotIn(self.settings.device.encode(),item.read_bytes())

    def test_permissions_and_background_activity_are_not_choices(self):
        self.emit(self.event("PermissionRequest"), self.event("PostToolUse"), self.event("Unknown"))
        self.assertEqual(list(self.data.iterdir()), [])
        self.emit(self.event("UserPromptSubmit"), self.event("PermissionRequest"),
                  dict(self.ask(), hook_event_name="PermissionRequest"), self.ask(accepted=False),
                  self.ask(questions=[]), self.ask(questions=[{}, {"options":[]}, {"options":[" "]}, None]),
                  dict(self.ask(), tool_response={"accepted": 1}), dict(self.ask(), tool_use_id=None),
                  dict(self.ask(), tool_name="send_message_to_user_async"), self.event("PreModelRequest"))
        self.assertEqual(self.colors, ["298BFF"])
        self.emit(self.ask(), self.event("PermissionRequest"), self.event("PostToolUse", tool="unrelated"),
                  self.event("PreModelRequest"), self.event("Interrupt"), self.event("Stop"), self.answer())
        self.assertEqual(self.colors, ["298BFF", "FF8600", "FF2828"])

    def test_mixed_card_requires_replies_at_original_positions(self):
        choice = dict(options=["yes","no"])
        card = self.ask(questions=[{}, choice, {"options":[]}, choice])
        self.emit(dict(card, tool_name="functions.request_user_input_async", tool_input=json.dumps(card["tool_input"]),
                       tool_response=json.dumps({"output":json.dumps({"accepted":True})})),
                  self.answer(position=0), self.answer(position=1), self.answer(position=1),
                  self.answer("private-other",3), self.answer(position=3,session="private-other"),
                  self.event("UserPromptSubmit","another-turn"))
        self.assertEqual(self.colors, ["FF8600"])
        self.emit(self.answer(position=3,turn=None))
        self.assertEqual(self.colors, ["FF8600", "298BFF"])

    def test_reply_before_hook_and_replay(self):
        self.emit(self.answer(turn="private-carrier"), self.event("UserPromptSubmit"), self.ask(),
                  self.ask(), self.event("Stop"), self.answer(turn="private-carrier"), self.ask())
        self.assertEqual(self.colors, ["298BFF", "00DA58"])

    def test_multiple_sessions_and_child_turns(self):
        other = "private-other"
        self.emit(self.event("UserPromptSubmit"), self.ask(), self.ask(session=other),
                  self.event("Interrupt",turn="private-sibling"), self.answer(), self.event("Stop"))
        self.assertEqual(self.colors, ["298BFF", "FF8600"])
        self.emit(self.answer(session=other), dict(self.ask("private-child",turn="child",session=other),agent_id="worker"),
                  dict(self.event("Stop",turn="child",session=other),agent_id="worker"),
                  self.event("Stop",session=other), self.answer("private-child",session=other),
                  self.event("SessionEnd",session=other))
        self.assertEqual(self.colors, ["298BFF", "FF8600", "298BFF", "FF8600", "00DA58"])

    def test_session_end_only_clears_its_own_choices(self):
        self.emit(self.ask(), self.ask(session="private-other"), self.event("SessionEnd",turn=None),
                  self.event("PermissionRequest"), self.event("PreModelRequest"))
        self.assertEqual(self.colors, ["FF8600"])
        self.emit(self.event("SessionEnd",session="private-other"))
        self.assertEqual(self.colors, ["FF8600", "FF2828"])

    def test_migration_and_expiry(self):
        path = self.data / "signal-state.sqlite"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE turns(lamp TEXT,turn TEXT,phase TEXT,tool TEXT,stamp REAL,PRIMARY KEY(lamp,turn))")
            db.execute("INSERT INTO turns VALUES(?,?,'waiting',?,?)",
                       (plugin.fingerprint(self.settings.region + self.settings.device),plugin.fingerprint("private-turn"),
                        plugin.fingerprint("Bash"),time.time()))
        self.emit(self.event("PreModelRequest"), self.ask())
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM turns").fetchone()[0],0)
        with mock.patch.object(plugin.time,"time",return_value=time.time()+86401):
            self.emit(self.event("UserPromptSubmit","new"))
        self.assertEqual(self.colors, ["298BFF","FF8600","298BFF"])

    def test_question_is_committed_during_slow_send(self):
        started, release = Event(), Event()
        def delayed(_, color):
            if color == "298BFF":
                started.set()
                release.wait(4)
            self.colors.append(color)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(plugin.dispatch, self.event("UserPromptSubmit"), self.data, self.settings, delayed)
            try:
                self.assertTrue(started.wait(2))
                second = pool.submit(plugin.dispatch, self.ask(), self.data, self.settings, delayed)
                with closing(sqlite3.connect(self.data/"signal-state.sqlite")) as db:
                    limit = time.monotonic()+1
                    while time.monotonic()<limit and db.execute("SELECT COUNT(*) FROM questions").fetchone()[0]==0:
                        time.sleep(.01)
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM questions").fetchone()[0],1)
            finally:
                release.set()
            first.result(timeout=3)
            second.result(timeout=3)
        self.assertEqual(self.colors, ["298BFF","FF8600"])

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
                self.assertEqual(set(payload),{"kind","color","brightness","ttlSeconds","requestID","effect"})
                self.assertEqual(payload["kind"],"color")
                self.assertEqual((payload["brightness"],payload["effect"]), (.6,"breathe"))
                self.assertEqual(payload["ttlSeconds"],15)
                self.assertEqual(payload["color"],dict(red=41/255,green=139/255,blue=1.0))
                self.assertRegex(payload["requestID"],r"^[a-f0-9]{32}$")
                http.close.assert_called_once()

    def test_effects_and_legacy_board(self):
        for phase, effect in (("working","breathe"), ("waiting","breathe"), ("done","steady"), ("interrupted","steady")):
            with mock.patch.object(client,"api",return_value=dict(actionID="0"*32,status="queued")) as api:
                client.send_status(self.settings,phase)
                body = api.call_args.args[-1]
                self.assertEqual((body["effect"],body["brightness"]), (effect,.6))
                self.assertNotIn("message",body)
        with mock.patch.object(client,"api",side_effect=[client.UnsupportedEffect(),dict(actionID="0"*32,status="queued")]) as api:
            client.send_status(self.settings,"waiting")
            first, legacy = [call.args[-1] for call in api.call_args_list]
            self.assertEqual(first["requestID"],legacy["requestID"])
            self.assertEqual(legacy["brightness"],1)
            self.assertNotIn("effect",legacy)
        with mock.patch.object(client,"api",side_effect=TimeoutError) as api:
            with self.assertRaises(TimeoutError):
                client.send_status(self.settings,"done")
            api.assert_called_once()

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
            for data in [b"not json", b"[" + b"x"*(2*1024*1024),json.dumps(self.event("PermissionRequest")).encode(),
                         json.dumps(self.event("UserPromptSubmit")).encode()]:
                with mock.patch.object(client,"api",side_effect=TimeoutError),redirect_stdout(io.StringIO()) as output:
                    plugin.hook(io.BytesIO(data))
                    self.assertEqual(output.getvalue(),"{}\n")
