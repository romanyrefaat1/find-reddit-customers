import { NextResponse } from "next/server";
import {
  getResearchResults,
  getResearchRun,
  listResearchRuns,
} from "@/lib/api/research";
import { getServerResearchRunWithDeliverables } from "@/lib/api/research-server";

function isRunCompleted(status: unknown): boolean {
  return String(status ?? "").trim().toLowerCase() === "completed";
}

export async function GET(req: Request) {
  const { searchParams } = new URL(req.url);
  const runId = searchParams.get("runId");
  const includeResults = searchParams.get("results") === "1";
  const withDeliverables = searchParams.get("withDeliverables") === "1";
  const betaLocked = process.env.BETA_LOCK_ENABLED !== "false";

  if (!runId) {
    const listRes = await listResearchRuns();
    return NextResponse.json(listRes, {
      status: listRes.ok ? 200 : listRes.statusCode || 503,
    });
  }

  if (withDeliverables) {
    const found = await getServerResearchRunWithDeliverables(runId);
    if (!found) {
      return NextResponse.json(
        { ok: false, statusCode: 404, error: "Research run not found.", betaLocked },
        { status: 404 }
      );
    }

    if (betaLocked && !isRunCompleted(found.run.status)) {
      return NextResponse.json(
        {
          ok: false,
          statusCode: 403,
          error: "This research run is not available during private beta.",
          betaLocked: true,
        },
        { status: 403 }
      );
    }

    return NextResponse.json(
      { ok: true, data: found, betaLocked },
      { status: 200 }
    );
  }

  if (includeResults) {
    const resultsRes = await getResearchResults(runId);
    if (resultsRes.ok) {
      return NextResponse.json(resultsRes, { status: 200 });
    }
    const found = await getServerResearchRunWithDeliverables(runId);
    if (found) {
      if (betaLocked && !isRunCompleted(found.run.status)) {
        return NextResponse.json(
          {
            ok: false,
            statusCode: 403,
            error: "This research run is not available during private beta.",
            betaLocked: true,
          },
          { status: 403 }
        );
      }
      return NextResponse.json(
        { ok: true, data: found.deliverables },
        { status: 200 }
      );
    }
    return NextResponse.json(resultsRes, {
      status: resultsRes.statusCode || 503,
    });
  }

  const runRes = await getResearchRun(runId);
  if (runRes.ok) {
    return NextResponse.json(runRes, { status: 200 });
  }
  const found = await getServerResearchRunWithDeliverables(runId);
  if (found) {
    if (betaLocked && !isRunCompleted(found.run.status)) {
      return NextResponse.json(
        {
          ok: false,
          statusCode: 403,
          error: "This research run is not available during private beta.",
          betaLocked: true,
        },
        { status: 403 }
      );
    }
    return NextResponse.json({ ok: true, data: found.run }, { status: 200 });
  }
  return NextResponse.json(runRes, {
    status: runRes.statusCode || 503,
  });
}
