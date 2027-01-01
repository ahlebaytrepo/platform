{
const D = JSON.parse(document.getElementById("data").textContent), $ = id => document.getElementById(id);
const flat = D.steps.flatMap(([, steps]) => steps.map(([name, of, means]) => ({name, of, means})));
D.rows.forEach((row, n) => row.push(D.links[n], D.prefaces[n]));
const PREFACE = flat.findIndex(({name}) => name === "Preface read");
let key = false, school = "", step = 0;
const fold = s => s.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f\u064b-\u0670\u0640]/g, '').replace(/[أإآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي')
  .replace(/['’‘ʿʾ]/g, '').replace(/aa/g, 'a').replace(/ee/g, 'i').replace(/oo/g, 'u').replace(/e/g, 'i').replace(/o/g, 'u').replace(/ay/g, 'ai').replace(/dh/g, 'z').replace(/th/g, 's');  // Imamah finds Imaamah, Kathir finds Katheer, Hadith finds Hadees
const esc = text => text.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const base = () => D.rows.filter(row => (!key || row[4]) && (!school || row[2] === school));
const pool = (n, rows) => flat[n].of === "all" ? rows : rows.filter(row => row[5][0] === "1");
const tally = (n, rows) => { const some = pool(n, rows); return [some.filter(row => row[5][n] === "1").length, some.length]; };
const line = (name, [done, all]) => `<span class="line"><span>${esc(name)}</span><b>${done} of ${all}</b></span><span class="meter"><i style="width:${all ? 100 * done / all : 0}%"></i></span>`;

function picks(id, list, now, set) {
  $(id).innerHTML = list.map(([value, text]) => `<button type="button" data-value="${value}" aria-pressed="${value === now}">${text}</button>`).join("");
  $(id).querySelectorAll("button").forEach(button => button.onclick = () => {
    set(button.dataset.value);
    draw();
    $(id).querySelector("[aria-pressed=true]").focus();
  });
}

function left() {
  const wanted = fold($("find").value.trim()), all = pool(step, base()).filter(row => row[5][step] === "0");
  const some = all.filter(row => fold(`${row[0]} ${row[1]}`).includes(wanted));
  $("count").textContent = all.length ? `${step === PREFACE ? "Not read, or no preface" : "Still to do"}: ${all.length}` : "Nothing left to do";
  $("left").innerHTML = some.map(row => {
    const name = row[7] ? `<a href="${esc(row[7])}">${esc(row[0])}</a>` : esc(row[0]);
    return `<li>${name}<small>${esc([row[1], D.subjects[row[3]], row[6], step === PREFACE ? row[8] : ""].filter(Boolean).join(" · "))}</small></li>`;
  }).join("") || (all.length ? "<li>No book matches.</li>" : "");
}

function draw() {
  const rows = base(), held = tally(0, rows), read = tally(PREFACE, rows);
  const what = (school === "s" ? "Shia " : school === "b" ? "Bakri " : "") + (key ? "key books" : "books");
  picks("which", [["", "All books"], ["key", "Key books only"]], key ? "key" : "", value => key = value === "key");
  picks("school", [["", "Every school"], ["s", "Shia"], ["b", "Bakri"]], school, value => school = value);
  $("lead").textContent = `This collection holds ${held[0]} of the ${held[1]} ${what} listed. The preface has been read in ${read[0]} of those ${held[0]}.`;
  let n = 0;
  $("steps").innerHTML = D.steps.map(([group, steps]) => `<div><h3>${group}</h3>${steps.map(([name]) => {
    const at = n++;
    return `<button type="button" class="step" data-step="${at}" aria-pressed="${at === step}">${line(name, tally(at, rows))}</button>`;
  }).join("")}</div>`).join("");
  document.querySelectorAll(".step").forEach(button => button.onclick = () => {
    step = Number(button.dataset.step);
    $("find").value = "";
    draw();
    $("one").scrollIntoView({block: "start"});
  });
  $("name").textContent = flat[step].name;
  $("means").textContent = flat[step].means + (flat[step].of === "held" ? " Counted among the books held in full." : "");
  $("chapters").innerHTML = D.subjects.map((subject, at) => [subject, tally(step, rows.filter(row => row[3] === at))]).filter(([, t]) => t[1]).map(([subject, t]) => `<div class="row">${line(subject, t)}</div>`).join("");
  left();
}

$("find").oninput = left;
draw();
}
