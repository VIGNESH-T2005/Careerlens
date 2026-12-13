import type {
  DataSource,
  ExperienceLevel,
  SearchRequest,
  WorkMode,
  WorkPreference,
} from "../api/types.ts";

/** Maximum lengths accepted by the API (see backend/schemas.py). */
export const LIMITS = { name: 80, skill: 60, skills: 50, role: 100, location: 80, intro: 2000, query: 500 } as const;

export interface ProfileForm {
  name: string;
  skillsText: string;
  preferredRole: string;
  experienceLevel: string;
  location: string; // "" means any location
  workPreference: string;
  introduction: string;
  searchQuery: string;
}

export interface FilterState {
  includeRemote: boolean;
  experienceLevels: string[];
  workModes: string[];
  roles: string[];
}

export const EMPTY_FORM: ProfileForm = {
  name: "",
  skillsText: "",
  preferredRole: "",
  experienceLevel: "Fresher",
  location: "",
  workPreference: "Any",
  introduction: "",
  searchQuery: "",
};

export const EMPTY_FILTERS: FilterState = {
  includeRemote: true,
  experienceLevels: [],
  workModes: [],
  roles: [],
};

/** "Python, SQL; git" -> ["Python", "SQL", "git"]: trimmed, de-duplicated (ignoring case), length-limited. */
export function parseSkills(text: string): string[] {
  const seen = new Set<string>();
  const skills: string[] = [];
  for (const raw of text.split(/[,;\n]/)) {
    const skill = raw.trim().slice(0, LIMITS.skill);
    const key = skill.toLowerCase();
    if (skill && !seen.has(key)) {
      seen.add(key);
      skills.push(skill);
    }
  }
  return skills.slice(0, LIMITS.skills);
}

/** A search needs at least one of: skills, a preferred role, an introduction, or a search text. */
export function hasSearchContent(form: ProfileForm): boolean {
  return (
    parseSkills(form.skillsText).length > 0 ||
    form.preferredRole.trim() !== "" ||
    form.introduction.trim() !== "" ||
    form.searchQuery.trim() !== ""
  );
}

export function buildSearchRequest(
  form: ProfileForm,
  filters: FilterState,
  topN: number,
  dataSource: DataSource,
): SearchRequest | null {
  if (!hasSearchContent(form)) return null;
  return {
    profile: {
      name: form.name.trim().slice(0, LIMITS.name),
      skills: parseSkills(form.skillsText),
      preferred_role: form.preferredRole.trim().slice(0, LIMITS.role),
      experience_level: form.experienceLevel as ExperienceLevel,
      location: form.location.trim().slice(0, LIMITS.location),
      work_preference: form.workPreference as WorkPreference,
      introduction: form.introduction.trim().slice(0, LIMITS.intro),
      search_query: form.searchQuery.trim().slice(0, LIMITS.query),
    },
    filters: {
      include_remote: filters.includeRemote,
      experience_levels: filters.experienceLevels as ExperienceLevel[],
      work_modes: filters.workModes as WorkMode[],
      roles: filters.roles,
    },
    top_n: topN,
    data_source: dataSource,
  };
}

/** A stable string for "is this the same search as before?". */
export function requestKey(request: SearchRequest | null): string {
  return request ? JSON.stringify(request) : "";
}

/** Add the value if it is missing, remove it if it is there. */
export function toggleValue(values: string[], value: string): string[] {
  return values.includes(value) ? values.filter((v) => v !== value) : [...values, value];
}
