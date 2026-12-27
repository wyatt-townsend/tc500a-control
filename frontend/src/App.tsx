import { Route, Routes } from 'react-router'
import ThermostatsPage from '@/pages/ThermostatsPage'
import SchedulePage from '@/pages/SchedulePage'
import UsagePage from '@/pages/UsagePage'

function App() {
  return (
    <Routes>
      <Route path="/" element={<ThermostatsPage />} />
      <Route path="/thermostats/:id/schedule" element={<SchedulePage />} />
      <Route path="/usage" element={<UsagePage />} />
    </Routes>
  )
}

export default App
