/* View renderers. Pure templates over application state; actions are delegated in app.js. */

import { icon, logoMark } from "./icons.js";
import { coverArt } from "./covers.js";
import {
  API_ENDPOINTS,
  API_GROUPS,
  CATEGORIES,
  COMPONENTS,
  FALLBACK_VARIANT_WEIGHTS,
  INTERACTION_META,
  categoryMeta,
  clamp,
  esc,
  formatDateTime,
  formatDuration,
  formatMs,
  formatNumber,
  formatPct,
  formatScore,
  formatUptime,
  greeting,
  initials,
  normalizeWeights,
  skillLabel,
  titleCase,
} from "./domain.js";
import {
  ciComparisonChart,
  compositionBar,
  contributionRows,
  formatPValue,
  knowledgeGraphSvg,
  scoreReconciliation,
  twoProportionTest,
  weightsBar,
  wilsonInterval,
} from "./charts.js";

/* --------------------------------------------------------------- utilities */

export function weightsForVariant(state, variant) {
  const configured = state.experiments?.variants_config?.[variant]?.weights;
  if (configured) return configured;
  return FALLBACK_VARIANT_WEIGHTS[variant] || FALLBACK_VARIANT_WEIGHTS.control;
}

export function categoryClass(category) {
  return `cat-${categoryMeta(category).slug}`;
}

export function isRecorded(state, itemId, type) {
  return Boolean(state.feedbackLog?.[`${itemId}:${type}`]);
}

function feedbackEntry(state, itemId, type) {
  return state.feedbackLog?.[`${itemId}:${type}`] || null;
}

function recordedSummary(state, itemId) {
  const prefix = `${itemId}:`;
  const entries = Object.entries(state.feedbackLog || {})
    .filter(([key]) => key.startsWith(prefix))
    .map(([, value]) => value);
  if (!entries.length) return "";
  return entries
    .sort((a, b) => (a.at < b.at ? -1 : 1))
    .map((entry) => {
      if (entry.type === "rate") return `Rated ${Math.round(entry.value)}/5`;
      return INTERACTION_META[entry.type]?.label || titleCase(entry.type);
    })
    .join(" · ");
}

function formatLongDate(date = new Date()) {
  return date.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
}

function activeUser(state) {
  return state.profile?.user || (state.users || []).find((user) => user.id === state.activeUserId) || null;
}

function sectionError(title, message, action = "retry-view", label = "Try again", extra = "") {
  return `<div class="error-state page-error" role="alert">
    <span class="empty-icon">${icon("alertTriangle", 20)}</span>
    <h3>${esc(title)}</h3>
    <p>${esc(message)}</p>
    <div class="error-actions">
      <button class="btn btn-primary btn-sm" type="button" data-action="${esc(action)}">${icon("refresh", 14)} ${esc(label)}</button>
      ${extra}
    </div>
  </div>`;
}

function noLearnerState() {
  return `<div class="empty-state card">
    <span class="empty-icon">${icon("users", 20)}</span>
    <h3>No learner selected yet</h3>
    <p>Create a learner profile and SkillForge will assemble a cold-start set of picks from your goals in seconds.</p>
    <div class="empty-actions">
      <button class="btn btn-primary" type="button" data-action="onboarding-open">${icon("plus", 16)} Create a learner</button>
    </div>
  </div>`;
}

/* ------------------------------------------------------- skeleton screens */

function discoverSkeleton() {
  return `<div class="view" aria-busy="true" aria-label="Loading recommendations">
    <div class="discover-layout">
      <div class="discover-main">
        <div class="skeleton sk-line" style="width:180px;margin-bottom:16px"></div>
        <div class="skeleton sk-title" style="height:52px;margin-bottom:10px"></div>
        <div class="skeleton sk-line" style="width:72%;margin-bottom:26px"></div>
        <div class="skeleton sk-feature"></div>
        <div class="sk-stack" style="margin-top:26px">
          ${Array.from({ length: 4 }, () => '<div class="skeleton sk-row"></div>').join("")}
        </div>
      </div>
      <div class="discover-rail">
        <div class="skeleton sk-card"></div>
        <div class="skeleton sk-card"></div>
      </div>
    </div>
  </div>`;
}

function librarySkeleton() {
  return `<div class="view" aria-busy="true" aria-label="Loading library">
    <div class="skeleton sk-line" style="width:150px;margin-bottom:16px"></div>
    <div class="skeleton sk-title" style="height:52px;margin-bottom:10px"></div>
    <div class="skeleton sk-line" style="width:60%;margin-bottom:26px"></div>
    <div class="skeleton sk-card" style="height:104px;margin-bottom:18px"></div>
    <div class="library-grid">
      ${Array.from({ length: 6 }, () => '<div class="skeleton" style="height:292px;border-radius:16px"></div>').join("")}
    </div>
  </div>`;
}

function skillsSkeleton() {
  return `<div class="view" aria-busy="true" aria-label="Loading skill map">
    <div class="skeleton sk-line" style="width:150px;margin-bottom:16px"></div>
    <div class="skeleton sk-title" style="height:52px;margin-bottom:10px"></div>
    <div class="skeleton sk-line" style="width:55%;margin-bottom:26px"></div>
    <div class="skillmap-layout">
      <div class="skeleton" style="height:600px;border-radius:18px"></div>
      <div class="skeleton" style="height:520px;border-radius:18px"></div>
    </div>
  </div>`;
}

function experimentsSkeleton() {
  return `<div class="view" aria-busy="true" aria-label="Loading experiments">
    <div class="skeleton sk-line" style="width:170px;margin-bottom:16px"></div>
    <div class="skeleton sk-title" style="height:52px;margin-bottom:10px"></div>
    <div class="skeleton sk-line" style="width:60%;margin-bottom:26px"></div>
    <div class="exp-meta-strip">${Array.from({ length: 4 }, () => '<div class="skeleton" style="height:62px;border-radius:12px"></div>').join("")}</div>
    <div class="variant-grid">
      <div class="skeleton" style="height:262px;border-radius:18px"></div>
      <div class="skeleton" style="height:262px;border-radius:18px"></div>
    </div>
    <div class="experiments-grid">
      <div class="skeleton" style="height:260px;border-radius:18px"></div>
      <div class="skeleton" style="height:260px;border-radius:18px"></div>
    </div>
  </div>`;
}

/* ================================================================= DISCOVER */

function pickReasons(reasons, limit = 3) {
  return (reasons || [])
    .slice(0, limit)
    .map((reason) => `<li>${icon("circleCheck", 16)}<span>${esc(reason)}</span></li>`)
    .join("");
}

function feedbackIcon(state, itemId, type, activeIcon, fallbackIcon) {
  return isRecorded(state, itemId, type) ? activeIcon : fallbackIcon;
}

function featurePick(item, state, weights, variant) {
  const cat = categoryMeta(item.category);
  const id = item.item_id;
  const saved = isRecorded(state, id, "bookmark");
  const dismissed = isRecorded(state, id, "dislike");
  return `<article class="pick-feature ${categoryClass(item.category)}">
    <div class="pick-feature-body">
      <div class="feature-top">
        <span class="feature-rank">Top pick · 01</span>
        <span class="cat-badge">${esc(item.category)}</span>
        <span class="chip">${esc(item.difficulty)}</span>
      </div>
      <h2 class="feature-title">
        <button type="button" data-action="open-item" data-item-id="${id}">${esc(item.title)}</button>
      </h2>
      <div class="meta-items">
        <span>${icon("starFilled", 13)} ${Number(item.rating).toFixed(1)} <span class="muted">(${formatNumber(item.rating_count)})</span></span>
        <span>${esc(item.provider)}</span>
        <span>${icon("clock", 13)} ${formatDuration(item.duration_minutes)}</span>
      </div>
      <ul class="feature-reasons">${pickReasons(item.reasons, 3)}</ul>
      ${
        item.matched_skills?.length
          ? `<div class="skill-chips feature-body-skills">${item.matched_skills
              .slice(0, 5)
              .map((skill) => `<span class="skill-chip is-accent">${esc(skill)}</span>`)
              .join("")}</div>`
          : ""
      }
      <div class="feature-actions">
        <button class="btn btn-primary" type="button" data-action="feedback" data-item-id="${id}" data-type="enroll" ${isRecorded(state, id, "enroll") ? "disabled" : ""}>
          ${icon(isRecorded(state, id, "enroll") ? "check" : "play", 15)} ${isRecorded(state, id, "enroll") ? "Started" : "Start learning"}
        </button>
        <button class="btn btn-secondary" type="button" data-action="open-item" data-item-id="${id}">
          Details ${icon("arrowRight", 14)}
        </button>
        <span class="spacer"></span>
        <button class="icon-btn act-save" type="button" data-action="feedback" data-item-id="${id}" data-type="bookmark"
          aria-label="${saved ? "Saved" : "Save for later"}" aria-pressed="${saved}" title="${saved ? "Saved" : "Save for later"}" ${saved ? "disabled" : ""}>
          ${icon(saved ? "bookmarkFilled" : "bookmark", 18)}
        </button>
        <button class="icon-btn act-dismiss" type="button" data-action="feedback" data-item-id="${id}" data-type="dislike"
          aria-label="${dismissed ? "Not interested" : "Not interested"}" title="Not interested" ${dismissed ? "disabled" : ""}>
          ${icon("thumbsDown", 18)}
        </button>
      </div>
    </div>
    <div class="feature-side">
      <div class="cover feature-cover">
        ${coverArt(item.category)}
        <span class="feature-cover-label">${icon("layers", 11)} ${esc(cat.short)} collection</span>
      </div>
      <div class="feature-score">
        <div class="feature-score-head">
          <div>
            <p class="score-label">Match score</p>
            <div class="score-group">
              <span class="score-num">${formatScore(item.score)}</span>
              <span class="score-max">/100</span>
            </div>
          </div>
          <span class="variant-badge is-${variant}">${esc(variant)}</span>
        </div>
        ${compositionBar(item, weights, "Score composition for top pick")}
        <div class="contrib-list" style="margin-top:13px">${contributionRows(item, weights, 4)}</div>
        <div class="feature-score-foot">
          <div class="source-tags">${(item.candidate_sources || [])
            .slice(0, 3)
            .map((source) => `<span class="source-tag">${esc(source)}</span>`)
            .join("")}</div>
          <button class="link-btn" type="button" data-action="open-item" data-item-id="${id}">Why this? ${icon("arrowRight", 13)}</button>
        </div>
      </div>
    </div>
  </article>`;
}

function pickRow(item, rank, state, weights, variant) {
  const id = item.item_id;
  const saved = isRecorded(state, id, "bookmark");
  const dismissed = isRecorded(state, id, "dislike");
  return `<article class="pick-row ${categoryClass(item.category)}">
    <span class="pick-rank">${String(rank).padStart(2, "0")}</span>
    <div class="cover pick-cover">${coverArt(item.category)}</div>
    <div class="pick-main">
      <button class="pick-title-btn" type="button" data-action="open-item" data-item-id="${id}">${esc(item.title)}</button>
      <div class="pick-meta">
        <span>${esc(item.category)}</span>
        <span>${esc(item.difficulty)}</span>
        <span>${esc(item.provider)}</span>
        <span>${formatDuration(item.duration_minutes)}</span>
        <span>${icon("starFilled", 12)} ${Number(item.rating).toFixed(1)}</span>
      </div>
      <div class="pick-bar">${compositionBar(item, weights, `Score composition for ${item.title}`)}</div>
    </div>
    <div class="pick-side">
      <div class="pick-score">
        <div class="pick-score-num">${formatScore(item.score)}</div>
        <div class="pick-score-label">match</div>
      </div>
      <div class="pick-actions">
        <button class="icon-btn act-save" type="button" data-action="feedback" data-item-id="${id}" data-type="bookmark"
          aria-label="${saved ? "Saved" : "Save"}" aria-pressed="${saved}" title="${saved ? "Saved" : "Save"}" ${saved ? "disabled" : ""}>
          ${icon(saved ? "bookmarkFilled" : "bookmark", 17)}
        </button>
        <button class="icon-btn act-dismiss" type="button" data-action="feedback" data-item-id="${id}" data-type="dislike"
          aria-label="Not interested" title="Not interested" ${dismissed ? "disabled" : ""}>
          ${icon("thumbsDown", 17)}
        </button>
      </div>
    </div>
  </article>`;
}

function profileRail(state, user) {
  const stats = state.profile?.stats || {};
  const topSkills = (state.profile?.top_skills || []).slice(0, 4);
  const goals = user.desired_skills || [];
  return `<section class="card rail-card">
    <div class="rail-head">
      <p class="rail-kicker">Learner profile</p>
      <button class="rail-link" type="button" data-action="onboarding-open">New learner</button>
    </div>
    <div class="profile-top">
      <span class="avatar avatar-lg">${esc(initials(user.name))}</span>
      <div class="truncate">
        <p class="profile-name truncate">${esc(user.name)}</p>
        <p class="profile-role truncate">${esc(user.desired_role || "Learner")} · ${esc(titleCase(user.experience_level))}</p>
      </div>
    </div>
    <div class="profile-stats">
      <div class="stat-mini"><span class="stat-mini-value">${formatNumber(stats.interaction_count || 0)}</span><span class="stat-mini-label">Events</span></div>
      <div class="stat-mini"><span class="stat-mini-value">${formatNumber(stats.positive_events || 0)}</span><span class="stat-mini-label">Positive</span></div>
      <div class="stat-mini"><span class="stat-mini-value">${formatNumber((user.skills || []).length)}</span><span class="stat-mini-label">Skills</span></div>
    </div>
    <p class="rail-section-label">Learning goals</p>
    <div class="goal-chips">
      ${
        goals.length
          ? goals
              .slice(0, 5)
              .map((skill) => `<span class="skill-chip is-accent">${esc(skillLabel(skill))}</span>`)
              .join("") + (goals.length > 5 ? `<span class="skill-chip is-more">+${goals.length - 5}</span>` : "")
          : '<span class="skill-chip is-more">No goals set</span>'
      }
    </div>
    ${
      topSkills.length
        ? `<p class="rail-section-label">Strongest signals</p>
          <div class="signal-list">
            ${topSkills
              .map(
                (skill) => `<div class="signal-row">
                  <div class="signal-head"><span>${esc(skill.name || skillLabel(skill.slug))}</span><span>${Math.round(Number(skill.interest) * 100)}% interest</span></div>
                  <div class="signal-track"><span style="width:${clamp(Number(skill.interest) * 100, 2, 100).toFixed(0)}%"></span></div>
                </div>`,
              )
              .join("")}
          </div>`
        : ""
    }
    <p class="rail-note">${
      stats.cold_start
        ? "No interactions yet. Like, save or start a resource and picks adapt on the next refresh."
        : `${formatNumber(stats.negative_events || 0)} negative signals are steering future picks away. Feedback refreshes this page automatically.`
    }</p>
  </section>`;
}

function modelRail(state, variant, weights) {
  const rows = COMPONENTS.map((component) => ({
    ...component,
    weight: Number(weights?.[component.key]) || 0,
  }))
    .filter((component) => component.weight > 0.0001)
    .sort((a, b) => b.weight - a.weight);
  const config = state.experiments?.variants_config?.[variant];
  return `<section class="card rail-card model-card">
    <div class="rail-head">
      <p class="rail-kicker">Ranking model</p>
      <button class="rail-link" type="button" data-action="navigate" data-view="experiments">Compare ${icon("arrowRight", 12)}</button>
    </div>
    <div class="head-meta-strip" style="margin-top:0;margin-bottom:12px">
      <span class="variant-badge is-${variant}">${esc(variant)} ranker</span>
      <span class="chip">λ ${Number(config?.diversity_lambda ?? 1).toFixed(2)}</span>
    </div>
    ${weightsBar(weights)}
    <div class="model-rows">
      ${rows
        .slice(0, 4)
        .map(
          (row) => `<div class="model-row">
            <span><i class="swatch seg-${row.key}"></i>${esc(row.label)}</span>
            <span>${Math.round(row.weight * 100)}%</span>
          </div>`,
        )
        .join("")}
    </div>
    <p class="model-note">${
      variant === "control"
        ? "The baseline leans on popularity, with quality and freshness as tie-breakers."
        : "The hybrid ranker blends content relevance, similar learners and related items, then diversifies with MMR."
    }</p>
  </section>`;
}

export function discoverView(state) {
  if (state.flags.discoverLoading && !state.recs && !state.profile) return discoverSkeleton();

  const user = activeUser(state);
  if (!state.activeUserId && !state.flags.bootLoading) {
    return `<div class="view">
      <header class="page-head">
        <div class="page-head-main">
          <p class="eyebrow">${esc(formatLongDate())} · Discover</p>
          <h1 class="page-title">A learning queue, <em>made for you</em>.</h1>
          <p class="page-sub">SkillForge blends content relevance, learner behaviour and a skill graph into ranked, explained recommendations.</p>
        </div>
      </header>
      ${state.bootError ? sectionError("Could not load the workspace", state.bootError.message, "retry-boot", "Reconnect", `<button class="btn btn-secondary btn-sm" type="button" data-action="open-settings">${icon("key", 14)} API settings</button>`) : noLearnerState()}
    </div>`;
  }
  if (!user) {
    if (state.errors.discover) {
      return `<div class="view">${sectionError("Recommendations are unavailable", state.errors.discover.message, "retry-view", "Try again")}</div>`;
    }
    return discoverSkeleton();
  }

  const variant = state.recs?.variant || state.profile?.assigned_variant || "control";
  const weights = weightsForVariant(state, variant);
  const recs = state.recs?.recommendations || [];
  const [feature, ...rest] = recs;
  const firstName = String(user.name || "there").split(/\s+/)[0];
  const totalCandidates = state.recs?.total_candidates;
  const coldStart = state.recs?.cold_start ?? state.profile?.stats?.cold_start;
  const greetingText = greeting();

  const header = `<header class="page-head">
    <div class="page-head-main">
      <p class="eyebrow">${esc(formatLongDate())} · Discover</p>
      <h1 class="page-title">${esc(greetingText)}, <em>${esc(firstName)}</em>.</h1>
      <p class="page-sub">${
        coldStart
          ? "Your profile is fresh, so these picks lean on your goals. Every like, save or rating teaches the ranker what to surface next."
          : `A working shortlist for ${esc(user.desired_role || "your learning goals")} — ranked from ${formatNumber(totalCandidates ?? recs.length)} candidates using your goals, history and live signals.`
      }</p>
      <div class="head-meta-strip">
        <span class="variant-badge is-${variant}">${esc(variant)} ranker</span>
        ${coldStart ? `<span class="chip is-accent">Cold start</span>` : ""}
        <span class="head-meta-item">${icon("layers", 14)} ${recs.length} of ${formatNumber(totalCandidates ?? recs.length)} candidates</span>
        <span class="head-meta-item">${icon("clock", 14)} ${esc(formatDateTime(state.recs?.generated_at))}</span>
        ${state.recs ? `<span class="chip ${state.recs.cache_hit ? "" : "is-green"}">${state.recs.cache_hit ? "Cache hit" : "Freshly ranked"}</span>` : ""}
      </div>
    </div>
    <div class="page-actions">
      <button class="btn btn-secondary ${state.flags.discoverLoading ? "is-loading" : ""}" type="button" data-action="refresh-picks" ${state.flags.discoverLoading ? "disabled" : ""}>
        ${icon("refresh", 16)} ${state.flags.discoverLoading ? "Refreshing…" : "Refresh picks"}
      </button>
      <button class="btn btn-primary" type="button" data-action="onboarding-open">${icon("plus", 16)} New learner</button>
    </div>
  </header>`;

  let mainContent;
  if (state.errors.discover && state.recs) {
    mainContent = `<div class="insight-banner" style="margin-bottom:16px">${icon("alertTriangle", 16)}<div><strong>Refresh failed.</strong> ${esc(state.errors.discover.message)} Showing the last loaded picks.</div></div>`;
  }
  if (!recs.length) {
    mainContent = `<div class="empty-state card">
      <span class="empty-icon">${icon("target", 20)}</span>
      <h3>Your queue is clear</h3>
      <p>Every candidate in this pool has been reviewed or interacted with. Explore the full library, or create a new learner profile to start another queue.</p>
      <div class="empty-actions">
        <button class="btn btn-primary" type="button" data-action="navigate" data-view="library">${icon("library", 15)} Browse the library</button>
        <button class="btn btn-secondary" type="button" data-action="onboarding-open">${icon("plus", 15)} New learner</button>
      </div>
    </div>`;
  } else {
    mainContent = `${featurePick(feature, state, weights, variant)}
      ${
        rest.length
          ? `<div class="picks-head">
              <div class="picks-head-title">
                <h2 class="picks-title">More for you</h2>
                <span class="picks-count">${String(rest.length).padStart(2, "0")} picks</span>
              </div>
              <div class="picks-controls">
                <span class="head-meta-item">Ranked by ${esc(variant === "treatment" ? "hybrid relevance" : "popularity + quality")}</span>
              </div>
            </div>
            <div class="picks-list">${rest.map((item, index) => pickRow(item, index + 2, state, weights, variant)).join("")}</div>`
          : ""
      }`;
  }

  return `<div class="view">
    ${header}
    <div class="discover-layout">
      <div class="discover-main">${mainContent}</div>
      <aside class="discover-rail" aria-label="Profile and model context">
        ${profileRail(state, user)}
        ${modelRail(state, variant, weights)}
      </aside>
    </div>
  </div>`;
}

/* ================================================================== LIBRARY */

function libraryFiltered(state) {
  const lib = state.library || {};
  const q = String(lib.q || "").trim().toLowerCase();
  const category = lib.category || "All";
  const difficulty = lib.difficulty || "All";
  const sort = lib.sort || "rating";
  let items = (state.items || []).slice();
  if (category !== "All") items = items.filter((item) => item.category === category);
  if (difficulty !== "All") items = items.filter((item) => item.difficulty === difficulty);
  if (q) {
    items = items.filter((item) =>
      [item.title, item.provider, item.category, ...(item.skills || []), ...(item.tags || [])]
        .join(" ")
        .toLowerCase()
        .includes(q),
    );
  }
  const sorters = {
    rating: (a, b) => b.rating - a.rating || b.rating_count - a.rating_count || a.title.localeCompare(b.title),
    popularity: (a, b) => b.popularity - a.popularity || b.rating - a.rating,
    duration: (a, b) => a.duration_minutes - b.duration_minutes || b.rating - a.rating,
    title: (a, b) => a.title.localeCompare(b.title),
  };
  items.sort(sorters[sort] || sorters.rating);
  return items;
}

export function librarySummaryMarkup(state) {
  const items = libraryFiltered(state);
  const allItems = state.items || [];
  const total = allItems.length;
  const stats = state.itemsStats || {};
  const catalogueCount = Number(stats.count ?? total);
  const averageMinutes = Number(
    stats.average_duration_minutes ??
      (total ? allItems.reduce((sum, item) => sum + (Number(item.duration_minutes) || 0), 0) / total : 0),
  );
  const latestUpdatedAt = stats.latest_updated_at || null;
  const averageLabel = averageMinutes > 0 ? `${formatDuration(Math.round(averageMinutes))} average` : "duration unavailable";
  const updatedLabel = latestUpdatedAt ? `latest update ${formatDateTime(latestUpdatedAt)}` : "updated date unavailable";
  const lib = state.library || {};
  const dirty = Boolean(lib.q) || (lib.category && lib.category !== "All") || (lib.difficulty && lib.difficulty !== "All");
  return `<span>Showing <strong>${items.length}</strong> of ${total} resources${lib.category && lib.category !== "All" ? ` in <strong>${esc(lib.category)}</strong>` : ""}</span>
    <span class="head-meta-item">${icon("clock", 14)} ${esc(averageLabel)} · ${formatNumber(catalogueCount)} resources · ${esc(updatedLabel)}
    ${dirty ? `<button class="link-btn" type="button" data-action="library-clear" style="margin-left:8px">Clear filters</button>` : ""}</span>`;
}

export function libraryGridMarkup(state) {
  const items = libraryFiltered(state);
  if (!items.length) {
    return `<div class="empty-state card" style="grid-column:1/-1">
      <span class="empty-icon">${icon("search", 20)}</span>
      <h3>No resources match those filters</h3>
      <p>Try a broader keyword, another category, or reset the filters to see the full catalogue.</p>
      <div class="empty-actions">
        <button class="btn btn-primary btn-sm" type="button" data-action="library-clear">${icon("refresh", 14)} Clear filters</button>
      </div>
    </div>`;
  }
  return items
    .map((item) => {
      const cat = categoryMeta(item.category);
      const skills = item.skills || [];
      const tags = item.tags || [];
      return `<article class="course-card ${categoryClass(item.category)}" role="button" tabindex="0" data-action="open-item" data-item-id="${item.item_id}" aria-label="Open details for ${esc(item.title)}">
        <div class="cover course-cover">
          ${coverArt(item.category)}
          <div class="course-cover-top">
            <span class="course-cover-badge">${esc(cat.short)}</span>
            <span class="course-cover-diff">${esc(item.difficulty)}</span>
          </div>
        </div>
        <div class="course-body">
          <div class="course-provider">
            <span class="truncate">${esc(item.provider)}</span>
            <span class="course-rating">${icon("starFilled", 12)} ${Number(item.rating).toFixed(1)} <span class="muted">(${formatNumber(item.rating_count)})</span></span>
          </div>
          <h3 class="course-title">${esc(item.title)}</h3>
          <div class="course-meta">
            <span>${esc(item.category)}</span>
            <span>${formatDuration(item.duration_minutes)}</span>
            <span>${Math.round(Number(item.popularity) * 100)}% popular</span>
          </div>
          <div class="course-skills">
            ${skills
              .slice(0, 3)
              .map((skill) => `<span class="skill-chip">${esc(skill)}</span>`)
              .join("")}
            ${skills.length > 3 ? `<span class="skill-chip is-more">+${skills.length - 3}</span>` : ""}
          </div>
          <div class="course-foot">
            <div class="course-tags">${tags.slice(0, 2).map((tag) => `<span class="course-tag">#${esc(tag)}</span>`).join("")}</div>
            <span class="course-open">Details ${icon("arrowRight", 13)}</span>
          </div>
        </div>
      </article>`;
    })
    .join("");
}

export function libraryView(state) {
  if (state.flags.bootLoading && !state.items) return librarySkeleton();
  if (state.bootError && !state.items) {
    return `<div class="view">
      <header class="page-head">
        <div class="page-head-main">
          <p class="eyebrow">Catalogue</p>
          <h1 class="page-title">The <em>library</em>, in full.</h1>
        </div>
      </header>
      ${sectionError("Could not load the library", state.bootError.message, "retry-boot", "Reconnect", `<button class="btn btn-secondary btn-sm" type="button" data-action="open-settings">${icon("key", 14)} API settings</button>`)}
    </div>`;
  }
  const items = state.items || [];
  if (!items.length) {
    return `<div class="view">
      <header class="page-head"><div class="page-head-main"><p class="eyebrow">Catalogue</p><h1 class="page-title">The <em>library</em>, in full.</h1></div></header>
      <div class="empty-state card"><span class="empty-icon">${icon("library", 20)}</span><h3>The catalogue is empty</h3><p>Seed the database or create items through the API, then refresh this page.</p></div>
    </div>`;
  }
  const lib = state.library || {};
  const categoryCounts = new Map();
  items.forEach((item) => categoryCounts.set(item.category, (categoryCounts.get(item.category) || 0) + 1));
  const orderedCategories = [
    ...CATEGORIES.map((category) => category.name).filter((name) => categoryCounts.has(name)),
    ...Array.from(categoryCounts.keys()).filter((name) => !CATEGORIES.some((category) => category.name === name)),
  ];
  const difficulties = ["beginner", "intermediate", "advanced"];

  return `<div class="view">
    <header class="page-head">
      <div class="page-head-main">
        <p class="eyebrow">Catalogue · ${items.length} resources</p>
        <h1 class="page-title">The <em>library</em>, in full.</h1>
        <p class="page-sub">Every active resource in the SkillForge catalogue. Search by title, skill, provider or tag, then open any card for the full breakdown and feedback controls.</p>
      </div>
      <div class="page-actions">
        <button class="btn btn-secondary" type="button" data-action="navigate" data-view="skills">${icon("network", 16)} Open skill map</button>
        <button class="btn btn-secondary" type="button" data-action="navigate" data-view="discover">${icon("compass", 16)} Back to discover</button>
      </div>
    </header>

    <div class="card library-toolbar">
      <div class="toolbar-row">
        <label class="input-wrap">
          ${icon("search", 16)}
          <input id="librarySearchInput" type="search" placeholder="Search titles, skills, providers or tags…" value="${esc(lib.q || "")}" autocomplete="off" spellcheck="false" aria-label="Search the library">
        </label>
        <select class="select" id="libraryDifficulty" aria-label="Filter by difficulty">
          <option value="All" ${lib.difficulty === "All" || !lib.difficulty ? "selected" : ""}>All levels</option>
          ${difficulties.map((level) => `<option value="${level}" ${lib.difficulty === level ? "selected" : ""}>${titleCase(level)}</option>`).join("")}
        </select>
        <select class="select" id="librarySort" aria-label="Sort resources">
          <option value="rating" ${lib.sort === "rating" || !lib.sort ? "selected" : ""}>Highest rated</option>
          <option value="popularity" ${lib.sort === "popularity" ? "selected" : ""}>Most popular</option>
          <option value="duration" ${lib.sort === "duration" ? "selected" : ""}>Shortest first</option>
          <option value="title" ${lib.sort === "title" ? "selected" : ""}>Title A–Z</option>
        </select>
      </div>
      <div class="filter-chips" role="group" aria-label="Filter by category">
        <button class="filter-chip ${!lib.category || lib.category === "All" ? "is-active" : ""}" type="button" data-action="library-category" data-category="All">
          All <span class="filter-chip-count">${items.length}</span>
        </button>
        ${orderedCategories
          .map(
            (name) => `<button class="filter-chip ${lib.category === name ? "is-active" : ""}" type="button" data-action="library-category" data-category="${esc(name)}">
              <span class="filter-chip-dot ${categoryClass(name)}" style="background:var(--cat)"></span>${esc(name)} <span class="filter-chip-count">${categoryCounts.get(name) || 0}</span>
            </button>`,
          )
          .join("")}
      </div>
    </div>

    <div class="library-summary" id="librarySummary">${librarySummaryMarkup(state)}</div>
    <div class="library-grid" id="libraryResults">${libraryGridMarkup(state)}</div>
  </div>`;
}

/* ================================================================ SKILL MAP */

function selectedSkillNode(state) {
  const nodes = state.graph?.nodes || [];
  return nodes.find((node) => node.slug === state.skills?.selected) || nodes[0] || null;
}

export function skillGraphMarkup(state) {
  const graph = state.graph;
  if (!graph) return "";
  const skills = state.skills || {};
  const query = skills.query || "";
  const edges = skills.prereqOnly ? graph.edges.filter((edge) => edge.relation === "prerequisite") : graph.edges;
  const shownGraph = { ...graph, edges };
  const node = selectedSkillNode(state);
  return {
    svg: knowledgeGraphSvg(shownGraph, { selectedSlug: node?.slug || null, query }),
    count: `${graph.stats?.node_count ?? graph.nodes.length} skills · ${edges.length} ${skills.prereqOnly ? "prerequisite paths" : "links"}`,
  };
}

export function skillPanelMarkup(state) {
  const node = selectedSkillNode(state);
  if (!node) return `<div class="empty-state compact"><h3>No skill selected</h3><p>Pick a node in the graph to inspect its learning path.</p></div>`;
  const graph = state.graph || { nodes: [] };
  const nodeById = new Map((graph.nodes || []).map((item) => [item.id, item]));
  const user = activeUser(state);
  const hasSkill = (user?.skills || []).some((skill) => skill.slug === node.slug);
  const path = state.path && state.path.slug === node.slug ? state.path.data : null;
  const pathError = state.path && state.path.slug === node.slug ? state.path.error : null;
  const pathLoading = state.path && state.path.slug === node.slug && state.path.loading;
  const resources = (state.items || [])
    .filter((item) => (item.skills || []).some((skill) => skill.toLowerCase() === node.name.toLowerCase()))
    .sort((a, b) => b.rating - a.rating)
    .slice(0, 4);

  return `<div class="skill-panel-head">
      <span class="popover-kicker">Selected skill</span>
      <span class="cat-badge ${categoryClass(node.category)}">${esc(node.category)}</span>
    </div>
    <h2 class="skill-title">${esc(node.name)}</h2>
    <p class="skill-desc">${esc(node.description || "A skill in the SkillForge knowledge graph.")}</p>
    <div class="head-meta-strip" style="margin-top:0">
      <span class="chip">${node.prerequisites?.length ? `${node.prerequisites.length} prerequisite${node.prerequisites.length > 1 ? "s" : ""}` : "Foundation skill"}</span>
      ${hasSkill ? `<span class="chip is-green">${icon("check", 11)} In ${esc(String(user?.name || "your").split(" ")[0])}'s profile</span>` : ""}
    </div>

    <div class="skill-panel-section">
      <p class="skill-panel-label">Learning path</p>
      ${
        pathLoading
          ? `<div class="skeleton sk-line" style="width:80%;margin-bottom:8px"></div><div class="skeleton sk-line" style="width:62%"></div>`
          : pathError
            ? `<p class="field-error">${esc(pathError.message || "Could not load the learning path.")}</p>`
            : path?.learning_path?.length
              ? `<div class="path-steps">${path.learning_path
                  .map(
                    (step) => `<div class="path-step ${step.is_target ? "is-target" : ""}">
                      <span class="path-step-dot"></span>
                      <span>${esc(step.name)}</span>
                    </div>`,
                  )
                  .join("")}</div>`
              : `<div class="path-steps"><div class="path-step is-target"><span class="path-step-dot"></span><span>${esc(node.name)}</span></div></div>`
      }
    </div>

    <div class="skill-panel-section">
      <p class="skill-panel-label">Related skills</p>
      ${
        path?.related_skills?.length
          ? `<div class="related-list">${(() => {
              const related = path.related_skills.slice(0, 6);
              const max = Math.max(...related.map((item) => Number(item.weight) || 0), 0.0001);
              return related
                .map((item) => {
                  const relatedNode = nodeById.get(item.id);
                  const label = relatedNode
                    ? `<button class="link-btn" type="button" data-action="select-skill" data-skill="${esc(relatedNode.slug)}">${esc(item.name)}</button>`
                    : `<span>${esc(item.name)}</span>`;
                  return `<div class="related-row">
                    ${label}
                    <div class="related-track"><span style="width:${Math.max(8, (Number(item.weight) / max) * 100).toFixed(0)}%"></span></div>
                    <span class="related-weight">${Number(item.weight).toFixed(2)}</span>
                  </div>`;
                })
                .join("");
            })()}</div>`
          : pathLoading
            ? `<div class="skeleton sk-line" style="width:70%"></div>`
            : `<p class="drawer-empty-note">No related skills reported.</p>`
      }
    </div>

    <div class="skill-panel-section">
      <p class="skill-panel-label">Resources for this skill</p>
      ${
        resources.length
          ? `<div class="resource-minis">${resources
              .map(
                (item) => `<button class="resource-mini ${categoryClass(item.category)}" type="button" data-action="open-item" data-item-id="${item.item_id}">
                  <span class="cover resource-mini-cover">${coverArt(item.category)}</span>
                  <span class="resource-mini-copy">
                    <span class="resource-mini-title">${esc(item.title)}</span>
                    <span class="resource-mini-meta">${esc(item.difficulty)} · ${formatDuration(item.duration_minutes)} · ${Number(item.rating).toFixed(1)}★</span>
                  </span>
                  ${icon("chevronRight", 15)}
                </button>`,
              )
              .join("")}</div>`
          : `<p class="drawer-empty-note">No catalogue resources are tagged with this skill yet.</p>`
      }
    </div>`;
}

export function skillsView(state) {
  if (state.flags.graphLoading && !state.graph) return skillsSkeleton();
  if (!state.graph) {
    return `<div class="view">
      <header class="page-head">
        <div class="page-head-main">
          <p class="eyebrow">Curriculum graph</p>
          <h1 class="page-title">See what <em>unlocks</em> what.</h1>
        </div>
      </header>
      ${sectionError("Could not load the skill map", state.graphError?.message || state.bootError?.message || "The knowledge graph is unavailable right now.", "retry-graph", "Reload skill map", `<button class="btn btn-secondary btn-sm" type="button" data-action="open-settings">${icon("key", 14)} API settings</button>`)}
    </div>`;
  }
  const graph = state.graph;
  const node = selectedSkillNode(state);
  const graphMarkup = skillGraphMarkup(state);
  const nodes = graph.nodes || [];
  const sortedNodes = nodes.slice().sort((a, b) => a.category.localeCompare(b.category) || a.name.localeCompare(b.name));

  return `<div class="view">
    <header class="page-head">
      <div class="page-head-main">
        <p class="eyebrow">Curriculum graph · ${graph.stats?.node_count ?? nodes.length} skills</p>
        <h1 class="page-title">See what <em>unlocks</em> what.</h1>
        <p class="page-sub">Prerequisite chains and co-occurrence links between skills. Select any node to trace its learning path, see related skills and jump into matching resources.</p>
        <div class="head-meta-strip">
          <span class="head-meta-item">${icon("network", 14)} ${graph.stats?.node_count ?? nodes.length} skill nodes</span>
          <span class="head-meta-item">${icon("layers", 14)} ${graph.stats?.edge_count ?? graph.edges.length} weighted edges</span>
          <span class="head-meta-item">${icon("target", 14)} Prerequisites flow left to right</span>
        </div>
      </div>
      <div class="page-actions">
        <button class="btn btn-secondary" type="button" data-action="refresh-skills">${icon("refresh", 16)} Reload graph</button>
        <button class="btn btn-primary" type="button" data-action="library-by-category" data-category="All">${icon("library", 16)} Browse resources</button>
      </div>
    </header>

    <div class="skillmap-layout">
      <section class="card graph-card" aria-label="Skill knowledge graph">
        <div class="graph-toolbar">
          <label class="input-wrap">
            ${icon("search", 15)}
            <input id="skillSearchInput" type="search" placeholder="Find a skill or category…" value="${esc(state.skills?.query || "")}" autocomplete="off" spellcheck="false" aria-label="Search skills in the graph">
          </label>
          <button class="toggle-pill ${state.skills?.prereqOnly ? "is-on" : ""}" type="button" data-action="toggle-prereq" aria-pressed="${Boolean(state.skills?.prereqOnly)}">
            ${icon("filter", 14)} ${state.skills?.prereqOnly ? "Prerequisites only" : "All relationships"}
          </button>
          <span class="graph-toolbar-count">${esc(graphMarkup.count)}</span>
        </div>
        <div class="graph-canvas">${graphMarkup.svg}</div>
      </section>
      <aside class="card skill-panel" id="skillPanel" aria-live="polite">${skillPanelMarkup(state)}</aside>
    </div>

    <div class="section-head">
      <div>
        <h2 class="section-title">Skill directory</h2>
        <p class="section-sub">All ${sortedNodes.length} skills in the curriculum graph. Select one to inspect it above.</p>
      </div>
    </div>
    <div class="skill-index-grid">
      ${sortedNodes
        .map(
          (item) => `<button class="skill-index-card ${categoryClass(item.category)} ${item.slug === node?.slug ? "is-active" : ""}" type="button" data-action="select-skill" data-skill="${esc(item.slug)}">
            <span class="head-meta-item" style="font-size:10px"><span class="filter-chip-dot" style="background:var(--cat)"></span>${esc(item.category)}</span>
            <span class="skill-index-name">${esc(item.name)}</span>
            <span class="skill-index-meta">${item.prerequisites?.length ? `${item.prerequisites.length} prerequisite${item.prerequisites.length > 1 ? "s" : ""}` : "Foundational skill"} · ${esc(item.slug)}</span>
          </button>`,
        )
        .join("")}
    </div>
  </div>`;
}

/* ============================================================== EXPERIMENTS */

function variantCard(name, variant, variants, leader) {
  const isLeader = leader === name;
  const isControl = name === "control";
  const control = variants.control;
  const [lo, hi] = wilsonInterval(Number(variant.positive_events) || 0, Number(variant.events) || 0);
  let deltaMarkup = `<span class="variant-delta">${icon("target", 14)} Baseline</span>`;
  if (!isControl && control) {
    const delta = (Number(variant.positive_rate) || 0) - (Number(control.positive_rate) || 0);
    const direction = delta > 0.00005 ? "is-up" : delta < -0.00005 ? "is-down" : "";
    deltaMarkup = `<span class="variant-delta ${direction}">${delta >= 0 ? "+" : ""}${(delta * 100).toFixed(1)} pp vs control</span>`;
  }
  const avgSignal = Number(variant.avg_signal);
  return `<article class="card variant-card ${isLeader ? "is-leader" : ""} ${isControl ? "is-control" : ""}">
    <div class="variant-card-head">
      <h2 class="variant-name">${esc(name)}</h2>
      ${isLeader ? `<span class="chip is-green">${icon("target", 12)} Current leader</span>` : `<span class="chip">${isControl ? "Baseline" : "Challenger"}</span>`}
    </div>
    <p class="variant-desc">${esc(variant.description || "")}</p>
    <div class="variant-rate-row">
      <div>
        <div class="variant-rate">${formatPct(variant.positive_rate)}</div>
        <div class="variant-rate-label">Positive feedback rate</div>
      </div>
      ${deltaMarkup}
    </div>
    <div class="variant-stats">
      <div class="variant-stat"><b>${formatNumber(variant.events)}</b><span>Events</span></div>
      <div class="variant-stat"><b>${formatNumber(variant.users)}</b><span>Learners</span></div>
      <div class="variant-stat"><b>${avgSignal.toFixed(2)}</b><span>Avg signal</span></div>
    </div>
    <p class="variant-ci">95% Wilson CI · ${(lo * 100).toFixed(1)}% – ${(hi * 100).toFixed(1)}% &nbsp;·&nbsp; ${formatPct(variant.negative_rate)} negative rate</p>
  </article>`;
}

function assignmentResultMarkup(state) {
  const result = state.experimentAssignment;
  if (!result) {
    return `<p class="field-hint" style="margin-top:12px">Enter any learner ID to inspect the SHA-256 hash bucket that decides the variant.</p>`;
  }
  if (result.error) {
    return `<div class="assignment-result"><span class="chip is-red">${icon("alertTriangle", 12)} Could not check</span><span>${esc(result.error)}</span></div>`;
  }
  return `<div class="assignment-result">
    ${icon("circleCheck", 15)}
    <span>Learner <code>#${esc(result.user_id)}</code> is assigned to</span>
    <span class="variant-badge is-${esc(result.variant)}">${esc(result.variant)}</span>
    <span>· experiment <code>${esc(result.experiment)}</code></span>
  </div>`;
}

export function metricsSnapshotLabel(state) {
  const metrics = state.metrics;
  if (!metrics) return "Auto-refreshes every 15s";
  const snapshot = metrics.snapshot_at ? formatDateTime(metrics.snapshot_at) : "just now";
  return `Snapshot ${snapshot} · auto-refreshes every 15s`;
}

export function metricsSectionMarkup(state) {
  if (state.flags.metricsLoading && !state.metrics) {
    return `<div class="ops-grid">${Array.from({ length: 4 }, () => '<div class="skeleton" style="height:108px;border-radius:13px"></div>').join("")}</div>
      <div class="skeleton" style="height:240px;border-radius:18px"></div>`;
  }
  if (!state.metrics) {
    return sectionError(
      "Operational metrics are unavailable",
      state.errors.metrics?.message || "The metrics endpoint did not respond.",
      "refresh-metrics",
      "Retry metrics",
    );
  }
  const m = state.metrics;
  const req = m.requests || {};
  const lat = m.latency_ms || {};
  const cache = m.engine?.cache || {};
  const classes = req.by_status_class || {};
  const statusTotal = Object.values(classes).reduce((sum, value) => sum + (Number(value) || 0), 0) || 1;
  const endpoints = Object.entries(m.endpoints || {})
    .map(([route, stats]) => ({ route, ...stats }))
    .sort((a, b) => (Number(b.count) || 0) - (Number(a.count) || 0));
  const errorTone = Number(req.error_rate) > 0.05 ? "bad" : "ok";
  const statusSegments = [
    ["ok", Number(classes["2xx"]) || 0],
    ["client", Number(classes["4xx"]) || 0],
    ["server", Number(classes["5xx"]) || 0],
  ]
    .filter(([, value]) => value > 0)
    .map(([kind, value]) => `<span class="status-class-seg ${kind}" style="width:${((value / statusTotal) * 100).toFixed(2)}%"></span>`)
    .join("");

  return `<div class="ops-grid">
      <div class="metric-tile">
        <div class="metric-tile-label"><span>Requests served</span>${icon("activity", 15)}</div>
        <div class="metric-tile-value">${formatNumber(req.total)}</div>
        <p class="metric-tile-sub">${Number(req.requests_per_minute || 0).toFixed(1)} req/min · up ${formatUptime(m.uptime_seconds)}</p>
      </div>
      <div class="metric-tile">
        <div class="metric-tile-label"><span>P95 latency</span>${icon("zap", 15)}</div>
        <div class="metric-tile-value">${formatMs(lat.p95_ms)}</div>
        <p class="metric-tile-sub">p50 ${formatMs(lat.p50_ms)} · p99 ${formatMs(lat.p99_ms)}</p>
      </div>
      <div class="metric-tile">
        <div class="metric-tile-label"><span>Cache hit rate</span>${icon("layers", 15)}</div>
        <div class="metric-tile-value">${formatPct(cache.hit_rate)}</div>
        <p class="metric-tile-sub">${formatNumber(cache.hits)} hits · ${formatNumber(cache.misses)} misses · ${formatNumber(cache.size)}/${formatNumber(cache.maxsize)} entries</p>
      </div>
      <div class="metric-tile">
        <div class="metric-tile-label"><span>Error rate</span><span class="chip ${errorTone === "bad" ? "is-amber" : "is-green"}" style="font-size:8px;padding:2px 5px">${Number(req.errors) || 0} errors</span></div>
        <div class="metric-tile-value">${formatPct(req.error_rate)}</div>
        <p class="metric-tile-sub">${formatPct(req.error_rate)} of ${formatNumber(req.total)} registered responses · unmatched 404s excluded (${formatNumber(m.unmatched_404_total || 0)})</p>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">Endpoint timings</h2>
          <p class="card-sub">Live request counts, errors and server-side latency per route. Data comes straight from <code>/api/v1/metrics</code>.</p>
        </div>
        <span class="chip">${icon("database", 12)} ${esc(cache.backend || "cache")}</span>
      </div>
      <div class="card-body">
        <div class="status-class-bar" role="img" aria-label="Responses by status class">${statusSegments}</div>
        <div class="legend-row">
          <span class="legend-chip"><i class="swatch legend-swatch is-ok"></i>2xx · ${formatNumber(classes["2xx"])}</span>
          <span class="legend-chip"><i class="swatch legend-swatch is-client"></i>4xx · ${formatNumber(classes["4xx"])}</span>
          <span class="legend-chip"><i class="swatch legend-swatch is-server"></i>5xx · ${formatNumber(classes["5xx"])}</span>
          <span class="legend-chip">TTL ${Number(cache.default_ttl_seconds || 0).toFixed(0)}s · ${formatNumber(cache.evictions)} evictions · ${formatNumber(cache.invalidations)} invalidations</span>
        </div>
        <div class="data-table-wrap ops-table-scroll" style="margin-top:14px">
          <table class="data-table">
            <thead><tr><th>Endpoint</th><th class="num">Requests</th><th class="num">Errors</th><th class="num">Avg</th><th class="num">Max</th></tr></thead>
            <tbody>
              ${
                endpoints.length
                  ? endpoints
                      .map((row) => {
                        const [method, ...rest] = row.route.split(" ");
                        const routePath = rest.join(" ") || row.route;
                        return `<tr>
                          <td><span class="weight-cell-name"><span class="method-badge method-${esc(method)}">${esc(method)}</span><span class="endpoint-path">${esc(routePath)}</span></span></td>
                          <td class="num">${formatNumber(row.count)}</td>
                          <td class="num">${Number(row.errors) > 0 ? `<span class="status-pill is-bad">${formatNumber(row.errors)}</span>` : `<span class="status-pill is-neutral">0</span>`}</td>
                          <td class="num">${formatMs(row.avg_ms)}</td>
                          <td class="num">${formatMs(row.max_ms)}</td>
                        </tr>`;
                      })
                      .join("")
                  : `<tr><td colspan="5" class="muted">No requests recorded yet. Send one from the API console.</td></tr>`
              }
            </tbody>
          </table>
        </div>
        <p class="field-hint" style="margin-top:11px">Error counts cover registered routes (including matched 404s and 4xx validation failures) but exclude unknown-route probes. ${formatNumber(m.unmatched_404_total || 0)} unmatched 404${Number(m.unmatched_404_total) === 1 ? "" : "s"} tracked separately. Application ${esc(m.application?.name || "SkillForge API")} v${esc(m.application?.version || "1.0.0")} · Python ${esc(m.application?.python_version || "")} · <span id="metricsSnapshotFoot">${esc(metricsSnapshotLabel(state))}</span>.</p>
      </div>
    </div>`;
}

function offlineEvaluationMarkup(state) {
  if (state.flags.evaluationLoading && !state.evaluation) {
    return `<div class="eval-grid">${Array.from({ length: 3 }, () => '<div class="skeleton" style="height:148px;border-radius:13px"></div>').join("")}</div>`;
  }
  const ev = state.evaluation;
  if (!ev) {
    return `<div class="card card-pad"><div class="insight-banner">
      ${icon("alertTriangle", 16)}
      <div><strong>Offline metrics unavailable.</strong> ${esc(state.errors.evaluation?.message || "The evaluation endpoint did not respond.")} <button class="link-btn" type="button" data-action="refresh-experiments">Retry</button></div>
    </div></div>`;
  }
  const variants = ev.variants || {};
  const treatment = variants.treatment || {};
  const control = variants.control || {};
  const baseline = variants.popularity_baseline || {};
  const tiles = [
    ["Precision@5", Number(ev.precision_at_5 ?? treatment.precision_at_5 ?? 0), Number(control.precision_at_5 || 0), Number(baseline.precision_at_5 || 0), "Relevant items in the top 5"],
    ["Recall@5", Number(ev.recall_at_5 ?? treatment.recall_at_5 ?? 0), Number(control.recall_at_5 || 0), Number(baseline.recall_at_5 || 0), "Held-out positives recovered"],
    ["NDCG@5", Number(ev.ndcg_at_5 ?? treatment.ndcg_at_5 ?? 0), Number(control.ndcg_at_5 || 0), Number(baseline.ndcg_at_5 || 0), "Rank-weighted top-5 quality"],
  ].map(([label, value, controlValue, baselineValue, hint]) => {
    const delta = value - controlValue;
    return `<article class="metric-tile eval-tile">
      <div class="metric-tile-label"><span>${esc(label)}</span>${icon("target", 15)}</div>
      <div class="metric-tile-value">${value.toFixed(4)}</div>
      <p class="metric-tile-sub">${esc(hint)} · ${formatPct(value)} treatment</p>
      <p class="eval-compare">Control <b>${controlValue.toFixed(4)}</b> · baseline <b>${baselineValue.toFixed(4)}</b> · lift <b>${delta >= 0 ? "+" : ""}${delta.toFixed(4)}</b></p>
    </article>`;
  }).join("");
  const generated = ev.generated_at ? formatDateTime(ev.generated_at) : null;
  return `<div class="eval-grid">${tiles}</div>
    <p class="field-hint" style="margin:-6px 0 18px">Treatment ranker at K=5 across ${formatNumber(ev.users_evaluated || 0)} held-out learners (seed ${esc(ev.seed ?? 42)}) · source <code>${esc(ev.source || "evaluation_metrics.json")}</code>${generated ? ` · generated ${esc(generated)}` : ""}. ${esc(ev.methodology || "")}</p>`;
}

export function experimentsView(state) {
  if (state.flags.experimentsLoading && !state.experiments) return experimentsSkeleton();
  if (!state.experiments) {
    return `<div class="view">
      <header class="page-head">
        <div class="page-head-main">
          <p class="eyebrow">Experiments · Online A/B</p>
          <h1 class="page-title">Two rankers, <em>one</em> experiment.</h1>
        </div>
      </header>
      ${sectionError("Could not load the experiment", state.errors.experiments?.message || state.bootError?.message || "The experiment endpoint did not respond.", "refresh-experiments", "Reload experiment", `<button class="btn btn-secondary btn-sm" type="button" data-action="open-settings">${icon("key", 14)} API settings</button>`)}
    </div>`;
  }
  const exp = state.experiments;
  const variants = exp.variants || {};
  const control = variants.control;
  const treatment = variants.treatment;
  const leader = exp.leader_by_positive_rate;
  const stat = control && treatment ? twoProportionTest(control, treatment) : null;
  const significant = Boolean(stat && stat.pValue < 0.05);
  const observation = stat
    ? significant
      ? "The observed difference clears the 95% threshold."
      : "The confidence intervals overlap and the test does not clear the 95% threshold. Treat the leader as descriptive until more events accumulate."
    : "Both variants need events before a two-proportion test can run.";

  const configs = exp.variants_config || {};
  const participation = exp.participation || {};
  const totalLearners = Number(
    participation.total_learners ?? ((control?.users || 0) + (treatment?.users || 0)),
  );
  const participatingLearners = Number(
    participation.participating_learners ?? ((control?.users || 0) + (treatment?.users || 0)),
  );
  const excludedLearners = Number(
    participation.excluded_learners ?? Math.max(0, totalLearners - participatingLearners),
  );
  const excludedReasons = participation.excluded_reasons || {};
  const exclusionParts = [];
  if (Number(excludedReasons.no_feedback) > 0) {
    exclusionParts.push(`${excludedReasons.no_feedback} with 0 feedback events (cold-start)`);
  }
  if (Number(excludedReasons.unassigned_events) > 0) {
    exclusionParts.push(`${excludedReasons.unassigned_events} with unassigned feedback events`);
  }
  const exclusionSummary =
    excludedLearners > 0
      ? `<strong>${excludedLearners} of ${totalLearners} learners excluded.</strong> ${participatingLearners} learners have variant-assigned feedback; excluded: ${esc(exclusionParts.join("; ") || `${excludedLearners} without variant-assigned feedback`)}. Cold-start learners enter the comparison after their first feedback event.`
      : `<strong>All ${totalLearners} learners included.</strong> ${participatingLearners} learners have variant-assigned feedback.`;
  const mixTypes = Array.from(
    new Set([...Object.keys(control?.interaction_types || {}), ...Object.keys(treatment?.interaction_types || {})]),
  ).sort((a, b) => {
    const total = (name) => (Number(control?.interaction_types?.[name]) || 0) + (Number(treatment?.interaction_types?.[name]) || 0);
    return total(b) - total(a);
  });

  return `<div class="view">
    <header class="page-head">
      <div class="page-head-main">
        <p class="eyebrow">Experiments · Online A/B</p>
        <h1 class="page-title">Two rankers, <em>one</em> experiment.</h1>
        <p class="page-sub">A live readout of <strong>${esc(exp.experiment)}</strong>. Learners are assigned deterministically by ID, and the summary updates as feedback arrives. Statistical checks are computed in your browser from the returned counts.</p>
        <div class="head-meta-strip">
          <span class="variant-badge is-${esc(leader || "control")}">${esc(leader || "—")} leads</span>
          <span class="head-meta-item">${icon("clock", 14)} Experiment salt <code class="mono">${esc(exp.experiment)}</code></span>
          <span class="head-meta-item">${icon("users", 14)} ${formatNumber((control?.users || 0) + (treatment?.users || 0))} assigned learners</span>
        </div>
      </div>
      <div class="page-actions">
        <button class="btn btn-primary ${state.flags.experimentsLoading || state.flags.metricsLoading ? "is-loading" : ""}" type="button" data-action="refresh-experiments" ${state.flags.experimentsLoading ? "disabled" : ""}>
          ${icon("refresh", 16)} Refresh data
        </button>
      </div>
    </header>

    <div class="exp-meta-strip">
      <div class="meta-tile"><span class="meta-tile-key">Experiment</span><span class="meta-tile-val mono">${esc(exp.experiment)}</span></div>
      <div class="meta-tile"><span class="meta-tile-key">Assignment</span><span class="meta-tile-val">${esc(titleCase(exp.assignment || "deterministic_sha256"))}</span></div>
      <div class="meta-tile"><span class="meta-tile-key">Treatment share</span><span class="meta-tile-val">${formatPct(exp.treatment_share, 0)} of learners</span></div>
      <div class="meta-tile"><span class="meta-tile-key">Unassigned events</span><span class="meta-tile-val">${formatNumber(exp.unassigned_events || 0)}</span></div>
    </div>

    <div class="variant-grid">
      ${control ? variantCard("control", control, variants, leader) : ""}
      ${treatment ? variantCard("treatment", treatment, variants, leader) : ""}
    </div>

    <div class="insight-banner" style="margin-bottom:16px" aria-label="Learner participation">
      ${icon("users", 16)}
      <div>${exclusionSummary}${Number(exp.unassigned_events || 0) ? ` ${formatNumber(exp.unassigned_events)} unassigned event${Number(exp.unassigned_events) === 1 ? "" : "s"} ignored in variant totals.` : ""}</div>
    </div>

    <div class="experiments-grid">
      <section class="card card-pad" aria-label="Positive feedback rate with confidence intervals">
        <div class="card-head" style="padding:0;margin-bottom:14px">
          <div>
            <h2 class="card-title">Positive rate, with uncertainty</h2>
            <p class="card-sub">Observed rate per variant and 95% Wilson confidence intervals.</p>
          </div>
          <span class="chip">Wilson 95% CI</span>
        </div>
        ${ciComparisonChart(variants)}
      </section>
      <section class="card card-pad" aria-label="Statistical significance">
        <p class="popover-kicker">Two-proportion z-test</p>
        <h2 class="section-title" style="font-size:27px">${significant ? "The signal clears the bar." : "A lean, not yet a verdict."}</h2>
        <p class="card-sub" style="margin-top:5px">Treatment minus control on positive feedback rate.</p>
        <div class="fact-grid" style="margin-top:14px">
          <div class="fact"><span>Observed lift</span><b class="mono">${stat ? `${stat.delta >= 0 ? "+" : ""}${(stat.delta * 100).toFixed(2)} pp` : "—"}</b></div>
          <div class="fact"><span>z-score</span><b class="mono">${stat ? stat.z.toFixed(2) : "—"}</b></div>
          <div class="fact"><span>Two-sided p-value</span><b class="mono">${stat ? formatPValue(stat.pValue) : "—"}</b></div>
          <div class="fact"><span>Decision (α = 0.05)</span><b>${stat ? (significant ? "Significant" : "Not significant") : "Insufficient data"}</b></div>
        </div>
        <div class="insight-banner" style="margin-top:12px">
          ${icon("info", 16)}
          <div><strong>${significant ? "Statistically significant at α = 0.05." : "Not statistically significant at α = 0.05."}</strong> ${esc(observation)} ${esc(exp.note || "Online summaries are descriptive; offline ranking metrics are shown below.")}</div>
        </div>
      </section>
    </div>

    <div class="section-head">
      <div>
        <h2 class="section-title">Ranking models</h2>
        <p class="section-sub">Normalised component weights each variant applies before MMR diversification.</p>
      </div>
    </div>
    <div class="weights-grid">
      ${["control", "treatment"]
        .map((name) => {
          const variant = variants[name];
          if (!variant) return "";
          const cfg = configs[name] || { weights: FALLBACK_VARIANT_WEIGHTS[name] || {}, diversity_lambda: 1, use_knowledge_graph: false };
          const weights = cfg.weights || {};
          const active = COMPONENTS.filter((component) => (Number(weights[component.key]) || 0) > 0.0001);
          return `<section class="card weight-card">
            <div class="weight-card-head">
              <span class="weight-card-name">${esc(name)} weights</span>
              <span class="weight-card-extra">λ ${Number(cfg.diversity_lambda ?? 1).toFixed(2)} · KG ${cfg.use_knowledge_graph ? "on" : "off"}</span>
            </div>
            ${weightsBar(weights)}
            <div class="weight-legend">
              ${active
                .map(
                  (component) => `<span class="legend-chip"><i class="swatch seg-${component.key}"></i>${esc(component.label)} <b class="mono">${Math.round((Number(weights[component.key]) || 0) * 100)}%</b></span>`,
                )
                .join("")}
            </div>
          </section>`;
        })
        .join("")}
    </div>

    <div class="section-head">
      <div>
        <h2 class="section-title">Offline ranking quality</h2>
        <p class="section-sub">Precision@5, Recall@5 and NDCG@5 from the deterministic leave-one-out evaluation served by <code>/api/v1/evaluation</code>.</p>
      </div>
      <div class="section-actions">
        <span class="chip">${icon("target", 12)} treatment · K=5</span>
      </div>
    </div>
    ${offlineEvaluationMarkup(state)}

    <div class="experiments-grid">
      <section class="card" aria-label="Interaction mix">
        <div class="card-head">
          <div>
            <h2 class="card-title">Interaction mix</h2>
            <p class="card-sub">How learners engaged under each ranker, including the share of all events.</p>
          </div>
          <span class="chip">${mixTypes.length} interaction types</span>
        </div>
        <div class="card-body">
          <div class="data-table-wrap">
            <table class="data-table">
              <thead><tr><th>Interaction</th><th class="num">Control</th><th class="num">Treatment</th><th>Treatment share</th></tr></thead>
              <tbody>
                ${
                  mixTypes.length
                    ? mixTypes
                        .map((type) => {
                          const c = Number(control?.interaction_types?.[type]) || 0;
                          const t = Number(treatment?.interaction_types?.[type]) || 0;
                          const share = treatment?.events ? t / treatment.events : 0;
                          const label = INTERACTION_META[type]?.label || titleCase(type);
                          return `<tr>
                            <td><span class="weight-cell-name">${esc(label)}</span></td>
                            <td class="num">${formatNumber(c)}</td>
                            <td class="num">${formatNumber(t)}</td>
                            <td><div class="mix-bar-cell"><div class="mix-bar-track"><span style="width:${Math.max(share > 0 ? 2 : 0, share * 100).toFixed(1)}%"></span></div><span class="mix-pct">${formatPct(share)}</span></div></td>
                          </tr>`;
                        })
                        .join("") +
                      `<tr>
                        <td><strong>All events</strong></td>
                        <td class="num"><strong>${formatNumber(control?.events)}</strong></td>
                        <td class="num"><strong>${formatNumber(treatment?.events)}</strong></td>
                        <td><div class="mix-bar-cell"><div class="mix-bar-track"><span style="width:100%"></span></div><span class="mix-pct">100%</span></div></td>
                      </tr>`
                    : `<tr><td colspan="4" class="muted">No interactions recorded yet.</td></tr>`
                }
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section class="card card-pad" aria-label="Assignment checker">
        <p class="popover-kicker">Deterministic bucket</p>
        <h2 class="card-title" style="font-size:16px;margin-top:3px">Assignment checker</h2>
        <p class="card-sub" style="margin-top:5px">Verify which variant a learner receives without requesting recommendations. Assignment is stable for a given experiment salt.</p>
        <form id="assignmentForm" class="assignment-form mt-12">
          <label class="field">
            <span class="field-label">Learner ID</span>
            <input class="input input-mono" id="assignmentUserId" name="user_id" type="number" min="1" step="1" value="${esc(state.experimentAssignment?.user_id || state.activeUserId || 1)}" required>
          </label>
          <button class="btn btn-secondary" type="submit">Check variant</button>
        </form>
        <div id="assignmentResult">${assignmentResultMarkup(state)}</div>
        <div class="insight-banner mt-12">
          ${icon("layers", 16)}
          <div><strong>${formatPct(exp.treatment_share, 0)} treatment share.</strong> The salt <code class="mono">${esc(exp.experiment)}</code> is hashed with the learner ID, so assignments stay balanced without storing a bucket table.</div>
        </div>
      </section>
    </div>

    <div class="section-head">
      <div>
        <h2 class="section-title">Operational metrics</h2>
        <p class="section-sub">Latency, cache efficiency and traffic mix recorded by the API middleware since the last restart. <span id="metricsSnapshotMeta">${esc(metricsSnapshotLabel(state))}</span>.</p>
      </div>
      <div class="section-actions">
        <button class="btn btn-ghost btn-sm ${state.flags.metricsLoading ? "is-loading" : ""}" type="button" data-action="refresh-metrics" ${state.flags.metricsLoading ? "disabled" : ""}>
          ${icon("refresh", 14)} Refresh metrics
        </button>
      </div>
    </div>
    <div id="metricsSectionMount">${metricsSectionMarkup(state)}</div>
  </div>`;
}

/* ============================================================ API CONSOLE */

const HTTP_REASONS = {
  200: "OK",
  201: "Created",
  204: "No Content",
  400: "Bad Request",
  401: "Unauthorized",
  403: "Forbidden",
  404: "Not Found",
  405: "Method Not Allowed",
  409: "Conflict",
  422: "Unprocessable Entity",
  429: "Too Many Requests",
  500: "Internal Server Error",
  503: "Service Unavailable",
};

function statusText(code) {
  if (!code) return "";
  return HTTP_REASONS[code] || (code >= 500 ? "Server Error" : code >= 400 ? "Client Error" : "Response");
}

export function consoleDescription(state, endpoint) {
  const c = state.console || {};
  const method = c.method || endpoint.method;
  const path = String(c.path ?? "").trim();
  if (method === endpoint.method && path === endpoint.path) return endpoint.description;
  const exact = API_ENDPOINTS.find((entry) => entry.method === method && entry.path === path);
  if (exact) return exact.description;
  return `Custom request — no preset matches ${method} ${path || "(empty path)"}. Path/query fields and examples still follow the ${endpoint.name} preset.`;
}

export function consoleRequestUrl(state, { absolute = false } = {}) {
  const c = state.console || {};
  let path = c.path || "/";
  Object.entries(c.pathParams || {}).forEach(([key, value]) => {
    path = path.replaceAll(`{${key}}`, encodeURIComponent(String(value ?? "").trim()));
  });
  const query = (c.queryRows || [])
    .filter((row) => String(row.key || "").trim())
    .map((row) => `${encodeURIComponent(String(row.key).trim())}=${encodeURIComponent(String(row.value ?? "").trim())}`)
    .join("&");
  const relative = `${path}${query ? `?${query}` : ""}`;
  if (!absolute) return relative;
  return `${window.location.origin}${relative}`;
}

export function parseConsoleBody(state) {
  const c = state.console || {};
  if (c.method === "GET" || c.method === "HEAD") return { body: undefined, error: null };
  const text = String(c.bodyText ?? "").trim();
  if (!text) return { body: undefined, error: null };
  try {
    return { body: JSON.parse(text), error: null };
  } catch (error) {
    return { body: undefined, error: `Request body is not valid JSON: ${error.message}` };
  }
}

export function consoleSnippet(state, tab) {
  const c = state.console || {};
  const method = c.method || "GET";
  const url = consoleRequestUrl(state, { absolute: true });
  const parsed = parseConsoleBody(state);
  const rawBody = method === "GET" || method === "HEAD" ? "" : String(c.bodyText ?? "").trim();
  const bodyJson = parsed.body !== undefined ? JSON.stringify(parsed.body) : rawBody;
  if (tab === "curl") {
    const lines = [`curl -X ${method} '${url}'`];
    if (c.auth) lines.push(`  -H 'X-API-Key: $SKILLFORGE_API_KEY'`);
    lines.push(`  -H 'Accept: application/json'`);
    if (bodyJson) {
      lines.push(`  -H 'Content-Type: application/json'`);
      lines.push(`  -d '${bodyJson.replace(/'/g, "'\\''")}'`);
    }
    return lines.join(" \\\n");
  }
  if (tab === "fetch") {
    const headers = [`"Accept": "application/json"`];
    if (c.auth) headers.push(`"X-API-Key": API_KEY`);
    if (bodyJson) headers.push(`"Content-Type": "application/json"`);
    return `const API_KEY = "YOUR_API_KEY";
const response = await fetch("${url}", {
  method: "${method}",
  headers: {
    ${headers.join(",\n    ")}
  },${bodyJson ? `\n  body: JSON.stringify(${bodyJson}),` : ""}
});
const data = await response.json();
console.log(data);`;
  }
  if (tab === "python") {
    const headers = [`"Accept": "application/json"`];
    if (c.auth) headers.push(`"X-API-Key": os.environ["SKILLFORGE_API_KEY"]`);
    if (bodyJson) headers.push(`"Content-Type": "application/json"`);
    return `import os
import requests

response = requests.${method.toLowerCase()}(
    "${url}",
    headers={${headers.join(", ")}},${bodyJson ? `\n    data=${JSON.stringify(bodyJson)},` : ""}
)
print(response.status_code)
print(response.json())`;
  }
  return rawBody;
}

export function consoleCopyText(state) {
  const c = state.console || {};
  if (!c.tab || c.tab === "body") {
    if (c.responseError) return JSON.stringify(c.responseError.payload || { message: c.responseError.message }, null, 2);
    return JSON.stringify(c.response ?? {}, null, 2);
  }
  return consoleSnippet(state, c.tab);
}

function jsonMarkup(value, depth = 0) {
  const indent = "  ".repeat(depth);
  const next = "  ".repeat(depth + 1);
  if (value === null) return `<span class="tok-null">null</span>`;
  if (typeof value === "string") return `<span class="tok-string">"${esc(value)}"</span>`;
  if (typeof value === "number") return `<span class="tok-number">${esc(value)}</span>`;
  if (typeof value === "boolean") return `<span class="tok-bool">${value}</span>`;
  if (Array.isArray(value)) {
    if (!value.length) return "[]";
    const items = value.map((item) => `${next}${jsonMarkup(item, depth + 1)}`).join(",\n");
    return `[\n${items}\n${indent}]`;
  }
  if (typeof value === "object") {
    const entries = Object.entries(value).filter(([, item]) => item !== undefined);
    if (!entries.length) return "{}";
    const rows = entries
      .map(([key, item]) => `${next}<span class="tok-key">"${esc(key)}"</span>: ${jsonMarkup(item, depth + 1)}`)
      .join(",\n");
    return `{\n${rows}\n${indent}}`;
  }
  return `<span class="tok-null">${esc(String(value))}</span>`;
}

function shortId(value) {
  const text = String(value || "");
  if (!text) return "—";
  return text.length > 12 ? `${text.slice(0, 12)}…` : text;
}

export function consoleHistoryMarkup(state) {
  const history = state.console?.history || [];
  if (!history.length) return "";
  return `<section class="card console-history" aria-label="Recent API requests">
    <div class="endpoint-card-head">
      <h2 class="endpoint-card-title">Recent requests</h2>
      <p class="endpoint-card-sub">Click a request to replay it.</p>
    </div>
    <div style="padding:8px">
      <div class="history-list">
        ${history
          .slice(0, 6)
          .map((entry, index) => `<button class="history-item" type="button" data-action="replay-history" data-index="${index}" title="${esc(entry.rel)}">
            <span class="method-badge method-${esc(entry.method)}">${esc(entry.method)}</span>
            <span class="history-item-path">${esc(entry.rel)}</span>
            <span class="status-pill ${entry.ok ? "is-ok" : "is-bad"}" style="padding:2px 6px;font-size:9px">${esc(entry.status || "ERR")}</span>
            <span class="history-item-meta">${formatMs(entry.ms, 0)}</span>
          </button>`)
          .join("")}
      </div>
    </div>
  </section>`;
}

function consoleResponseMarkup(state) {
  const c = state.console;
  if (c.loading) {
    return `<section class="card response-card" aria-busy="true">
      <div class="response-head"><div class="response-head-left"><h2 class="response-head-title">Response</h2><span class="status-pill is-neutral">Sending request…</span></div></div>
      <div class="card-pad">
        <div class="skeleton sk-line" style="width:32%;margin-bottom:12px"></div>
        <div class="skeleton sk-line" style="width:88%;margin-bottom:10px"></div>
        <div class="skeleton sk-line" style="width:72%;margin-bottom:10px"></div>
        <div class="skeleton sk-line" style="width:54%"></div>
      </div>
    </section>`;
  }
  const error = c.responseError;
  const hasResponse = c.response !== null && c.response !== undefined;
  if (!error && !hasResponse) {
    return `<section class="card response-card">
      <div class="response-head"><div class="response-head-left"><h2 class="response-head-title">Response</h2><span class="status-pill is-neutral">Waiting for a request</span></div></div>
      <div class="response-empty">
        ${icon("send", 26)}
        <p style="margin:0">Choose an endpoint, adjust parameters if needed, then press <strong>Send request</strong>.</p>
      </div>
    </section>`;
  }

  const status = error ? error.status : c.responseMeta?.status;
  const ok = status >= 200 && status < 300;
  const meta = error?.meta || c.responseMeta || {};
  const tabs = [
    ["body", "Response"],
    ["curl", "cURL"],
    ["fetch", "JavaScript"],
    ["python", "Python"],
  ];
  const activeTab = c.tab || "body";
  let contentMarkup;
  if (activeTab === "body") {
    const payload = error
      ? error.payload || {
          error: {
            code: error.code || "request_failed",
            message: error.message,
            request_id: error.requestId || meta.requestId || null,
          },
        }
      : c.response;
    contentMarkup = `<pre class="code-block" tabindex="0" aria-label="Response JSON">${jsonMarkup(payload)}</pre>`;
  } else {
    contentMarkup = `<pre class="code-block" tabindex="0" aria-label="${esc(activeTab)} snippet">${esc(consoleSnippet(state, activeTab))}</pre>`;
  }
  const statusLabel = status ? `${status} ${statusText(status)}` : "Network error";
  const legacyServerMs =
    meta.processMs != null && meta.processMs !== "" && Number.isFinite(Number(meta.processMs))
      ? Number(meta.processMs)
      : null;
  const serverMs =
    meta.serverMs != null && Number.isFinite(Number(meta.serverMs))
      ? Number(meta.serverMs)
      : legacyServerMs;
  const roundTripMs = meta.ms != null && Number.isFinite(Number(meta.ms)) ? Number(meta.ms) : null;
  const overheadMs =
    serverMs != null && roundTripMs != null ? Math.max(0, roundTripMs - serverMs) : null;

  return `<section class="card response-card" aria-label="API response">
    <div class="response-head">
      <div class="response-head-left">
        <h2 class="response-head-title">Response</h2>
        <span class="status-pill ${ok ? "is-ok" : "is-bad"}">${esc(statusLabel)}</span>
        <span class="chip ${ok ? "" : "is-red"}">${esc(c.method)} ${esc(consoleRequestUrl(state))}</span>
      </div>
      <button class="btn btn-ghost btn-sm" type="button" data-action="console-copy">${icon("copy", 14)} Copy</button>
    </div>
    <div class="response-meta">
      <span>Status <b>${esc(status || "—")}</b></span>
      <span title="Server-side processing time from Server-Timing / X-Process-Time-Ms">Server <b>${serverMs != null ? formatMs(serverMs) : "—"}</b></span>
      <span title="Browser round-trip time including connection setup and request queueing">Round-trip <b>${roundTripMs != null ? formatMs(roundTripMs, 0) : "—"}</b></span>
      <span title="Difference between round-trip and server processing: connection, queueing and transfer">Overhead <b>${overheadMs != null ? formatMs(overheadMs, 0) : "—"}</b></span>
      <span title="${esc(meta.requestId || "")}">Request ID <b>${esc(shortId(meta.requestId))}</b></span>
      <span title="${esc(meta.traceId || "")}">Trace ID <b>${esc(shortId(meta.traceId))}</b></span>
    </div>
    <div class="response-body">
      <div class="tab-bar" role="tablist" aria-label="Response view">
        ${tabs
          .map(
            ([key, label]) => `<button class="tab-btn ${activeTab === key ? "is-active" : ""}" type="button" role="tab" aria-selected="${activeTab === key}" data-action="console-tab" data-tab="${key}">${esc(label)}</button>`,
          )
          .join("")}
      </div>
      <div class="response-pane">${contentMarkup}</div>
    </div>
  </section>`;
}

export function playgroundView(state) {
  const c = state.console;
  if (!c) {
    return `<div class="view" aria-busy="true">
      <div class="skeleton sk-title" style="height:52px;margin-bottom:12px"></div>
      <div class="skeleton" style="height:420px;border-radius:18px"></div>
    </div>`;
  }
  const endpoint = API_ENDPOINTS.find((entry) => entry.id === c.endpointId) || API_ENDPOINTS[0];
  const pathParamEntries = Object.entries(c.pathParams || {});
  const queryRows = c.queryRows || [];
  const parsed = parseConsoleBody(state);
  const showBody = c.method !== "GET" || String(c.bodyText || "").trim().length > 0;
  const url = consoleRequestUrl(state, { absolute: true });

  return `<div class="view">
    <header class="page-head">
      <div class="page-head-main">
        <p class="eyebrow">API console · ${API_ENDPOINTS.length} routes</p>
        <h1 class="page-title">Ask the API <em>directly</em>.</h1>
        <p class="page-sub">Compose real requests against this server — public compatibility routes and keyed <code>/api/v1/*</code> endpoints. Responses include the same request and trace IDs written to the server logs.</p>
        <div class="head-meta-strip">
          <span class="head-meta-item">${icon("key", 14)} Keyed routes use <code class="mono">X-API-Key</code> from connection settings</span>
          <span class="head-meta-item">${icon("terminal", 14)} Generated snippets for cURL, JavaScript and Python</span>
        </div>
      </div>
      <div class="page-actions">
        <a class="btn btn-secondary" href="/docs" target="_blank" rel="noopener">${icon("code", 16)} Swagger docs ${icon("arrowUpRight", 13)}</a>
        <button class="btn btn-secondary" type="button" data-action="console-reset">${icon("refresh", 16)} Reset endpoint</button>
      </div>
    </header>

    <div class="console-layout">
      <div class="console-side">
        <section class="card endpoint-card" aria-label="API endpoints">
          <div class="endpoint-card-head">
            <h2 class="endpoint-card-title">Endpoints</h2>
            <p class="endpoint-card-sub">${API_ENDPOINTS.length} routes · public + keyed</p>
          </div>
          <div class="endpoint-scroll">
            ${API_GROUPS.map((group) => {
              const entries = API_ENDPOINTS.filter((entry) => entry.group === group);
              if (!entries.length) return "";
              return `<p class="endpoint-group-label">${esc(group)}</p>
                ${entries
                  .map(
                    (entry) => `<button class="endpoint-btn ${entry.id === c.endpointId ? "is-active" : ""}" type="button" data-action="console-select" data-endpoint="${entry.id}">
                      <span class="method-badge method-${entry.method}">${entry.method}</span>
                      <span class="endpoint-btn-name">${esc(entry.name)}</span>
                    </button>`,
                  )
                  .join("")}`;
            }).join("")}
          </div>
        </section>
        ${consoleHistoryMarkup(state)}
      </div>

      <div class="console-main">
        <section class="card request-card" aria-label="Request builder">
          <div class="request-line">
            <select class="select" id="consoleMethod" aria-label="HTTP method">
              ${["GET", "POST"]
                .map((method) => `<option value="${method}" ${c.method === method ? "selected" : ""}>${method}</option>`)
                .join("")}
            </select>
            <input class="input" id="consolePathInput" type="text" value="${esc(c.path)}" aria-label="Request path" spellcheck="false" autocomplete="off">
            <button class="btn btn-primary" type="button" data-action="console-send" ${c.loading ? "disabled" : ""}>
              ${icon(c.loading ? "refresh" : "send", 15)} ${c.loading ? "Sending…" : "Send request"}
            </button>
          </div>
          <p class="request-desc" id="consoleDescription">${esc(consoleDescription(state, endpoint))}</p>

          ${
            pathParamEntries.length
              ? `<div class="request-section">
                  <div class="request-section-head"><p class="request-section-title">Path parameters</p></div>
                  ${pathParamEntries
                    .map(
                      ([key, value]) => `<div class="param-row">
                        <label for="path-param-${esc(key)}">{${esc(key)}}</label>
                        <input class="input" id="path-param-${esc(key)}" type="text" value="${esc(value)}" data-console-path-param="${esc(key)}" spellcheck="false" autocomplete="off">
                      </div>`,
                    )
                    .join("")}
                </div>`
              : ""
          }

          <div class="request-section">
            <div class="request-section-head">
              <p class="request-section-title">Query parameters</p>
              <button class="link-btn" type="button" data-action="console-add-query">${icon("plus", 13)} Add parameter</button>
            </div>
            ${
              queryRows.length
                ? queryRows
                    .map(
                      (row, index) => `<div class="param-row">
                        <input class="input" type="text" value="${esc(row.key)}" placeholder="key" aria-label="Query parameter name ${index + 1}" data-console-query-key="${index}" spellcheck="false" autocomplete="off">
                        <span class="muted">=</span>
                        <input class="input" type="text" value="${esc(row.value)}" placeholder="value" aria-label="Query parameter value ${index + 1}" data-console-query-value="${index}" spellcheck="false" autocomplete="off">
                        <button class="icon-btn icon-btn-sm" type="button" data-action="console-remove-query" data-index="${index}" aria-label="Remove query parameter" title="Remove parameter">${icon("x", 14)}</button>
                      </div>`,
                    )
                    .join("")
                : `<p class="field-hint">No query parameters for this route. Add one if you want to experiment.</p>`
            }
          </div>

          ${
            showBody
              ? `<div class="request-section">
                  <div class="request-section-head">
                    <p class="request-section-title">JSON body</p>
                    <button class="link-btn" type="button" data-action="console-format-json">${icon("code", 13)} Format JSON</button>
                  </div>
                  <textarea class="textarea body-editor" id="consoleBodyInput" spellcheck="false" autocomplete="off" aria-label="Request JSON body">${esc(c.bodyText || "")}</textarea>
                  <p class="json-error" id="consoleJsonError" role="alert">${parsed.error ? esc(parsed.error) : ""}</p>
                </div>`
              : ""
          }

          <div class="request-foot">
            <span class="request-auth-note">${icon(c.auth ? "key" : "info", 13)} ${c.auth ? "Sends X-API-Key from connection settings" : "Public compatibility route — no API key required"}</span>
            <span class="request-auth-note mono truncate" id="consoleUrlPreview" title="${esc(url)}">${esc(url)}</span>
          </div>
        </section>

        ${consoleResponseMarkup(state)}
      </div>
    </div>
  </div>`;
}

/* ================================================================== DRAWER */

const DRAWER_FEEDBACK = [
  { type: "like", icon: "thumbsUp", negative: false },
  { type: "bookmark", icon: "bookmark", negative: false },
  { type: "enroll", icon: "play", negative: false },
  { type: "complete", icon: "circleCheck", negative: false },
  { type: "dislike", icon: "thumbsDown", negative: true },
  { type: "skip", icon: "skipForward", negative: true },
];

export function drawerMarkup(state) {
  const drawer = state.drawer;
  if (!drawer?.item) return "";
  const item = drawer.item;
  const id = item.item_id;
  const hasRec = item.component_scores && item.score != null;
  const variant = state.recs?.variant || state.profile?.assigned_variant || "control";
  const weights = weightsForVariant(state, variant);
  const cat = categoryMeta(item.category);
  const skills = Array.from(new Set([...(item.skills || []), ...(item.matched_skills || [])]));
  const matched = new Set(item.matched_skills || []);
  const latestSummary = recordedSummary(state, id);
  const rateEntry = feedbackEntry(state, id, "rate");
  const ratedValue = rateEntry ? Math.round(Number(rateEntry.value) || 0) : 0;
  const scoreMath = hasRec ? scoreReconciliation(item, weights) : null;

  return `<div class="cover drawer-cover ${categoryClass(item.category)}">
      ${coverArt(item.category)}
      <div class="drawer-cover-bar">
        <span class="cat-badge">${esc(item.category)}</span>
        <button class="icon-btn icon-btn-sm drawer-close" type="button" data-action="close-drawer" aria-label="Close details">${icon("x", 16)}</button>
      </div>
    </div>
    <div class="drawer-body">
      <div class="drawer-top">
        <div style="min-width:0">
          <p class="popover-kicker">${hasRec ? `Recommended · rank ${esc(item.rank ?? "—")}` : "Catalogue resource"}</p>
          <h2 class="drawer-title" id="drawerTitle">${esc(item.title)}</h2>
          <div class="meta-items">
            <span>${esc(item.provider || "SkillForge")}</span>
            <span>${esc(item.difficulty || "all levels")}</span>
            ${item.duration_minutes ? `<span>${formatDuration(item.duration_minutes)}</span>` : ""}
            ${item.rating ? `<span>${icon("starFilled", 12)} ${Number(item.rating).toFixed(1)}${item.rating_count ? ` (${formatNumber(item.rating_count)})` : ""}</span>` : ""}
          </div>
        </div>
        ${
          hasRec
            ? `<div class="drawer-score"><b>${formatScore(item.score)}</b><span>/100 match</span></div>`
            : ""
        }
      </div>

      <div class="drawer-skills">
        ${skills
          .map((skill) => `<span class="skill-chip ${matched.has(skill) ? "is-accent" : ""}">${matched.has(skill) ? `${icon("check", 11)} ` : ""}${esc(skill)}</span>`)
          .join("")}
        ${(item.tags || []).map((tag) => `<span class="skill-chip is-more">#${esc(tag)}</span>`).join("")}
      </div>

      ${
        item.reasons?.length
          ? `<div class="drawer-section">
              <div class="drawer-section-head"><h3 class="drawer-section-title">Why it surfaced</h3></div>
              <ul class="reasons-list">${pickReasons(item.reasons, 5)}</ul>
            </div>`
          : ""
      }

      <div class="drawer-section">
        <div class="drawer-section-head">
          <h3 class="drawer-section-title">Score composition</h3>
          ${hasRec ? `<span class="variant-badge is-${esc(variant)}">${esc(variant)} ranker</span>` : ""}
        </div>
        ${
          hasRec
            ? `<div class="breakdown-box">
                ${compositionBar(item, weights, "Score composition")}
                <div class="contrib-list" style="margin-top:12px">${contributionRows(item, weights)}</div>
                <div class="score-reconcile">
                  <div><span>Weighted component score</span><span class="mono">${scoreMath.weighted.toFixed(3)}</span></div>
                  ${
                    scoreMath.hasPenalty
                      ? `<div><span>Negative-feedback penalty</span><span class="mono">−${scoreMath.penalty.toFixed(3)}</span></div>`
                      : ""
                  }
                  <div class="is-total"><span>Final match score</span><span class="mono">${scoreMath.score.toFixed(3)} · ${formatScore(scoreMath.score)}/100</span></div>
                </div>
                <p class="breakdown-note">Contribution = normalised component signal × ${esc(variant)} weight.${
                  scoreMath.hasPenalty
                    ? " The final score subtracts a penalty when a resource is disliked or overlaps skills you rated negatively."
                    : " No negative-feedback penalty applies to this resource."
                }</p>
              </div>`
            : `<p class="drawer-empty-note">This resource is not in the current recommendation set, so it has no personalised score breakdown. Open Discover or refresh picks to see ranked resources.</p>`
        }
      </div>

      <div class="drawer-section">
        <div class="drawer-section-head">
          <h3 class="drawer-section-title">Your feedback</h3>
          <span class="field-hint">Updates picks instantly</span>
        </div>
        <div class="feedback-grid">
          ${DRAWER_FEEDBACK.map((entry) => {
            const recorded = isRecorded(state, id, entry.type);
            const meta = INTERACTION_META[entry.type];
            const label = recorded ? meta.label : meta.verb;
            return `<button class="btn feedback-btn ${recorded ? "is-recorded" : ""} ${recorded && entry.negative ? "negative" : ""}" type="button"
              data-action="drawer-feedback" data-item-id="${id}" data-type="${entry.type}" ${recorded ? "disabled" : ""}>
              ${icon(recorded ? "check" : entry.icon, 15)} ${esc(label)}
            </button>`;
          }).join("")}
        </div>
        <div class="rating-box">
          <span class="rating-label">${ratedValue ? `Your rating · ${ratedValue}/5` : "Rate this resource"}</span>
          <div class="rating-stars" role="group" aria-label="Rate this resource from 1 to 5 stars">
            ${[1, 2, 3, 4, 5]
              .map(
                (star) => `<button class="star-btn ${star <= ratedValue ? "is-on" : ""}" type="button" data-action="drawer-rate" data-item-id="${id}" data-rating="${star}" aria-label="${star} star${star > 1 ? "s" : ""}" ${rateEntry ? "disabled" : ""}>
                  ${icon(star <= ratedValue ? "starFilled" : "star", 17)}
                </button>`,
              )
              .join("")}
          </div>
        </div>
        ${
          latestSummary
            ? `<p class="recorded-note">${icon("circleCheck", 15)} Recorded: ${esc(latestSummary)}. Future picks and profile signals are refreshed automatically.</p>`
            : ""
        }
      </div>

      <div class="drawer-section">
        <div class="drawer-section-head"><h3 class="drawer-section-title">Resource facts</h3></div>
        <div class="fact-grid">
          <div class="fact"><span>Item ID</span><b class="mono">#${esc(id)}</b></div>
          <div class="fact"><span>Category</span><b>${esc(cat.name)}</b></div>
          <div class="fact"><span>Provider</span><b>${esc(item.provider || "—")}</b></div>
          <div class="fact"><span>Difficulty</span><b>${esc(titleCase(item.difficulty || "—"))}</b></div>
          <div class="fact"><span>Duration</span><b>${item.duration_minutes ? formatDuration(item.duration_minutes) : "—"}</b></div>
          <div class="fact"><span>Popularity</span><b>${item.popularity != null ? `${Math.round(Number(item.popularity) * 100)}%` : "—"}</b></div>
          <div class="fact"><span>Rating</span><b>${item.rating != null ? `${Number(item.rating).toFixed(1)} / 5` : "—"}</b></div>
          <div class="fact"><span>Rating count</span><b>${item.rating_count != null ? formatNumber(item.rating_count) : "—"}</b></div>
        </div>
      </div>

      <div class="drawer-section">
        <div class="drawer-section-head">
          <h3 class="drawer-section-title">Similar resources</h3>
          ${drawer.similar?.cache_hit != null ? `<span class="chip">${drawer.similar.cache_hit ? "Cache hit" : "Fresh"}</span>` : ""}
        </div>
        ${
          drawer.similarLoading
            ? `<div class="sk-stack">${Array.from({ length: 3 }, () => '<div class="skeleton" style="height:64px;border-radius:11px"></div>').join("")}</div>`
            : drawer.similarError
              ? `<div class="insight-banner">${icon("alertTriangle", 16)}<div>${esc(drawer.similarError)} <button class="link-btn" type="button" data-action="drawer-retry-similar">Retry</button></div></div>`
              : drawer.similar?.similar_items?.length
                ? `<div class="similar-list">${drawer.similar.similar_items
                    .slice(0, 4)
                    .map(
                      (similar) => `<button class="similar-item ${categoryClass(similar.category)}" type="button" data-action="open-item" data-item-id="${similar.item_id}">
                        <span class="cover similar-cover">${coverArt(similar.category)}</span>
                        <span class="similar-copy">
                          <span class="similar-title">${esc(similar.title)}</span>
                          <span class="similar-meta">${esc(similar.category)} · ${esc(similar.difficulty)} · ${esc(similar.provider)}${similar.shared_skills?.length ? ` · shares ${esc(similar.shared_skills.join(", "))}` : ""}</span>
                        </span>
                        <span class="similar-score">${Math.round(Number(similar.score) * 100)}</span>
                      </button>`,
                    )
                    .join("")}</div>`
                : `<p class="drawer-empty-note">No similar resources were returned for this item.</p>`
        }
      </div>
    </div>`;
}

/* ============================================================== ONBOARDING */

const LEVEL_COPY = {
  beginner: "New to the topic",
  intermediate: "Comfortable with basics",
  advanced: "Going deep",
};

function onboardingStepIndicator(step) {
  const steps = ["Profile", "Goals", "Review"];
  return steps
    .map(
      (label, index) => `${index > 0 ? '<span class="onboarding-step-sep"></span>' : ""}
        <span class="onboarding-step ${step === index + 1 ? "is-active" : ""} ${step > index + 1 ? "is-done" : ""}">
          <i>${step > index + 1 ? icon("check", 11) : index + 1}</i>${esc(label)}
        </span>`,
    )
    .join("");
}

export function onboardingMarkup(state) {
  const ob = state.onboarding || { step: 1, data: {}, error: null, submitting: false };
  const data = ob.data || {};
  const step = ob.step || 1;
  const skills = state.graph?.nodes || [];
  const canSubmit = !ob.submitting;

  let body = "";
  if (step === 1) {
    body = `<h2 class="onboarding-title" id="onboardingTitle">Who's learning?</h2>
      <p class="onboarding-sub">Set up a real learner profile. These details become the goals and level the cold-start ranker uses before any feedback exists.</p>
      <div class="form-grid">
        <label class="field">
          <span class="field-label">Full name</span>
          <input class="input" type="text" data-onboard-field="name" value="${esc(data.name || "")}" placeholder="Jordan Rivera" autocomplete="name" maxlength="120">
        </label>
        <label class="field">
          <span class="field-label">Email</span>
          <input class="input" type="email" data-onboard-field="email" value="${esc(data.email || "")}" placeholder="jordan.rivera@example.com" autocomplete="email" maxlength="255">
        </label>
        <label class="field span-2">
          <span class="field-label">Desired role <span class="muted">(optional)</span></span>
          <input class="input" type="text" data-onboard-field="desired_role" value="${esc(data.desired_role || "")}" placeholder="e.g. Data Analyst, ML Engineer, Backend Developer" maxlength="120">
        </label>
      </div>
      <div class="request-section">
        <p class="request-section-title" style="margin-bottom:8px">Experience level</p>
        <div class="level-options" role="group" aria-label="Experience level">
          ${Object.entries(LEVEL_COPY)
            .map(
              ([level, copy]) => `<button class="level-option ${data.experience_level === level ? "is-selected" : ""}" type="button" data-action="onboard-level" data-level="${level}" aria-pressed="${data.experience_level === level}">
                <b>${titleCase(level)}</b><span>${esc(copy)}</span>
              </button>`,
            )
            .join("")}
        </div>
      </div>`;
  } else if (step === 2) {
    body = `<h2 class="onboarding-title" id="onboardingTitle">What do you want to learn?</h2>
      <p class="onboarding-sub">Pick the categories and skills you are aiming for. Selections become <code>preferred_categories</code> and <code>desired_skills</code> on the learner profile.</p>
      <div class="request-section" style="margin-top:0">
        <div class="request-section-head">
          <p class="request-section-title">Preferred categories</p>
          <span class="field-hint">${(data.preferred_categories || []).length} selected</span>
        </div>
        <div class="chip-selector" role="group" aria-label="Preferred categories">
          ${CATEGORIES.map((category) => {
            const selected = (data.preferred_categories || []).includes(category.name);
            return `<button class="select-chip ${selected ? "is-selected" : ""}" type="button" data-action="onboard-toggle-category" data-category="${esc(category.name)}" aria-pressed="${selected}">
              ${selected ? icon("check", 13) : ""}${esc(category.name)}
            </button>`;
          }).join("")}
        </div>
      </div>
      <div class="request-section">
        <div class="request-section-head">
          <p class="request-section-title">Desired skills</p>
          <span class="field-hint">${(data.desired_skills || []).length} selected</span>
        </div>
        <div class="chip-selector" role="group" aria-label="Desired skills">
          ${
            skills.length
              ? skills
                  .map((skill) => {
                    const selected = (data.desired_skills || []).includes(skill.slug);
                    return `<button class="select-chip ${selected ? "is-selected" : ""}" type="button" data-action="onboard-toggle-skill" data-skill="${esc(skill.slug)}" aria-pressed="${selected}">
                      ${selected ? icon("check", 13) : ""}${esc(skill.name)}
                    </button>`;
                  })
                  .join("")
              : `<p class="field-hint">Skills could not be loaded. Choose a category above and continue.</p>`
          }
        </div>
        <p class="onboarding-selection-note">At least one category or skill helps the cold-start model rank the catalogue. You can refine goals later through feedback and the API.</p>
      </div>`;
  } else {
    const level = data.experience_level || "beginner";
    const cats = data.preferred_categories || [];
    const chosenSkills = (data.desired_skills || [])
      .map((slug) => skills.find((skill) => skill.slug === slug)?.name || skillLabel(slug))
      .join(", ");
    body = `<h2 class="onboarding-title" id="onboardingTitle">Ready to forge a path?</h2>
      <p class="onboarding-sub">This creates a real learner through <code>POST /api/v1/users</code>, then switches the workspace to their cold-start recommendations.</p>
      <div class="onboarding-review">
        <div class="review-row"><span>Name</span><b>${esc(data.name || "—")}</b></div>
        <div class="review-row"><span>Email</span><b>${esc(data.email || "—")}</b></div>
        <div class="review-row"><span>Experience</span><b>${esc(titleCase(level))}</b></div>
        <div class="review-row"><span>Desired role</span><b>${esc(data.desired_role || "Not specified")}</b></div>
        <div class="review-row"><span>Categories</span><b>${esc(cats.length ? cats.join(", ") : "No preference")}</b></div>
        <div class="review-row"><span>Desired skills</span><b>${esc(chosenSkills || "Open exploration")}</b></div>
      </div>
      <div class="insight-banner" style="margin-top:13px">
        ${icon("info", 16)}
        <div><strong>What happens next.</strong> Each selected skill is saved as an onboarding interest signal, the learner is assigned to an A/B variant, and Discover loads a fresh cold-start set of picks.</div>
      </div>`;
  }

  return `<div class="onboarding-shell">
    <div class="onboarding-head">
      <span class="onboarding-brand"><span style="display:inline-flex">${logoMark(24)}</span> SkillForge · New learner</span>
      <button class="icon-btn icon-btn-sm" type="button" data-action="onboarding-close" aria-label="Close onboarding">${icon("x", 16)}</button>
    </div>
    <div class="onboarding-steps">${onboardingStepIndicator(step)}</div>
    <form id="onboardingForm" novalidate>
      <div class="onboarding-body">
        ${body}
        ${ob.error ? `<p class="onboarding-error" role="alert">${esc(ob.error)}</p>` : ""}
      </div>
      <div class="onboarding-foot">
        ${step > 1 ? `<button class="btn btn-ghost" type="button" data-action="onboarding-back" ${ob.submitting ? "disabled" : ""}>${icon("arrowLeft", 15)} Back</button>` : "<span></span>"}
        ${
          step < 3
            ? `<button class="btn btn-primary" type="submit" ${!canSubmit ? "disabled" : ""}>Continue ${icon("arrowRight", 15)}</button>`
            : `<button class="btn btn-primary" type="submit" ${!canSubmit ? "disabled" : ""}>${icon(ob.submitting ? "refresh" : "check", 15)} ${ob.submitting ? "Creating learner…" : "Create learner & view picks"}</button>`
        }
      </div>
    </form>
  </div>`;
}

/* =========================================================== LEARNER OPTIONS */

export function learnerOptionsMarkup(state, query = "") {
  const needle = String(query || "").trim().toLowerCase();
  const users = (state.users || []).filter((user) => {
    if (!needle) return true;
    return [user.name, user.email, user.role, user.desired_role, `#${user.id}`, String(user.id)]
      .join(" ")
      .toLowerCase()
      .includes(needle);
  });
  if (!users.length) {
    return `<div class="learner-empty">No learners match “${esc(query)}”.<br>Try a name, role or learner ID.</div>`;
  }
  return users
    .map(
      (user) => `<button class="learner-option ${user.id === state.activeUserId ? "is-active" : ""}" type="button" role="option" aria-selected="${user.id === state.activeUserId}" data-action="select-user" data-user-id="${user.id}">
        <span class="avatar avatar-sm ${user.id === state.activeUserId ? "" : "avatar-soft"}">${esc(initials(user.name))}</span>
        <span class="learner-option-copy">
          <span class="learner-option-name">${esc(user.name)}</span>
          <span class="learner-option-meta">#${user.id} · ${esc(user.desired_role || titleCase(user.experience_level || "learner"))} · ${esc(user.role)}</span>
        </span>
        ${user.id === state.activeUserId ? `<span class="learner-option-check">${icon("check", 16)}</span>` : ""}
      </button>`,
    )
    .join("");
}

