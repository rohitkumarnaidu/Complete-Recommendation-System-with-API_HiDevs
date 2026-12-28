/* Fetch wrapper that normalises API errors and exposes tracing metadata. */

export class ApiError extends Error {
  constructor(message, { status = 0, code = "request_failed", requestId = null, details = null, meta = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
    this.meta = meta;
  }
}

export function parseServerTiming(header) {
  if (!header) return null;
  for (const entry of String(header).split(",")) {
    const [name, ...params] = entry.trim().split(";");
    if (name.trim() !== "app") continue;
    for (const param of params) {
      const [key, raw] = param.trim().split("=");
      if (key === "dur") {
        const value = Number(raw);
        if (Number.isFinite(value)) return value;
      }
    }
  }
  return null;
}

export function createApi({ base = "", getKey = () => "" } = {}) {
  async function request(path, options = {}) {
    const {
      method = "GET",
      body,
      auth = true,
      headers = {},
      rawBody = false,
      timeoutMs = 30000,
    } = options;

    const finalHeaders = { Accept: "application/json", ...headers };
    if (auth) {
      const key = getKey();
      if (key) finalHeaders["X-API-Key"] = key;
    }
    let payload;
    if (body !== undefined) {
      if (rawBody) {
        payload = body;
      } else {
        finalHeaders["Content-Type"] = "application/json";
        payload = JSON.stringify(body);
      }
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const started = performance.now();
    let response;
    try {
      response = await fetch(`${base}${path}`, {
        method,
        headers: finalHeaders,
        body: payload,
        signal: controller.signal,
      });
    } catch (error) {
      clearTimeout(timer);
      const aborted = error?.name === "AbortError";
      throw new ApiError(
        aborted
          ? "The request timed out. Check that the API server is running and try again."
          : "Cannot reach the API. Check your connection and that the server is running.",
        { code: aborted ? "timeout" : "network_error" },
      );
    }
    clearTimeout(timer);
    const elapsed = performance.now() - started;
    const processMs = response.headers.get("X-Process-Time-Ms");
    const serverTiming = response.headers.get("Server-Timing");
    const parsedServerMs = parseServerTiming(serverTiming);
    const legacyServerMs = processMs != null && processMs !== "" ? Number(processMs) : null;
    const serverMs =
      parsedServerMs != null
        ? parsedServerMs
        : legacyServerMs != null && Number.isFinite(legacyServerMs)
          ? legacyServerMs
          : null;
    const meta = {
      status: response.status,
      ok: response.ok,
      ms: Math.round(elapsed),
      serverMs,
      requestId: response.headers.get("X-Request-ID"),
      traceId: response.headers.get("X-Trace-ID"),
      processMs,
      serverTiming,
      at: new Date(),
    };

    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = text;
      }
    }
    if (!response.ok) {
      const detail = data && typeof data === "object" && data.error ? data.error : {};
      const message =
        detail.message ||
        (typeof data === "string" && data ? data : `Request failed with status ${response.status}.`);
      throw new ApiError(message, {
        status: response.status,
        code: detail.code || `http_${response.status}`,
        requestId: detail.request_id || meta.requestId,
        details: detail.details || null,
        meta,
      });
    }
    return { data, meta };
  }

  return { request };
}
