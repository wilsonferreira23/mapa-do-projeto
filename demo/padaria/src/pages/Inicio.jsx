import { useNavigate } from 'react-router-dom'
import { BotaoPrincipal } from '../components/BotaoPrincipal'
export default function Inicio() {
  const navigate = useNavigate()
  return <main><h1>Pão quente na sua porta</h1><p>Próxima fornada às 17h</p><BotaoPrincipal onClick={() => navigate('/cardapio')}>Ver o que saiu do forno</BotaoPrincipal></main>
}
