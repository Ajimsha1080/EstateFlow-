"""Generate importable n8n workflow JSON files from the backend's WORKFLOW_DEFINITIONS.

    cd backend && python ../n8n/generate_workflows.py

Each workflow: Webhook (POST /webhook/<path>) -> Verify signature -> one Code node per step
(signed POST to {actions_url}/{action}; stops on failed/halted) -> Report completion (signed callback).
n8n needs NODE_FUNCTION_ALLOW_BUILTIN=crypto, N8N_BLOCK_ENV_ACCESS_IN_NODE=false and N8N_SHARED_SECRET.
"""
import json
import pathlib
import sys
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from app.services.automation import WORKFLOW_DEFINITIONS  # noqa: E402

OUT = pathlib.Path(__file__).parent / "workflows"

VERIFY = r"""// Reject requests that are not signed by the EstateFlow API (HMAC-SHA256, shared secret).
const crypto = require('crypto');
const secret = $env.N8N_SHARED_SECRET;
if (!secret) throw new Error('N8N_SHARED_SECRET is not set in the n8n environment');
const item = $input.first();
const headers = item.json.headers || {};
const given = String(headers['x-estateflow-signature'] || '').replace(/^sha256=/, '');
// Prefer the raw request bytes (Webhook option "Raw Body"); fall back to compact JSON, which the API sends.
const raw = item.binary && item.binary.data ? Buffer.from(item.binary.data.data, 'base64') : Buffer.from(JSON.stringify(item.json.body));
const expected = crypto.createHmac('sha256', secret).update(raw).digest('hex');
if (!given || given.length !== expected.length || !crypto.timingSafeEqual(Buffer.from(given), Buffer.from(expected))) {
  throw new Error('Invalid X-EstateFlow-Signature');
}
const p = item.binary && item.binary.data ? JSON.parse(raw.toString('utf8')) : item.json.body;
return [{ json: { p, stopped: false, records: [] } }];
"""

STEP = r"""// Step: __NAME__ -> runs action "__ACTION__" in the EstateFlow API (CRM writes, AI, messaging happen there).
const crypto = require('crypto');
const state = $input.first().json;
if (state.stopped) return [{ json: state }];
const body = JSON.stringify({ execution_id: state.p.execution_id, step_id: '__ID__' });
const sig = 'sha256=' + crypto.createHmac('sha256', $env.N8N_SHARED_SECRET).update(body).digest('hex');
let rec;
try {
  const res = await this.helpers.httpRequest({
    method: 'POST', url: state.p.actions_url + '/__ACTION__', body, json: false,
    headers: { 'content-type': 'application/json', 'x-estateflow-signature': sig },
  });
  rec = typeof res === 'string' ? JSON.parse(res) : res;
} catch (e) {
  rec = { id: '__ID__', name: '__NAME__', status: 'failed', detail: 'n8n could not call the API: ' + e.message };
}
const stopped = rec.status === 'failed' || rec.status === 'halted';
return [{ json: { ...state, stopped, records: [...state.records, rec] } }];
"""

COMPLETE = r"""// Report the run outcome back to EstateFlow (signed), which records it in the execution log.
const crypto = require('crypto');
const state = $input.first().json;
const failed = state.records.find((r) => r.status === 'failed');
const body = JSON.stringify({
  status: failed ? 'failed' : 'succeeded',
  error: failed ? `Step '${failed.name}' failed: ${failed.detail || ''}` : null,
  output: { n8n_steps_run: state.records.length, halted: state.records.some((r) => r.status === 'halted') },
});
const sig = 'sha256=' + crypto.createHmac('sha256', $env.N8N_SHARED_SECRET).update(body).digest('hex');
const res = await this.helpers.httpRequest({
  method: 'POST', url: state.p.callback_url, body, json: false,
  headers: { 'content-type': 'application/json', 'x-estateflow-signature': sig },
});
return [{ json: typeof res === 'string' ? JSON.parse(res) : res }];
"""


def node(name, typ, version, x, params):
    return {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, name + typ)), "name": name, "type": typ,
            "typeVersion": version, "position": [x, 300], "parameters": params}


def build(d):
    nodes = [node(f"Webhook: {d['trigger_event']}", "n8n-nodes-base.webhook", 2, 0, {
        "httpMethod": "POST", "path": d["n8n_webhook_path"], "responseMode": "onReceived", "options": {"rawBody": True}})]
    nodes[0]["webhookId"] = str(uuid.uuid5(uuid.NAMESPACE_URL, d["n8n_webhook_path"]))
    nodes.append(node("Verify EstateFlow signature", "n8n-nodes-base.code", 2, 240, {"jsCode": VERIFY}))
    for i, st in enumerate(d["steps"]):
        code = STEP.replace("__NAME__", st["name"].replace("'", "")).replace("__ACTION__", st["action"]).replace("__ID__", st["id"])
        nodes.append(node(st["name"], "n8n-nodes-base.code", 2, 480 + 240 * i, {"jsCode": code}))
    nodes.append(node("Report completion", "n8n-nodes-base.code", 2, 480 + 240 * len(d["steps"]), {"jsCode": COMPLETE}))
    conns = {a["name"]: {"main": [[{"node": b["name"], "type": "main", "index": 0}]]} for a, b in zip(nodes, nodes[1:])}
    return {"name": f"EstateFlow — {d['name']}", "nodes": nodes, "connections": conns, "active": False,
            "settings": {"executionOrder": "v1"}, "meta": {"estateflow_key": d["key"], "trigger_event": d["trigger_event"]}}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for d in WORKFLOW_DEFINITIONS:
        f = OUT / f"{d['key']}.json"
        f.write_text(json.dumps(build(d), indent=2, ensure_ascii=False), encoding="utf-8")
        print("wrote", f.relative_to(OUT.parent.parent))
