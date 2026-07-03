# v0.2.16
# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *

import json
import typing
from dataclasses import dataclass

@allow_storage
@dataclass
class Audit:
    url: str
    required_license: str
    verdict: str
    confidence: bigint
    findings: str
    dep_concern: str

def _norm_verdict(raw: str) -> str:
    v = str(raw or "").strip().upper()
    if "VIOLA" in v or "FAIL" in v or "NON" in v or "BREACH" in v:
        return "VIOLATION"
    if "AMBI" in v or "PARTIAL" in v or "UNCLEAR" in v or "UNKNOWN" in v:
        return "AMBIGUOUS"
    if "COMPL" in v or "PASS" in v or "OK" == v or "YES" in v:
        return "COMPLIANT"
    return "AMBIGUOUS"

def _conf_band(c) -> int:
    try:
        c = int(c)
    except:
        c = 0
    if c < 30: return 0
    if c < 70: return 1
    return 2

class Contract(gl.Contract):
    audits: TreeMap[str, Audit]
    next_id: bigint

    def __init__(self):
        self.next_id = bigint(0)

    @gl.public.write
    def audit_license(self, url: str, required_license: str) -> None:
        def leader_fn():
            page = gl.nondet.web.render(url, mode="text")
            prompt = "Determine if complies..."
            res = gl.nondet.exec_prompt(prompt, response_format="json")
            return json.dumps({
                "verdict": _norm_verdict(res.get("verdict", "AMBIGUOUS")),
                "confidence": int(res.get("confidence", 0)),
                "findings": res.get("findings", ""),
                "dep_concern": res.get("dep_concern", ""),
            })

        def validator_fn(leader_res):
            if not isinstance(leader_res, gl.vm.Return): return False
            try: leader = json.loads(leader_res.calldata)
            except: return False
            mine_raw = leader_fn()
            try: mine = json.loads(mine_raw)
            except: return False
            if _norm_verdict(leader.get("verdict")) != _norm_verdict(mine.get("verdict")):
                return False
            if _conf_band(leader.get("confidence")) != _conf_band(mine.get("confidence")):
                return False
            return True

        raw = gl.vm.run_nondet_unsafe(leader_fn, validator_fn)
        p = json.loads(raw)
        aid = str(self.next_id)
        self.audits[aid] = Audit(
            url=url,
            required_license=required_license,
            verdict=p.get("verdict"),
            confidence=bigint(p.get("confidence")),
            findings=p.get("findings"),
            dep_concern=p.get("dep_concern"),
        )
        self.next_id = self.next_id + bigint(1)
