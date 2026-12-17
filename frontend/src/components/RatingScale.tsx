type RatingScaleProps = {
  rating: number // the average rating now, 1 to 5
  previous: number | null // the rating for the previous 30 days, if the backend gives it
}

// Where a 1 to 5 rating is now (round marker), and where it was before (thin line).
function RatingScale({ rating, previous }: RatingScaleProps) {
  // Position along the scale, in %: 1 is the left end, 5 the right end.
  const place = (value: number) => ((Math.min(5, Math.max(1, value)) - 1) / 4) * 100 + '%'

  // The two labels sit on opposite sides so they never overlap:
  // usually "Before" on the left and "Now" on the right, swapped if the rating went down.
  const wentDown = previous !== null && previous > rating

  return (
    <div
      className="rating-scale"
      role="img"
      aria-label={
        'Average rating ' +
        rating.toFixed(1) +
        ' out of 5' +
        (previous === null ? '' : ', previously ' + previous.toFixed(1))
      }
    >
      <div className="rating-track" />
      {[1, 2, 3, 4, 5].map((step) => (
        <span key={step} className="rating-step" style={{ left: place(step) }}>
          {step}
        </span>
      ))}

      {previous !== null && (
        <>
          <span className="rating-before" style={{ left: place(previous) }} />
          <span className={'rating-label ' + (wentDown ? 'to-right' : 'to-left')} style={{ left: place(previous) }}>
            Before, {previous.toFixed(1)}
          </span>
        </>
      )}

      <span className="rating-dot" style={{ left: place(rating) }} />
      <span className={'rating-label now ' + (wentDown ? 'to-left' : 'to-right')} style={{ left: place(rating) }}>
        Now, {rating.toFixed(1)}
      </span>
    </div>
  )
}

export default RatingScale
