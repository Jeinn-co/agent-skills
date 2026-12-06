const reportServerToken = __REPORT_TOKEN__;

// A tab may outlive its report process. Reload only once its replacement is serving.
const watchReportServer = canReload => {
  let checking = false;
  const check = async () => {
    if (document.hidden || checking || !canReload()) return;
    checking = true;
    try {
      const response = await fetch("/report-token", {signal: AbortSignal.timeout(2000)});
      if (!response.ok) return;
      const token = await response.text();
      if (!/^[a-f0-9]{64}$/.test(token) || token === reportServerToken || !canReload()) return;
      const page = await fetch(location.pathname, {signal: AbortSignal.timeout(2000)});
      if (page.ok && canReload()) location.reload();
    } catch (e) {
      // The port can be briefly unavailable while the new process binds it.
    } finally {
      checking = false;
    }
  };
  document.addEventListener("visibilitychange", check);
  setInterval(check, 3000);
};
