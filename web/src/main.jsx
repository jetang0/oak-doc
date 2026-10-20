import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import './index.css'
import App from './App.jsx'
import ClipFeedPage from './pages/ClipFeedPage.jsx'
import FullVideoPage from './pages/FullVideoPage.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<App />} />
        <Route path="/clips" element={<ClipFeedPage />} />
        <Route path="/video" element={<FullVideoPage />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
