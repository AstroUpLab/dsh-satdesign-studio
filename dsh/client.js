/**
 * DeepSeek Harness (DSH) Web Client Slot Extension for SatDesign Studio.
 *
 * Embeds SatDesign Studio's 3D WebGL Workbench (`/?embed=dsh` — chat sidebar hidden
 * so it pairs natively with DSH's own chat panel!) into the DSH Web UI workspace.
 */

export const name = "satdesign-studio-client";

export function createWorkbenchIframe(port = 8786, host = "127.0.0.1") {
  const iframe = document.createElement("iframe");
  iframe.src = `http://${host}:${port}/?embed=dsh`;
  iframe.title = "SatDesign Studio 3D Spacecraft Workbench";
  iframe.style.width = "100%";
  iframe.style.height = "100%";
  iframe.style.border = "0";
  iframe.style.background = "#09090b";
  iframe.allow = "fullscreen";
  return iframe;
}

export function apply(ctx, config = {}) {
  const host = config.host || "127.0.0.1";
  const port = Number(config.port || 8786);

  // Register a clean WebGL Workbench panel in DSH Web UI when the host exposes a slot/panel registry
  const panelSpec = {
    id: "satdesign-workbench",
    title: "SatDesign 3D",
    icon: "satellite",
    render: () => createWorkbenchIframe(port, host),
  };

  if (ctx?.ui?.registerPanel) {
    ctx.ui.registerPanel(panelSpec);
  } else if (ctx?.slot?.register) {
    ctx.slot.register("workbench", panelSpec);
  }
}
