export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };

  const response = await fetch(path, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (data && typeof data.detail === "string") {
        detail = data.detail;
      } else if (data && data.detail) {
        detail = JSON.stringify(data.detail);
      }
    } catch {
      // Ignore JSON parse failures on error body
    }
    throw new ApiError(response.status, detail);
  }

  return response.json() as Promise<T>;
}

export function buildQueryString(params: Record<string, string | number | boolean | undefined | null>): string {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") {
      qs.set(key, String(val));
    }
  });
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}
