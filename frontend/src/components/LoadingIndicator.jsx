import { useEffect, useState } from 'react'

export default function LoadingIndicator() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 8000)
    return () => clearTimeout(timer)
  }, [])
  return (
    <p className="loading" role="status">
      {slow ? 'Still working. The server can take a minute to wake up.' : 'Checking the policy documents'}
    </p>
  )
}
