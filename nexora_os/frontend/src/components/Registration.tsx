import {useState} from 'react'

export type RegistrationData={
  host:string
  notice:string
  ready:string[]
  fields:{label:string,required:boolean,choices:string[]}[]
}

export default function Registration({data,disabled,send}:{
  data:RegistrationData,disabled:boolean,send:(value:string)=>void
}){
  const [values,setValues]=useState<Record<string,string>>({})
  const provided=data.fields.filter(f=>values[f.label]?.trim())
  const invalid=provided.some(f=>/[,;=\n]/.test(values[f.label]))
  const remaining=data.fields.filter(f=>f.required&&!values[f.label]?.trim())
  return <form className="registration-fields" aria-label="Event registration" autoComplete="off" onSubmit={event=>{
    event.preventDefault()
    if(disabled||invalid||!provided.length)return
    send(provided.map(f=>f.label+': '+values[f.label].trim()).join(', '))
  }}>
    <strong>Event registration</strong>
    <span>{data.host}</span>
    {data.notice&&<span role="alert">{data.notice}</span>}
    {!!data.ready.length&&<span>Ready for review · {data.ready.join(', ')}</span>}
    <div className="registration-grid">
    {data.fields.map(({label,required,choices})=>{
      const props={disabled,value:values[label]||'',onChange:(e:{target:{value:string}})=>setValues(v=>({...v,[label]:e.target.value}))}
      return <label key={label}><span>{label}{required?' *':''}</span>
        {choices.length?<select {...props}>
          <option value="">Choose</option>
          {choices.map(c=><option key={c} value={c}>{c}</option>)}
        </select>:<input {...props} maxLength={120} autoComplete="off" spellCheck={false}
          type={label==='email'?'email':label==='phone'?'tel':'text'}/>}
      </label>
    })}
    </div>
    <span>{invalid?'Remove commas, semicolons and equals signs.':'* Required by the site. Review before filling. You submit the form yourself.'}</span>
    <div className="live-choices">
      <button type="submit" disabled={disabled||invalid||!provided.length}>{remaining.length?'Continue':'Review details'}</button>
      {!!data.ready.length&&!provided.length&&<button type="button" disabled={disabled} onClick={()=>send('Fill these fields')}>Review partial details</button>}
      <button type="button" disabled={disabled} onClick={()=>send('Cancel')}>Cancel</button>
    </div>
  </form>
}
