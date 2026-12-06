"""Collect locally and publish only validated public JSON to the state branch."""
import argparse
import fcntl
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from market_weather.calendar import is_cn_session
from market_weather.storage import atomic_json


def git(*args, cwd=ROOT):
    return subprocess.check_output(
        ['git', '-c', 'credential.helper=', '-c', 'credential.helper=!gh auth git-credential', *args],
        cwd=cwd, text=True, stderr=subprocess.PIPE, timeout=90).strip()


def validate_public(snapshot):
    if snapshot.get('schema_version') != '1.0' or not snapshot.get('snapshot_id'):
        raise ValueError('invalid snapshot identity')
    for key in ('started_at', 'published_at'):
        stamp = datetime.fromisoformat(snapshot[key])
        if stamp.tzinfo is None or stamp > datetime.now(timezone.utc):
            raise ValueError('invalid snapshot time')
    if 'evidence' in snapshot or 'settings_sha256' in snapshot:
        raise ValueError('raw internal snapshot must not be published')
    if not snapshot.get('publication', {}).get('research_only'):
        raise ValueError('public export is required')
    sources = ('industry', 'cn_market', 'global', 'news')
    if not any(snapshot['modules'].get(k, {}).get('status') in ('succeeded', 'partial')
               and not snapshot['modules'][k].get('carried_forward')
               and snapshot['modules'][k].get('data') for k in sources):
        raise ValueError('no source module succeeded; preserve last published snapshot')
    json.dumps(snapshot, allow_nan=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--trigger', choices=('manual', 'schedule'), default='manual')
    p.add_argument('--publish', action='store_true', help='push validated export to origin/state')
    p.add_argument('--publish-only', action='store_true', help='publish an already validated export collected in the last hour')
    a = p.parse_args()
    if a.publish_only and not a.publish:
        p.error('--publish-only requires --publish')
    settings = json.loads((ROOT / 'config/settings.json').read_text())
    if a.publish and not settings.get('website_publication_enabled', True):
        raise ValueError('网页发布已停用，请使用 scripts/research_local.py 生成本地研究')
    from zoneinfo import ZoneInfo
    now = datetime.now(timezone.utc)
    if a.trigger == 'schedule' and not is_cn_session(now.astimezone(ZoneInfo('Asia/Shanghai')).date()):
        print('非A股交易日，跳过'); return 0
    local = ROOT / '.local'
    local.mkdir(exist_ok=True)
    with (local / 'refresh.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('已有采集运行，跳过'); return 0
        # Fetch must succeed before collecting: never overwrite remote state on a network failure.
        git('fetch', 'origin', 'state')
        head = git('rev-parse', 'FETCH_HEAD')
        prior = json.loads(git('show', head + ':latest.json'))
        tracking = json.loads(git('show', head + ':tracking.json'))
        data = local / 'data'
        if not (data / 'latest.json').exists() or datetime.fromisoformat(prior['started_at']) >= datetime.fromisoformat(json.loads((data / 'latest.json').read_text())['started_at']):
            atomic_json(data / 'latest.json', prior)
            atomic_json(data / 'tracking.json', tracking)
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        # release writes raw data only under .local; bounded output under .release.
        if not a.publish_only:
            subprocess.run([sys.executable, 'scripts/release.py', '--trigger', a.trigger], cwd=ROOT, env=env, check=True, timeout=1200)
        export = ROOT / '.release' / 'latest.json'
        snapshot = json.loads(export.read_text())
        validate_public(snapshot)
        if (datetime.now(timezone.utc) - datetime.fromisoformat(snapshot['started_at'])).total_seconds() > 3600:
            raise ValueError('export is over one hour old; collect again')
        subprocess.run(['node', '--input-type=module', '-e',
                        "import {readFileSync} from 'node:fs'; import {parseSnapshot} from './web/src/lib/validate.ts';"
                        "const s=parseSnapshot(JSON.parse(readFileSync('.release/latest.json','utf8')));"
                        "if(!Object.values(s.modules).some(m=>m?.data!==undefined && m.status!=='failed')) throw Error('No usable modules');"],
                       cwd=ROOT, check=True, timeout=30)
        if datetime.fromisoformat(snapshot['started_at']) <= datetime.fromisoformat(prior['started_at']):
            raise ValueError('export is not newer than published data')
        report = {'snapshot_id': snapshot['snapshot_id'], 'published_at': snapshot['published_at'],
                  'publisher': 'codex_local', 'modules': {k: v['status'] for k, v in snapshot['modules'].items()}}
        if a.publish:
            with tempfile.TemporaryDirectory(prefix='market-weather-state-') as tmp:
                state = Path(tmp) / 'state'
                git('worktree', 'add', '--detach', str(state), head)
                try:
                    atomic_json(state / 'latest.json', snapshot)
                    atomic_json(state / 'tracking.json', json.loads((ROOT / '.release/tracking.json').read_text()))
                    atomic_json(state / 'health.json', report)
                    git('add', 'latest.json', 'tracking.json', 'health.json', cwd=state)
                    git('commit', '-m', 'data: local refresh ' + snapshot['snapshot_id'], cwd=state)
                    # Ordinary push rejects a concurrent writer; no force or automatic rebase of snapshots.
                    git('push', 'origin', 'HEAD:state', cwd=state)
                    report['commit'] = git('rev-parse', 'HEAD', cwd=state)
                finally:
                    git('worktree', 'remove', '--force', str(state))
        atomic_json(local / 'last-refresh.json', report)
        print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        print('刷新未完成，远端有效结果保留：' + str(error), file=sys.stderr)
        sys.exit(1)
