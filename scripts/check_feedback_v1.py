"""Acceptance check for an isolated ContextIQ deployment with real local inference.

Run against a disposable Compose project, e.g. python3 scripts/check_feedback_v1.py
http://localhost:5000. Creates separate test accounts and projects.
"""
import json
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = sys.argv[1].rstrip("/")


def request(path, token="", body=None, method=None, status=200, content_type="application/json"):
    payload = json.dumps(body).encode() if isinstance(body, dict) else body
    headers = {"Content-Type": content_type}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, payload, headers, method=method)
    try:
        response = urllib.request.urlopen(req, timeout=240)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read()
        assert response.status == status, (path, response.status, raw[:1000])
        return json.loads(raw) if raw else None


def multipart(fields, file_name, data):
    boundary = "contextiq-" + secrets.token_hex(16)
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file_name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
    parts.extend([data, f"\r\n--{boundary}--\r\n".encode()])
    return b"".join(parts), "multipart/form-data; boundary=" + boundary


def wait(path, token, field="processingStatus", deadline=120):
    until = time.monotonic() + deadline
    while time.monotonic() < until:
        item = request(path, token)
        if item[field] in ("completed", "failed"):
            return item
        time.sleep(1)
    raise AssertionError(("Timed out", path))


def account():
    credentials = {"email": secrets.token_hex(12) + "@example.invalid", "password": secrets.token_urlsafe(24)}
    return credentials, request("/api/accounts/register", body=credentials)


credentials, owner = account()
_, other = account()
token = owner["token"]
project = request("/api/v1/projects", token, {"name": "Acceptance " + secrets.token_hex(4)}, status=201)
base = "/api/v1/projects/" + project["id"]
request(base + "/feedback", status=401)
request(base + "/feedback", other["token"], status=404)
assert request(base + "/feedback", token)["total"] == 0
empty = request(base + "/analytics", token)
assert empty["averageRating"]["value"] is None
assert empty["negativeShare"]["value"] is None

input_row = {"text": "Приложение нравится, но деньги списали дважды", "rating": 5,
             "source": "site", "externalId": "acceptance-42", "occurredAt": "2026-12-17T12:30:00Z"}
created = request(base + "/feedback", token, input_row, status=202)
detail_path = base + "/feedback/" + created["id"]
item = wait(detail_path, token)
assert item["processingStatus"] == "completed", item
assert item["analysis"]["modelVersion"].startswith(("reviews-spectrum-", "reviews-six-", "reviews-neural-")), item
assert item["classification"]["priority"] == "high", item
assert "complaint" in item["classification"]["kinds"], item
assert request(base + "/feedback", token, input_row, status=202)["id"] == created["id"]
request(base + "/feedback", token, {**input_row, "text": "Другой текст"}, status=409)
request(base + "/feedback", token, {"text": "Проверка", "rating": 6}, status=400)
request(detail_path, other["token"], status=404)

analytics = request(base + "/analytics", token)
assert analytics["highRatingComplaints"]["value"] == 1, analytics
assert analytics["urgentOpen"]["value"] == 1, analytics
for metric in ("total", "urgentOpen", "highRatingComplaints"):
    filters = {key: value for key, value in analytics[metric]["filters"].items() if value is not None}
    filtered = request(base + "/feedback?" + urllib.parse.urlencode(filters), token)
    assert filtered["total"] == analytics[metric]["value"], (metric, filtered, analytics)
changed = request(detail_path, token, {"workflowStatus": "resolved"}, method="PATCH")
assert changed["workflowStatus"] == "resolved"
assert request(base + "/analytics", token)["urgentOpen"]["value"] == 0
correction = {"sentiment": "neutral", "kinds": ["question"], "priority": "normal"}
corrected = request(detail_path + "/corrections", token, correction)
assert corrected["classification"] == correction, corrected
assert corrected["analysis"] == item["analysis"]
assert corrected["corrections"][-1]["authorId"] == owner["userId"]
assert request(base + "/analytics", token)["highRatingComplaints"]["value"] == 0
assert request(base + "/feedback?from=2026-12-17T12:30:00Z&to=2026-12-17T12:30:01Z", token)["total"] == 1
assert request(base + "/feedback?to=2026-12-17T12:30:00Z", token)["total"] == 0

csv = '\ufeffid; review ; rating ; date\r\ncsv-1;"Спасибо; всё хорошо\nС новой строки";5;2026-12-17T11:00:00Z\r\ncsv-2;"Плохой рейтинг";8;2026-12-17T11:00:00Z\r\ncsv-3;"Ошибка даты";3;garbage\r\n'
fields = {"columns": json.dumps({"text": "review", "externalId": "id", "rating": "rating", "occurredAt": "date"})}
payload, content_type = multipart(fields, "acceptance.csv", csv.encode())
job = request(base + "/imports", token, payload, status=202, content_type=content_type)
result = wait(base + "/imports/" + job["id"], token, field="status")
assert result["accepted"] == 1 and result["failed"] == 2, result
assert result["processed"] == 3 and len(result["errors"]) == 2, result
assert [entry["row"] for entry in result["errors"]] == [4, 5], result
request(base + "/imports/" + job["id"], other["token"], status=404)
repeat = request(base + "/imports", token, payload, status=202, content_type=content_type)
repeated = wait(base + "/imports/" + repeat["id"], token, field="status")
assert repeated["duplicates"] == 1 and repeated["accepted"] == 0, repeated
page = request(base + "/feedback?pageSize=1&page=2", token)
assert page["total"] == 2 and len(page["items"]) == 1, page
assert len(request(base + "/imports", token)) == 2

if len(sys.argv) > 2:
    wav = Path(sys.argv[2]).read_bytes()
    payload, content_type = multipart({"source": "support", "rating": "4"}, "speech.wav", wav)
    voice = request(base + "/feedback/voice", token, payload, status=202, content_type=content_type)
    analyzed_voice = wait(base + "/feedback/" + voice["id"], token, deadline=240)
    assert analyzed_voice["processingStatus"] == "completed", analyzed_voice
    assert analyzed_voice["format"] == "voice" and analyzed_voice["text"].strip(), analyzed_voice
    print("PASS real WAV/Whisper/BiGRU/Gated Fusion and persisted transcript")

request("/api/accounts/logout", token, method="POST", status=204)
request(detail_path, token, status=401)
again = request("/api/accounts/login", body=credentials)
assert request(detail_path, again["token"])["classification"] == correction
print("PASS real model, accounts, project isolation, empty states, deduplication/conflict, validation,")
print("     KPI drilldowns, workflow, corrections/audit, UTC boundaries, CSV multiline/partial errors/replay,")
print("     server pagination and logout/login persistence")
