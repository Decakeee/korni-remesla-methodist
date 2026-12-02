/* Представление данных. Вердикты, порядок программ и итоги вычисляет пакет Python. */
"use strict";
const meta = {
  verify: ["Проверка ответа", "Сверьте ответ с методикой и посмотрите, на какие фрагменты базы опирается решение.", "Проверить ответ"],
  recommend: ["Подбор программы", "Укажите возраст группы, время и доступный инвентарь. Подходящие мастер-классы появятся в порядке соответствия.", "Подобрать программу"],
  materials: ["Расчёт материалов", "Выберите мастер-класс и размер группы, чтобы получить ведомость расходников по нормам программы.", "Рассчитать материалы"]
};
const names = {consistent: "Подтверждён базой", inconsistent: "Требует исправления", out_of_scope: "Вопрос вне темы"};
const issues = {safety_violation: "Нарушение техники безопасности", fact_error: "Фактическая ошибка", unsupported_claim: "Нет подтверждения"};
const $ = id => document.getElementById(id);
let db, current = "verify", version = 0;
const selected = {verify: "Q4", recommend: "M1", materials: "dub_pletenie"};

function node(tag, value, cls) {
  const x = document.createElement(tag);
  if (value !== undefined) x.textContent = value;
  if (cls) x.className = cls;
  return x;
}
function selectField(id, pairs, selectedValue) {
  const x = node("select");
  x.id = id;
  for (const [value, label] of pairs) {
    const option = node("option", label);
    option.value = value;
    x.append(option);
  }
  x.value = selectedValue;
  return x;
}
function control(id, value, kind = "text") {
  const x = node(kind === "area" ? "textarea" : "input");
  x.id = id;
  if (kind === "area") x.rows = 2;
  else x.type = kind;
  if (kind === "number") { x.min = "1"; x.step = "1"; }
  x.value = value;
  return x;
}
function field(title, item) {
  const container = node("div", undefined, "field");
  const label = node("label", title);
  label.htmlFor = item.id;
  container.append(label, item);
  return container;
}
function pair(...items) {
  const x = node("div", undefined, "fields");
  x.append(...items);
  return x;
}
function examples(mode, pairs) {
  const selector = selectField("example", pairs, selected[mode]);
  selector.addEventListener("change", () => {
    selected[mode] = selector.value;
    showMode(mode);
  });
  return field(mode === "materials" ? "Программа" : "Пример из задания", selector);
}
function formFor(mode) {
  const form = node("form");
  if (mode === "verify") {
    const q = db.questions.find(row => row.id === selected.verify);
    form.append(examples(mode, db.questions.map(row => [row.id, row.id + " · " + row.question])),
      field("Вопрос специалиста", control("question", q.question, "area")),
      field("Ответ для проверки", control("answer", q.answer, "area")));
    const details = node("details", undefined, "editor");
    const editor = control("kb", JSON.stringify(db.knowledge_base, null, 2), "area");
    editor.rows = 7; editor.spellcheck = false;
    details.append(node("summary", "Редактировать базу знаний"), field("Фрагменты базы (JSON)", editor));
    form.append(details);
  } else if (mode === "recommend") {
    const p = db.queries.find(row => row.id === selected.recommend).params;
    const known = selectField("inventory", [["known","Наличие известно"],["unknown","Инвентарь не указан"]], p.available_tools === null ? "unknown" : "known");
    const tools = control("tools", (p.available_tools || []).join(", "));
    tools.disabled = known.value === "unknown";
    known.addEventListener("change", () => {tools.disabled = known.value === "unknown";});
    form.append(examples(mode, db.queries.map(row => [row.id, row.id + " · возраст " + row.params.age + ", " + row.params.duration_minutes + " мин"])),
      field("Возраст или диапазон лет", control("age", p.age)),
      pair(field("Время, мин", control("minutes", p.duration_minutes, "number")), field("Участники", control("group", p.participants_count, "number"))),
      field("Данные об инвентаре", known), field("Инструменты через запятую", tools));
  } else {
    form.append(examples(mode, db.programs.map(p => [p.id, p.title])), field("Количество участников", control("group", 10, "number")));
  }
  const go = node("button", meta[mode][2], "primary"); go.type = "submit";
  form.append(go);
  form.addEventListener("input", (event) => {
    if (event.target.id === "example") return;
    version++;
    $("state").textContent = "Данные изменились";
    $("output").setAttribute("aria-busy","false");
    $("output").replaceChildren(node("p", "Запустите расчёт для изменённых данных.", "toolnote"));
  });
  form.addEventListener("submit", event => {event.preventDefault(); calculate();});
  return form;
}
function payload() {
  if (current === "materials") return {program_id: selected.materials, participants_count: Number($("group").value)};
  if (current === "recommend") return {age: $("age").value, duration_minutes: Number($("minutes").value),
    participants_count: Number($("group").value), available_tools: $("inventory").value === "unknown" ? null :
      $("tools").value.split(",").map(x => x.trim()).filter(Boolean)};
  let base;
  try {base = JSON.parse($("kb").value);} catch {throw new Error("Проверьте синтаксис JSON в редакторе базы знаний.");}
  return {question: $("question").value, answer: $("answer").value, knowledge_base: base};
}
function summary(title, caption, status = "") {
  const box = node("div", undefined, "card summary " + status);
  box.append(node("div", caption, "caption"), node("h3", title));
  return box;
}
function detail(title) {
  const box = node("div", undefined, "detail");
  box.append(node("h3",title));
  return box;
}
function verifyView(data) {
  const {result, sources, review_reasons: reasons} = data;
  const box = summary(names[result.verdict], "Вердикт", {consistent:"", inconsistent:"bad", out_of_scope:"neutral"}[result.verdict]);
  box.append(node("p", "Уверенность " + result.confidence.toLocaleString("ru-RU", {minimumFractionDigits:2}) + " из 1"));
  for (const reason of reasons) box.append(node("p", reason, "tag"));
  const blocks = [box];
  if (result.violations.length) {
    const group = detail("Что обнаружено");
    for (const issue of result.violations) {
      const row = node("p");
      row.append(node("strong", issues[issue.type] + ". "), document.createTextNode(issue.detail));
      group.append(row);
    }
    blocks.push(group);
  }
  if (sources.length) {
    const group = detail("Фрагменты методики");
    for (const s of sources) {
      const row = node("div", undefined, "ref");
      row.append(node("strong", s.id + " · " + s.topic), node("p", s.text));
      group.append(row);
    }
    blocks.push(group);
  }
  return blocks;
}
function recommendView(rows) {
  if (!rows.length) {
    const box = summary("Нет подходящей программы", "Подбор", "neutral");
    box.append(node("p","Весь возрастной диапазон группы должен входить в диапазон мастер-класса."));
    return [box];
  }
  return rows.map((r, i) => {
    const program = db.programs.find(p => p.id === r.program_id);
    const box = i === 0 ? summary(program.title,"Первое место") : node("div", undefined, "card");
    if (i !== 0) box.append(node("h3", (i + 1) + ". " + program.title));
    box.append(node("p", "Оценка " + r.score.toLocaleString("ru-RU", {minimumFractionDigits:4, maximumFractionDigits:4}), "amount"));
    const list = node("ul");
    for (const reason of r.reasons) list.append(node("li",reason));
    box.append(list);
    if (r.missing_tools.length) box.append(node("p","Нужно подготовить: " + r.missing_tools.join(", "), "tag"));
    return box;
  });
}
function materialsView(r) {
  const group = detail("Ведомость на группу");
  if (r.items.length) {
    const table = node("table");
    const header = table.createTHead().insertRow();
    for (const title of ["Материал","На человека","На группу","Ед."]) header.append(node("th",title));
    const body = table.createTBody();
    for (const item of r.items) {
      const row = body.insertRow();
      for (const v of [item.name, item.quantity_per_person.toLocaleString("ru-RU"), item.total_quantity.toLocaleString("ru-RU",{minimumFractionDigits:1}), item.unit]) row.insertCell().textContent = v;
    }
    const scroll = node("div", undefined, "scroll");scroll.append(table);group.append(scroll);
  } else group.append(node("p","В каталоге отсутствуют нормы для расчёта."));
  const blocks = [group];
  if (r.notes.length) {
    const notes = detail("Примечания методиста");
    for (const n of r.notes) notes.append(node("p",n));
    blocks.push(notes);
  }
  return blocks;
}
async function calculate() {
  const id = ++version;
  $("state").textContent = "Выполняется расчёт";
  $("output").setAttribute("aria-busy","true");
  try {
    const result = await window.callMethodist(current,payload());
    if (id !== version) return;
    const view = {verify:verifyView, recommend:recommendView, materials:materialsView}[current];
    $("output").replaceChildren(...view(result));
    $("state").textContent = "Расчёт выполнен";
  } catch (error) {
    if (id !== version) return;
    $("output").replaceChildren(node("p",error.message,"error"));
    $("state").textContent = "Ошибка ввода";
  } finally {if (id === version) $("output").setAttribute("aria-busy","false");}
}
function showMode(mode) {
  if (!db) return;
  current = mode;
  for (const item of document.querySelectorAll("[data-mode]")) item.setAttribute("aria-pressed", String(item.dataset.mode === mode));
  $("page-title").textContent = meta[mode][0];
  $("description").textContent = meta[mode][1];
  $("inputs").replaceChildren(formFor(mode));
  calculate();
}
for (const item of document.querySelectorAll("[data-mode]")) item.addEventListener("click", () => showMode(item.dataset.mode));
window.callMethodist("init",{}).then(data => {db = data; showMode(current);}).catch(error => {
  $("inputs").replaceChildren(node("p",error.message,"error"));
  $("state").textContent = "Ошибка загрузки";
  $("output").setAttribute("aria-busy","false");
});
