import { NextResponse } from "next/server";
import {
  getResearchResults,
  getResearchRun,
  listResearchRuns,
} from "@/lib/api/research";

export async function GET(req: Request) {
  const { searchParams } = new URL(req.url);
  const runId = searchParams.get("runId");
  const includeResults = searchParams.get("results") === "1";

  if (!runId) {
    const listRes = await listResearchRuns();
    return NextResponse.json(listRes, {
      status: listRes.ok ? 200 : listRes.statusCode || 503,
    });
  }

  if (includeResults) {
    const resultsRes = await getResearchResults(runId);
    return NextResponse.json(resultsRes, {
      status: resultsRes.ok ? 200 : resultsRes.statusCode || 503,
    });
  }

  const runRes = await getResearchRun(runId);
  return NextResponse.json(runRes, {
    status: runRes.ok ? 200 : runRes.statusCode || 503,
  });
}
