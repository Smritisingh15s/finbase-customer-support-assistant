import { useEffect, useImperativeHandle, useRef, useState } from 'react'

const LIMIT = 500

export default function ChatInput({ ref, onAsk, busy }) {
  const [text, setText] = useState('')
  const [hint, setHint] = useState('')
  const field = useRef(null)
  useImperativeHandle(ref, () => field.current)

  // A question picked from the list also answers the hint.
  useEffect(() => {
    if (busy) setHint('')
  }, [busy])

  function submit(event) {
    event.preventDefault()
    if (busy) return
    const question = text.trim()
    if (!question) {
      setHint('Type a question first.')
      field.current.focus()
      return
    }
    setText('')
    onAsk(question)
  }

  function onKeyDown(event) {
    // isComposing: Enter that confirms a word in a Hindi or other keyboard.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) submit(event)
  }

  return (
    <form className="ask" onSubmit={submit}>
      <label htmlFor="question">Your question</label>
      <div className="ask-row">
        <textarea
          id="question"
          ref={field}
          rows={1}
          maxLength={LIMIT}
          value={text}
          placeholder="For example, what is the UPI limit after a PIN reset?"
          aria-describedby="ask-hint"
          onChange={(event) => {
            setText(event.target.value)
            setHint('')
          }}
          onKeyDown={onKeyDown}
        />
        <button type="submit" disabled={busy}>
          Ask
        </button>
      </div>
      <p id="ask-hint" role="status">
        {hint || (text.length > LIMIT - 60 ? `${LIMIT - text.length} characters left` : 'Don’t share your PIN, OTP, password or card number here.')}
      </p>
    </form>
  )
}
