(() => {
  "use strict";

  document.querySelectorAll("[data-workbench]").forEach((root) => {
    const form = root.querySelector("[data-workbench-form]");
    const resultPanel = root.querySelector("[data-workbench-result]");
    const status = root.querySelector("[data-workbench-status]");
    const output = root.querySelector("[data-generated-text]");
    const previewButton = root.querySelector("[data-preview-button]");
    const copyButton = root.querySelector("[data-copy-button]");
    const exportButton = root.querySelector("[data-export-button]");
    const formatSelect = root.querySelector("[data-export-format]");
    let latestValues = null;

    if (!form || !resultPanel || !status || !output) return;

    const clearFieldErrors = () => {
      root.querySelectorAll("[data-variable-field]").forEach((field) => {
        field.classList.remove("field--invalid");
        const error = field.querySelector("[data-variable-error]");
        const control = field.querySelector("[data-variable-name]");
        if (error) {
          error.textContent = "";
          error.hidden = true;
        }
        if (control) control.removeAttribute("aria-invalid");
      });
    };

    const invalidatePreview = () => {
      latestValues = null;
      resultPanel.hidden = true;
      output.textContent = "";
      status.textContent = "";
    };

    const getValues = () => {
      const values = Object.create(null);
      form.querySelectorAll("[data-variable-name]").forEach((control) => {
        values[control.dataset.variableName] = control.value;
      });
      return values;
    };

    const showErrors = (errors) => {
      clearFieldErrors();
      let firstInvalid = null;
      Object.entries(errors || {}).forEach(([name, message]) => {
        const field = root.querySelector(`[data-variable-field="${CSS.escape(name)}"]`);
        if (!field) {
          status.textContent = message;
          return;
        }
        const control = field.querySelector("[data-variable-name]");
        const error = field.querySelector("[data-variable-error]");
        field.classList.add("field--invalid");
        if (control) {
          control.setAttribute("aria-invalid", "true");
          firstInvalid ||= control;
        }
        if (error) {
          error.textContent = message;
          error.hidden = false;
        }
      });
      if (firstInvalid) firstInvalid.focus();
    };

    const responseJson = async (response) => {
      const contentType = response.headers.get("content-type") || "";
      if (!contentType.includes("application/json")) {
        throw new Error(response.ok ? "The server returned an unexpected response." : "The request could not be completed. Reload the page and try again.");
      }
      const body = await response.json();
      if (!response.ok) {
        if (body.errors) {
          showErrors(body.errors);
          throw new Error("Check the highlighted values and try again.");
        }
        throw new Error(body.error || "The request could not be completed.");
      }
      return body;
    };

    form.addEventListener("input", () => {
      clearFieldErrors();
      invalidatePreview();
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      clearFieldErrors();
      invalidatePreview();
      const submittedValues = getValues();
      previewButton.disabled = true;
      status.textContent = "Generating preview…";

      try {
        const response = await fetch(root.dataset.previewUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-CSRFToken": form.elements.csrf_token.value,
          },
          body: JSON.stringify(submittedValues),
          credentials: "same-origin",
        });
        const data = await responseJson(response);
        if (JSON.stringify(getValues()) !== JSON.stringify(submittedValues)) {
          invalidatePreview();
          status.textContent = "Your values changed while the preview was loading. Generate it again.";
          return;
        }
        output.textContent = data.generated_text;
        root.querySelector("[data-character-count]").textContent = data.character_count;
        root.querySelector("[data-word-count]").textContent = data.word_count;
        latestValues = submittedValues;
        resultPanel.hidden = false;
        status.textContent = "Preview ready. Your values were not saved.";
      } catch (error) {
        status.textContent = error.message || "The preview could not be generated.";
      } finally {
        previewButton.disabled = false;
      }
    });

    // Older browsers, or a browser that refuses the Clipboard API permission.
    const copyWithSelection = (text) => {
      const temporary = document.createElement("textarea");
      temporary.value = text;
      temporary.setAttribute("readonly", "");
      temporary.style.position = "fixed";
      temporary.style.opacity = "0";
      document.body.append(temporary);
      temporary.select();
      try {
        return document.execCommand("copy");
      } catch {
        return false;
      } finally {
        temporary.remove();
      }
    };

    copyButton?.addEventListener("click", async () => {
      if (!latestValues) return;
      const text = output.textContent;
      let copied = false;
      if (navigator.clipboard?.writeText) {
        try {
          await navigator.clipboard.writeText(text);
          copied = true;
        } catch {
          copied = false;
        }
      }
      if (!copied) copied = copyWithSelection(text);
      status.textContent = copied
        ? "Copied to clipboard."
        : "Could not copy the preview. Select the text and copy it yourself.";
    });

    exportButton?.addEventListener("click", async () => {
      if (!latestValues) return;
      const format = formatSelect.value;
      if (!["txt", "md", "json"].includes(format)) return;
      exportButton.disabled = true;
      status.textContent = "Preparing download…";
      try {
        const response = await fetch(`${root.dataset.exportUrl}${format}`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Accept": "application/octet-stream, application/json",
            "X-CSRFToken": form.elements.csrf_token.value,
          },
          body: JSON.stringify(latestValues),
          credentials: "same-origin",
        });
        if (!response.ok) await responseJson(response);

        const blob = await response.blob();
        const disposition = response.headers.get("content-disposition") || "";
        const filenameMatch = disposition.match(/filename="?([^";]+)"?/i);
        const filename = filenameMatch ? filenameMatch[1] : `prompt-export.${format}`;
        const objectUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = objectUrl;
        link.download = filename;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
        status.textContent = `Downloaded ${filename}.`;
      } catch (error) {
        status.textContent = error.message || "The export could not be created.";
      } finally {
        exportButton.disabled = false;
      }
    });

    // FR-22: Saved Workbench presets (only mounted when signed in).
    const presetsUrl = root.dataset.presetsUrl;
    const presetSelect = root.querySelector("[data-preset-select]");
    const presetLoadButton = root.querySelector("[data-preset-load]");
    const presetDeleteButton = root.querySelector("[data-preset-delete]");
    const presetNameInput = root.querySelector("[data-preset-name]");
    const presetSaveButton = root.querySelector("[data-preset-save]");
    const presetStatus = root.querySelector("[data-preset-status]");
    let savedPresets = [];

    if (presetsUrl && presetSelect && presetLoadButton && presetDeleteButton && presetNameInput && presetSaveButton) {
      const renderPresetOptions = (selectedId = "") => {
        presetSelect.textContent = "";
        const placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = savedPresets.length ? "Select a saved preset…" : "No saved presets yet";
        presetSelect.append(placeholder);
        savedPresets.forEach((preset) => {
          const option = document.createElement("option");
          option.value = String(preset.id);
          option.textContent = preset.name;
          if (String(preset.id) === String(selectedId)) option.selected = true;
          presetSelect.append(option);
        });
        const hasSelection = Boolean(presetSelect.value);
        presetLoadButton.disabled = !hasSelection;
        presetDeleteButton.disabled = !hasSelection;
      };

      const fetchPresets = async () => {
        try {
          const response = await fetch(presetsUrl, {
            headers: { "Accept": "application/json" },
            credentials: "same-origin",
          });
          if (!response.ok) return;
          const body = await response.json();
          savedPresets = Array.isArray(body.presets) ? body.presets : [];
          renderPresetOptions();
        } catch {
          // Non-blocking: core preview/export still works without presets.
        }
      };

      presetSelect.addEventListener("change", () => {
        const hasSelection = Boolean(presetSelect.value);
        presetLoadButton.disabled = !hasSelection;
        presetDeleteButton.disabled = !hasSelection;
      });

      presetLoadButton.addEventListener("click", () => {
        const selected = savedPresets.find((item) => String(item.id) === presetSelect.value);
        if (!selected) return;
        form.querySelectorAll("[data-variable-name]").forEach((control) => {
          const varName = control.dataset.variableName;
          if (Object.prototype.hasOwnProperty.call(selected.values || {}, varName)) {
            control.value = selected.values[varName];
          }
        });
        clearFieldErrors();
        invalidatePreview();
        presetStatus.textContent = `Loaded preset "${selected.name}". Generate a preview to inspect the result.`;
      });

      presetSaveButton.addEventListener("click", async () => {
        const name = presetNameInput.value.trim();
        if (!name) {
          presetStatus.textContent = "Enter a preset name before saving.";
          presetNameInput.focus();
          return;
        }
        presetSaveButton.disabled = true;
        presetStatus.textContent = "Saving preset…";
        try {
          const response = await fetch(presetsUrl, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "Accept": "application/json",
              "X-CSRFToken": form.elements.csrf_token.value,
            },
            body: JSON.stringify({ name, values: getValues() }),
            credentials: "same-origin",
          });
          const body = await response.json();
          if (!response.ok) {
            const firstError = body.errors ? Object.values(body.errors)[0] : body.error;
            throw new Error(firstError || "Could not save the preset.");
          }
          savedPresets = [body.preset, ...savedPresets];
          presetNameInput.value = "";
          renderPresetOptions(body.preset.id);
          presetStatus.textContent = `Saved preset "${body.preset.name}".`;
        } catch (error) {
          presetStatus.textContent = error.message || "Could not save the preset.";
        } finally {
          presetSaveButton.disabled = false;
        }
      });

      presetDeleteButton.addEventListener("click", async () => {
        const presetId = presetSelect.value;
        if (!presetId) return;
        presetDeleteButton.disabled = true;
        presetStatus.textContent = "Deleting preset…";
        try {
          const response = await fetch(`${presetsUrl}/${encodeURIComponent(presetId)}`, {
            method: "DELETE",
            headers: {
              "Accept": "application/json",
              "X-CSRFToken": form.elements.csrf_token.value,
            },
            credentials: "same-origin",
          });
          if (!response.ok) throw new Error("Could not delete the preset.");
          savedPresets = savedPresets.filter((item) => String(item.id) !== presetId);
          renderPresetOptions();
          presetStatus.textContent = "Preset deleted.";
        } catch (error) {
          presetStatus.textContent = error.message || "Could not delete the preset.";
        } finally {
          presetDeleteButton.disabled = !presetSelect.value;
        }
      });

      fetchPresets();
    }
  });
})();
