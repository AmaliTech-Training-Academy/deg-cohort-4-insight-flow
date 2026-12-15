import Header from './components/Header'
import Sidebar from './components/Sidebar'

function App() {
  return (
    <div className="layout">
      <Header />
      <Sidebar />
      <main className="content">
        <h1>Overview</h1>
        <p>Metric cards will go here.</p>
      </main>
    </div>
  )
}

export default App
