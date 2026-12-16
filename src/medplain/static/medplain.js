/* Run sheet. The server sends the whole plan at the end of the POST, so the
   stage rail advances on a timer against the pipeline's known steps. It is
   labelled as an estimate in the page; nothing here pretends to be a live feed. */

(function () {
  var assignmentDialog = document.getElementById("assignment-dialog");
  var openAssignment = document.getElementById("open-assignment");
  var closeAssignment = document.getElementById("close-assignment");
  if (assignmentDialog && openAssignment) {
    openAssignment.addEventListener("click", function () {
      assignmentDialog.showModal();
      var name = document.getElementById("patient-name");
      if (name) {
        name.focus();
      }
    });
    if (closeAssignment) {
      closeAssignment.addEventListener("click", function () {
        assignmentDialog.close();
      });
    }
  }

  var form = document.getElementById("run-form");
  var sheet = document.getElementById("run-sheet");
  if (!form || !sheet) {
    return;
  }

  var intake = form.closest(".intake");
  var button = document.getElementById("go");
  var clock = document.getElementById("elapsed");
  var meter = document.getElementById("meter");
  var status = document.getElementById("run-status");
  var translate = document.getElementById("translate");
  var stages = Array.prototype.slice.call(sheet.querySelectorAll(".stage"));
  var sourceLine = document.getElementById("run-source");

  var STEP_MS = [0, 3500, 12000, 22000, 36000];
  var EXPECTED_MS = 60000;
  var startedAt = 0;
  var ticker = null;
  var current = -1;

  function mmss(ms) {
    var total = Math.floor(ms / 1000);
    var m = Math.floor(total / 60);
    var s = total % 60;
    return m + ":" + (s < 10 ? "0" + s : "" + s);
  }

  function paint(elapsed) {
    clock.textContent = mmss(elapsed);
    var share = Math.min(elapsed / EXPECTED_MS, 0.97);
    meter.style.width = (share * 100).toFixed(1) + "%";

    var index = 0;
    for (var i = 0; i < STEP_MS.length; i += 1) {
      if (elapsed >= STEP_MS[i]) {
        index = i;
      }
    }
    if (index === current) {
      return;
    }
    current = index;

    stages.forEach(function (stage, position) {
      var skipped = stage.hasAttribute("data-optional") && translate && !translate.checked;
      var label = stage.querySelector(".stage__state");
      if (skipped) {
        stage.setAttribute("data-state", "skipped");
        label.textContent = "Skipped";
        return;
      }
      if (position < index) {
        stage.setAttribute("data-state", "done");
        label.textContent = "Done";
      } else if (position === index) {
        stage.setAttribute("data-state", "active");
        label.textContent = "Working";
      } else {
        stage.setAttribute("data-state", "pending");
        label.textContent = "Waiting";
      }
    });

    var active = stages[index];
    var name = active ? active.querySelector(".stage__name").textContent : "";
    var total = stages.filter(function (stage) {
      return stage.getAttribute("data-state") !== "skipped";
    }).length;
    status.textContent = "Step " + (index + 1) + " of " + total + ", estimated: " + name + ".";
  }

  form.addEventListener("submit", function (event) {
    if (form.getAttribute("data-running") === "1") {
      event.preventDefault();
      return;
    }
    form.setAttribute("data-running", "1");
    if (button) {
      button.disabled = true;
      button.textContent = "Working, do not resubmit";
      button.setAttribute("aria-busy", "true");
    }
    if (intake) {
      intake.hidden = true;
    }
    sheet.hidden = false;
    var typed = document.getElementById("summary");
    if (sourceLine && typed) {
      var words = typed.value.trim().split(/\s+/).filter(Boolean).length;
      sourceLine.textContent = "Pasted summary, " + words + " words";
    }
    startedAt = Date.now();
    paint(0);
    ticker = window.setInterval(function () {
      paint(Date.now() - startedAt);
    }, 500);
    window.scrollTo(0, 0);
  });

  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      if (ticker) {
        window.clearInterval(ticker);
      }
      form.removeAttribute("data-running");
      if (button) {
        button.disabled = false;
        button.textContent = "Generate plan";
        button.removeAttribute("aria-busy");
      }
      if (intake) {
        intake.hidden = false;
      }
      sheet.hidden = true;
    }
  });
})();
