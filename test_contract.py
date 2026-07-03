"""
Tests for LicenseComplianceOracle
Uses gltest with mock LLM and web responses.

Run:
    pip install genlayer-test
    python -m pytest test_contract.py -v
"""
import json
import pytest
from gltest import get_contract_factory, get_gl_client
from gltest.assertions import tx_execution_failed

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    return get_gl_client()


@pytest.fixture
def deploy(client):
    factory = get_contract_factory(contract_file_path="contract.py")
    contract = factory.deploy(args=[])
    return contract


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def install_mocks(client, verdict="COMPLIANT", confidence=85,
                  findings="License matches.", dep_concern="None.",
                  web_body="MIT License\nCopyright 2024",
                  prompt_pattern=".*",
                  web_pattern=".*"):
    """Install LLM and web mocks before a non-deterministic transaction."""
    mock_response = json.dumps({
        "verdict": verdict,
        "confidence": confidence,
        "findings": findings,
        "dep_concern": dep_concern,
    })
    client.provider.make_request(method="sim_installMocks", params={
        "llm_mocks": {prompt_pattern: mock_response},
        "web_mocks": {web_pattern: {"status": 200, "body": web_body}},
    })


# ---------------------------------------------------------------------------
# Happy path tests
# ---------------------------------------------------------------------------

class TestHappyPath:

    def test_audit_compliant(self, client, deploy):
        """A repo with matching license should return COMPLIANT."""
        install_mocks(client, verdict="COMPLIANT", confidence=90,
                      findings="Repo uses MIT, matches requirement.",
                      dep_concern="No dependency conflicts found.",
                      prompt_pattern="MIT License",
                      web_pattern="example/repo")

        deploy.audit_license(args=["https://github.com/example/repo", "MIT"]).transact()

        result = json.loads(deploy.get_audit(args=["0"]).call())
        assert result["verdict"] == "COMPLIANT"
        assert result["confidence"] == 90
        assert result["url"] == "https://github.com/example/repo"
        assert result["required_license"] == "MIT"

    def test_audit_violation(self, client, deploy):
        """A repo with incompatible license should return VIOLATION."""
        install_mocks(client, verdict="VIOLATION", confidence=88,
                      findings="Repo uses GPL-3.0 but MIT was required.",
                      dep_concern="GPL is incompatible with MIT requirement.",
                      web_body="GPL-3.0 License\nAll rights reserved",
                      prompt_pattern="GPL-3.0 License",
                      web_pattern="example/gpl-repo")

        deploy.audit_license(
            args=["https://github.com/example/gpl-repo", "MIT"]
        ).transact()

        result = json.loads(deploy.get_audit(args=["0"]).call())
        assert result["verdict"] == "VIOLATION"

    def test_audit_ambiguous(self, client, deploy):
        """A repo with unclear licensing should return AMBIGUOUS."""
        install_mocks(client, verdict="AMBIGUOUS", confidence=35,
                      findings="No LICENSE file found. README mentions dual license.",
                      dep_concern="Cannot determine dependency licenses.",
                      web_body="Some code here, no license file visible",
                      prompt_pattern="no license file visible",
                      web_pattern="example/no-license")

        deploy.audit_license(
            args=["https://github.com/example/no-license", "Apache-2.0"]
        ).transact()

        result = json.loads(deploy.get_audit(args=["0"]).call())
        assert result["verdict"] == "AMBIGUOUS"

    def test_multiple_audits(self, client, deploy):
        """Multiple audits should increment ID and all be retrievable."""
        # Audit 1
        install_mocks(client, verdict="COMPLIANT", confidence=92,
                      prompt_pattern="REQUIRED LICENSE: MIT",
                      web_pattern="a/repo1")
        deploy.audit_license(
            args=["https://github.com/a/repo1", "MIT"]
        ).transact()

        # Audit 2
        install_mocks(client, verdict="VIOLATION", confidence=80,
                      prompt_pattern="REQUIRED LICENSE: Apache-2.0",
                      web_pattern="b/repo2")
        deploy.audit_license(
            args=["https://github.com/b/repo2", "Apache-2.0"]
        ).transact()

        assert deploy.get_audit_count(args=[]).call() == 2

        all_audits = json.loads(deploy.get_all_audits(args=[]).call())
        assert len(all_audits) == 2
        assert all_audits[0]["verdict"] == "COMPLIANT"
        assert all_audits[1]["verdict"] == "VIOLATION"

    def test_filter_by_verdict(self, client, deploy):
        """get_audits_by_verdict should filter correctly."""
        install_mocks(client, verdict="COMPLIANT", confidence=90,
                      web_body="Filter Test 1", prompt_pattern="Filter Test 1",
                      web_pattern="a/ok")
        deploy.audit_license(args=["https://github.com/a/ok", "MIT"]).transact()

        install_mocks(client, verdict="VIOLATION", confidence=85,
                      web_body="Filter Test 2", prompt_pattern="Filter Test 2",
                      web_pattern="b/bad")
        deploy.audit_license(args=["https://github.com/b/bad", "MIT"]).transact()

        install_mocks(client, verdict="COMPLIANT", confidence=88,
                      web_body="Filter Test 3", prompt_pattern="Filter Test 3",
                      web_pattern="c/ok2")
        deploy.audit_license(args=["https://github.com/c/ok2", "MIT"]).transact()

        compliant = json.loads(
            deploy.get_audits_by_verdict(args=["COMPLIANT"]).call()
        )
        assert len(compliant) == 2

        violations = json.loads(
            deploy.get_audits_by_verdict(args=["VIOLATION"]).call()
        )
        assert len(violations) == 1


# ---------------------------------------------------------------------------
# Edge case & input validation tests
# ---------------------------------------------------------------------------

class TestEdgeCases:

    def test_empty_url_rejected(self, client, deploy):
        """Empty URL should reject with error."""
        r = deploy.audit_license(args=["", "MIT"]).transact()
        assert tx_execution_failed(r, match_std_err="url must not be empty")

    def test_bad_protocol_rejected(self, client, deploy):
        """URL without http(s) should reject with error."""
        r = deploy.audit_license(args=["ftp://bad.com/repo", "MIT"]).transact()
        assert tx_execution_failed(r, match_std_err="url must start with http")

    def test_empty_license_rejected(self, client, deploy):
        """Empty required_license should reject with error."""
        r = deploy.audit_license(args=["https://github.com/x/y", ""]).transact()
        assert tx_execution_failed(r, match_std_err="required_license must not be empty")

    def test_whitespace_only_license_rejected(self, client, deploy):
        """Whitespace-only required_license should reject with error."""
        r = deploy.audit_license(args=["https://github.com/x/y", "   "]).transact()
        assert tx_execution_failed(r, match_std_err="required_license must not be empty")

    def test_nonexistent_audit_id(self, client, deploy):
        """Querying a non-existent audit ID should raise UserError."""
        with pytest.raises(Exception, match="audit not found"):
            deploy.get_audit(args=["999"]).call()

    def test_unreachable_page(self, client, deploy):
        """Unreachable page should produce AMBIGUOUS with low confidence."""
        install_mocks(client, verdict="AMBIGUOUS", confidence=15,
                      findings="Page unreachable or empty.",
                      dep_concern="Cannot verify.",
                      web_body="",
                      prompt_pattern="No details provided.",
                      web_pattern="404/gone")

        deploy.audit_license(
            args=["https://github.com/404/gone", "MIT"]
        ).transact()

        result = json.loads(deploy.get_audit(args=["0"]).call())
        assert result["verdict"] == "AMBIGUOUS"
        assert result["confidence"] <= 30

    def test_long_findings_truncated(self, client, deploy):
        """Findings longer than 500 chars should be truncated."""
        long_text = "A" * 800
        install_mocks(client, verdict="COMPLIANT", confidence=70,
                      findings=long_text, dep_concern="None.",
                      web_body="Long Findings Test",
                      prompt_pattern="Long Findings Test",
                      web_pattern="x/y")

        deploy.audit_license(
            args=["https://github.com/x/y", "MIT"]
        ).transact()

        result = json.loads(deploy.get_audit(args=["0"]).call())
        assert len(result["findings"]) <= 500
