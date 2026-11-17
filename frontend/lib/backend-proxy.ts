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

    return new Response(await response.text(), {
      status: response.status,
      headers: {
        "Content-Type":
          response.headers.get("content-type") ?? "application/json",
      },
    })
  } catch {
    return Response.json(
      { detail: "Le serveur backend est injoignable." },
      { status: 503 },
    )
  }
}
