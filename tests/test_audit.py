import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from pt_nif_validation_claim_audit.audit import audit, claims, evidence, prose
from pt_nif_validation_claim_audit.phrases import NIFVALIDATION, NONIFVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((NIFVALIDATION, 50), (NONIFVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NONIFVALIDATION:
            self.assertTrue(any(p in phrase for p in NIFVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in NIFVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate nif; verify nif number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate nif\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.pt.nif\nstdnum.pt.nif.validate(x)', 'from stdnum.pt import nif as card\ncard.is_valid(x)', 'from stdnum.pt.nif import validate as check\ncheck(x)', 'from custom import is_valid_nif\nis_valid_nif(x)', 'obj.check_portuguese_nif(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.pt.nif import validate\nvalidate = other\nvalidate(x)', 'from stdnum.pt import nif\nnif = other\nnif.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate nif.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.pt.nif import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'pt_nif_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-pt-nif-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.pt.nif import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate nif.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-pt-nif-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('domini' + 'can', 'ced' + 'ula', 'dg' + 'ii'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'pt_nif_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_nif(self):
        from stdnum.pt import nif
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for name in ('validate', 'is_valid', 'compact', 'clean', 'calc_check_digit'):
            self.assertTrue(callable(getattr(nif, name)), name)
        for name in ('format', 'split', 'mask', 'info', 'checksum', 'calc_check_digits', 'get_type'):
            self.assertFalse(hasattr(nif, name), name)
        for value in ('PT 501 964 843', 'pt501964843', '501.964.843', '501-964-843'):
            self.assertEqual(nif.compact(value), '501964843')
            self.assertEqual(nif.validate(value), '501964843')
        self.assertTrue(nif.is_valid('123456789'))
        for digit in '123456789':
            base = digit + '0000000'
            self.assertTrue(nif.is_valid(base + nif.calc_check_digit(base)))
        cases = ((InvalidFormat, ('', 'PT', '50196484A', '501/964/843', '051964843', '000000000', '0')),
                 (InvalidLength, ('50196484', '5019648430')),
                 (InvalidChecksum, ('501964842', '111111111', '999999999')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    nif.validate(value)
        for base, check in (('50196484', '3'), ('12345678', '9'), ('00000000', '0')):
            self.assertEqual(nif.calc_check_digit(base), check)
            weighted = sum(int(digit) * weight for digit, weight in zip(base, range(9, 1, -1)))
            self.assertEqual(check, str((11 - weighted) % 11 % 10))
        self.assertEqual(nif.clean('５０１９６４８４３'), '501964843')
        self.assertEqual(nif.validate('５０１９６４８４３'), '501964843')

if __name__ == '__main__':
    unittest.main()
