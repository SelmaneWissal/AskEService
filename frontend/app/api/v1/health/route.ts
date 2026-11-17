import { proxyToBackend } from "@/lib/backend-proxy"

export const dynamic = "force-dynamic"

export async function GET() {
  return proxyToBackend("/api/v1/health")
}
