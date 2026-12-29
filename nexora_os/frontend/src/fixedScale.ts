// Keep the app at its native scale. Scroll and drag events still reach individual controls.
{
  const cancel = (event: Event) => event.preventDefault()
  const capture = {capture:true,passive:false}
  document.addEventListener('wheel', event => {
    if (event.ctrlKey || event.metaKey) cancel(event)
  },capture)
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && ['+','=','-','_','Add','Subtract'].includes(event.key)) cancel(event)
  },capture)
  document.addEventListener('touchmove', event => {
    if (event.touches.length>1) cancel(event)
  },capture)
  for (const type of ['gesturestart','gesturechange']) document.addEventListener(type,cancel,capture)
  const viewport = window.visualViewport
  const fitKeyboard = () => {
    if (!viewport || viewport.scale!==1) return
    const root = document.documentElement
    const keyboard = viewport.height < window.innerHeight-90
    if (keyboard) root.style.setProperty('--keyboard-height',Math.round(viewport.height)+'px')
    else root.style.removeProperty('--keyboard-height')
  }
  viewport?.addEventListener('resize',fitKeyboard)
  window.addEventListener('resize',fitKeyboard)
  fitKeyboard()
}
export {}
