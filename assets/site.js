/* Grundnorm Daily — Theme Toggle, Trilingual Switcher (EN/LT/RU), and Live Catalog Hydration */
(function () {
  "use strict";

  var SUPPORTED_LANGS = ["en", "lt", "ru"];
  var THEME_KEY = "gd_theme";
  var LANG_KEY = "gd_lang";

  var UI_STRINGS = {
    en: {
      navHome: "Home",
      navPrivacy: "Privacy",
      navTerms: "Terms",
      navCatalog: "Catalog",
      skipToContent: "Skip to content",
      toggleToDark: "Switch to dark theme",
      toggleToLight: "Switch to light theme",
      footerCopy: "© 2026 Grundnorm Daily · Lithuania, EU",
      footerGitHub: "GitHub",
      footerContact: "Contact",
      pubWord: "publications",
      podWord: "podcasts",
      totalWord: "total",
      catalogError: "Unable to load live catalog counts. View catalog.json directly.",
      titles: {
        home: "Grundnorm Daily — Calm Multilingual Reader, Podcast Hub & Study Desk",
        privacy: "Privacy Policy — Grundnorm Daily",
        terms: "Terms of Service — Grundnorm Daily"
      }
    },
    lt: {
      navHome: "Pradžia",
      navPrivacy: "Privatumas",
      navTerms: "Sąlygos",
      navCatalog: "Katalogas",
      skipToContent: "Pereiti prie turinio",
      toggleToDark: "Perjungti į tamsiąją temą",
      toggleToLight: "Perjungti į šviesiąją temą",
      footerCopy: "© 2026 „Grundnorm Daily“ · Lietuva, ES",
      footerGitHub: "GitHub",
      footerContact: "Kontaktai",
      pubWord: "leidinių",
      podWord: "tinklalaidžių",
      totalWord: "iš viso",
      catalogError: "Nepavyko įkelti katalogo skaičių. Atidarykite catalog.json tiesiogiai.",
      titles: {
        home: "Grundnorm Daily — Daugiakalbė skaityklė, tinklalaidės ir žodyno stalas",
        privacy: "Privatumo politika — Grundnorm Daily",
        terms: "Naudojimosi sąlygos — Grundnorm Daily"
      }
    },
    ru: {
      navHome: "Главная",
      navPrivacy: "Приватность",
      navTerms: "Условия",
      navCatalog: "Каталог",
      skipToContent: "Перейти к содержанию",
      toggleToDark: "Переключить на тёмную тему",
      toggleToLight: "Переключить на светлую тему",
      footerCopy: "© 2026 Grundnorm Daily · Литва, ЕС",
      footerGitHub: "GitHub",
      footerContact: "Контакты",
      pubWord: "изданий",
      podWord: "подкастов",
      totalWord: "всего",
      catalogError: "Не удалось загрузить статистику каталога. Откройте catalog.json напрямую.",
      titles: {
        home: "Grundnorm Daily — Многоязычный ридер, подкасты и словарь",
        privacy: "Политика конфиденциальности — Grundnorm Daily",
        terms: "Условия использования — Grundnorm Daily"
      }
    }
  };

  var DATE_LOCALES = {
    en: "en-GB",
    lt: "lt-LT",
    ru: "ru-RU"
  };

  function safeGet(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  }

  function safeSet(key, val) {
    try {
      window.localStorage.setItem(key, val);
    } catch (_) {
      // Ignore storage restrictions (e.g. private browsing)
    }
  }

  function normalizeLang(raw) {
    if (!raw) return null;
    var code = String(raw).toLowerCase().slice(0, 2);
    return SUPPORTED_LANGS.indexOf(code) !== -1 ? code : null;
  }

  function detectInitialLang() {
    try {
      var params = new URLSearchParams(window.location.search);
      var fromUrl = normalizeLang(params.get("lang"));
      if (fromUrl) {
        safeSet(LANG_KEY, fromUrl);
        return fromUrl;
      }
    } catch (_) {
      // Ignore malformed URLSearchParams
    }
    var saved = normalizeLang(safeGet(LANG_KEY));
    if (saved) return saved;

    var navLangs = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language];
    for (var i = 0; i < navLangs.length; i++) {
      var match = normalizeLang(navLangs[i]);
      if (match) return match;
    }
    return "en";
  }

  function getSystemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function getActiveTheme() {
    var attr = document.documentElement.getAttribute("data-theme");
    if (attr === "light" || attr === "dark") return attr;
    var saved = safeGet(THEME_KEY);
    if (saved === "light" || saved === "dark") return saved;
    return getSystemTheme();
  }

  function updateThemeMeta(theme) {
    var meta = document.querySelector('meta[name="theme-color"]:not([media])');
    if (!meta) {
      meta = document.createElement("meta");
      meta.setAttribute("name", "theme-color");
      document.head.appendChild(meta);
    }
    meta.setAttribute("content", theme === "dark" ? "#09090B" : "#FAF9F6");
  }

  function updateThemeButtonLabel() {
    var btn = document.getElementById("theme-toggle");
    if (!btn) return;
    var lang = document.documentElement.getAttribute("data-lang") || "en";
    var strings = UI_STRINGS[lang] || UI_STRINGS.en;
    var theme = getActiveTheme();
    var label = theme === "dark" ? strings.toggleToLight : strings.toggleToDark;
    btn.setAttribute("aria-label", label);
    btn.setAttribute("title", label);
  }

  function applyTheme(theme, persist) {
    document.documentElement.setAttribute("data-theme", theme);
    if (persist) {
      safeSet(THEME_KEY, theme);
    }
    updateThemeMeta(theme);
    updateThemeButtonLabel();
  }

  function applyLanguage(lang, persist) {
    if (SUPPORTED_LANGS.indexOf(lang) === -1) lang = "en";
    document.documentElement.setAttribute("data-lang", lang);
    document.documentElement.setAttribute("lang", lang);
    if (persist) {
      safeSet(LANG_KEY, lang);
    }

    var strings = UI_STRINGS[lang] || UI_STRINGS.en;
    var pageKey = document.body ? document.body.getAttribute("data-page") : null;
    if (pageKey && strings.titles[pageKey]) {
      document.title = strings.titles[pageKey];
    }

    var i18nNodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < i18nNodes.length; i++) {
      var node = i18nNodes[i];
      var key = node.getAttribute("data-i18n");
      if (strings[key]) {
        node.textContent = strings[key];
      }
    }

    var langBtns = document.querySelectorAll(".lang-btn[data-set-lang]");
    for (var j = 0; j < langBtns.length; j++) {
      var b = langBtns[j];
      b.setAttribute("aria-pressed", b.getAttribute("data-set-lang") === lang ? "true" : "false");
    }

    updateThemeButtonLabel();
  }

  function formatDateForLang(isoString, lang) {
    if (!isoString) return "—";
    var date = new Date(isoString);
    if (isNaN(date.getTime())) return isoString;
    try {
      return new Intl.DateTimeFormat(DATE_LOCALES[lang] || "en-GB", {
        year: "numeric",
        month: "short",
        day: "numeric",
        timeZone: "UTC"
      }).format(date);
    } catch (_) {
      return isoString.slice(0, 10);
    }
  }

  function hydrateCatalog(catalog) {
    var sources = Array.isArray(catalog.sources) ? catalog.sources : [];
    var tracks = Array.isArray(catalog.tracks) ? catalog.tracks : [];
    var languages = Array.isArray(catalog.languages) ? catalog.languages : [];

    var articleCount = 0;
    var podcastCount = 0;
    var byTrack = {};

    for (var t = 0; t < tracks.length; t++) {
      byTrack[tracks[t].id] = { articles: 0, podcasts: 0 };
    }

    for (var i = 0; i < sources.length; i++) {
      var s = sources[i];
      if (!byTrack[s.trackId]) {
        byTrack[s.trackId] = { articles: 0, podcasts: 0 };
      }
      if (s.type === "article") {
        articleCount++;
        byTrack[s.trackId].articles++;
      } else if (s.type === "podcast") {
        podcastCount++;
        byTrack[s.trackId].podcasts++;
      }
    }

    var totalCount = sources.length;

    function setLive(attr, value) {
      var nodes = document.querySelectorAll('[data-live="' + attr + '"]');
      for (var k = 0; k < nodes.length; k++) {
        nodes[k].textContent = String(value);
      }
    }

    setLive("articles", articleCount);
    setLive("podcasts", podcastCount);
    setLive("disciplines", tracks.length);
    setLive("languages", languages.length);
    setLive("total", totalCount);

    for (var lIdx = 0; lIdx < SUPPORTED_LANGS.length; lIdx++) {
      var lang = SUPPORTED_LANGS[lIdx];
      var formattedDate = formatDateForLang(catalog.updatedAt, lang);
      var dateNodes = document.querySelectorAll('.lang-pane[data-lang="' + lang + '"] [data-live="updatedAt"]');
      for (var d = 0; d < dateNodes.length; d++) {
        dateNodes[d].textContent = formattedDate;
      }

      var listEl = document.querySelector('.lang-pane[data-lang="' + lang + '"] [data-live-breakdown]');
      if (!listEl) continue;

      var strings = UI_STRINGS[lang] || UI_STRINGS.en;
      listEl.textContent = "";

      for (var tr = 0; tr < tracks.length; tr++) {
        var track = tracks[tr];
        var counts = byTrack[track.id] || { articles: 0, podcasts: 0 };
        var trackName = (track.names && (track.names[lang] || track.names.en)) || track.id;

        var li = document.createElement("li");
        li.className = "track-row";

        var nameWrap = document.createElement("span");
        nameWrap.className = "track-name-wrap";

        var dot = document.createElement("span");
        dot.className = "track-dot";
        dot.setAttribute("data-track", track.id);
        dot.setAttribute("aria-hidden", "true");

        var label = document.createElement("span");
        label.textContent = trackName;

        nameWrap.appendChild(dot);
        nameWrap.appendChild(label);

        var countWrap = document.createElement("span");
        countWrap.className = "track-counts";

        var artStrong = document.createElement("strong");
        artStrong.textContent = String(counts.articles);
        var podStrong = document.createElement("strong");
        podStrong.textContent = String(counts.podcasts);

        countWrap.appendChild(artStrong);
        countWrap.appendChild(document.createTextNode(" " + strings.pubWord + " · "));
        countWrap.appendChild(podStrong);
        countWrap.appendChild(document.createTextNode(" " + strings.podWord));

        li.appendChild(nameWrap);
        li.appendChild(countWrap);
        listEl.appendChild(li);
      }
    }
  }

  function loadCatalogIfPresent() {
    if (!document.querySelector("[data-live]")) return;

    fetch("./catalog.json", { cache: "no-cache" })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (data) {
        hydrateCatalog(data);
      })
      .catch(function () {
        for (var i = 0; i < SUPPORTED_LANGS.length; i++) {
          var lang = SUPPORTED_LANGS[i];
          var listEl = document.querySelector('.lang-pane[data-lang="' + lang + '"] [data-live-breakdown]');
          if (listEl) {
            listEl.textContent = "";
            var li = document.createElement("li");
            li.className = "track-row muted";
            li.textContent = UI_STRINGS[lang].catalogError;
            listEl.appendChild(li);
          }
        }
      });
  }

  function init() {
    var initialLang = detectInitialLang();
    applyLanguage(initialLang, false);

    var savedTheme = safeGet(THEME_KEY);
    if (savedTheme === "light" || savedTheme === "dark") {
      applyTheme(savedTheme, false);
    } else {
      updateThemeMeta(getSystemTheme());
      updateThemeButtonLabel();
    }

    var themeBtn = document.getElementById("theme-toggle");
    if (themeBtn) {
      themeBtn.addEventListener("click", function () {
        var next = getActiveTheme() === "dark" ? "light" : "dark";
        applyTheme(next, true);
      });
    }

    var langBtns = document.querySelectorAll(".lang-btn[data-set-lang]");
    for (var i = 0; i < langBtns.length; i++) {
      langBtns[i].addEventListener("click", function (ev) {
        var chosen = ev.currentTarget.getAttribute("data-set-lang");
        applyLanguage(chosen, true);
      });
    }

    if (window.matchMedia) {
      var mq = window.matchMedia("(prefers-color-scheme: dark)");
      var onChange = function () {
        if (!safeGet(THEME_KEY)) {
          updateThemeMeta(getSystemTheme());
          updateThemeButtonLabel();
        }
      };
      if (mq.addEventListener) {
        mq.addEventListener("change", onChange);
      }
    }

    loadCatalogIfPresent();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
