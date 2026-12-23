export const $ = (selector, root = document) => root.querySelector(selector);
export const money = value => new Intl.NumberFormat("ru", {
  style: "currency", currency: "RUB", maximumFractionDigits: 2,
}).format(Number(value));

export function element(tag, label, className) {
  const item = document.createElement(tag);
  item.textContent = label;
  if (className) item.className = className;
  return item;
}

export async function api(path, method = "GET", data) {
  const options = { method };
  if (data !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  const response = await fetch("/api" + path, options);
  const result = await response.json();
  if (!response.ok) {
    const message = Array.isArray(result.detail)
      ? result.detail.map(error => error.loc.at(-1) + " — " + error.msg).join(". ")
      : result.detail;
    throw new Error(message || "Запрос не выполнен");
  }
  return result;
}

export function message(target, text = "", good = false) {
  target.textContent = text;
  target.dataset.good = String(good);
}

export function delay(action) {
  let timer;
  return () => {
    clearTimeout(timer);
    timer = setTimeout(action, 230);
  };
}

export function params(values) {
  return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== "")).toString();
}

export function choose(select, placeholder, items, label, id) {
  const selected = select.value;
  select.replaceChildren(new Option(placeholder, ""), ...items.map(item => new Option(label(item), item[id])));
  select.value = items.some(item => String(item[id]) === selected) ? selected : "";
}

export async function submit(event, action, errorTarget) {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  message(errorTarget);
  try {
    await action();
  } catch (error) {
    message(errorTarget, error.message);
  } finally {
    button.disabled = false;
  }
}
