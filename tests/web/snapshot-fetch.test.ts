import { test } from 'node:test';
import assert from 'node:assert/strict';
import { snapshotFetcher } from '../../web/src/lib/snapshot-fetch.ts';
import { SnapshotStore } from '../../web/src/lib/store.ts';
import { snapshot } from './fixture.ts';

test('valid live JSON bypasses the bundled fallback without credentials', async () => {
  const calls: string[] = [];
  const request = snapshotFetcher(['https://example.com/live', 'https://example.com/fallback'], async (url, options) => {
    calls.push(String(url)); assert.equal(options?.credentials, 'omit');
    return new Response(JSON.stringify(snapshot()));
  });
  const r = await request('ignored');
  assert.equal(calls.length, 1); assert.match(calls[0], /live\?v=/);
  assert.equal(r.headers.get('X-Snapshot-Fallback'), 'false');
});

test('malformed primary JSON falls back and tells the store', async () => {
  const fetcher = snapshotFetcher(['https://example.com/live', 'https://example.com/fallback'], async url =>
    new Response(String(url).includes('/live') ? '{}' : JSON.stringify(snapshot())));
  const store = new SnapshotStore('ignored', undefined, fetcher);
  await store.refresh();
  assert.equal(store.state.snapshot?.snapshot_id, 'test-1');
  assert.match(store.state.note ?? '', /备用快照/);
});

test('timed out primary reaches fallback within the overall store deadline', async () => {
  const fetcher = snapshotFetcher(['https://example.com/live', 'https://example.com/fallback'], async (url, opts) => {
    if (String(url).includes('/fallback')) return new Response(JSON.stringify(snapshot()));
    return new Promise((_resolve, reject) => opts?.signal?.addEventListener('abort', () => reject(Error('timeout'))));
  }, 5);
  const r = await fetcher('ignored');
  assert.equal(r.headers.get('X-Snapshot-Fallback'), 'true');
});

test('fallback cannot roll back a newer local snapshot', async () => {
  const fetcher = snapshotFetcher(['https://example.com/live', 'https://example.com/fallback'], async url =>
    new Response(String(url).includes('/live') ? 'bad' : JSON.stringify(snapshot())));
  const cache = { getItem: () => JSON.stringify(snapshot('newer', '2026-11-21T07:00:00Z')), setItem: () => {} };
  const store = new SnapshotStore('ignored', cache, fetcher);
  await store.refresh(); store.acceptPending();
  assert.equal(store.state.snapshot?.snapshot_id, 'newer');
});
