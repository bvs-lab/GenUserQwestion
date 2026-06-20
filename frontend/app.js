const urlInput = document.getElementById("url-input");
const modelSelect = document.getElementById("model-select");
const generateBtn = document.getElementById("generate-btn");
const pageContext = document.getElementById("page-context");
const questionsOutput = document.getElementById("questions-output");
const logOutput = document.getElementById("log-output");
const integrationBadges = document.getElementById("integration-badges");
const metricsBar = document.getElementById("metrics-bar");

const STATUS_LABELS = {
  pending: "Ожидание",
  running: "Выполняется…",
  done: "Готово",
  error: "Ошибка",
};

let isRunning = false;

generateBtn.addEventListener("click", startGeneration);
urlInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !isRunning) {
    startGeneration();
  }
});

document.querySelectorAll(".preset-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    urlInput.value = chip.dataset.url || "";
    if (!isRunning) {
      startGeneration();
    }
  });
});

loadHealth();

async function loadHealth() {
  try {
    const response = await fetch("/health");
    const data = await response.json();

    if (data.default_model) {
      modelSelect.value = data.default_model;
    }

    if (data.integrations) {
      renderIntegrations(data.integrations);
      return;
    }

    renderIntegrationsFallback(!response.ok);
  } catch {
    renderIntegrationsFallback(true);
  }
}

function renderIntegrations(integrations) {
  integrationBadges.innerHTML = integrations
    .map((item) => {
      const label = STATUS_BADGE_LABELS[item.status] || item.status;
      return `
        <span
          class="status-badge ${item.status}"
          title="${escapeHtml(item.message || label)}"
        >● ${escapeHtml(item.name)}</span>
      `;
    })
    .join("");
}

function renderIntegrationsFallback(allError) {
  integrationBadges.innerHTML = `
    <span class="status-badge ${allError ? "error" : "ok"}">● API</span>
    <span class="status-badge unknown">● ProxyAPI</span>
    <span class="status-badge unknown">● Better Stack</span>
  `;
}

const STATUS_BADGE_LABELS = {
  ok: "Подключено",
  error: "Ошибка",
  disabled: "Не настроено",
  unknown: "Неизвестно",
};

function formatMs(ms) {
  if (!ms && ms !== 0) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} с` : `${ms} мс`;
}

function resetPipeline() {
  document.querySelectorAll(".pipeline-step").forEach((step) => {
    step.className = "pipeline-step status-pending";
    const statusEl = step.querySelector(".step-status");
    statusEl.textContent = STATUS_LABELS.pending;
    statusEl.title = "";
  });
  metricsBar.classList.add("hidden");
  metricsBar.textContent = "";
}

function setStepStatus(stepId, status, message = "") {
  const step = document.querySelector(`.pipeline-step[data-step="${stepId}"]`);
  if (!step) return;

  step.className = `pipeline-step status-${status}`;
  const statusEl = step.querySelector(".step-status");
  statusEl.textContent = message || STATUS_LABELS[status] || status;
  statusEl.title = message;
}

function appendLog(message, level = "info", step = "") {
  const line = document.createElement("div");
  line.className = `log-line ${level}${step ? ` log-step-${step}` : ""}`;
  const time = new Date().toLocaleTimeString("ru-RU");
  const stepPrefix = step ? `[${step}] ` : "";
  line.textContent = `[${time}] ${stepPrefix}${message}`;
  logOutput.appendChild(line);
  logOutput.scrollTop = logOutput.scrollHeight;
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderPageInfo(data) {
  pageContext.innerHTML = `
    <dl class="meta-list">
      <div><dt>URL</dt><dd>${escapeHtml(data.url)}</dd></div>
      <div><dt>Title</dt><dd>${escapeHtml(data.title || "—")}</dd></div>
      <div><dt>Meta</dt><dd>${escapeHtml(data.meta || "—")}</dd></div>
      <div><dt>Символов</dt><dd>${data.chars}</dd></div>
    </dl>
    <pre class="page-preview">${escapeHtml(data.preview)}</pre>
  `;
}

function renderQuestions(items) {
  if (!items.length) {
    questionsOutput.innerHTML = '<p class="placeholder">Вопросы не получены</p>';
    return;
  }

  questionsOutput.innerHTML = items
    .map(
      (question, index) => `
        <article class="question-card">
          <span class="question-badge">${index + 1}</span>
          <p class="question-text">${escapeHtml(question)}</p>
        </article>
      `
    )
    .join("");
}

function renderSkeletonQuestions() {
  questionsOutput.innerHTML = Array.from({ length: 5 }, (_, i) => `
    <article class="question-card skeleton">
      <span class="question-badge">${i + 1}</span>
      <div class="skeleton-line"></div>
    </article>
  `).join("");
}

function setRunning(running) {
  isRunning = running;
  generateBtn.disabled = running;
  modelSelect.disabled = running;
  generateBtn.textContent = running ? "Генерация…" : "Сгенерировать";
}

async function startGeneration() {
  const url = urlInput.value.trim();
  if (!url) {
    appendLog("Введите ссылку на страницу", "error");
    return;
  }

  setRunning(true);
  resetPipeline();
  logOutput.innerHTML = "";
  const logDetails = document.querySelector(".log-details");
  if (logDetails) {
    logDetails.open = true;
  }
  pageContext.innerHTML = '<p class="placeholder">Загрузка страницы…</p>';
  renderSkeletonQuestions();

  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        model: modelSelect.value,
      }),
    });

    if (!response.ok) {
      const detail = await response.text();
      throw new Error(detail || `HTTP ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() || "";

      for (const chunk of chunks) {
        if (chunk.trim()) {
          handleSSEChunk(chunk);
        }
      }
    }

    if (buffer.trim()) {
      handleSSEChunk(buffer);
    }
  } catch (error) {
    appendLog(`Ошибка: ${error.message}`, "error");
    pageContext.innerHTML = '<p class="placeholder error-text">Не удалось выполнить генерацию</p>';
    questionsOutput.innerHTML = '<p class="placeholder error-text">Вопросы не получены</p>';
  } finally {
    setRunning(false);
  }
}

function handleSSEChunk(chunk) {
  const lines = chunk.split("\n");
  let eventType = "message";
  let dataLine = "";

  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventType = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLine = line.slice(5).trim();
    }
  }

  if (!dataLine) return;

  let data;
  try {
    data = JSON.parse(dataLine);
  } catch {
    appendLog(dataLine, "info");
    return;
  }

  switch (eventType) {
    case "step":
      setStepStatus(data.id, data.status, data.message || STATUS_LABELS[data.status]);
      if (data.status === "running") {
        appendLog(`▶ ${data.title}`, "step", data.id);
      } else if (data.status === "done" && data.message) {
        appendLog(`✓ ${data.message}`, "success", data.id);
      } else if (data.status === "error" && data.message) {
        appendLog(`✗ ${data.message}`, "error", data.id);
      }
      break;
    case "page_info":
      renderPageInfo(data);
      break;
    case "questions":
      renderQuestions(data.items || []);
      break;
    case "metrics":
      metricsBar.classList.remove("hidden");
      metricsBar.textContent = `⏱ ${(data.duration_ms / 1000).toFixed(1)} с · модель ${data.model}`;
      if (data.step_times) {
        const t = data.step_times;
        appendLog(
          `Тайминг: fetch ${formatMs(t.fetch)} · extract ${formatMs(t.extract)} · llm ${formatMs(t.llm)}`,
          "info",
          "done"
        );
      }
      break;
    case "log":
      appendLog(data.message, data.level || "info", data.step || "");
      break;
    case "error":
      appendLog(data.message, "error");
      if (data.step) {
        setStepStatus(data.step, "error", data.message);
      }
      pageContext.innerHTML = `<p class="placeholder error-text">${escapeHtml(data.message)}</p>`;
      questionsOutput.innerHTML = '<p class="placeholder error-text">Генерация прервана</p>';
      break;
    default:
      break;
  }
}
