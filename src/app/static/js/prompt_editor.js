const templateBody = document.getElementById("field-template_body");
const variableSection = document.getElementById("prompt-variables");
const rows = document.getElementById("variable-rows");
const rowTemplate = document.getElementById("variable-row-template");
const emptyMessage = document.getElementById("variable-empty");
const limitMessage = document.getElementById("variable-limit");
const placeholderPattern = new RegExp(variableSection.dataset.placeholderPattern, "g");
const maxVariables = Number(variableSection.dataset.maxVariables);
const rowsByName = new Map(Array.from(rows.children, (row) => [row.dataset.variableName, row]));

function createVariableRow(name) {
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  row.dataset.variableName = name;
  row.querySelector("[data-variable-key]").textContent = name;
  for (const input of row.querySelectorAll("[data-setting]")) {
    input.name = `variables[${name}][${input.dataset.setting}]`;
  }
  row.querySelector('[data-setting="label"]').value = name;
  return row;
}

function syncVariables() {
  const names = new Set(Array.from(templateBody.value.matchAll(placeholderPattern), (match) => match[1]));
  for (const name of rowsByName.keys()) {
    if (!names.has(name)) {
      rowsByName.delete(name);
    }
  }

  const visibleRows = Array.from(names).slice(0, maxVariables).map((name) => {
    if (!rowsByName.has(name)) {
      rowsByName.set(name, createVariableRow(name));
    }
    return rowsByName.get(name);
  });
  rows.replaceChildren(...visibleRows);
  emptyMessage.hidden = names.size > 0;

  const error = names.size > maxVariables ? `Use at most ${maxVariables} distinct variables.` : "";
  if (limitMessage.textContent !== error) {
    limitMessage.textContent = error;
  }
}

templateBody.addEventListener("input", syncVariables);
syncVariables();
