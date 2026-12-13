interface SkillListProps {
  label: string;
  skills: string[];
  tone: "have" | "miss" | "extra";
  emptyText: string;
  limit?: number;
}

/** A labelled row of skill chips (or a short note when there are none). */
export function SkillList({ label, skills, tone, emptyText, limit = 8 }: SkillListProps) {
  return (
    <div className="skill-block">
      <div className="label">{label}</div>
      {skills.length === 0 ? (
        <span className="none">{emptyText}</span>
      ) : (
        <ul className="chips">
          {skills.slice(0, limit).map((skill) => (
            <li key={skill} className={`chip chip-${tone}`}>
              {skill}
            </li>
          ))}
          {skills.length > limit && <li className="none">+{skills.length - limit} more</li>}
        </ul>
      )}
    </div>
  );
}

interface CheckGroupProps {
  legend: string;
  options: string[];
  selected: string[];
  onToggle: (value: string) => void;
  format?: (value: string) => string;
}

/** A group of checkboxes. Nothing ticked means "no restriction". */
export function CheckGroup({ legend, options, selected, onToggle, format = (v) => v }: CheckGroupProps) {
  return (
    <fieldset className="check-group">
      <legend>{legend}</legend>
      {options.map((option) => (
        <label key={option} className="check">
          <input type="checkbox" checked={selected.includes(option)} onChange={() => onToggle(option)} />
          <span>{format(option)}</span>
        </label>
      ))}
    </fieldset>
  );
}
