"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpDown,
  ExternalLink,
  RotateCcw,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatShortDate, isSafeExternalUrl } from "@/lib/utils";
import type { CsvParseSummary, ProspectRecord } from "@/types/prospect";
import { ProspectDetails } from "./prospect-details";

interface ProspectsTableProps {
  parsedCsv: CsvParseSummary;
  isMissingFile?: boolean;
}

type SortOption = "rank_asc" | "score_desc" | "recency_desc";
type DateFilterOption = "all" | "7d" | "30d" | "90d";

function getTierBadgeVariant(tier: string | null) {
  if (tier === "A") return "tierA" as const;
  if (tier === "B") return "tierB" as const;
  if (tier === "C") return "tierC" as const;
  return "tierD" as const;
}

export function ProspectsTable({
  parsedCsv,
  isMissingFile = false,
}: ProspectsTableProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [tierFilter, setTierFilter] = useState<string>("all");
  const [intentFilter, setIntentFilter] = useState<string>("all");
  const [dateFilter, setDateFilter] = useState<DateFilterOption>("all");
  const [sortBy, setSortBy] = useState<SortOption>("rank_asc");

  const [selectedProspect, setSelectedProspect] =
    useState<ProspectRecord | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const uniqueIntents = useMemo(() => {
    const set = new Set<string>();
    for (const p of parsedCsv.prospects) {
      if (p.intent && p.intent !== "Unspecified") {
        set.add(p.intent);
      }
    }
    return Array.from(set).sort();
  }, [parsedCsv.prospects]);

  const filteredProspects = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();

    const filtered = parsedCsv.prospects.filter((p) => {
      if (tierFilter !== "all" && (p.tier ?? "") !== tierFilter) {
        return false;
      }
      if (intentFilter !== "all" && p.intent !== intentFilter) {
        return false;
      }
      if (dateFilter !== "all") {
        const maxDays =
          dateFilter === "7d" ? 7 : dateFilter === "30d" ? 30 : 90;
        if (p.ageDays !== null) {
          if (p.ageDays > maxDays) return false;
        } else if (p.date) {
          const parsedTime = new Date(p.date).getTime();
          if (!Number.isNaN(parsedTime)) {
            const diffDays =
              (Date.now() - parsedTime) / (1000 * 60 * 60 * 24);
            if (diffDays > maxDays) return false;
          }
        }
      }
      if (q) {
        const haystack = [
          p.subreddit,
          p.author,
          p.title,
          p.evidence,
          p.who,
          p.reason,
          p.intent,
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });

    return [...filtered].sort((a, b) => {
      if (sortBy === "score_desc") {
        return (b.score ?? -1) - (a.score ?? -1);
      }
      if (sortBy === "recency_desc") {
        const aDays = a.ageDays ?? 99999;
        const bDays = b.ageDays ?? 99999;
        return aDays - bDays;
      }
      // rank_asc
      const aRank = a.rank ?? 99999;
      const bRank = b.rank ?? 99999;
      return aRank - bRank;
    });
  }, [
    parsedCsv.prospects,
    searchQuery,
    tierFilter,
    intentFilter,
    dateFilter,
    sortBy,
  ]);

  const hasActiveFilters =
    searchQuery.trim() !== "" ||
    tierFilter !== "all" ||
    intentFilter !== "all" ||
    dateFilter !== "all";

  const resetFilters = () => {
    setSearchQuery("");
    setTierFilter("all");
    setIntentFilter("all");
    setDateFilter("all");
    setSortBy("rank_asc");
  };

  if (isMissingFile) {
    return (
      <Alert variant="warning">
        <AlertTriangle className="h-4 w-4" />
        <AlertTitle>Prospects file (results.csv) is unavailable</AlertTitle>
        <AlertDescription>
          This run did not return a <code className="font-mono">results.csv</code>{" "}
          file. You can still inspect the Research Report or Execution Log tabs
          if available.
        </AlertDescription>
      </Alert>
    );
  }

  if (parsedCsv.prospects.length === 0) {
    return (
      <Card>
        <CardContent className="py-12 text-center">
          <p className="text-sm font-medium text-foreground">
            No prospect rows found in results.csv.
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            Check the Research Report or Execution Log tabs for details on this
            run.
          </p>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      {parsedCsv.warnings.length > 0 && (
        <Alert variant="warning">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>CSV parsing notices</AlertTitle>
          <AlertDescription className="text-xs">
            {parsedCsv.warnings.join(" • ")}
          </AlertDescription>
        </Alert>
      )}

      {/* Search & Filter toolbar */}
      <Card>
        <CardContent className="space-y-3 p-4">
          <div className="grid gap-3 md:grid-cols-12">
            <div className="relative md:col-span-4">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                aria-label="Search prospects by subreddit, author, title, or keyword"
                placeholder="Search subreddit, author, title, keyword..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="h-9 pl-9"
              />
            </div>

            <div className="md:col-span-2">
              <Select value={tierFilter} onValueChange={setTierFilter}>
                <SelectTrigger aria-label="Filter by ranking tier">
                  <SelectValue placeholder="All tiers" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All tiers</SelectItem>
                  <SelectItem value="A">Tier A — Strongest</SelectItem>
                  <SelectItem value="B">Tier B — Candidate</SelectItem>
                  <SelectItem value="C">Tier C — Qualify</SelectItem>
                  <SelectItem value="D">Tier D — Weak fit</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="md:col-span-2">
              <Select value={intentFilter} onValueChange={setIntentFilter}>
                <SelectTrigger aria-label="Filter by intent">
                  <SelectValue placeholder="All intents" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All intents</SelectItem>
                  {uniqueIntents.map((intent) => (
                    <SelectItem key={intent} value={intent}>
                      {intent}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="md:col-span-2">
              <Select
                value={dateFilter}
                onValueChange={(v) => setDateFilter(v as DateFilterOption)}
              >
                <SelectTrigger aria-label="Filter by date">
                  <SelectValue placeholder="All dates" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All dates</SelectItem>
                  <SelectItem value="7d">Last 7 days</SelectItem>
                  <SelectItem value="30d">Last 30 days</SelectItem>
                  <SelectItem value="90d">Last 90 days</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="md:col-span-2">
              <Select
                value={sortBy}
                onValueChange={(v) => setSortBy(v as SortOption)}
              >
                <SelectTrigger aria-label="Sort prospects">
                  <ArrowUpDown className="h-3.5 w-3.5 text-muted-foreground" />
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="rank_asc">Sort: Rank</SelectItem>
                  <SelectItem value="score_desc">Sort: Score</SelectItem>
                  <SelectItem value="recency_desc">Sort: Recency</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <div className="flex items-center gap-1.5">
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>
                Showing{" "}
                <strong className="text-foreground">
                  {filteredProspects.length}
                </strong>{" "}
                of {parsedCsv.prospects.length} prospects
              </span>
            </div>
            {hasActiveFilters && (
              <Button
                variant="ghost"
                size="sm"
                onClick={resetFilters}
                className="h-7 px-2 text-xs"
              >
                <RotateCcw className="h-3 w-3" />
                Reset filters
              </Button>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Main data table */}
      {filteredProspects.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12 text-center">
            <p className="text-sm font-medium text-foreground">
              No prospects match your current filters.
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Try broadening your search keyword, tier, or date range.
            </p>
            <Button
              variant="outline"
              size="sm"
              onClick={resetFilters}
              className="mt-4"
            >
              Clear all filters
            </Button>
          </CardContent>
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="w-[68px]">Rank</TableHead>
                <TableHead className="w-[105px]">Score</TableHead>
                <TableHead className="w-[82px]">Tier</TableHead>
                <TableHead className="w-[130px]">Subreddit</TableHead>
                <TableHead className="w-[165px]">Intent</TableHead>
                <TableHead>Post title</TableHead>
                <TableHead className="w-[115px]">Date</TableHead>
                <TableHead className="w-[110px] text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredProspects.map((prospect) => {
                const hasValidUrl = isSafeExternalUrl(prospect.url);
                const hasWarnings =
                  prospect.reviewFlags.length > 0 ||
                  (prospect.sourceValidationStatus &&
                    prospect.sourceValidationStatus.toLowerCase() !==
                      "verified");

                return (
                  <TableRow
                    key={prospect.id}
                    onClick={() => {
                      setSelectedProspect(prospect);
                      setDrawerOpen(true);
                    }}
                    className="cursor-pointer"
                  >
                    <TableCell className="font-mono text-xs font-medium text-muted-foreground">
                      {prospect.rank !== null
                        ? String(prospect.rank).padStart(2, "0")
                        : "—"}
                    </TableCell>
                    <TableCell>
                      <span className="font-mono text-xs font-semibold text-foreground">
                        {prospect.score !== null
                          ? `${prospect.score.toFixed(2)}`
                          : "—"}
                      </span>
                      {prospect.score !== null && (
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {" "}
                          / 10
                        </span>
                      )}
                    </TableCell>
                    <TableCell>
                      {prospect.tier ? (
                        <Badge variant={getTierBadgeVariant(prospect.tier)}>
                          {prospect.tier}
                        </Badge>
                      ) : (
                        <span className="text-xs text-muted-foreground">—</span>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs font-medium text-foreground">
                      {prospect.subreddit}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {prospect.intent}
                    </TableCell>
                    <TableCell className="max-w-[340px]">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium text-foreground">
                          {prospect.title}
                        </span>
                        {hasWarnings && (
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <span
                                aria-label="Review warning present"
                                className="inline-flex shrink-0 text-warning"
                              >
                                <AlertTriangle className="h-3.5 w-3.5" />
                              </span>
                            </TooltipTrigger>
                            <TooltipContent>
                              {prospect.reviewFlags[0] ||
                                "Review notes available in details"}
                            </TooltipContent>
                          </Tooltip>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                      {formatShortDate(prospect.date)}
                    </TableCell>
                    <TableCell
                      className="text-right"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <div className="inline-flex items-center justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-7 px-2 text-xs"
                          onClick={() => {
                            setSelectedProspect(prospect);
                            setDrawerOpen(true);
                          }}
                        >
                          Inspect
                        </Button>
                        {hasValidUrl && (
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-7 w-7"
                                asChild
                              >
                                <a
                                  href={prospect.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  aria-label={`Open Reddit discussion for ${prospect.title}`}
                                >
                                  <ExternalLink className="h-3.5 w-3.5" />
                                </a>
                              </Button>
                            </TooltipTrigger>
                            <TooltipContent>
                              Open Reddit discussion
                            </TooltipContent>
                          </Tooltip>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </Card>
      )}

      <ProspectDetails
        prospect={selectedProspect}
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
      />
    </div>
  );
}
