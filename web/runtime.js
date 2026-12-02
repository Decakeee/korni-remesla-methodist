/* Транспорт локального сервера. Для Pages сборка подставляет Web Worker. */
window.callMethodist = async (operation, payload) => {
  const response = await fetch("./api/" + operation, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload)
  });
  if (!response.ok) throw new Error("Сервер не смог обработать запрос.");
  const result = await response.json();
  if (result.error) throw new Error(result.error);
  return result.data;
};
