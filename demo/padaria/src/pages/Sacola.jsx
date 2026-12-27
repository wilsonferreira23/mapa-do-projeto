import { useNavigate } from 'react-router-dom'
import { useSacola } from '../hooks/useSacola'
import { preco } from '../lib/preco'
import { BotaoPrincipal } from '../components/BotaoPrincipal'
export default function Sacola() {
  const { itens, total } = useSacola(), navigate = useNavigate()
  return <main><h1>Sua sacola</h1>{itens.map(i => <p key={i.id}>{i.nome}</p>)}<strong>{preco(total)}</strong><BotaoPrincipal onClick={() => navigate('/pagamento')}>Escolher como pagar</BotaoPrincipal></main>
}
