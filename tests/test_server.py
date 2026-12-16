import http.server
import json
import pathlib
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import generate_card  # noqa: E402
import server  # noqa: E402

FIXTURE_ROWS = [
    {
        "ip_address": "8.8.8.8",
        "success": True,
        "type": "IPv4",
        "continent": "North America",
        "continent_code": "NA",
        "country": "United States",
        "country_code": "US",
        "region": "California",
        "city": "Mountain View",
        "latitude": 37.3860517,
        "longitude": -122.0838511,
        "is_eu": False,
        "postal": "94035",
        "calling_code": "1",
        "capital": "Washington D.C.",
        "borders": "CA,MX",
        "flag_img": "https://cdn.ipwhois.io/flags/us.svg",
        "connection_asn": 15169,
        "connection_org": "Google LLC",
        "connection_isp": "Google LLC",
        "timezone_id": "America/Los_Angeles",
        "source": "ipwho.is",
        "scraped_at": "2026-12-16T00:00:00+00:00",
    },
    {
        "ip_address": "1.1.1.1",
        "success": True,
        "type": "IPv4",
        "continent": "Oceania",
        "continent_code": "OC",
        "country": "Australia",
        "country_code": "AU",
        "region": "Queensland",
        "city": "Brisbane",
        "latitude": -27.4766,
        "longitude": 153.0166,
        "is_eu": False,
        "postal": "4000",
        "calling_code": "61",
        "capital": "Canberra",
        "borders": "",
        "flag_img": "https://cdn.ipwhois.io/flags/au.svg",
        "connection_asn": 13335,
        "connection_org": "Cloudflare, Inc.",
        "connection_isp": "Cloudflare, Inc.",
        "timezone_id": "Australia/Brisbane",
        "source": "ipwho.is",
        "scraped_at": "2026-12-16T00:00:01+00:00",
    },
    {
        "ip_address": "2001:4860:4860::8888",
        "success": True,
        "type": "IPv6",
        "continent": "North America",
        "continent_code": "NA",
        "country": "United States",
        "country_code": "US",
        "region": "California",
        "city": "Mountain View",
        "latitude": 37.3860517,
        "longitude": -122.0838511,
        "is_eu": False,
        "postal": "94035",
        "calling_code": "1",
        "capital": "Washington D.C.",
        "borders": "CA,MX",
        "flag_img": "https://cdn.ipwhois.io/flags/us.svg",
        "connection_asn": 15169,
        "connection_org": "Google LLC",
        "connection_isp": "Google LLC",
        "timezone_id": "America/Los_Angeles",
        "source": "ipwho.is",
        "scraped_at": "2026-12-16T00:00:02+00:00",
    },
]


def _row_for_ip(ip: str) -> dict:
    for row in FIXTURE_ROWS:
        if row["ip_address"] == ip:
            return dict(row)
    return {
        "ip_address": ip,
        "success": False,
        "type": None,
        "continent": None,
        "continent_code": None,
        "country": None,
        "country_code": None,
        "region": None,
        "city": None,
        "latitude": None,
        "longitude": None,
        "is_eu": None,
        "postal": None,
        "calling_code": None,
        "capital": None,
        "borders": None,
        "flag_img": None,
        "connection_asn": None,
        "connection_org": None,
        "connection_isp": None,
        "timezone_id": None,
        "source": "ipwho.is",
        "scraped_at": "2026-12-16T00:00:03+00:00",
    }


class MockApify(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address):
        super().__init__(address, MockApifyHandler)
        self.lock = threading.Lock()
        self.actor_inputs = []
        self.runs = {}
        self.aborts = []
        self.counter = 0
        self.token = "test-token"


class MockApifyHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return query.get("token", [""])[0] == self.server.token

    def do_POST(self):
        if not self._authorized():
            return self._send(401, {"error": {"type": "unauthorized"}})
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        if path == "/v2/acts/benthepythondev~ipwho-is-lookup-scraper/runs":
            with self.server.lock:
                self.server.counter += 1
                run_id = f"run-{self.server.counter}"
                dataset_id = f"ds-{self.server.counter}"
                ip = body.get("ipAddress") or ""
                status = "FAILED" if ip == "203.0.113.9" else "RUNNING"
                run = {
                    "id": run_id,
                    "status": status,
                    "defaultDatasetId": dataset_id,
                    "statusMessage": "Simulated actor failure" if status == "FAILED" else "",
                    "location": ip,
                }
                self.server.runs[run_id] = run
                self.server.actor_inputs.append(body)
            return self._send(200, {"data": run})
        if path.startswith("/v2/actor-runs/") and path.endswith("/abort"):
            run_id = path.split("/")[3]
            with self.server.lock:
                run = self.server.runs.get(run_id)
                if run:
                    run["status"] = "ABORTED"
                self.server.aborts.append(run_id)
            return self._send(200, {"data": run or {}})
        return self._send(404, {"error": {"type": "record-not-found"}})

    def do_GET(self):
        if not self._authorized():
            return self._send(401, {"error": {"type": "unauthorized"}})
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/v2/actor-runs/"):
            run_id = path.split("/")[3]
            with self.server.lock:
                run = self.server.runs.get(run_id)
                if not run:
                    return self._send(404, {"error": {"type": "record-not-found"}})
                if run["status"] == "RUNNING" and run.get("location") != "198.51.100.7":
                    run["status"] = "SUCCEEDED"
                payload = dict(run)
            return self._send(200, {"data": payload})
        if path.startswith("/v2/datasets/") and path.endswith("/items"):
            dataset_id = path.split("/")[3]
            with self.server.lock:
                run = next((r for r in self.server.runs.values() if r.get("defaultDatasetId") == dataset_id), {})
            ip = run.get("location") or "8.8.8.8"
            return self._send(200, [_row_for_ip(ip)])
        return self._send(404, {"error": {"type": "record-not-found"}})


def request(url, method="GET", payload=None, headers=None, raw=None):
    data = None
    request_headers = {"X-IE-Probe": "1"}
    if raw is not None:
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        request_headers["Content-Type"] = "application/json"
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=request_headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()


class A2AServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mock = MockApify(("127.0.0.1", 0))
        cls.mock_url = f"http://127.0.0.1:{cls.mock.server_address[1]}"
        cls.mock_thread = threading.Thread(target=cls.mock.serve_forever, daemon=True)
        cls.mock_thread.start()
        client = server.ApifyClient(
            token="test-token",
            base_url=cls.mock_url,
            actor="benthepythondev~ipwho-is-lookup-scraper",
            timeout=5,
            poll_interval=0.01,
        )
        cls.httpd = server.create_server(
            "127.0.0.1", 0, client=client, public_url="", bearer_token=""
        )
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.mock.shutdown()
        cls.mock.server_close()

    def rpc(self, method, params=None, headers=None, request_id=1):
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        status, resp_headers, body = request(self.base + "/a2a", "POST", payload, headers)
        self.assertEqual(status, 200)
        return json.loads(body.decode("utf-8"))

    def search_message(self, data=None, text=None, context_id=None, task_id=None):
        parts = []
        if data is not None:
            parts.append({"data": data, "mediaType": "application/json"})
        if text is not None:
            parts.append({"text": text, "mediaType": "text/plain"})
        message = {"messageId": "msg-" + str(time.time_ns()), "role": "ROLE_USER", "parts": parts}
        if context_id:
            message["contextId"] = context_id
        if task_id:
            message["taskId"] = task_id
        return message

    def last_actor_input(self):
        with self.mock.lock:
            return self.mock.actor_inputs[-1]

    # ---- discovery files -------------------------------------------------------------------------------------------

    def test_card_is_valid_a2a_v1(self):
        status, headers, body = request(self.base + "/.well-known/agent-card.json")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("max-age=3600", headers.get("Cache-Control", ""))
        self.assertTrue(headers.get("ETag"))
        card = json.loads(body)
        committed = json.loads((ROOT / "agent-card.json").read_text(encoding="utf-8"))
        self.assertEqual(generate_card.validate_card(committed), [])
        self.assertEqual(card["supportedInterfaces"][0]["url"], self.base + "/a2a")
        self.assertEqual(card["skills"], committed["skills"])
        self.assertEqual(card["provider"], committed["provider"])
        self.assertEqual(card["capabilities"], committed["capabilities"])
        self.assertEqual(card["documentationUrl"], "https://apify.com/benthepythondev/ipwho-is-lookup-scraper")
        self.assertEqual(card["provider"], {"organization": "benthepythondev", "url": "https://apify.com/benthepythondev"})
        self.assertEqual(len(card["skills"]), 2)
        self.assertEqual({s["id"] for s in card["skills"]}, {"ipwho.lookup_ip", "ipwho.batch_lookup"})
        etag = headers["ETag"]
        status2, headers2, body2 = request(
            self.base + "/.well-known/agent-card.json", headers={"If-None-Match": etag}
        )
        self.assertEqual(status2, 304)
        self.assertEqual(body2, b"")

    def test_card_uses_configured_public_url(self):
        card = self.httpd.a2a.card_for("https://agent.example.org")
        self.assertEqual(card["supportedInterfaces"][0]["url"], "https://agent.example.org/a2a")
        catalog = self.httpd.a2a.agents_for("https://agent.example.org")
        self.assertEqual(catalog[0]["url"], "https://agent.example.org/a2a")
        self.assertEqual(catalog[0]["agent_card_url"], "https://agent.example.org/.well-known/agent-card.json")

    def test_agents_catalog_is_valid_array(self):
        status, _, body = request(self.base + "/.well-known/agents.json")
        self.assertEqual(status, 200)
        catalog = json.loads(body)
        self.assertIsInstance(catalog, list)
        self.assertEqual(len(catalog), 1)
        agent = catalog[0]
        for key in ("name", "description", "url", "version", "capabilities", "authentication"):
            self.assertIn(key, agent)
        self.assertEqual(agent["url"], self.base + "/a2a")
        self.assertEqual([c["name"] for c in agent["capabilities"]], ["lookup_ip", "batch_lookup"])
        for cap in agent["capabilities"]:
            self.assertEqual(cap["input_schema"]["type"], "object")
            self.assertEqual(cap["input_schema"]["properties"]["maxResults"]["maximum"], 1000)
        self.assertIn("ipAddress", agent["capabilities"][0]["input_schema"]["properties"])
        batch_schema = agent["capabilities"][1]["input_schema"]
        self.assertIn("ipAddresses", batch_schema["properties"])
        self.assertEqual(batch_schema["properties"]["ipAddresses"]["maxItems"], 10)
        self.assertEqual(batch_schema["required"], ["ipAddresses"])

    def test_health_index_aliases_and_404(self):
        status, _, body = request(self.base + "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "healthy")
        status, _, _ = request(self.base + "/agent-card.json")
        self.assertEqual(status, 200)
        status, _, _ = request(self.base + "/agents.json")
        self.assertEqual(status, 200)
        status, _, _ = request(self.base + "/does-not-exist")
        self.assertEqual(status, 404)
        status, _, _ = request(self.base + "/a2a")
        self.assertEqual(status, 405)
        status, _, _ = request(self.base + "/", "OPTIONS")
        self.assertEqual(status, 204)

    def test_committed_files_match_snapshot(self):
        snapshot = json.loads((ROOT / "data" / "ipwho-actor.json").read_text(encoding="utf-8"))
        card = json.loads((ROOT / "agent-card.json").read_text(encoding="utf-8"))
        agents = json.loads((ROOT / "agents.json").read_text(encoding="utf-8"))
        base = card["supportedInterfaces"][0]["url"][: -len("/a2a")]
        self.assertEqual(base, "https://apify-ipwho-a2a.example.com")
        self.assertEqual(card, generate_card.build_card(snapshot, base))
        self.assertEqual(agents, generate_card.build_agents(snapshot, base))
        self.assertEqual(card["name"], snapshot["title"])
        self.assertEqual(card["description"], snapshot["description"])
        self.assertEqual(card["version"], snapshot["version"])
        self.assertEqual(card["iconUrl"], snapshot["picture_url"])
        self.assertEqual(snapshot["store_url"], "https://apify.com/benthepythondev/ipwho-is-lookup-scraper")
        pricing = {event["key"]: event for event in snapshot["pricing"]["events"]}
        self.assertEqual(pricing["apify-default-dataset-item"]["price_usd_free"], 0.003)
        self.assertEqual(pricing["apify-actor-start"]["price_usd_free"], 0.00005)

    def test_prose_and_catalog_policy(self):
        for name in ("README.md", "llms.txt", "agent-card.json", "agents.json"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, name)
            self.assertNotIn("\u2013", text, name)
            self.assertNotIn("github.io", text, name)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://apify.com/benthepythondev/ipwho-is-lookup-scraper", readme)
        for forbidden in ("stripe.com", "gumroad.com", "rapidapi.com", "api.market", "mcpize", "paypal", "lemonsqueezy"):
            self.assertNotIn(forbidden, readme.lower())

    # ---- JSON-RPC core ---------------------------------------------------------------------------------------------

    def test_send_message_lookup_completed(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(data={"ipAddress": "8.8.8.8", "maxResults": 3})},
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        self.assertEqual(len(task["artifacts"]), 1)
        artifact = task["artifacts"][0]
        payload = artifact["parts"][0]["data"]
        self.assertEqual(payload["skill"], "ipwho.lookup_ip")
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"], [FIXTURE_ROWS[0]])
        self.assertEqual(payload["source"], "https://apify.com/benthepythondev/ipwho-is-lookup-scraper")
        self.assertEqual(payload["input"], {"ipAddress": "8.8.8.8", "maxResults": 3})
        self.assertIn("https://apify.com/benthepythondev/ipwho-is-lookup-scraper", artifact["parts"][1]["text"])
        self.assertIn("Mountain View", artifact["parts"][1]["text"])
        self.assertIn("Google LLC", artifact["parts"][1]["text"])
        self.assertEqual([m["role"] for m in task["history"]], ["ROLE_USER", "ROLE_AGENT"])
        self.assertEqual(task["status"]["message"]["role"], "ROLE_AGENT")
        self.assertEqual(self.last_actor_input(), {"ipAddress": "8.8.8.8", "maxResults": 3})

    def test_send_message_default_lookup(self):
        response = self.rpc("SendMessage", {"message": self.search_message(data={})})
        self.assertNotIn("error", response)
        payload = response["result"]["task"]["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "ipwho.lookup_ip")
        self.assertEqual(payload["input"], {"ipAddress": "8.8.8.8", "maxResults": 3})
        self.assertEqual(self.last_actor_input(), {"ipAddress": "8.8.8.8", "maxResults": 3})

    def test_send_message_text_intent(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(text="Look up 1.1.1.1, 25 results")},
        )
        self.assertNotIn("error", response)
        self.assertEqual(response["result"]["task"]["status"]["state"], "TASK_STATE_COMPLETED")
        sent = self.last_actor_input()
        self.assertEqual(sent, {"ipAddress": "1.1.1.1", "maxResults": 25})
        payload = response["result"]["task"]["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["items"][0]["country"], "Australia")

    def test_send_message_ipv6_is_canonicalized(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(data={"ipAddress": "2001:4860:4860:0:0:0:0:8888", "maxResults": 1})},
        )
        self.assertNotIn("error", response)
        payload = response["result"]["task"]["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["input"]["ipAddress"], "2001:4860:4860::8888")
        self.assertEqual(payload["items"][0]["type"], "IPv6")

    def test_send_message_batch_lookup(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(
                    data={"skill": "ipwho.batch_lookup", "ipAddresses": ["8.8.8.8", "1.1.1.1", "8.8.8.8"], "maxResults": 3}
                )
            },
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "ipwho.batch_lookup")
        self.assertEqual(payload["input"]["ipAddresses"], ["8.8.8.8", "1.1.1.1"])
        self.assertEqual(payload["count"], 2)
        self.assertEqual([row["ip_address"] for row in payload["items"]], ["8.8.8.8", "1.1.1.1"])
        self.assertEqual(len(payload["runs"]), 2)
        self.assertEqual(payload["runs"][0]["ipAddress"], "8.8.8.8")
        self.assertEqual(payload["failures"], [])
        self.assertEqual([item["ipAddress"] for item in self.mock.actor_inputs[-2:]], ["8.8.8.8", "1.1.1.1"])

    def test_send_message_batch_from_text(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(text="Bulk lookup these IP addresses: 8.8.8.8, 1.1.1.1 and 2001:4860:4860::8888")},
        )
        self.assertNotIn("error", response)
        payload = response["result"]["task"]["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "ipwho.batch_lookup")
        self.assertEqual(payload["count"], 3)
        self.assertEqual(
            payload["input"]["ipAddresses"],
            ["8.8.8.8", "1.1.1.1", "2001:4860:4860::8888"],
        )
        self.assertEqual([row["type"] for row in payload["items"]], ["IPv4", "IPv4", "IPv6"])

    def test_batch_partial_failure_keeps_successful_rows(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(
                    data={"ipAddresses": ["8.8.8.8", "203.0.113.9"]}
                )
            },
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["count"], 1)
        self.assertEqual(len(payload["failures"]), 1)
        self.assertEqual(payload["failures"][0]["ipAddress"], "203.0.113.9")
        self.assertIn("FAILED", payload["failures"][0]["error"])
        self.assertIn("1 lookup(s) failed", task["artifacts"][0]["parts"][1]["text"])

    def test_batch_all_failures_becomes_failed_task(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(data={"ipAddresses": ["203.0.113.9"]})},
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("203.0.113.9", task["status"]["message"]["parts"][0]["text"])
        self.assertEqual(task["artifacts"], [])

    def test_accepts_wrapped_input_and_arguments(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(data={"skill": "ipwho.lookup_ip", "input": {"ipAddress": "1.1.1.1", "maxResults": 5}})},
        )
        self.assertNotIn("error", response)
        sent = self.last_actor_input()
        self.assertEqual(sent, {"ipAddress": "1.1.1.1", "maxResults": 5})
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(data={"arguments": {"ipAddress": "2001:4860:4860::8888", "maxResults": 2}})},
        )
        self.assertNotIn("error", response)
        sent = self.last_actor_input()
        self.assertEqual(sent, {"ipAddress": "2001:4860:4860::8888", "maxResults": 2})

    def test_invalid_params_errors(self):
        cases = [
            {"maxResults": 0},
            {"maxResults": 1001},
            {"maxResults": "10"},
            {"maxResults": True},
            {"ipAddress": "not-an-ip"},
            {"ipAddress": "999.1.1.1"},
            {"ipAddress": 1234},
            {"ipAddress": ""},
            {"ipAddress": "8.8.8.8/24"},
            {"unknown": 1},
            {"skill": "ipwho.nope"},
            {"skill": "ipwho.batch_lookup", "ipAddresses": []},
            {"skill": "ipwho.batch_lookup", "ipAddresses": ["8.8.8.8"] * 11},
            {"skill": "ipwho.batch_lookup", "ipAddresses": ["nope"]},
            {"skill": "ipwho.batch_lookup", "ipAddresses": "8.8.8.8"},
            {"skill": "ipwho.lookup_ip", "ipAddresses": ["8.8.8.8"]},
        ]
        for data in cases:
            response = self.rpc("SendMessage", {"message": self.search_message(data=data)})
            self.assertEqual(response["error"]["code"], -32602, data)
            self.assertEqual(response["error"]["data"][0]["reason"], "INVALID_PARAMS")

    def test_invalid_message_shapes(self):
        response = self.rpc("SendMessage", {})
        self.assertEqual(response["error"]["code"], -32602)
        response = self.rpc("SendMessage", {"message": {"messageId": "m1", "role": "ROLE_AGENT", "parts": [{"text": "hi"}]}})
        self.assertEqual(response["error"]["code"], -32602)
        response = self.rpc("SendMessage", {"message": {"messageId": "m2", "role": "ROLE_USER", "parts": []}})
        self.assertEqual(response["error"]["code"], -32602)

    def test_task_lifecycle_and_listing(self):
        context_id = "ctx-lifecycle-1"
        sent = self.rpc("SendMessage", {"message": self.search_message(data={"ipAddress": "1.1.1.1"}, context_id=context_id)})
        task = sent["result"]["task"]
        task_id = task["id"]
        got = self.rpc("GetTask", {"id": task_id})
        self.assertEqual(got["result"]["id"], task_id)
        self.assertEqual(got["result"]["contextId"], context_id)
        self.assertEqual(got["result"]["status"]["state"], "TASK_STATE_COMPLETED")
        listed = self.rpc("ListTasks", {"contextId": context_id, "pageSize": 10, "includeArtifacts": False})
        result = listed["result"]
        self.assertEqual(result["totalSize"], 1)
        self.assertEqual(result["tasks"][0]["id"], task_id)
        self.assertNotIn("artifacts", result["tasks"][0])
        filtered = self.rpc("ListTasks", {"contextId": context_id, "status": "TASK_STATE_COMPLETED"})
        self.assertEqual(filtered["result"]["totalSize"], 1)
        filtered = self.rpc("ListTasks", {"contextId": context_id, "status": "TASK_STATE_FAILED"})
        self.assertEqual(filtered["result"]["totalSize"], 0)

    def test_get_and_cancel_unknown_and_terminal(self):
        missing = self.rpc("GetTask", {"id": "nope"})
        self.assertEqual(missing["error"]["code"], -32001)
        self.assertEqual(missing["error"]["data"][0]["reason"], "TASK_NOT_FOUND")
        cancel_missing = self.rpc("CancelTask", {"id": "nope"})
        self.assertEqual(cancel_missing["error"]["code"], -32001)
        sent = self.rpc("SendMessage", {"message": self.search_message(data={"ipAddress": "1.1.1.1"})})
        task_id = sent["result"]["task"]["id"]
        cancel_done = self.rpc("CancelTask", {"id": task_id})
        self.assertEqual(cancel_done["error"]["code"], -32002)
        self.assertEqual(cancel_done["error"]["data"][0]["reason"], "TASK_NOT_CANCELABLE")

    def test_unknown_method_and_unsupported_capabilities(self):
        response = self.rpc("NopeMethod", {})
        self.assertEqual(response["error"]["code"], -32601)
        for method in ("SendStreamingMessage", "SubscribeToTask", "GetExtendedAgentCard"):
            response = self.rpc(method, {})
            self.assertEqual(response["error"]["code"], -32004, method)
            self.assertEqual(response["error"]["data"][0]["reason"], "UNSUPPORTED_OPERATION")
        response = self.rpc("CreateTaskPushNotificationConfig", {})
        self.assertEqual(response["error"]["code"], -32003)

    def test_version_header(self):
        response = self.rpc("ListTasks", {}, headers={"A2A-Version": "0.3"})
        self.assertEqual(response["error"]["code"], -32009)
        response = self.rpc("ListTasks", {}, headers={"A2A-Version": "1.0"})
        self.assertNotIn("error", response)

    def test_return_immediately_and_cancel(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(data={"ipAddress": "198.51.100.7"}),
                "configuration": {"returnImmediately": True},
            },
        )
        task = response["result"]["task"]
        task_id = task["id"]
        self.assertIn(task["status"]["state"], ("TASK_STATE_SUBMITTED", "TASK_STATE_WORKING"))
        deadline = time.time() + 3
        while time.time() < deadline:
            with self.mock.lock:
                if self.mock.actor_inputs and self.mock.actor_inputs[-1].get("ipAddress") == "198.51.100.7":
                    break
            time.sleep(0.01)
        canceled = self.rpc("CancelTask", {"id": task_id})
        self.assertEqual(canceled["result"]["status"]["state"], "TASK_STATE_CANCELED")
        deadline = time.time() + 3
        while time.time() < deadline and not self.mock.aborts:
            time.sleep(0.01)
        self.assertTrue(self.mock.aborts)
        got = self.rpc("GetTask", {"id": task_id})
        self.assertEqual(got["result"]["status"]["state"], "TASK_STATE_CANCELED")

    def test_return_immediately_completes(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(data={"ipAddress": "1.1.1.1"}),
                "configuration": {"returnImmediately": True},
            },
        )
        task_id = response["result"]["task"]["id"]
        deadline = time.time() + 3
        state = None
        while time.time() < deadline:
            got = self.rpc("GetTask", {"id": task_id})
            state = got["result"]["status"]["state"]
            if state in ("TASK_STATE_COMPLETED", "TASK_STATE_FAILED"):
                break
            time.sleep(0.02)
        self.assertEqual(state, "TASK_STATE_COMPLETED")
        self.assertEqual(got["result"]["artifacts"][0]["parts"][0]["data"]["count"], 1)

    def test_actor_failure_becomes_failed_task(self):
        response = self.rpc("SendMessage", {"message": self.search_message(data={"ipAddress": "203.0.113.9"})})
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("FAILED", task["status"]["message"]["parts"][0]["text"])
        self.assertEqual(task["artifacts"], [])

    def test_json_rpc_protocol_errors(self):
        status, _, body = request(self.base + "/a2a", "POST", raw="{not json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["error"]["code"], -32700)
        status, _, body = request(self.base + "/a2a", "POST", {"jsonrpc": "1.0", "id": 1, "method": "ListTasks"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["error"]["code"], -32600)
        status, _, body = request(self.base + "/a2a", "POST", [])
        self.assertEqual(json.loads(body)["error"]["code"], -32600)

    def test_batch_requests(self):
        batch = [
            {"jsonrpc": "2.0", "id": 1, "method": "ListTasks", "params": {"pageSize": 5}},
            {"jsonrpc": "2.0", "id": 2, "method": "GetTask", "params": {"id": "missing"}},
        ]
        status, _, body = request(self.base + "/a2a", "POST", batch)
        self.assertEqual(status, 200)
        results = json.loads(body)
        self.assertEqual(len(results), 2)
        self.assertIn("result", results[0])
        self.assertEqual(results[1]["error"]["code"], -32001)

    def test_notification_returns_no_content(self):
        status, _, body = request(
            self.base + "/a2a",
            "POST",
            {"jsonrpc": "2.0", "method": "ListTasks", "params": {}},
        )
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")

    def test_task_history_length_and_pagination(self):
        context_id = "ctx-page-1"
        ids = []
        for idx in range(3):
            sent = self.rpc("SendMessage", {"message": self.search_message(data={"ipAddress": "8.8.8.8", "maxResults": idx + 1}, context_id=context_id)})
            ids.append(sent["result"]["task"]["id"])
        page1 = self.rpc("ListTasks", {"contextId": context_id, "pageSize": 2})
        self.assertEqual(len(page1["result"]["tasks"]), 2)
        self.assertEqual(page1["result"]["totalSize"], 3)
        self.assertTrue(page1["result"]["nextPageToken"])
        page2 = self.rpc("ListTasks", {"contextId": context_id, "pageSize": 2, "pageToken": page1["result"]["nextPageToken"]})
        self.assertEqual(len(page2["result"]["tasks"]), 1)
        self.assertEqual(page2["result"]["nextPageToken"], "")
        got = self.rpc("GetTask", {"id": ids[0], "historyLength": 1})
        self.assertEqual(len(got["result"]["history"]), 1)
        got = self.rpc("GetTask", {"id": ids[0], "historyLength": 0})
        self.assertNotIn("history", got["result"])


class AuthAndConfigTests(unittest.TestCase):
    def setUp(self):
        self.mock = MockApify(("127.0.0.1", 0))
        self.mock_thread = threading.Thread(target=self.mock.serve_forever, daemon=True)
        self.mock_thread.start()
        self.mock_url = f"http://127.0.0.1:{self.mock.server_address[1]}"
        self.httpds = []

    def tearDown(self):
        for httpd in self.httpds:
            httpd.shutdown()
            httpd.server_close()
        self.mock.shutdown()
        self.mock.server_close()

    def make_server(self, token="test-token", bearer_token=""):
        client = server.ApifyClient(
            token=token,
            base_url=self.mock_url,
            actor="benthepythondev~ipwho-is-lookup-scraper",
            timeout=5,
            poll_interval=0.01,
        )
        httpd = server.create_server("127.0.0.1", 0, client=client, public_url="", bearer_token=bearer_token)
        self.httpds.append(httpd)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"

    def test_bearer_token_protects_rpc_and_card_declares_scheme(self):
        httpd, base = self.make_server(bearer_token="s3cret")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"ipAddress": "8.8.8.8"}}]}
        payload = {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}}
        status, _, _ = request(base + "/a2a", "POST", payload)
        self.assertEqual(status, 401)
        status, _, _ = request(base + "/a2a", "POST", payload, {"Authorization": "Bearer wrong"})
        self.assertEqual(status, 401)
        status, _, body = request(base + "/a2a", "POST", payload, {"Authorization": "Bearer s3cret"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["task"]["status"]["state"], "TASK_STATE_COMPLETED")
        status, _, card_body = request(base + "/.well-known/agent-card.json")
        self.assertEqual(status, 200)
        card = json.loads(card_body)
        self.assertIn("bearerAuth", card["securitySchemes"])
        self.assertEqual(card["securitySchemes"]["bearerAuth"]["httpAuthSecurityScheme"]["scheme"], "Bearer")
        self.assertEqual(card["securityRequirements"], [{"schemes": {"bearerAuth": {"list": []}}}])

    def test_missing_apify_token_fails_task_with_actionable_message(self):
        _, base = self.make_server(token="")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"ipAddress": "8.8.8.8"}}]}
        status, _, body = request(
            base + "/a2a", "POST", {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}}
        )
        self.assertEqual(status, 200)
        task = json.loads(body)["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("APIFY_TOKEN", task["status"]["message"]["parts"][0]["text"])

    def test_bad_apify_token_is_failed_not_crash(self):
        _, base = self.make_server(token="wrong-token")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"ipAddress": "8.8.8.8"}}]}
        status, _, body = request(
            base + "/a2a", "POST", {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}}
        )
        self.assertEqual(status, 200)
        task = json.loads(body)["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("401", task["status"]["message"]["parts"][0]["text"])


class HelperTests(unittest.TestCase):
    def test_build_lookup_input_defaults(self):
        self.assertEqual(server.build_lookup_input({}), {"ipAddress": "8.8.8.8", "maxResults": 3})
        self.assertEqual(
            server.build_lookup_input({"ipAddress": " 1.1.1.1 ", "maxResults": 25}),
            {"ipAddress": "1.1.1.1", "maxResults": 25},
        )
        self.assertEqual(
            server.build_lookup_input({"ipAddress": "2001:4860:4860:0:0:0:0:8888"}),
            {"ipAddress": "2001:4860:4860::8888", "maxResults": 3},
        )

    def test_build_batch_input_dedupes_and_validates(self):
        self.assertEqual(
            server.build_batch_input({"ipAddresses": ["8.8.8.8", " 1.1.1.1 ", "8.8.8.8"], "maxResults": 10}),
            {"ipAddresses": ["8.8.8.8", "1.1.1.1"], "maxResults": 10},
        )
        for bad in (
            {},
            {"ipAddresses": []},
            {"ipAddresses": ["8.8.8.8"] * 11},
            {"ipAddresses": ["not-an-ip"]},
            {"ipAddresses": "8.8.8.8"},
            {"ipAddresses": ["8.8.8.8"], "maxResults": 0},
            {"ipAddresses": ["8.8.8.8"], "extra": 1},
        ):
            with self.assertRaises(server.InvalidParams):
                server.build_batch_input(bad)

    def test_parse_text_extracts_addresses(self):
        parsed = server._parse_text("Look up 8.8.8.8, 25 results")
        self.assertEqual(parsed, {"ipAddress": "8.8.8.8", "maxResults": 25})
        parsed = server._parse_text("Bulk lookup 8.8.8.8, 1.1.1.1 and 2001:4860:4860::8888")
        self.assertEqual(
            parsed["ipAddresses"],
            ["8.8.8.8", "1.1.1.1", "2001:4860:4860::8888"],
        )
        self.assertEqual(server._parse_text("What country is 1.1.1.1 in?"), {"ipAddress": "1.1.1.1"})
        self.assertEqual(server._parse_text("no address here, 5 results"), {"maxResults": 5})

    def test_parse_text_ignores_invalid_addresses(self):
        self.assertEqual(server._parse_text("lookup 999.1.1.1 and 2.2.2.2"), {"ipAddress": "2.2.2.2"})
        self.assertEqual(server._extract_ips("not 300.300.300.300 and 256.1.1.1 and 1.2.3"), [])

    def test_ip_rows_drops_non_ip_marker(self):
        rows = server._ip_rows(
            [
                {"status": "no_results", "message": "The run finished and found no results for this input."},
                FIXTURE_ROWS[0],
            ]
        )
        self.assertEqual(rows, [FIXTURE_ROWS[0]])

    def test_lookup_text_empty_and_success_false(self):
        text = server._lookup_text([], {"ipAddress": "10.0.0.1"})
        self.assertIn("no record for 10.0.0.1", text)
        self.assertIn("https://apify.com/benthepythondev/ipwho-is-lookup-scraper", text)
        text = server._lookup_text([{"ip_address": "10.0.0.1", "success": False}], {"ipAddress": "10.0.0.1"})
        self.assertIn("success=false", text)
        self.assertIn("https://apify.com/benthepythondev/ipwho-is-lookup-scraper", text)

    def test_lookup_text_handles_missing_optional_fields(self):
        row = {"ip_address": "8.8.8.8", "success": True, "connection_asn": 15169}
        text = server._lookup_text([row], {"ipAddress": "8.8.8.8"})
        self.assertIn("8.8.8.8", text)
        self.assertIn("ASN 15169", text)
        self.assertIn("https://apify.com/benthepythondev/ipwho-is-lookup-scraper", text)

    def test_batch_text_counts(self):
        text = server._batch_text([FIXTURE_ROWS[0]], [{"ipAddress": "203.0.113.9", "error": "x"}], {"ipAddresses": ["8.8.8.8", "203.0.113.9"]})
        self.assertIn("1 record(s) for 2 requested address(es)", text)
        self.assertIn("1 lookup(s) failed", text)


if __name__ == "__main__":
    unittest.main()
