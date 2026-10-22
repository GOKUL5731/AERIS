module.exports = async function waitForRuntime(base) {
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${base}/api/browser/status`, {signal: AbortSignal.timeout(1000)});
      if (response.ok && typeof (await response.json()).runtime_discovered === 'boolean') return;
    } catch {}
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  throw new Error(`Local runtime did not become ready at ${base}`);
};
