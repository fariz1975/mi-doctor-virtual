(function () {
  function clamp(value, min, max) {
    return Math.max(min, Math.min(max, value));
  }

  function restorePosition(widget, key) {
    try {
      var saved = localStorage.getItem("mdv2:" + key);
      if (!saved) return;
      var pos = JSON.parse(saved);
      widget.style.left = clamp(pos.left, 10, window.innerWidth - widget.offsetWidth - 10) + "px";
      widget.style.top = clamp(pos.top, 10, window.innerHeight - widget.offsetHeight - 10) + "px";
      widget.style.right = "auto";
      widget.style.bottom = "auto";
    } catch (error) {
      return;
    }
  }

  function savePosition(widget, key) {
    try {
      localStorage.setItem("mdv2:" + key, JSON.stringify({
        left: widget.offsetLeft,
        top: widget.offsetTop
      }));
    } catch (error) {
      return;
    }
  }

  function makeDraggable(widget) {
    var key = widget.getAttribute("data-bot-key") || "mivo";
    var handle = widget.querySelector(".mivo-widget-toggle") || widget;
    var startX = 0;
    var startY = 0;
    var originLeft = 0;
    var originTop = 0;
    var dragged = false;

    restorePosition(widget, key);

    handle.addEventListener("pointerdown", function (event) {
      if (event.button !== 0) return;
      dragged = false;
      startX = event.clientX;
      startY = event.clientY;
      var rect = widget.getBoundingClientRect();
      originLeft = rect.left;
      originTop = rect.top;
      widget.classList.add("is-dragging");
      handle.setPointerCapture(event.pointerId);
    });

    handle.addEventListener("pointermove", function (event) {
      if (!widget.classList.contains("is-dragging")) return;
      var dx = event.clientX - startX;
      var dy = event.clientY - startY;
      if (Math.abs(dx) + Math.abs(dy) > 5) dragged = true;
      widget.style.left = clamp(originLeft + dx, 10, window.innerWidth - widget.offsetWidth - 10) + "px";
      widget.style.top = clamp(originTop + dy, 10, window.innerHeight - widget.offsetHeight - 10) + "px";
      widget.style.right = "auto";
      widget.style.bottom = "auto";
    });

    handle.addEventListener("pointerup", function (event) {
      if (handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
      widget.classList.remove("is-dragging");
      savePosition(widget, key);
      if (dragged) {
        event.preventDefault();
        setTimeout(function () { dragged = false; }, 0);
      }
    });

    handle.addEventListener("click", function (event) {
      if (dragged) {
        event.preventDefault();
        return;
      }
      var panel = widget.querySelector(".mivo-widget-panel");
      if (panel) panel.hidden = !panel.hidden;
    });
  }

  function appendMessage(container, text, type) {
    var bubble = document.createElement("p");
    bubble.className = type || "bot";
    if (type === "user") {
      bubble.textContent = text;
    } else {
      bubble.innerHTML = text;
    }
    container.appendChild(bubble);
    container.scrollTop = container.scrollHeight;
  }

  function appendRisk(container, level) {
    if (!level) return;
    var label = level === "alto" ? "Prioridad alta" : level === "medio" ? "Prioridad media" : "Prioridad baja";
    var badge = document.createElement("span");
    badge.className = "mivo-risk-line " + level;
    badge.textContent = label + " - orientacion, no diagnostico";
    container.appendChild(badge);
    container.scrollTop = container.scrollHeight;
  }

  async function sendMessage(panel, message, intent) {
    var endpoint = panel.getAttribute("data-endpoint");
    var token = panel.getAttribute("data-csrf");
    var messages = panel.querySelector(".mivo-widget-messages");
    if (message) appendMessage(messages, message, "user");
    var body = new URLSearchParams();
    body.set("message", message || "");
    body.set("intent", intent || "");
    try {
      var response = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
          "X-CSRFToken": token
        },
        body: body
      });
      var data = await response.json();
      appendMessage(messages, data.reply || "No pude procesar la solicitud.", "bot");
      appendRisk(messages, data.triage_level);
    } catch (error) {
      appendMessage(messages, "No tengo conexion en este momento. Intente nuevamente o solicite apoyo del personal de salud.", "bot");
    }
  }

  function setupChat(widget) {
    var panel = widget.querySelector(".mivo-widget-panel");
    if (!panel) return;
    var close = panel.querySelector("[data-mivo-close]");
    var form = panel.querySelector("[data-mivo-form]");
    if (close) close.addEventListener("click", function () { panel.hidden = true; });
    panel.querySelectorAll("[data-mivo-text]").forEach(function (button) {
      button.addEventListener("click", function () {
        sendMessage(panel, button.getAttribute("data-mivo-text"), "");
      });
    });
    panel.querySelectorAll("[data-mivo-intent]").forEach(function (button) {
      button.addEventListener("click", function () {
        sendMessage(panel, button.textContent.trim(), button.getAttribute("data-mivo-intent"));
      });
    });
    if (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var input = form.querySelector("input[name='message']");
        var value = input.value.trim();
        if (!value) return;
        input.value = "";
        sendMessage(panel, value, "");
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    var widgets = document.querySelectorAll("[data-draggable-bot]");
    document.querySelectorAll("[data-draggable-bot]").forEach(function (widget) {
      makeDraggable(widget);
      setupChat(widget);
    });
    document.querySelectorAll("[data-mivo-open]").forEach(function (button) {
      button.addEventListener("click", function () {
        var widget = widgets[0];
        if (!widget) return;
        var panel = widget.querySelector(".mivo-widget-panel");
        if (panel) panel.hidden = false;
      });
    });
  });
})();
