import './fixedScale'
import ReactDOM from 'react-dom/client'
import {lazy, Suspense} from 'react'
const Presence = lazy(()=>import('./pages/Presence'))
import './styles/globals.css'

ReactDOM.createRoot(document.getElementById('root')!).render(<Suspense fallback="Loading Aeris…"><Presence remote={!document.body.hasAttribute('data-desktop')} /></Suspense>)
