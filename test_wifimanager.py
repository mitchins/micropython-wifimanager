"""Unit tests for wifi_manager.py"""
import asyncio
import base64
import json
import os
import subprocess
import unittest
import sys
import re
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

try:
    import mpy_cross
except ImportError:
    mpy_cross = None

from test import network as fake_network
from test import webrepl as fake_webrepl
from test import logging as fake_logging

sys.modules['network'] = fake_network
sys.modules['webrepl'] = fake_webrepl
sys.modules['logging'] = fake_logging

# That upon which we test
import wifi_manager

TEST_ROOT = Path(__file__).resolve().parent
FIXTURE_NETWORK_PASSWORD = "bravo"
FIXTURE_AP_PASSWORD = "delta"
FIXTURE_FLAT_AP_PASSWORD = "charlie"
FIXTURE_CONFIG_SERVER_PASSWORD = "alpha"
FIXTURE_HOME_PASSWORD = "echo"
FIXTURE_OFFICE_PASSWORD = "foxtrot"

def run_async(coroutine):
    # Unlike asyncio.run, this leaves the current event loop alone for other tests
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coroutine)
    finally:
        loop.close()


# The tests

class SchedulerTests(unittest.TestCase):
    def test_scheduler_basic(self):
        # Basic test to ensure the test framework works
        self.assertTrue(hasattr(wifi_manager, "__version__"))

    def test_version_metadata_is_synced(self):
        with open(TEST_ROOT / "wifi_manager" / "metadata.txt", "r") as metadata_file:
            metadata = metadata_file.read()
        match = re.search(r"(?m)^version = (.+)$", metadata)
        self.assertIsNotNone(match)
        version = match.group(1).strip()

        self.assertEqual(wifi_manager.__version__, version)
        self.assertIn(f"version = {version}", metadata)

        with open(TEST_ROOT / "wifi_manager" / "setup.py", "r") as setup_file:
            setup = setup_file.read()
        self.assertRegex(setup, rf"(?m)^version = ['\"]{re.escape(version)}['\"]$")
        self.assertIn("version = version", setup)

        for package_dir in (TEST_ROOT, TEST_ROOT / "esp8266"):
            with open(package_dir / "package.json", "r") as package_file:
                package = json.load(package_file)
            self.assertEqual(package["version"], version)
            for _target, source in package["urls"]:
                self.assertTrue((package_dir / source).is_file(), source)

    @unittest.skipIf(mpy_cross is None, "mpy-cross is not installed")
    def test_compiled_package_matches_source(self):
        with tempfile.TemporaryDirectory() as build_dir:
            built = Path(build_dir) / "wifi_manager.mpy"
            subprocess.run(
                [mpy_cross.mpy_cross, "-s", "wifi_manager.py", "-o", str(built),
                 str(TEST_ROOT / "wifi_manager" / "wifi_manager.py")],
                check=True,
            )
            self.assertEqual(
                built.read_bytes(),
                (TEST_ROOT / "esp8266" / "wifi_manager.mpy").read_bytes(),
                "Rebuild esp8266/wifi_manager.mpy with mpy-cross, as described in Issues.md",
            )


class FakeReceiveConnection:
    def __init__(self, chunks):
        self._chunks = list(chunks)

    def recv(self, _size):
        if self._chunks:
            return self._chunks.pop(0)
        return b""


class FakeSendConnection:
    def __init__(self, max_chunk_size):
        self.max_chunk_size = max_chunk_size
        self.payload = b""

    def send(self, data):
        chunk = data[:self.max_chunk_size]
        self.payload += chunk
        return len(chunk)


class WifiManagerHelperTests(unittest.TestCase):
    def setUp(self):
        self.manager = wifi_manager.WifiManager
        self.original_state = {
            "config_file": self.manager.config_file,
            "_config_server_password": self.manager._config_server_password,
            "_config_server_enabled": self.manager._config_server_enabled,
            "_config_server_task": self.manager._config_server_task,
            "_connection_callbacks": list(self.manager._connection_callbacks),
            "_last_connection_state": self.manager._last_connection_state,
            "webrepl_triggered": self.manager.webrepl_triggered,
        }
        self.original_ubinascii = sys.modules.pop("ubinascii", None)
        fake_network.DEBUG_RESET()
        self.temp_paths = []

    def tearDown(self):
        self.manager.config_file = self.original_state["config_file"]
        self.manager._config_server_password = self.original_state["_config_server_password"]
        self.manager._config_server_enabled = self.original_state["_config_server_enabled"]
        self.manager._config_server_task = self.original_state["_config_server_task"]
        self.manager._connection_callbacks = self.original_state["_connection_callbacks"]
        self.manager._last_connection_state = self.original_state["_last_connection_state"]
        self.manager.webrepl_triggered = self.original_state["webrepl_triggered"]
        if self.original_ubinascii is not None:
            sys.modules["ubinascii"] = self.original_ubinascii
        for path in self.temp_paths:
            if os.path.exists(path):
                os.unlink(path)

    def _make_temp_config(self, config):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as config_file:
            json.dump(config, config_file)
        self.temp_paths.append(path)
        return path

    @staticmethod
    def _auth_request(method, path, password, body=""):
        credentials = base64.b64encode(("admin:%s" % password).encode()).decode()
        request = [
            "%s %s HTTP/1.1" % (method, path),
            "Authorization: Basic %s" % credentials,
        ]
        if body:
            request.append("Content-Length: %d" % len(body))
        request.append("")
        request.append(body)
        return "\r\n".join(request)

    @staticmethod
    def _response_body(response):
        return response.split("\r\n\r\n", 1)[1]

    def test_load_config_normalizes_access_point_and_starts_server(self):
        config_path = self._make_temp_config({
            "schema": 2,
            "known_networks": [{"ssid": "HomeNetwork", "password": FIXTURE_NETWORK_PASSWORD}],
            "access_point": {
                "essid": "FlatAP",
                "channel": 6,
                "password": FIXTURE_FLAT_AP_PASSWORD,
                "enables_webrepl": True,
                "start_policy": "fallback",
            },
            "config_server": {"enabled": True, "password": FIXTURE_CONFIG_SERVER_PASSWORD},
        })
        self.manager.config_file = config_path

        with patch.object(self.manager, "start_config_server", return_value=True) as start_server:
            self.assertTrue(self.manager._load_config())

        self.assertEqual(self.manager.preferred_networks[0]["ssid"], "HomeNetwork")
        self.assertEqual(self.manager.ap_config["config"]["essid"], "FlatAP")
        self.assertEqual(self.manager.ap_config["config"]["password"], FIXTURE_FLAT_AP_PASSWORD)
        self.assertEqual(self.manager.ap_config["start_policy"], "fallback")
        start_server.assert_called_once_with(FIXTURE_CONFIG_SERVER_PASSWORD)

    def test_load_config_missing_file_falls_back_to_recovery_ap(self):
        self.manager.config_file = "/tmp/definitely-missing-wifimanager-config.json"

        with patch.object(self.manager, "start_config_server", return_value=True) as start_server:
            self.assertFalse(self.manager._load_config())

        self.assertEqual(self.manager.preferred_networks, [])
        self.assertEqual(self.manager.ap_config["config"]["essid"], "MicroPython-AP")
        self.assertEqual(self.manager.ap_config["start_policy"], "always")
        start_server.assert_called_once_with(self.manager._config_server_password)

    def test_load_config_invalid_shape_falls_back_to_recovery_ap(self):
        config_path = self._make_temp_config({
            "schema": 2,
            "known_networks": "not-a-list",
            "access_point": {"config": {"essid": "BadAP"}},
        })
        self.manager.config_file = config_path

        with patch.object(self.manager, "start_config_server", return_value=True) as start_server:
            self.assertFalse(self.manager._load_config())

        self.assertEqual(self.manager.preferred_networks, [])
        self.assertEqual(self.manager.ap_config["config"]["essid"], "MicroPython-AP")
        start_server.assert_called_once_with(self.manager._config_server_password)

    def test_load_config_allows_older_schema_values(self):
        config_path = self._make_temp_config({
            "schema": 1,
            "known_networks": [],
            "access_point": {"config": {"essid": "AP"}},
        })
        self.manager.config_file = config_path

        self.assertTrue(self.manager._load_config())

    def test_normalise_loaded_config_rejects_invalid_shapes(self):
        with self.assertRaises(ValueError):
            self.manager._normalise_loaded_config([])
        with self.assertRaises(ValueError):
            self.manager._normalise_loaded_config({"known_networks": []})
        with self.assertRaises(ValueError):
            self.manager._normalise_loaded_config({
                "known_networks": [],
                "access_point": "not-a-dict",
            })
        with self.assertRaises(ValueError):
            self.manager._normalise_loaded_config({
                "known_networks": [],
                "access_point": {"config": {"essid": "AP"}},
                "config_server": "bad",
            })

    def test_check_basic_auth_accepts_valid_credentials(self):
        self.manager._config_server_password = "secret"
        request = self._auth_request("GET", "/config", "secret")
        self.assertTrue(self.manager._check_basic_auth(request))
        self.assertFalse(self.manager._check_basic_auth("GET /config HTTP/1.1\r\n\r\n"))

    def test_handle_config_request_get_masks_passwords(self):
        config_path = self._make_temp_config({
            "schema": 2,
            "known_networks": [{"ssid": "HomeNetwork", "password": FIXTURE_NETWORK_PASSWORD}],
            "access_point": {
                "config": {"essid": "AP", "password": FIXTURE_AP_PASSWORD},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })
        self.manager.config_file = config_path
        self.manager._config_server_password = "secret"

        response = self.manager._handle_config_request(
            self._auth_request("GET", "/config", "secret")
        )

        body = json.loads(self._response_body(response))
        self.assertEqual(body["known_networks"][0]["password"], "***")
        self.assertEqual(body["access_point"]["config"]["password"], "***")

    def test_handle_config_request_post_preserves_masked_passwords(self):
        config_path = self._make_temp_config({
            "schema": 2,
            "known_networks": [{"ssid": "HomeNetwork", "password": FIXTURE_NETWORK_PASSWORD}],
            "access_point": {
                "config": {"essid": "AP", "password": FIXTURE_AP_PASSWORD},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })
        self.manager.config_file = config_path
        self.manager._config_server_password = "secret"
        payload = json.dumps({
            "schema": 2,
            "known_networks": [{"ssid": "HomeNetwork", "password": "***"}],
            "access_point": {
                "config": {"essid": "UpdatedAP", "password": "***"},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })

        with patch.object(self.manager, "setup_network", return_value=True) as setup_network:
            response = self.manager._handle_config_request(
                self._auth_request("POST", "/config", "secret", payload)
            )

        with open(config_path, "r") as config_file:
            stored = json.load(config_file)

        self.assertIn("200 OK", response)
        self.assertEqual(stored["known_networks"][0]["password"], FIXTURE_NETWORK_PASSWORD)
        self.assertEqual(stored["access_point"]["config"]["password"], FIXTURE_AP_PASSWORD)
        self.assertEqual(stored["access_point"]["config"]["essid"], "UpdatedAP")
        setup_network.assert_called_once_with()

    def test_handle_config_request_post_preserves_masked_passwords_by_ssid(self):
        config_path = self._make_temp_config({
            "schema": 2,
            "known_networks": [
                {"ssid": "HomeNetwork", "password": FIXTURE_HOME_PASSWORD},
                {"ssid": "OfficeNetwork", "password": FIXTURE_OFFICE_PASSWORD},
            ],
            "access_point": {
                "config": {"essid": "AP", "password": FIXTURE_AP_PASSWORD},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })
        self.manager.config_file = config_path
        self.manager._config_server_password = "secret"
        payload = json.dumps({
            "schema": 2,
            "known_networks": [
                {"ssid": "OfficeNetwork", "password": "***"},
                {"ssid": "HomeNetwork", "password": "***"},
            ],
            "access_point": {
                "config": {"essid": "AP", "password": "***"},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })

        with patch.object(self.manager, "setup_network", return_value=True):
            response = self.manager._handle_config_request(
                self._auth_request("POST", "/config", "secret", payload)
            )

        with open(config_path, "r") as config_file:
            stored = json.load(config_file)

        self.assertIn("200 OK", response)
        self.assertEqual(stored["known_networks"][0]["password"], FIXTURE_OFFICE_PASSWORD)
        self.assertEqual(stored["known_networks"][1]["password"], FIXTURE_HOME_PASSWORD)

    def test_handle_config_request_post_rejects_invalid_merged_config(self):
        config_path = self._make_temp_config({
            "schema": 2,
            "known_networks": [{"ssid": "HomeNetwork", "password": FIXTURE_NETWORK_PASSWORD}],
            "access_point": {
                "config": {"essid": "AP", "password": FIXTURE_AP_PASSWORD},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })
        self.manager.config_file = config_path
        self.manager._config_server_password = "secret"
        payload = json.dumps({
            "schema": 2,
            "known_networks": [{"ssid": "HomeNetwork", "password": "***"}],
            "access_point": {"config": "not-a-dict"},
        })

        with patch.object(self.manager, "setup_network", return_value=True) as setup_network:
            response = self.manager._handle_config_request(
                self._auth_request("POST", "/config", "secret", payload)
            )

        with open(config_path, "r") as config_file:
            stored = json.load(config_file)

        self.assertIn("400 Bad Request", response)
        self.assertIn("Invalid configuration", response)
        self.assertEqual(stored["access_point"]["config"]["essid"], "AP")
        setup_network.assert_not_called()

    def test_handle_config_post_request_requires_body_separator(self):
        self.manager._config_server_password = "secret"
        request = "POST /config HTTP/1.1\r\nAuthorization: Basic ignored"

        response = self.manager._handle_config_post_request(request)

        self.assertIn("400 Bad Request", response)
        self.assertIn("No request body", response)

    def test_handle_config_post_request_rejects_invalid_json(self):
        self.manager._config_server_password = "secret"
        response = self.manager._handle_config_post_request(
            self._auth_request("POST", "/config", "secret", "{")
        )

        self.assertIn("400 Bad Request", response)
        self.assertIn("Invalid JSON", response)

    def test_handle_config_post_request_returns_500_when_write_fails(self):
        self.manager._config_server_password = "secret"
        payload = json.dumps({
            "schema": 2,
            "known_networks": [],
            "access_point": {
                "config": {"essid": "AP", "password": FIXTURE_AP_PASSWORD},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })

        with patch.object(self.manager, "_load_existing_config", return_value={}):
            with patch("builtins.open", side_effect=OSError("disk full")):
                with patch.object(self.manager, "setup_network", return_value=True) as setup_network:
                    response = self.manager._handle_config_post_request(
                        self._auth_request("POST", "/config", "secret", payload)
                    )

        self.assertIn("500 Internal Server Error", response)
        self.assertIn("Failed to save config", response)
        setup_network.assert_not_called()

    def test_normalise_persisted_config_keeps_config_server_when_present(self):
        normalized = self.manager._normalise_persisted_config({
            "schema": 2,
            "known_networks": [],
            "access_point": {
                "essid": "FlatAP",
                "password": FIXTURE_FLAT_AP_PASSWORD,
            },
            "config_server": {
                "enabled": True,
                "password": "secret",
            },
        })

        self.assertEqual(normalized["access_point"]["config"]["essid"], "FlatAP")
        self.assertTrue(normalized["config_server"]["enabled"])
        self.assertEqual(normalized["config_server"]["password"], "secret")

    def test_merge_masked_config_preserves_non_network_lists_by_position(self):
        merged = self.manager._merge_masked_config(
            {"tokens": [{"password": "***"}, {"password": "fresh"}]},
            {"tokens": [{"password": "first"}, {"password": "second"}]},
        )

        self.assertEqual(merged["tokens"][0]["password"], "first")
        self.assertEqual(merged["tokens"][1]["password"], "fresh")

    def test_handle_config_request_requires_auth(self):
        self.manager._config_server_password = "secret"
        response = self.manager._handle_config_request("GET /config HTTP/1.1\r\n\r\n")
        self.assertIn("401 Unauthorized", response)

    def test_handle_config_request_returns_404_for_malformed_request_line(self):
        self.manager._config_server_password = ""

        response = self.manager._handle_config_request("BROKEN\r\n\r\n")

        self.assertIn("404 Not Found", response)

    def test_handle_config_request_routes_exact_paths_only(self):
        self.manager._config_server_password = ""
        self.manager.config_file = self._make_temp_config({
            "schema": 2,
            "known_networks": [],
            "access_point": {
                "config": {"essid": "AP", "password": FIXTURE_AP_PASSWORD},
                "enables_webrepl": False,
                "start_policy": "never",
            },
        })

        config_response = self.manager._handle_config_request("GET /config HTTP/1.1\r\n\r\n")
        index_response = self.manager._handle_config_request("GET /index HTTP/1.1\r\n\r\n")
        near_miss_response = self.manager._handle_config_request("GET /index.html HTTP/1.1\r\n\r\n")
        config_near_miss_response = self.manager._handle_config_request("GET /config-extra HTTP/1.1\r\n\r\n")

        self.assertIn("200 OK", config_response)
        self.assertIn("200 OK", index_response)
        self.assertIn("404 Not Found", near_miss_response)
        self.assertIn("404 Not Found", config_near_miss_response)

    def test_handle_config_get_request_returns_500_when_read_fails(self):
        with patch("builtins.open", side_effect=OSError("missing")):
            response = self.manager._handle_config_get_request()

        self.assertIn("500 Internal Server Error", response)
        self.assertIn("Could not read config", response)

    def test_check_basic_auth_rejects_invalid_base64_and_missing_separator(self):
        self.manager._config_server_password = "secret"
        missing_separator = "GET /config HTTP/1.1\r\nAuthorization: Basic %s\r\n\r\n" % (
            base64.b64encode(b"adminonly").decode()
        )
        invalid_base64 = "GET /config HTTP/1.1\r\nAuthorization: Basic invalid_base64!!!\r\n\r\n"

        self.assertFalse(self.manager._check_basic_auth(missing_separator))
        self.assertFalse(self.manager._check_basic_auth(invalid_base64))

    def test_check_basic_auth_rejects_decode_errors(self):
        self.manager._config_server_password = "secret"

        class FakeBinascii:
            @staticmethod
            def a2b_base64(_value):
                raise ValueError("bad base64")

        request = "GET /config HTTP/1.1\r\nAuthorization: Basic broken\r\n\r\n"

        with patch.dict(sys.modules, {"ubinascii": FakeBinascii}):
            self.assertFalse(self.manager._check_basic_auth(request))

    def test_read_http_request_and_send_http_response(self):
        request = (
            b"POST /config HTTP/1.1\r\nHost: test\r\nContent-Length: 5\r\n\r\nhe",
            b"llo",
        )
        received = run_async(self.manager._read_http_request(FakeReceiveConnection(request)))
        sender = FakeSendConnection(max_chunk_size=4)
        run_async(self.manager._send_http_response(sender, "HTTP/1.1 200 OK\r\n\r\nhello"))

        self.assertIn("Content-Length: 5", received)
        self.assertTrue(received.endswith("hello"))
        self.assertEqual(sender.payload.decode(), "HTTP/1.1 200 OK\r\n\r\nhello")

    def test_read_http_request_handles_split_headers(self):
        request = (
            b"POST /config HTTP/1.1\r\nHost: te",
            b"st\r\nContent-Length: 5\r\n\r\nhel",
            b"lo",
        )

        received = run_async(self.manager._read_http_request(FakeReceiveConnection(request)))

        self.assertIn("Content-Length: 5", received)
        self.assertTrue(received.endswith("hello"))

    def test_read_http_request_tolerates_invalid_content_length(self):
        request = (
            b"POST /config HTTP/1.1\r\nContent-Length: nope\r\n\r\n",
        )

        received = run_async(self.manager._read_http_request(FakeReceiveConnection(request)))

        self.assertIn("Content-Length: nope", received)

    def test_parse_content_length_defaults_to_zero_when_missing(self):
        self.assertEqual(self.manager._parse_content_length("Host: test\r\nAccept: */*"), 0)

    def test_read_http_request_rejects_oversized_requests(self):
        oversized = (
            b"POST /config HTTP/1.1\r\nContent-Length: 20000\r\n\r\n",
            b"x" * 128,
        )
        with self.assertRaises(ValueError):
            run_async(self.manager._read_http_request(FakeReceiveConnection(oversized)))

    def test_read_http_request_returns_empty_when_connection_closes_immediately(self):
        self.assertEqual(run_async(self.manager._read_http_request(FakeReceiveConnection([]))), "")

    def test_scan_available_networks_sorts_and_skips_invalid_entries(self):
        interface = fake_network.WLAN(fake_network.STA_IF)
        interface.scan_results = [
            (b"HomeNetwork", b"\x01\x02\x03\x04\x05\x06", 1, -80, 3, False),
            (b"\xff", b"\x01\x02\x03\x04\x05\x07", 1, -10, 3, False),
            (b"Office", b"\x01\x02\x03\x04\x05\x08", 6, -40, 3, False),
        ]

        networks = self.manager._scan_available_networks()

        self.assertEqual([network["ssid"] for network in networks], ["Office", "HomeNetwork"])

    def test_scan_available_networks_handles_scan_errors(self):
        class ErrorScanWlan:
            @staticmethod
            def scan():
                raise OSError("scan failed")

        with patch.object(self.manager, "wlan", return_value=ErrorScanWlan()):
            self.assertIsNone(self.manager._scan_available_networks())

    def test_scan_available_networks_handles_non_iterable_results(self):
        class NonIterableScanWlan:
            @staticmethod
            def scan():
                return None

        with patch.object(self.manager, "wlan", return_value=NonIterableScanWlan()):
            self.assertEqual(self.manager._scan_available_networks(), [])

    def test_build_connection_candidates_skips_non_dict_preferences(self):
        self.manager.preferred_networks = [
            "HomeNetwork",
            {"ssid": "Office", "password": "secret", "enables_webrepl": True},
        ]

        candidates = self.manager._build_connection_candidates([
            {"ssid": "Office", "bssid": b"\x01\x02\x03\x04\x05\x06", "strength": -20},
        ])

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["ssid"], "Office")

    def test_build_connection_candidates_skips_preferences_without_ssid(self):
        self.manager.preferred_networks = [
            {"password": "secret"},
        ]

        candidates = self.manager._build_connection_candidates([
            {"ssid": "Office", "bssid": b"\x01\x02\x03\x04\x05\x06", "strength": -20},
        ])

        self.assertEqual(candidates, [])

    def test_setup_network_returns_false_when_scan_fails(self):
        with patch.object(self.manager, "_load_config", return_value=True):
            with patch.object(self.manager, "_scan_available_networks", return_value=None):
                result = self.manager.setup_network()

        self.assertFalse(result)

    def test_connect_to_returns_false_on_connect_error(self):
        class FailingConnectWlan:
            @staticmethod
            def connect(_ssid, _password, **_kwargs):
                raise OSError("boom")

        with patch.object(self.manager, "wlan", return_value=FailingConnectWlan()):
            self.assertFalse(self.manager.connect_to(ssid="HomeNetwork", password="secret", bssid=None))

    def test_connect_to_returns_false_when_status_check_errors(self):
        class FailingCheckWlan:
            @staticmethod
            def connect(_ssid, _password, **_kwargs):
                return None

            @staticmethod
            def isconnected():
                raise OSError("boom")

        with patch.object(self.manager, "wlan", return_value=FailingCheckWlan()):
            self.assertFalse(self.manager.connect_to(ssid="HomeNetwork", password="secret", bssid=None))

    def test_connect_to_waits_and_succeeds_after_retry(self):
        class EventuallyConnectedWlan:
            def __init__(self):
                self.attempts = 0

            @staticmethod
            def connect(_ssid, _password, **_kwargs):
                return None

            def isconnected(self):
                self.attempts += 1
                return self.attempts >= 2

        wlan = EventuallyConnectedWlan()
        with patch.object(self.manager, "wlan", return_value=wlan):
            with patch.object(self.manager, "_sleep_ms") as sleep_ms:
                self.assertTrue(self.manager.connect_to(ssid="HomeNetwork", password="secret", bssid=None))

        sleep_ms.assert_called_once_with(500)

    def test_hidden_network_is_tried_only_when_not_seen(self):
        self.manager.preferred_networks = [
            {"ssid": "Quiet", "password": "secret", "hidden": True},
            {"ssid": "Absent", "password": "secret"},
        ]
        seen = {"ssid": "Quiet", "bssid": b"\x01\x02\x03\x04\x05\x06", "strength": -20}

        unseen_candidates = self.manager._build_connection_candidates([])
        seen_candidates = self.manager._build_connection_candidates([seen])

        self.assertEqual([(c["ssid"], c["bssid"]) for c in unseen_candidates], [("Quiet", None)])
        self.assertEqual([c["bssid"] for c in seen_candidates], [seen["bssid"]])

    def _use_config(self, networks, start_policy="fallback"):
        self.manager.config_file = self._make_temp_config({
            "schema": 2,
            "known_networks": networks,
            "access_point": {"config": {"essid": "AP"}, "start_policy": start_policy},
        })

    def test_scan_failure_still_starts_fallback_access_point(self):
        self._use_config([])
        for setup in (
            self.manager.setup_network,
            lambda: run_async(self.manager.setup_network_async()),
        ):
            fake_network.DEBUG_RESET()
            with patch.object(self.manager, "_scan_available_networks", return_value=None):
                self.assertFalse(setup())
            self.assertTrue(fake_network.WLAN(fake_network.AP_IF).active())

    def test_setup_network_async_connects_and_notifies(self):
        self._use_config([{"ssid": "Home", "password": "secret"}])
        fake_network.WLAN(fake_network.STA_IF).scan_results = [
            (b"Home", b"\x01\x02\x03\x04\x05\x06", 1, -40, 3, False),
        ]
        events = []
        self.manager._connection_callbacks = [lambda event, **kwargs: events.append(event)]

        self.assertTrue(run_async(self.manager.setup_network_async()))
        self.assertEqual(events, ["connected"])

    def test_waiting_for_a_connection_lets_other_tasks_run(self):
        self._use_config([{"ssid": "Quiet", "password": "secret", "hidden": True}])
        sleeps = []

        async def record_sleep(duration_ms):
            sleeps.append(duration_ms)
            await asyncio.sleep(0)

        with patch.object(self.manager, "_sleep_async_ms", record_sleep):
            with patch.object(self.manager, "_sleep_ms") as blocking_sleep:
                self.assertFalse(run_async(self.manager.setup_network_async()))

        self.assertEqual(sleeps, [500] * 20)
        blocking_sleep.assert_not_called()

    def test_hidden_networks_get_longer_to_connect(self):
        self._use_config([{"ssid": "Quiet", "password": "secret", "hidden": True}])
        with patch.object(self.manager, "_sleep_ms") as blocking_sleep:
            self.assertFalse(self.manager.setup_network())
            self.assertEqual(blocking_sleep.call_count, 20)
            blocking_sleep.reset_mock()
            self.manager.connect_to(ssid="Absent", password="secret", bssid=None)
            self.assertEqual(blocking_sleep.call_count, 10)

    def test_newer_setup_supersedes_one_still_waiting(self):
        self._use_config([{"ssid": "Quiet", "password": "secret", "hidden": True}])
        events = []
        self.manager._connection_callbacks = [lambda event, **kwargs: events.append(event)]

        async def newer_setup(_duration_ms):
            self.manager._setup_generation += 1
            fake_network.WLAN(fake_network.STA_IF).connected = True

        with patch.object(self.manager, "_sleep_async_ms", newer_setup):
            run_async(self.manager.setup_network_async())

        self.assertEqual(events, [])

    def test_saved_config_is_applied_after_the_response_when_server_runs(self):
        self._use_config([])
        self.manager._config_server_password = ""
        self.manager._config_server_task = object()
        body = json.dumps({"schema": 2, "known_networks": [], "access_point": {"essid": "New"}})

        with patch.object(self.manager, "setup_network") as setup_network:
            with patch.object(self.manager, "_reconfigure_pending", False):
                response = self.manager._handle_config_request(
                    self._auth_request("POST", "/config", "", body)
                )
                self.assertTrue(self.manager._reconfigure_pending)

        self.assertIn("200 OK", response)
        setup_network.assert_not_called()

    def test_retry_socket_waits_then_times_out(self):
        attempts = []

        def not_ready(_argument):
            attempts.append(1)
            if len(attempts) < 3:
                raise OSError(11)
            return b"data"

        def never_ready(_argument):
            raise OSError(11)

        self.assertEqual(run_async(self.manager._retry_socket(not_ready, 1)), b"data")
        with patch.object(self.manager, "_http_timeout_ms", 0):
            with self.assertRaises(OSError):
                run_async(self.manager._retry_socket(never_ready, 1))

    def test_setup_stops_unfinished_attempt_before_scanning(self):
        self._use_config([])
        interface = fake_network.WLAN(fake_network.STA_IF)
        for connected, expected in ((False, ["disconnect", "scan"]), (True, ["scan"])):
            interface.connected = connected
            calls = []
            with patch.object(interface, "disconnect", lambda: calls.append("disconnect")):
                with patch.object(interface, "scan", lambda: calls.append("scan") or []):
                    self.manager.setup_network()
            self.assertEqual(calls, expected)

    def test_setup_continues_when_disconnect_fails(self):
        self._use_config([])
        interface = fake_network.WLAN(fake_network.STA_IF)
        with patch.object(interface, "disconnect", side_effect=OSError("boom")):
            self.assertFalse(self.manager.setup_network())
        self.assertTrue(fake_network.WLAN(fake_network.AP_IF).active())

    def test_config_server_survives_failed_setup_after_save(self):
        import socket
        listener = MagicMock()
        listener.accept.side_effect = lambda: (MagicMock(), "client")
        setups = []

        async def failing_setup():
            setups.append(1)
            if len(setups) == 2:
                self.manager._config_server_enabled = False
            raise TypeError("bad password type")

        async def read_request(_conn):
            self.manager._reconfigure_pending = True
            return "request"

        async def send_response(_conn, _response):
            return None

        self.manager._config_server_enabled = True
        async def serve():
            # Patch inside the coroutine: the event loop needs real sockets to start
            with patch.object(socket, "socket", return_value=listener), \
                    patch.object(self.manager, "_read_http_request", read_request), \
                    patch.object(self.manager, "_send_http_response", send_response), \
                    patch.object(self.manager, "_handle_config_request", return_value=""), \
                    patch.object(self.manager, "setup_network_async", failing_setup):
                await self.manager._run_config_server()

        run_async(serve())

        self.assertEqual(len(setups), 2)

    def test_access_point_password_implies_wpa2(self):
        secure = self.manager._secure_ap_settings
        with patch.object(fake_network, "AUTH_WPA2_PSK", 3, create=True):
            self.assertEqual(secure({"password": "secret123"})["authmode"], 3)
            self.assertEqual(secure({"key": "secret123"})["authmode"], 3)
            self.assertEqual(secure({"password": "secret123", "authmode": 0})["authmode"], 0)
            self.assertNotIn("authmode", secure({"password": "secret123", "security": 4}))
            self.assertNotIn("authmode", secure({"essid": "Open"}))
            self.assertNotIn("authmode", secure({"password": ""}))
        # Boards without the constant, such as the Pico W, are left alone
        self.assertNotIn("authmode", secure({"password": "secret123"}))

    def test_recovery_access_point_is_encrypted(self):
        self.manager.config_file = "/tmp/definitely-missing-wifimanager-config.json"
        with patch.object(fake_network, "AUTH_WPA2_PSK", 3, create=True):
            with patch.object(self.manager, "start_config_server"):
                self.manager.setup_network()
        self.assertEqual(fake_network.WLAN(fake_network.AP_IF).config("authmode"), 3)

    def test_access_point_is_off_when_settings_are_rejected(self):
        self._use_config([])
        access_point = fake_network.WLAN(fake_network.AP_IF)
        events = []
        self.manager._connection_callbacks = [lambda event, **kwargs: events.append(event)]
        for error in (OSError("Wifi Invalid Password"), RuntimeError("Wifi Invalid Password")):
            with patch.object(access_point, "config", side_effect=error):
                self.assertFalse(self.manager.setup_network())
            self.assertFalse(access_point.active())
        self.assertNotIn("ap_started", events)
