import Header from './components/Header'
import Sidebar from './components/Sidebar'
import MetricCard from './components/MetricCard'
import { fakeSummary } from './fakeData'

function App() {
  const summary = fakeSummary

  return (
    <div className="layout">
      <Header />
      <Sidebar />
      <main className="content">
        <h1>Overview</h1>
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
      </main>
    </div>
  )
}

export default App
