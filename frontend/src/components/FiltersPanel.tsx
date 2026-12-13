import type { ChangeEvent } from "react";
import type { FilterOptions } from "../api/types.ts";
import { prettyLevel } from "../lib/format.ts";
import { toggleValue } from "../lib/profile.ts";
import type { FilterState } from "../lib/profile.ts";
import { CheckGroup } from "./Chips.tsx";

interface Props {
  filters: FilterState;
  onChange: (patch: Partial<FilterState>) => void;
  options: FilterOptions;
  locationChosen: boolean;
  topN: number;
  onTopN: (value: number) => void;
}

const RESULT_COUNTS = [5, 10, 15, 20];

/** Filters apply together with the semantic ranking; an empty filter means "include everything". */
export function FiltersPanel({ filters, onChange, options, locationChosen, topN, onTopN }: Props) {
  return (
    <section className="panel" aria-labelledby="filters-heading">
      <h2 id="filters-heading">Filters</h2>
      <p className="hint">Leave a filter empty to include everything.</p>

      <label className="check">
        <input
          type="checkbox"
          checked={filters.includeRemote}
          disabled={!locationChosen}
          onChange={(event: ChangeEvent<HTMLInputElement>) => onChange({ includeRemote: event.target.checked })}
        />
        <span>Also show remote jobs (when a location is chosen)</span>
      </label>

      <CheckGroup
        legend="Experience level"
        options={options.experience_levels}
        selected={filters.experienceLevels}
        onToggle={(value) => onChange({ experienceLevels: toggleValue(filters.experienceLevels, value) })}
        format={prettyLevel}
      />
      <CheckGroup
        legend="Work mode"
        options={options.work_modes}
        selected={filters.workModes}
        onToggle={(value) => onChange({ workModes: toggleValue(filters.workModes, value) })}
      />

      <details className="roles">
        <summary>Job role{filters.roles.length > 0 ? ` (${filters.roles.length})` : ""}</summary>
        <CheckGroup
          legend="Job role"
          options={options.roles}
          selected={filters.roles}
          onToggle={(value) => onChange({ roles: toggleValue(filters.roles, value) })}
        />
      </details>

      <label className="field">
        <span>Number of results</span>
        <select value={topN} onChange={(event: ChangeEvent<HTMLSelectElement>) => onTopN(Number(event.target.value))}>
          {RESULT_COUNTS.map((count) => (
            <option key={count} value={count}>
              {count}
            </option>
          ))}
        </select>
      </label>
    </section>
  );
}
