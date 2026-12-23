import { $, api, choose, delay, element, message, money, params, submit } from "./common.js";

const statuses = { available: "Свободен", rented: "В аренде", maintenance: "На ТО", retired: "Выведен" };
const size = 12;
const carForm = $("#car-form");
const addDialog = $("#car-dialog");
const maintenanceDialog = $("#maintenance-dialog");
let status = "";
let offset = 0;
let version = 0;
let selectedCar;

function card(car) {
  const item = element("article", "", "car");
  const content = element("div", "");
  const top = element("div", "", "car-top");
  top.append(element("span", car.license_plate, "plate"), element("span", statuses[car.status], "badge " + car.status));
  content.append(top, element("h2", car.brand + " " + car.model), element("p", car.class_name + " · " + car.manufacture_year));
  const bottom = element("div", "", "car-bottom");
  bottom.append(element("strong", money(car.price_per_day) + " / сут."));
  if (car.status === "available") {
    const link = element("a", "Оформить", "button");
    link.href = "/rental?car=" + car.car_id;
    bottom.append(link);
  }
  if (car.status === "maintenance") {
    const action = element("button", "Завершить ТО");
    action.onclick = () => {
      selectedCar = car;
      $("#maintenance-note").textContent = car.license_plate + " · " + (car.maintenance_note || "Причина не указана");
      message($("[data-error]", maintenanceDialog));
      maintenanceDialog.showModal();
    };
    bottom.append(action);
  }
  item.append(content, bottom);
  return item;
}

async function load(reset = false) {
  if (reset) offset = 0;
  const call = ++version;
  const query = params({
    q: $("#search").value, status, class_id: $("#class-filter").value,
    sort: $("#sort").value, limit: size, offset,
  });
  try {
    const { items, total } = await api("/fleet?" + query);
    if (call !== version) return;
    if (offset >= total && offset > 0) {
      offset = Math.max(0, offset - size);
      return load();
    }
    $("#cars").replaceChildren(...items.map(card));
    $("#total").textContent = total ? `Показано ${offset + 1}–${offset + items.length} из ${total}` : "Автомобили не найдены";
    $("#prev").disabled = offset === 0;
    $("#next").disabled = offset + size >= total;
  } catch (error) {
    if (call === version) message($("#notice"), error.message);
  }
}

async function showClass() {
  const selection = carForm.elements.class_id;
  const id = selection.value;
  const selected = classes.find(item => String(item.class_id) === id);
  const hint = $("#class-info");
  if (!selected) {
    hint.textContent = "";
    return;
  }
  try {
    const items = await api("/classes/" + id + "/options");
    if (selection.value === id) hint.textContent = money(selected.price_per_day) + " / сут. · " +
      (items.map(item => item.option_name + " до " + item.max_quantity).join(", ") || "Опции отсутствуют");
  } catch (error) {
    hint.textContent = error.message;
  }
}

let classes = [];
api("/classes?limit=100").then(result => {
  classes = result.items;
  choose($("#class-filter"), "Все классы", classes, item => item.class_name, "class_id");
  choose(carForm.elements.class_id, "Выберите класс", classes, item => item.class_name, "class_id");
}).catch(error => message($("#notice"), error.message));

$("#statuses").onclick = event => {
  const button = event.target.closest("button");
  if (!button) return;
  $("[aria-pressed=true]", $("#statuses")).setAttribute("aria-pressed", "false");
  button.setAttribute("aria-pressed", "true");
  status = button.dataset.status;
  load(true);
};
$("#search").oninput = delay(() => load(true));
$("#class-filter").onchange = $("#sort").onchange = () => load(true);
$("#prev").onclick = () => { offset -= size; load(); };
$("#next").onclick = () => { offset += size; load(); };
$("#open-car").onclick = () => {
  carForm.reset();
  showClass();
  message($("[data-error]", addDialog));
  addDialog.showModal();
};
for (const dialog of [addDialog, maintenanceDialog]) {
  $(".close", dialog).onclick = () => dialog.close();
}
carForm.elements.class_id.onchange = showClass;
carForm.onsubmit = event => submit(event, async () => {
  const data = Object.fromEntries(new FormData(carForm));
  data.manufacture_year = Number(data.manufacture_year);
  data.class_id = Number(data.class_id);
  const car = await api("/cars", "POST", data);
  addDialog.close();
  message($("#notice"), "Автомобиль " + car.license_plate + " добавлен.", true);
  await load(true);
}, $("[data-error]", addDialog));
$("#maintenance-form").onsubmit = event => submit(event, async () => {
  await api("/cars/" + selectedCar.car_id + "/finish-maintenance", "POST");
  maintenanceDialog.close();
  message($("#notice"), "Автомобиль " + selectedCar.license_plate + " доступен для аренды.", true);
  await load();
}, $("[data-error]", maintenanceDialog));
load();
