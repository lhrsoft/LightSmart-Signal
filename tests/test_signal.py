"""No device, network access or real credentials required."""
from pathlib import Path
from unittest import TestCase, mock
import contextlib
import io
import json
import os
import sys

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / name) for name in ("tools","examples")]
import signal_usb as usb
import signal_light as lamp
import client


class TestBoard(TestCase):
    def test_custom_pins(self):
        allowed = {
            "s3": {48,38,21,47,1,2,5,6,7,8,9,10,11,12,14,15,16,17,18},
            "c3": {8,7,10,1,3,4,5,6},
            "c6": {8,2,3,10,11,18,19,20,21,22,23},
            "c5": {27,3,4},
        }
        for chip,pins in allowed.items():
            self.assertEqual(set(usb.PINS[chip]),pins)
            for pin in [True, "3", 3.0, -1, 99]:
                with self.assertRaises(ValueError):
                    usb.preview(chip,pin,0xff0000,3)

    def test_limits(self):
        for chip,pins in usb.PINS.items():
            for pin in pins:
                self.assertEqual(usb.preview(chip,pin,0xabcd,3)["pin"],pin)
            for pin,limit in [(0,3),(13,3),(pins[0],0),(pins[0],33)]:
                with self.assertRaises(ValueError):
                    usb.preview(chip,pin,0,limit)

    def test_color(self):
        self.assertEqual(usb.color("#a0ff08"),0xa0ff08)
        self.assertEqual(usb.color("Off"),0)
        for c in ["red!","rgb","0000000","-1"]:
            with self.assertRaises(ValueError):
                usb.color(c)

    def test_join(self):
        def body(code="acbd 1234 ffff",region="cn",ssid="家庭🌟",password="x"*8):
            return usb.join("s3",code,region,ssid,password)
        self.assertNotEqual(body()["secret"],body()["secret"])
        self.assertRegex(body()["secret"],"^[0-9a-f]{64}$")
        self.assertEqual(body()["ticket"],"ACBD1234FFFF")
        for param in [dict(code="?"),dict(region="eu"),dict(ssid="家"*11),dict(password="x"*7),dict(ssid="a\0b")]:
            with self.assertRaises(ValueError):
                body(**param)

    def test_exchange(self):
        port=mock.Mock()
        reply={"chip":"s3","firmware":"0.2.0","paired":False,"connected":False,"pin":0}
        port.read_until.side_effect=[b"SIGNAL READY s3\r\n",b"SIGNAL "+json.dumps(reply).encode()+b"\r\n",
                                     b"SIGNAL OK\n",b"SIGNAL ERROR\n"]
        self.assertEqual(usb.identify(port),reply)
        port.write.assert_called_with(b'{"op":"info"}\n')
        self.assertIsNone(usb.exchange(port,usb.preview("s3",48,255,3)))
        with self.assertRaises(ValueError):
            usb.exchange(port,{"op":"unknown"})
        for version in ["0.1.0","0.3.0","0.3.1","0.4.0","0.4.1","0.4.2","0.4.3"]:
            reply["firmware"]=version
            port.read_until.side_effect=[b"SIGNAL "+json.dumps(reply).encode()+b"\r\n"]
            self.assertEqual(usb.identify(port),reply)
        reply["provisioning"]="false"
        port.read_until.side_effect=[b"SIGNAL "+json.dumps(reply).encode()+b"\r\n"]
        with self.assertRaises(ValueError):
            usb.identify(port)

    def run_serial_command(self, command, **fields):
        serial=mock.MagicMock()
        port=serial.Serial.return_value.__enter__.return_value
        info={"chip":"s3","firmware":"0.4.1","paired":False,"connected":False,"pin":0}
        info.update(fields)
        port.read_until.side_effect=[b"SIGNAL "+json.dumps(info).encode()+b"\r\n"]
        with mock.patch.dict(sys.modules,{"serial":serial,"serial.tools":serial.tools}), \
                mock.patch.object(usb.getpass,"getpass") as password, \
                mock.patch("builtins.input") as prompt,contextlib.redirect_stdout(io.StringIO()) as output:
            usb.main(["--port","mock",command])
        prompt.assert_not_called()
        password.assert_not_called()
        port.write.assert_called_once_with(b'{"op":"info"}\n')
        return output.getvalue()

    def test_bluetooth_firmware_does_not_send_usb_credentials(self):
        for version in ["0.3.0","0.3.1","0.4.0"]:
            output=self.run_serial_command("join",firmware=version)
            self.assertIn("Add Device",output)
            self.assertIn("in the app",output)
            self.assertNotIn("press",output)
            self.assertNotIn("Pair button",output)
            self.assertNotIn("provisioning:",output)
        legacy=self.run_serial_command("join",firmware="0.2.0")
        self.assertIn("press the Pair button",legacy)

    def test_pairing_window(self):
        for version in ("0.4.1","0.4.2","0.4.3"):
            output=self.run_serial_command("join",firmware=version,provisioning=False)
            self.assertEqual("60-second startup" in output,version in ("0.4.2","0.4.3"))
            self.assertIn("5 seconds and release",output)
            active=self.run_serial_command("join",firmware=version,provisioning=True)
            self.assertNotIn("Pair button",active)
            self.assertNotIn("startup",active)
            self.assertIn("slowly pulsing blue light",active)
        for paired in [True,False]:
            for active in [True,False]:
                output=self.run_serial_command("info",paired=paired,provisioning=active)
                self.assertIn(f"provisioning: {active}",output)
                output=self.run_serial_command("join",paired=paired,provisioning=active)
                self.assertIn("Add Device",output)
                self.assertIn("slowly pulsing blue light in the app",output)
                if active:
                    self.assertNotIn("Pair button",output)
                else:
                    self.assertIn("Pair button",output)
                    self.assertIn("soft white",output)
                    self.assertIn("5 seconds and release",output)
                    self.assertIn("3 minutes",output)


class TestEvents(TestCase):
    def test_hooks(self):
        hooks=json.loads((root/"examples"/"hooks.example.json").read_text())["hooks"]
        self.assertEqual(set(hooks),set(lamp.EVENTS))
        for name in [*hooks,"unknown"]:
            with mock.patch.object(lamp,"set_color") as send, contextlib.redirect_stdout(io.StringIO()) as stdout:
                lamp.hook(io.BytesIO(json.dumps({"hook_event_name":name,"prompt":"private-notice"}).encode()))
                self.assertEqual(json.loads(stdout.getvalue()),{})
                if name=="unknown":
                    send.assert_not_called()
                else:
                    send.assert_called_once_with(lamp.COLORS[lamp.EVENTS[name]])
                    self.assertTrue(hooks[name][0]["hooks"][0]["async"])

    def test_failure_never_controls_codex(self):
        with mock.patch.object(lamp,"set_color",side_effect=TimeoutError()), contextlib.redirect_stdout(io.StringIO()) as output:
            lamp.hook(io.BytesIO(b'{"hook_event_name":"Stop"}'))
        self.assertEqual(output.getvalue(),"{}\n")

    @mock.patch.dict(os.environ,{"LIGHTSMART_REGION":"cn","LIGHTSMART_DEVICE_ID":"sg-"+"a"*32,"LIGHTSMART_KEY":"ls_key_"+"x"*43})
    def test_receipt(self):
        with mock.patch.object(client,"api") as call, mock.patch.object(client.time,"sleep"):
            reply={"actionID":"b"*32,"status":"queued"}
            call.side_effect=[reply,dict(reply,status="device_applied")]
            self.assertEqual(lamp.set_color("#00FFCC",wait=True),"device_applied")
            payload=call.call_args_list[0].args[2]
            self.assertEqual(payload["color"],dict(red=0,green=1,blue=.8))
            self.assertEqual(set(payload),{"color","brightness","kind","ttlSeconds","requestID"})
            self.assertEqual(call.call_args_list[1].args[1],"actions/"+"b"*32)

    def test_wrong_device_and_key(self):
        with mock.patch.dict(os.environ,{"LIGHTSMART_DEVICE_ID":"curtain","LIGHTSMART_KEY":"ls_key_"+"x"*43}),mock.patch.object(client,"api") as call:
            with self.assertRaises(ValueError):
                lamp.set_color("123456")
            call.assert_not_called()
        with mock.patch.dict(os.environ,{"LIGHTSMART_KEY":"not-a-developer-key","LIGHTSMART_REGION":"cn"}):
            with self.assertRaises(ValueError):
                client.Settings("cn","sg-"+"a"*32,"not-a-developer-key")
