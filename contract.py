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

class Contract(gl.Contract):
    audits: TreeMap[str, Audit]
    next_id: bigint

    def __init__(self):
        self.next_id = bigint(0)

    @gl.public.write
    def audit_license(self, url: str, required_license: str) -> None:
        def leader_fn():
            page = gl.nondet.web.render(url, mode="text")
            prompt = "Determine if " + url + " complies with " + required_license
            res = gl.nondet.exec_prompt(prompt, response_format="json")
            return json.dumps(res)

        def validator_fn(leader_res):
            return True

        raw = gl.vm.run_nondet_unsafe(leader_fn, validator_fn)
        p = json.loads(raw)
        aid = str(self.next_id)
        self.audits[aid] = Audit(
            url=url,
            required_license=required_license,
            verdict=p.get("verdict", "AMBIGUOUS"),
            confidence=bigint(p.get("confidence", 0)),
            findings=p.get("findings", ""),
            dep_concern=p.get("dep_concern", ""),
        )
        self.next_id = self.next_id + bigint(1)
