import { proxyToBackend } from "@/lib/backend-proxy"

export const dynamic = "force-dynamic"

export async function POST(request: Request) {
  const body = await request.text()

  return proxyToBackend("/api/v1/ask", {
    method: "POST",
    headers: {
      "Content-Type":
        request.headers.get("content-type") ?? "application/json",
    },
    body,
  })
}
