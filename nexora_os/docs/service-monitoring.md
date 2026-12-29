# Local service and deployment alerts

Ask Aeris on Windows to “Check my backend on port 3000” for a one-time HTTP check, or “Monitor my backend on port 3000” for ongoing checks. The default path is /health. Other supported paths are /healthz, /ready, /readyz, /api/health and /status. For example, “Monitor localhost:3000/ready”. Use the same endpoint to stop, as in “Stop monitoring localhost:3000/ready”.

Aeris checks only the specified loopback HTTP address. Use an endpoint designed for a read-only GET. It sends no credentials and follows no redirects. A non-2xx response, malformed or oversized JSON response, connection failure or a recognized negative health flag fails the check. Keep JSON under 16 KiB. An endpoint returning 200 without a negative flag can still serve an older version or an error page. A health check alone cannot establish deployment success.

While background automations are enabled, Aeris checks each endpoint about every 30 seconds. Two consecutive failures produce an alert. The next healthy response produces a recovery alert. Ask “Show service history” for current results and the last ten changes. Checks resume when the Windows app runs. No monitoring takes place while the PC is off.

## Report local deployment outcomes

Say “Notify me when a deployment fails” and approve the local alerts. Connect a local deployment script by adding the following PowerShell lines immediately after its external deployment command. Use the absolute path to the nexora_os folder and replace portal with a short non-sensitive label. The example preserves the original deployment exit status.

```powershell
$deploymentExit = $LASTEXITCODE
$aerisRoot = 'C:\path\to\nexora_os'
& "$aerisRoot\venv\Scripts\python.exe" "$aerisRoot\scripts\report_deployment.py" portal $deploymentExit
exit $deploymentExit
```

Only use exit in a standalone deployment script. The reporter accepts a project label and an integer. It does not run deployments or read logs. Nonzero exits queue failure notifications. Zero exits update history silently. The queue holds 100 failures. The most recent 100 service and deployment events are kept locally. “Stop deployment alerts” clears pending deployment notices and preserves history. “Show deployment history” displays the latest changes.

This integration needs the same local account and Aeris database. A hosted CI platform requires a separate connector.
