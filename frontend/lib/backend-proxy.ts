const BACKEND_URL = (process.env.BACKEND_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
)

export async function proxyToBackend(
  path: string,
  init?: RequestInit,
): Promise<Response> {
  try {
    const response = await fetch(`${BACKEND_URL}${path}`, {
      ...init,
      cache: "no-store",
    })

    const headers: Record<string, string> = {
      "Content-Type":
        response.headers.get("content-type") ?? "application/json",
    }
    const requestId = response.headers.get("x-request-id")
    if (requestId) {
      headers["X-Request-ID"] = requestId
    }

    return new Response(await response.text(), {
      status: response.status,
      headers,
    })
  } catch {
    return Response.json(
      { detail: "Le serveur backend est injoignable." },
      { status: 503 },
    )
  }
}
