import { proxyToBackend } from "@/lib/backend-proxy"

export const dynamic = "force-dynamic"

export async function POST(request: Request) {
  const body = await request.text()

  return proxyToBackend("/api/v1/feedback", {
    method: "POST",
    headers: {
      "Content-Type":
        request.headers.get("content-type") ?? "application/json",
    },
    body,
  })
}

export async function PATCH(request: Request) {
  const body = await request.text()

  return proxyToBackend("/api/v1/feedback", {
    method: "PATCH",
    headers: {
      "Content-Type":
        request.headers.get("content-type") ?? "application/json",
    },
    body,
  })
}

export async function GET() {
  return proxyToBackend("/api/v1/feedback", {
    method: "GET",
  })
}
