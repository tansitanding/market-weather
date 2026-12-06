"""Run the existing research pipeline and retain reports locally in Codex."""
import argparse
import fcntl
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from market_weather.calendar import is_cn_session
from market_weather.pipeline import collect
from market_weather.storage import atomic_json


def has_fresh_source(snapshot):
    return any(m.get('status') in ('succeeded', 'partial') and m.get('data')
               and not m.get('carried_forward')
               for key in ('industry', 'cn_market', 'global', 'news')
               for m in [snapshot['modules'].get(key, {})])


def render_report(snapshot):
    modules = snapshot['modules']
    rows = ['# 投资研究简报', '',
            f"研究编号：{snapshot['snapshot_id']}",
            f"运行时间：{datetime.fromisoformat(snapshot['started_at']).astimezone(ZoneInfo('Asia/Shanghai')).isoformat()}（北京时间）", '',
            '各模块的资料截至时间独立保留；本报告不执行交易。', '',
            '## 数据状态', '', '| 模块 | 状态 | 数据截至日或采集时间 | 沿用旧资料 |',
            '| --- | --- | --- | --- |']
    for name, m in modules.items():
        data = m.get('data', {})
        as_of = m.get('source_as_of_date') or (data.get('as_of_date') if isinstance(data, dict) else None) or m.get('collected_at') or '未提供'
        rows.append(f"| {name} | {m['status']} | {as_of} | {'是' if m.get('carried_forward') else '否'} |")
    rows += ['', '## 大盘研究', '']
    plan = modules.get('investment', {}).get('data') or {}
    rows += [plan.get('action') or '缺少可验证的数据，暂不生成大盘判断。']
    rows += ['- ' + str(x) for x in plan.get('evidence', [])]
    for name in ('confirm', 'invalidate', 'risk'):
        if plan.get(name): rows.append(f"- {name}：{plan[name]}")
    rows += ['', '## 行业观察', '']
    industry = modules.get('industry', {}).get('data') or {}
    cards = industry.get('recommendations', [])
    rows += [f"- {c['name']}：{c['state']}。{c['conclusion']}" for c in cards]
    if not cards: rows.append('暂无通过当前规则的行业观察。')
    rows += ['', '## 个股观察', '']
    stocks = modules.get('observations', {})
    if stocks.get('explanation'): rows.append(stocks['explanation'])
    for c in stocks.get('data') or []:
        rows += [f"- {c['name']}（{c['code']}）：{c['state']}。{c['conclusion']}",
                 f"  确认条件：{c['trigger']}", f"  失效条件：{c['invalidation']}"]
    rows += ['', '## 全球观测', '']
    for q in modules.get('global', {}).get('data') or []:
        rows.append(f"- {q['name']}：{q['price']} {q.get('unit') or q.get('currency') or ''}；观测 {q.get('observed_at', '未提供')}；来源 {q.get('source', '未提供')}。")
    rows += ['', '## 新闻来源', '']
    for n in (modules.get('news', {}).get('data') or [])[:10]:
        rows.append(f"- {n.get('published_at') or n.get('published_date') or '日期未提供'} · {n['title']} · {n['url']}")
    rows += ['', '## 限制', '', '数据不足时保留缺失或旧值；规则筛选未经收益优势验证。财务估值、X 情绪和13F尚未接入，不生成这些模块的虚构结果。', '']
    return '\n'.join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trigger', choices=('manual', 'schedule'), default='manual')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.trigger == 'schedule' and not is_cn_session(now.astimezone(ZoneInfo('Asia/Shanghai')).date()):
        print('非A股交易日，跳过本地研究'); return 0
    local = ROOT / '.local'
    local.mkdir(exist_ok=True)
    with (local / 'refresh.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('已有研究运行，跳过'); return 0
        snapshot, advanced = collect(local / 'data', now=now)
        if not advanced or not has_fresh_source(snapshot):
            raise ValueError('没有通过校验的新来源资料，保留上次研究简报')
        output = local / 'research'
        reports = output / 'reports'
        reports.mkdir(parents=True, exist_ok=True)
        report = render_report(snapshot)
        (reports / (snapshot['snapshot_id'] + '.md')).write_text(report, encoding='utf-8')
        temporary = output / '.latest.md.tmp'
        temporary.write_text(report, encoding='utf-8')
        temporary.replace(output / 'latest.md')
        result = {'snapshot_id': snapshot['snapshot_id'], 'mode': 'codex_local_only',
                  'report': str(output / 'latest.md'), 'modules': {k: v['status'] for k, v in snapshot['modules'].items()}}
        atomic_json(output / 'latest.json', result)
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        print('本地研究未完成：' + str(error), file=sys.stderr)
        sys.exit(1)
