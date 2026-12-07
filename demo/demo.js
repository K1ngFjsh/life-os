"use strict";

// An isolated, in-memory tour of the fictional records in app/demo_data.py.
let english = new URLSearchParams(location.search).get("lang") === "en";
const t = (zh, en) => english ? en : zh;
const $ = selector => document.querySelector(selector);
const titles = {
  home: ["总览", "Overview"],
  cellar: ["酒窖", "Cellar"],
  dining: ["餐厅", "Dining"],
  travel: ["旅行", "Travel"],
  remind: ["提醒", "Reminders"],
  cards: ["信用卡", "Cards"],
  signals: ["投资信号", "Signals"],
  news: ["新闻", "News"],
};
const wines = [
  ["雾芽红酿", "Mistbud Red", 2022, 2],
  ["潮汐红", "Tide Red", 2023, 4],
  ["山窗晚收", "Mountain Window", 2021, 3],
  ["白帆晨露", "White Sail", 2024, 5],
  ["苇岸白", "Reedbank White", 2023, 2],
  ["星砂气泡", "Stardust Sparkling", 2024, 3],
];
const restaurants = [
  ["折云小馆", "Paperfold Kitchen"],
  ["雾丘烤炉", "Mist Hill Bakery"],
  ["灯贝面房", "Shellwick Noodles"],
  ["苇岸长桌", "Reedbank Table"],
];
const cities = [["折云港", "Paperfold Harbour"], ["灯贝镇", "Shellwick"], ["苇岸村", "Reedbank"]];
const reminders = [
  ["给纸月旅行本画一片叶子", "Sketch a leaf in the travel journal", 0, "18:30"],
  ["整理纸船展的速写", "Sort the paper boat sketches", 1, "10:00"],
  ["为苇岸手帐装订封面", "Bind the Reedbank journal", 3, "16:00"],
];
const cards = [
  ["云帆练习卡", "Cloud Sail demo card", 0],
  ["纸鸢练习卡", "Paper Kite demo card", 7],
  ["苇岸练习卡", "Reedbank demo card", 0],
];
const articles = [
  ["折云港举办纸船展", "Paper boat show at the harbour",
    "居民把手工折成的纸船摆进旧车站的展厅。周末可以带一张彩纸来，跟着展台旁的图解试折一艘。",
    "Residents filled the old station with paper boats. Bring a sheet of paper this weekend to fold your own."],
  ["纸月花园开放观察日", "Observation day at Papermoon Garden",
    "花园邀请来访者在纸本图册上记下新叶的颜色。观察桌旁备好了铅笔和放大镜。",
    "Visitors can record the colors of new leaves in a notebook. Pencils and magnifying glasses are available."],
  ["灯贝镇开设小型印刷工坊", "Shellwick opens a print workshop",
    "图书室用木制字模印制新的借阅卡。首场体验将演示排版、上墨和压印。",
    "The library has started printing cards with wooden type. The first session covers typesetting, inking and printing."],
  ["苇岸村完成步道手绘地图", "Reedbank gets a hand-drawn trail map",
    "新地图标出木桥、渡口和三处休息点。来访者可以在村口领取折页。",
    "The new map marks a bridge, a ferry and three rest stops. Pick up a copy at the village entrance."],
];

function newDemo() {
  return {
    stock: wines.map(wine => wine[3]),
    visits: [0, 0, 1, 1],
    stops: 2,
    done: reminders.map(() => false),
    paid: [false, false, true],
    holding: true,
    query: "",
    read: new Set(),
  };
}

let state = newDemo();
let current = "home";
const today = new Date();

function day(offset) {
  const date = new Date(today);
  date.setDate(date.getDate() + offset);
  return date.toLocaleDateString(english ? "en-US" : "zh-CN", { month: "short", day: "numeric" });
}

function node(tag, className = "", label = "") {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = label;
  return element;
}

function link(slug, label, className) {
  const anchor = node("a", className, label);
  anchor.href = "#" + slug;
  anchor.dataset.module = slug;
  return anchor;
}

function icon(slug) {
  const wrapper = node("span", "icon-well");
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "module-icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "#icon-" + slug);
  svg.append(use);
  wrapper.append(svg);
  return wrapper;
}

function renderHome() {
  const hour = today.getHours();
  $("#date").textContent = today.toLocaleDateString(english ? "en-US" : "zh-CN",
    { weekday: "long", month: "long", day: "numeric" });
  $("#greeting").textContent = hour < 12 ? t("早上好", "Good morning") :
    hour < 18 ? t("下午好", "Good afternoon") : t("晚上好", "Good evening");

  const due = $("#due");
  due.replaceChildren();
  const unpaid = cards.filter((card, i) => card[2] === 0 && !state.paid[i]);
  for (const card of unpaid) {
    due.append(link("cards", t(...card) + t(" · 今天到期", " · Due today"), "attention-row"));
  }
  if (!state.done[0]) due.append(link("remind", t(...reminders[0]), "attention-row"));
  if (!due.childElementCount) due.append(node("p", "muted", t("今天的待办已完成。", "All caught up for today.")));

  const count = state.stock.reduce((sum, qty) => sum + qty, 0);
  const visited = state.visits.filter(value => value > 0).length;
  const wanted = restaurants.length - visited;
  const visits = state.visits.reduce((total, value) => total + value, 0);
  const paid = state.paid.filter(Boolean).length;
  const next = reminders.find((entry, i) => !state.done[i]);
  const nextTime = next ? day(next[2]) + " · " + next[3] : t("全部完成", "All done");
  const summaries = {
    cellar: [t(count + " 瓶", count + (count === 1 ? " bottle" : " bottles")), t("2 个仓位", "2 storage locations")],
    dining: [t("去过 " + visited + " 家", visited + " visited"), t("想去 " + wanted + " 家 · 到访 " + visits + " 次", wanted + " saved · " + visits + " visits")],
    travel: [t(state.stops + " 站", state.stops + " stops"), t("4 天后去折云港", "Paperfold in 4 days")],
    remind: [state.done[0] ? t("今日已完成", "Done today") : t("今天 1 项", "1 due today"), nextTime],
    cards: [unpaid.length ? t("今天到期", "Due today") : t("今日已还", "Paid today"), t("本期已还 ", "Paid this cycle · ") + paid + " / 3"],
    signals: [state.holding ? t("持有", "Holding") : t("空仓", "Flat"), t("模拟收盘", "Sample close") + " · 101.8"],
    news: [t("4 篇", "4 stories"), t("已读 ", "Read · ") + state.read.size + " / 4"],
  };
  const grid = $(".dash-grid");
  grid.replaceChildren();
  for (const [key, [value, detail]] of Object.entries(summaries)) {
    const tile = link(key, "", "dash-tile");
    tile.append(icon(key), node("span", "tile-name", t(...titles[key]) + " ›"),
      node("strong", "tile-stat", value), node("span", "tile-detail", detail));
    grid.append(tile);
  }
}

function action(label, index, update) {
  const button = node("button", "activity", label);
  button.type = "button";
  button.id = "action-" + index;
  button.addEventListener("click", () => {
    update();
    renderModule();
    const replacement = document.getElementById(button.id);
    if (replacement && !replacement.disabled) replacement.focus({ preventScroll: true });
    else $("#module-title").focus({ preventScroll: true });
    $("#feedback").textContent = t("演示已更新。", "Demo updated.");
  });
  return button;
}

function record(title, description, button) {
  const row = node("article", "record");
  const copy = node("div");
  copy.append(node("h2", "", title), node("p", "muted", description));
  row.append(copy);
  if (button) row.append(button);
  return row;
}

function renderCellar(list) {
  wines.forEach((wine, i) => {
    const qty = state.stock[i];
    const button = action(t("取用 1 瓶", "Use 1 bottle"), i, () => state.stock[i]--);
    button.disabled = qty === 0;
    const location = [0, 2, 3].includes(i) ? t("纸月酒架", "Papermoon rack") : t("灯塔储藏室", "Lighthouse cellar");
    list.append(record(t(...wine) + " · " + wine[2], location + " · " + t(qty + " 瓶", qty + (qty === 1 ? " bottle" : " bottles")), button));
  });
}

function renderDining(list) {
  restaurants.forEach((entry, i) => {
    const visits = state.visits[i];
    const status = visits ? t("到访 " + visits + " 次", visits === 1 ? "1 visit" : visits + " visits") : t("想去", "Want to visit");
    list.append(record(t(...entry), status, action(t("登记到访", "Log visit"), i, () => state.visits[i]++)));
  });
}

function renderTravel(list) {
  const route = cities.slice(0, state.stops).map(city => t(...city)).join(" → ");
  const extra = state.stops === 3;
  const button = action(extra ? t("移除苇岸村", "Remove Reedbank") : t("添加苇岸村", "Add Reedbank"),
    0, () => { state.stops = extra ? 2 : 3; });
  list.append(record(t("折云港周末散步", "Paperfold Harbour walk"), day(4) + " – " + day(6) + " · " + route, button));
  list.append(record(t("苇岸采风手记", "Reedbank field notes"), day(-14) + " – " + day(-12) + " · " + t("苇岸村 → 折云港", "Reedbank → Paperfold Harbour")));
}

function renderReminders(list) {
  reminders.forEach((entry, i) => {
    const completed = state.done[i];
    const button = action(completed ? t("撤销完成", "Undo") : t("标记完成", "Mark done"),
      i, () => { state.done[i] = !completed; });
    const date = i === 0 ? t("今天", "Today") : day(entry[2]);
    const status = completed ? t("已完成", "Done") : t("待完成", "Pending");
    list.append(record(t(...entry), date + " · " + entry[3] + " · " + status, button));
  });
}

function renderCards(list) {
  cards.forEach((entry, i) => {
    const paid = state.paid[i];
    const button = action(paid ? t("撤销还款", "Undo payment") : t("标记本期已还", "Mark as paid"),
      i, () => { state.paid[i] = !paid; });
    list.append(record(t(...entry), day(entry[2]) + " · " + (paid ? t("已还", "Paid") : t("待还", "Unpaid")), button));
  });
}

function renderSignals(list) {
  const status = state.holding ? t("持有", "Holding") : t("空仓", "Flat");
  const button = action(state.holding ? t("改为空仓", "Set to flat") : t("改为持有", "Set to holding"),
    0, () => { state.holding = !state.holding; });
  list.append(record(t("今天", "Today") + " · " + status, t("模拟收盘 101.8 · 200 日均线 99.6", "Sample close 101.8 · 200-day average 99.6"), button));
  const table = node("table");
  const header = table.createTHead().insertRow();
  for (const label of [t("日期", "Date"), t("状态", "Position"), t("收盘", "Close"), t("200 日均线", "200-day average")]) {
    header.append(node("th", "", label));
  }
  const body = table.createTBody();
  const history = [[101.8, 99.6, state.holding], [100.6, 99.5, true], [99.0, 99.3, false], [98.5, 99.2, false], [97.2, 99.1, false]];
  history.forEach(([close, average, holding], i) => {
    const row = body.insertRow();
    const position = holding ? t("持有", "Holding") : t("空仓", "Flat");
    for (const value of [day(-i), position, close.toFixed(1), average.toFixed(1)]) row.insertCell().textContent = value;
  });
  list.append(table);
}

function renderNews(list) {
  const label = node("label", "search", t("搜索虚构新闻", "Search sample stories"));
  const input = node("input");
  input.type = "search";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.value = state.query;
  input.placeholder = t("试试「纸船」", "Try “paper boat”");
  label.append(input);
  const results = node("div");
  function search() {
    state.query = input.value;
    const query = state.query.trim().toLowerCase();
    results.replaceChildren();
    articles.forEach(([zh, en, zhBody, enBody], i) => {
      const title = t(zh, en);
      const body = t(zhBody, enBody);
      if (!(title + " " + body).toLowerCase().includes(query)) return;
      const article = node("details", "story");
      const summary = node("summary", "", title);
      article.append(summary, node("p", "", body));
      article.addEventListener("toggle", () => {
        if (article.open) state.read.add(i);
      });
      results.append(article);
    });
    if (!results.childElementCount) results.append(node("p", "muted", t("没有匹配的新闻。", "No matching stories.")));
  }
  input.addEventListener("input", search);
  list.append(label, results);
  search();
}

const views = {
  cellar: renderCellar, dining: renderDining, travel: renderTravel, remind: renderReminders,
  cards: renderCards, signals: renderSignals, news: renderNews,
};

function renderModule() {
  const heading = node("h1", "", t(...titles[current]));
  heading.id = "module-title";
  heading.tabIndex = -1;
  const header = node("header", "module-header");
  header.append(icon(current), heading, link("home", t("返回总览", "Back to overview"), "back"));
  const list = node("div", "card records");
  views[current](list);
  $("#module").replaceChildren(header, list);
}

function showPage() {
  const slug = location.hash.slice(1);
  current = Object.hasOwn(views, slug) ? slug : "home";
  document.body.dataset.module = current;
  document.title = t(...titles[current]) + t(" · LIFE-OS 在线体验", " · LIFE-OS demo");
  $(".primary-nav").replaceChildren();
  for (const [key, title] of Object.entries(titles)) {
    const item = link(key, t(...title));
    if (key === current) item.setAttribute("aria-current", "page");
    $(".primary-nav").append(item);
  }
  $("#feedback").textContent = "";
  $("#dashboard").hidden = current !== "home";
  $("#module").hidden = current === "home";
  if (current === "home") renderHome();
  else renderModule();
}

function translateScene() {
  const index = Number($('[data-period][aria-pressed="true"]').dataset.period);
  const names = [["晨光书屋", "Reading room"], ["在办公室", "Office"], ["模型工位", "Workbench"], ["暮色客厅", "Living room"]];
  const activities = [["晨间读书", "Morning reading"], ["专注办公", "Focus time"], ["制作模型", "Model building"], ["唱片时间", "Vinyl time"]];
  const place = t(...names[index]);
  $("[data-location]").textContent = place;
  $("[data-current-period]").textContent = t(...activities[index]);
  $(".diary-canvas").setAttribute("aria-label", t("像素场景 · ", "Pixel scene · ") + place);
}

function translateMotion() {
  const button = $("[data-motion]");
  const paused = button.getAttribute("aria-pressed") === "true";
  button.title = paused ? t("播放场景动画", "Play animation") : t("暂停场景动画", "Pause animation");
  button.setAttribute("aria-label", button.title);
}

function translate() {
  document.documentElement.lang = english ? "en" : "zh-CN";
  $("#language").textContent = t("English", "简体中文");
  for (const element of document.querySelectorAll("[data-en]")) {
    element.dataset.zh ??= element.textContent;
    element.textContent = t(element.dataset.zh, element.dataset.en);
  }
  $("#guide").href = "https://github.com/K1ngFjsh/life-os" + t("#快速开始", "/blob/main/README.en.md#quick-start");
  $(".primary-nav").setAttribute("aria-label", t("主导航", "Main menu"));
  $(".dash-grid").setAttribute("aria-label", t("七个基础模块", "Seven starter modules"));
  translateScene();
  translateMotion();
  showPage();
}

$(".skip").addEventListener("click", event => {
  event.preventDefault();
  $("#main").focus();
});
$("#language").addEventListener("click", () => {
  english = !english;
  const url = new URL(location.href);
  if (english) url.searchParams.set("lang", "en");
  else url.searchParams.delete("lang");
  history.replaceState(null, "", url);
  state.query = "";
  translate();
});
$("#reset").addEventListener("click", () => {
  state = newDemo();
  $('[data-period="1"]').click();
  $("[data-scene-timeline]").open = false;
  showPage();
  $("#feedback").textContent = t("已恢复全部演示数据。", "All demo records reset.");
});
window.addEventListener("hashchange", () => {
  showPage();
  window.scrollTo(0, 0);
  $("#main").focus({ preventScroll: true });
});
for (const button of document.querySelectorAll("[data-period]")) button.addEventListener("click", translateScene);
new MutationObserver(translateMotion).observe($("[data-motion]"), { attributeFilter: ["aria-pressed"] });
translate();
