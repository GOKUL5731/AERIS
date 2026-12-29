import {useEffect, useRef, useState} from 'react'
import {createPortal} from 'react-dom'
import {ArrowUpRight, Check, Monitor, Smartphone, X} from 'lucide-react'
import './sitePreview.css'

export type CheckedPage = {
  revision?: boolean
  bundle?: string
  pages?: string[]
  html: string
  sha256: string
  checks: Array<{width: number, links: number, fits: boolean, faq: boolean}>
}

export default function SitePreview({page}:{page:CheckedPage}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const [url,setUrl]=useState('')
  useEffect(()=>()=>{if(url.startsWith('blob:'))URL.revokeObjectURL(url)},[url])
  const [phone,setPhone]=useState(false)
  const widths=page.checks.filter(row=>row.fits).map(row=>row.width)
  const minLinks=Math.min(...page.checks.map(row=>row.links))
  function show(){
    if(page.bundle&&/^[0-9a-f]{48}$/.test(page.bundle))setUrl('/api/presence/site/'+page.bundle+'/index.html')
    else setUrl(URL.createObjectURL(new Blob([page.html],{type:'text/html;charset=utf-8'})))
    dialog.current?.showModal()
  }
  return <>
    <button className="site-launch" type="button" onClick={show}>
      Preview website <ArrowUpRight size={16}/>
    </button>
    {createPortal(<dialog ref={dialog} className="site-proof" aria-label="Local website preview"
      onClose={()=>setUrl('')} onClick={e=>{if(e.target===dialog.current)dialog.current.close()}}>
      <div className="site-proof-inner">
        <div className="site-controls">
          <strong>{page.bundle?(page.pages?.length||3)+' pages':'Local draft'}</strong>
          <div role="group" aria-label="Preview width">
            <button type="button" aria-pressed={!phone} onClick={()=>setPhone(false)}><Monitor/> Fit</button>
            <button type="button" aria-pressed={phone} onClick={()=>setPhone(true)}><Smartphone/> Phone</button>
          </div>
          <button type="button" aria-label="Close website preview" onClick={()=>dialog.current?.close()}><X/></button>
        </div>
        {url&&<iframe title="Verified website" sandbox="" referrerPolicy="no-referrer" src={url}
          style={{width:phone?'min(390px,100%)':'100%'}}/>}
        <div className="site-evidence">
          <Check size={16}/> Tested at {widths.join(' and ')} px · {minLinks} {minLinks===1?'link':'links'}
          {page.checks.every(c=>c.faq)?' · FAQ':''}
        </div>
      </div>
    </dialog>,document.body)}
  </>
}
