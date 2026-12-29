import './fixedScale'
import {createRoot} from 'react-dom/client'
import AerisBody from './components/AerisBody'

const man = location.hash !== '#Mira'
const level = {current:0}
const gaze = {current:{x:-0.52,y:-0.25,pose:'Left',tilt:0.03,expression:''}}
createRoot(document.getElementById('root')!).render(
  <AerisBody motion="sit" direction={-1} gaze={gaze} man={man} phase="Watching" mood="warm" level={level} full/>
)
