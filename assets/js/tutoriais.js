"use strict";

document.querySelectorAll("article video").forEach((video) => {
  const status = video.closest("article").querySelector(".erro-midia");
  const track = video.querySelector("track");
  function atualizarStatus() {
    if (video.error) {
      status.textContent = "Não foi possível reproduzir este vídeo. Tente novamente ou baixe o MP4.";
    } else if (track.readyState === HTMLTrackElement.ERROR) {
      status.textContent = "Não foi possível carregar as legendas no player. Baixe o arquivo SRT para consultá-las.";
    } else {
      status.textContent = "";
    }
    status.hidden = !status.textContent;
  }
  video.addEventListener("error", atualizarStatus);
  video.addEventListener("loadeddata", atualizarStatus);
  track.addEventListener("error", atualizarStatus);
  track.addEventListener("load", atualizarStatus);
});
