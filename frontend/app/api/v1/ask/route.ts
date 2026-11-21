import { proxyToBackend } from "@/lib/backend-proxy"

export const dynamic = "force-dynamic"

export async function POST(request: Request) {
  const body = await request.text()
  const requestId = request.headers.get("x-request-id") ?? crypto.randomUUID()

  return proxyToBackend("/api/v1/ask", {
    method: "POST",
    headers: {
      "Content-Type":
        request.headers.get("content-type") ?? "application/json",
      "X-Request-ID": requestId,
    },
    body,
  })
}
