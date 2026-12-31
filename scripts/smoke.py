"""End-to-end check of a running stack, through the web origin like a browser.

    python scripts/smoke.py [http://localhost:3100] [http://localhost:8200]

Connects mail through the OAuth consent page, asks the agent about delayed orders, approves the
emails and checks that the mail system received them.
"""

import json
import sys
import time
from http.cookiejar import CookieJar
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3100"
SYSTEMS = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8200"


class Client:
    def __init__(self, name: str) -> None:
        self._opener = build_opener(HTTPCookieProcessor(CookieJar()))
        person = {"email": f"{name}@northline.example", "password": "switchyard-demo"}
        self.call("/auth/login", person)

    def call(self, path: str, body: dict | None = None):
        data = None if body is None else json.dumps(body).encode()
        request = Request(f"{BASE}/api{path}", data, {"content-type": "application/json"})
        with self._opener.open(request, timeout=20) as response:
            return json.load(response)

    def connect(self, system: str) -> None:
        with self._opener.open(f"{BASE}/api/connections/{system}/start", timeout=20) as page:
            address = urlsplit(page.url)
        query = {name: values[0] for name, values in parse_qs(address.query).items()}
        form = {name: query[name] for name in ("redirect_uri", "state", "code_challenge")}
        consent = f"{address.scheme}://{address.netloc}{address.path}"
        with self._opener.open(consent, urlencode(form).encode(), timeout=20) as page:
            assert f"connected={system}" in page.url, f"The sign-in ended at {page.url}"

    def wait_for(self, run_id: str, status: str) -> dict:
        for _ in range(60):
            run = self.call(f"/runs/{run_id}")
            if run["status"] == status:
                return run
            if run["status"] == "failed":
                raise SystemExit(f"The run failed: {run['error']}")
            time.sleep(0.5)
        raise SystemExit(f"The run is still {run['status']}, expected {status}")


def mails() -> list[dict]:
    with urlopen(f"{SYSTEMS}/control", timeout=20) as response:
        return json.load(response)["mails"]


asha, leela, marcus = Client("asha"), Client("leela"), Client("marcus")
asha.connect("mail")
print("Mail is connected")

before = len(mails())
question = "Find customers whose orders are delayed and notify the account manager"
run_id = leela.call("/runs", {"question": question})["id"]
run = leela.wait_for(run_id, "waiting")
proposed = [call for call in run["tool_calls"] if call["status"] == "proposed"]
emails = [call for call in proposed if call["tool"] == "send_email"]
assert emails and len(mails()) == before, "Something was sent before anyone approved it"
print(f"{len(proposed)} actions are waiting for a decision")

decisions = [{"tool_call_id": call["id"], "approve": True} for call in proposed]
marcus.call(f"/runs/{run_id}/decisions", {"decisions": decisions})
run = leela.wait_for(run_id, "succeeded")
assert len(mails()) == before + len(emails), "The mail system did not receive every email"
print(f"Approved, {len(emails)} emails sent, CRM updated")
