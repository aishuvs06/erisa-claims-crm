import { lazy, Suspense } from 'react'
import { Link, NavLink, Route, Routes } from 'react-router'
import { api, queryClient, useMe } from './api'
import { Loading } from './components/ui'
import AllClaims from './pages/AllClaims'
import Claim from './pages/Claim'
import Import from './pages/Import'
import SignIn from './pages/SignIn'
import Today from './pages/Today'

const Dashboard = lazy(() => import('./pages/Dashboard')) // the chart library is large

export default function App() {
  const me = useMe()
  if (me.isPending) return <Loading />
  if (!me.data) return <SignIn />

  async function signOut() {
    await api.DELETE('/api/session').catch(() => null)
    queryClient.clear() // leave no patient data behind in memory
    queryClient.setQueryData(['me'], null)
  }

  return (
    <>
      <header className="top">
        <strong className="brand">Claims CRM</strong>
        <nav aria-label="Main">
          <NavLink to="/" end>Today</NavLink>
          <NavLink to="/claims">All claims</NavLink>
          <NavLink to="/dashboard">Dashboard</NavLink>
          <NavLink to="/import">Import files</NavLink>
        </nav>
        <span className="who">{me.data.full_name}</span>
        <button className="quiet" onClick={signOut}>Sign out</button>
      </header>
      <main>
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/" element={<Today />} />
            <Route path="/claims" element={<AllClaims />} />
            <Route path="/claims/:id" element={<Claim />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/import" element={<Import />} />
            <Route path="*" element={<p>There is no page here. <Link to="/">Go to today's claims</Link></p>} />
          </Routes>
        </Suspense>
      </main>
    </>
  )
}
