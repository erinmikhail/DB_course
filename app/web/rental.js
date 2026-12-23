import { $, api, choose, delay, element, message, money, params, submit } from "./common.js";
const car = $("#car");
const client = $("#client");
const options = $("#options");
const end = $("#end");
const form = $("#rental-form");
let cars = [];
let quoteVersion = 0;
let optionsVersion = 0;
let carsVersion = 0;
let clientsVersion = 0;
let configuredCar = "";
let finished = false;

function payload() {
  return {
    car_id: Number(car.value), end_date: end.value,
    options: Object.fromEntries([...options.querySelectorAll("input")]
      .filter(field => Number(field.value) > 0).map(field => [field.name, Number(field.value)])),
  };
}

async function refreshQuote() {
  if (finished) return;
  const version = ++quoteVersion;
  $("#book").disabled = true;
  $("#price").textContent = "—";
  $("#price-info").textContent = "";
  message($("#form-error"));
  if (!car.value || configuredCar !== car.value || !end.value || !end.validity.valid ||
      [...options.querySelectorAll("input")].some(input => !input.validity.valid)) return;
  try {
    const quote = await api("/rentals/quote", "POST", payload());
    if (version !== quoteVersion || finished) return;
    $("#price").textContent = money(quote.total);
    $("#price-info").textContent = `${quote.days} сут. · Автомобиль ${money(quote.car_rate)} / сут. · Опции ${money(quote.option_rate)} / сут.`;
    $("#book").disabled = false;
  } catch (error) {
    if (version === quoteVersion) message($("#form-error"), error.message);
  }
}

async function selectCar() {
  const version = ++optionsVersion;
  configuredCar = "";
  options.replaceChildren();
  refreshQuote();
  const selected = cars.find(item => String(item.car_id) === car.value);
  if (!selected) return;
  try {
    const offered = await api("/classes/" + selected.class_id + "/options");
    if (version !== optionsVersion) return;
    for (const option of offered) {
      const row = element("label", option.option_name + " · " + money(option.price) + " / сут.", "option-row");
      const input = document.createElement("input");
      Object.assign(input, { name: option.option_id, type: "number", min: 0, max: option.max_quantity, value: 0 });
      row.append(input);
      options.append(row);
    }
    if (!offered.length) options.append(element("p", "Для этого класса опции недоступны."));
    configuredCar = car.value;
    refreshQuote();
  } catch (error) {
    if (version === optionsVersion) message($("#form-error"), error.message);
  }
}

async function loadCars(first = false) {
  const version = ++carsVersion;
  try {
    const result = await api("/fleet?" + params({ status: "available", q: $("#car-search").value, limit: 50 }));
    if (version !== carsVersion) return;
    cars = result.items;
    const requested = first && new URLSearchParams(location.search).get("car");
    if (requested && !cars.some(item => String(item.car_id) === requested)) {
      const selected = await api("/cars/" + encodeURIComponent(requested));
      if (version !== carsVersion) return;
      if (selected.status === "available") cars.unshift(selected);
    }
    choose(car, "Выберите автомобиль", cars, item => `${item.brand} ${item.model} · ${item.license_plate}`, "car_id");
    if (requested && cars.some(item => String(item.car_id) === requested)) car.value = requested;
    if (configuredCar !== car.value) selectCar();
  } catch (error) {
    if (version === carsVersion) message($("#notice"), error.message);
  }
}

async function loadClients() {
  const version = ++clientsVersion;
  try {
    const { items } = await api("/clients?" + params({ q: $("#client-search").value, limit: 40 }));
    if (version !== clientsVersion) return;
    choose(client, "Выберите клиента", items, item => `${item.full_name} · ${item.phone}`, "client_id");
  } catch (error) {
    if (version === clientsVersion) message($("#notice"), error.message);
  }
}

$("#new-client").onchange = event => {
  const enabled = event.target.checked;
  $("#existing-client").hidden = enabled;
  client.disabled = enabled;
  $("#client-fields").hidden = !enabled;
  $("#client-fields").disabled = !enabled;
};
$("#car-search").oninput = delay(() => loadCars());
$("#client-search").oninput = delay(loadClients);
car.onchange = selectCar;
end.oninput = refreshQuote;
options.oninput = refreshQuote;

form.onsubmit = async event => {
  event.preventDefault();
  if (finished) return;
  await submit(event, async () => {
    const data = payload();
    if ($("#new-client").checked) {
      data.client = Object.fromEntries([...$("#client-fields").querySelectorAll("input")]
        .map(input => [input.name, input.value]));
    } else data.client_id = Number(client.value);
    const rental = await api("/rentals", "POST", data);
    finished = true;
    message($("#form-error"), "Договор № " + rental.rental_id + " оформлен.", true);
    const link = $("#download");
    link.href = `/api/rentals/${rental.rental_id}/contract.pdf`;
    link.hidden = false;
  }, $("#form-error"));
  if (finished) {
    for (const field of form.querySelectorAll("input,select,button")) field.disabled = true;
  }
};

api("/today").then(result => {
  $("#start").value = result.date;
  const day = new Date(result.date + "T12:00:00Z");
  day.setUTCDate(day.getUTCDate() + 1);
  end.min = end.value = day.toISOString().slice(0, 10);
  refreshQuote();
}).catch(error => message($("#notice"), error.message));
loadCars(true);
loadClients();
