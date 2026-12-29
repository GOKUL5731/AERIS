"use strict";
const $ = s => document.querySelector(s);
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const [ticket, launch] = location.hash.slice(1).split(".");
const key = ticket || sessionStorage.getItem("key") || "";
sessionStorage.setItem("key", key);
history.replaceState(null, "", "/");
let project, rows = [], editing = null, saving = false;
const fields = [];
let booking = false;
const day = el("input");
day.type = "date";
day.setAttribute("aria-label","Filter by date");
day.onchange = render;
async function api(method="GET", body) {
  const response = await fetch("/api/records", {
    method, headers: {"Authorization":"Bearer "+key, "Content-Type":"application/json"},
    body:body && JSON.stringify(body)
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data);
  return data;
}
function alertAt(selector, error) {
  $(selector).textContent = error.message || String(error);
  $(selector).hidden = false;
}
function render() {
  const query = $("#query").value.toLowerCase().trim();
  const state = $("#filter").value;
  const visible = rows.filter(r => (!day.value || day.value === r.values[3]) && (!state || r.status === state) &&
    r.values.some(v => v.toLowerCase().includes(query)));
  $("#counts").replaceChildren();
  for (const status of ["Total", ...project.states]) {
    const card = el("div",status);
    card.append(el("b", status === "Total" ? rows.length : rows.filter(r => r.status === status).length));
    $("#counts").append(card);
  }
  const list = $("tbody");
  list.replaceChildren();
  for (const row of visible) {
    const tr = el("tr");
    row.values.forEach((text,i) => {
      const cell = el("td",text || "—");
      cell.dataset.label = project.fields[i];
      tr.append(cell);
    });
    const status = el("td");
    status.dataset.label = "Status";
    status.append(el("span",row.status,"badge s"+project.states.indexOf(row.status)));
    const cell = el("td");
    const edit = el("button","Edit","minor");
    edit.setAttribute("aria-label","Edit "+row.values[1]);
    edit.onclick = () => show(row);
    cell.append(edit);
    tr.append(status,cell);
    list.append(tr);
  }
  $("#empty").hidden = visible.length !== 0;
  $("#empty h2").textContent = rows.length ? "No matches" : booking ? "Your schedule is clear" : "Your directory is ready";
  $("#empty p").textContent = rows.length ? "Try another search or change the status filter." :
    booking ? "Select New booking to reserve a resource. Times are local." : "Use New record to add the first entry.";
  $("footer").textContent = visible.length+" of "+rows.length+" records";
  $("#export").disabled = !rows.length;
}
function show(row) {
  editing = row;
  $("#formtitle").textContent = (row ? "Edit " : "New ") + (booking ? "booking" : "record");
  $("#warning").hidden = true;
  $("#remove").hidden = !row;
  fields.forEach((field,i) => {field.value = row?.values[i] || "";});
  $("#state").value = row?.status || project.states[0];
  $("dialog").showModal();
  if (booking && !row) {
    fields[0].value = crypto.randomUUID().slice(0,8).toUpperCase();
    const now = new Date();
    fields[3].value = day.value || new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,10);
    fields[4].value = "09:00";
    fields[5].value = "10:00";
  }
  fields[booking ? 1 : 0].focus();
}
async function load() {
  const data = await api();
  if (!project) {
    project = data.project;
    booking = project.kind === "booking";
    if (booking) {
      $("#add").textContent = "+ New booking";
      $("header small").textContent = "SCHEDULE / LOCAL TIME";
      $("#filter").before(day);
    }
    document.title = $("#title").textContent = project.title;
    for (const name of [...project.fields, "Status", "Actions"]) $("#labels").append(el("th", name));
    project.fields.forEach((name,i) => {
      const label = el("label",name+(i<(booking ? 6 : 2) ? " *" : ""));
      const field = el("input");
      field.maxLength = 150;
      field.required = i<(booking ? 6 : 2);
      if (name.toLowerCase().includes("email")) field.type = "email";
      if (booking && i === 3) field.type = "date";
      if (booking && (i === 4 || i === 5)) field.type = "time";
      if (booking && i === 2) field.placeholder = "Room, staff member or equipment";
      label.append(field);
      fields.push(field);
      $("#fields").append(label);
    });
    project.states.forEach(s => {
      $("#state").append(new Option(s,s));
      $("#filter").append(new Option(s,s));
    });
    $("#add").disabled = false;
  }
  rows = data.records;
  if (booking) rows.sort((a,b) => a.values[3].localeCompare(b.values[3]) || a.values[4].localeCompare(b.values[4]));
  render();
}
async function submit(method) {
  if (saving) return;
  saving = true;
  $("#save").disabled = $("#remove").disabled = true;
  try {
    await api(method,{...editing,values:fields.map(f => f.value),status:$("#state").value});
    $("dialog").close();
    day.value = $("#query").value = $("#filter").value = "";
    try {await load();} catch(e) {alertAt("#notice",e);}
  } catch(e) {alertAt("#warning",e);}
  finally {saving=false;$("#save").disabled=$("#remove").disabled=false;}
}
$("form").onsubmit = e => { e.preventDefault(); submit(editing?"PUT":"POST"); };
$("#remove").onclick = () => {
  if (editing && confirm("Delete the record for "+editing.values[1]+"?")) submit("DELETE");
};
$("#cancel").onclick = () => {if (!saving) $("dialog").close();};
$("dialog").oncancel = e => {if (saving) e.preventDefault();};
$("#query").oninput = $("#filter").onchange = render;
$("#add").onclick = () => show(null);
$("#export").onclick = () => {
  const link = el("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify({project,records:rows},null,2)],{type:"application/json"}));
  link.download = "directory-"+new Date().toISOString().slice(0,10)+".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),5000);
};
load().then(() => {
  if (launch) requestAnimationFrame(() => {
    if (!$("#add").disabled && $("#title").getClientRects().length && document.visibilityState === "visible")
      fetch("/api/ready", {method:"POST", headers:{"Authorization":"Bearer "+key, "X-Launch":launch}}).catch(() => {});
  });
}).catch(e => {$("#title").textContent="Unable to open";alertAt("#notice",e);});
