import './fixedScale'
import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import App from './App'
import { AERISProvider } from './context/AERISContext'
import '@fontsource-variable/newsreader'
import '@fontsource-variable/geist'
import '@fontsource-variable/jetbrains-mono'
import '@fontsource-variable/space-grotesk'
import 'material-symbols/outlined.css'
import './styles/globals.css'
import './styles/workspace.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 5000,
    },
  },
})

import {applyAppearance} from './components/layout/Appearance'
applyAppearance()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <AERISProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </AERISProvider>
    </QueryClientProvider>
  </React.StrictMode>,
)
