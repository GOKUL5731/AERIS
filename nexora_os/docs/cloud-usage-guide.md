# Aeris Cloud pairing

Open [Aeris](https://aeris-paired.antique-bagel.workers.dev) in a regular browser. For an iPhone Home Screen app, use Safari's Share menu and Add to Home Screen. Open the new icon before pairing if you intend to use the installed app.

On Windows, right-click the Aeris tray icon and select **Pair a device**. On your phone open **Pair PC → Scan QR code** and allow camera access. Aim at the QR code on Windows. The scanner reads the frames locally and stops when you close it, switch away, finish scanning or reach one minute. If camera access is unavailable, enter the private code under **Pair PC**. The code changes after registration and at least hourly. The Windows app keeps a protected list of up to 24 browsers and the browser stores a secure HttpOnly cookie. A registration lasts up to one year. Clearing cookies, changing browsers, using private windows or revoking a device can require pairing again.

Choose **Registered devices** in the Windows tray to revoke a browser. On that browser you can also use **PC paired → Forget this browser**. Uncheck Cloud to take the host offline without deleting registrations. Windows controls and first-time pairing require the PC online. Previously paired browsers can continue using cloud features when the connector goes offline. To end that access, revoke the browser while connected and let Windows sync before disconnecting. The page and branding are public. Cloudflare processes paired requests in transit. Keep the Windows firewall enabled.

For voice input, tap the microphone and allow access on the phone. Tap the square to finish or let it stop after 12 seconds. Cancel discards the recording. Audio travels through Cloudflare to the PC for in-memory transcription using local Whisper. Review the text and press Send. Choose **Listen** under a reply to use Mira or Kai's local neural voice. **Stop speech** interrupts playback. The PC camera and microphone are never opened by the mobile voice or QR routes. Settings contains shortcuts to the camera and microphone features. If you previously denied access, change the browser's website permissions first.

The **Devices** panel shows Windows CPU, memory, system disk, uptime and battery while the Overview is open. Registered browsers can request media controls, system health, Calculator, Paint and Notepad without a second prompt. Other permitted actions such as viewing tasks require host confirmation. Local-only features remain unavailable. Check the PC before retrying a timed-out action.

For **Devices → Runs**, first enable **Share automation status with paired devices** in the Windows tray. Sharing is off by default. Registered browsers can see enabled rule types and the latest 15 run times and statuses. This feed omits file names, paths and report contents. Settings on the phone offers in-page automation alerts while the page is visible, refreshed about every 20 seconds. Alerts stop when the page is closed.

**Browsers** shows registered sessions with an approximate online indicator. To allow another device to select the orb, Kai or Mira for this page, enable view sharing under assistant settings. Open pages check for changes every 20 seconds while visible. This controls Aeris views only. It does not give remote access to the browser's operating system.

For temporary terminal use, disable the tray connection first, then run Launch Aeris.cmd cloud. The terminal relay ends after one hour or on Ctrl+C.

## Working while Windows is offline

In assistant settings, **Process messages** selects automatic fallback, cloud service or PC only. The cloud route sends prompts and up to four recent cloud messages to Cloudflare. Voice chat uses Cloudflare for speech and transcription. Calls run in the visible page. They do not dial a phone. PC only still uses the relay for transport.

For ordinary messages sent to Windows in automatic mode, Aeris can try cloud processing if the relay confirms that it never dispatched the request to Windows. If the connection drops after dispatch, check the PC before repeating an action. Switching from PC only to automatic while a message is pending does not authorize cloud fallback for that message.

Each dictation keeps the destination it had when recording started. If automatic mode switches between Windows and cloud during capture, Aeris stops the recording. Check the destination shown on the phone and record again. If transcription already started, cancelling cannot retract audio already sent to the original destination.

Say **Add cloud task Review my report**, **List cloud tasks** or **Complete cloud task 1**. This list belongs to the paired browser. It works independently of the chat model. Use a different browser and you get a different list.

Choose **Save to PC** on a reply to queue plain text for Desktop → Aeris Reports. Open **PC saves** to refresh the status or cancel a queued request. Text is limited to 8,000 UTF-8 bytes. Pending deliveries expire after 24 hours. Windows checks the saved bytes and sends a receipt. If a save is unconfirmed, check the folder before starting another save. Files already saved remain on Windows after revoking a browser.

## Sharing a saved report

In Windows chat, type “Show my latest PDF summary”, “Show my latest spreadsheet report” or “Show my latest weekly report”. Select **Share with phone** and choose the registered browser. The selection grants that one browser access to the full report through Cloudflare for 15 minutes. A new selection replaces the previous recipient. Keep Windows connected.

On the selected phone, type “Show shared report” or “Ask shared report about CPU”. The mobile page sends these requests directly to the Windows connection and excludes replies from conversation history. Use **Clear report** to remove a displayed result. Type “Stop sharing report” on Windows to revoke further requests. Closing the preview alone leaves access active until it expires. Revocation cannot remove copies already received.

## Administration

The deployed service uses cloud/companion/wrangler.jsonc. Keep this separate from the older cloud/wrangler.jsonc deployment. The connector secret is stored in Cloudflare Worker secrets and encrypted using Windows DPAPI under the user's LocalAppData/Aeris directory. The deployment URL in aeris_cloud.py must match your Worker.

- Update with the local Wrangler executable from nexora_os/cloud and the arguments deploy -c companion/wrangler.jsonc.
- To rotate the connector credential from nexora_os on the authorized Windows account, stop the connector and run venv/Scripts/python.exe aeris_cloud.py --provision. This replaces the previous connector credential for the deployment.
- Test from nexora_os with venv/Scripts/python.exe cloud_smoke.py while no session is active. This exercises the live page, wrong key rejection, correct key, blocked desktop actions and revocation.
- To repeat the live continuity check, stop the connector first and run `venv/Scripts/python.exe cloud_continuity_smoke.py --live` from nexora_os. This uses the deployed AI allowance, a temporary registration and a test file under Desktop. Restore the connector after the test.
- To take the page offline, stop the local connector and disable the aeris-paired Worker route in Cloudflare. Revert to a previously approved deployment if needed. Usage is subject to the Cloudflare account's plan and limits.

See [Cloudflare Worker secrets](https://developers.cloudflare.com/workers/configuration/secrets/) and [Durable Object WebSockets](https://developers.cloudflare.com/durable-objects/best-practices/websockets/).

## Microphone recovery on the phone

With hands-free listening enabled, the companion waits for the first audio samples before showing “Listening”. If the microphone is busy or its audio stream is interrupted, Aeris discards the incomplete clip and retries up to three times. Wait for “Listening” and repeat the whole request with the wake name. Tap **Cancel** during a retry to turn off hands-free listening.

If the browser denies permission, Aeris stops immediately. One-tap dictation also requires another tap after an interruption. Leaving the page releases the microphone and ends a call. Returning to the visible page can resume hands-free listening if you left it enabled. If the browser has suspended audio, tap to resume.

## Phone reminders while Windows is off

Open Assistant settings and choose **Reminders**. Pick a local date and time, or use Auto or Cloud routing and say "Set a cloud reminder in ten minutes to take a break." In Auto, include "cloud" when Windows is connected to keep the reminder on the phone. Use "List cloud reminders", "Snooze cloud reminder 1" or "Cancel cloud reminder 1" with the number shown in your list. Snooze adds ten minutes from now.

Each registered browser has its own list. Aeris Cloud keeps up to 40 reminders and removes them seven days after their due time or when pairing expires or is revoked. The app shows a due banner when connected. To receive alerts while the app is closed, choose **Enable notifications** and allow notifications. On [iPhone and iPad](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/), launch the Home Screen app on iOS or iPadOS 16.4 or later first. The lock screen alert omits reminder titles. Delivery depends on the notification service, device settings and connectivity.

For a local check with a simulated registered browser, run `venv/Scripts/python.exe scripts/check_cloud_reminders.py` from nexora_os. This checks the app and registration flow without contacting a real notification provider.

## Scan, edit and share documents

Choose **Scan & edit** in Assistant settings. Use **Camera**, **Add image** or **Open file**. Recognition runs on this device and supports English, Tamil and both together. Review extracted numbers and names before sharing.

- **Read text** reads new photos and appends their text to your draft. **Read again** replaces the draft after confirmation. Rotate photos before reading.
- **PDF** exports the edited text with a searchable layer. Layout is reflowed and selection positions are approximate.
- **Scan PDF** exports the original page images, including any information you removed from the text editor. Pages recognized during this session also include the original recognition results. Use **PDF** to send only the edited text.
- Choose Word, PowerPoint, Text or either PDF option, then download the file. **Share file** appears on devices supporting native file sharing for that type. Choose the destination yourself. Editing clears the prepared file so the next export uses your latest changes.

The scanner supports up to eight pages and 30,000 characters. Closing the scanner discards the working copy.

## Replying during the Chrome profile question

With hands-free listening enabled, say "Aeris, open Chrome". While the profile question is playing, say "Mira, profile two", "Kai, rendu open pannu" or "Aeris, cancel". The name distinguishes an interruption from the spoken question itself. After the question finishes, a short answer like "two" works during the follow-up period.

Use Auto with Windows online or the PC route on a registered phone. A cloud-only call cannot open Windows apps. Each question refers to one snapshot of the profile list and expires after two minutes. If Chrome changes its list, choose from the refreshed prompt. The mobile dashboard uses numbers to keep profile names on Windows.

## Change a cloud reminder in conversation

After creating a cloud reminder, follow up within two minutes in the same chat. Try "Move it to 7 PM tomorrow", "Snooze it for twenty minutes" or "Cancel that reminder". A snooze counts from the time you ask. During speech, use the name first, for example "Mira, snooze it for twenty minutes".

When "List cloud reminders" shows multiple entries and you say "Cancel it", Aeris asks which reminder you mean. Say "number two" to select reminder #2, even if it appears first in the list. The date and time use the browser's time zone. A changed schedule or expired question requires a fresh list. To address a specific reminder directly, say "Cancel cloud reminder two".

## Correct a spoken time

In a cloud call, try "Remind me tomorrow at seven to read". Aeris asks whether you mean AM or PM. Answer "morning", "evening", "kaalai" or "maalai" within two minutes. The pending question stays in the current page and clears on a new chat or route change. Check the confirmation time in the phone's time zone.

- "Actually, make it 20 minutes" updates the last cloud reminder.
- "Cloud naalaiku ezhu ku read nu remind pannu" asks for a reminder tomorrow at seven. Reply "kaalai" for 7 AM.
- "Illa, atha pathu nimisham ku maathu" changes it to ten minutes from now.

These examples use supported phrases. Recognition of the spoken words depends on the phone and transcription service.
