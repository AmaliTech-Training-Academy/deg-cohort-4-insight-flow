import { useEffect, useState } from 'react'
import Header from './components/Header'
import Sidebar from './components/Sidebar'
import Filters from './components/Filters'
import MetricCard from './components/MetricCard'
import LineChart from './components/LineChart'
import BarChart from './components/BarChart'
import {
  fakeSummary,
  fakeDailyRevenue,
  fakeTopProducts,
  fakeRevenueByRegion,
} from './fakeData'
import { filterByDateRange, filterByRegion } from './filterData'
import LoginPage from './components/LoginPage'
import { getToken, logout, getCurrentUser, SessionExpiredError } from './api'
import type { CurrentUser } from './api'

function App() {
  // Logged in if a token is already saved (so a page refresh keeps you in).
  const [loggedIn, setLoggedIn] = useState(getToken() !== null)

  // Who is logged in (email and role). Empty until the backend answers.
  const [user, setUser] = useState<CurrentUser | null>(null)

  // After logging in (or on page load with a saved token), ask the backend who we are.
  useEffect(() => {
    if (!loggedIn) {
      return
    }
    getCurrentUser()
      .then((me) => setUser(me))
      .catch((error) => {
        // Token expired or invalid: go back to the login page.
        if (error instanceof SessionExpiredError) {
          setUser(null)
          setLoggedIn(false)
        }
      })
  }, [loggedIn])

  const summary = fakeSummary

  // The filter values the user has picked. Each one starts with a default.
  const [startDate, setStartDate] = useState('2026-12-08')
  const [endDate, setEndDate] = useState('2026-12-14')
  const [region, setRegion] = useState('All')

  // Recalculated every time a filter changes.
  const dailyRevenue = filterByDateRange(fakeDailyRevenue, startDate, endDate)
  const revenueByRegion = filterByRegion(fakeRevenueByRegion, region)

  async function handleLogout() {
    await logout()
    setUser(null)
    setLoggedIn(false)
  }

  // Not logged in: show only the login page.
  if (!loggedIn) {
    return <LoginPage onLoginSuccess={() => setLoggedIn(true)} />
  }

  return (
    <div className="layout">
      <Header user={user} onLogout={handleLogout} />
      <Sidebar />
      <main className="content">
        <h1>Overview</h1>
        <Filters
          startDate={startDate}
          endDate={endDate}
          region={region}
          onStartDateChange={setStartDate}
          onEndDateChange={setEndDate}
          onRegionChange={setRegion}
        />
        <div className="card-row">
          <MetricCard
            title="Total revenue"
            value={'$' + summary.total_revenue.toLocaleString()}
          />
          <MetricCard
            title="Total sales"
            value={summary.total_sales.toLocaleString()}
          />
          <MetricCard
            title="Average order value"
            value={'$' + summary.avg_order_value.toFixed(2)}
          />
          <MetricCard
            title="Customer satisfaction"
            value={summary.avg_satisfaction.toFixed(1) + ' / 5'}
          />
        </div>

        <div className="chart-grid">
          <LineChart title="Daily revenue ($)" data={dailyRevenue} />
          <BarChart title="Top 5 products by revenue ($)" data={fakeTopProducts} />
          <BarChart title="Revenue by region ($)" data={revenueByRegion} />
        </div>
      </main>
    </div>
  )
}

export default App
