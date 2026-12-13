import type { ChangeEvent } from "react";
import type { MetaResponse } from "../api/types.ts";
import { prettyLevel } from "../lib/format.ts";
import { LIMITS } from "../lib/profile.ts";
import type { ProfileForm } from "../lib/profile.ts";

interface Props {
  form: ProfileForm;
  onChange: (patch: Partial<ProfileForm>) => void;
  meta: MetaResponse;
}

type InputEvent = ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>;

/** The candidate profile form (the left column). */
export function ProfileFormView({ form, onChange, meta }: Props) {
  const set = (field: keyof ProfileForm) => (event: InputEvent) => onChange({ [field]: event.target.value });

  return (
    <section className="panel" aria-labelledby="profile-heading">
      <h2 id="profile-heading">Candidate profile</h2>

      <label className="field">
        <span>Name (optional)</span>
        <input type="text" value={form.name} onChange={set("name")} maxLength={LIMITS.name} autoComplete="name" />
      </label>

      <label className="field">
        <span>Skills</span>
        <input
          type="text"
          value={form.skillsText}
          onChange={set("skillsText")}
          placeholder="Python, SQL, React"
          aria-describedby="skills-hint"
        />
        <small id="skills-hint">Separate skills with commas.</small>
      </label>

      <label className="field">
        <span>Preferred job role</span>
        <input
          type="text"
          value={form.preferredRole}
          onChange={set("preferredRole")}
          placeholder="e.g. Frontend Developer"
          maxLength={LIMITS.role}
        />
      </label>

      <label className="field">
        <span>Experience level</span>
        <select value={form.experienceLevel} onChange={set("experienceLevel")}>
          {meta.experience_levels.map((level) => (
            <option key={level} value={level}>
              {prettyLevel(level)}
            </option>
          ))}
        </select>
      </label>

      <label className="field">
        <span>Preferred location (also filters results)</span>
        <select value={form.location} onChange={set("location")}>
          <option value="">Any</option>
          {meta.filter_options.locations.map((location) => (
            <option key={location} value={location}>
              {location}
            </option>
          ))}
        </select>
      </label>

      <label className="field">
        <span>Work preference</span>
        <select value={form.workPreference} onChange={set("workPreference")}>
          {meta.work_preferences.map((mode) => (
            <option key={mode} value={mode}>
              {mode}
            </option>
          ))}
        </select>
      </label>

      <label className="field">
        <span>Short introduction</span>
        <textarea
          value={form.introduction}
          onChange={set("introduction")}
          rows={4}
          maxLength={LIMITS.intro}
          placeholder="A sentence or two about your background and goals."
        />
      </label>
    </section>
  );
}
