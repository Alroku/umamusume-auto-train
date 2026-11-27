import { useEffect, useMemo, useState } from "react";
import { GitBranch, Sparkles, Wand2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import Tooltips from "@/components/_c/Tooltips";

type PlannerCharacter = { char_id: number; name: string; image_url: string };
type Spark = { spark: string; why: string };
type GreenSpark = { score: number; skill: string; card: string; char_id: number; effect: string; desc: string };
type WhiteSpark = { score: number; skill: string; effect: string; desc: string };
type Trainee = {
  name: string;
  char_id: number;
  image_url: string;
  archetype: string;
  style: string;
  surface: string;
  aptitude: Record<string, string>;
  blue: string[];
  pink_needed: Spark[];
  pink_nice: Spark[];
  green: GreenSpark[];
  white: WhiteSpark[];
};
type PlannerData = {
  generated: string;
  characters: PlannerCharacter[];
  groups: [number, number[]][];
  trainees: Record<string, Trainee>;
};

type Slot = "p1" | "g11" | "g12" | "p2" | "g21" | "g22";
type Family = Record<Slot, number | null>;
const EMPTY_FAMILY: Family = { p1: null, g11: null, g12: null, p2: null, g21: null, g22: null };
const NONE = "none";

const STYLE_LABEL: Record<string, string> = { front: "Front Runner", pace: "Pace Chaser", late: "Late Surger", end: "End Closer" };

// In-game result thresholds, matching GameTora's calculator.
function rating(total: number) {
  if (total >= 151) return { symbol: "◎", next: null as number | null };
  if (total >= 51) return { symbol: "○", next: 151 - total };
  return { symbol: "△", next: 51 - total };
}

export default function ParentPlannerSection() {
  const [data, setData] = useState<PlannerData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [traineeId, setTraineeId] = useState<string>("");
  const [family, setFamily] = useState<Family>(EMPTY_FAMILY);

  useEffect(() => {
    fetch("/data/parent_planner.json")
      .then((res) => (res.ok ? res.json() : Promise.reject(res.status)))
      .then((d: PlannerData) => setData(d))
      .catch(() => setError("Couldn't load data/parent_planner.json. Run devtools/generate_parent_planner.py to create it."));
  }, []);

  const trainees = useMemo(
    () => (data ? Object.entries(data.trainees).sort((a, b) => a[1].name.localeCompare(b[1].name)) : []),
    [data]
  );
  const trainee = data && traineeId ? data.trainees[traineeId] : null;

  // Compatibility: characters share the points of every relation group they're all members of.
  const groupsByChar = useMemo(() => {
    const map = new Map<number, Set<number>>();
    data?.groups.forEach(([, members], i) => members.forEach((c) => {
      if (!map.has(c)) map.set(c, new Set());
      map.get(c)!.add(i);
    }));
    return map;
  }, [data]);

  const affinity = useMemo(() => {
    const cache = new Map<string, number>();
    return (...ids: number[]) => {
      const key = ids.join(",");
      const hit = cache.get(key);
      if (hit !== undefined) return hit;
      const sets = ids.map((id) => groupsByChar.get(id) ?? new Set<number>());
      let total = 0;
      sets[0].forEach((g) => {
        if (sets.every((s) => s.has(g))) total += data!.groups[g][0];
      });
      cache.set(key, total);
      return total;
    };
  }, [groupsByChar, data]);

  const chars = data?.characters ?? [];
  const charName = (id: number | null) => chars.find((c) => c.char_id === id)?.name ?? "";
  const candidates = useMemo(() => chars.filter((c) => c.char_id !== trainee?.char_id), [chars, trainee]);

  const rankedParents = useMemo(() => {
    if (!trainee) return [];
    return candidates
      .map((c) => ({ ...c, score: affinity(trainee.char_id, c.char_id) }))
      .sort((a, b) => b.score - a.score);
  }, [candidates, trainee, affinity]);

  const breakdown = useMemo(() => {
    if (!trainee) return null;
    const t = trainee.char_id;
    const line = (p: number | null, g: number | null) => (p !== null && g !== null ? affinity(t, p, g) : 0);
    const parts = [
      { label: "Trainee — Parent 1", value: family.p1 !== null ? affinity(t, family.p1) : 0 },
      { label: "Grandparent 1-1 line", value: line(family.p1, family.g11) },
      { label: "Grandparent 1-2 line", value: line(family.p1, family.g12) },
      { label: "Trainee — Parent 2", value: family.p2 !== null ? affinity(t, family.p2) : 0 },
      { label: "Grandparent 2-1 line", value: line(family.p2, family.g21) },
      { label: "Grandparent 2-2 line", value: line(family.p2, family.g22) },
      { label: "Parents with each other", value: family.p1 !== null && family.p2 !== null ? affinity(family.p1, family.p2) : 0 },
    ];
    return { parts, total: parts.reduce((s, p) => s + p.value, 0) };
  }, [trainee, family, affinity]);

  const suggestFamily = () => {
    if (!trainee) return;
    const t = trainee.char_id;
    const bestGrandparents = (p: number) =>
      candidates
        .filter((c) => c.char_id !== p)
        .map((c) => ({ id: c.char_id, v: affinity(t, p, c.char_id) }))
        .sort((a, b) => b.v - a.v)
        .slice(0, 2);
    const lines = candidates.map((c) => {
      const gps = bestGrandparents(c.char_id);
      return { id: c.char_id, gps, v: affinity(t, c.char_id) + gps.reduce((s, g) => s + g.v, 0) };
    }).sort((a, b) => b.v - a.v).slice(0, 25);
    let best: { a: (typeof lines)[number]; b: (typeof lines)[number]; v: number } | null = null;
    for (let i = 0; i < lines.length; i++) {
      for (let j = i + 1; j < lines.length; j++) {
        const v = lines[i].v + lines[j].v + affinity(lines[i].id, lines[j].id);
        if (!best || v > best.v) best = { a: lines[i], b: lines[j], v };
      }
    }
    if (!best) return;
    setFamily({
      p1: best.a.id, g11: best.a.gps[0]?.id ?? null, g12: best.a.gps[1]?.id ?? null,
      p2: best.b.id, g21: best.b.gps[0]?.id ?? null, g22: best.b.gps[1]?.id ?? null,
    });
  };

  const pickTrainee = (id: string) => {
    setTraineeId(id);
    setFamily(EMPTY_FAMILY);
  };

  const slotSelect = (slot: Slot, label: string, parent: number | null) => {
    const isParent = slot === "p1" || slot === "p2";
    const disabled = !trainee || (!isParent && parent === null);
    const options = candidates
      .filter((c) => (isParent ? true : c.char_id !== parent))
      .map((c) => ({
        ...c,
        v: !trainee ? 0 : isParent ? affinity(trainee.char_id, c.char_id) : parent !== null ? affinity(trainee.char_id, parent, c.char_id) : 0,
      }))
      .sort((a, b) => b.v - a.v || a.name.localeCompare(b.name));
    return (
      <label className={`flex flex-col gap-1 text-sm min-w-0 ${isParent ? "font-semibold" : "pl-4"}`}>
        {label}
        <Select
          disabled={disabled}
          value={family[slot] !== null ? String(family[slot]) : NONE}
          onValueChange={(v) => setFamily((f) => {
            const next = { ...f, [slot]: v === NONE ? null : Number(v) };
            // grandparents depend on their parent, clear them when it changes
            if (slot === "p1") { next.g11 = null; next.g12 = null; }
            if (slot === "p2") { next.g21 = null; next.g22 = null; }
            return next;
          })}
        >
          <SelectTrigger className="w-full font-normal">
            <SelectValue placeholder="None" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={NONE}>None</SelectItem>
            {options.map((c) => (
              <SelectItem key={c.char_id} value={String(c.char_id)}>
                {c.name} (+{c.v})
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </label>
    );
  };

  const result = breakdown ? rating(breakdown.total) : null;
  const topScore = rankedParents[0]?.score || 1;

  return (
    <div className="section-card">
      <h2 className="text-3xl font-semibold mb-2 flex items-center gap-3">
        <GitBranch className="text-primary" />
        Parent Planner
      </h2>
      <p className="text-sm text-muted-foreground mb-6">
        Plan legacies for a trainee: which sparks to look for, and which characters give the best compatibility.
        Compatibility uses the game's Global relation tables{data ? ` (data from ${data.generated})` : ""}; bonus points for
        G1 races a parent and grandparent both won aren't counted. Any version of a character gives the same compatibility.
      </p>

      {error && <p className="text-destructive mb-4">{error}</p>}

      <div className="flex flex-col sm:flex-row sm:items-center gap-4 mb-6">
        <label className="flex flex-col gap-1 text-sm font-semibold w-full sm:w-96">
          Trainee
          <Select value={traineeId || undefined} onValueChange={pickTrainee} disabled={!data}>
            <SelectTrigger className="w-full font-normal">
              <SelectValue placeholder={data ? "Choose the Uma you'll train..." : "Loading..."} />
            </SelectTrigger>
            <SelectContent>
              {trainees.map(([id, t]) => (
                <SelectItem key={id} value={id}>{t.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </label>
        {trainee && (
          <div className="flex items-center gap-3">
            <img src={trainee.image_url} alt="" className="size-14 rounded-md object-cover bg-muted" />
            <p className="text-sm text-muted-foreground">
              <span className="capitalize">{trainee.archetype}</span> · {trainee.surface} · {STYLE_LABEL[trainee.style]}
              <br />
              {Object.entries(trainee.aptitude).map(([k, v]) => `${k.length > 4 ? k.slice(0, 3) : k} ${v}`).join(" · ")}
            </p>
          </div>
        )}
      </div>

      {trainee && (
        <>
          <h3 className="text-xl font-semibold mb-3 flex items-center gap-2"><Sparkles className="size-5 text-primary" />What she needs</h3>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-8">
            <div className="rounded-xl border border-border p-4">
              <p className="font-semibold mb-2">Blue sparks (stats)
                <Tooltips>Stat sparks add stats at the start and during inheritance events. In Grand Concert they also raise stat caps.</Tooltips>
              </p>
              <div className="flex gap-2 mb-4">
                {trainee.blue.map((b, i) => (
                  <span key={b} className="rounded-md bg-primary/10 text-primary px-2 py-1 text-sm font-medium">{i === 0 ? "Main: " : "Then: "}{b}</span>
                ))}
              </div>
              <p className="font-semibold mb-2">Pink sparks (aptitude)</p>
              {trainee.pink_needed.length === 0 && <p className="text-sm text-muted-foreground mb-2">No aptitude needs fixing for her objectives.</p>}
              <ul className="flex flex-col gap-1 mb-2">
                {trainee.pink_needed.map((p) => (
                  <li key={p.spark} className="text-sm"><span className="font-medium text-destructive">Needed:</span> {p.spark} <span className="text-muted-foreground">({p.why})</span></li>
                ))}
                {trainee.pink_nice.map((p) => (
                  <li key={p.spark} className="text-sm"><span className="font-medium">Nice to have:</span> {p.spark} <span className="text-muted-foreground">({p.why})</span></li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-border p-4">
              <p className="font-semibold mb-2">White sparks (skills)
                <Tooltips>Skill hints specific to her distance, running style or surface, ranked by effect size and duration.</Tooltips>
              </p>
              <ul className="flex flex-col gap-1">
                {trainee.white.map((w) => (
                  <li key={w.skill} className="text-sm flex justify-between gap-2" title={w.desc}>
                    <span className="truncate">{w.skill}</span>
                    <span className="text-muted-foreground shrink-0">{w.effect}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-border p-4 lg:col-span-2">
              <p className="font-semibold mb-2">Green sparks (inherited unique skills)
                <Tooltips>Unique skills that can trigger for her distance, surface and running style, strongest first; ties are broken by that character's compatibility with her. The spark comes from that specific version of the character.</Tooltips>
              </p>
              <ul className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-1">
                {[...trainee.green]
                  .sort((a, b) => b.score - a.score || affinity(trainee.char_id, b.char_id) - affinity(trainee.char_id, a.char_id))
                  .map((g) => (
                    <li key={g.card + g.skill} className="text-sm flex justify-between gap-2" title={g.desc}>
                      <span className="truncate"><span className="font-medium">{g.skill}</span> <span className="text-muted-foreground">— {g.card}</span></span>
                      <span className="text-muted-foreground shrink-0">{g.effect} · +{affinity(trainee.char_id, g.char_id)}</span>
                    </li>
                  ))}
              </ul>
            </div>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            <div>
              <h3 className="text-xl font-semibold mb-3">Best parents by compatibility</h3>
              <ul className="flex flex-col gap-1 max-h-[34rem] overflow-y-auto pr-1">
                {rankedParents.slice(0, 20).map((c, i) => (
                  <li key={c.char_id} className="flex items-center gap-3 rounded-lg border border-border px-2 py-1.5">
                    <span className="w-5 text-right text-sm text-muted-foreground shrink-0">{i + 1}</span>
                    <img src={c.image_url} alt="" loading="lazy" className="size-9 rounded object-cover bg-muted shrink-0" />
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium truncate">{c.name}</p>
                      <div className="h-1.5 rounded bg-muted mt-1">
                        <div className="h-1.5 rounded bg-primary" style={{ width: `${(c.score / topScore) * 100}%` }} />
                      </div>
                    </div>
                    <span className="text-sm font-semibold w-8 text-right shrink-0">+{c.score}</span>
                    <Button size="sm" variant="outline" className="h-7 px-2 shrink-0" onClick={() => setFamily((f) => ({ ...f, p1: c.char_id, g11: null, g12: null }))}>P1</Button>
                    <Button size="sm" variant="outline" className="h-7 px-2 shrink-0" onClick={() => setFamily((f) => ({ ...f, p2: c.char_id, g21: null, g22: null }))}>P2</Button>
                  </li>
                ))}
              </ul>
            </div>

            <div>
              <div className="flex items-center justify-between gap-2 mb-3">
                <h3 className="text-xl font-semibold">Family builder</h3>
                <div className="flex gap-2">
                  <Button size="sm" onClick={suggestFamily}><Wand2 className="size-4" />Suggest best family</Button>
                  <Button size="sm" variant="outline" onClick={() => setFamily(EMPTY_FAMILY)}><X className="size-4" />Clear</Button>
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mb-4">
                <div className="flex flex-col gap-2 rounded-xl border border-border p-3">
                  {slotSelect("p1", "Parent 1", null)}
                  {slotSelect("g11", "Grandparent 1-1", family.p1)}
                  {slotSelect("g12", "Grandparent 1-2", family.p1)}
                </div>
                <div className="flex flex-col gap-2 rounded-xl border border-border p-3">
                  {slotSelect("p2", "Parent 2", null)}
                  {slotSelect("g21", "Grandparent 2-1", family.p2)}
                  {slotSelect("g22", "Grandparent 2-2", family.p2)}
                </div>
              </div>

              {breakdown && result && (
                <div className="rounded-xl border border-border p-4">
                  <div className="flex items-baseline gap-3 mb-1">
                    <span className="text-4xl font-bold text-primary">{result.symbol}</span>
                    <span className="text-2xl font-semibold">{breakdown.total}</span>
                    <span className="text-sm text-muted-foreground">total compatibility</span>
                  </div>
                  <p className="text-sm text-muted-foreground mb-3">
                    {result.next !== null ? `${result.next} more points for ${result.symbol === "△" ? "○" : "◎"}.` : "Best rating."}
                    {(family.p1 || family.p2) ? ` Parents: ${[charName(family.p1), charName(family.p2)].filter(Boolean).join(" + ")}.` : ""}
                  </p>
                  <ul className="text-sm flex flex-col gap-0.5">
                    {breakdown.parts.map((p) => (
                      <li key={p.label} className="flex justify-between"><span>{p.label}</span><span className="font-medium">{p.value}</span></li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
