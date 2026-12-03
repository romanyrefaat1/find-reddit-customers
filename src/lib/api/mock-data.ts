import type { ResearchDeliverables, ResearchRun } from "@/types/research";

export const DEMO_RESULTS_CSV = `rank,score,tier,original_score,sim,date,age_days,subreddit,author,intent,title,evidence,who,reason,outreach_angle,url,problem_product_fit_score,problem_product_fit_weight,problem_product_fit_contribution,switching_purchase_intent_score,switching_purchase_intent_weight,switching_purchase_intent_contribution,recency_score,recency_weight,recency_contribution,evidence_quality_score,evidence_quality_weight,evidence_quality_contribution,duplicate_flag,review_flags,ranking_rationale,scoring_as_of,source_validation_status
1,9.35,A,9.35,0.88,2026-12-01,2,r/saas,u/demo_founder_north,Looking for alternatives,"Our onboarding checklist tool is breaking when clients upload tax docs — what are teams using instead?","""We've lost two enterprise pilots this month because clients get stuck on step 3 of our intake portal and email us PDFs instead. Happy to pay $100-300/mo for something that just works out of the box.""",Operations lead at a 14-person B2B bookkeeping SaaS,Explicitly states budget ($100-300/mo), immediate pain with client document intake, and active search for an alternative.,Lead with a concise walkthrough of automated client intake portals with magic-link uploads and zero-login reminders.,https://www.reddit.com/r/saas/comments/demo101/onboarding_checklist_tool_breaking/,9.6,0.40,3.84,9.5,0.30,2.85,9.6,0.15,1.44,8.1,0.15,1.22,false,,"Top-ranked because budget, urgency, and problem fit align directly with automated client onboarding.",2026-12-03,verified
2,9.05,A,9.05,0.84,2026-11-29,4,r/smallbusiness,u/demo_agency_owner,Asking for help,"How do you chase clients for missing onboarding files without sounding like a nagging debt collector?","""Every Monday I spend 3 hours copying and pasting follow-up emails to new retainer clients who still haven't sent logo assets or W-9s. There has to be a cleaner workflow than spreadsheets + Gmail.""",Founder of a boutique digital marketing agency (8 employees),Describes manual weekly time sink (3 hrs/week) and active desire to replace spreadsheet + Gmail tracking.,Share how automated, branded reminder sequences replace manual Monday follow-ups without feeling pushy.,https://www.reddit.com/r/smallbusiness/comments/demo102/chase_clients_missing_files/,9.4,0.40,3.76,8.8,0.30,2.64,9.2,0.15,1.38,8.5,0.15,1.28,false,,Strong problem-product fit and clear manual pain; slightly softer explicit purchase trigger than #1.,2026-12-03,verified
3,8.75,A,8.75,0.81,2026-11-26,7,r/startups,u/demo_ops_builder,Evaluating tools,"Comparing client portal tools for B2B service teams — PortalFlow vs Copilot vs custom Notion","""Evaluating options this week for our 40+ active B2B accounts. Custom Notion breaks permissions and PortalFlow feels overkill for simple document collection + status tracking.""",Head of Customer Success at a seed-stage B2B consultancy,Active tool evaluation happening this week with clear dissatisfaction toward heavyweight portals and Notion hacks.,Offer a lightweight comparison checklist and a 5-minute interactive sandbox link tailored to 40+ B2B accounts.,https://www.reddit.com/r/startups/comments/demo103/comparing_client_portal_tools/,9.0,0.40,3.60,9.1,0.30,2.73,8.5,0.15,1.28,7.6,0.15,1.14,false,,High switching intent; author is actively shortlisting tools this week.,2026-12-03,verified
4,8.20,B,8.20,0.77,2026-11-20,13,r/ecommerce,u/demo_wholesale_ops,Complaining,"Why do B2B wholesale buyers still struggle with basic vendor onboarding forms?","""Our wholesale partners abandon our Google Form halfway through because they can't save progress and come back later with their resale certificate.""",Wholesale operations manager at a specialty coffee roaster,Clear friction in multi-step B2B partner onboarding (save-and-resume missing in Google Forms).,Highlight save-and-resume client portals that let wholesale buyers upload certificates across multiple sessions.,https://www.reddit.com/r/ecommerce/comments/demo104/wholesale_buyers_onboarding_forms/,8.6,0.40,3.44,7.8,0.30,2.34,7.8,0.15,1.17,8.3,0.15,1.25,false,,Strong B-tier candidate; high problem clarity though slightly less explicit urgency to buy software immediately.,2026-12-03,verified
5,7.85,B,7.85,0.74,2026-11-15,18,r/freelance,u/demo_web_studio,Asking for help,"Best way to collect copy, brand assets, and sign-offs from non-technical clients?",,"""Half my clients are 55+ local business owners who get confused by shared Google Drive folders. Need something dead simple with zero account creation.""",Independent web design studio owner,Explicit requirement for zero-login client experience for non-technical customers.,Emphasize zero-password magic links designed specifically for non-technical clients.,https://www.reddit.com/r/freelance/comments/demo105/collect_copy_brand_assets/,8.4,0.40,3.36,7.6,0.30,2.28,7.1,0.15,1.07,7.6,0.15,1.14,false,Original discussion should be verified,Good fit for zero-login intake; verify whether author prefers a one-time template or SaaS.,2026-12-03,needs_review
6,7.40,B,7.40,0.71,2026-11-24,9,r/marketing,u/demo_perf_lead,Looking for alternatives,"Moving off Trello for client onboarding — what replaced it for you?","""Trello boards get messy fast once we have 15 clients in onboarding at once. Looking for a structured checklist clients can actually see.""",Paid media team lead at a 12-person performance agency,Looking to replace Trello with a client-facing onboarding checklist.,Show how structured client milestones replace internal-only Trello boards.,https://www.reddit.com/r/marketing/comments/demo106/moving_off_trello_onboarding/,7.8,0.40,3.12,8.0,0.30,2.40,8.1,0.15,1.22,4.4,0.15,0.66,true,Possible duplicate,Strong intent but evidence excerpt is brief and overlaps with a sibling thread in r/agency.,2026-12-03,verified
7,6.75,C,6.75,0.66,2026-10-28,36,r/entrepreneur,u/demo_tax_advisor,Feature request,"Wish Typeform had a real client progress tracker attached to each submission","""We use Typeform for intake, then manually update a Notion tracker when documents arrive. Feels like two tools doing one job.""",Solo fractional CFO & tax advisor,Uses Typeform + Notion workaround; expresses desire for unified intake + progress tracking.,Position as a single link combining intake forms and live milestone tracking.,https://www.reddit.com/r/entrepreneur/comments/demo107/typeform_client_progress_tracker/,7.5,0.40,3.00,6.2,0.30,1.86,5.2,0.15,0.78,7.4,0.15,1.11,false,,Needs qualification: thread is 36 days old and author may already have settled on a Zapier workaround.,2026-12-03,verified
8,6.20,C,6.20,0.62,2026-11-04,29,r/productivity,u/demo_legal_coord,Asking for help,"Client intake workflow for a 3-person immigration consulting practice?","""Need HIPAA-level or strong encryption for client passport scans and intake questionnaires. Currently using encrypted email.""",Operations coordinator at a 3-person consulting practice,Needs secure document collection; compliance requirements need qualification before outreach.,Verify encryption and data residency requirements before pitching; lead with security posture if supported.,https://www.reddit.com/r/productivity/comments/demo108/client_intake_workflow_consulting/,6.6,0.40,2.64,6.4,0.30,1.92,5.8,0.15,0.87,5.1,0.15,0.77,false,Potentially unconfirmed product fit,Compliance-heavy workflow may require specialized features not confirmed on your website.,2026-12-03,unverified
9,5.65,C,5.65,0.59,2026-10-12,52,r/sysadmin,u/demo_msp_tech,Complaining,"MSPs: how do you standardize new-client IT onboarding checklists?","""Every tech on our team forgets at least one step when onboarding a new 50-seat client. Looking for internal + client-facing checklists.""",Systems engineer at a regional Managed Service Provider,Primarily internal IT runbook pain with secondary client-facing handoff needs.,Focus only on the client-facing kickoff checklist portion rather than internal RMM tooling.,https://www.reddit.com/r/sysadmin/comments/demo109/msp_new_client_onboarding/,6.0,0.40,2.40,5.5,0.30,1.65,4.1,0.15,0.62,6.5,0.15,0.98,false,,Mixed internal/external use case and older thread (52 days).,2026-12-03,verified
10,4.80,D,4.80,0.52,2026-09-18,76,r/webdev,u/demo_dev_solo,Asking for help,"Should I build a custom client portal in Next.js or use an off-the-shelf SaaS?","""I'm a full-stack dev building a side project for my partner's interior design business. Thinking of coding a file uploader from scratch.""",Full-stack developer helping a partner's studio,Likely prefers building in-house rather than buying SaaS; older thread.,Low priority; only worth a brief comment comparing build vs. buy time cost.,https://www.reddit.com/r/webdev/comments/demo110/build_custom_client_portal_nextjs/,5.1,0.40,2.04,4.2,0.30,1.26,2.8,0.15,0.42,7.2,0.15,1.08,false,,Weak commercial fit because author is a developer planning to build it themselves.,2026-12-03,verified
11,3.95,D,3.95,0.45,2026-08-13,112,r/saas,u/demo_student_proj,Asking for help,"Feedback on my university capstone project: a generic project management app",,University student (unconfirmed),Thread body is minimal and 112 days old; not a commercial buyer.,Skip outreach.,https://www.reddit.com/r/saas/comments/demo111/capstone_project_feedback/,3.5,0.40,1.40,3.0,0.30,0.90,1.5,0.15,0.23,9.5,0.15,1.42,false,Source not independently verified; Low commercial intent,Weak fit and stale thread (112 days old); included for completeness.,2026-12-03,unverified`;

export const DEMO_RESULTS_MD = `# Customer Discovery Research Report (Illustrative Demo)

**Website analyzed:** \`https://onboardly.demo\`  
**Target audience:** B2B service businesses, agencies, and SaaS onboarding teams struggling with messy client file collection and manual follow-ups.  
**Scoring as of:** December 3, 2026  

> **Note:** This is an illustrative demonstration report generated with synthetic Reddit discussions to show how ThreadScout structures its research output.

---

## Executive Summary

Across **11 evaluated Reddit discussions**, **3 prospects** scored in **Tier A (8.75–9.35 / 10)** and **3 prospects** scored in **Tier B (7.40–8.20 / 10)**. The strongest buying signals appeared in \`r/saas\`, \`r/smallbusiness\`, and \`r/startups\`, where operators explicitly described losing deals or spending 3+ hours per week chasing client onboarding files across Gmail, Google Drive, and Notion.

### Key Patterns Observed

1. **Zero-login friction is the #1 complaint:** Non-technical clients abandon portals that require creating a password or navigating shared Google Drive permissions.
2. **Workaround fatigue:** Teams are stitching together Typeform, Notion, Trello, and manual Monday reminder emails—creating brittle handoffs when pilots scale past 10–15 active accounts.
3. **Budget & urgency anchors:** Tier A prospects explicitly mentioned active tool evaluations *this week* or concrete monthly budget ranges (\`$100–$300/mo\`).

---

## Tier Breakdown

| Tier | Count | Score Range | Recommended Action |
| :--- | :---: | :---: | :--- |
| **Tier A — Strongest Match** | 3 | 8.75 – 9.35 | Prioritize thoughtful, context-rich replies within 48 hours |
| **Tier B — Strong Candidate** | 3 | 7.40 – 8.20 | Engage with helpful workflow advice; verify duplicate/review flags first |
| **Tier C — Needs Qualification** | 3 | 5.65 – 6.75 | Qualify compliance needs or workaround status before pitching |
| **Tier D — Weak / Poor Fit** | 2 | 3.95 – 4.80 | Skip or deprioritize (DIY developers, student projects, stale threads) |

---

## Top Opportunities to Pursue First

### 1. \`r/saas\` — Operations lead losing pilots at step 3 of intake (Score: 9.35 / 10)
- **Intent:** Looking for alternatives  
- **Why it stands out:** Mentions losing two enterprise pilots due to tax-document upload friction and states a willingness to pay \`$100–$300/mo\`.  
- **Suggested outreach:** Share a short, non-promotional breakdown of how magic-link file requests eliminate login drop-off at step 3.

### 2. \`r/smallbusiness\` — Agency founder spending 3 hours/week chasing W-9s & assets (Score: 9.05 / 10)
- **Intent:** Asking for help  
- **Why it stands out:** Relatable, immediate operational pain ("nagging debt collector" dynamic) with clear willingness to replace Gmail + spreadsheets.  
- **Suggested outreach:** Offer a practical template for polite automated reminders and mention how client portals handle it passively.

### 3. \`r/startups\` — Head of CS comparing PortalFlow, Copilot, and Notion (Score: 8.75 / 10)
- **Intent:** Evaluating tools  
- **Why it stands out:** Active evaluation happening *this week* for 40+ B2B accounts where enterprise portals feel too heavy.  
- **Suggested outreach:** Provide an honest side-by-side comparison of lightweight intake portals vs. full agency suites.

---

## Caveats & Verification Notes

- **Row #5 (\`r/freelance\`)** is flagged for review: confirm whether the poster wants a one-time Notion template or recurring software.
- **Row #6 (\`r/marketing\`)** is marked as a possible duplicate of a sibling agency thread; verify before replying twice.
- **Row #8 (\`r/productivity\`)** mentions strict encryption / HIPAA-adjacent passport handling—confirm security compliance before outreach.
`;

export const DEMO_LOG_MD = `# ThreadScout Execution Log (Illustrative Demo)

- **Run ID:** \`demo-run-001\`
- **Mode:** Synthetic Demonstration
- **Started:** \`2026-12-03T10:14:02Z\`
- **Completed:** \`2026-12-03T10:16:48Z\`

## Stage 1 — Website Analysis
- [10:14:03] INFO: Fetching landing page and product positioning from \`https://onboardly.demo\`
- [10:14:11] INFO: Extracted core value proposition: zero-login client onboarding portals, automated document reminders, milestone tracking.
- [10:14:14] INFO: Identified key differentiators: magic-link uploads, save-and-resume forms, agency/B2B service focus.

## Stage 2 — Target Audience Modeling
- [10:14:18] INFO: Parsed audience prompt: B2B service businesses, agencies, and SaaS onboarding teams.
- [10:14:24] INFO: Generated 8 high-signal problem queries (e.g. "chase clients for files", "client onboarding portal alternative", "replace Notion onboarding").

## Stage 3 — Reddit Conversation Discovery
- [10:14:29] INFO: Querying target subreddits: \`r/saas\`, \`r/smallbusiness\`, \`r/startups\`, \`r/ecommerce\`, \`r/freelance\`, \`r/marketing\`, \`r/entrepreneur\`, \`r/productivity\`, \`r/sysadmin\`, \`r/webdev\`
- [10:14:58] INFO: Collected 42 candidate threads across 10 subreddits.
- [10:15:04] WARN: Rate-limit backoff applied for 1.2s during thread hydration.

## Stage 4 — Opportunity Evaluation & Flagging
- [10:15:19] INFO: Deduplicating overlapping author/thread pairs (1 possible duplicate flagged: \`demo106\`).
- [10:15:42] INFO: Evaluating evidence excerpts and intent classifications for 11 shortlisted threads.
- [10:15:55] WARN: \`demo108\` requires compliance qualification (passport/encryption requirements unconfirmed).
- [10:16:02] WARN: \`demo111\` missing full body excerpt; marked \`unverified\`.

## Stage 5 — Weighted Scoring & Ranking
- [10:16:18] INFO: Applying weights — Problem-Product Fit (40%), Switching/Purchase Intent (30%), Recency (15%), Evidence Quality (15%).
- [10:16:31] INFO: Assigned Tiers: 3 Tier A, 3 Tier B, 3 Tier C, 2 Tier D.

## Stage 6 — Deliverable Generation
- [10:16:39] INFO: Wrote \`results.csv\` (11 rows, 33 columns).
- [10:16:44] INFO: Wrote \`results.md\` (executive summary + tier breakdown).
- [10:16:48] INFO: Wrote \`log.md\`. Run status transitioned to \`completed\`.
`;

export const DEMO_RUNS: ResearchRun[] = [
  {
    id: "demo-run-001",
    websiteUrl: "https://onboardly.demo",
    targetAudience:
      "B2B service agencies, SaaS customer success teams, and consultancies struggling with messy client file collection and manual onboarding follow-ups.",
    pricingTier: "private",
    showcaseConsentGranted: false,
    status: "completed",
    createdAt: "2026-12-03T10:14:02Z",
    updatedAt: "2026-12-03T10:16:48Z",
    completedAt: "2026-12-03T10:16:48Z",
    prospectsCount: 11,
    aTierCount: 3,
    averageScore: 7.07,
    isDemo: true,
    currentStageIndex: 5,
  },
  {
    id: "demo-run-002",
    websiteUrl: "https://ledgerpulse.demo",
    targetAudience:
      "Independent Shopify and WooCommerce store owners frustrated with manual multi-state sales tax reconciliation and spreadsheet bookkeeping.",
    pricingTier: "showcase",
    showcaseConsentGranted: true,
    status: "completed",
    createdAt: "2026-11-28T15:22:10Z",
    updatedAt: "2026-11-28T15:25:01Z",
    completedAt: "2026-11-28T15:25:01Z",
    prospectsCount: 8,
    aTierCount: 2,
    averageScore: 7.45,
    isDemo: true,
    currentStageIndex: 5,
  },
];

const SECONDARY_DEMO_CSV = `rank,score,tier,date,age_days,subreddit,author,intent,title,evidence,who,reason,outreach_angle,url,problem_product_fit_score,problem_product_fit_weight,problem_product_fit_contribution,switching_purchase_intent_score,switching_purchase_intent_weight,switching_purchase_intent_contribution,recency_score,recency_weight,recency_contribution,evidence_quality_score,evidence_quality_weight,evidence_quality_contribution,duplicate_flag,review_flags,source_validation_status
1,9.10,A,2026-11-27,6,r/shopify,u/demo_store_west,Looking for alternatives,"Multi-state sales tax spreadsheets are eating my weekends — what automates this cleanly?","""We crossed nexus in 6 states this fall and my CSV exports from Shopify + Stripe don't reconcile cleanly. Looking for a tool under $150/mo.""",Founder of a 7-figure DTC home goods Shopify brand,Explicit multi-state nexus pain and monthly budget ceiling ($150/mo).,Explain automated Shopify + Stripe payout reconciliation by state.,https://www.reddit.com/r/shopify/comments/demo201/multi_state_sales_tax/,9.4,0.40,3.76,9.2,0.30,2.76,8.8,0.15,1.32,8.4,0.15,1.26,false,,verified
2,8.80,A,2026-11-25,8,r/ecommerce,u/demo_woo_seller,Asking for help,"How do WooCommerce owners handle refund tax adjustments without hiring a full-time bookkeeper?",,"""Every partial refund throws off our monthly state filing numbers and I end up fixing rows by hand.""",Owner of a specialty outdoors WooCommerce store,Clear manual reconciliation error source (partial refunds).,Share a brief checklist on how automated ledger sync handles partial refunds.,https://www.reddit.com/r/ecommerce/comments/demo202/woocommerce_refund_tax/,9.1,0.40,3.64,8.6,0.30,2.58,8.5,0.15,1.28,8.7,0.15,1.30,false,,verified
3,7.90,B,2026-11-19,14,r/smallbusiness,u/demo_craft_co,Complaining,"Bookkeeper quoted $900/mo just to clean up our marketplace payouts","""Between Etsy, Shopify, and Amazon, payout fees never match bank deposits. Looking for software before paying an agency.""",Multi-channel craft supply seller,Strong cost anchor ($900/mo bookkeeper quote) motivating software adoption.,Compare automated multi-channel fee reconciliation vs. $900/mo manual cleanup.,https://www.reddit.com/r/smallbusiness/comments/demo203/marketplace_payouts_cleanup/,8.3,0.40,3.32,8.0,0.30,2.40,7.6,0.15,1.14,6.9,0.15,1.04,false,Original discussion should be verified,needs_review
4,6.40,C,2026-10-30,34,r/entrepreneur,u/demo_print_shop,Evaluating tools,"Is anyone happy with QuickBooks Commerce sync or is everyone exporting CSVs?",,"""Considering switching away from manual QBO imports next quarter.""",Print-on-demand shop owner,Future quarter timeline (Q1) lowers immediate urgency.,Offer a Q1 migration checklist rather than a hard pitch.,https://www.reddit.com/r/entrepreneur/comments/demo204/quickbooks_commerce_sync/,7.0,0.40,2.80,6.2,0.30,1.86,5.0,0.15,0.75,6.6,0.15,0.99,false,,verified`;

const SECONDARY_DEMO_MD = `# Customer Discovery Research Report (Illustrative Demo)

**Website analyzed:** \`https://ledgerpulse.demo\`  
**Target audience:** Independent Shopify and WooCommerce store owners frustrated with manual multi-state sales tax reconciliation.  

> **Note:** Illustrative demonstration dataset.

## Key Findings

- **Primary pain:** Multi-state nexus thresholds and partial refund adjustments breaking manual CSV exports.
- **Strongest channels:** \`r/shopify\`, \`r/ecommerce\`, and \`r/smallbusiness\`.
- **Top opportunity:** Store owners comparing software (<$150/mo) against $900/mo bookkeeping retainers.
`;

const SECONDARY_DEMO_LOG = `# ThreadScout Execution Log (Illustrative Demo)

- **Run ID:** \`demo-run-002\`
- [15:22:12] INFO: Analyzed \`https://ledgerpulse.demo\`
- [15:23:05] INFO: Searched \`r/shopify\`, \`r/ecommerce\`, \`r/smallbusiness\`, \`r/entrepreneur\`
- [15:24:41] INFO: Scored and ranked 4 illustrative prospects (2 Tier A, 1 Tier B, 1 Tier C)
- [15:25:01] INFO: Deliverables \`results.csv\`, \`results.md\`, and \`log.md\` ready.
`;

export function getDemoDeliverables(runId: string): ResearchDeliverables {
  if (runId === "demo-run-002") {
    return {
      runId,
      resultsCsv: SECONDARY_DEMO_CSV,
      resultsMd: SECONDARY_DEMO_MD,
      logMd: SECONDARY_DEMO_LOG,
      isDemo: true,
      missingFiles: [],
    };
  }

  return {
    runId,
    resultsCsv: DEMO_RESULTS_CSV,
    resultsMd: DEMO_RESULTS_MD,
    logMd: DEMO_LOG_MD,
    isDemo: true,
    missingFiles: [],
  };
}
