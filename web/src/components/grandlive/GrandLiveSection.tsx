import { ArrowDown, ArrowUp, Music, RotateCcw, X } from "lucide-react";
import rawConfig from "../../../../config.template.json";
import songsData from "../../../../data/grandlive_songs.json";
import type { Config, GrandLiveConfig, UpdateConfigType } from "@/types";
import { Checkbox } from "@/components/ui/checkbox";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import Tooltips from "@/components/_c/Tooltips";

type Props = {
  config: Config;
  updateConfig: UpdateConfigType;
};

type Song = {
  name: string;
  effect_1: string;
  effect_2: string;
  costs: Record<string, number>;
  promo_req: number;
};

type LiveKey = keyof GrandLiveConfig["songs_before_live"];

const SONGS = songsData as Song[];
const SONG_BY_NAME = new Map(SONGS.map((s) => [s.name, s]));
const RECOMMENDED = (rawConfig as { grandlive: GrandLiveConfig }).grandlive;

// Songs unlock after each Promotional Live, nothing new is added after the 3rd one.
const LIVES: { key: LiveKey; title: string; date: string; unlocked: number }[] = [
  { key: "promo_live_1", title: "Promo Live 1", date: "Junior Year Late Dec", unlocked: 0 },
  { key: "promo_live_2", title: "Promo Live 2", date: "Classic Year Late Jun", unlocked: 1 },
  { key: "promo_live_3", title: "Promo Live 3", date: "Classic Year Late Dec", unlocked: 2 },
  { key: "promo_live_4", title: "Promo Live 4", date: "Senior Year Late Jun", unlocked: 3 },
  { key: "grand_live", title: "Grand Live", date: "End of Senior Year", unlocked: 3 },
];

const TOKEN_LABELS: Record<string, string> = { da: "Da", pa: "Pa", vo: "Vo", vi: "Vi", me: "Me" };

function costText(song: Song) {
  return Object.entries(song.costs)
    .filter(([, v]) => v > 0)
    .map(([k, v]) => `${TOKEN_LABELS[k] ?? k} ${v}`)
    .join(" · ");
}

export default function GrandLiveSection({ config, updateConfig }: Props) {
  const grandlive: GrandLiveConfig = config.grandlive ?? RECOMMENDED;

  const setGrandLive = (next: GrandLiveConfig) => updateConfig("grandlive", next);
  const setList = (key: LiveKey, list: string[]) =>
    setGrandLive({ ...grandlive, songs_before_live: { ...grandlive.songs_before_live, [key]: list } });

  const move = (key: LiveKey, index: number, delta: number) => {
    const list = [...grandlive.songs_before_live[key]];
    const target = index + delta;
    if (target < 0 || target >= list.length) return;
    [list[index], list[target]] = [list[target], list[index]];
    setList(key, list);
  };

  return (
    <div className="section-card">
      <h2 className="text-3xl font-semibold mb-6 flex items-center gap-3">
        <Music className="text-primary" />
        Grand Concert
      </h2>

      <div className="flex flex-col lg:flex-row gap-4 lg:gap-10 mb-6">
        <label className="uma-label">
          <Checkbox
            checked={grandlive.do_lessons}
            onCheckedChange={() => setGrandLive({ ...grandlive, do_lessons: !grandlive.do_lessons })}
          />
          Do Lessons
          <Tooltips>
            Spend performance tokens on lessons every turn (lessons don't use up the turn). Songs are picked by the lists below,
            technique lessons follow your Priority Stat order, and energy is taken first when energy is under 50.
          </Tooltips>
        </label>
        <label className={`uma-label ${grandlive.do_lessons ? "" : "disabled"}`}>
          <Checkbox
            disabled={!grandlive.do_lessons}
            checked={grandlive.fill_hype_with_any_song}
            onCheckedChange={() =>
              setGrandLive({ ...grandlive, fill_hype_with_any_song: !grandlive.fill_hype_with_any_song })
            }
          />
          Take any song until Hype is full
          <Tooltips>
            Three songs before a live fill the Hype gauge and guarantee a Great Success, which raises stat caps. When enabled,
            songs that aren't on the list are still learned until three songs have been learned for that live.
          </Tooltips>
        </label>
      </div>

      <p className="text-sm text-muted-foreground mb-4">
        Song priority before each live, top first. The game offers songs at random, so the bot takes the highest one on the list that
        it can afford. Songs unlock after each Promo Live; no new songs are added after the 3rd.
      </p>

      <div className={`grid grid-cols-1 md:grid-cols-2 2xl:grid-cols-3 gap-4 ${grandlive.do_lessons ? "" : "opacity-50 pointer-events-none"}`}>
        {LIVES.map((live) => {
          const list = grandlive.songs_before_live[live.key] ?? [];
          const available = SONGS.filter((s) => s.promo_req <= live.unlocked && !list.includes(s.name));
          return (
            <div key={live.key} className="rounded-xl border border-border p-4 flex flex-col gap-3 min-w-0">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="text-lg font-semibold">Before {live.title}</h3>
                  <p className="text-xs text-muted-foreground">{live.date}</p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  title="Reset to recommended"
                  onClick={() => setList(live.key, [...RECOMMENDED.songs_before_live[live.key]])}
                >
                  <RotateCcw className="size-4" />
                  Recommended
                </Button>
              </div>

              <ol className="flex flex-col gap-1 max-h-96 overflow-y-auto pr-1">
                {list.length === 0 && <li className="text-sm text-muted-foreground">No songs, only Hype filling applies.</li>}
                {list.map((name, i) => {
                  const song = SONG_BY_NAME.get(name);
                  return (
                    <li key={name} className="flex items-center gap-2 rounded-md border border-border px-2 py-1.5">
                      <span className="w-6 text-right text-sm font-semibold text-muted-foreground shrink-0">{i + 1}</span>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium truncate" title={name}>{name}</p>
                        {song && (
                          <p className="text-xs text-muted-foreground truncate" title={`${song.effect_1}, ${song.effect_2} · ${costText(song)}`}>
                            {song.effect_1} · {costText(song)}
                          </p>
                        )}
                      </div>
                      <div className="flex shrink-0">
                        <Button variant="ghost" size="icon" className="size-7" aria-label="Move up" disabled={i === 0} onClick={() => move(live.key, i, -1)}>
                          <ArrowUp className="size-4" />
                        </Button>
                        <Button variant="ghost" size="icon" className="size-7" aria-label="Move down" disabled={i === list.length - 1} onClick={() => move(live.key, i, 1)}>
                          <ArrowDown className="size-4" />
                        </Button>
                        <Button variant="ghost" size="icon" className="size-7" aria-label="Remove" onClick={() => setList(live.key, list.filter((n) => n !== name))}>
                          <X className="size-4" />
                        </Button>
                      </div>
                    </li>
                  );
                })}
              </ol>

              <Select value="" onValueChange={(name) => setList(live.key, [...list, name])} disabled={available.length === 0}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={available.length ? "Add song..." : "All available songs added"} />
                </SelectTrigger>
                <SelectContent>
                  {available.map((s) => (
                    <SelectItem key={s.name} value={s.name}>
                      {s.name} ({s.effect_1})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          );
        })}
      </div>
    </div>
  );
}
