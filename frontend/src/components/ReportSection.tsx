import type { ReactNode } from 'react'
import type { Fact } from '../reportFacts'

type ReportSectionProps = {
  title: string // the finding, e.g. "Laptops bring in a third of revenue"
  facts: Fact[] // the numbers behind it
  children: ReactNode // the chart
}

// One topic of the report: the finding and its numbers on the left, the chart on the right.
function ReportSection({ title, facts, children }: ReportSectionProps) {
  return (
    <section className="report-section">
      <div>
        <h2 className="report-heading">{title}</h2>
        {facts.length > 0 && (
          <dl className="facts">
            {facts.map((fact) => (
              <div key={fact.label} className="fact">
                <dt>{fact.label}</dt>
                <dd>{fact.value}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
      <div className="report-chart">{children}</div>
    </section>
  )
}

export default ReportSection
