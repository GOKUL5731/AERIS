import {useRef,useState} from 'react'

export type PreviewForm={
  inputs:{name:string,kind:string,options:string[]}[]
  buttons:string[]
}

export default function PreviewTest({form,disabled,run}:{form:PreviewForm,disabled:boolean,run:(text:string)=>void}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [error,setError]=useState('')
  const [expected,setExpected]=useState('')
  if(!form.buttons.length)return null
  return <>
    <button type="button" disabled={disabled} onClick={()=>dialog.current?.showModal()}>Test an interaction</button>
    <dialog className="preview-test" ref={dialog} aria-label="Test an interaction" onClose={()=>{
      dialog.current?.querySelector('form')?.reset()
      setExpected('');setError('')
    }}>
      <form onSubmit={e=>{
        e.preventDefault()
        if(disabled)return
        const data=new FormData(e.currentTarget)
        const steps:string[]=[]
        form.inputs.forEach(({name,kind},i)=>{
          const value=String(data.get('field'+i)??'').trim()
          if(!value)return
          if(kind==='checkbox'||kind==='radio')steps.push(value+' "'+name+'"')
          else steps.push((kind==='select-one'?'selecting':'entering')+' "'+value+'" in "'+name+'"')
        })
        steps.push('clicking "'+data.get('button')+'" and checking for "'+expected.trim()+'"')
        const scenario=steps.join(', ')
        if(scenario.length>1400||[...data.values(),expected].some(value=>String(value).includes('"')))
          return setError('Use shorter sample values without double quotes.')
        dialog.current?.close()
        run('Test my React app by '+scenario)
      }}>
        <h3>Test an interaction</h3>
        <p>Use sample data only. Leave fields blank to skip them. Approved steps and sample values replace the last test encrypted on this PC.</p>
        {form.inputs.map(({name,kind,options},i)=><label key={i}>{name}
          {['checkbox','radio','select-one'].includes(kind)?
            <select name={'field'+i}>
              <option value="">Skip</option>
              {kind==='select-one'?options.map((o,j)=><option key={j}>{o}</option>):<>
                <option value="checking">Check</option>
                {kind==='checkbox'&&<option value="unchecking">Uncheck</option>}
              </>}
            </select>:<input autoComplete="off" maxLength={120} name={'field'+i} type={['date','time','datetime-local'].includes(kind)?kind:'text'}/>}
        </label>)}
        <label>Button to click<select name="button">{form.buttons.map((name,i)=><option key={i}>{name}</option>)}</select></label>
        <label>Expected new text<input autoComplete="off" maxLength={120} required value={expected} onChange={e=>setExpected(e.target.value)}/></label>
        {error&&<p role="alert">{error}</p>}
        <div><button type="button" onClick={()=>dialog.current?.close()}>Cancel</button>
          <button type="submit" disabled={disabled||!expected.trim()}>Run test</button></div>
      </form>
    </dialog>
  </>
}
