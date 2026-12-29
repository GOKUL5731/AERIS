"""Exercise movie voice and cancellation in a muted, isolated browser on the local build."""

from playwright.sync_api import sync_playwright


def check():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="msedge",
            headless=True,
            args=["--mute-audio", "--autoplay-policy=no-user-gesture-required"],
        )
        page = browser.new_page()
        page.add_init_script("""
        window.probe={requests:0,starts:0,stops:0,aborted:0}
        const start=AudioBufferSourceNode.prototype.start,stop=AudioBufferSourceNode.prototype.stop
        AudioBufferSourceNode.prototype.start=function(...args){
            window.probe.seconds=this.buffer.duration
            window.probe.starts++
            return start.apply(this,args)
        }
        AudioBufferSourceNode.prototype.stop=function(...args){
            window.probe.stops++
            return stop.apply(this,args)
        }
        const original=window.fetch
        window.fetch=async (url,options)=>{
          if(String(url).endsWith('/presence/speech')){
            window.probe.requests++
            options.signal.addEventListener('abort',()=>window.probe.aborted++)
            if(window.probe.requests===1) await new Promise(r=>setTimeout(r,450))
          }
          return original(url,options)
        }
        """)
        page.goto("http://127.0.0.1:8000/")
        page.wait_for_selector(".orb-status")
        page.wait_for_timeout(800)

        def send(line):
            page.evaluate(
                "line=>{window.dispatchEvent(new CustomEvent('aeris-film',{detail:line}))}",
                line,
            )

        send("That was a bright yellow square.")
        page.wait_for_function("probe.requests===1", timeout=4000)
        send(None)
        page.wait_for_timeout(800)
        assert page.evaluate("probe.aborted===1 && probe.starts===0"), page.evaluate(
            "probe"
        )
        send("I like the blue background in this scene. What caught your eye?")
        page.wait_for_function("probe.starts===1", timeout=45000)
        send(None)
        page.wait_for_function("probe.stops===1", timeout=3000)
        evidence = page.evaluate("probe")
        print(evidence)
        assert evidence["seconds"] > 1
        browser.close()


if __name__ == "__main__":
    check()
