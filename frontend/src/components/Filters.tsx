type FiltersProps = {
  startDate: string
  endDate: string
  region: string
  onStartDateChange: (value: string) => void
  onEndDateChange: (value: string) => void
  onRegionChange: (value: string) => void
}

function Filters({
  startDate,
  endDate,
  region,
  onStartDateChange,
  onEndDateChange,
  onRegionChange,
}: FiltersProps) {
  return (
    <div className="filters">
      <label>
        From
        <input
          type="date"
          value={startDate}
          max={endDate}
          onChange={(event) => onStartDateChange(event.target.value)}
        />
      </label>

      <label>
        To
        <input
          type="date"
          value={endDate}
          min={startDate}
          onChange={(event) => onEndDateChange(event.target.value)}
        />
      </label>

      <label>
        Region
        <select
          value={region}
          onChange={(event) => onRegionChange(event.target.value)}
        >
          <option value="All">All</option>
          <option value="North">North</option>
          <option value="South">South</option>
          <option value="East">East</option>
          <option value="West">West</option>
        </select>
      </label>
    </div>
  )
}

export default Filters
