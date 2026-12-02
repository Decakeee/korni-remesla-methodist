/* Загружается только закреплённая сборка Python с этого сайта. */
const boot = (async () => {
  const indexURL = new URL("./vendor/pyodide/", self.location.href).href;
  importScripts(indexURL + "pyodide.js");
  const [py, archive] = await Promise.all([
    loadPyodide({indexURL}), fetch("./methodist.zip").then(r => {
      if (!r.ok) throw new Error("Не удалось загрузить пакет методиста.");
      return r.arrayBuffer();
    })
  ]);
  py.unpackArchive(archive, "zip", {extractDir: "/methodist_app"});
  return py.runPython("import sys\nsys.path.insert(0, '/methodist_app')\nfrom methodist.demo_api import json_call\njson_call");
})();
self.onmessage = async ({data: {id, operation, payload}}) => {
  try {
    const call = await boot;
    self.postMessage({id, ...JSON.parse(call(operation, JSON.stringify(payload)))});
  } catch (error) {
    self.postMessage({id, error: "Не удалось выполнить расчёт. " + error.message});
  }
};
