/**
 * DeepSeek Harness (dsh >= 0.2.0) Browser Client Module for SatDesign Studio.
 *
 * Uses DSH's native `window.__ModuleLoader__.load` contract so it works with zero
 * build step and mounts a `SatDesign 3D` tab inside DSH's Right Sidebar (displaying
 * `http://127.0.0.1:8786/?embed=dsh` with 2s auto-sync whenever DSH calls tools).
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

    var TAB_ID = "satdesign-3d";
    var inject = ["sidebarRightTabs", "slots"];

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

    function apply(ctx, config) {
      var cfg = config || {};
      var host = cfg.host || "127.0.0.1";
      var port = Number(cfg.port || 8786);
      var embedUrl = "http://" + host + ":" + port + "/?embed=dsh";

      try {
        if (ctx.sidebarRightTabs && typeof ctx.sidebarRightTabs.register === "function") {
          var regType = function () {
            return ctx.sidebarRightTabs.register({
              id: TAB_ID,
              kind: "plugin",
              multiple: false,
              priority: "plugin",
              title: function () {
                return "SatDesign 3D";
              },
              keepMounted: true,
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
            return React.createElement("span", null, "🛰️ SatDesign 3D");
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
