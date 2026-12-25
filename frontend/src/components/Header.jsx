export default function Header({ onStartAgain }) {
  return (
    <header className="header">
      <h1>FinBase Support</h1>
      {onStartAgain && (
        <button type="button" onClick={onStartAgain}>
          Start again
        </button>
      )}
    </header>
  )
}
