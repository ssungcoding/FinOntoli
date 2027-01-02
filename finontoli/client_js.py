"""Progressive enhancement client script served at /ui.js (CSP script-src 'self')."""

SCRIPT = """
(function () {
  "use strict";

  var form = document.querySelector('form[data-async="true"]');
  var box = document.getElementById("progress-box");
  if (!form || !box || !window.fetch || !window.URLSearchParams) return;

  var btn = form.querySelector('button[type="submit"]');
  var originalBtnText = btn ? btn.textContent : "";
  var timerId = null;
  var startedAt = 0;

  function clearChildren(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function renderError(message) {
    if (timerId) { clearInterval(timerId); timerId = null; }
    box.hidden = false;
    box.className = "progress-box progress-error";
    clearChildren(box);
    var title = document.createElement("b");
    title.textContent = "요청을 완료하지 못했습니다";
    var p = document.createElement("p");
    p.textContent = message;
    box.appendChild(title);
    box.appendChild(p);
    if (btn) { btn.disabled = false; btn.textContent = originalBtnText; }
  }

  function renderProgress(steps, elapsedSec) {
    box.hidden = false;
    box.className = "progress-box";
    clearChildren(box);

    var head = document.createElement("div");
    head.className = "progress-head";
    var spin = document.createElement("span");
    spin.className = "spinner";
    spin.setAttribute("aria-hidden", "true");
    var label = document.createElement("b");
    label.textContent = "근거 검색 · 기획 · 독립 검증 진행 중";
    var clock = document.createElement("small");
    clock.className = "muted";
    clock.textContent = "경과 " + elapsedSec + "초";
    head.appendChild(spin);
    head.appendChild(label);
    head.appendChild(clock);
    box.appendChild(head);

    var list = document.createElement("ol");
    list.className = "progress-steps";
    if (!steps || !steps.length) {
      var waiting = document.createElement("li");
      waiting.textContent = "입력 및 기준일 검증 시작 중...";
      list.appendChild(waiting);
    } else {
      steps.forEach(function (step) {
        var li = document.createElement("li");
        var name = document.createElement("b");
        name.textContent = step.label || step.node || "실행 단계";
        var badge = document.createElement("span");
        badge.className = "badge";
        badge.textContent = step.status_label || step.status || "완료";
        li.appendChild(name);
        li.appendChild(badge);
        if (step.detail) {
          var detail = document.createElement("small");
          detail.textContent = step.detail;
          li.appendChild(detail);
        }
        list.appendChild(li);
      });
    }
    box.appendChild(list);
  }

  function pollJob(jobUrl) {
    fetch(jobUrl, { headers: { "Accept": "application/json" }, credentials: "same-origin" })
      .then(function (res) { return res.json().then(function (data) { return { ok: res.ok, data: data }; }); })
      .then(function (reply) {
        if (!reply.ok) {
          renderError((reply.data && reply.data.error) || "작업 상태를 확인하지 못했습니다.");
          return;
        }
        var data = reply.data || {};
        var elapsed = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
        renderProgress(data.steps || [], elapsed);
        if (data.status === "done" && data.result_url) {
          if (timerId) { clearInterval(timerId); timerId = null; }
          window.location.assign(data.result_url);
          return;
        }
        if (data.status === "error") {
          renderError(data.error || "기획안을 만들지 못했습니다.");
          return;
        }
        setTimeout(function () { pollJob(jobUrl); }, 700);
      })
      .catch(function () {
        renderError("로컬 서버와 연결이 끊어졌습니다. 페이지를 새로고침해 주세요.");
      });
  }

  form.addEventListener("submit", function (evt) {
    evt.preventDefault();
    if (btn) { btn.disabled = true; btn.textContent = "기획안 생성 중..."; }
    startedAt = Date.now();
    renderProgress([], 0);
    if (timerId) clearInterval(timerId);
    timerId = setInterval(function () {
      var clock = box.querySelector(".progress-head small");
      if (clock) clock.textContent = "경과 " + Math.max(0, Math.floor((Date.now() - startedAt) / 1000)) + "초";
    }, 1000);

    var params = new URLSearchParams(new FormData(form));
    fetch(form.action, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json"
      },
      credentials: "same-origin",
      body: params.toString()
    })
      .then(function (res) { return res.json().then(function (data) { return { status: res.status, data: data }; }); })
      .then(function (reply) {
        if (reply.status === 202 && reply.data && reply.data.job_url) {
          pollJob(reply.data.job_url);
          return;
        }
        if (reply.data && reply.data.result_url) {
          window.location.assign(reply.data.result_url);
          return;
        }
        renderError((reply.data && reply.data.error) || "요청을 처리하지 못했습니다.");
      })
      .catch(function () {
        renderError("요청 전송 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.");
      });
  });
})();
"""
