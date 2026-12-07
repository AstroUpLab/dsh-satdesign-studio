/**
 * DeepSeek Harness (dsh >= 0.2.0) Browser Client Module for SatDesign Studio.
 *
 * Uses DSH's native `window.__ModuleLoader__.load` contract + `sidebarRightTabs`
 * (`priority: "extension"`, `guide` entry in the Start panel) + `sidebarRight`
 * auto-expand (`openTab("satdesign-3d")` once per mounted session) + `slots` so
 * the live 8K Earth PBR & 16x16 Thermal CAE 3D workbench opens automatically
 * alongside the DSH Agent chat.
 */
(function () {
  function factory(require) {
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });

    var React = null;
    try {
      React = require("react");
    } catch (_e) {
      React = null;
    }

    var TAB_ID = "dsh-satdesign-studio";
    var TAB_KIND = "satdesign-3d";
    var inject = ["sidebarRight", "sidebarRightTabs", "slots"];

    function SatIcon(props) {
      if (!React || typeof React.createElement !== "function") return null;
      var size = (props && props.size) || 20;
      return React.createElement(
        "svg",
        {
          width: size,
          height: size,
          viewBox: "0 0 24 24",
          fill: "none",
          stroke: "currentColor",
          strokeWidth: "1.8",
          strokeLinecap: "round",
          strokeLinejoin: "round",
          style: { color: "#38bdf8" },
        },
        React.createElement("rect", { x: "9", y: "9", width: "6", height: "6", rx: "1" }),
        React.createElement("rect", { x: "2", y: "10", width: "5", height: "4", rx: "0.5" }),
        React.createElement("rect", { x: "17", y: "10", width: "5", height: "4", rx: "0.5" }),
        React.createElement("line", { x1: "7", y1: "12", x2: "9", y2: "12" }),
        React.createElement("line", { x1: "15", y1: "12", x2: "17", y2: "12" }),
        React.createElement("path", { d: "M12 15v3" }),
        React.createElement("path", { d: "M9.5 19.5a3.5 3.5 0 0 0 5 0" })
      );
    }

    function makeIframeElement(url) {
      if (!React || typeof React.createElement !== "function") return null;
      return React.createElement(
        "div",
        {
          style: {
            width: "100%",
            height: "100%",
            display: "flex",
            flexDirection: "column",
            background: "#09090b",
          },
        },
        React.createElement("iframe", {
          src: url,
          title: "SatDesign Studio 3D Spacecraft Workbench",
          style: {
            width: "100%",
            height: "100%",
            border: "0",
            flex: "1 1 auto",
            background: "#09090b",
          },
          allow: "fullscreen",
        })
      );
    }

    function resolveSidecarHost(configHost) {
      var pageHost =
        typeof window !== "undefined" && window.location && window.location.hostname
          ? window.location.hostname
          : "127.0.0.1";
      if (!configHost || configHost === "0.0.0.0" || configHost === "127.0.0.1" || configHost === "localhost") {
        return pageHost;
      }
      return configHost;
    }

    function apply(ctx, config) {
      var cfg = config || {};
      var host = resolveSidecarHost(cfg.host);
      var port = Number(cfg.port || 8786);
      var autoExpand = cfg.autoExpand !== false;
      var proto =
        typeof window !== "undefined" && window.location && window.location.protocol === "https:"
          ? "https:"
          : "http:";
      var embedUrl = proto + "//" + host + ":" + port + "/?embed=dsh";

      try {
        if (ctx.sidebarRightTabs && typeof ctx.sidebarRightTabs.register === "function") {
          var regType = function () {
            return ctx.sidebarRightTabs.register({
              id: TAB_ID,
              kind: TAB_KIND,
              multiple: false,
              priority: "extension",
              keepMounted: true,
              title: function () {
                return "SatDesign 3D";
              },
              guide: [
                {
                  id: "open",
                  order: 25,
                  title: function () {
                    return "SatDesign 3D";
                  },
                  description: function () {
                    return "Open live 8K Earth PBR & 16×16 Thermal CAE spacecraft workbench";
                  },
                  icon: SatIcon,
                },
              ],
            });
          };
          if (typeof ctx.effect === "function") {
            ctx.effect(regType, "dsh-satdesign-studio.tab-type");
          } else {
            regType();
          }
        }

        if (ctx.slots && typeof ctx.slots.inject === "function" && React) {
          var BodyComponent = function () {
            return makeIframeElement(embedUrl);
          };
          var TitleComponent = function () {
            return React.createElement("span", null, "SatDesign 3D");
          };
          var regBody = function () {
            return ctx.slots.inject("sidebar.right.pane.tab", function () {
              return ctx.slots.register({ name: "sidebar.right.pane.tab", key: TAB_ID }, BodyComponent);
            });
          };
          var regTitle = function () {
            return ctx.slots.inject("sidebar.right.pane.tab.title", function () {
              return ctx.slots.register({ name: "sidebar.right.pane.tab.title", key: TAB_ID }, TitleComponent);
            });
          };
          if (typeof ctx.effect === "function") {
            ctx.effect(regBody, "dsh-satdesign-studio.tab-body");
            ctx.effect(regTitle, "dsh-satdesign-studio.tab-title");
          } else {
            regBody();
            regTitle();
          }
        }

        // Politely auto-expand the right sidebar & open `SatDesign 3D` once per mounted session
        if (
          autoExpand &&
          ctx.sidebarRight &&
          ctx.sidebarRight.mounted &&
          typeof ctx.sidebarRight.openTab === "function"
        ) {
          var openedSessions = new Set();
          var timers = [];

          var tryOpenForSession = function (sessionId, attempt) {
            if (!sessionId || openedSessions.has(sessionId)) return;
            var cur = ctx.sidebarRight.mounted.getSnapshot();
            if (cur !== sessionId) return;
            try {
              // If already expanded with another tab active, still open SatDesign 3D cleanly
              ctx.sidebarRight.openTab(TAB_KIND);
              openedSessions.add(sessionId);
            } catch (_err) {
              // Session's right-sidebar store may still be committing its first React render
              if (attempt < 5) {
                var tid = setTimeout(function () {
                  tryOpenForSession(sessionId, attempt + 1);
                }, 220 * (attempt + 1));
                timers.push(tid);
              }
            }
          };

          var scheduleForCurrent = function () {
            var sid = ctx.sidebarRight.mounted.getSnapshot();
            if (!sid || openedSessions.has(sid)) return;
            var tid = setTimeout(function () {
              tryOpenForSession(sid, 0);
            }, 180);
            timers.push(tid);
          };

          var setupAutoExpand = function () {
            var unsub =
              typeof ctx.sidebarRight.mounted.subscribe === "function"
                ? ctx.sidebarRight.mounted.subscribe(scheduleForCurrent)
                : null;
            scheduleForCurrent();
            return function () {
              if (typeof unsub === "function") unsub();
              for (var i = 0; i < timers.length; i++) clearTimeout(timers[i]);
              timers.length = 0;
            };
          };

          if (typeof ctx.effect === "function") {
            ctx.effect(setupAutoExpand, "dsh-satdesign-studio.auto-expand");
          } else {
            setupAutoExpand();
          }
        }
      } catch (err) {
        if (typeof console !== "undefined" && console.warn) {
          console.warn("[dsh-satdesign-studio] client panel registration skipped:", err);
        }
      }
    }

    exports.apply = apply;
    exports.inject = inject;
    return module.exports;
  }

  if (typeof window !== "undefined" && window.__ModuleLoader__ && typeof window.__ModuleLoader__.load === "function") {
    window.__ModuleLoader__.load({
      id: "dsh-satdesign-studio",
      factory: factory,
    });
  }
})();
