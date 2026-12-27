import { useNavigate } from 'react-router-dom'
import { supabase } from '../lib/supabase'
import { BotaoPrincipal } from '../components/BotaoPrincipal'
export default function Pagamento() {
  const navigate = useNavigate()
  const pagar = async forma => { const { data } = await supabase.functions.invoke('criar-pagamento', { body: { forma } }); navigate(`/pedido/${data.pedido_id}`) }
  return <main><h1>Como quer pagar?</h1><button onClick={() => pagar('pix')}>Pix</button><BotaoPrincipal onClick={() => pagar('cartao')}>Pagar com cartão</BotaoPrincipal></main>
}
