const QUESTIONS = [
  ['Fixed deposits', 'What FD rate does a senior citizen get for 1 year?'],
  ['Payments and UPI', 'When will a failed UPI payment be reversed?'],
  ['Credit cards', 'What are the fees and cashback on the Neo credit card?'],
  ['Savings accounts', 'What is the savings account interest rate?'],
  ['Personal loans', 'What is the foreclosure charge if I close my loan within 18 months?'],
  ['KYC and security', 'What do I need for Video KYC?'],
]

export default function SuggestedQuestions({ onAsk }) {
  return (
    <section className="welcome">
      <h2>Ask a question. See the policy behind the answer.</h2>
      <p>Answers come only from FinBase’s policy documents. Pick a question or type your own.</p>
      <ul className="ledger">
        {QUESTIONS.map(([subject, question]) => (
          <li key={subject}>
            <button type="button" onClick={() => onAsk(question)}>
              <span className="ledger-subject">{subject}</span>
              <span>{question}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
