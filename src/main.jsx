import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { keepFresh } from './freshen'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
)

keepFresh()
