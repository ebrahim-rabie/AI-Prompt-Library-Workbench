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

    copyButton?.addEventListener("click", async () => {
      if (!latestValues) return;
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(output.textContent);
        } else {
          const temporary = document.createElement("textarea");
          temporary.value = output.textContent;
          temporary.setAttribute("readonly", "");
          temporary.style.position = "fixed";
          temporary.style.opacity = "0";
          document.body.append(temporary);
          temporary.select();
          const copied = document.execCommand("copy");
          temporary.remove();
          if (!copied) throw new Error("Clipboard access is unavailable in this browser.");
        }
        status.textContent = "Copied to clipboard.";
      } catch (error) {
        status.textContent = error.message || "Could not copy the preview.";
      }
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
  });
})();
