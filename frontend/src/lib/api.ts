export type Auth = {
  user: { id: string; email: string; display_name: string };
  csrf_token: string;
};
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
  ) {
    super(message);
  }
}
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Content-Type": "application/json", ...options?.headers },
      signal: options?.signal ?? AbortSignal.timeout(15_000),
    });
  } catch {
    throw new ApiError(0, "Bağlantı kurulamadı. Fikriniz cihazda korunuyor.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      typeof body.detail === "string"
        ? body.detail
        : typeof body.message === "string"
          ? body.message
          : "İşlem tamamlanamadı. Lütfen yeniden deneyin.",
      body.code,
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
