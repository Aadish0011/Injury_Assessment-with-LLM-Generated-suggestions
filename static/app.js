document.addEventListener("DOMContentLoaded", () => {
  const svgObject = document.querySelector("object");
  const selectedParts = new Set();

  function updateInputBodyParts() {
    const inputField = document.querySelector('[data-question="Which body part(s) are affected?"]').querySelector('.answer-input');
    const current = new Set(inputField.value.split(',').map(s => s.trim()).filter(s => s.length));
    selectedParts.forEach(p => current.add(p));
    inputField.value = Array.from(current).join(', ');
  }

  function toggleHighlight(element) {
    if (!element) return;
    const partId = element.id;
    if (selectedParts.has(partId)) {
      selectedParts.delete(partId);
      element.style.fill = element.getAttribute('data-original-fill') || "#f0ebe6";
    } else {
      selectedParts.add(partId);
      element.style.fill = "#ff4d4d";
    }
    updateInputBodyParts();
  }

  function initSvgClicks() {
    if (!svgObject.contentDocument) return;
    svgObject.contentDocument.querySelectorAll("[id]").forEach(part => {
      if (!part.hasAttribute('data-original-fill')) {
        part.setAttribute('data-original-fill', part.style.fill || "#f0ebe6");
      }
      part.style.cursor = "pointer";
      part.addEventListener("click", () => toggleHighlight(part));
    });
  }
  svgObject.addEventListener("load", initSvgClicks);

  let recognition;
  if ('webkitSpeechRecognition' in window || 'SpeechRecognition' in window) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    recognition = new SR();
    recognition.lang = 'en-US';
    recognition.interimResults = false;
  }

  document.querySelectorAll(".voice-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!recognition) {
        alert("Voice not supported in this browser.");
        return;
      }
      btn.classList.add("active");
      const indicator = btn.nextElementSibling;
      indicator.style.display = "inline";
      recognition.start();
      const inputField = btn.previousElementSibling;
      recognition.onresult = (e) => {
        inputField.value = e.results[0][0].transcript;
        if (btn.closest(".question-block").dataset.question === "Which body part(s) are affected?") {
          const newParts = e.results[0][0].transcript.toLowerCase().split(/,|\band\b/).map(s => s.trim());
          newParts.forEach(p => selectedParts.add(p));
          updateInputBodyParts();
        }
      };
      recognition.onend = () => {
        btn.classList.remove("active");
        indicator.style.display = "none";
      };
      recognition.onerror = () => {
        btn.classList.remove("active");
        indicator.style.display = "none";
      };
    });
  });

  const loader = document.getElementById("loader");
  const submitBtn = document.querySelector("button[type='submit']");
  document.getElementById("qa-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    loader.style.display = "block";
    submitBtn.disabled = true;
    const answers = {};
    document.querySelectorAll(".question-block").forEach(block => {
      const q = block.dataset.question;
      const ans = block.querySelector(".answer-input").value;
      answers[q] = ans;
    });
    const res = await fetch("/assess_pain", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers: answers, selected_regions: Array.from(selectedParts) })
    });
    const data = await res.json();
    loader.style.display = "none";
    submitBtn.disabled = false;

    document.getElementById("result").innerHTML = `
      <div class="risk-indicator risk-${data.risk_level.toLowerCase()}">
        <span class="icon">${data.risk_level === "Low" ? "🟢" : data.risk_level === "Medium" ? "🟠" : "🔴"}</span>
        Risk Level: <span>${data.risk_level}</span> (Score: ${data.risk_score})
      </div>
      <div><b>Pain Location(s):</b> ${data.pain_location}</div>
      <div><b>Pain Type:</b> ${data.pain_type}</div>
      <div><b>Duration (days):</b> ${data.duration_days}</div>
      <div><b>Category:</b> ${data.category}</div>
      <div id="rule-recommendations">
        <h3>Recommendations</h3>
        <ul>${data.recommendations.map(r => `<li>${r}</li>`).join("")}</ul>
      </div>
      <div id="ai-advice-section">
        <h3>AI-Generated Advice</h3>
        <p>${data.ai_advice || "No AI advice available."}</p>
      </div>
    `;
  });
});
