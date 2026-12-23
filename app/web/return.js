import { $, api, delay, element, message, money, params, submit } from "./common.js";
const size = 10;
const result = $("#result");
const condition = $("#condition");
const description = $("#description");
let offset = 0;
let version = 0;
let selected = null;

function contract(item) {
  const button = element("button", "", "contract-button");
  button.append(element("strong", `№ ${item.rental_id} · ${item.brand} ${item.model} · ${item.license_plate}`),
    element("span", `${item.full_name} · До ${item.end_date}` +
      (item.late_days ? ` · Просрочка ${item.late_days} сут.` : "")));
  button.setAttribute("aria-pressed", "false");
  button.onclick = () => {
    $("#contracts").querySelectorAll("button").forEach(other => other.setAttribute("aria-pressed", String(other === button)));
    selected = item;
    $("#return-fields").disabled = false;
    $("#selection").textContent = `Договор № ${item.rental_id} · ${item.license_plate} · План ${item.end_date}`;
    message(result);
  };
  return button;
}

async function load() {
  const request = ++version;
  try {
    const { items, total } = await api("/rentals/active?" + params({ q: $("#search").value, limit: size, offset }));
    if (request !== version) return;
    if (offset >= total && offset > 0) {
      offset = Math.max(0, offset - size);
      return load();
    }
    $("#contracts").replaceChildren(...(items.length ? items.map(contract) : [element("p", "Договоры не найдены.")]));
    $("#prev").disabled = offset === 0;
    $("#next").disabled = offset + size >= total;
  } catch (error) {
    if (request === version) message($("#notice"), error.message);
  }
}

condition.onchange = () => { description.required = condition.value === "false"; };
$("#search").oninput = delay(() => { offset = 0; load(); });
$("#prev").onclick = () => { offset -= size; load(); };
$("#next").onclick = () => { offset += size; load(); };

$("#return-form").onsubmit = event => submit(event, async () => {
  const rental = await api(`/rentals/${selected.rental_id}/return`, "POST", {
    is_serviceable: condition.value === "true", condition_description: description.value,
  });
  const settlement = rental.payments.find(p => p.payment_type !== "initial");
  const amount = !settlement ? "Расчёт завершён." :
    `${settlement.payment_type === "refund" ? "Возврат" : "Доплата"} ${money(settlement.amount)}.`;
  message(result, "Автомобиль принят. " + amount, true);
  $("#selection").textContent = "Выберите договор из списка.";
  $("#return-form").reset();
  description.required = false;
  $("#return-fields").disabled = true;
  selected = null;
  await load();
}, result);
load();
