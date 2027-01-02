// The site's header: light and dark mode, and search.
//
// Loaded in <head>, so a mode picked earlier is set before the page is
// drawn (no flash). The page follows the device's setting until the visitor
// picks one with the header switch; the pick is kept on this device only.
//
// Search reads search-index.json (built by tools/build_web.py from
// web/calculators.json) the first time the box is used. A calculator
// matches when every word typed is found in its name, category, description
// or search words, or is one of the one-letter-short spellings the build
// lists for its words ("morgage" finds Mortgage). Nothing is sent anywhere.
//
// Bridge contract: NO arithmetic here (tests/host/web_host_test.py).
"use strict";

(function () {
  const root = document.documentElement;
  const KEY = "site-theme";

  function stored() {
    try {
      return window.localStorage.getItem(KEY);
    } catch (error) {
      return null;
    }
  }

  const picked = stored();
  if (picked === "dark" || picked === "light") {
    root.dataset.theme = picked;
  }

  function isDark() {
    if (root.dataset.theme) {
      return root.dataset.theme === "dark";
    }
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  function labelSwitch(button) {
    button.textContent = isDark() ? "Light mode" : "Dark mode";
    button.setAttribute("aria-pressed", isDark() ? "true" : "false");
  }

  function setUpSwitch() {
    for (const button of document.querySelectorAll(".theme-switch")) {
      labelSwitch(button);
      button.addEventListener("click", () => {
        const next = isDark() ? "light" : "dark";
        root.dataset.theme = next;
        try {
          window.localStorage.setItem(KEY, next);
        } catch (error) {
          // Private browsing: the pick lasts for this page only.
        }
        labelSwitch(button);
      });
    }
  }

  let index = null;

  function loadIndex(base) {
    if (!index) {
      index = fetch(base + "search-index.json").then((response) => response.json());
    }
    return index;
  }

  function words(text) {
    return text.toLowerCase().split(" ").filter((word) => word !== "");
  }

  function matches(item, query) {
    for (const word of query) {
      if (!item.text.includes(word) && !item.near.includes(word)) {
        return false;
      }
    }
    return true;
  }

  function setUpSearch(form) {
    const input = form.querySelector("input[type=search]");
    const list = form.querySelector(".search-results");
    const base = form.dataset.root || "";

    function close() {
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
    }

    function selected() {
      return list.querySelector("a[aria-selected=true]");
    }

    function select(link) {
      const current = selected();
      if (current) {
        current.setAttribute("aria-selected", "false");
      }
      if (link) {
        link.setAttribute("aria-selected", "true");
        link.scrollIntoView({ block: "nearest" });
      }
    }

    function show(found) {
      list.innerHTML = "";
      if (found.length === 0) {
        const none = document.createElement("li");
        none.className = "search-empty";
        none.textContent = "No calculator matches yet. Try other words, or suggest one at the bottom of the page.";
        list.appendChild(none);
      }
      for (const item of found) {
        const row = document.createElement("li");
        const link = document.createElement("a");
        link.href = base + item.url;
        link.setAttribute("role", "option");
        link.setAttribute("aria-selected", "false");
        link.textContent = item.name;
        const note = document.createElement("small");
        note.textContent = item.category + " \u00b7 " + item.blurb;
        link.appendChild(note);
        row.appendChild(link);
        list.appendChild(row);
      }
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }

    input.addEventListener("input", () => {
      const query = words(input.value);
      if (query.length === 0) {
        close();
        return;
      }
      loadIndex(base).then((data) => {
        if (words(input.value).join(" ") !== query.join(" ")) {
          return;
        }
        const byName = [];
        const others = [];
        for (const item of data.items) {
          if (matches(item, query)) {
            if (item.name.toLowerCase().includes(query[0])) {
              byName.push(item);
            } else {
              others.push(item);
            }
          }
        }
        show(byName.concat(others));
      }).catch(() => {
        close();
      });
    });

    input.addEventListener("keydown", (event) => {
      const current = selected();
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (!current) {
          select(list.querySelector("a"));
        } else if (current.parentElement.nextElementSibling) {
          select(current.parentElement.nextElementSibling.querySelector("a"));
        }
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        if (current && current.parentElement.previousElementSibling) {
          select(current.parentElement.previousElementSibling.querySelector("a"));
        }
      } else if (event.key === "Escape") {
        close();
      }
    });

    form.addEventListener("submit", (event) => {
      const link = selected() || list.querySelector("a");
      if (link) {
        event.preventDefault();
        window.location.href = link.href;
      }
    });

    document.addEventListener("click", (event) => {
      if (!form.contains(event.target)) {
        close();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    setUpSwitch();
    for (const form of document.querySelectorAll("form.search")) {
      setUpSearch(form);
    }
  });
})();
