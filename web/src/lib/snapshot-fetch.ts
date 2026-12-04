import { parseSnapshot } from "./validate.ts";

// Public, credential-free data channel with an independently deployed fallback.
export function snapshotFetcher(urls: string[], request: typeof fetch = fetch, timeoutMs = 8000): typeof fetch {
  return async (_input, init) => {
    let failure: unknown = Error("没有可用的数据通道");
    for (let i = 0; i < urls.length; i++) {
      if (init?.signal?.aborted) throw Error("读取已取消");
      const controller = new AbortController();
      const abort = () => controller.abort();
      init?.signal?.addEventListener("abort", abort, { once: true });
      const timer = setTimeout(abort, timeoutMs);
      try {
        const url = new URL(urls[i]);
        url.searchParams.set("v", String(Date.now()));
        const response = await request(url.href, { ...init, credentials: "omit", cache: "no-store", signal: controller.signal });
        if (!response.ok) throw Error(`数据通道返回 ${response.status}`);
        const text = await response.text();
        if (text.length > 5_000_000) throw Error("快照过大");
        const value = parseSnapshot(JSON.parse(text));
        if (!Object.values(value.modules).some(m => m?.data !== undefined && m.status !== "failed"))
          throw Error("没有可用模块");
        return new Response(text, { headers: { "Content-Type": "application/json", "X-Snapshot-Fallback": i ? "true" : "false" } });
      } catch (error) { failure = error; }
      finally { clearTimeout(timer); init?.signal?.removeEventListener("abort", abort); }
    }
    throw failure;
  };
}
