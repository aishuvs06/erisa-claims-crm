import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api, queryClient, result } from '../api'
import { Field, Problem } from '../components/ui'

export default function SignIn() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const signIn = useMutation({
    mutationFn: () => result(api.POST('/api/session', { body: { username, password } })),
    onSuccess: (me) => queryClient.setQueryData(['me'], me),
  })
  return (
    <main className="sign-in">
      <h1>Claims CRM</h1>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); signIn.mutate() }}>
        <Field label="Username">
          <input autoFocus required autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label="Password">
          <input required type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Problem error={signIn.error} />
        <button className="primary" disabled={signIn.isPending}>Sign in</button>
      </form>
    </main>
  )
}
