"use strict";

const $ = (id) => document.getElementById(id);
const storageKey = "onul-clinic.saved-articles.v1";
const batchSize = 3;
const maxSaved = 200;
const refreshInterval = 15 * 60 * 1000;
const kstDate = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric", weekday: "long",
});
const kstTime = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

let digest = { articles: [], tips: [], channels: [] };
let activeTopic = "";
let activeProcedure = "";
let articleLimit = batchSize;
let tipIndex = 0;
let saved = readSaved();
let loading = false;
let lastAttempt = 0;

function element(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value != null) node.textContent = value;
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

function safeUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

function external(value, title, className = "") {
  const href = safeUrl(value);
  const link = element(href ? "a" : "span", className, title);
  if (href) {
    link.href = href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  }
  return link;
}

function sourceLink(value, title) {
  const link = external(value, title, "source-link");
  if (link.href) link.append(icon("external"));
  return link;
}

function parseDate(value) {
  if (!value) return null;
  const result = new Date(value);
  return Number.isFinite(result.valueOf()) ? result : null;
}

function timeNode(value) {
  let label = "";
  // Preserve the actual precision of PubMed publication dates.
  if (/^\d{4}(-\d{2}){0,2}$/.test(value)) {
    label = value.split("-").join(".");
  } else {
    const date = parseDate(value);
    if (date) label = new Intl.DateTimeFormat("sv-SE", {timeZone: "Asia/Seoul"}).format(date).replaceAll("-", ".");
  }
  const node = element("time", "", label);
  if (label) node.dateTime = value;
  return node;
}

function readSaved() {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey) || "[]");
    if (!Array.isArray(value)) return [];
    const records = value.filter((a) => a && typeof a.id === "string" && typeof a.title === "string" && safeUrl(a.url)).slice(0, maxSaved);
    for (const article of records) {
      if (/^\d+$/.test(article.id) && article.url === "https://pubmed.ncbi.nlm.nih.gov/" + article.id + "/") {
        article.url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=" + article.id + "&rettype=abstract&retmode=text";
      }
    }
    return records;
  } catch {
    return [];
  }
}

function isSaved(id) {
  return saved.some((item) => item.id === id);
}

function updateSavedCount() {
  $("saved-count").textContent = saved.length;
  $("saved-count").hidden = saved.length === 0;
}

function styleBookmark(button, article) {
  const selected = isSaved(article.id);
  button.setAttribute("aria-pressed", String(selected));
  const name = koreanHeadline(article);
  const action = selected ? "보관함에서 삭제" : "보관함에 저장";
  button.title = action;
  button.setAttribute("aria-label", name + " " + action);
}

function koreanHeadline(article) {
  return article.title_ko || (/[가-힣]/.test(article.title) ? article.title : (article.topic || "임상") + " 관련 연구");
}

function toggleBookmark(article) {
  const removing = isSaved(article.id);
  if (!removing && saved.length >= maxSaved) {
    $("announcement").textContent = "보관함에 200편을 저장했습니다. 문헌을 삭제한 뒤 추가해 주세요.";
    window.alert($("announcement").textContent);
    return;
  }
  const next = removing ? saved.filter((item) => item.id !== article.id) : [article, ...saved];
  try {
    localStorage.setItem(storageKey, JSON.stringify(next));
  } catch {
    window.alert("이 브라우저에서 보관함을 저장할 수 없습니다. 브라우저의 저장 공간 설정을 확인해 주세요.");
    return;
  }
  saved = next;
  updateSavedCount();
  for (const button of document.querySelectorAll(".save-button")) {
    if (button.dataset.id === article.id) styleBookmark(button, article);
  }
  $("announcement").textContent = removing ? "보관함에서 삭제했습니다." : "보관함에 저장했습니다.";
  if ($("library").open) {
    const before = [...$("library-list").querySelectorAll(".save-button")];
    const index = before.indexOf(document.activeElement);
    renderLibrary();
    const buttons = $("library-list").querySelectorAll(".save-button");
    (buttons[Math.min(Math.max(index, 0), buttons.length - 1)] || $("close-library")).focus();
  }
}

function articleCard(article) {
  const card = element("article", "article");
  card.dataset.paper = article.id;
  const kicker = element("div", "article-kicker");
  if (article.procedure_group || article.topic) kicker.append(element("span", "topic", article.procedure_group || article.topic));
  if (article.study_type) kicker.append(element("span", "study-type", article.study_type));
  if (article.title_type === "자동번역") kicker.append(element("span", "translation-label", "제목 자동번역"));

  const save = element("button", "icon-button save-button");
  save.type = "button";
  save.dataset.id = article.id;
  styleBookmark(save, article);
  save.append(icon("bookmark"));
  save.addEventListener("click", () => toggleBookmark(article));

  const title = element("h3");
  title.append(external(article.url, koreanHeadline(article)));
  card.append(kicker, save, title);
  const metadata = element("div", "meta article-meta");
  metadata.append(element("span", "", "펍메드 수록"));
  if (article.published) metadata.append(timeNode(article.published));
  card.append(metadata);
  const evidence = Array.isArray(article.evidence) ? article.evidence.filter((row) => row?.label && row.text) : [];
  if (evidence.length) {
    const notes = element("div", "article-evidence");
    const findings = element("dl");
    for (const row of evidence) {
      findings.append(element("dt", "", row.label), element("dd", "", row.text));
    }
    notes.append(element("strong", "note-type", article.note_type || "초록 요약"), findings);
    card.append(notes);
  } else if (article.reading_note) {
    const note = element("p", "article-note");
    note.append(element("strong", "note-type", article.note_type || "읽을 때 확인할 점"), document.createTextNode(" " + article.reading_note));
    card.append(note);
  }
  const links = element("div", "article-links");
  links.append(sourceLink(article.url, "영문 초록·서지 보기"));
  card.append(links);
  if (article.title && article.title !== koreanHeadline(article)) {
    const original = element("details", "article-original");
    original.append(element("summary", "", "영문 원제 보기"));
    const originalTitle = element("p", "original-title", article.title);
    originalTitle.lang = "en";
    original.append(originalTitle);
    if (article.journal) original.append(element("p", "original-journal", "게재 학술지 · " + article.journal));
    card.append(original);
  }
  return card;
}

function renderLibrary() {
  const list = $("library-list");
  const current = new Map(digest.articles.map((a) => [a.id, a]));
  list.replaceChildren(...saved.map((a) => articleCard(current.get(a.id) || a)));
  if (!saved.length) list.append(element("p", "empty", "아직 보관한 문헌이 없습니다. 논문 제목 옆의 북마크를 누르면 여기에 저장됩니다."));
}

function renderFilters() {
  const topics = [...new Set(digest.articles.map((a) => a.topic).filter(Boolean))];
  $("paper-tools").hidden = !digest.articles.length;
  $("article-filters").replaceChildren(...["", ...topics].map((topic) => {
    const button = element("button", "filter", topic || "전체");
    button.type = "button";
    button.setAttribute("aria-pressed", String(topic === activeTopic));
    button.addEventListener("click", () => {
      activeTopic = topic;
      articleLimit = batchSize;
      for (const sibling of $("article-filters").children) {
        sibling.setAttribute("aria-pressed", String(sibling === button));
      }
      renderProcedureOptions();
      renderArticles();
    });
    return button;
  }));
  $("article-filters").hidden = topics.length < 2;
  renderProcedureOptions();
}

function renderProcedureOptions() {
  const groups = new Map();
  for (const article of digest.articles) {
    if (article.procedure_group && (!activeTopic || article.topic === activeTopic)) {
      groups.set(article.procedure_group, 1 + (groups.get(article.procedure_group) || 0));
    }
  }
  if (!groups.has(activeProcedure)) activeProcedure = "";
  const options = [new Option("모든 시술", "")];
  for (const group of [...groups.keys()].sort((a, b) => a.localeCompare(b, "ko"))) {
    options.push(new Option(group + " (" + groups.get(group) + "편)", group));
  }
  $("procedure-filter").replaceChildren(...options);
  $("procedure-filter").value = activeProcedure;
  $("procedure-picker").hidden = groups.size === 0;
}

function searchText(value) {
  return value.normalize("NFKC").toLowerCase().replaceAll("보톡스", "보툴리눔");
}

function renderArticles() {
  const query = searchText($("article-search").value).trim();
  const terms = query.split(/\s+/).filter(Boolean);
  const filtered = digest.articles.filter(a => {
    if ((activeTopic && a.topic !== activeTopic) || (activeProcedure && a.procedure_group !== activeProcedure)) return false;
    if (!terms.length) return true;
    if (query === searchText(a.procedure_group || "")) return true;
    let text = searchText([a.title_ko, a.title, a.id, a.topic, a.study_type, a.journal,
      a.reading_note, ...(a.evidence || []).map(row => row.text)].join(" "));
    if (/radiofrequency|고주파/.test(text)) text += " rf";
    if (/high.intensity focused ultrasound|고강도 집속초음파/.test(text)) text += " hifu";
    if (/intense pulsed light|강한 펄스광/.test(text)) text += " ipl";
    return terms.every(term => ["rf", "ipl", "hifu"].includes(term)
      ? text.split(/[^a-z0-9]+/).includes(term) : text.includes(term));
  });
  $("article-count").textContent = filtered.length + "편";
  $("clear-search").hidden = !activeTopic && !activeProcedure && !query;
  $("articles").replaceChildren(...filtered.slice(0, articleLimit).map(articleCard));
  if (!filtered.length) {
    const message = digest.articles.length ? "조건에 맞는 문헌이 없습니다. 다른 검색어나 시술을 선택해 보세요." : "현재 표시할 임상 문헌이 없습니다.";
    $("articles").append(element("p", "empty", message));
  }
  $("more-articles").hidden = filtered.length <= articleLimit;
  $("more-articles").querySelector("span").textContent = "문헌 더 보기 · " + Math.min(articleLimit, filtered.length) + " / " + filtered.length;
}

function renderPractice() {
  const items = digest.practice_references || [];
  for (const id of ["practice", "practice-nav", "practice-shortcut"]) $(id).hidden = !items.length;
  $("practice-count").textContent = items.length + "편";
  $("practice-list").replaceChildren(...items.map(item => {
    const card = element("article", "practice-card");
    const meta = element("div", "practice-meta");
    meta.append(element("span", "practice-topic", item.topic), element("span", "", item.year + "년"), element("span", "", item.language + "로 읽기"));
    const heading = element("h3");
    heading.append(sourceLink(item.url, item.title));
    card.append(meta, heading, element("p", "practice-source", item.source), element("p", "practice-note", item.note));
    return card;
  }));
}

function renderTip() {
  const tip = digest.tips[tipIndex];
  const content = $("tip-content");
  content.replaceChildren();
  if (tip) {
    content.append(element("span", "tip-topic", tip.topic || "생활 건강"), element("h3", "", tip.title),
      element("p", "", tip.body), sourceLink(tip.url, tip.source || "출처 보기"));
  } else {
    content.append(element("p", "", "현재 표시할 건강관리 자료가 없습니다."));
  }
  $("tip-controls").hidden = digest.tips.length < 2;
  $("tip-counter").textContent = (tipIndex + 1) + " / " + digest.tips.length;
}

function videoItem(video, withThumbnail) {
  const item = element("div", "video-item");
  const thumbnail = safeUrl(video.thumbnail);
  if (withThumbnail && thumbnail) {
    const cover = external(video.url, null, "video-thumb");
    cover.tabIndex = -1;
    cover.setAttribute("aria-hidden", "true");
    const img = element("img");
    img.alt = "";
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("error", () => cover.remove(), {once:true});
    img.src = thumbnail;
    cover.append(img, element("span", "play-disc"));
    item.append(cover);
  }
  item.append(external(video.url, video.title, "video-title"));
  if (video.published) item.append(timeNode(video.published));
  item.append(videoSummary(video));
  return item;
}

function videoSummary(video) {
  const section = element("div", "video-summary");
  const summary = video.summary;
  if (!Array.isArray(summary?.points) || !summary.points.some((p) => typeof p === "string" && p.trim())) {
    section.append(element("p", "no-summary", "한국어로 요약할 수 있는 영상 자료를 아직 확인하지 못했습니다."));
    return section;
  }
  section.append(element("h4", "", "영상 핵심"));
  const points = element("ul", "video-points");
  summary.points.forEach((point, index) => {
    if (typeof point !== "string" || !point.trim()) return;
    const li = element("li", "", point.trim());
    const seconds = summary.start_seconds?.[index];
    const href = safeUrl(video.url);
    if (Number.isSafeInteger(seconds) && seconds >= 0 && href) {
      const url = new URL(href);
      url.searchParams.set("t", String(seconds));
      const minutes = Math.floor(seconds / 60);
      const offset = minutes + ":" + String(seconds % 60).padStart(2, "0");
      const segment = external(url.href, offset, "video-segment");
      segment.setAttribute("aria-label", minutes + "분 " + seconds % 60 + "초부터 영상 재생");
      li.append(document.createTextNode(" "), segment);
    }
    points.append(li);
  });
  section.append(points);
  if (summary.basis) {
    const basis = element("p", "summary-basis");
    basis.append(document.createTextNode("요약 출처 · "), sourceLink(summary.source_url || video.url, summary.basis));
    section.append(basis);
  }
  if (summary.context && safeUrl(summary.context_url)) {
    const context = element("div", "video-context");
    context.append(sourceLink(summary.context_url, "근거 확인"), element("p", "", summary.context));
    section.append(context);
  }
  return section;
}

function renderHealthReadings() {
  const readings = digest.health_readings || [];
  $("health-readings").hidden = !readings.length;
  $("health-reading-list").replaceChildren(...readings.map((item) => {
    const entry = element("li");
    entry.append(sourceLink(item.url, item.title));
    const meta = element("div", "meta");
    if (item.source && item.source !== "질병관리청 국가건강정보포털") meta.append(element("span", "", item.source));
    if (item.published) meta.append(timeNode(item.published));
    entry.append(meta);
    return entry;
  }));
  renderNotice("health-readings-notice", digest.status?.health_readings, "최근 건강자료");
}

function channelCard(channel) {
  const card = element("article", "channel-card");
  card.dataset.channel = channel.id;
  const top = element("div", "channel-top");
  const channelTitle = element("h3");
  const channelLink = external(channel.url, channel.name);
  if (channelLink.href) channelLink.append(icon("external"));
  channelTitle.append(channelLink);
  top.append(channelTitle);
  card.append(top);
  if (channel.description && channel.description !== channel.name) {
    card.append(element("p", "channel-description", channel.description));
  }
  if (channel.status === "stale") {
    const last = parseDate(channel.verified_at);
    card.append(element("p", "notice", last ? kstTime.format(last) + " 확인한 영상입니다." : "이전에 확인한 영상입니다."));
  }
  const videos = channel.videos || [];
  if (!videos.length) {
    card.append(element("p", "empty", "채널 이름을 누르면 유튜브에서 영상을 확인할 수 있습니다."));
    return card;
  }
  card.append(videoItem(videos[0], true));
  if (videos.length > 1) {
    const more = element("details", "additional-videos");
    const summary = element("summary", "", "다른 영상 핵심 보기 · " + (videos.length - 1) + "편");
    const list = element("ul");
    for (const video of videos.slice(1)) {
      const entry = element("li");
      entry.append(videoItem(video, false));
      list.append(entry);
    }
    more.append(summary, list);
    card.append(more);
  }
  return card;
}

function renderNotice(id, state, name) {
  const notice = $(id);
  notice.hidden = !state || state.state === "ok";
  if (notice.hidden) return;
  const date = parseDate(state.verified_at);
  if (state.state === "stale" && date) {
    notice.textContent = name + " 수집이 지연되어 이전 자료를 표시합니다. 마지막 확인 " + kstTime.format(date) + " (한국 시간).";
  } else {
    notice.textContent = name + "의 최신 목록을 모두 확인하지 못했습니다.";
  }
}

function showEditionAge() {
  const message = $("load-message");
  message.hidden = true;
  const checked = parseDate(digest.checked_at);
  if (checked && Date.now() - checked.valueOf() > 36 * 60 * 60 * 1000) {
    message.hidden = false;
    message.textContent = "최근 수집 이후 36시간이 지났습니다. 현재 " + kstDate.format(checked) + " 브리핑을 표시합니다.";
  }
}

function renderDigest() {
  const checked = parseDate(digest.checked_at);
  if (checked) {
    $("issue-date").querySelector("span").textContent = kstDate.format(checked);
    $("last-check").textContent = "수집 시각 " + kstTime.format(checked) + " (한국 시간)";
  }
  showEditionAge();
  renderFilters();
  renderArticles();
  renderPractice();
  renderTip();
  renderHealthReadings();
  $("channel-list").replaceChildren(...digest.channels.map(channelCard));
  if (!digest.channels.length) $("channel-list").append(element("p", "empty", "현재 표시할 채널이 없습니다."));
  renderNotice("clinical-notice", digest.status?.clinical, "임상 문헌");
  renderNotice("videos-notice", digest.status?.videos, "유튜브 채널");
}

async function loadDigest() {
  if (loading) return;
  loading = true;
  lastAttempt = Date.now();
  const message = $("load-message");
  try {
    const response = await fetch("data/digest.json", {cache: "no-cache"});
    if (!response.ok) throw new Error("digest unavailable");
    const data = await response.json();
    if (![data.articles, data.tips, data.channels].every(Array.isArray)) throw new Error("invalid digest");
    if (digest.checked_at && data.checked_at === digest.checked_at) {
      showEditionAge();
      return;
    }
    const openPapers = new Set([...document.querySelectorAll("#articles .article-original[open]")].map(d => d.closest(".article").dataset.paper));
    const openChannels = new Set([...document.querySelectorAll(".additional-videos[open]")].map(d => d.closest(".channel-card").dataset.channel));
    const currentTip = tipIndex > 0 ? digest.tips[tipIndex]?.id : null;
    const openPracticeOnLoad = !digest.checked_at && location.hash === "#practice";
    digest = data;
    if (activeTopic && !digest.articles.some(a => a.topic === activeTopic)) activeTopic = "";
    tipIndex = currentTip ? Math.max(0, digest.tips.findIndex(t => t.id === currentTip)) : 0;
    renderDigest();
    if (openPracticeOnLoad && !$("practice").hidden) $("practice").scrollIntoView({behavior: "instant"});
    for (const details of document.querySelectorAll("#articles .article-original")) {
      details.open = openPapers.has(details.closest(".article").dataset.paper);
    }
    for (const details of document.querySelectorAll(".additional-videos")) {
      details.open = openChannels.has(details.closest(".channel-card").dataset.channel);
    }
  } catch {
    if (digest.checked_at) {
      showEditionAge();
      return;
    }
    $("articles").replaceChildren();
    $("tip-content").replaceChildren(element("p", "", "건강관리 자료를 불러오지 못했습니다."));
    $("channel-list").replaceChildren();
    const retry = element("button", "", "다시 불러오기");
    retry.type = "button";
    retry.addEventListener("click", loadDigest);
    message.replaceChildren(document.createTextNode("브리핑을 불러오지 못했습니다. "), retry);
    message.hidden = false;
  } finally {
    loading = false;
  }
}

function refreshIfDue() {
  if (!document.hidden && Date.now() - lastAttempt >= refreshInterval) loadDigest();
}

document.addEventListener("visibilitychange", refreshIfDue);
window.addEventListener("pageshow", refreshIfDue);
window.setInterval(refreshIfDue, refreshInterval);

$("open-library").addEventListener("click", () => {
  renderLibrary();
  $("library").showModal();
  $("close-library").focus();
});
$("close-library").addEventListener("click", () => $("library").close());
$("article-search").addEventListener("input", () => {
  articleLimit = batchSize;
  renderArticles();
});
$("procedure-filter").addEventListener("change", event => {
  activeProcedure = event.target.value;
  articleLimit = batchSize;
  renderArticles();
});
$("clear-search").addEventListener("click", () => {
  activeTopic = "";
  activeProcedure = "";
  $("article-search").value = "";
  articleLimit = batchSize;
  renderFilters();
  renderArticles();
  $("article-search").focus();
});
$("more-articles").addEventListener("click", () => {
  const previous = articleLimit;
  articleLimit += 9;
  renderArticles();
  $("articles").children[previous]?.querySelector("h3 a")?.focus({preventScroll: true});
});
$("tip-prev").addEventListener("click", () => {
  tipIndex = (tipIndex + digest.tips.length - 1) % digest.tips.length;
  renderTip();
});
$("tip-next").addEventListener("click", () => {
  tipIndex = (tipIndex + 1) % digest.tips.length;
  renderTip();
});
window.addEventListener("storage", (event) => {
  if (event.key !== storageKey && event.key !== null) return;
  saved = readSaved();
  updateSavedCount();
  renderArticles();
  if ($("library").open) renderLibrary();
});
function syncNavigation() {
  const active = location.hash === "#top" || !location.hash ? "#brief" : location.hash;
  for (const link of document.querySelectorAll(".main-nav a")) {
    if (link.hash === active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}
window.addEventListener("hashchange", syncNavigation);
syncNavigation();
updateSavedCount();
loadDigest();
