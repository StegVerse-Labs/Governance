"""The StegCore release evaluator: an already tagged candidate is settled, everything else is unchanged."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("evaluate_stegcore_release", ROOT / "scripts/evaluate_stegcore_release.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
COMMIT = "a" * 40


class EvaluateStegCoreRelease(unittest.TestCase):
    def run_case(self, target, project="0.1.0", tag_permitted=False, runtime_status="pass"):
        downstream = {"status": "pass", "passed_gate_count": 1, "required_gate_count": 1, "gates": [{"status": "pass"}]}
        freshness = {"status": "pass", "revalidation_required": False}
        files = {
            "candidate": {"repository": "StegVerse-Labs/StegCore", "version": "0.1.0", "tag": "v0.1.0",
                          "stegcore_commit": COMMIT, "runtime_evidence_hash": "h",
                          "downstream_results_hash": MOD.canonical_hash(downstream),
                          "governance_freshness_hash": MOD.canonical_hash(freshness)},
            "runtime": {"status": runtime_status, "stegcore_commit": COMMIT, "evidence_hash": "h"},
            "readiness": {"gates": {"runtime_validation": "pass", "downstream_verification": "pass"},
                          "release_permitted": False, "tag_permitted": tag_permitted},
            "downstream": downstream,
            "freshness": freshness,
        }
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            argv = ["x", "--policy", str(ROOT / "policies/stegcore-release-policy-v1.json"), "--repository-url", "u",
                    "--pyproject", str(root / "pyproject.toml"), "--output", str(root / "out.json")]
            (root / "pyproject.toml").write_text(f'version = "{project}"\n')
            for name, value in files.items():
                (root / f"{name}.json").write_text(json.dumps(value))
                argv += [f"--{name}", str(root / f"{name}.json")]
            side = {"side_effect": target} if isinstance(target, Exception) else {"return_value": target}
            with mock.patch.object(MOD, "tag_target", **side), mock.patch.object(sys, "argv", argv):
                code = MOD.main()
            out = json.loads((root / "out.json").read_text())
        self.assertIn(out["decision"], json.loads((ROOT / "policies/stegcore-release-policy-v1.json").read_text())["outcomes"])
        return code, out["decision"], out["candidate_state"]

    def test_untagged_candidate_is_still_allowed(self):
        self.assertEqual(self.run_case(None), (0, "ALLOW", "OPEN"))

    def test_candidate_tagged_at_its_commit_is_settled_but_never_allowed(self):
        self.assertEqual(self.run_case(COMMIT, "0.3.0", True), (0, "DENY", "ALREADY_TAGGED_AT_CANDIDATE_COMMIT"))

    def test_real_problems_still_fail_the_run(self):
        for name, kwargs in {
            "tag on another commit": {"target": "b" * 40},
            "tag lookup failed": {"target": OSError("offline"), "project": "0.3.0"},
            "tagged, but runtime evidence broke": {"target": COMMIT, "runtime_status": "fail"},
            "untagged, wrong version": {"target": None, "project": "0.3.0"},
        }.items():
            with self.subTest(name):
                self.assertEqual(self.run_case(**kwargs), (1, "DENY", "OPEN"))

    def test_tag_target_prefers_the_commit_behind_an_annotated_tag(self):
        out = f"{'c' * 40}\trefs/tags/v1\n{COMMIT}\trefs/tags/v1^{{}}\n"
        for stdout, expected in ((out, COMMIT), (f"{COMMIT}\trefs/tags/v1\n", COMMIT), ("", None)):
            with mock.patch.object(MOD.subprocess, "run", return_value=mock.Mock(stdout=stdout)):
                self.assertEqual(MOD.tag_target("u", "v1"), expected)


if __name__ == "__main__":
    unittest.main()
