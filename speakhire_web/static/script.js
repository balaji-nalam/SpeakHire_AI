const boot = window.SPEAKHIRE_BOOT || { aiReady: false, dashboard: false };

if (boot.dashboard) {
  const state = {
    started: false,
    turnIndex: 0,
    history: [],
    recognition: null,
  };

  const elements = {
    trackSelect: document.getElementById("trackSelect"),
    levelSelect: document.getElementById("levelSelect"),
    focusSelect: document.getElementById("focusSelect"),
    startSessionBtn: document.getElementById("startSessionBtn"),
    micBtn: document.getElementById("micBtn"),
    stopVoiceBtn: document.getElementById("stopVoiceBtn"),
    answerInput: document.getElementById("answerInput"),
    sendAnswerBtn: document.getElementById("sendAnswerBtn"),
    conversationLog: document.getElementById("conversationLog"),
    appStatus: document.getElementById("appStatus"),
    providerPill: document.getElementById("providerPill"),
    confidenceScore: document.getElementById("confidenceScore"),
    clarityScore: document.getElementById("clarityScore"),
    wordCount: document.getElementById("wordCount"),
    fillerCount: document.getElementById("fillerCount"),
    strengthList: document.getElementById("strengthList"),
    improvementList: document.getElementById("improvementList"),
    sampleUpgrade: document.getElementById("sampleUpgrade"),
    speakToggle: document.getElementById("speakToggle"),
  };

  function appendMessage(role, text, type = role.toLowerCase()) {
    const wrapper = document.createElement("article");
    wrapper.className = `message ${type}`;
    const label = document.createElement("span");
    label.className = "label";
    label.textContent = role;
    const body = document.createElement("div");
    body.textContent = text;
    wrapper.append(label, body);
    elements.conversationLog.appendChild(wrapper);
    elements.conversationLog.scrollTop = elements.conversationLog.scrollHeight;
  }

  function speakText(text) {
    if (!elements.speakToggle.checked || !("speechSynthesis" in window)) {
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 1;
    utterance.pitch = 1;
    window.speechSynthesis.speak(utterance);
  }

  function setStatus(text) {
    elements.appStatus.textContent = text;
  }

  function updateProvider(provider) {
    elements.providerPill.textContent = provider;
  }

  function clearConversation() {
    elements.conversationLog.innerHTML = "";
    state.history = [];
    state.turnIndex = 0;
  }

  function updateFeedback(feedback) {
    elements.confidenceScore.textContent = feedback.confidenceScore;
    elements.clarityScore.textContent = feedback.clarityScore;
    elements.wordCount.textContent = feedback.wordCount;
    elements.fillerCount.textContent = feedback.fillerCount;

    elements.strengthList.innerHTML = "";
    feedback.strengths.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      elements.strengthList.appendChild(li);
    });

    elements.improvementList.innerHTML = "";
    feedback.improvements.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      elements.improvementList.appendChild(li);
    });

    elements.sampleUpgrade.textContent = `${feedback.verdict}. ${feedback.sampleUpgrade}`;
  }

  function currentSettings() {
    return {
      track: elements.trackSelect.value,
      level: elements.levelSelect.value,
      focus: elements.focusSelect.value,
    };
  }

  async function startSession() {
    clearConversation();
    setStatus("Starting your mock interview...");

    const response = await fetch("/api/interview/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(currentSettings()),
    });
    const data = await response.json();

    state.started = true;
    updateProvider(data.provider);
    appendMessage("Coach", data.intro, "assistant");
    appendMessage("Question", data.question, "assistant");
    state.history.push({ role: "assistant", content: data.intro });
    state.history.push({ role: "assistant", content: data.question });
    setStatus(`Session live with ${data.provider}. Speak or type your answer.`);
    speakText(`${data.intro} ${data.question}`);
  }

  async function submitAnswer() {
    const answer = elements.answerInput.value.trim();
    if (!answer) {
      setStatus("Please type or speak an answer first.");
      return;
    }

    if (!state.started) {
      await startSession();
    }

    appendMessage("You", answer, "user");
    state.history.push({ role: "user", content: answer });
    elements.answerInput.value = "";
    setStatus("Coach is reviewing your answer...");

    const response = await fetch("/api/interview/respond", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...currentSettings(),
        answer,
        turnIndex: state.turnIndex,
        history: state.history,
      }),
    });

    const data = await response.json();
    if (!response.ok) {
      setStatus(data.error || "Something went wrong.");
      return;
    }

    updateProvider(data.provider);
    appendMessage("Coach", data.coachReply, "assistant");
    appendMessage("Next Question", data.nextQuestion, "assistant");
    state.history.push({ role: "assistant", content: data.coachReply });
    state.history.push({ role: "assistant", content: data.nextQuestion });
    state.turnIndex += 1;
    updateFeedback(data.feedback);
    setStatus(`Feedback ready. ${data.provider} has prepared your next question.`);
    speakText(`${data.coachReply} ${data.nextQuestion}`);
  }

  function initMicrophone() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      elements.micBtn.disabled = true;
      setStatus("Browser speech recognition is not supported here. Type your answers instead.");
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onstart = () => {
      setStatus("Listening... speak your answer now.");
    };

    recognition.onresult = (event) => {
      let transcript = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        transcript += event.results[index][0].transcript;
      }
      elements.answerInput.value = transcript.trim();
    };

    recognition.onerror = () => {
      setStatus("Voice capture had a problem. Try again or type your answer.");
    };

    recognition.onend = () => {
      setStatus("Voice capture stopped. Review your text and send it.");
    };

    state.recognition = recognition;
  }

  elements.startSessionBtn.addEventListener("click", startSession);
  elements.sendAnswerBtn.addEventListener("click", submitAnswer);
  elements.micBtn.addEventListener("click", () => {
    if (state.recognition) {
      state.recognition.start();
    }
  });
  elements.stopVoiceBtn.addEventListener("click", () => {
    if (state.recognition) {
      state.recognition.stop();
    }
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setStatus("Voice stopped.");
  });
  elements.answerInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submitAnswer();
    }
  });

  initMicrophone();
  appendMessage(
    "System",
    boot.aiReady
      ? "Gemini is connected. Start a mock interview to practice English for job interviews."
      : "The dashboard is ready with local coaching fallback. Add a Gemini key for live AI coaching.",
    "system"
  );
}
