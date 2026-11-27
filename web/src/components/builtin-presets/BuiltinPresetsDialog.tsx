import { useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

type BuiltinPreset = {
  id: string;
  name: string;
  image_url: string;
  archetype: "sprint" | "mile" | "medium" | "long";
  surface: "Turf" | "Dirt";
  style: string;
  objective_races: string[];
  extra_g1s: string[];
};

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUse: (id: string) => Promise<unknown>;
};

const FILTERS = ["all", "sprint", "mile", "medium", "long", "dirt"] as const;
type Filter = (typeof FILTERS)[number];

const STYLE_LABEL: Record<string, string> = { front: "Front", pace: "Pace", late: "Late", end: "End" };

export default function BuiltinPresetsDialog({ open, onOpenChange, onUse }: Props) {
  const [presets, setPresets] = useState<BuiltinPreset[]>([]);
  const [generated, setGenerated] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || presets.length > 0) return;
    fetch("/builtin-presets")
      .then((res) => (res.ok ? res.json() : Promise.reject(res.status)))
      .then((data) => {
        setPresets(data.presets ?? []);
        setGenerated(data.generated ?? null);
      })
      .catch(() => setError("Couldn't load the built-in presets."));
  }, [open, presets.length]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return presets.filter((p) => {
      if (q && !p.name.toLowerCase().includes(q)) return false;
      if (filter === "dirt") return p.surface === "Dirt";
      if (filter !== "all") return p.archetype === filter;
      return true;
    });
  }, [presets, query, filter]);

  const use = async (id: string) => {
    setBusyId(id);
    setError(null);
    const result = await onUse(id);
    setBusyId(null);
    if (result) onOpenChange(false);
    else setError("Couldn't create the preset, check the bot's console.");
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl max-h-[85vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>Built-in Presets</DialogTitle>
          <DialogDescription>
            One starting preset per Uma, generated from their aptitudes and career objectives
            {generated ? ` (data from ${generated})` : ""}. Using one adds a copy to your presets that you can edit.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 size-4 text-muted-foreground" />
            <Input className="pl-8" placeholder="Search Uma..." value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          <div className="flex flex-wrap gap-1">
            {FILTERS.map((f) => (
              <Button key={f} size="sm" variant={filter === f ? "default" : "outline"} onClick={() => setFilter(f)} className="capitalize">
                {f}
              </Button>
            ))}
          </div>
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        <ul className="flex-1 overflow-y-auto flex flex-col gap-1.5 pr-1 min-h-40">
          {shown.length === 0 && !error && (
            <li className="text-sm text-muted-foreground p-4 text-center">{presets.length ? "No Uma matches." : "Loading..."}</li>
          )}
          {shown.map((p) => (
            <li key={p.id} className="flex items-center gap-3 rounded-lg border border-border p-2">
              <img src={p.image_url} alt="" loading="lazy" className="size-12 rounded-md object-cover shrink-0 bg-muted" />
              <div className="flex-1 min-w-0">
                <p className="font-medium truncate">{p.name}</p>
                <p className="text-xs text-muted-foreground">
                  <span className="capitalize">{p.archetype}</span> · {p.surface} · {STYLE_LABEL[p.style] ?? p.style} ·{" "}
                  {p.objective_races.length} objective + {p.extra_g1s.length} G1 races
                </p>
              </div>
              <Button size="sm" disabled={busyId !== null} onClick={() => void use(p.id)}>
                {busyId === p.id ? "Adding..." : "Use"}
              </Button>
            </li>
          ))}
        </ul>
      </DialogContent>
    </Dialog>
  );
}
