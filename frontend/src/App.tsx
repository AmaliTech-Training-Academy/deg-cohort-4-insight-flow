import Header from './components/Header'
import Sidebar from './components/Sidebar'
import MetricCard from './components/MetricCard'
import LineChart from './components/LineChart'
import BarChart from './components/BarChart'
import {
  fakeSummary,
  fakeDailyRevenue,
  fakeTopProducts,
  fakeRevenueByRegion,
} from './fakeData'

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

        <div className="chart-grid">
          <LineChart title="Daily revenue ($)" data={fakeDailyRevenue} />
          <BarChart title="Top 5 products by revenue ($)" data={fakeTopProducts} />
          <BarChart title="Revenue by region ($)" data={fakeRevenueByRegion} />
        </div>
      </main>
    </div>
  )
}

export default App
