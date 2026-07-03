# v0.2.16
# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *

import json
import typing
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# LicenseComplianceOracle
#
# A reusable GenLayer primitive that audits a public code repository against
# a required license type. A decentralized LLM jury fetches the live repo
# page, inspects the LICENSE file, README headers, and dependency manifests,
# then issues a compliance verdict: COMPLIANT / VIOLATION / AMBIGUOUS.
#
# Consensus: custom validator via run_nondet_unsafe. The validator re-runs
# the full analysis independently and agrees only when (a) the verdict
# matches and (b) the confidence falls in the same band. This checks the
# MEANING of the ruling, not the JSON shape.
#
# Reuse: any builder can plug this primitive into grant disbursement gates,
# code marketplace listings, automated audit pipelines, or DAO treasury
# release conditions -- parameterised by (url, required_license).
# ---------------------------------------------------------------------------


LICENSE_FAMILIES = (
    "MIT", "Apache-2.0", "GPL-2.0", "GPL-3.0", "LGPL-2.1", "LGPL-3.0",
    "BSD-2-Clause", "BSD-3-Clause", "MPL-2.0", "ISC", "AGPL-3.0",
    "Unlicense", "CC0-1.0", "BSL-1.0", "0BSD",
)


@allow_storage
@dataclass
class Audit:
    url: str
    required_license: str
    verdict: str          # COMPLIANT | VIOLATION | AMBIGUOUS
    confidence: bigint    # 0..100
    findings: str         # one-paragraph rationale (max 500 chars)
    dep_concern: str      # dependency-level notes (max 300 chars)


def _norm_verdict(raw: str) -> str:
    """Defensively normalise a verdict string to one of three labels."""
    v = str(raw or "").strip().upper()
    if "VIOLA" in v or "FAIL" in v or "NON" in v or "BREACH" in v:
        return "VIOLATION"
    if "AMBI" in v or "PARTIAL" in v or "UNCLEAR" in v or "UNKNOWN" in v:
        return "AMBIGUOUS"
    if "COMPL" in v or "PASS" in v or "OK" == v or "YES" in v:
        return "COMPLIANT"
    return "AMBIGUOUS"


def _conf_band(c) -> int:
    """Map confidence 0-100 into coarse bands for consensus comparison."""
    try:
        c = int(c)
    except Exception:
        c = 0
    if c < 30:
        return 0   # low
    if c < 70:
        return 1   # medium
    return 2       # high


def _clamp_conf(raw) -> int:
    try:
        return max(0, min(100, int(raw)))
    except Exception:
        return 0


def _safe_str(val, maxlen: int) -> str:
    s = str(val or "").strip()
    if len(s) > maxlen:
        s = s[:maxlen]
    return s if s else "No details provided."


class Contract(gl.Contract):
    audits: TreeMap[str, Audit]
    next_id: bigint

    def __init__(self):
        self.next_id = bigint(0)

    # ------------------------------------------------------------------
    # WRITE: run a license compliance audit
    # ------------------------------------------------------------------
    @gl.public.write
    def audit_license(self, url: str, required_license: str) -> None:
        # --- input validation (deterministic) ---
        if not url or not url.strip():
            raise gl.vm.UserError("url must not be empty")
        if not (url.startswith("http://") or url.startswith("https://")):
            raise gl.vm.UserError("url must start with http:// or https://")
        if not required_license or not required_license.strip():
            raise gl.vm.UserError("required_license must not be empty")

        u = url.strip()
        lic = required_license.strip()

        # capture known families for prompt context
        families_hint = ", ".join(LICENSE_FAMILIES)

        # --- leader function (non-deterministic) ---
        def leader_fn():
            page = gl.nondet.web.render(u, mode="text")
            evidence = _safe_str(page, 8000)

            prompt = (
                "You are a software license compliance auditor on a "
                "decentralized court.\n\n"
                "TASK: Determine whether the repository at the URL below "
                "complies with the REQUIRED LICENSE.\n\n"
                "REQUIRED LICENSE: " + lic + "\n\n"
                "KNOWN LICENSE FAMILIES (for reference): "
                + families_hint + "\n\n"
                "REPOSITORY PAGE CONTENT:\n---\n"
                + evidence + "\n---\n\n"
                "ANALYSIS STEPS:\n"
                "1. Identify the LICENSE file or license header. "
                "If none found, note it.\n"
                "2. Check if the stated license matches or is compatible "
                "with the required license.\n"
                "3. Look for dependency manifests (package.json, "
                "requirements.txt, Cargo.toml, go.mod, etc). "
                "Flag any dependencies whose licenses are known to be "
                "incompatible with the required license.\n"
                "4. Issue a verdict.\n\n"
                "VERDICT RULES:\n"
                "- COMPLIANT: the repo clearly uses the required license "
                "(or a compatible one) and no dependency conflict is "
                "apparent.\n"
                "- VIOLATION: the repo uses a clearly incompatible license, "
                "or has no license at all when one is required.\n"
                "- AMBIGUOUS: the license is unclear, dual-licensed with "
                "uncertain interaction, or dependency info is missing.\n"
                "- If the page is empty or unreachable, verdict AMBIGUOUS "
                "with low confidence.\n\n"
                "Respond ONLY as JSON (no markdown fences):\n"
                '{"verdict":"COMPLIANT"|"VIOLATION"|"AMBIGUOUS",'
                '"confidence":<integer 0-100>,'
                '"findings":"<one paragraph, max 120 words>",'
                '"dep_concern":"<dependency issues if any, max 60 words>'
                '"}'
            )

            res = gl.nondet.exec_prompt(prompt, response_format="json")

            verdict = _norm_verdict(res.get("verdict", "AMBIGUOUS"))
            conf = _clamp_conf(res.get("confidence", 0))
            findings = _safe_str(res.get("findings", ""), 500)
            dep_concern = _safe_str(res.get("dep_concern", ""), 300)

            return json.dumps({
                "verdict": verdict,
                "confidence": conf,
                "findings": findings,
                "dep_concern": dep_concern,
            }, sort_keys=True)

        # --- validator function (checks MEANING, not format) ---
        def validator_fn(leader_res: typing.Any) -> bool:
            if not isinstance(leader_res, gl.vm.Return):
                return False
            try:
                leader = json.loads(leader_res.calldata)
            except Exception:
                return False

            # validator runs its own independent analysis
            mine_raw = leader_fn()
            try:
                mine = json.loads(mine_raw)
            except Exception:
                return False

            # consensus criterion 1: same verdict
            lv = _norm_verdict(leader.get("verdict"))
            mv = _norm_verdict(mine.get("verdict"))
            if lv != mv:
                return False

            # consensus criterion 2: same confidence band
            lb = _conf_band(leader.get("confidence"))
            mb = _conf_band(mine.get("confidence"))
            if lb != mb:
                return False

            return True

        # --- execute with consensus ---
        raw = gl.vm.run_nondet_unsafe(leader_fn, validator_fn)
        p = json.loads(raw)

        # --- persist result (deterministic) ---
        aid = str(self.next_id)
        self.audits[aid] = Audit(
            url=u,
            required_license=lic,
            verdict=_norm_verdict(p.get("verdict")),
            confidence=bigint(_clamp_conf(p.get("confidence"))),
            findings=_safe_str(p.get("findings"), 500),
            dep_concern=_safe_str(p.get("dep_concern"), 300),
        )
        self.next_id = self.next_id + bigint(1)

    # ------------------------------------------------------------------
    # VIEW: read audit results
    # ------------------------------------------------------------------
    @gl.public.view
    def get_audit(self, audit_id: str) -> str:
        if audit_id not in self.audits:
            raise gl.vm.UserError("audit not found")
        a = self.audits[audit_id]
        return json.dumps({
            "id": audit_id,
            "url": a.url,
            "required_license": a.required_license,
            "verdict": a.verdict,
            "confidence": int(a.confidence),
            "findings": a.findings,
            "dep_concern": a.dep_concern,
        })

    @gl.public.view
    def get_all_audits(self) -> str:
        out = []
        for i in range(int(self.next_id)):
            aid = str(i)
            if aid in self.audits:
                out.append(json.loads(self.get_audit(aid)))
        return json.dumps(out)

    @gl.public.view
    def get_audit_count(self) -> int:
        return int(self.next_id)

    @gl.public.view
    def get_audits_by_verdict(self, verdict: str) -> str:
        target = _norm_verdict(verdict)
        out = []
        for i in range(int(self.next_id)):
            aid = str(i)
            if aid in self.audits:
                a = self.audits[aid]
                if a.verdict == target:
                    out.append(json.loads(self.get_audit(aid)))
        return json.dumps(out)
