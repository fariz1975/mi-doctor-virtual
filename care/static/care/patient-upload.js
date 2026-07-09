document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("#patient-send-form");
  if (!form) return;

  const cameraInput = form.querySelector("#id_camera_file");
  const documentInput = form.querySelector("#id_document_file");
  const audioInput = form.querySelector("#id_audio_file");
  const selectedUpload = form.querySelector("#selected-upload");
  const recordButton = form.querySelector("[data-record-button]");
  const audioStatus = form.querySelector("[data-audio-status]");
  const audioPreview = form.querySelector("[data-audio-preview]");

  const showSelectedFiles = () => {
    const names = [cameraInput, documentInput]
      .filter((input) => input && input.files.length)
      .map((input) => input.files[0].name);
    selectedUpload.textContent = names.length
      ? `Listo para enviar: ${names.join(" y ")}`
      : "Todavía no ha elegido una foto o documento.";
  };

  cameraInput?.addEventListener("change", showSelectedFiles);
  documentInput?.addEventListener("change", showSelectedFiles);

  const showAudioPreview = (file, message) => {
    if (!file) return;
    if (audioPreview.dataset.objectUrl) {
      URL.revokeObjectURL(audioPreview.dataset.objectUrl);
    }
    const objectUrl = URL.createObjectURL(file);
    audioPreview.dataset.objectUrl = objectUrl;
    audioPreview.src = objectUrl;
    audioPreview.hidden = false;
    audioStatus.textContent = message;
  };

  audioInput?.addEventListener("change", () => {
    if (audioInput.files.length) {
      showAudioPreview(audioInput.files[0], "Audio listo para enviar.");
    }
  });

  if (!recordButton || !audioInput) return;
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    recordButton.disabled = true;
    recordButton.textContent = "Grabación no disponible";
    audioStatus.textContent = "Puede elegir un audio ya guardado.";
    return;
  }

  let recorder = null;
  let stream = null;
  let chunks = [];

  const stopTracks = () => {
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
  };

  recordButton.addEventListener("click", async () => {
    if (recorder?.state === "recording") {
      recorder.stop();
      return;
    }

    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredTypes = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
      const mimeType = preferredTypes.find((type) => MediaRecorder.isTypeSupported(type));
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      chunks = [];

      recorder.addEventListener("dataavailable", (event) => {
        if (event.data.size) chunks.push(event.data);
      });

      recorder.addEventListener("stop", () => {
        const recordingType = recorder.mimeType || "audio/webm";
        const extension = recordingType.includes("mp4") ? "m4a" : "webm";
        const blob = new Blob(chunks, { type: recordingType });
        const file = new File([blob], `explicacion-${Date.now()}.${extension}`, {
          type: recordingType,
        });
        const transfer = new DataTransfer();
        transfer.items.add(file);
        audioInput.files = transfer.files;
        showAudioPreview(file, "Explicación grabada y lista para enviar.");
        recordButton.textContent = "Grabar de nuevo";
        recordButton.classList.remove("is-recording");
        stopTracks();
      });

      recorder.start();
      recordButton.textContent = "Detener grabación";
      recordButton.classList.add("is-recording");
      audioStatus.textContent = "Grabando... hable con claridad.";
    } catch (error) {
      stopTracks();
      audioStatus.textContent = "No se pudo usar el micrófono. Puede elegir un audio guardado.";
    }
  });

  window.addEventListener("beforeunload", stopTracks);
});
