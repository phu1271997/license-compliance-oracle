# LicenseComplianceOracle

A reusable GenLayer **Intelligent Contract primitive** that audits public code repositories for license compliance using a decentralized AI jury.

## What it does

Given a repository URL and a required license type, the contract:

1. **Fetches** the live repository page (LICENSE file, README, dependency manifests)
2. **Analyzes** whether the repo's actual license matches (or is compatible with) the required license
3. **Inspects dependencies** for transitive license conflicts (package.json, requirements.txt, Cargo.toml, etc.)
4. **Issues a consensus verdict**: `COMPLIANT`, `VIOLATION`, or `AMBIGUOUS` — with a confidence score (0–100) and human-readable rationale

All rulings are persisted on-chain and queryable by ID or verdict type.

## Why it matters

License compliance is a **subjective, context-dependent judgment** — exactly the kind of decision traditional smart contracts cannot make. "Is MIT compatible with Apache-2.0?" has a clear answer, but "Does this repo actually comply, considering its dependencies and headers?" requires reading real content and reasoning about it. This is what GenLayer's AI consensus layer was built for.

### Use cases (reusable primitive)

- **Grant disbursement gates**: release treasury funds only after a repo passes license audit
- **Code marketplace listings**: verify sellers' repos meet platform license requirements before listing
- **DAO contribution acceptance**: auto-screen PRs/repos for license compatibility
- **Automated audit pipelines**: batch-check multiple repos against organizational license policy
- **Insurance/bounty conditions**: verify license claims before payouts

## How consensus works

This contract uses **custom validator logic** via `gl.vm.run_nondet_unsafe(leader_fn, validator_fn)` — the strongest consensus pattern in GenLayer.

### Leader phase
The leader validator fetches the live repo page, constructs a detailed analysis prompt, and runs it through its LLM. The result is normalized into a structured JSON payload with verdict, confidence, findings, and dependency concerns.

### Validator phase
Each validator **independently re-runs the entire analysis** (fetching the page and prompting its own LLM). It then compares its independent result against the leader's:

- **Criterion 1 — Same verdict**: the normalized verdict (COMPLIANT/VIOLATION/AMBIGUOUS) must match
- **Criterion 2 — Same confidence band**: confidence is bucketed into bands (0–29 = low, 30–69 = medium, 70–100 = high); bands must match

This means consensus is reached on the **meaning** of the ruling, not on exact wording or JSON formatting. Two validators can phrase their findings differently but still agree if they reach the same conclusion with comparable certainty.

### Why not format-only validation?
A format-only validator (checking JSON keys exist) would let two validators pass even if one said COMPLIANT and the other said VIOLATION — defeating the purpose. Our validator rejects disagreement on substance.

## Public API

### Write methods (cost gas)

| Method | Parameters | Description |
|---|---|---|
| `audit_license` | `url: str`, `required_license: str` | Run a license compliance audit on a repository |

### View methods (free)

| Method | Parameters | Returns |
|---|---|---|
| `get_audit` | `audit_id: str` | JSON object with full audit details |
| `get_all_audits` | — | JSON array of all audits |
| `get_audit_count` | — | Integer count of audits performed |
| `get_audits_by_verdict` | `verdict: str` | JSON array filtered by verdict type |

### Response format

```json
{
  "id": "0",
  "url": "https://github.com/example/repo",
  "required_license": "MIT",
  "verdict": "COMPLIANT",
  "confidence": 85,
  "findings": "Repository LICENSE file contains MIT License header...",
  "dep_concern": "No incompatible dependency licenses detected."
}
```

## Supported license families

The prompt provides context for these common families (non-exhaustive — the LLM can reason about any license):

MIT, Apache-2.0, GPL-2.0, GPL-3.0, LGPL-2.1, LGPL-3.0, BSD-2-Clause, BSD-3-Clause, MPL-2.0, ISC, AGPL-3.0, Unlicense, CC0-1.0, BSL-1.0, 0BSD

## Input validation & edge cases

- Empty or whitespace-only URL/license → `UserError`
- URL without `http://` or `https://` → `UserError`
- Unreachable/empty page → verdict `AMBIGUOUS` with low confidence
- Malformed LLM JSON → defensive parsing with fallback defaults
- Findings/dep_concern exceeding length limits → truncated
- Non-existent audit ID → `UserError`
- Verdict normalization handles synonyms: "FAIL"/"BREACH"/"NON-COMPLIANT" → VIOLATION, etc.

## Project structure

```
license_compliance_oracle/
  contract.py          # The intelligent contract (pure ASCII)
  test_contract.py     # Tests with mock LLM/web (gltest + pytest)
  README.md            # This file
```

## Deployment

- **Contract Address**: `0x144db3AA116046303716635D0af9e6A66dD6776a`
- **Network**: `studionet`

### Worked Example (Illustrative)

#### Example Input
```python
# Calling write method to run license compliance audit
contract.audit_license(
    url="https://github.com/example/repo",
    required_license="MIT"
)
```

#### Expected Output (Retrieved via `get_audit`)
```json
{
  "id": "0",
  "url": "https://github.com/example/repo",
  "required_license": "MIT",
  "verdict": "COMPLIANT",
  "confidence": 90,
  "findings": "Repository LICENSE file contains MIT License header. The project uses MIT throughout, which perfectly complies with the required MIT license.",
  "dep_concern": "No dependency issues or license compatibility concerns were detected."
}
```

## How to deploy

1. Open [GenLayer Studio](https://studio.genlayer.com/contracts)
2. Paste `contract.py` contents
3. Deploy → verify `Result: SUCCESS`
4. Call `audit_license` with a GitHub URL and license type
5. Query results with `get_audit("0")`

## How to test

```bash
pip install genlayer-test pytest
python -m pytest test_contract.py -v
```

## Technical notes

- Contract file is pure ASCII (no unicode in source — R25)
- `from genlayer import *` at line 3 (R26)
- Storage uses `bigint` for numbers, `TreeMap[str, Audit]` for records (R14, R19)
- Struct uses `@allow_storage @dataclass` (R18)
- All `gl.nondet.*` calls inside inner functions via `run_nondet_unsafe` (R7)
- No `self` access inside non-deterministic blocks

---

*Built for the GenLayer Builder Program — Intelligent Contracts contribution track.*
