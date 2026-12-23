import ast
import re
from pathlib import Path
import sys
import unittest


class PublicFiles(unittest.TestCase):
    def test_manifest(self):
        root = Path(__file__).parent
        files = (root/'PUBLIC-REPO.md').read_text('utf-8-sig').split('~~~')[1].split()
        modules = {Path(f).stem for f in files if f.endswith('.py')}
        for name in files:
            path = root/name
            if name.startswith('../.github/'):
                self.assertEqual(name,'../.github/workflows/vigil.yml')
                if not path.exists():
                    path = root/'.github-workflow-earthquakes.yml'
            self.assertTrue(path.is_file() and not path.is_symlink(),name)
            if path.suffix == '.py':
                for node in ast.walk(ast.parse(path.read_text('utf-8-sig'))):
                    if isinstance(node, ast.ImportFrom):
                        self.assertFalse(node.level)
                        names = [node.module]
                    elif isinstance(node, ast.Import):
                        names = [a.name for a in node.names]
                    else:
                        continue
                    for target in names:
                        self.assertIn(target.split('.')[0], sys.stdlib_module_names | modules)
        self.assertFalse({'import_feeds','test_import'} & modules)


class CollectorWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).parent
        draft = root/'.github-workflow-earthquakes.yml'
        path = draft if draft.exists() else root.parent/'.github/workflows/vigil.yml'
        cls.workflow = path.read_text('utf8')
        parts = re.split(r'^  ([\w-]+):\n', cls.workflow.split('\njobs:\n')[1], flags=re.M)
        cls.jobs = dict(zip(parts[1::2], parts[2::2]))

    def test_marker_before_publication(self):
        self.assertNotIn('.htaccess', self.workflow)
        publishers = {k for k, v in self.jobs.items() if '--upload-file' in v}
        self.assertEqual(publishers, set(self.jobs) - {'fixtures'})
        self.assertEqual(len(publishers), 10)
        for name in publishers:
            for step in self.jobs[name].split('      - name:'):
                if '--upload-file' not in step:
                    continue
                with self.subTest(job=name):
                    guard = step.split('--upload-file', 1)[0]
                    self.assertIn('set -euo pipefail', guard)
                    self.assertRegex(guard, r'(?m)^ +curl --fail .*--ssl-reqd .*\\\n'
                                            r' +--show-error --output /dev/null "ftp://\$FTPS_TLS_NAME/\.arok-feeds-root"$')

    def test_dispatch_and_schedule(self):
        header = self.workflow.split('\njobs:')[0]
        dispatch = header.split('  workflow_dispatch:\n')[1].split('  push:')[0]
        self.assertIn('inputs:\n      collector:', dispatch)
        self.assertIn('required: true\n        type: choice', dispatch)
        choices = re.findall(r'^          - ([\w-]+)$', dispatch, re.M)
        self.assertCountEqual(choices, set(self.jobs) - {'fixtures'})
        self.assertIn('default: none',dispatch)
        self.assertIn('options: [none, gdelt-state.json, history.json]',dispatch)
        for job in choices:
            self.assertIn('group: vigil-'+job+'-${{ github.ref }}',self.jobs[job])
            self.assertIn('cancel-in-progress: false',self.jobs[job])
        for name,primary in [('gdelt','gdelt-state.json'),('dials','history.json')]:
            self.assertIn('RESET: ${{ inputs.reset }}',self.jobs[name])
            self.assertRegex(self.jobs[name],r'feeds/prior.py "[^"]+" '+re.escape(primary))
        crons = re.findall(r"- cron: '([^']+)'", header)
        self.assertEqual(len(set(crons)), 10)
        for name in choices:
            condition = ' '.join(self.jobs[name].split('if: >-')[1].split('runs-on:')[0].split())
            cron = re.search(r"github.event.schedule == '([^']+)'", condition)[1]
            crons.remove(cron)
            self.assertEqual(condition,
                "github.ref == format('refs/heads/{0}', github.event.repository.default_branch) && "
                f"((github.event_name == 'workflow_dispatch' && inputs.collector == '{name}') || "
                f"(github.event_name == 'schedule' && vars.VIGIL_ENABLED == 'true' && github.event.schedule == '{cron}'))")
        self.assertFalse(crons)

