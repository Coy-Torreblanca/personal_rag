import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api/client";

async function requestedUrl(apiUrl: string): Promise<string> {
  vi.stubEnv("NEXT_PUBLIC_API_URL", apiUrl);
  const fetchMock = vi.fn().mockResolvedValue(new Response("[]"));
  vi.stubGlobal("fetch", fetchMock);
  await api.getDocuments();
  return fetchMock.mock.calls[0][0] as string;
}

describe("API address", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("is the page's own origin when set to empty", async () => {
    expect(await requestedUrl("")).toBe("/api/documents");
  });

  it("is the configured address otherwise", async () => {
    expect(await requestedUrl("http://api.test")).toBe(
      "http://api.test/api/documents",
    );
  });
});
