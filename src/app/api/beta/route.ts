import { NextResponse } from "next/server";
import { createSupabaseServiceRoleClient } from "@/lib/supabase/server";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export async function POST(req: Request) {
  try {
    const body = (await req.json()) as {
      email?: string;
      website?: string;
    };

    const email = (body.email ?? "").trim().toLowerCase();
    if (!email || !EMAIL_RE.test(email)) {
      return NextResponse.json(
        { ok: false, error: "Please enter a valid email address." },
        { status: 400 }
      );
    }

    const website = (body.website ?? "").trim() || null;

    // Persist to Supabase beta_waitlist table if configured
    const supabase = createSupabaseServiceRoleClient();
    if (supabase) {
      const { error } = await supabase
        .from("beta_waitlist")
        .upsert(
          {
            email,
            website,
          },
          { onConflict: "email" }
        );

      if (error) {
        console.error("[beta] Supabase waitlist insert error:", error.message);
        return NextResponse.json(
          {
            ok: false,
            error: "Unable to save your signup right now. Please try again.",
          },
          { status: 500 }
        );
      }
    }

    return NextResponse.json({
      ok: true,
      email,
      savedToDatabase: Boolean(supabase),
    });
  } catch {
    return NextResponse.json(
      { ok: false, error: "Invalid request payload." },
      { status: 400 }
    );
  }
}
