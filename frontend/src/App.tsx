import { useMemo, useState } from "react";
import type { ChangeEvent } from "react";
import { createApiClient } from "./api/client.ts";
import type { ApiClient } from "./api/client.ts";
import type { DataSource } from "./api/types.ts";
import { DataNotice } from "./components/Notice.tsx";
import { EvaluationView } from "./components/EvaluationView.tsx";
import { FiltersPanel } from "./components/FiltersPanel.tsx";
import { ProfileFormView } from "./components/ProfileFormView.tsx";
import { ResultsPanel } from "./components/ResultsPanel.tsx";
import { useAsyncData, useSearch } from "./hooks.ts";
import { buildSearchRequest, EMPTY_FILTERS, EMPTY_FORM, hasSearchContent, LIMITS } from "./lib/profile.ts";
import type { FilterState, ProfileForm } from "./lib/profile.ts";

const API_URL: string = import.meta.env.VITE_API_URL ?? "";

type Tab = "search" | "evaluation";

export default function App({ client }: { client?: ApiClient }) {
  const api = useMemo(() => client ?? createApiClient(API_URL), [client]);

  const [tab, setTab] = useState<Tab>("search");
  const [form, setForm] = useState<ProfileForm>(EMPTY_FORM);
  const [filters, setFilters] = useState<FilterState>(EMPTY_FILTERS);
  const [topN, setTopN] = useState(10);
  const [dataSource, setDataSource] = useState<DataSource>("auto");

  const meta = useAsyncData((signal) => api.meta(dataSource, signal), [api, dataSource]);
  const request = buildSearchRequest(form, filters, topN, dataSource);
  const search = useSearch(api, meta.data ? request : null);

  function chooseDataSource(value: DataSource) {
    // Filter options differ between live and demo data, so start the filters again.
    setDataSource(value);
    setFilters(EMPTY_FILTERS);
    setForm((previous) => ({ ...previous, location: "" }));
  }

  return (
    <div className="app">
      <header className="hero">
        <h1>CareerLens</h1>
        <p>
          AI job match and semantic search. Describe what you want to do, and CareerLens finds jobs by meaning, not
          just by matching keywords.
        </p>
      </header>

      {meta.data && <DataNotice meta={meta.data} />}

      <div className="tabs" role="tablist" aria-label="Sections">
        <button type="button" role="tab" id="tab-search" aria-selected={tab === "search"} className={tab === "search" ? "tab active" : "tab"} onClick={() => setTab("search")}>
          Job search
        </button>
        <button type="button" role="tab" id="tab-evaluation" aria-selected={tab === "evaluation"} className={tab === "evaluation" ? "tab active" : "tab"} onClick={() => setTab("evaluation")}>
          Evaluation
        </button>
      </div>

      {meta.error && !meta.data ? (
        <div className="empty error" role="alert">
          <h3>CareerLens could not load</h3>
          <p>{meta.error}</p>
          <p className="hint">
            Start the backend with <code>uvicorn backend.main:app --port 8000</code>, then try again.
          </p>
          <button type="button" className="primary" onClick={meta.reload}>
            Try again
          </button>
        </div>
      ) : tab === "evaluation" ? (
        <div role="tabpanel" aria-labelledby="tab-evaluation">
          <EvaluationView client={api} />
        </div>
      ) : !meta.data ? (
        <div className="empty" role="status">
          <h3>Loading…</h3>
          <p>Starting up the AI model can take a little while the first time.</p>
        </div>
      ) : (
        <div className="layout" role="tabpanel" aria-labelledby="tab-search">
          <main className="main">
            <label className="search-box">
              <span className="big-label">What are you looking for?</span>
              <input
                type="search"
                value={form.searchQuery}
                onChange={(event: ChangeEvent<HTMLInputElement>) => setForm((previous) => ({ ...previous, searchQuery: event.target.value }))}
                maxLength={LIMITS.query}
                placeholder="e.g. I want to build web applications using React and JavaScript"
              />
            </label>
            <a className="jump" href="#sidebar">
              Edit profile and filters
            </a>
            <ResultsPanel
              search={search}
              hasInput={hasSearchContent(form)}
              weights={meta.data.ranking_weights}
              client={api}
              dataSource={dataSource}
              name={form.name}
            />
          </main>
          <aside className="sidebar" id="sidebar">
            {meta.data.live_available && (
              <section className="panel" aria-labelledby="data-heading">
                <h2 id="data-heading">Job data</h2>
                <label className="check">
                  <input type="radio" name="data-source" checked={dataSource === "auto"} onChange={() => chooseDataSource("auto")} />
                  <span>Live jobs</span>
                </label>
                <label className="check">
                  <input type="radio" name="data-source" checked={dataSource === "demo"} onChange={() => chooseDataSource("demo")} />
                  <span>Demo dataset</span>
                </label>
              </section>
            )}
            <ProfileFormView form={form} onChange={(patch) => setForm((previous) => ({ ...previous, ...patch }))} meta={meta.data} />
            <FiltersPanel
              filters={filters}
              onChange={(patch) => setFilters((previous) => ({ ...previous, ...patch }))}
              options={meta.data.filter_options}
              locationChosen={form.location !== ""}
              topN={topN}
              onTopN={setTopN}
            />
          </aside>
        </div>
      )}

      <footer className="page-footer">
        CareerLens is a learning and portfolio project. Job data comes from public feeds or is made-up demo data.
      </footer>
    </div>
  );
}
