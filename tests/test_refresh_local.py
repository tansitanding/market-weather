import copy
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('refresh_local', Path(__file__).resolve().parents[1] / 'scripts/refresh_local.py')
refresh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(refresh)


class PublishGuardTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {'schema_version': '1.0', 'snapshot_id': 'test',
                         'started_at': '2026-01-01T00:00:00+00:00', 'published_at': '2026-01-01T00:01:00+00:00',
                         'publication': {'research_only': True},
                         'modules': {'news': {'status': 'partial', 'data': [{'title': 'example'}]},
                                     'macro': {'status': 'succeeded', 'data': {'summary': 'derived'}}}}

    def test_public_partial_source_is_publishable(self):
        refresh.validate_public(self.snapshot)

    def test_derived_modules_do_not_mask_total_source_failure(self):
        self.snapshot['modules']['news']['status'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'no source'):
            refresh.validate_public(self.snapshot)

    def test_carried_data_does_not_count_as_success(self):
        self.snapshot['modules']['news']['carried_forward'] = True
        with self.assertRaisesRegex(ValueError, 'no source'):
            refresh.validate_public(self.snapshot)

    def test_internal_snapshot_and_invalid_times_are_rejected(self):
        for key, value in [('evidence', {'raw': 'data'}), ('started_at', '2099-01-01T00:00:00+00:00'), ('started_at', '2026-01-01T00:00:00')]:
            with self.subTest(key=key, value=value):
                snapshot = copy.deepcopy(self.snapshot)
                snapshot[key] = value
                with self.assertRaises(ValueError):
                    refresh.validate_public(snapshot)

class IndexFallbackTests(unittest.TestCase):
    def test_sina_index_fallback_does_not_invent_turnover(self):
        from datetime import datetime, timezone
        from market_weather.providers import cn_history
        class FakeFetch:
            def json(self, *_args): raise RuntimeError('primary disconnected')
            def get(self, key, url):
                return b'var=([{"day":"2026-12-02","close":"100","volume":"999"},{"day":"2026-12-03","close":"101","volume":"999"},{"day":"2026-12-04","close":"102","volume":"999"}]);'
        rows = cn_history(FakeFetch(), '000300', datetime(2026,12,4,3,tzinfo=timezone.utc))
        self.assertEqual(len(rows), 2)  # no unfinished intraday bar
        self.assertEqual(rows[-1]['close'], 101)
        self.assertEqual(rows[-1]['source'], 'sina')
        self.assertTrue(all(r['amount'] is None for r in rows))
