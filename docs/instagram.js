const english = document.documentElement.lang === "en";
const loadButton = document.querySelector("#load-instagram");
const preview = document.querySelector("#instagram-feed");
loadButton.hidden = false;
loadButton.addEventListener("click", () => {
  loadButton.disabled = true;
  const embed = document.createElement("blockquote");
  embed.className = "instagram-media";
  embed.dataset.instgrmPermalink = "https://www.instagram.com/promtguide.tr/?utm_source=ig_embed";
  embed.dataset.instgrmVersion = "14";
  const fallback = document.createElement("a");
  fallback.href = "https://www.instagram.com/promtguide.tr/";
  fallback.textContent = english ? "@promtguide.tr on Instagram" : "@promtguide.tr Instagram’da";
  embed.append(fallback);
  preview.append(embed);
  const script = document.createElement("script");
  script.src = "https://www.instagram.com/embed.js";
  script.async = true;
  script.addEventListener("error", () => {
    embed.before(english ? "The Instagram preview could not be loaded. You can open the profile directly." : "Instagram önizlemesi şu anda yüklenemedi. Profili doğrudan açabilirsin.");
  });
  document.head.append(script);
}, { once: true });
