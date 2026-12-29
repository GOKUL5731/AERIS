"""Publish aggregate observations and source locations without exposing user-specific labels."""
from pathlib import Path
from collections import Counter
import tempfile,json
ROOT=Path(__file__).resolve().parents[1]
data=json.loads((Path(tempfile.gettempdir())/'Aeris-QA/ui-audit-local.json').read_text())
pages=data['pages']
if len(pages)!=50:raise SystemExit("Finish the two-width audit before publishing.")
lines=['# Aeris component inventory and UI checks','',
'These checks cover the built Windows dashboard in Edge at 1440 × 900 and 390 × 844. The smaller viewport checks responsive layout. The paired phone site is a separate application.',
'','[Verification notes and example commands](AERIS_CHECKS.md)','','## Dashboard interactions','',
'Each cell shows **desktop / narrow**. Clicked counts actual button and link activations. Trial counts other successful hit tests. Shared navigation was tested once per width. Disabled controls require another application state. A blocked entry means the browser could not complete that attempt.',
'','|View|Visible|Clicked|Trial|Shared|Disabled|Blocked|Page errors|Overflow|','|---|---|---|---|---|---|---|---|---|']
def metrics(p):
    c=p['controls']
    count=Counter(x.get('trial') for x in c)
    clicked=sum(x.get('activation')=='clicked' for x in c)
    return [len(c),clicked,count['reachable']-clicked,count['shared'],count['disabled'],count['blocked']+count['state changed'],len(p['errors']),int(p.get('overflow',False))]
for p in pages[:25]:
    q=next(q for q in pages[25:] if q['route']==p['route'])
    lines.append('|'+p['route']+'|'+'|'.join(f'{x} / {y}' for x,y in zip(metrics(p),metrics(q)))+'|')
lines+=['','Mutating requests, external requests, voice playback, device access, and downloads were isolated or blocked. A click verifies reachability and event dispatch only. Dialogs, signed-in services, conditional controls and hidden states require separate tests. Private conversation text and device details are omitted.','',
'## Source inventory','',
'The following list comes from the TypeScript syntax tree. Control locations are source line numbers. A loop can generate many buttons from one line. Import reachability does not prove that a view was mounted or that a feature works.','']
for title,flag in [('Dashboard','dashboard'),('Companion entry only','companion'),('Outside those entry points','other')]:
    lines+=['### '+title,'','|Frontend source|Components|Control definitions|','|---|---|---|']
    for f,item in sorted(data['source'].items()):
        mode='dashboard' if item.get('dashboard') else 'companion' if item.get('companion') else 'other'
        if mode!=flag:continue
        controls=', '.join(c['tag']+' '+str(c['line']) for c in item['controls'])
        lines.append(f"|[{f}](../frontend/src/{f})|{', '.join(item['components']) or '—'}|{controls or '—'}|")
lines+=['','## Requested subsystems','',
'This is the roadmap checklist. A corresponding page or passing browser test does not establish full subsystem support.','',
'''| No. | Subsystem | Intended purpose |
|---|---|---|
| 1 | Cognitive Core | Central intelligence and reasoning |
| 2 | AI Model Router | Select the best AI model for each task |
| 3 | Conversation Engine | Natural-language interaction |
| 4 | Voice Engine | Listen and speak |
| 5 | Vision Engine | Understand camera and screen content |
| 6 | Computer Control | Operate Windows |
| 7 | Application Controller | Control installed applications |
| 8 | File Intelligence | Create, read, edit and organize files |
| 9 | Coding Intelligence | Develop and debug software |
| 10 | Agent System | Specialized AI agents |
| 11 | Agent Factory | Create new agents |
| 12 | Multi-Agent Orchestrator | Coordinate multiple agents |
| 13 | Memory System | Store and retrieve experiences |
| 14 | Knowledge System | Organize information and concepts |
| 15 | Learning Engine | Acquire and validate new knowledge |
| 16 | Internet Intelligence | Search and research online |
| 17 | Browser Automation | Operate websites and browsers |
| 18 | MCP Integration | Connect external tools and services |
| 19 | Plugin System | Extend JARVIS capabilities |
| 20 | Workflow Engine | Build and execute workflows |
| 21 | Automation Engine | Run scheduled and event-triggered tasks |
| 22 | Self-Improvement | Optimize the system safely |
| 23 | 3D Character Engine | Render the animated assistant |
| 24 | Spatial UI | Futuristic interactive interface |
| 25 | Security Engine | Control permissions and access |
| 26 | Identity System | Recognize registered users |
| 27 | System Intelligence | Monitor Windows and hardware |
| 28 | Developer Intelligence | Build, test and manage projects |
| 29 | Data Intelligence | Analyze files, datasets and databases |
| 30 | Observability | Monitor system performance and errors |
| 31 | Quantum Lab | Optional quantum-computing experiments |
| 32 | Mobile Integration | Future connection to mobile devices |''','',
'## Reproduction','',
'Run the dashboard locally, then run scripts/audit_ui.py --full and scripts/report_ui.py. Run scripts/verify_activity_ui.py for a live local request, file selection, Chrome prompt, network view, and navigation retest. Run scripts/check_mobile_voice.py for the paired page with synthetic audio and simulated PC responses. Run scripts/check-live.py for selected backend suites.']
(ROOT/'docs/AERIS_UI_AUDIT.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
print([sum(col) for col in zip(*(metrics(p) for p in pages))])

