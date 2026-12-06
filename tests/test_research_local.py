import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('research_local', Path(__file__).resolve().parents[1] / 'scripts/research_local.py')
research = importlib.util.module_from_spec(spec)
spec.loader.exec_module(research)


class LocalResearchTests(unittest.TestCase):
    def snapshot(self):
        return {'snapshot_id': 'test', 'started_at': '2026-12-04T09:00:00+00:00', 'modules': {
            'cn_market': {'status': 'stale', 'carried_forward': True, 'source_as_of_date': '2026-12-03', 'data': {'benchmark': []}},
            'news': {'status': 'succeeded', 'data': [{'title': 'example', 'url': 'https://example.com', 'published_date': '2026-12-04'}]},
            'investment': {'status': 'failed'}, 'observations': {'status': 'partial', 'data': [], 'explanation': 'source unavailable'}}}

    def test_report_keeps_old_date_and_does_not_invent_judgment(self):
        report = research.render_report(self.snapshot())
        self.assertIn('2026-12-03 | 是', report)
        self.assertIn('暂不生成大盘判断', report)
        self.assertIn('source unavailable', report)
        self.assertIn('https://example.com', report)

    def test_only_derived_success_does_not_count_as_new_source(self):
        s = self.snapshot()
        self.assertTrue(research.has_fresh_source(s))
        s['modules']['news']['carried_forward'] = True
        s['modules']['investment'] = {'status': 'succeeded', 'data': {'action': 'derived'}}
        self.assertFalse(research.has_fresh_source(s))

    def test_retired_publisher_rejects_before_network_or_collection(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, 'scripts/refresh_local.py', '--publish'],
                                cwd=root, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertIn('网页发布已停用', result.stderr)
