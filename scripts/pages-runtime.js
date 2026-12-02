/* Один Python-процесс на вкладку. Введённые данные остаются в Web Worker. */
const worker = new Worker(new URL("./worker.js", document.baseURI));
const waiting = new Map();
let number = 0;
let failed = false;
worker.onmessage = ({data}) => {
  const slot = waiting.get(data.id);
  if (!slot) return;
  waiting.delete(data.id);
  if (data.error) slot.reject(new Error(data.error));
  else slot.resolve(data.data);
};
worker.onerror = () => {
  failed = true;
  for (const slot of waiting.values()) slot.reject(new Error("Не удалось загрузить Python. Обновите страницу или запустите локальное демо."));
  waiting.clear();
};
window.callMethodist = (operation, payload) => new Promise((resolve, reject) => {
  if (failed) return reject(new Error("Среда Python недоступна."));
  const id = ++number;
  waiting.set(id, {resolve, reject});
  worker.postMessage({id, operation, payload});
});
